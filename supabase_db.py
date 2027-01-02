"""
Persistencia en Supabase (Postgres vía su API REST), para el modo serverless
en Vercel. Misma interfaz que db.py (SQLite, modo VPS).
"""
import logging
import json
import math
import time
from datetime import datetime, timezone, timedelta
from supabase import create_client

# FIX (18/09/2026): _half_kelly_fraction ya no se llama desde acá -- el
# cálculo se movió a la función de Postgres apply_binary_signal_pnl (ver
# migración add_atomic_kelly_and_r_multiple_pnl) para que corra atómico
# bajo el mismo lock que lee el equity. Se deja de importar para no tener
# un import sin uso real (la lógica que reemplaza vive documentada ahí).
from config import Config

log = logging.getLogger(__name__)

def _now_iso():
    """Timestamps ISO 8601 nativos de PostgreSQL (timestamptz)."""
    return datetime.now(timezone.utc).isoformat()

# 2026-09-12: los ciclos serverless (polymarket_cycle, etc.) hacen muchas
# llamadas REST secuenciales a Supabase por invocación. Un 504 Gateway
# Timeout transitorio en Supabase (ver logs de Vercel/Supabase del 12/09)
# en CUALQUIERA de esas llamadas tumbaba el ciclo entero con 500, aunque
# fuera un hiccup de un solo request. _with_retry reintenta con backoff
# exponencial SOLO ante errores transitorios de gateway/red; errores reales
# (datos inválidos, permisos, etc.) se propagan de inmediato.
_TRANSIENT_MARKERS = ("504", "Gateway Timeout", "502", "503",
                      "JSON could not be generated", "Connection", "timeout", "Timeout")

def _sanitize_row(row):
    """NaN/inf no son JSON válido: PostgREST/httpx rechazan la fila (o el batch
    entero). Se reemplazan por None antes de insertar."""
    out = {}
    for k, v in row.items():
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            v = None
        out[k] = v
    return out

def _with_retry(fn, retries=3, base_delay=0.4):
    last_exc = None
    for attempt in range(retries):
        try:
            return fn()
        except Exception as e:
            last_exc = e
            if attempt < retries - 1 and any(m in str(e) for m in _TRANSIENT_MARKERS):
                time.sleep(base_delay * (2 ** attempt))
                continue
            raise
    raise last_exc

class SupabaseDatabase:
    def __init__(self, url, key):
        self.client = create_client(url, key)

    def record_equity(self, equity, module="crypto"):
        # AUDITORÍA (07/09/2026, pedido del usuario): se agrega `module` --
        # antes equity_history era una sola serie global que en la práctica
        # solo actualizaba cripto (close_trade_with_outcome más abajo). El
        # usuario pidió una serie de equity POR MÓDULO (cripto/clima/
        # Polymarket/MLB), cada una arrancando en $100 -- ver migración
        # add_module_to_equity_history (agrega la columna + rescala el
        # historial de cripto de base 10000 a base 100) y los métodos
        # apply_binary_signal_pnl/apply_r_multiple_pnl más abajo, que son
        # los que alimentan las series de clima/Polymarket/MLB.
        _with_retry(lambda: self.client.table("equity_history").insert({"ts": _now_iso(), "equity": equity, "module": module}).execute())

    def equity_reset_ts(self, module="crypto"):
        """NUEVO (16/12/2026): corte de reset de equity vigente para `module`.

        Antes era SOLO una constante en config.py (y otra copia en route.js
        del dashboard): cada reset exigía editar y desplegar los dos. Ahora el
        dashboard puede reiniciar la base del drawdown escribiendo
        bot_state["equity_reset_ts_<module>"] (ISO-8601). Rige el más reciente
        entre ese valor y Config.equity_reset_ts(module), así que sin la clave
        todo se comporta exactamente igual que antes. Nunca lanza.
        """
        base = Config.equity_reset_ts(module)
        try:
            raw = self.get_state(f"equity_reset_ts_{module}", None)
            if raw and datetime.fromisoformat(raw) > datetime.fromisoformat(base):
                return raw
        except Exception:
            pass
        return base

    def peak_equity(self, module="crypto"):
        # NUEVO (28/09/2026, pedido del usuario): el "máximo histórico" ya
        # no mira nada anterior a Config.EQUITY_RESET_TS. El kill switch de
        # cripto (update_equity_and_check_kill_switch) usa este peak, y tras
        # el reset a $20 el pico previo ($25.92) daba 22.85% de drawdown y
        # frenaba el bot en el primer ciclo.
        res = _with_retry(lambda: self.client.table("equity_history").select("equity").eq("module", module).gte("ts", self.equity_reset_ts(module)).order("equity", desc=True).limit(1).execute())
        return res.data[0]["equity"] if res.data else None

    def peak_equity_window(self, module="crypto", days=7.0):
        """
        NUEVO (15/09/2026, pedido del usuario): equivalente de peak_equity()
        pero limitado a los últimos `days` días -- ver AUDITORÍA larga en
        MAX_DRAWDOWN_WINDOW_DAYS (config.py) sobre por qué el gate de
        drawdown de risk_manager.check() necesita esto en vez del máximo
        histórico (se quedaba trabado para siempre una vez cruzado el 8%).
        Fallback a peak_equity() (sin ventana) si por lo que sea la
        consulta con filtro de fecha no devuelve filas -- mismo criterio
        de "nunca romper el chequeo de riesgo por un dato faltante" que ya
        usa el resto de esta clase.
        """
        # NUEVO (27/09/2026): el corte de la ventana nunca es anterior a
        # Config.EQUITY_RESET_TS -- ver comentario ahí. Si la ventana no
        # devuelve filas, el fallback también respeta el reset (antes caía
        # a peak_equity() histórico, que sí incluía el peak previo).
        window_cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        reset_ts = datetime.fromisoformat(self.equity_reset_ts(module))
        cutoff = max(window_cutoff, reset_ts).isoformat()
        res = _with_retry(lambda: self.client.table("equity_history").select("equity").eq("module", module).gte("ts", cutoff).order("equity", desc=True).limit(1).execute())
        if res.data:
            return res.data[0]["equity"]
        res = _with_retry(lambda: self.client.table("equity_history").select("equity").eq("module", module).gte("ts", reset_ts.isoformat()).order("equity", desc=True).limit(1).execute())
        return res.data[0]["equity"] if res.data else None

    def last_equity(self, module="crypto"):
        """Último equity registrado (no el pico histórico) PARA ESE MÓDULO.
        Es el que hay que usar como base para aplicar el P&L de un trade
        que se acaba de cerrar en ese mismo módulo."""
        res = _with_retry(lambda: self.client.table("equity_history").select("equity").eq("module", module).order("ts", desc=True).limit(1).execute())
        return res.data[0]["equity"] if res.data else None

    def recent_equity_returns(self, module="crypto", limit=100):
        """Ver recent_equity_returns en db.py (misma lógica, esta es la
        variante Supabase)."""
        res = _with_retry(lambda: self.client.table("equity_history").select("equity").eq("module", module).order("ts", desc=True).limit(limit + 1).execute())
        equities = [r["equity"] for r in reversed(res.data or [])]
        returns = []
        for i in range(1, len(equities)):
            prev = equities[i - 1]
            if prev and prev > 0:
                returns.append((equities[i] - prev) / prev)
        return returns

    def apply_binary_signal_pnl(self, module, my_prob, market_price, outcome, exit_price=None,
                                 signal_id=None, signal_table=None, drawdown_mult=1.0,
                                 min_stake_usd=None, default_equity=20.0):
        """
        NUEVO (07/09/2026, pedido del usuario): simula el equity de un
        módulo de mercados binarios (clima, MLB -- ambos con my_prob/
        market_price ya armados sobre el lado comprado).

        outcome esperado: "yes"/"win" (ganó el lado comprado), "no"/"loss"
        (perdió), "stop" (salida anticipada a `exit_price`, ver
        WEATHER_MLB_STOP_LOSS_PCT en config.py), "void"/cualquier otro
        (sin P&L real -- partido cancelado o similar, no mueve el equity
        pero tampoco rompe si se llama).

        DECISIÓN (27/09/2026, pedido del usuario): ½ Kelly retirado -- ver
        MAX_KELLY_STAKE_PCT en config.py y calculate_stake() en
        risk_manager.py para el motivo completo (sensibilidad a
        calibración, sesgo confirmado en el bucket 40-50% de MLB, blowup
        de $482,209 a $8,651). El tamaño ahora es riesgo fijo % + piso +
        techo, mismo esquema que cripto/Polymarket: p_risk_pct ya viene
        con Config.RISK_PCT_PER_TRADE multiplicado por `drawdown_mult`
        (throttle de drawdown por módulo, ver drawdown_risk_multiplier()
        en risk_manager.py -- antes solo lo tenía cripto, ahora se calcula
        también para MLB/clima/Polymarket en cada call-site). `my_prob` ya
        no se usa para el tamaño, se mantiene en la firma solo para no
        romper los call-sites existentes (mlb/weather en app.py).

        Si se pasan signal_id/signal_table (la fila ya resuelta en
        weather_signals/mlb_signals), guarda stake_dollars/pnl_dollars en
        esa fila -- informativo: si falla, no debe tumbar el tracking de
        equity (que ya corre dentro de _safe_apply_pnl en app.py).

        Devuelve el nuevo equity del módulo.

        AUDITORÍA (13/09/2026): default bajado de 100.0 a 20.0 -- pedido del
        usuario de que todos los módulos arranquen en $20.
        """
        # FIX (18/09/2026, auditoría): el cálculo completo (stake, pnl) se
        # hace en la función de Postgres apply_binary_signal_pnl (ver
        # migración replace_kelly_fixed_risk_position_sizing) dentro del
        # mismo pg_advisory_xact_lock que el select+insert, para que dos
        # señales del mismo módulo resolviendo casi al mismo segundo no
        # calculen su stake contra el MISMO equity viejo.
        risk_pct = Config.RISK_PCT_PER_TRADE * drawdown_mult
        result = _with_retry(lambda: self.client.rpc("apply_binary_signal_pnl", {
            "p_module": module,
            "p_my_prob": my_prob,
            "p_market_price": market_price,
            "p_outcome": outcome,
            "p_exit_price": exit_price,
            "p_risk_pct": risk_pct,
            # NUEVO (17/12/2026): Kalshi pasa su propio piso (KALSHI_MIN_STAKE_USD);
            # el resto de los módulos no pasa nada y sigue con Config.MIN_STAKE_USD.
            "p_min_stake_usd": Config.MIN_STAKE_USD if min_stake_usd is None else min_stake_usd,
            "p_hard_cap_pct": Config.HARD_CAP_PCT,
            "p_default": float(default_equity),
        }).execute())
        data = result.data or {}
        new_equity, stake, pnl = data.get("new_equity"), data.get("stake", 0.0), data.get("pnl", 0.0)

        if signal_id is not None and signal_table is not None:
            try:
                self.client.table(signal_table).update({
                    "stake_dollars": round(stake, 2),
                    "pnl_dollars": round(pnl, 2),
                }).eq("id", signal_id).execute()
            except Exception:
                pass  # tracking secundario (ver docstring) -- nunca debe romper la resolución real

        return new_equity

    def apply_r_multiple_pnl(self, module, r_multiple, risk_pct=1.0, signal_id=None, signal_table=None,
                              drawdown_mult=1.0):
        """
        NUEVO (07/09/2026, pedido del usuario): equivalente de
        apply_binary_signal_pnl() para Polymarket genérico, que no arma
        una probabilidad de fundamentos (`my_prob`) sino un plan de
        entrada/target/stop -- se reusa el mismo esquema de riesgo fijo
        por operación que cripto/MLB/clima (RISK_PCT_PER_TRADE, default
        1.0% -- ver config.py): se arriesga ese % del equity del módulo
        por señal, y el resultado (r_multiple, ya calculado igual que en
        polymarket_stats_summary/polymarket_recent_history) determina la
        ganancia o pérdida real. Arranca en $20 si el módulo no tiene
        historial todavía.

        DECISIÓN (27/09/2026, pedido del usuario): se agregan piso
        (Config.MIN_STAKE_USD) y techo absoluto (Config.HARD_CAP_PCT) --
        antes Polymarket no tenía ninguno de los dos, mismo hueco que
        cripto (ver calculate_stake() en risk_manager.py). `drawdown_mult`
        extiende a Polymarket el throttle de drawdown que antes solo tenía
        cripto -- se multiplica contra `risk_pct` antes de mandarlo a la
        RPC.

        FIX (15/09/2026, pedido del usuario): a diferencia de
        apply_binary_signal_pnl (clima/MLB), esta función nunca guardaba
        stake_dollars/pnl_dollars en la fila resuelta -- el historial de
        Polymarket en el dashboard solo mostraba R-múltiplo/% de retorno,
        nunca el monto apostado ni lo ganado/perdido en $, a diferencia
        del historial de MLB. Se agrega el mismo guardado opcional por
        signal_id/signal_table (mismo criterio: informativo, si falla no
        debe tumbar el tracking real de equity).
        """
        # FIX (18/09/2026, auditoría): mismo cambio que en
        # apply_binary_signal_pnl -- el cálculo (risk_amount, pnl) se hace
        # en la función de Postgres apply_r_multiple_pnl bajo el mismo
        # pg_advisory_xact_lock, para que el % de riesgo se calcule contra
        # el equity ya actualizado y no uno leído afuera del lock.
        effective_risk_pct = risk_pct * drawdown_mult
        result = _with_retry(lambda: self.client.rpc("apply_r_multiple_pnl", {
            "p_module": module,
            "p_r_multiple": r_multiple,
            "p_risk_pct": effective_risk_pct,
            "p_min_stake_usd": Config.MIN_STAKE_USD,
            "p_hard_cap_pct": Config.HARD_CAP_PCT,
            "p_default": 20.0,
        }).execute())
        data = result.data or {}
        new_equity, risk_amount, pnl = data.get("new_equity"), data.get("stake", 0.0), data.get("pnl", 0.0)

        if signal_id is not None and signal_table is not None:
            try:
                self.client.table(signal_table).update({
                    "stake_dollars": round(risk_amount, 2),
                    "pnl_dollars": round(pnl, 2),
                }).eq("id", signal_id).execute()
            except Exception:
                pass  # tracking secundario (ver docstring) -- nunca debe romper la resolución real

        return new_equity

    def settle_polymarket_paper(self, signal_id, stake, pnl):
        """Guarda el resultado real en $ de un fill paper y lo suma al equity del módulo.

        Primero la fila (es lo que leen las estadísticas); después el equity, vía la función
        de migrations/polymarket_apply_fill_pnl.sql (atómica)."""
        _with_retry(lambda: self.client.table("polymarket_signals").update(
            {"stake_dollars": round(stake, 4), "pnl_dollars": round(pnl, 4)}).eq("id", signal_id).execute())
        try:
            # Sin _with_retry: un reintento tras un timeout podría sumar dos veces.
            self.client.rpc("apply_fill_pnl", {"p_module": "polymarket", "p_pnl": pnl, "p_default": 20.0}).execute()
        except Exception as e:
            log.warning("[equity] no se pudo sumar el fill paper %s: %s", signal_id, e)
            self.record_equity_sync_failure("polymarket", "apply_fill_pnl", e, signal_id, "polymarket_signals")

    def record_equity_sync_failure(self, module, fn_name, error, signal_id=None, signal_table=None):
        """
        NUEVO (22/09/2026, pedido del usuario): hasta ahora, si
        apply_binary_signal_pnl/apply_r_multiple_pnl tiraban excepción
        dentro de _safe_apply_pnl (app.py), lo único que quedaba era un
        print() en los logs de Vercel -- efímeros y solo visibles si
        alguien los está mirando en el momento exacto. Encontramos un caso
        real (11/09/2026, ventana 04:00-10:45 UTC) donde el RPC completo
        falló para 6 señales de MLB sin dejar rastro en equity_history ni
        en mlb_signals.stake_dollars/pnl_dollars -- se detectó recién el
        22/09 revisando manualmente. Esta tabla (equity_sync_failures) es
        el registro persistente y consultable de esos fallos.

        Igual que apply_binary_signal_pnl/apply_r_multiple_pnl, esto es
        tracking secundario: si el insert acá adentro falla, no debe
        romper nada más arriba (se llama ya dentro de un except en
        _safe_apply_pnl).
        """
        try:
            self.client.table("equity_sync_failures").insert({
                "module": module,
                "fn_name": fn_name,
                "signal_id": signal_id,
                "signal_table": signal_table,
                "error": str(error)[:2000],
            }).execute()
        except Exception:
            pass  # ver docstring -- esto es el propio mecanismo de "no romper nada", no puede fallar hacia arriba

    def current_exposure_pct(self, equity):
        cutoff = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        res = _with_retry(lambda: self.client.table("decisions").select("plan_detail").in_("decision", ["approved", "auto_executed"]).gte("ts", cutoff).execute())
        total_risk = sum((row.get("plan_detail") or {}).get("risk_amount", 0.0) for row in res.data or [])
        return (total_risk / equity) * 100 if equity > 0 else 0.0

    def get_state(self, key, default=None):
        res = _with_retry(lambda: self.client.table("bot_state").select("value").eq("key", key).execute())
        return res.data[0]["value"] if res.data else default

    def set_state(self, key, value):
        _with_retry(lambda: self.client.table("bot_state").upsert({"key": key, "value": str(value)}).execute())

    def log_decision(self, symbol, signal, risk_report, plan, decision, order_detail=None):
        # RESTAURADO (17/09/2026): este return se había agregado en 87675b9
        # y se perdió en 1392ff3 ("Refactor log_decision and clean up code")
        # -- el mismo commit que borró record_mlb_price_snapshot,
        # get_recent_stopped_mlb_signals_for_shadow y
        # record_weather_candidates (ver auditoría del 17/09 más abajo).
        # Sin este return, decision_id llegaba siempre None a add_open_trade
        # -- pero como add_open_trade tampoco aceptaba ese parámetro (ver
        # 2/3 más abajo), el síntoma real en producción no era un None
        # silencioso sino un 500 (TypeError: unexpected keyword argument)
        # en cada /api/cycle que abría posición, desde que fa74935 volvió a
        # agregar decision_id=decision_id en las llamadas de app.py sin
        # saber que este lado ya estaba roto.
        #
        # Devuelve el id de la fila insertada -- Supabase devuelve la fila
        # completa por default en un insert (representation), así que no
        # hace falta un SELECT aparte. El caller usa este id como
        # decision_id al abrir la posición en open_trades, para poder
        # vincular "por qué" (bitácora) con "qué pasó" (historial de
        # trades) en el dashboard.
        res = _with_retry(lambda: self.client.table("decisions").insert({
            "ts": _now_iso(), "symbol": symbol,
            "signal_type": signal.get("type") if signal else None,
            "direction": signal.get("direction") if signal else None,
            "confidence": signal.get("confidence") if signal else None,
            "risk_pass": bool(risk_report["pass"]) if risk_report else None,
            "risk_detail": risk_report, "plan_detail": plan, "decision": decision, "order_detail": order_detail,
        }).execute())
        return res.data[0]["id"] if res.data else None

    def recent_decisions(self, limit=20):
        return self.client.table("decisions").select("*").order("ts", desc=True).limit(limit).execute().data

    def record_indicator_snapshot(self, symbol, snapshot):
        # 2026-09-12: se llama una vez POR SYMBOL dentro de un loop en run_cycle()
        # (app.py) -- mismo patrón de riesgo que tumbó polymarket_cycle, aunque
        # con SYMBOLS típicamente corto (2 por default). Retry por las dudas.
        _with_retry(lambda: self.client.table("indicator_snapshots").insert({
            "symbol": symbol, "ts": _now_iso(), "price": snapshot.get("price"), "rsi": snapshot.get("rsi"),
            "atr_pct": snapshot.get("atr_pct"), "volume_ratio": snapshot.get("volume_ratio"),
            "volatility": snapshot.get("volatility"), "momentum": snapshot.get("momentum"),
            "trend_align": snapshot.get("trend_align"), "trend_bias": snapshot.get("trend_bias"),
        }).execute())

    def prune_telemetry(self, snapshot_days=30, notify_days=14):
        """Retención de telemetría (ver prune_telemetry() en schema.sql): borra
        indicator_snapshots viejos y claves poly_notify_* vencidas de bot_state."""
        res = _with_retry(lambda: self.client.rpc("prune_telemetry", {
            "p_snapshot_days": snapshot_days, "p_notify_days": notify_days, "p_dry_run": False,
        }).execute())
        return res.data

    def record_indicator_snapshots(self, snapshots):
        """AUDITORÍA (12/09/2026): run_cycle() en app.py llamaba a
        record_indicator_snapshot() una vez POR SYMBOL dentro del loop --
        con SYMBOLS largo (8 en producción, no los 2 del default) eso son
        8 POST secuenciales a Supabase por invocación, ~0.4-0.6s cada uno
        SIN contar reintentos si Supabase tiene un 504 transitorio en medio
        (ver logs de Vercel/Supabase del 12/09, timeout de la función a los
        25s con exactamente ese patrón: 8 inserts uno por uno al final del
        ciclo). Este método reemplaza esas N llamadas por UNA sola con un
        insert de lista (soportado nativamente por PostgREST/supabase-py),
        recibiendo `snapshots` como la misma lista de tuplas (symbol,
        snapshot) que run_cycle() ya arma para _maybe_send_heartbeat(). No
        elimina el riesgo de que un 504 puntual de Supabase tumbe el ciclo,
        pero sí baja de N round-trips a 1 el costo fijo de esta parte del
        presupuesto de 25s. record_indicator_snapshot() (singular) se deja
        intacto por compatibilidad con cualquier otro caller futuro."""
        if not snapshots:
            return
        rows = [{
            "symbol": symbol, "ts": _now_iso(), "price": snapshot.get("price"), "rsi": snapshot.get("rsi"),
            "atr_pct": snapshot.get("atr_pct"), "volume_ratio": snapshot.get("volume_ratio"),
            "volatility": snapshot.get("volatility"), "momentum": snapshot.get("momentum"),
            "trend_align": snapshot.get("trend_align"), "trend_bias": snapshot.get("trend_bias"),
        } for symbol, snapshot in snapshots]
        # FIX (15/12/2026): una sola fila con NaN/inf (p. ej. volume_ratio con
        # volumen 0 en un par poco líquido) hacía fallar el insert batch
        # ENTERO -- los 14 símbolos quedaban viejos a la vez sin más rastro
        # que el campo `errors` de una respuesta 200. Ahora: (1) NaN/inf ->
        # None, y (2) si el batch igual falla, se reintenta fila por fila para
        # que una fila mala no se lleve las demás.
        rows = [_sanitize_row(r) for r in rows]
        try:
            _with_retry(lambda: self.client.table("indicator_snapshots").insert(rows).execute())
        except Exception as batch_err:
            saved, failed = 0, []
            for r in rows:
                try:
                    _with_retry(lambda r=r: self.client.table("indicator_snapshots").insert(r).execute())
                    saved += 1
                except Exception as row_err:
                    failed.append(f"{r.get('symbol')}: {row_err}")
            if saved == 0:
                raise batch_err
            if failed:
                raise RuntimeError(f"snapshots parciales ({saved}/{len(rows)}): " + "; ".join(failed))

    def count_open_trades_by_direction(self, direction):
        res = _with_retry(lambda: self.client.table("open_trades").select("id", count="exact").eq("direction", direction).execute())
        return res.count or 0

    def get_open_trades(self):
        res = _with_retry(lambda: self.client.table("open_trades").select("*").execute())
        return res.data or []

    def has_open_trade_for_symbol(self, symbol):
        res = _with_retry(lambda: self.client.table("open_trades").select("id", count="exact").eq("symbol", symbol).limit(1).execute())
        return (res.count or 0) > 0

    # AUDITORÍA (08/09/2026): setup_type/confidence/score agregados como
    # kwargs opcionales (compatibilidad con callers viejos) para poder
    # desglosar resultados por tipo de setup -- ver stats_by_dimension() y
    # analyze_crypto_setups.py. Se propagan a closed_trades al cerrar (ver
    # close_trade_with_outcome de acá abajo).
    def add_open_trade(self, symbol, direction, entry_price, stop_price, target_price, position_size,
                        order_id=None, stop_distance=None, setup_type=None, confidence=None, score=None,
                        decision_id=None, stake_dollars=None, btc_bias=None, btc_momentum=None):
        # RESTAURADO (17/09/2026): decision_id/stake_dollars se habían
        # agregado en 87675b9 y se perdieron en 1392ff3 (ver nota en
        # log_decision) -- app.py seguía (y sigue) llamando a este método
        # con esos kwargs en los 4 call sites, así que sin esto CUALQUIER
        # apertura de posición de cripto tiraba 500 (TypeError: unexpected
        # keyword argument 'decision_id'), confirmado en runtime logs de
        # Vercel del 17/09 18:41 UTC.
        if stop_distance is None:
            stop_distance = abs(entry_price - stop_price)
        try:
            # 2026-09-12: _with_retry solo reintenta 504/502/503/timeout --
            # una violación de unicidad (23505, ver abajo) no matchea esos
            # marcadores y se re-lanza de inmediato, así que el manejo de
            # duplicados sigue funcionando igual.
            # NUEVO (19/12/2026): btc_bias/btc_momentum (régimen de BTC al entrar) y los extremos
            # de precio (max_price/min_price, arrancan en la entrada) para medir MFE/MAE al
            # cerrar. Si la migración de esas columnas aún no está aplicada se reintenta sin ellas:
            # NUNCA debe fallar la apertura de una posición por un dato de auditoría.
            extra = {"btc_bias": btc_bias, "btc_momentum": btc_momentum,
                     "max_price": entry_price, "min_price": entry_price}
            base = {
                "symbol": symbol, "direction": direction, "entry_price": entry_price, "current_stop": stop_price,
                "target_price": target_price, "position_size": position_size, "order_id": order_id,
                "ts_opened": _now_iso(), "stop_distance": stop_distance,
                "setup_type": setup_type, "confidence": confidence, "score": score,
                # NUEVO (16/09/2026, pedido del usuario): decision_id vincula
                # esta posición con la fila de `decisions` que la originó, y
                # stake_dollars guarda el monto realmente arriesgado (mismo
                # risk_amount que ya se calculaba en risk_manager.check() y
                # vivía solo de paso en plan_detail) -- ambos se copian a
                # closed_trades al cerrar (ver close_trade_with_outcome) para
                # poder armar un historial reciente de Cripto igual al de
                # los demás módulos, con el motivo de la decisión a mano.
                "decision_id": decision_id, "stake_dollars": stake_dollars,
            }
            try:
                _with_retry(lambda: self.client.table("open_trades").insert({**base, **extra}).execute())
            except Exception as e1:
                msg1 = str(e1).lower()
                if ("column" in msg1 or "pgrst204" in msg1) and not ("duplicate" in msg1 or "23505" in msg1):
                    _with_retry(lambda: self.client.table("open_trades").insert(base).execute())
                else:
                    raise
            return True
        except Exception as e:
            # FIX (auditoría 02/09/2026): uq_open_trades_symbol (schema.sql)
            # es el refuerzo a nivel DB de has_open_trade_for_symbol() -- ese
            # chequeo es un SELECT-then-INSERT sin lock, así que dos
            # invocaciones casi simultáneas de /api/cycle podrían ambas
            # pasarlo antes de insertar. Si la causa del error es justo la
            # violación de unicidad (código 23505 de Postgres), es el caso
            # esperado de "otra invocación ya abrió esto" -- se traga acá en
            # vez de devolver un 500, porque la posición real ya quedó
            # registrada por la otra invocación. Cualquier otro error de
            # inserción sí se re-lanza.
            code = getattr(e, "code", None) or (e.args[0].get("code") if e.args and isinstance(e.args[0], dict) else None)
            if code == "23505" or "duplicate key" in str(e).lower() or "uq_open_trades_symbol" in str(e).lower():
                return False
            raise

    def update_trade_extremes(self, trade_id, max_price, min_price):
        """NUEVO (19/12/2026): guarda los precios máximo y mínimo vistos desde la apertura (se llama
        solo cuando uno de los dos cambia). Con eso se calcula MFE/MAE al cerrar."""
        _with_retry(lambda: self.client.table("open_trades").update(
            {"max_price": max_price, "min_price": min_price}).eq("id", trade_id).execute())

    def count_crypto_entries_since(self, since_iso):
        """NUEVO (19/12/2026): aperturas de cripto desde `since_iso` (posiciones abiertas + ya cerradas)."""
        o = _with_retry(lambda: self.client.table("open_trades").select("id", count="exact").gte("ts_opened", since_iso).limit(1).execute())
        c = _with_retry(lambda: self.client.table("closed_trades").select("id", count="exact").gte("ts_opened", since_iso).limit(1).execute())
        return (o.count or 0) + (c.count or 0)

    def update_trade_stop(self, trade_id, new_stop_price, new_order_id=None):
        # 2026-09-12: llamado una vez POR POSICIÓN ABIERTA dentro del loop de
        # PositionManager.manage_open_positions() -- mismo patrón de riesgo
        # que polymarket_cycle si hay varias posiciones abiertas a la vez.
        update = {"current_stop": new_stop_price}
        if new_order_id is not None:
            update["order_id"] = new_order_id
        _with_retry(lambda: self.client.table("open_trades").update(update).eq("id", trade_id).execute())

    def close_trade_with_outcome(self, trade, exit_price, outcome):
        """Devuelve (r_multiple, pnl_dollars) — o (False, None) si la fila
        ya no estaba (otro handler la cerró primero). AUDITORÍA (11/09/2026):
        ver mismo cambio y motivo en db.py."""
        deleted = _with_retry(lambda: self.client.table("open_trades").delete().eq("id", trade["id"]).execute())
        if not deleted.data:
            return False, None
        entry, direction, stop_distance = trade["entry_price"], trade["direction"], trade.get("stop_distance")
        r_multiple = ((exit_price - entry) / stop_distance) * (1 if direction == "LONG" else -1) if stop_distance else None

        # RESTAURADO (17/09/2026): este bloque completo (decision_id/
        # stake_dollars/pnl_dollars copiados a closed_trades) se había
        # agregado en 87675b9 y se perdió en 1392ff3 (ver nota en
        # log_decision más arriba) -- pnl_dollars se calculaba más abajo
        # SOLO para mover el equity, sin persistirse en la fila (mismo bug
        # que ya se había corregido en Polymarket/MLB/Clima el 15/09/2026).
        # Se calcula acá arriba, antes del insert, para poder guardarlo
        # junto con decision_id/stake_dollars copiados desde open_trades
        # (get_open_trades hace SELECT *, así que ya vienen en `trade` si
        # la columna existe).
        pnl_dollars = None
        position_size = trade.get("position_size")
        if position_size:
            sign = 1 if direction == "LONG" else -1
            pnl_dollars = (exit_price - entry) * position_size * sign

        closed_row = ({
            "symbol": trade["symbol"], "direction": direction, "entry_price": entry, "exit_price": exit_price,
            "outcome": outcome, "r_multiple": r_multiple, "ts_opened": trade["ts_opened"], "ts_closed": _now_iso(),
            # AUDITORÍA (08/09/2026): copiados desde open_trades (get_open_trades
            # hace SELECT *, así que ya vienen en `trade` si la columna existe).
            "setup_type": trade.get("setup_type"), "confidence": trade.get("confidence"), "score": trade.get("score"),
            "decision_id": trade.get("decision_id"), "stake_dollars": trade.get("stake_dollars"),
            "pnl_dollars": round(pnl_dollars, 2) if pnl_dollars is not None else None,
        })
        # NUEVO (19/12/2026): MFE/MAE en R (cuánto llegó a ganar / a perder antes de cerrar, medido en
        # múltiplos del riesgo inicial) y régimen de BTC al entrar. Los extremos vienen de los precios
        # observados en cada revisión (cada ~5 min), así que subestiman levemente las puntas intravela.
        mfe_r = mae_r = None
        max_p, min_p = trade.get("max_price"), trade.get("min_price")
        if stop_distance and max_p is not None and min_p is not None:
            hi, lo = max(max_p, exit_price, entry), min(min_p, exit_price, entry)
            if direction == "LONG":
                mfe_r, mae_r = (hi - entry) / stop_distance, (entry - lo) / stop_distance
            else:
                mfe_r, mae_r = (entry - lo) / stop_distance, (hi - entry) / stop_distance
        audit = {"mfe_r": round(mfe_r, 3) if mfe_r is not None else None,
                 "mae_r": round(mae_r, 3) if mae_r is not None else None,
                 "max_price": max_p, "min_price": min_p,
                 "btc_bias": trade.get("btc_bias"), "btc_momentum": trade.get("btc_momentum")}
        try:
            _with_retry(lambda: self.client.table("closed_trades").insert({**closed_row, **audit}).execute())
        except Exception as e1:
            msg1 = str(e1).lower()
            if "column" in msg1 or "pgrst204" in msg1:   # migración pendiente: se guarda sin los datos de auditoría
                _with_retry(lambda: self.client.table("closed_trades").insert(closed_row).execute())
            else:
                raise

        # NUEVO: aplicar el P&L realizado al equity simulado. Sin esto, el
        # equity de modo papel se quedaba pegado en el pico histórico sin
        # importar el resultado de los trades cerrados (ver auditoría).
        # AUDITORÍA (07/09/2026): base bajada de 10000.0 a 100.0 -- pedido
        # del usuario de arrancar el equity de cripto en $100 (el historial
        # ya existente en Supabase se rescaló x0.01 en la misma migración
        # que baja este default, para que la curva completa siga siendo
        # consistente con la nueva base).
        # AUDITORÍA (13/09/2026): base bajada otra vez, de 100.0 a 20.0 --
        # pedido del usuario de unificar los 4 módulos (cripto, MLB, clima,
        # Polymarket) en la misma base de $20. Historial completo de
        # equity_history (los 4 módulos) rescalado x0.2 en la misma migración.
        # (pnl_dollars ya se calculó arriba, antes del insert, para poder
        # persistirlo en la fila -- acá solo se usa para mover el equity.)
        if pnl_dollars is not None:
            # FIX (18/09/2026, auditoría): last_equity() (lectura) + record_equity()
            # (escritura) por separado no era atómico -- dos trades cerrando casi
            # al mismo segundo podían leer el mismo last_equity y el que escribe
            # segundo pisaba el pnl_dollars del primero en la curva de equity
            # (closed_trades quedaba bien, solo el gráfico se desincronizaba).
            # increment_equity() es una función de Postgres (ver migración
            # add_increment_equity_atomic) que hace el select+insert en una sola
            # transacción con pg_advisory_xact_lock, serializando por módulo.
            _with_retry(lambda: self.client.rpc(
                "increment_equity", {"p_module": "crypto", "p_delta": pnl_dollars, "p_default": 20.0}
            ).execute())

        return r_multiple, pnl_dollars

    def stats_summary(self, since_ts=None):
        """
        FIX (08/09/2026, mismo criterio que dashboard/app/api/data/route.js
        computeStats() y db.py stats_summary()/stats_by_dimension()):
        ganador se define por el SIGNO de r_multiple, no por
        outcome=="target" -- un trade que sale por trailing stop en verde
        (outcome="stop", r_multiple>0) es una victoria real. Con el
        criterio viejo, contarlo como derrota subestimaba win_rate Y
        profit_factor (quedaba afuera de ambas bolsas).
        """
        query = self.client.table("closed_trades").select("outcome,r_multiple")
        if since_ts is not None:
            query = query.gte("ts_closed", since_ts)
        rows = [r for r in query.execute().data or [] if r.get("r_multiple") is not None]
        n = len(rows)
        if n == 0:
            return {"n": 0, "win_rate": None, "expectancy_r": None, "profit_factor": None}
        wins = [r["r_multiple"] for r in rows if r["r_multiple"] > 0]
        losses = [r["r_multiple"] for r in rows if r["r_multiple"] < 0]
        gross_win, gross_loss = sum(wins), abs(sum(losses))
        return {"n": n, "win_rate": len(wins) / n * 100, "expectancy_r": sum(r["r_multiple"] for r in rows) / n, "profit_factor": (gross_win / gross_loss) if gross_loss > 0 else None}

    # AUDITORÍA (08/09/2026): equivalente de stats_by_dimension (db.py) para
    # el backend de producción (Supabase) -- desglosa win rate/expectancy/
    # profit factor por symbol, setup_type o confidence (ver
    # analyze_crypto_setups.py). Mismo criterio de ganador por signo de
    # r_multiple que stats_summary() de acá arriba.
    def stats_by_dimension(self, field, since_ts=None):
        query = self.client.table("closed_trades").select(f"{field},outcome,r_multiple")
        if since_ts is not None:
            query = query.gte("ts_closed", since_ts)
        rows = [r for r in query.execute().data or [] if r.get("r_multiple") is not None]
        by_group = {}
        for r in rows:
            key = r.get(field) if r.get(field) is not None else "(sin dato)"
            by_group.setdefault(key, []).append(r)
        result = {}
        for key, trades in by_group.items():
            n = len(trades)
            wins = [t["r_multiple"] for t in trades if t["r_multiple"] > 0]
            gross_win = sum(t["r_multiple"] for t in trades if t["r_multiple"] > 0)
            gross_loss = abs(sum(t["r_multiple"] for t in trades if t["r_multiple"] < 0))
            result[key] = {
                "n": n,
                "win_rate": len(wins) / n * 100,
                "expectancy_r": sum(t["r_multiple"] for t in trades) / n,
                "total_r": sum(t["r_multiple"] for t in trades),
                "profit_factor": (gross_win / gross_loss) if gross_loss > 0 else None,
            }
        return result

    def record_polymarket_signal(
        self,
        condition_id,
        question,
        direction,
        token_id,
        entry,
        target,
        stop,
        score=None,
        confidence=None,
        opportunity_score=None,
        fee_details=None,
        is_paper=True,
        stake_dollars=None,
        shares=None,
        fill_price=None,
        execution_mode=None,
    ):
        row = {
            "condition_id": condition_id,
            "question": question,
            "direction": direction,
            "token_id": token_id,
            "entry": entry,
            "target": target,
            "stop": stop,
            "score": score,
            "confidence": confidence,
            "opportunity_score": opportunity_score,
            "ts_signaled": _now_iso(),
            "max_price_seen": entry,
            "min_price_seen": entry,
            "is_paper": 1 if is_paper else 0,
            "stake_dollars": stake_dollars,
            "shares": shares,
            "fill_price": fill_price,
            "execution_mode": execution_mode,
        }
        extra = {}
        if fee_details:
            extra = {k: v for k, v in {"fee_rate_r": fee_details.get("rate"), "fee_exponent": fee_details.get("exponent"), "taker_base_fee_bps": fee_details.get("taker_base_fee_bps")}.items() if v is not None}
        # NUEVO (23/12/2026): campos de auditoría (comisión del mercado, extremos de precio). Si falta
        # alguna migración se reintenta con menos campos: la señal NUNCA se pierde por un dato de auditoría.
        # NUEVO (01/01/2027): is_paper / stake / shares / fill — mismos reintentos si la migración
        # polymarket_paper_is_paper.sql aún no se aplicó en Supabase.
        audit_cols = (
            "fee_rate_r", "fee_exponent", "taker_base_fee_bps", "max_price_seen", "min_price_seen",
            "is_paper", "stake_dollars", "shares", "fill_price", "execution_mode",
        )
        paper_cols = ("is_paper", "stake_dollars", "shares", "fill_price", "execution_mode")
        base = {k: v for k, v in row.items() if k not in ("max_price_seen", "min_price_seen", *paper_cols)}
        row_no_paper = {k: v for k, v in row.items() if k not in paper_cols}
        attempts = []
        if extra:
            attempts.append({**row, **extra})
        attempts += [row, row_no_paper, base]
        for i, payload in enumerate(attempts):
            try:
                _with_retry(lambda payload=payload: self.client.table("polymarket_signals").insert(payload).execute())
                return
            except Exception as e:
                if i == len(attempts) - 1 or not any(c in str(e) for c in audit_cols):
                    raise

    def update_polymarket_price_extremes(self, signal_id, max_price=None, min_price=None):
        """NUEVO (23/12/2026): guarda el máximo/mínimo de punto medio visto mientras la señal está
        abierta (para backtestear reglas de asegurar ganancia). Auditoría: nunca lanza."""
        patch = {}
        if max_price is not None:
            patch["max_price_seen"] = max_price
        if min_price is not None:
            patch["min_price_seen"] = min_price
        if not patch:
            return
        try:
            _with_retry(lambda: self.client.table("polymarket_signals").update(patch).eq("id", signal_id).execute())
        except Exception as e:
            import logging
            logging.getLogger(__name__).info("No se pudo guardar extremos de precio de la señal %s: %s", signal_id, e)

    def get_open_polymarket_signals(self, is_paper=None):
        def _q():
            q = self.client.table("polymarket_signals").select("*").is_("outcome", "null")
            if is_paper is True:
                q = q.neq("is_paper", 0)
            elif is_paper is False:
                q = q.eq("is_paper", 0)
            return q.execute()
        try:
            res = _with_retry(_q)
            return res.data or []
        except Exception:
            # Sin columna is_paper todavía: devolver todas las abiertas
            res = _with_retry(lambda: self.client.table("polymarket_signals").select("*").is_("outcome", "null").execute())
            return res.data or []

    def count_open_polymarket_positions(self, is_paper=None):
        """Solo posiciones con fill: las rechazadas y las señales viejas no ocupan cupo."""
        modes = ("paper", "live") if is_paper is None else (("paper",) if is_paper else ("live",))
        rows = self.get_open_polymarket_signals()
        return sum(1 for r in rows if r.get("execution_mode") in modes)

    def resolve_polymarket_signal(self, signal_id, exit_price, outcome,
                                  observed_exit_price=None, observed_exit_bid=None):
        # 2026-09-12: llamado una vez POR SEÑAL ABIERTA dentro del loop de
        # check_open_signals() (polymarket_track_results.py) -- mismo patrón
        # de riesgo que tumbó polymarket_cycle.
        # NUEVO (19/12/2026): observed_exit_price / observed_exit_bid son el precio realmente
        # observado al detectar el cruce (solo auditoría; el P&L sigue usando exit_price). Si la
        # migración que agrega esas columnas aún no está aplicada, se reintenta sin ellas para
        # que NUNCA se pierda la resolución por un dato de auditoría.
        update = {"outcome": outcome, "exit_price": exit_price, "ts_resolved": _now_iso()}
        extra = {}
        if observed_exit_price is not None:
            extra["observed_exit_price"] = round(float(observed_exit_price), 4)
        if observed_exit_bid is not None:
            extra["observed_exit_bid"] = round(float(observed_exit_bid), 4)

        def run(payload):
            return _with_retry(lambda: self.client.table("polymarket_signals").update(payload).eq("id", signal_id).is_("outcome", "null").execute())

        try:
            res = run({**update, **extra})
        except Exception as e:
            if extra and "observed_exit" in str(e):
                res = run(update)
            else:
                raise
        return bool(res.data)

    def polymarket_stats_summary(self):
        rows = self.client.table("polymarket_signals").select("direction,entry,target,stop,outcome,exit_price").not_.is_("outcome", "null").execute().data or []
        n = len(rows)
        if n == 0:
            return {"n": 0, "win_rate": None, "expectancy_r": None}
        r_multiples, wins = [], 0
        for r in rows:
            stop_distance = abs(r["entry"] - r["stop"])
            if stop_distance <= 0: continue
            rm = (r["exit_price"] - r["entry"]) / stop_distance
            r_multiples.append(rm)
            if r["outcome"] == "target": wins += 1
        return {"n": n, "win_rate": wins / n * 100, "expectancy_r": sum(r_multiples) / len(r_multiples) if r_multiples else None}

    def polymarket_recent_history(self, limit=20):
        """
        Semana 3.5: Historial detallado de señales de Polymarket con métricas
        de rendimiento real (ganancias/pérdidas, R-múltiple, tiempo de resolución).
        """
        rows = self.client.table("polymarket_signals").select(
            "condition_id,question,direction,entry,target,stop,outcome,exit_price,ts_signaled,ts_resolved"
        ).not_.is_("outcome", "null").order("ts_resolved", desc=True).limit(limit).execute().data or []
        
        history = []
        for r in rows:
            stop_distance = abs(r["entry"] - r["stop"])
            r_multiple = None
            profit_loss = None
            profit_pct = None
            
            # FIX (06/09/2026): sin el signo por direction -- entry/target/
            # stop ya están expresados en el precio de la punta elegida
            # (YES o NO), siempre subiendo si gana. Este era justo el bug
            # que ya se había señalado (sin corregir) en el comentario de
            # fetch_live_resolved() en polymarket_compare_backtest_live.py:
            # invertía el R-múltiplo de TODAS las señales NO (~mitad del
            # historial), mostrando wins reales como pérdidas y viceversa
            # en /api/polymarket_history.
            if stop_distance > 0 and r["exit_price"] is not None:
                r_multiple = (r["exit_price"] - r["entry"]) / stop_distance
                
                # Calcular ganancia/pérdida en USD (asumiendo $100 de riesgo base)
                base_risk = 100.0  # Puedes ajustar esto según tu tamaño de posición real
                profit_loss = r_multiple * base_risk
                profit_pct = r_multiple * 100
            
            # Calcular tiempo hasta resolución
            time_to_resolve = None
            if r["ts_signaled"] and r["ts_resolved"]:
                try:
                    from datetime import datetime
                    ts_sig = datetime.fromisoformat(r["ts_signaled"].replace('Z', '+00:00'))
                    ts_res = datetime.fromisoformat(r["ts_resolved"].replace('Z', '+00:00'))
                    time_to_resolve = (ts_res - ts_sig).total_seconds() / 3600  # horas
                except:
                    pass
            
            history.append({
                "question": r["question"][:80] if r["question"] else "Sin pregunta",
                "direction": r["direction"],
                "outcome": r["outcome"],
                "entry": r["entry"],
                "exit_price": r["exit_price"],
                "target": r["target"],
                "stop": r["stop"],
                "r_multiple": r_multiple,
                "profit_loss": profit_loss,
                "profit_pct": profit_pct,
                "time_to_resolve_hours": time_to_resolve,
                "ts_resolved": r["ts_resolved"],
            })
        
        return history


    # NUEVO (08/09/2026, a pedido del usuario tras confirmar que la
    # hipótesis de sesgo horario en estimate_adjusted_high no se pudo
    # probar ni descartar con los datos existentes): target_date y
    # trajectory_slope_f_per_hr no se guardaban en ningún lado -- sin
    # ellos no había forma de reconstruir después de los hechos si el
    # error del modelo correlaciona con la pendiente de trayectoria real
    # al momento de la señal. Ambos ya se calculaban en
    # generate_weather_signal(), solo faltaba persistirlos. Ver también
    # resolve_weather_signal() más abajo para actual_high_f (el otro dato
    # que faltaba: el máximo real que terminó marcando el día).
    def record_weather_signal(self, condition_id, question, event_title, station_icao, my_prob, market_price, ev, center_estimate_f, sigma, yes_token_id, stop=None, target_date=None, trajectory_slope_f_per_hr=None):
        _with_retry(lambda: self.client.table("weather_signals").insert({"condition_id": condition_id, "question": question, "event_title": event_title, "station_icao": station_icao, "my_prob": my_prob, "market_price": market_price, "ev": ev, "center_estimate_f": center_estimate_f, "sigma": sigma, "yes_token_id": yes_token_id, "stop": stop, "target_date": target_date, "trajectory_slope_f_per_hr": trajectory_slope_f_per_hr, "ts_signaled": _now_iso()}).execute())

    def get_open_weather_signals(self):
        res = _with_retry(lambda: self.client.table("weather_signals").select("*").is_("outcome", "null").execute())
        return res.data or []

    def get_stopped_weather_condition_ids(self):
        """
        NUEVO (08/09/2026, evidencia real encontrada al retomar el audit de
        EV de clima): cada condition_id es un bucket puntual de un día
        específico -- una vez que se resolvió con "stop", ese día no va a
        volver a repetirse, así que no hace falta acotar por fecha. Se
        encontraron pares reales el 07/09 (misma pregunta, ej. "82-83°F
        NYC") comprados, parados, y comprados DE NUEVO más barato un par de
        horas después, parados otra vez -- el EV (my_prob/precio - 1) se
        infla solo cuando el precio de mercado cae más rápido que lo que
        el modelo actualiza my_prob entre ciclos, así que el bucket que
        acaba de derrumbarse se ve "más atractivo" en vez de correctamente
        menos probable. Un stop ya es la señal de que el mercado sabe algo
        que el modelo todavía no absorbió -- no se vuelve a entrar al
        mismo bucket ese día.
        """
        res = _with_retry(lambda: self.client.table("weather_signals").select("condition_id").eq("outcome", "stop").execute())
        return {r["condition_id"] for r in (res.data or [])}

    def count_weather_signals_for_event(self, station_icao, event_title):
        """
        NUEVO (07/09/2026, usuario reportó "compra varias veces al día
        para la misma ciudad a medida que sube la temperatura"): el guard
        de open_events en run_weather_cycle (app.py, 06/09/2026) evita
        tener DOS señales ABIERTAS a la vez para el mismo (estación,
        evento) -- pero no evita volver a abrir una señal nueva para el
        mismo (estación, evento) después de que la anterior ya se cerró
        (por el stop-loss agregado ayer, o por resolución completa). El
        precio de estos buckets se derrumba justo cuando el modelo
        "persigue" la temperatura real que sigue subiendo en la tarde
        (ver estimate_adjusted_high en weather_signal_engine.py) -- así
        que el patrón "abrir -> stop -> abrir el bucket de arriba -> stop
        -> abrir el de arriba..." puede repetirse varias veces el mismo
        día sin que el guard existente lo note, porque nunca hay dos
        señales abiertas AL MISMO TIEMPO.

        Esta cuenta es total (cualquier outcome, incluido abiertas) para
        poner un tope duro de intentos por (estación, evento) sin importar
        si siguen abiertas o ya se resolvieron.
        """
        res = _with_retry(lambda: (
            self.client.table("weather_signals")
            .select("id", count="exact")
            .eq("station_icao", station_icao)
            .eq("event_title", event_title)
            .execute()
        ))
        return res.count or 0

    def resolve_weather_signal(self, signal_id, outcome, exit_price=None, actual_high_f=None):
        # NUEVO (06/09/2026): exit_price opcional -- outcome="stop" lo pasa
        # (precio de salida anticipada, no siempre -100%), outcome="yes"/"no"
        # de una resolución completa normal no lo necesita (queda None).
        # NUEVO (08/09/2026): actual_high_f -- máximo real observado el día
        # que liquida el mercado, re-consultado a NWS en run_weather_track_results
        # (app.py) recién cuando el mercado cierra de verdad. Solo tiene
        # sentido para outcome "yes"/"no" (resolución completa del día);
        # un "stop" corta a mitad de día, así que ese valor todavía no
        # sería el máximo final y no se pasa en ese caso.
        update = {"outcome": outcome, "ts_resolved": _now_iso()}
        if exit_price is not None:
            update["exit_price"] = exit_price
        if actual_high_f is not None:
            update["actual_high_f"] = actual_high_f
        res = _with_retry(lambda: self.client.table("weather_signals").update(update).eq("id", signal_id).is_("outcome", "null").execute())
        return bool(res.data)

    def record_mlb_signal(self, condition_id, game_pk, question, home_team, away_team, direction,
                           my_prob, market_price, ev, confidence, confidence_penalty, token_id, stop=None,
                           home_win_pct=None, away_win_pct=None, era_home=None, era_away=None,
                           pitcher_edge=None, home_field_edge=None, raw_my_prob=None, model_version=None,
                           ask_at_signal=None, bid_at_signal=None, est_fee_per_share=None,
                           ev_at_ask_net=None, game_start_ts=None):
        # NUEVO (24/09/2026): ask/bid reales del book CLOB al momento de la
        # señal, fee taker estimado, EV neto contra el ask y hora de inicio
        # del partido (ver run_mlb_cycle en app.py). Columnas agregadas por
        # migración add_ask_evidence_and_game_start_to_mlb_signals. Si la
        # tabla no las tuviera todavía, el insert se reintenta sin ellas
        # para no perder la señal (ver incidente del 08/09 más abajo).
        # AUDITORÍA (07/09/2026): se agregan los componentes de
        # estimate_win_probability() (home_win_pct/away_win_pct/era_home/
        # era_away/pitcher_edge/home_field_edge) -- antes solo se guardaba
        # my_prob final, así que al detectar mala calibración en 60-80% no
        # había forma de saber si el culpable era el ajuste de ERA, el de
        # localía, o ninguno de los dos (ruido de muestra chica). Todos
        # opcionales/None por defecto para no romper otros callers.
        # AUDITORÍA (09/09/2026): + raw_my_prob -- probabilidad sin
        # recortar por Config.MLB_PROB_CLIP_MIN/MAX, ver comentario en
        # generate_mlb_signal() (mlb_signal_engine.py). Guardado aparte de
        # my_prob (que ya viene recortado) para seguir midiendo
        # calibración fuera de 40-60% sin arriesgar plata en ella.
        # AUDITORÍA (13/09/2026): + model_version -- hash corto de las
        # constantes activas del modelo (ver MODEL_VERSION en
        # mlb_signal_engine.py), para que el dashboard agrupe/calibre por
        # versión sin cutoffs hardcodeados cada vez que se ajuste una
        # constante. Columna nueva vía migración
        # 2026-09-13_add_model_version_to_mlb_signals.sql -- filas
        # anteriores a esta migración quedan con model_version=NULL.
        row = {"condition_id": condition_id, "game_pk": game_pk, "question": question, "home_team": home_team, "away_team": away_team, "direction": direction, "my_prob": my_prob, "market_price": market_price, "ev": ev, "confidence": confidence, "confidence_penalty": confidence_penalty, "token_id": token_id, "stop": stop, "home_win_pct": home_win_pct, "away_win_pct": away_win_pct, "era_home": era_home, "era_away": era_away, "pitcher_edge": pitcher_edge, "home_field_edge": home_field_edge, "raw_my_prob": raw_my_prob, "model_version": model_version, "ts_signaled": _now_iso()}
        extras = {"ask_at_signal": ask_at_signal, "bid_at_signal": bid_at_signal, "est_fee_per_share": est_fee_per_share, "ev_at_ask_net": ev_at_ask_net, "game_start_ts": game_start_ts}
        extras = {k: v for k, v in extras.items() if v is not None}
        try:
            _with_retry(lambda: self.client.table("mlb_signals").insert({**row, **extras}).execute())
        except Exception:
            if not extras:
                raise
            import logging
            logging.getLogger(__name__).warning("record_mlb_signal: insert con columnas extra falló, reintentando sin ellas", exc_info=True)
            _with_retry(lambda: self.client.table("mlb_signals").insert(row).execute())

    # ── NUEVO (17/12/2026, pedido del usuario): módulo Kalshi (simulado) ──
    # Tabla kalshi_signals (ver schema.sql). Un mercado (ticker) tiene como mucho una
    # señal: el índice único evita duplicarla si dos ciclos se solapan.
    def insert_kalshi_signal(self, row):
        """Inserta la señal; devuelve la fila o None si ya existía (ticker repetido)."""
        try:
            res = _with_retry(lambda: self.client.table("kalshi_signals").insert(row).execute())
            return res.data[0] if res.data else None
        except Exception as e:
            if "duplicate" in str(e).lower() or "23505" in str(e):
                return None
            raise

    # ── BTC 15 min en Polymarket (sombra, 26/12/2026) ──────────────────
    def insert_btc15m_shadow(self, row):
        _with_retry(lambda: self.client.table("btc15m_shadow").insert(row).execute())

    def insert_btc15m_signal(self, row):
        """Inserta señal de paper BTC15m. Unique por slug abierto; None si duplicado."""
        try:
            res = _with_retry(lambda: self.client.table("btc15m_signals").insert(row).execute())
            return (res.data or [True])[0]
        except Exception as e:
            msg = str(e).lower()
            if "duplicate" in msg or "unique" in msg:
                return None
            if "confidence_tier" in row and ("confidence_tier" in msg or "pgrst204" in msg or "column" in msg):
                log.warning("insert_btc15m_signal: columna confidence_tier ausente, reintentando sin ella")
                fallback = {k: v for k, v in row.items() if k != "confidence_tier"}
                try:
                    res = _with_retry(lambda: self.client.table("btc15m_signals").insert(fallback).execute())
                    return (res.data or [True])[0]
                except Exception as e2:
                    if "duplicate" in str(e2).lower() or "unique" in str(e2).lower():
                        return None
                    raise
            raise

    def get_open_btc15m_signals(self):
        res = _with_retry(lambda: self.client.table("btc15m_signals").select("*").is_("outcome", "null").order("ts_signaled", desc=False).execute())
        return res.data or []

    def resolve_btc15m_signal(self, signal_id, outcome):
        """Marca outcome (win|loss|void). False si otro proceso ya la cerró."""
        res = _with_retry(lambda: self.client.table("btc15m_signals").update({
            "outcome": outcome, "ts_resolved": _now_iso(),
        }).eq("id", signal_id).is_("outcome", "null").execute())
        return bool(res.data)

    # ── Binance Prediction BTC 15m paper (Fase 1) ──────────────────────
    def insert_bn15m_signal(self, row):
        try:
            res = _with_retry(lambda: self.client.table("bn15m_signals").insert(row).execute())
            return (res.data or [True])[0]
        except Exception as e:
            msg = str(e).lower()
            if "duplicate" in msg or "unique" in msg:
                return None
            raise

    def get_open_bn15m_signals(self):
        res = _with_retry(
            lambda: self.client.table("bn15m_signals")
            .select("*")
            .is_("outcome", "null")
            .order("ts_signaled", desc=False)
            .execute()
        )
        return res.data or []

    def resolve_bn15m_signal(self, signal_id, outcome, pnl_dollars=None, final_price=None):
        payload = {"outcome": outcome, "ts_resolved": _now_iso()}
        if pnl_dollars is not None:
            payload["pnl_dollars"] = pnl_dollars
        if final_price is not None:
            payload["final_price"] = final_price
        res = _with_retry(
            lambda: self.client.table("bn15m_signals")
            .update(payload)
            .eq("id", signal_id)
            .is_("outcome", "null")
            .execute()
        )
        return bool(res.data)

    def get_btc15m_last_shadow_ts(self, slug):
        """Epoch (s) de la última fila de ese contrato, o None."""
        res = _with_retry(lambda: self.client.table("btc15m_shadow").select("ts").eq("slug", slug).order("ts", desc=True).limit(1).execute())
        rows = res.data or []
        if not rows:
            return None
        try:
            return datetime.fromisoformat(str(rows[0]["ts"]).replace("Z", "+00:00")).timestamp()
        except Exception:
            return None

    def get_btc15m_unresolved(self, before_ts):
        """[(slug, t_end)] de contratos ya terminados (t_end < before_ts) con filas sin resultado."""
        res = _with_retry(lambda: self.client.table("btc15m_shadow").select("slug,t_end").is_("y", "null").lt("t_end", int(before_ts)).order("t_end", desc=True).limit(1000).execute())
        seen = {}
        for r in res.data or []:
            seen[r["slug"]] = r["t_end"]
        return sorted(seen.items(), key=lambda kv: kv[1])

    def resolve_btc15m_slug(self, slug, y, expired=False):
        """y=1 (UP) / 0 (DOWN). Con expired=True el contrato no tuvo resultado oficial: se borran sus filas."""
        if expired:
            _with_retry(lambda: self.client.table("btc15m_shadow").delete().eq("slug", slug).is_("y", "null").execute())
            return
        _with_retry(lambda: self.client.table("btc15m_shadow").update({"y": y, "resolved_at": _now_iso()}).eq("slug", slug).is_("y", "null").execute())

    def get_open_kalshi_signals(self):
        res = _with_retry(lambda: self.client.table("kalshi_signals").select("*").is_("outcome", "null").execute())
        return res.data or []

    def resolve_kalshi_signal(self, signal_id, outcome, expiration_value=None):
        """Marca el resultado una sola vez (is outcome null): si dos resolutores corren
        a la vez, solo uno gana y aplica el P&L."""
        update = {"outcome": outcome, "ts_resolved": _now_iso()}
        if expiration_value is not None:
            update["expiration_value"] = str(expiration_value)
        res = _with_retry(lambda: self.client.table("kalshi_signals").update(update).eq("id", signal_id).is_("outcome", "null").execute())
        return bool(res.data)

    # ── Kalshi: modo sombra (tabla kalshi_shadow) ──
    def log_kalshi_shadow(self, rows):
        """Inserta ignorando los (ticker, bucket) que ya existen. Devuelve cuántas filas se enviaron."""
        if not rows:
            return 0

        def run(payload):
            _with_retry(lambda: self.client.table("kalshi_shadow").upsert(
                payload, on_conflict="ticker,bucket", ignore_duplicates=True).execute())

        try:
            run(rows)
        except Exception as e:
            # Si la migración de las columnas nuevas (variables del spot y del libro) aún no
            # está aplicada, se guarda solo lo original: nunca se pierde la medición base.
            msg = str(e).lower()
            if "column" in msg or "pgrst204" in msg:
                from kalshi_signal_engine import SHADOW_BASE_COLUMNS
                run([{k: v for k, v in r.items() if k in SHADOW_BASE_COLUMNS} for r in rows])
            else:
                raise
        return len(rows)

    def mark_kalshi_shadow_traded(self, ticker, bucket):
        """La fila de sombra de ese tramo puede haberse guardado antes de operar: se corrige."""
        _with_retry(lambda: self.client.table("kalshi_shadow").update({"decision": "traded"})
                    .eq("ticker", ticker).eq("bucket", bucket).execute())

    def get_unresolved_kalshi_shadow(self, before_iso, limit=30):
        """Tickers distintos (con su close_time) ya vencidos y sin resultado, los más viejos primero."""
        res = _with_retry(lambda: self.client.table("kalshi_shadow").select("ticker,close_time")
                          .is_("result", "null").lt("close_time", before_iso)
                          .order("close_time").limit(max(limit * 15, 100)).execute())
        seen, out = set(), []
        for r in res.data or []:
            if r["ticker"] not in seen:
                seen.add(r["ticker"])
                out.append(r)
            if len(out) >= limit:
                break
        return out

    def set_kalshi_shadow_result(self, ticker, result, expiration_value=None):
        update = {"result": result, "ts_resolved": _now_iso()}
        if expiration_value is not None:
            update["expiration_value"] = str(expiration_value)
        _with_retry(lambda: self.client.table("kalshi_shadow").update(update)
                    .eq("ticker", ticker).is_("result", "null").execute())

    def prune_kalshi_shadow(self, days):
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        _with_retry(lambda: self.client.table("kalshi_shadow").delete().lt("ts_logged", cutoff).execute())

    def get_open_mlb_signals(self):
        res = _with_retry(lambda: self.client.table("mlb_signals").select("*").is_("outcome", "null").execute())
        return res.data or []

    def get_todays_stopped_mlb_keys(self):
        """AUDITORÍA (16/09/2026, bug encontrado corriendo
        analyze_mlb_stop_losses.py): el dedupe de run_mlb_cycle (app.py) solo
        mira open_game_pks (señales todavía abiertas) -- en cuanto una señal
        se cierra por stop, su game_pk sale de ese set y el próximo ciclo
        puede volver a generar una señal para el MISMO partido y MISMA
        dirección, que se corta de nuevo por el mismo motivo. Confirmado en
        producción: 27 de 60 partidos distintos tuvieron 2-3 señales de stop
        cada uno sobre la misma dirección. Devuelve (game_pk, direction) de
        señales resueltas como 'stop' HOY (America/New_York, mismo huso que
        current_mlb_date() en mlb_signal_engine.py) para que el caller pueda
        saltear un re-señalamiento inútil sobre la misma apuesta ya cortada,
        sin bloquear una señal legítima si el modelo cambia de lado
        (game_pk igual, direction distinta -- eso sí se deja pasar)."""
        since_iso = _now_iso()[:10] + "T00:00:00Z"  # inicio del día UTC como aproximación razonable
        res = _with_retry(
            lambda: self.client.table("mlb_signals")
            .select("game_pk,direction")
            .eq("outcome", "stop")
            .gte("ts_resolved", since_iso)
            .execute()
        )
        return {(r["game_pk"], r["direction"]) for r in (res.data or [])}

    def resolve_mlb_signal(self, signal_id, outcome, exit_price=None):
        # NUEVO (06/09/2026): mismo agregado que resolve_weather_signal --
        # outcome="stop" pasa exit_price, "win"/"loss" de resolución
        # completa normal no lo necesita.
        update = {"outcome": outcome, "ts_resolved": _now_iso()}
        if exit_price is not None:
            update["exit_price"] = exit_price
        res = _with_retry(lambda: self.client.table("mlb_signals").update(update).eq("id", signal_id).is_("outcome", "null").execute())
        return bool(res.data)

    # RESTAURADO (17/09/2026): estos 2 métodos + record_weather_candidates
    # de más abajo se habían perdido en producción -- el commit 1392ff3
    # ("Refactor log_decision and clean up code") los borró de este archivo
    # como "métodos sin uso", porque su ÚNICO caller (_track_mlb_stop_shadows
    # en app.py) ya se había borrado 2 commits antes (216146e, camuflado
    # dentro de un commit sobre decision_id) -- sin caller visible, quedaron
    # marcados como código muerto y se limpiaron. La tabla mlb_price_snapshots
    # en Supabase NUNCA se tocó (116 filas del 16/09 siguen ahí, entre
    # 12:16 y 19:16 -- justo hasta que se cortó el caller); esto solo
    # restaura el código para que vuelva a escribir.
    def record_mlb_price_snapshot(self, signal_id, game_pk, best_bid, best_ask, phase):
        """NUEVO (16/09/2026, pedido del usuario): instrumentación para poder
        calibrar WEATHER_MLB_STOP_LOSS_PCT (20% fijo) con datos reales en vez
        de intuición -- ver auditoría larga de check_stop_noise_weather_mlb.py
        (82.2% de los stops de MLB terminaron ganando el partido real).

        Guarda un snapshot de precio en cada chequeo, tanto de señales
        todavía abiertas (phase="open", antes de que toque target/stop) como
        de señales ya cerradas por stop pero que se siguen mirando un rato
        más solo para calibración (phase="post_stop", ver
        get_recent_stopped_mlb_signals_for_shadow). No afecta ninguna
        decisión de trading real -- es puramente para poder responder en
        unas semanas "¿un dip de -20% suele recuperarse dentro del mismo
        partido?" con la trayectoria real en vez de un solo punto win/loss
        final. Falla en silencio (no debe tumbar el ciclo de resolución real
        por un insert de instrumentación que no es crítico).
        """
        try:
            _with_retry(lambda: self.client.table("mlb_price_snapshots").insert({
                "signal_id": signal_id, "game_pk": game_pk,
                "best_bid": best_bid, "best_ask": best_ask,
                "phase": phase, "ts": _now_iso(),
            }).execute())
        except Exception as e:
            print(f"[mlb price snapshot] No se pudo guardar (signal_id={signal_id}): {e}")

    def get_recent_stopped_mlb_signals_for_shadow(self, hours=5):
        """Señales de MLB resueltas por stop en las últimas `hours` horas --
        candidatas a seguir observando (phase="post_stop") para saber si el
        precio se recupera después del cierre anticipado. Ventana acotada
        porque un partido de MLB dura ~3h en promedio; 5h da margen sin
        arrastrar señales de días atrás para siempre."""
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        res = _with_retry(lambda: self.client.table("mlb_signals")
                           .select("id,game_pk,token_id,ts_resolved")
                           .eq("outcome", "stop")
                           .gte("ts_resolved", cutoff)
                           .execute())
        return res.data or []

    def record_weather_candidates(self, rows):
        """AUDITORÍA (16/09/2026): weather_signals solo guarda los buckets
        que YA pasaron el filtro de EV (los que dispararon señal) -- no hay
        forma de responder retroactivamente "¿qué hubiera pasado con un
        WEATHER_MIN_EV distinto?" porque los buckets descartados nunca se
        guardaron en ningún lado (ver auditoría 14-16/09 sobre discard_notes
        en weather_signal_engine.py/app.py). Este método loguea TODOS los
        buckets evaluados en el ciclo (`signal["buckets"]`, ya calculado por
        generate_weather_signal para cada evento con status "ok"), hayan
        pasado el filtro o no -- mismo patrón de insert batch (1 sola
        llamada con N filas) que record_indicator_snapshots, para no sumar
        round-trips al presupuesto de 25s del ciclo. `rows` ya viene armado
        por el caller (run_weather_cycle en app.py) con la forma exacta de
        las columnas de weather_candidates.

        RESTAURADO (17/09/2026): este método se había subido bien, pero se
        borró en el mismo commit 1392ff3 que los 2 de arriba -- por la misma
        razón (su caller en app.py se había perdido antes, en 408f1e1,
        camuflado como "removing unused comments"). Ver la nota completa
        más arriba, en record_mlb_price_snapshot."""
        if not rows:
            return
        _with_retry(lambda: self.client.table("weather_candidates").insert(rows).execute())

    def weather_calibration_summary(self, bucket_size=0.1):
        rows = self.client.table("weather_signals").select("my_prob,outcome").not_.is_("outcome", "null").execute().data or []
        n = len(rows)
        if n == 0: return {"n": 0, "brier_score": None, "buckets": []}
        buckets, brier_sum = {}, 0.0
        for r in rows:
            actual = 1.0 if r["outcome"] == "yes" else 0.0
            brier_sum += (r["my_prob"] - actual) ** 2
            # FIX (07/09/2026): +1e-9 antes del int() -- sin esto,
            # 0.30/0.1 da 2.9999999999999996 (error de punto flotante) y
            # una probabilidad de exactamente 30% caía en el bucket
            # "20-30%" en vez de "30-40%". Mismo fix aplicado en
            # mlb_calibration_summary() más abajo, que copia este patrón.
            key = min(int(r["my_prob"] / bucket_size + 1e-9), int(1 / bucket_size) - 1)
            b = buckets.setdefault(key, {"predicted": [], "actual": []})
            b["predicted"].append(r["my_prob"]); b["actual"].append(actual)
        bucket_rows = [{"range": f"{k*bucket_size*100:.0f}-{(k+1)*bucket_size*100:.0f}%", "n": len(b["predicted"]), "avg_predicted": sum(b["predicted"])/len(b["predicted"]), "actual_freq": sum(b["actual"])/len(b["actual"])} for k, b in sorted(buckets.items())]
        return {"n": n, "brier_score": brier_sum / n, "buckets": bucket_rows}

    def mlb_calibration_summary(self, bucket_size=0.1):
        """
        NUEVO (07/09/2026, a pedido del usuario): equivalente de
        weather_calibration_summary() para MLB -- responde "cuando el
        modelo dice que el lado elegido tiene X% de ganar, ¿de verdad gana
        cerca de X% de las veces?". Se agrupan las señales resueltas por
        rango de `my_prob` (la probabilidad del LADO QUE SE COMPRÓ, ya
        armada así en mlb_signal_engine.py -- no la del "home team" a
        secas) y se compara contra la frecuencia real de victorias en cada
        rango.

        Solo cuenta outcome "win"/"loss": un "stop" corta la posición
        antes de que el partido termine, así que no sabemos si el lado
        elegido hubiera ganado o perdido en realidad; un "void" es un
        partido que no se llegó a jugar. Ninguno de los dos dice nada
        sobre si la probabilidad estaba bien calculada.
        """
        rows = (
            self.client.table("mlb_signals")
            .select("my_prob,outcome")
            .in_("outcome", ["win", "loss"])
            .execute()
            .data or []
        )
        n = len(rows)
        if n == 0:
            return {"n": 0, "brier_score": None, "buckets": []}
        buckets, brier_sum = {}, 0.0
        for r in rows:
            if r["my_prob"] is None:
                continue
            actual = 1.0 if r["outcome"] == "win" else 0.0
            brier_sum += (r["my_prob"] - actual) ** 2
            key = min(int(r["my_prob"] / bucket_size + 1e-9), int(1 / bucket_size) - 1)
            b = buckets.setdefault(key, {"predicted": [], "actual": []})
            b["predicted"].append(r["my_prob"])
            b["actual"].append(actual)
        bucket_rows = [
            {
                "range": f"{k*bucket_size*100:.0f}-{(k+1)*bucket_size*100:.0f}%",
                "n": len(b["predicted"]),
                "avg_predicted": sum(b["predicted"]) / len(b["predicted"]),
                "actual_freq": sum(b["actual"]) / len(b["actual"]),
            }
            for k, b in sorted(buckets.items())
        ]
        return {"n": n, "brier_score": brier_sum / n, "buckets": bucket_rows}

    # =========================================================================
    # SEMANA 3.5: FIX CRÍTICO ANTI-DUPLICADOS EN POLYMARKET
    # =========================================================================
    
    def has_recent_polymarket_signal(self, condition_id, direction, hours=6.0):
        """
        Fuente de verdad absoluta: revisa la tabla directamente para evitar
        condiciones de carrera (race conditions) entre múltiples instancias de Vercel.
        """
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        res = _with_retry(lambda: self.client.table("polymarket_signals").select("id")
                           .eq("condition_id", condition_id).eq("direction", direction)
                           .is_("outcome", "null").gte("ts_signaled", cutoff).limit(1).execute())
        return bool(res.data)

    def bulk_recent_polymarket_pairs(self, condition_ids, hours=6.0):
        """
        2026-09-12: versión en lote de has_recent_polymarket_signal.
        Antes should_notify_polymarket disparaba 2 queries (dirección propia +
        opuesta) POR CADA candidato de un ciclo -- con ~10-15 candidatos por
        ciclo eso son 20-30 round trips secuenciales a Supabase, y bastaba que
        UNO tuviera un 504 transitorio para tumbar el ciclo entero.
        Esta versión trae en UNA sola llamada todas las señales abiertas y
        recientes para el set de condition_ids del ciclo, y arma un set de
        pares (condition_id, direction) para lookup en memoria O(1).
        """
        if not condition_ids:
            return set()
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        res = _with_retry(lambda: self.client.table("polymarket_signals").select("condition_id,direction")
                           .in_("condition_id", list(set(condition_ids)))
                           .is_("outcome", "null").gte("ts_signaled", cutoff).execute())
        return {(row["condition_id"], row["direction"]) for row in (res.data or [])}

    def should_notify_polymarket(self, condition_id, direction, score, resend_cooldown_hours=6.0,
                                  min_score_increase_pct=0.20, recent_pairs_cache=None):
        # 1 y 2. Bloqueo primario (misma dirección) + anti-flip-flop (dirección opuesta).
        # Si se pasó recent_pairs_cache (ver bulk_recent_polymarket_pairs), se resuelve
        # en memoria sin ir a la red; si no, cae al comportamiento anterior por
        # compatibilidad (callers que aún no arman el cache).
        opposite = "YES" if direction == "NO" else "NO"
        if recent_pairs_cache is not None:
            if (condition_id, direction) in recent_pairs_cache:
                return False
            if (condition_id, opposite) in recent_pairs_cache:
                return False
        else:
            if self.has_recent_polymarket_signal(condition_id, direction, resend_cooldown_hours):
                return False
            if self.has_recent_polymarket_signal(condition_id, opposite, resend_cooldown_hours):
                return False

        # 3. Chequeo secundario de estado en caché (para lógica de score y compatibilidad)
        # FIX: Ahora la clave INCLUYE la dirección para evitar colisiones YES/NO.
        state_key = f"poly_notify_{condition_id}_{direction}"
        prev_str = self.get_state(state_key)
        if prev_str is None:
            return True
        try:
            prev = json.loads(prev_str)
        except (json.JSONDecodeError, TypeError):
            return True
        
        prev_ts = prev.get("ts", 0)
        if isinstance(prev_ts, str):
            prev_ts = datetime.fromisoformat(prev_ts.replace('Z', '+00:00')).timestamp()
        
        if (time.time() - prev_ts) >= resend_cooldown_hours * 3600:
            return True
            
        prev_score = prev.get("score", 0) or 0
        if prev_score > 0 and score >= prev_score * (1 + min_score_increase_pct):
            return True
            
        return False

    def record_notified_polymarket(self, condition_id, direction, score):
        # FIX: La clave ahora incluye la dirección para un aislamiento correcto.
        state_key = f"poly_notify_{condition_id}_{direction}"
        self.set_state(state_key, json.dumps({"ts": _now_iso(), "direction": direction, "score": score}))

    # =========================================================================

    def create_pending_decision(self, message_id, symbol, signal, risk_report, plan):
        _with_retry(lambda: self.client.table("pending_decisions").insert({"message_id": message_id, "ts": _now_iso(), "symbol": symbol, "signal": signal, "risk_report": risk_report, "plan": plan, "resolved": False}).execute())

    def get_pending_decision(self, message_id):
        res = _with_retry(lambda: self.client.table("pending_decisions").select("*").eq("message_id", message_id).eq("resolved", False).execute())
        return res.data[0] if res.data else None

    def expire_stale_pending_decisions(self, older_than_seconds):
        cutoff = datetime.now(timezone.utc).timestamp() - older_than_seconds
        res = _with_retry(lambda: self.client.table("pending_decisions").select("*").eq("resolved", False).execute())
        to_expire = [r["message_id"] for r in (res.data or []) if (datetime.fromisoformat(r["ts"].replace('Z', '+00:00')).timestamp() if isinstance(r["ts"], str) else r["ts"]) < cutoff]
        if to_expire:
            _with_retry(lambda: self.client.table("pending_decisions").update({"resolved": True}).in_("message_id", to_expire).execute())
            return [r for r in (res.data or []) if r["message_id"] in to_expire]
        return []

    def claim_pending_decision(self, message_id):
        res = _with_retry(lambda: self.client.table("pending_decisions").update({"resolved": True}).eq("message_id", message_id).eq("resolved", False).execute())
        return res.data[0] if res.data else None

    def has_open_pending_decision(self):
        res = _with_retry(lambda: self.client.table("pending_decisions").select("message_id").eq("resolved", False).limit(1).execute())
        return bool(res.data)

    def resolve_pending_decision(self, message_id):
        _with_retry(lambda: self.client.table("pending_decisions").update({"resolved": True}).eq("message_id", message_id).execute())
