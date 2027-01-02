"""
Entrypoint único de Vercel Functions (Python runtime 2026+).

Vercel ya no soporta un archivo = una función por cada módulo dentro de
`api/`; construye una sola Vercel Function a partir de UN entrypoint
Python en la raíz (`app.py`, `index.py`, `main.py`, etc.) que exponga
una variable `app` (ASGI/WSGI). Por eso los 11 endpoints — cycle,
manage_positions, polymarket_cycle, polymarket_resolve, polymarket_history,
weather_cycle, weather_track_results, mlb_cycle, mlb_track_results,
reset_halt y telegram_webhook — viven todos acá en una sola app FastAPI. (`polymarket_track_results`
existió como alias de `polymarket_resolve` hasta el 03/09/2026 — se
eliminó porque cron-job.org lo tenía dado de alta como job separado,
disparando casi al mismo segundo que `polymarket_resolve` y duplicando
el trabajo sobre Supabase/Polymarket sin ningún beneficio.)
La carpeta `api/` que existía como copia de referencia de cada endpoint
por separado se eliminó del repo (nunca se desplegaba y había quedado
desincronizada de la lógica real de acá); este archivo es ahora la
única fuente de verdad.

`main.py` (loop del bot en modo VPS) sigue excluido del build por
`.vercelignore` — no es una app web y no expone `app`.
"""
import json
import os
import sys
import time
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from config import Config
from supabase_db import SupabaseDatabase
from exchange_client import ExchangeClient
from signal_engine import compute_indicator_snapshot, generate_signal, evaluate_crypto_setup
from risk_manager import RiskManager, format_blocked_message, module_drawdown_mult
from trade_planner import compute_plan
from telegram_notifier import TelegramNotifier
from kalshi_client import KalshiClient, SpotFeed
from kalshi_cycle import run_kalshi_cycle as _kalshi_cycle_impl, run_kalshi_resolve as _kalshi_resolve_impl
from btc15m_cycle import run_btc15m_cycle as _btc15m_cycle_impl, run_btc15m_resolve as _btc15m_resolve_impl, run_btc15m_status as _btc15m_status_impl
from format_utils import build_crypto_memo, format_money
from position_manager import PositionManager
from polymarket_client import PolymarketClient
from polymarket_main import SupabaseNotifyStateAdapter, run_polymarket_cycle_serverless
from polymarket_track_results import check_open_signals
from weather_signal_engine import (
    generate_weather_signal,
    build_weather_memo,
    resolve_station,
    station_by_icao,
    fetch_station_max_today,
    WeatherNotifyStateStore,
)
from mlb_signal_engine import (
    fetch_probable_pitchers_for_date,
    resolve_team_id,
    resolve_mlb_tag_id,
    generate_mlb_signal,
    build_mlb_memo,
    current_mlb_date,
    fetch_game_result,
)

app = FastAPI()

# Heartbeat — si pasan HEARTBEAT_INTERVAL_SECONDS sin que se mande
# ningún mensaje a Telegram (señal, bloqueo, circuit breaker, etc.), se
# manda un aviso corto de "sigo vivo" con equity/drawdown y el último
# snapshot de indicadores. Sin esto, muchas horas seguidas de "no_signal"
# se sienten indistinguibles de que el bot dejó de correr.
HEARTBEAT_INTERVAL_SECONDS = 6 * 3600

def _touch_notification(db):
    """Reinicia el reloj del heartbeat cada vez que se manda cualquier
    mensaje real a Telegram — el heartbeat solo tiene sentido cuando
    hubo silencio, no hace falta duplicar aviso el mismo ciclo."""
    db.set_state("last_notification_ts", str(time.time()))

def _safe_apply_pnl(fn, *args, **kwargs):
    """
    FIX (08/09/2026): apply_binary_signal_pnl/apply_r_multiple_pnl (equity
    por módulo, agregado 07/09/2026) se llaman DESPUÉS de que la señal ya
    se marcó resuelta en la base (resolve_mlb_signal/resolve_weather_signal
    ya devolvió True) -- son un tracking secundario (para el gráfico de
    equity), no la resolución real. El problema: se llamaban sin try/except
    dentro del mismo endpoint que resuelve las señales
    (/api/mlb_track_results, /api/weather_track_results) -- si la
    migración SQL que agrega la columna `module` a equity_history no se
    corrió en Supabase (no hay ningún archivo de migración en el repo,
    solo se menciona en un comentario), toda la llamada tira una excepción
    no controlada que aborta el resto del loop: la señal actual ya quedó
    bien resuelta, pero las demás señales pendientes de ESE ciclo se
    quedan sin revisar, y el endpoint entero devuelve 500 -- reintroduce
    el mismo síntoma ("señales que no se resuelven") que se pasó gran
    parte de esta sesión arreglando, pero por una causa nueva y distinta.
    Un fallo en el tracking de equity (algo secundario/informativo) nunca
    debería poder frenar la resolución real de una señal (lo importante).

    FIX (22/09/2026, pedido del usuario): hasta ahora el único rastro de
    un fallo acá era este print(), que en Vercel es efímero -- se
    encontró un caso real (11/09/2026) de 6 señales de MLB donde el RPC
    completo falló en silencio y nadie se enteró hasta revisarlo a mano
    11 días después. Ahora, además del print(): (1) se deja un registro
    persistente/consultable en equity_sync_failures vía
    db.record_equity_sync_failure() (mismo patrón "no debe romper nada" --
    fn está bindeada a una instancia de SupabaseDatabase, se recupera con
    fn.__self__), y (2) se manda una alerta a Telegram, con cooldown de
    EQUITY_SYNC_ALERT_COOLDOWN_SECONDS (default 30min, vía bot_state) para
    no floodear si la falla es sostenida (ej. la migración de una columna
    nueva no corrida en Supabase, como ya pasó una vez) en vez de un caso
    aislado -- igual se sigue registrando CADA fallo en la tabla, el
    cooldown es solo para la notificación.
    """
    module = args[0] if args else "?"
    signal_id = kwargs.get("signal_id")
    signal_table = kwargs.get("signal_table")
    try:
        fn(*args, **kwargs)
    except Exception as e:
        print(f"[equity] no se pudo actualizar equity de {module}: {e}")

        db = getattr(fn, "__self__", None)
        if db is not None:
            try:
                db.record_equity_sync_failure(module, fn.__name__, e, signal_id=signal_id, signal_table=signal_table)
            except Exception:
                pass  # ver docstring de record_equity_sync_failure -- no puede fallar hacia arriba

            try:
                cooldown = float(os.environ.get("EQUITY_SYNC_ALERT_COOLDOWN_SECONDS", "1800"))
                state_key = f"last_equity_sync_alert_ts:{module}"
                last = float(db.get_state(state_key, "0") or 0)
                now = time.time()
                if now - last >= cooldown:
                    TelegramNotifier(Config).send_alert(
                        f"Fallo actualizando equity de *{module}* ({fn.__name__}): {e}\n"
                        f"Señal ya resolvió bien (id {signal_id}), pero el tracking de equity/stake quedó sin registrar -- ver tabla equity_sync_failures."
                    )
                    db.set_state(state_key, str(now))
            except Exception:
                pass  # la alerta es best-effort, nunca debe frenar el loop de resolución

def _maybe_send_heartbeat(db, notifier, equity, dd_pct, snapshots):
    if not notifier.enabled:
        return
    now = time.time()
    last = float(db.get_state("last_notification_ts", "0") or 0)
    if last and (now - last) < HEARTBEAT_INTERVAL_SECONDS:
        return

    hours_quiet = (now - last) / 3600 if last else None
    lines = ["🤖 *Trader IA sigue activo*"]
    if hours_quiet is not None:
        lines.append(f"Sin novedades en las últimas {hours_quiet:.1f}h — todo corriendo normal.")
    else:
        lines.append("Primer heartbeat — todo corriendo normal.")
    lines.append(f"Equity: ${equity:,.2f} | Drawdown: {dd_pct:.2f}%")
    for symbol, snap in snapshots:
        if not snap:
            continue
        lines.append(
            f"{symbol}: ${snap.get('price', 0):,.4f} · RSI {snap.get('rsi', 0):.1f} "
            f"· sesgo {snap.get('trend_bias', '—')}"
        )
    notifier.send_message("\n".join(lines))
    _touch_notification(db)


# ── FIX (15/12/2026): monitoreo desacoplado del trading ──────────────
# El bot estuvo en halt desde el 23/11 (drawdown 15.7% > 15%) y NADIE lo
# notó 22 días: en halt (y esperando aprobación) run_cycle retornaba ANTES
# de escanear, así que no se escribían snapshots, el dashboard decía "revisá
# el cron" y la alerta de Telegram del halt se manda una sola vez. Ahora los
# indicadores (solo lectura de mercado) se siguen grabando en esos caminos,
# y el halt se recuerda por Telegram cada HALT_REMINDER_INTERVAL_SECONDS.
HALT_REMINDER_INTERVAL_SECONDS = int(os.environ.get("HALT_REMINDER_INTERVAL_SECONDS", str(24 * 3600)))
_CYCLE_FAILURE_STATUSES = {"error", "exchange_error", "config_error"}
# Retención (15/12/2026): indicator_snapshots crecía ~2000 filas/día sin techo y
# bot_state acumulaba ~7600 claves poly_notify_*. Se limpia 1 vez por día.
PRUNE_INTERVAL_SECONDS = int(os.environ.get("PRUNE_INTERVAL_SECONDS", str(24 * 3600)))
SNAPSHOT_RETENTION_DAYS = int(os.environ.get("SNAPSHOT_RETENTION_DAYS", "30"))
NOTIFY_RETENTION_DAYS = int(os.environ.get("NOTIFY_RETENTION_DAYS", "14"))


def _maybe_prune(db):
    """Limpieza diaria de telemetría. Nunca lanza ni bloquea el ciclo."""
    try:
        last = float(db.get_state("last_prune_ts", "0") or 0)
        if (time.time() - last) < PRUNE_INTERVAL_SECONDS:
            return None
        # Se marca ANTES de ejecutar: si falla, reintenta mañana (no en cada ciclo).
        db.set_state("last_prune_ts", str(time.time()))
        return db.prune_telemetry(SNAPSHOT_RETENTION_DAYS, NOTIFY_RETENTION_DAYS)
    except Exception:
        return None


def _record_market_snapshots(config, db, exchange_client, time_left):
    """Graba solo los snapshots de indicadores (1 fetch_ohlcv por símbolo, sin
    señales ni órdenes). Respeta el presupuesto de tiempo y nunca lanza."""
    snapshots, errors = [], []
    for symbol in config.all_symbols():
        if time_left() < 2.0:
            errors.append("presupuesto de tiempo agotado antes de terminar los snapshots")
            break
        try:
            snap = compute_indicator_snapshot(exchange_client.fetch_ohlcv(symbol))
            if snap:
                snapshots.append((symbol, snap))
        except Exception as e:
            errors.append(f"{symbol}: {e}")
    if snapshots:
        try:
            db.record_indicator_snapshots(snapshots)
        except Exception as e:
            errors.append(f"record_indicator_snapshots: {e}")
    return snapshots, errors


def _maybe_send_halt_reminder(db, notifier, reason):
    """Recordatorio periódico mientras el circuit breaker siga activo."""
    if not notifier.enabled:
        return
    now = time.time()
    last = float(db.get_state("halt_reminder_ts", "0") or 0)
    if last and (now - last) < HALT_REMINDER_INTERVAL_SECONDS:
        return
    since = float(db.get_state("halt_ts", "0") or 0)
    dur = f" desde hace {(now - since) / 86400:.1f} días" if since else ""
    notifier.send_message(
        f"⛔ *El bot sigue en HALT*{dur}.\nMotivo: {reason}\n"
        "No opera ni abre posiciones hasta un reinicio manual (/api/reset_halt)."
    )
    db.set_state("halt_reminder_ts", str(now))
    _touch_notification(db)


# ── NUEVO (16/12/2026): alerta si el historial de precios de Polymarket falla ──
# El 10/12 el CLOB /prices-history empezó a dar 410 y Polymarket dejó de
# generar señales 6 días sin que nadie lo notara: el cliente devolvía [] sin
# ruido. Ahora cada ejecución de /api/polymarket_cycle y /api/polymarket_resolve
# evalúa si NINGÚN historial llegó útil (con al menos MIN_ATTEMPTS intentos);
# si eso pasa N ejecuciones seguidas, avisa por Telegram (y repite cada
# POLY_HISTORY_ALERT_INTERVAL_SECONDS mientras siga roto). Al recuperarse avisa.
POLY_HISTORY_ALERT_STREAK = int(os.environ.get("POLY_HISTORY_ALERT_STREAK", "3"))
POLY_HISTORY_ALERT_INTERVAL_SECONDS = int(os.environ.get("POLY_HISTORY_ALERT_INTERVAL_SECONDS", str(24 * 3600)))
POLY_HISTORY_MIN_ATTEMPTS = 3


def _check_polymarket_history_health(db, notifier, client):
    """Nunca lanza ni bloquea el ciclo. Devuelve el estado evaluado (para tests)."""
    try:
        stats = getattr(client, "history_stats", None) or {}
        ok, empty, fail = stats.get("ok", 0), stats.get("empty", 0), stats.get("fail", 0)
        streak = int(float(db.get_state("poly_history_fail_streak", "0") or 0))
        if ok > 0:
            alert_ts = float(db.get_state("poly_history_alert_ts", "0") or 0)
            if streak >= POLY_HISTORY_ALERT_STREAK and alert_ts:
                notifier.send_message("✅ *Polymarket*: el historial de precios volvió a funcionar.")
                _touch_notification(db)
            if streak:
                db.set_state("poly_history_fail_streak", "0")
            if alert_ts:
                db.set_state("poly_history_alert_ts", "0")
            return "healthy"
        if (empty + fail) < POLY_HISTORY_MIN_ATTEMPTS:
            return "no_data"  # muy pocos intentos para concluir nada: no toca la racha
        streak += 1
        db.set_state("poly_history_fail_streak", str(streak))
        if streak < POLY_HISTORY_ALERT_STREAK or not notifier.enabled:
            return "failing"
        now = time.time()
        last = float(db.get_state("poly_history_alert_ts", "0") or 0)
        if last and (now - last) < POLY_HISTORY_ALERT_INTERVAL_SECONDS:
            return "failing"
        notifier.send_message(
            "⚠️ *Polymarket sin historial de precios*\n"
            f"Las últimas {streak} ejecuciones no obtuvieron ningún historial útil "
            f"(última: {fail} con error, {empty} vacíos). Mientras tanto no se generan "
            "señales ni se resuelven las abiertas.\n"
            "Revisá los logs de Vercel de /api/polymarket\\_cycle y el endpoint de precios de Polymarket."
        )
        db.set_state("poly_history_alert_ts", str(now))
        _touch_notification(db)
        return "alerted"
    except Exception:
        return "error"


def _record_cycle_outcome(result):
    """Deja en bot_state el resultado del último ciclo para que el dashboard
    distinga halt / espera de aprobación / error / cron caído."""
    try:
        db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
        db.set_state("last_cycle", json.dumps({
            "ts": datetime.now(timezone.utc).isoformat(),
            "status": (result or {}).get("status"),
            "detail": str((result or {}).get("detail") or (result or {}).get("reason") or "")[:200],
        }))
        _maybe_prune(db)
    except Exception:
        pass

# ────────────────────────────────────────────────────────────────────
# /api/cycle — un ciclo de escaneo, disparado por cron externo
# ────────────────────────────────────────────────────────────────────

def build_memo_markdown(symbol, signal, risk_report, plan, deadline_seconds=None,
                         header=None, footer=None):
    # AUDITORÍA (06/09/2026): delega en el helper compartido de
    # format_utils.py (ver ahí el detalle) — antes este memo mostraba
    # "Ratio R:B: 1:2.20" y tres precios pelados sin decir qué acción
    # se estaba pidiendo aprobar. risk_report queda como parámetro sin
    # usar por compatibilidad con los llamadores existentes.
    # AUDITORÍA (11/09/2026): header/footer se pasan ahora al helper
    # compartido en vez de concatenarse acá afuera (ver format_utils.py).
    return build_crypto_memo(
        symbol, signal, plan, deadline_seconds=deadline_seconds, markdown=True,
        header=header, footer=footer,
    )


def _bump_crypto_skip(db, reason, n=1):
    """Acumula motivos de no-entrada cripto en bot_state (histograma del panel)."""
    if db is None or not reason:
        return
    import json
    try:
        raw = db.get_state("crypto_skip_tally") or "{}"
        data = json.loads(raw) if isinstance(raw, str) else (raw or {})
        if not isinstance(data, dict):
            data = {}
        data[reason] = int(data.get(reason) or 0) + int(n)
        from datetime import datetime, timezone
        data["_updated"] = datetime.now(timezone.utc).isoformat()
        db.set_state("crypto_skip_tally", json.dumps(data))
    except Exception:
        pass


def _save_crypto_last_cycle(db, payload):
    """Último ciclo cripto (diagnóstico) para el panel."""
    if db is None:
        return
    import json
    try:
        from datetime import datetime, timezone
        payload = dict(payload or {})
        payload["ts"] = datetime.now(timezone.utc).isoformat()
        db.set_state("crypto_last_cycle", json.dumps(payload, default=str))
    except Exception:
        pass


def run_cycle():
    config = Config

    # NUEVO (activación OKX live, 20/09/2026): Config.validate() existía
    # desde antes pero solo se llamaba en main.py (modo VPS), que está
    # excluido del build por .vercelignore y nunca corre en producción --
    # app.py/run_cycle() es lo que realmente ejecuta Vercel, y hasta ahora
    # una config rota (ej. LIVE_TRADING=true sin API_PASSWORD en un
    # exchange que lo exige, como OKX) recién se descubría cuando fallaba
    # la primera orden real. Ahora aborta acá, con un mensaje claro, antes
    # de tocar el exchange para nada.
    config_problems = config.validate()
    if config_problems:
        return {"status": "config_error", "problems": config_problems}

    # FIX (02/09/2026): el reloj del time budget arrancaba recién antes del
    # loop de escaneo, pero position_manager.manage_open_positions() (2
    # llamadas de red sin límite por cada posición abierta), el health check
    # y fetch_equity() corrían todos ANTES sin descontar nada de ningún
    # presupuesto. Con varias posiciones abiertas eso solo podía comerse
    # varios segundos, y el budget de 20s del loop se sumaba ENCIMA de eso
    # -- fácil de superar el maxDuration=25 de vercel.json (como pasó: timeout
    # a los 25.86s). Ahora el reloj arranca acá, al toque, y se comparte para
    # TODO el ciclo -- gestión de posiciones incluida -- en vez de uno nuevo
    # e independiente para el loop de escaneo.
    started = time.monotonic()
    time_budget = float(os.environ.get("CYCLE_TIME_BUDGET_SECONDS", "20.0"))

    def time_left():
        return time_budget - (time.monotonic() - started)

    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    exchange_client = ExchangeClient(config)
    risk_manager = RiskManager(config, db)
    notifier = TelegramNotifier(config)
    position_manager = PositionManager(config, db, exchange_client, notifier)

    # NUEVO (Semana 1): Health Check del Exchange antes de iniciar cualquier ciclo.
    # Si la API del exchange está caída, en mantenimiento o la clave fue revocada,
    # es mejor abortar inmediatamente y avisar, en lugar de fallar silenciosamente.
    if config.LIVE_TRADING:
        try:
            test_symbol = config.SYMBOLS[0] if config.SYMBOLS else "BTC/USDT"
            exchange_client.fetch_ticker(test_symbol)
        except Exception as e:
            notifier.send_message(f"🚨 ALERTA CRÍTICA: Fallo de conexión con el exchange ({config.EXCHANGE_ID}). Ciclo abortado. Error: {e}")
            return {"status": "exchange_error", "detail": str(e)}

    if risk_manager.is_halted():
        reason = db.get_state("halt_reason", "desconocida")
        if db.get_state("halt_notified", "0") != "1":
            notifier.send_circuit_breaker(reason)
            db.set_state("halt_notified", "1")
            _touch_notification(db)
        else:
            _maybe_send_halt_reminder(db, notifier, reason)
        # Halt = no operar, NO dejar de monitorear: seguir grabando indicadores.
        halted_snaps, halted_errs = _record_market_snapshots(config, db, exchange_client, time_left)
        result = {"status": "halted", "reason": reason, "snapshots": len(halted_snaps)}
        if halted_errs:
            result["errors"] = halted_errs
        return result

    # FIX: acá faltaba gestionar las posiciones abiertas (Trailing Stop y
    # detección de target/stop) — main.py (modo VPS) sí lo hacía, pero
    # app.py (el entrypoint que realmente corre en Vercel vía cron-job.org)
    # nunca importaba ni llamaba a PositionManager. Resultado real en la
    # base de datos: open_trades acumulaba posiciones (incluso duplicadas
    # del mismo símbolo) que nunca se cerraban, closed_trades se quedó en 0
    # filas siempre, y no había forma de calcular win rate/expectancy real
    # ni de mover el stop a breakeven/trailing en producción.
    position_manager.manage_open_positions(time_left)

    if db.has_open_pending_decision():
        expired = db.expire_stale_pending_decisions(config.PENDING_DECISION_EXPIRY_SECONDS)
        for pending in expired:
            symbol = pending.get("symbol")
            notifier.send_message(
                f"\u23F1 Decisión pendiente en {symbol} venció sin respuesta "
                f"({config.PENDING_DECISION_EXPIRY_SECONDS/60:.0f} min) — no se ejecutó nada."
            )
            db.log_decision(
                symbol, pending.get("signal"), pending.get("risk_report"),
                pending.get("plan"), "expired",
            )
        if expired:
            _touch_notification(db)

        if db.has_open_pending_decision():
            # AUDITORÍA (13/09/2026): fallback bajado de 100.0 a 20.0 -- ver
            # mismo cambio más abajo en este archivo y en db.py/supabase_db.py.
            equity = exchange_client.fetch_equity() if config.LIVE_TRADING else (db.last_equity("crypto") or 20.0)
            dd_pct = risk_manager.update_equity_and_check_kill_switch(equity)
            waiting_snaps, waiting_errs = _record_market_snapshots(config, db, exchange_client, time_left)
            _maybe_send_heartbeat(db, notifier, equity, dd_pct, waiting_snaps)
            result = {"status": "waiting_for_human_approval", "snapshots": len(waiting_snaps)}
            if waiting_errs:
                result["errors"] = waiting_errs
            return result

    try:
        # AUDITORÍA (07/09/2026): fallback bajado de 10000.0 a 100.0 -- pedido
        # del usuario de arrancar el equity simulado de cripto en $100 (ver
        # migración que rescala el historial existente en equity_history y
        # el mismo cambio de default en close_trade_with_outcome, supabase_db.py).
        # AUDITORÍA (13/09/2026): fallback bajado otra vez, de 100.0 a 20.0 --
        # pedido del usuario de unificar los 4 módulos en la misma base de $20
        # (ver migración que rescala x0.2 todo equity_history y los mismos
        # cambios de default en db.py/supabase_db.py/main.py).
        equity = exchange_client.fetch_equity() if config.LIVE_TRADING else (db.last_equity("crypto") or 20.0)
    except Exception as e:
        return {"status": "error", "detail": f"No se pudo obtener equity real del exchange: {e}"}

    dd_pct = risk_manager.update_equity_and_check_kill_switch(equity)

    # FIX (auditoría 02/09/2026): generate_signal() soporta un filtro MTF
    # (higher_tf_candles, tendencia de 4H) y un filtro de sesgo de BTC
    # (btc_bias) que main.py (modo VPS) sí usa -- pero este run_cycle()
    # (el que realmente corre en producción vía Vercel/cron-job.org) llamaba
    # a generate_signal(candles) sin pasarlos, así que en producción esos
    # dos filtros de riesgo estaban muertos silenciosamente: una señal podía
    # pasar contra la tendencia de 4H o contra el sesgo de BTC sin que nada
    # lo bloqueara. Se replica acá la misma lógica de btc_bias que main.py
    # (una sola vez por ciclo, no por símbolo) y se agrega el fetch de
    # higher_tf_candles por símbolo. Ambos respetan time_left(): si el
    # presupuesto ya está corto, se sigue escaneando SIN esos dos filtros
    # extra en vez de cortar todo el ciclo -- degradar el filtrado es mejor
    # que perder el escaneo completo por un 504.
    best_signal, best_symbol = None, None
    errors = []
    snapshots = []
    skip_reasons = {}   # motivo -> conteo en este ciclo
    per_symbol_why = {}  # símbolo -> motivo (muestra del ciclo)

    btc_bias = None
    btc_momentum_val = None   # NUEVO (19/12/2026): se guarda en la operación para medir régimen vs. resultado
    if "BTC/USDT" in config.SYMBOLS and time_left() > 2.0:
        try:
            btc_candles = exchange_client.fetch_ohlcv("BTC/USDT", timeframe="4h", limit=50)
            if btc_candles and len(btc_candles) >= 6:
                btc_momentum = (btc_candles[-1]["c"] - btc_candles[-6]["c"]) / btc_candles[-6]["c"]
                btc_momentum_val = btc_momentum
                if btc_momentum > 0.015:
                    btc_bias = {"direction": "LONG"}
                elif btc_momentum < -0.015:
                    btc_bias = {"direction": "SHORT"}
                else:
                    btc_bias = {"direction": "NEUTRAL"}
        except Exception as e:
            errors.append(f"btc_bias: {e}")
    scan_symbols = config.all_symbols()
    for symbol in scan_symbols:
        if time_left() < 1.0:
            errors.append(f"{symbol}: sin tiempo — se cortó el escaneo (quedaban {len(scan_symbols) - scan_symbols.index(symbol)} símbolo(s))")
            break
        try:
            candles = exchange_client.fetch_ohlcv(symbol)
        except Exception as e:
            errors.append(f"{symbol}: {e}")
            continue

        try:
            snapshot = compute_indicator_snapshot(candles)
            if snapshot:
                snapshots.append((symbol, snapshot))
        except Exception as e:
            errors.append(f"{symbol} snapshot: {e}")

        higher_tf_candles = None
        if time_left() > 2.0:
            try:
                higher_tf_candles = exchange_client.fetch_ohlcv(symbol, timeframe="4h", limit=50)
            except Exception as e:
                errors.append(f"{symbol} 4h: {e}")

        # AUDITORÍA (08/09/2026): antes se llamaba sin min_score, así que
        # corría siempre con el default hardcodeado en signal_engine.py
        # (0.03) sin ningún knob para subirlo -- ver config.CRYPTO_MIN_SCORE.
        # Acciones: sin filtro de sesgo BTC salvo que STOCK_USE_BTC_BIAS=true.
        _bias = btc_bias if (not config.is_stock(symbol) or config.STOCK_USE_BTC_BIAS) else None
        # 28/12/2026: evaluate_crypto_setup para loguear el motivo de descarte
        # por símbolo (histograma crypto_skip_tally en el panel).
        signal, why, _diag = evaluate_crypto_setup(
            candles,
            higher_tf_candles=higher_tf_candles,
            btc_bias=_bias,
            min_score=config.CRYPTO_MIN_SCORE,
            round_trip_cost=getattr(config, "CRYPTO_ROUND_TRIP_COST", 0.002),
            mad_limit=getattr(config, "CRYPTO_MAD_LIMIT", 3.5),
            allow_reversion=getattr(config, "CRYPTO_ALLOW_REVERSION", False),
            allow_ruptura=getattr(config, "CRYPTO_ALLOW_RUPTURA", False),
            min_volume_ratio=getattr(config, "CRYPTO_MIN_VOLUME_RATIO", 1.0),
        )
        # NUEVO (activación OKX live, 20/09/2026): generate_signal() no
        # distingue LONG/SHORT según lo que la cuenta puede operar --
        # una cuenta OKX spot-only no puede vender un activo que no
        # tiene. Se descarta acá, antes de competir por "mejor señal",
        # para que ni siquiera aparezca en logs/Telegram como candidata
        # si ALLOW_SHORT sigue en su default (False). Cuando se confirme
        # que la cuenta soporta short (margin/futuros) y se decida a
        # propósito, ALLOW_SHORT=true la vuelve a habilitar.
        if signal and signal["direction"] == "SHORT" and not config.ALLOW_SHORT:
            why = "short_no_permitido"
            signal = None
        if signal is None:
            skip_reasons[why or "sin_setup"] = skip_reasons.get(why or "sin_setup", 0) + 1
            per_symbol_why[symbol] = why or "sin_setup"
        elif best_signal is None or signal["score"] > best_signal["score"]:
            best_signal, best_symbol = signal, symbol

    # AUDITORÍA (12/09/2026): antes se hacía un db.record_indicator_snapshot()
    # por símbolo DENTRO del loop de arriba (N round-trips secuenciales a
    # Supabase). Se movió a UNA sola llamada batch acá afuera -- ver
    # record_indicator_snapshots() en supabase_db.py para el motivo completo.
    if snapshots:
        try:
            db.record_indicator_snapshots(snapshots)
        except Exception as e:
            errors.append(f"indicator_snapshots batch: {e}")

    if not best_signal:
        for reason, n in skip_reasons.items():
            _bump_crypto_skip(db, reason, n)
        _save_crypto_last_cycle(db, {
            "status": "no_signal",
            "equity": equity,
            "drawdown_pct": dd_pct,
            "skip_reasons": skip_reasons,
            "per_symbol_why": per_symbol_why,
            "scanned": len(per_symbol_why),
            "errors": errors[:10],
        })
        _maybe_send_heartbeat(db, notifier, equity, dd_pct, snapshots)
        return {
            "status": "no_signal",
            "equity": equity,
            "drawdown_pct": dd_pct,
            "errors": errors,
            "skip_reasons": skip_reasons,
            "scanned": len(per_symbol_why),
        }

    # NUEVO (19/12/2026): régimen de BTC al momento de la señal (momentum a 4h: >+1.5% LONG, <-1.5%
    # SHORT, resto NEUTRAL). Viaja dentro de la señal hasta add_open_trade (incluida la ruta de
    # aprobación manual, que lo lee del JSON guardado) y se copia a closed_trades.
    best_signal["btc_bias"] = btc_bias["direction"] if btc_bias else None
    best_signal["btc_momentum"] = round(btc_momentum_val, 5) if btc_momentum_val is not None else None
    notifier.send_alert(f"Señal detectada: {best_symbol} · {best_signal['type']} ({best_signal['direction']})")
    _touch_notification(db)
    # Los descartes del resto de símbolos del ciclo también cuentan en el histograma
    for reason, n in skip_reasons.items():
        _bump_crypto_skip(db, reason, n)
    _save_crypto_last_cycle(db, {
        "status": "signal",
        "symbol": best_symbol,
        "type": best_signal.get("type"),
        "direction": best_signal.get("direction"),
        "score": best_signal.get("score"),
        "tier": best_signal.get("confidence_tier"),
        "vol_regime": best_signal.get("volatility_regime"),
        "skip_reasons": skip_reasons,
        "scanned": len(per_symbol_why) + 1,
    })
    try:
        ticker = exchange_client.fetch_ticker(best_symbol)
    except Exception as e:
        ticker = None
        errors.append(f"{best_symbol} ticker: {e}")
    risk_report = risk_manager.check(best_symbol, best_signal, equity, ticker=ticker)

    if not risk_report["pass"]:
        # FIX (07/09/2026): se pasan los checks completos (no solo el label)
        # para que format_blocked_message pueda usar "fail_reason" cuando
        # existe — ver risk_manager.py.
        failed = [c for c in risk_report["checks"] if not c["ok"]]
        notifier.send_message(format_blocked_message(best_symbol, best_signal, failed))
        _touch_notification(db)
        db.log_decision(best_symbol, best_signal, risk_report, None, "blocked")
        for c in failed:
            label = (c.get("fail_reason") or c.get("label") or "riesgo").split(":")[0][:80]
            _bump_crypto_skip(db, f"riesgo:{label}", 1)
        _save_crypto_last_cycle(db, {
            "status": "blocked",
            "symbol": best_symbol,
            "failed_checks": [c.get("fail_reason") or c.get("label") for c in failed],
            "signal_type": best_signal.get("type"),
            "direction": best_signal.get("direction"),
            "score": best_signal.get("score"),
            "tier": best_signal.get("confidence_tier"),
        })
        return {"status": "blocked", "symbol": best_symbol, "failed_checks": failed}

    plan = compute_plan(best_signal, risk_report, config)

    if not config.LIVE_TRADING:
        notifier.send_message(
            build_memo_markdown(
                best_symbol, best_signal, risk_report, plan,
                header="Posición abierta (papel)",
                footer="modo papel — no se ejecutó nada real, pero queda registrada "
                       "y se va a monitorear hasta que toque target o stop",
            )
        )
        _touch_notification(db)
        # NUEVO (16/09/2026, pedido del usuario): decision_id vincula esta
        # posición con la fila de `decisions` que la originó, y stake_dollars
        # guarda el monto realmente arriesgado -- ambos se copian a
        # closed_trades al cerrar (ver close_trade_with_outcome). REAPLICADO
        # (16/09/2026): un commit paralelo (216146e) había revertido estos
        # kwargs en los 4 call sites de este archivo sin tocar
        # supabase_db.py/db.py (que sí conservaron el soporte) -- quedó a
        # medias, decision_id/stake_dollars volvían a salir NULL siempre.
        decision_id = db.log_decision(best_symbol, best_signal, risk_report, plan, "paper_logged")
        db.add_open_trade(
            best_symbol, best_signal["direction"], plan["entry"], plan["stop"],
            plan["target"], plan["position_size"],
            setup_type=best_signal.get("type"), confidence=best_signal.get("confidence"), score=best_signal.get("score"),
            decision_id=decision_id, stake_dollars=plan.get("risk_amount"),
            btc_bias=best_signal.get("btc_bias"), btc_momentum=best_signal.get("btc_momentum"),
        )
        return {"status": "paper_logged", "symbol": best_symbol}

    if config.AUTO_EXECUTE:
        from executor import Executor
        executor = Executor(exchange_client, config)
        order_detail = executor.execute(best_symbol, plan)
        decision_id = db.log_decision(best_symbol, best_signal, risk_report, plan, "auto_executed", order_detail)
        stop_order = order_detail.get("stop_order") if isinstance(order_detail, dict) else None
        order_id = (
            stop_order.get("id") if isinstance(stop_order, dict)
            else order_detail.get("order", {}).get("id") if isinstance(order_detail, dict) else None
        )
        # FIX (18/09/2026, auditoría — CRÍTICO): antes se guardaba plan["entry"]
        # (el precio TEÓRICO de la señal) también en modo LIVE. Con
        # ORDER_TYPE=market en pares poco líquidos el fill real casi seguro
        # difiere por slippage, así que todo r_multiple/pnl_dollars calculado
        # desde ahí en adelante quedaba referido a un precio de entrada que
        # nunca existió. Ahora se usa el fill real que devuelve executor.py
        # (order_detail["fill_price"]), con fallback a plan["entry"] solo si
        # el exchange no lo devolvió (no debería pasar con status "filled",
        # pero no queremos que add_open_trade reciba None).
        real_entry = (
            order_detail.get("fill_price") if isinstance(order_detail, dict) else None
        ) or plan["entry"]
        db.add_open_trade(
            best_symbol, best_signal["direction"], real_entry, plan["stop"], plan["target"],
            plan["position_size"], order_id,
            setup_type=best_signal.get("type"), confidence=best_signal.get("confidence"), score=best_signal.get("score"),
            decision_id=decision_id, stake_dollars=plan.get("risk_amount"),
            btc_bias=best_signal.get("btc_bias"), btc_momentum=best_signal.get("btc_momentum"),
        )
        notifier.send_message(
            f"\u2705 Orden ejecutada automáticamente en {best_symbol}: {order_detail.get('status')}\n"
            f"Entrada ~{format_money(plan['entry'])} | Stop {format_money(plan['stop'])} | "
            f"Objetivo {format_money(plan['target'])}"
        )
        if isinstance(order_detail, dict) and order_detail.get("stop_order_error"):
            notifier.send_message(
                f"\u26A0\uFE0F {best_symbol}: la entrada se ejecutó pero el STOP-LOSS real "
                f"NO se pudo colocar en el exchange ({order_detail['stop_order_error']}) — "
                f"posición desprotegida, revisar a mano."
            )
        _touch_notification(db)
        return {"status": "auto_executed", "symbol": best_symbol, "order": order_detail}

    # El plazo real de vencimiento (config.PENDING_DECISION_EXPIRY_SECONDS) se
    # muestra ahora en el propio mensaje — antes había que adivinar cuánto
    # tiempo quedaba para responder.
    memo_md = build_memo_markdown(
        best_symbol, best_signal, risk_report, plan,
        deadline_seconds=config.PENDING_DECISION_EXPIRY_SECONDS,
    )
    message_id = notifier.send_approval_request(memo_md)
    if message_id is None:
        decision_id = db.log_decision(best_symbol, best_signal, risk_report, plan, "paper_logged_no_telegram")
        db.add_open_trade(
            best_symbol, best_signal["direction"], plan["entry"], plan["stop"],
            plan["target"], plan["position_size"],
            setup_type=best_signal.get("type"), confidence=best_signal.get("confidence"), score=best_signal.get("score"),
            decision_id=decision_id, stake_dollars=plan.get("risk_amount"),
            btc_bias=best_signal.get("btc_bias"), btc_momentum=best_signal.get("btc_momentum"),
        )
        return {"status": "no_telegram_configured_defaulted_to_paper", "symbol": best_symbol}

    _touch_notification(db)
    db.create_pending_decision(message_id, best_symbol, best_signal, risk_report, plan)
    return {"status": "pending_approval", "symbol": best_symbol, "message_id": message_id}

async def _cycle_endpoint(request: Request):
    expected = os.environ.get("CRON_SECRET")
    auth = request.headers.get("Authorization", "")
    if expected and auth != f"Bearer {expected}":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        result = run_cycle()
        _record_cycle_outcome(result)
        # Fallos reales -> 5xx para que cron-job.org los marque y avise.
        # halted / waiting_for_human_approval / no_signal son estados esperados.
        code = 503 if (result or {}).get("status") in _CYCLE_FAILURE_STATUSES else 200
        return JSONResponse(result, status_code=code)
    except Exception as e:
        _record_cycle_outcome({"status": "error", "detail": str(e)})
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

@app.get("/api/cycle")
async def cycle_get(request: Request):
    return await _cycle_endpoint(request)

@app.post("/api/cycle")
async def cycle_post(request: Request):
    return await _cycle_endpoint(request)

# ────────────────────────────────────────────────────────────────────
# /api/polymarket_cycle y /api/polymarket_resolve
# ────────────────────────────────────────────────────────────────────

def run_polymarket_cycle():
    config = Config
    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    client = PolymarketClient(config)
    notifier = TelegramNotifier(config)
    state_store = SupabaseNotifyStateAdapter(
        db, resend_cooldown_hours=getattr(config, "POLYMARKET_RESEND_COOLDOWN_HOURS", 6.0)
    )
    top_n = int(os.environ.get("POLYMARKET_SERVERLESS_TOP_N", "15"))
    time_budget = float(os.environ.get("POLYMARKET_TIME_BUDGET_SECONDS", "7.5"))
    request_timeout = float(os.environ.get("POLYMARKET_REQUEST_TIMEOUT_SECONDS", "5"))
    result = run_polymarket_cycle_serverless(
        config, client, notifier, db, state_store,
        top_n=top_n, time_budget_seconds=time_budget, request_timeout=request_timeout,
    )
    _check_polymarket_history_health(db, notifier, client)
    return result

async def _polymarket_cycle_endpoint(request: Request):
    expected = os.environ.get("CRON_SECRET")
    auth = request.headers.get("Authorization", "")
    if expected and auth != f"Bearer {expected}":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        result = run_polymarket_cycle()
        return JSONResponse(result, status_code=200)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

@app.get("/api/polymarket_cycle")
async def polymarket_cycle_get(request: Request):
    return await _polymarket_cycle_endpoint(request)

@app.post("/api/polymarket_cycle")
async def polymarket_cycle_post(request: Request):
    return await _polymarket_cycle_endpoint(request)

def run_polymarket_resolve():
    config = Config
    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    client = PolymarketClient(config)
    notifier = TelegramNotifier(config)
    open_before = db.get_open_polymarket_signals()
    # 2026-09-12: se pasa open_before para que check_open_signals no repita
    # la misma query (antes se veían 2 GET idénticos a polymarket_signals
    # en los logs de Vercel, uno acá y otro adentro de check_open_signals).
    check_open_signals(db, client, notifier, config, open_signals=open_before)
    _check_polymarket_history_health(db, notifier, client)
    open_after = db.get_open_polymarket_signals()
    return {
        "status": "ok",
        "open_before": len(open_before),
        "resolved": len(open_before) - len(open_after),
        "open_after": len(open_after),
    }

async def _polymarket_resolve_endpoint(request: Request):
    expected = os.environ.get("CRON_SECRET")
    auth = request.headers.get("Authorization", "")
    if expected and auth != f"Bearer {expected}":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        result = run_polymarket_resolve()
        return JSONResponse(result, status_code=200)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

@app.get("/api/polymarket_resolve")
async def polymarket_resolve_get(request: Request):
    return await _polymarket_resolve_endpoint(request)

@app.post("/api/polymarket_resolve")
async def polymarket_resolve_post(request: Request):
    return await _polymarket_resolve_endpoint(request)


# ────────────────────────────────────────────────────────────────────
# NUEVO (17/12/2026, pedido del usuario): módulo Kalshi (cripto, SIMULADO).
#   /api/kalshi_cycle    -> cron cada ~2 min: busca y guarda señales nuevas
#   /api/kalshi_resolve  -> cron cada ~5 min: cierra señales liquidadas y aplica P&L
# Ver kalshi_signal_engine.py / kalshi_cycle.py. No envía órdenes.
# ────────────────────────────────────────────────────────────────────
def run_kalshi_cycle_job():
    config = Config
    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    return _kalshi_cycle_impl(config, db, KalshiClient(config), SpotFeed(), TelegramNotifier(config))

def run_kalshi_resolve_job():
    config = Config
    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    return _kalshi_resolve_impl(config, db, KalshiClient(config), notifier=TelegramNotifier(config))

async def _kalshi_endpoint(request: Request, job):
    expected = os.environ.get("CRON_SECRET")
    auth = request.headers.get("Authorization", "")
    if expected and auth != f"Bearer {expected}":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        return JSONResponse(job(), status_code=200)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

# ────────────────────────────────────────────────────────────────────
# BTC "Up or Down" 15 min en Polymarket — PAPER (equity $10, stake $1). Crons Bearer CRON_SECRET:
#   /api/btc15m_cycle    -> cada 2 min (*/2 * * * *)
#   /api/btc15m_resolve  -> cada 5 min
# Ver btc15m_engine.py / btc15m_cycle.py. Simula P&L; no envía órdenes on-chain.
# ────────────────────────────────────────────────────────────────────
def run_btc15m_cycle_job():
    config = Config
    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    return _btc15m_cycle_impl(config, db, PolymarketClient(config), SpotFeed(), TelegramNotifier(config))

def run_btc15m_resolve_job():
    config = Config
    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    return _btc15m_resolve_impl(config, db, PolymarketClient(config), notifier=TelegramNotifier(config))

@app.get("/api/btc15m_cycle")
async def btc15m_cycle_get(request: Request):
    return await _kalshi_endpoint(request, run_btc15m_cycle_job)

@app.post("/api/btc15m_cycle")
async def btc15m_cycle_post(request: Request):
    return await _kalshi_endpoint(request, run_btc15m_cycle_job)

@app.get("/api/btc15m_resolve")
async def btc15m_resolve_get(request: Request):
    return await _kalshi_endpoint(request, run_btc15m_resolve_job)

@app.post("/api/btc15m_resolve")
async def btc15m_resolve_post(request: Request):
    return await _kalshi_endpoint(request, run_btc15m_resolve_job)

def run_btc15m_status_job():
    config = Config
    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    return _btc15m_status_impl(config, db, PolymarketClient(config), SpotFeed())

@app.get("/api/btc15m_status")
async def btc15m_status_get(request: Request):
    """Evaluación en vivo BTC 15m (solo lectura). Sin CRON_SECRET: el panel la consulta vía proxy."""
    try:
        return run_btc15m_status_job()
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)


# ────────────────────────────────────────────────────────────────────
# Binance Prediction BTC Up/Down 15m — PAPER Fase 1 (sin órdenes reales).
# Crons Bearer CRON_SECRET:
#   /api/binance15m_cycle    -> cada 2 min
#   /api/binance15m_resolve  -> cada 5 min
# Requiere BINANCE_API_KEY + BINANCE_API_SECRET + BN15M_ENABLED=true
# ────────────────────────────────────────────────────────────────────
def run_binance15m_cycle_job():
    from binance15m_cycle import BinanceSpotFeed, run_binance15m_cycle as _bn15m_cycle
    config = Config
    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    return _bn15m_cycle(config, db, BinanceSpotFeed(), TelegramNotifier(config))

def run_binance15m_resolve_job():
    from binance15m_cycle import run_binance15m_resolve as _bn15m_resolve
    config = Config
    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    return _bn15m_resolve(config, db, notifier=TelegramNotifier(config))

def run_binance15m_status_job():
    from binance15m_cycle import BinanceSpotFeed, run_binance15m_status as _bn15m_status
    config = Config
    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    return _bn15m_status(config, db, BinanceSpotFeed())

@app.get("/api/binance15m_cycle")
async def binance15m_cycle_get(request: Request):
    return await _kalshi_endpoint(request, run_binance15m_cycle_job)

@app.post("/api/binance15m_cycle")
async def binance15m_cycle_post(request: Request):
    return await _kalshi_endpoint(request, run_binance15m_cycle_job)

@app.get("/api/binance15m_resolve")
async def binance15m_resolve_get(request: Request):
    return await _kalshi_endpoint(request, run_binance15m_resolve_job)

@app.post("/api/binance15m_resolve")
async def binance15m_resolve_post(request: Request):
    return await _kalshi_endpoint(request, run_binance15m_resolve_job)

@app.get("/api/binance15m_status")
async def binance15m_status_get(request: Request):
    try:
        return run_binance15m_status_job()
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)


@app.get("/api/kalshi_cycle")
async def kalshi_cycle_get(request: Request):
    return await _kalshi_endpoint(request, run_kalshi_cycle_job)

@app.post("/api/kalshi_cycle")
async def kalshi_cycle_post(request: Request):
    return await _kalshi_endpoint(request, run_kalshi_cycle_job)

@app.get("/api/kalshi_resolve")
async def kalshi_resolve_get(request: Request):
    return await _kalshi_endpoint(request, run_kalshi_resolve_job)

@app.post("/api/kalshi_resolve")
async def kalshi_resolve_post(request: Request):
    return await _kalshi_endpoint(request, run_kalshi_resolve_job)
    
@app.get("/api/polymarket_history")
async def polymarket_history(request: Request):
    """Historial detallado de señales de Polymarket con métricas de rendimiento."""
    expected = os.environ.get("CRON_SECRET")
    auth = request.headers.get("Authorization", "")
    if expected and auth != f"Bearer {expected}":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
        history = db.polymarket_recent_history(limit=20)
        return JSONResponse({"status": "ok", "history": history}, status_code=200)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

# NOTA (03/09/2026): el alias /api/polymarket_track_results se eliminó —
# era el mismo handler que /api/polymarket_resolve, dado de alta como un
# cron SEPARADO en cron-job.org que disparaba casi al mismo segundo cada
# 30 min (trabajo duplicado sobre Supabase/Polymarket, sin ningún
# beneficio). Se decidió mantener /api/polymarket_resolve porque es el
# nombre canónico documentado en el README (tabla de cron-job.org) y el
# que usan los secrets ya cargados (VERCEL_POLYMARKET_RESOLVE_URL). Si
# `check_open_signals` necesita volver a exponerse bajo otro nombre en el
# futuro, agregar el alias acá siguiendo el mismo patrón de arriba.

# ────────────────────────────────────────────────────────────────────
# /api/weather_cycle
# ────────────────────────────────────────────────────────────────────

def run_weather_cycle():
    config = Config
    # DESACTIVADO (22/09/2026): módulo de clima apagado por decisión del
    # usuario (bajo rendimiento + consumo de recursos) -- ver comentario
    # completo en Config.WEATHER_ANALYSIS_ENABLED (config.py). Este return
    # temprano evita instanciar SupabaseDatabase/PolymarketClient/notifier
    # y cualquier llamada de red mientras el flag esté en False.
    if not config.WEATHER_ANALYSIS_ENABLED:
        return {"status": "disabled"}

    # FIX (02/09/2026): el reloj arrancaba después de instanciar SupabaseDatabase
    # y de la query db.get_open_weather_signals() de la línea de abajo -- ese
    # tiempo no se contaba contra ningún budget (mismo patrón de bug que en
    # run_cycle()/api/cycle). Se mueve acá arriba para que todo el handler
    # comparta un único reloj.
    started = time.monotonic()
    # Subido de 8.0 a 18.0 (01/09/2026): con WEATHER_TOP_N=5 y 5 fuentes por
    # estación (NWS×2 + Open-Meteo + METAR + TAF), 8s alcanzaba para 1-2
    # estaciones como mucho y el resto quedaba "sin_tiempo" en casi todas
    # las corridas. Con maxDuration=25 en vercel.json, 18s deja ~7s de
    # margen para el resto del handler (fetch inicial de eventos, notif. a
    # Telegram, escritura a Supabase). Si cron-job.org tiene su propio
    # timeout de request, confirmar que sea mayor a 18-20s o va a cortar la
    # conexión antes de que Vercel termine.
    time_budget = float(os.environ.get("WEATHER_TIME_BUDGET_SECONDS", "18.0"))

    def time_left():
        return time_budget - (time.monotonic() - started)

    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    client = PolymarketClient(config)
    notifier = TelegramNotifier(config)
    state_store = WeatherNotifyStateStore(
        db, resend_cooldown_hours=config.WEATHER_RESEND_COOLDOWN_HOURS
    )
    # Hallazgo 01/09/2026: should_notify() permite reenviar la alerta de
    # Telegram cuando el EV sube ≥20% aunque el condition_id sea el mismo
    # de antes (tiene sentido: avisar que la oportunidad mejoró) — pero eso
    # también insertaba una fila NUEVA en weather_signals cada vez, aunque
    # fuera el mismo mercado todavía sin resolver. Como las dos filas de un
    # mismo mercado siempre resuelven igual, el win rate/Brier score las
    # contaba como dos ensayos independientes en vez de uno. Se trackean acá
    # los condition_id ya abiertos para no duplicar el registro (el reenvío
    # de Telegram sigue funcionando igual, solo no se vuelve a insertar).
    open_signals_now = db.get_open_weather_signals()
    open_condition_ids = {s["condition_id"] for s in open_signals_now}

    # AUDITORÍA (06/09/2026, usuario reportó varias señales abiertas por
    # ciudad el mismo día): el dedupe de arriba es por condition_id (un
    # bucket puntual), pero cada evento de clima trae varios buckets
    # (rangos de temperatura) que son resultados MUTUAMENTE EXCLUYENTES
    # de un mismo número real -- la máxima del día. Nada impedía que el
    # ciclo abriera un bucket, y en una corrida posterior abriera OTRO
    # bucket distinto para el mismo (estación, día) -- confirmado en
    # producción: NYC y Miami llegaron a tener 4 señales abiertas
    # simultáneas cada una para el mismo día. No es el mismo bug que el
    # de MLB (ahí eran dos mercados apostando exactamente lo mismo dos
    # veces); acá cada bucket es una apuesta distinta y en principio
    # válida -- pero todas dependen del mismo número real, así que
    # acumularlas sin límite es exposición correlacionada sin ningún tope,
    # justo lo que MAX_CORRELATED_POSITIONS evita del lado de cripto.
    # Mismo criterio que game_pk en MLB: como mucho una señal abierta por
    # (estación, evento) a la vez.
    open_events = {(s["station_icao"], s["event_title"]) for s in open_signals_now}

    # NUEVO (08/09/2026, evidencia real: el mismo condition_id comprado dos
    # veces el 07/09 -- "82-83°F NYC" y "64-65°F Seattle", parado las dos
    # veces): ver get_stopped_weather_condition_ids en supabase_db.py para
    # el porqué. Se consulta una sola vez por ciclo, igual que
    # open_condition_ids/open_events de arriba.
    stopped_condition_ids = db.get_stopped_weather_condition_ids()

    # FIX C (15/09/2026): limit=20 fijo dejaba afuera ciudades con estación
    # confirmada pero menor liquidez -- confirmado en producción: Seattle
    # (KSEA, en STATION_MAP desde el 06/09) no apareció en el lote de 20
    # eventos ordenados por volume24hr porque 12+ ciudades sin estación
    # (Paris, Hong Kong, London, Tokyo...) tenían más liquidez y llenaron
    # el cupo antes de llegar a ella. Configurable por si hace falta bajarlo
    # de nuevo (una sola llamada a /events, no debería pesar mucho más).
    fetch_limit = int(os.environ.get("WEATHER_FETCH_LIMIT", "50"))
    events = client.fetch_weather_events(limit=fetch_limit, time_budget_seconds=time_budget * 0.5)
    if not events:
        return {"status": "no_events"}

    top_n = int(os.environ.get("WEATHER_TOP_N", "5"))

    # DIAGNÓSTICO (14/09/2026): se conserva el lote COMPLETO traído por
    # fetch_weather_events antes de recortarlo a top_n. Motivo: el
    # `events_found` que devolvía este handler se calculaba DESPUÉS del
    # recorte (`events = sorted_events[:top_n]`), así que siempre reportaba
    # como mucho top_n (=5 por default) sin importar cuántos eventos
    # hubiera traído Polymarket realmente -- un `events_found: 5` NO
    # probaba que solo hubiera 5 eventos de clima activos. Con esto se
    # puede distinguir "Polymarket no trajo Miami/Chicago/LA/Seattle" de
    # "sí los trajo pero quedaron fuera del top_n".
    all_events = list(events)

    def _station_icao(e):
        st = resolve_station(e.get("title") or "", override_icao=getattr(config, "WEATHER_STATION_OVERRIDE", None))
        return st.get("icao") if st else None

    def _liquidity(e):
        return sum(m.get("liquidity", 0) for m in (e.get("markets") or []))

    sorted_events = sorted(
        events,
        key=lambda e: (
            0 if _station_icao(e) else 1,
            -_liquidity(e),
        ),
    )

    # FIX B (15/09/2026): antes, si sobraban slots del top_n tras meter las
    # ciudades con estación, se rellenaban con eventos SIN estación
    # (sorted_events los deja al final pero siguen entrando si top_n no se
    # llenó antes) -- confirmado en producción: el 5º slot se lo llevó
    # "Hantavirus pandemic in 2026?" (el tag 84 "Weather" de Polymarket
    # incluye mercados de salud, no solo temperatura), que garantizado iba
    # a salir "no_station" y no aportaba nada. Un evento sin estación NUNCA
    # puede generar señal (resolve_station devuelve None => no_station en
    # generate_weather_signal), así que escanearlo es tiempo de presupuesto
    # tirado -- se restringe la selección a solo eventos CON estación.
    with_station = [e for e in sorted_events if _station_icao(e)]

    # WEATHER_PINNED_ICAO (default KMIA, pedido de LS 01/09/2026): esa
    # estación siempre entra al lote de este ciclo, aunque su liquidez no
    # alcance para colarse en el top_n por ranking normal. El resto de los
    # slots se llena con el orden de siempre (por liquidez, ya filtrado a
    # solo estaciones conocidas por el fix B de arriba).
    pinned_icao = getattr(config, "WEATHER_PINNED_ICAO", None)
    if pinned_icao:
        pinned = [e for e in with_station if _station_icao(e) == pinned_icao]
        rest = [e for e in with_station if _station_icao(e) != pinned_icao]
        events = (pinned[:1] + rest)[:top_n]
    else:
        events = with_station[:top_n]

    # DIAGNÓSTICO (14/09/2026): inventario de TODO el lote, no solo del
    # top_n que se escanea. Para cada evento traído: título, ICAO resuelto
    # (None = ciudad sin estación en STATION_MAP), liquidez sumada de sus
    # buckets, y si entró o no al lote de este ciclo. Sale tanto en la
    # respuesta JSON (visible desde cron-job.org / el navegador) como en
    # stdout, que Vercel captura en los runtime logs.
    _selected_ids = {id(e) for e in events}
    candidates = [
        {
            "title": e.get("title"),
            "station": _station_icao(e),
            "liquidity": round(_liquidity(e), 2),
            "selected": id(e) in _selected_ids,
        }
        for e in sorted_events
    ]
    print(
        "weather_cycle diagnostico: fetched=%d (limit=%d) con_estacion=%d top_n=%d pinned=%s | %s"
        % (
            len(all_events),
            fetch_limit,
            sum(1 for c in candidates if c["station"]),
            top_n,
            pinned_icao,
            "; ".join(
                "%s [%s] liq=%s %s"
                % (c["title"], c["station"] or "SIN_ESTACION", c["liquidity"],
                   "SELECCIONADO" if c["selected"] else "descartado")
                for c in candidates
            ),
        )
    )

    # AUDITORÍA (03/09/2026): tope de señales enviadas por corrida -- ver
    # MAX_WEATHER_SIGNALS_PER_CYCLE en config.py para el porqué. Antes no
    # existía ningún límite acá, a diferencia del módulo de Polymarket.
    max_sent_per_cycle = getattr(config, "MAX_WEATHER_SIGNALS_PER_CYCLE", 2)

    sent = 0
    scanned = 0
    detail = []
    # RESTAURADO (17/09/2026): esto se había subido bien (commit 2e2d4b0) y
    # se perdió en 408f1e1 ("Clean up app.py by removing unused comments")
    # -- el nombre del commit describe una limpieza cosmética, pero borró
    # el bloque funcional entero (acumulador, logging por bucket, insert
    # final y candidates_logged en la respuesta). Sin este caller, el
    # método record_weather_candidates en supabase_db.py quedó sin uso
    # visible y se borró 2 commits después (1392ff3) como "código muerto".
    # Acumula un row por bucket evaluado (todos, pasen o no el filtro de
    # EV) para loguear en weather_candidates al final del ciclo -- ver
    # record_weather_candidates en supabase_db.py. Un solo insert batch al
    # final, no uno por evento, mismo criterio que record_indicator_snapshots.
    candidate_rows = []
    for event in events:
        if time_left() < 1.0:
            detail.append({"title": event["title"], "status": "sin_tiempo"})
            break
        if sent >= max_sent_per_cycle:
            detail.append({"title": event["title"], "status": "tope_de_ciclo_alcanzado"})
            break
        scanned += 1
        try:
            # FIX (02/09/2026): se propaga time_left para que NWS/METAR/TAF
            # usen timeouts dinámicos según el budget restante, no fijos
            # (ver _capped_timeout en weather_signal_engine.py) -- esto es
            # lo que evita el 504 intermitente.
            signal = generate_weather_signal(
                event, config, min_ev=config.WEATHER_MIN_EV, min_price=config.WEATHER_MIN_PRICE,
                time_left_fn=time_left, client=client,
            )
        except Exception as e:
            detail.append({"title": event["title"], "status": "error", "error": str(e)})
            continue

        detail_entry = {"title": event["title"], "status": signal.get("status")}
        if signal.get("reason"):
            detail_entry["reason"] = signal["reason"]
        # FIX A (15/09/2026): antes, un evento con status "ok" pero
        # best_trade=None (ninguno de sus buckets pasó los filtros) no
        # dejaba ningún rastro de POR QUÉ -- confirmado en producción:
        # Miami/NYC/LA/Chicago evaluaron "ok" los 4 pero signals_sent=0,
        # sin forma de saber si fue liquidez real bajo el piso, EV real
        # bajo el umbral (contra el ask real del book, no el de Gamma), o
        # EV por encima del techo de sanidad -- las 3 ramas que arma
        # discard_notes en generate_weather_signal ya existían pero nunca
        # salían de la función.
        if signal.get("status") == "ok" and not signal.get("best_trade") and signal.get("discard_notes"):
            detail_entry["discard_notes"] = signal["discard_notes"]
        detail.append(detail_entry)

        # RESTAURADO (17/09/2026, ver nota completa junto a candidate_rows
        # más arriba): loguea CADA bucket evaluado (pasen o no el filtro de
        # EV) para weather_candidates -- ver record_weather_candidates en
        # supabase_db.py y la auditoría 14-16/09. Corre para todo evento
        # "ok", no solo los que terminan en best_trade -- es justo la
        # población que faltaba para poder calibrar
        # WEATHER_MIN_EV/WEATHER_BASE_SIGMA_F más adelante (weather_signals
        # solo tiene los que YA pasaron el filtro, sesgados por selección).
        if signal.get("status") == "ok" and signal.get("buckets"):
            icao = (signal.get("station") or {}).get("icao")
            best_condition_id = (signal.get("best_trade") or {}).get("condition_id")
            for b in signal["buckets"]:
                candidate_rows.append({
                    "event_title": event["title"],
                    "station_icao": icao,
                    "target_date": signal.get("target_date"),
                    "condition_id": b.get("condition_id"),
                    "question": b.get("question"),
                    "my_prob": b.get("my_prob"),
                    "raw_my_prob": b.get("raw_my_prob"),
                    "market_price": b.get("market_price"),
                    "ev": b.get("ev"),
                    "liquidity": b.get("liquidity"),
                    "center_estimate_f": signal.get("center_estimate_f"),
                    "sigma": signal.get("sigma"),
                    "confidence_penalty": signal.get("confidence_penalty"),
                    "trajectory_slope_f_per_hr": signal.get("trajectory_slope_f_per_hr"),
                    "effective_min_ev": signal.get("min_ev_threshold"),
                    "min_price": config.WEATHER_MIN_PRICE,
                    "verified": signal.get("settlement_verified"),
                    "is_best_trade": bool(best_condition_id) and b.get("condition_id") == best_condition_id,
                    "discard_notes": signal.get("discard_notes") or None,
                })

        if signal.get("status") == "sin_tiempo":
            break
        if signal.get("status") != "ok" or not signal.get("best_trade"):
            continue

        best = signal["best_trade"]
        event_key = (signal["station"].get("icao"), event["title"])
        if event_key in open_events and best["condition_id"] not in open_condition_ids:
            detail.append({"title": event["title"], "status": "ya_hay_señal_abierta_para_este_dia_ciudad"})
            continue

        # NUEVO (08/09/2026, evidencia real encontrada al analizar
        # producción: mismo condition_id comprado, parado, y recomprado más
        # barato un par de horas después -- ver
        # get_stopped_weather_condition_ids en supabase_db.py). Este es el
        # patrón que de verdad estaba pasando (distinto de mi hipótesis
        # original de "persigue la temperatura subiendo bucket por
        # bucket"): el EV se infla solo cuando el precio cae más rápido de
        # lo que el modelo actualiza my_prob entre ciclos, así que el mismo
        # bucket que se acaba de derrumbar se vuelve a ver "atractivo". Un
        # stop ya es la señal de que el mercado sabe algo que el modelo
        # todavía no absorbió -- no se reintenta el MISMO bucket ese día
        # (el tope de abajo sigue permitiendo intentar un bucket DISTINTO).
        if best["condition_id"] in stopped_condition_ids:
            detail.append({"title": event["title"], "status": "bucket_ya_paro_hoy_no_se_reintenta"})
            continue

        # NUEVO (07/09/2026, usuario reportó "compra varias veces al día
        # para la misma ciudad a medida que sube la temperatura"): el
        # guard de arriba solo evita señales SIMULTÁNEAS -- esto tapa el
        # patrón de reabrir un bucket nuevo cada vez que el anterior se
        # cierra por stop mientras la temperatura real sigue subiendo
        # (ver count_weather_signals_for_event en supabase_db.py). Solo
        # se consulta si el bucket es realmente nuevo (no un reenvío del
        # mismo condition_id ya registrado), para no gastar una llamada
        # extra a Supabase en el caso común de "ya está todo abierto,
        # nada que hacer".
        if best["condition_id"] not in open_condition_ids:
            attempts_today = db.count_weather_signals_for_event(signal["station"].get("icao"), event["title"])
            max_per_event = getattr(config, "WEATHER_MAX_SIGNALS_PER_EVENT", 2)
            if attempts_today >= max_per_event:
                detail.append({
                    "title": event["title"],
                    "status": "tope_de_intentos_por_dia_ciudad_alcanzado",
                    "attempts_today": attempts_today,
                })
                continue

        if not state_store.should_notify(best["condition_id"], best["ev"]):
            continue

        memo = build_weather_memo(signal, markdown=True)
        if not memo:
            continue
        try:
            notifier.send_message(memo)
            state_store.record_notified(best["condition_id"], best["ev"])
            sent += 1
            if best["condition_id"] in open_condition_ids:
                detail.append({"title": event["title"], "status": "reenvio_sin_duplicar_registro"})
            else:
                try:
                    stop = best["market_price"] * (1 - config.WEATHER_MLB_STOP_LOSS_PCT)
                    db.record_weather_signal(
                        best["condition_id"], best["question"], event["title"],
                        signal["station"].get("icao"), best["my_prob"], best["market_price"],
                        best["ev"], signal["center_estimate_f"], signal["sigma"],
                        best.get("yes_token_id"), stop=stop,
                        # NUEVO (08/09/2026): ver AUDITORÍA en
                        # supabase_db.py.record_weather_signal.
                        target_date=signal.get("target_date"),
                        trajectory_slope_f_per_hr=signal.get("trajectory_slope_f_per_hr"),
                    )
                    open_condition_ids.add(best["condition_id"])
                    open_events.add(event_key)
                except Exception as e:
                    detail.append({"title": event["title"], "status": "error_registro", "error": str(e)})
        except Exception as e:
            detail.append({"title": event["title"], "status": "error_envio", "error": str(e)})

    # RESTAURADO (17/09/2026, ver nota junto a candidate_rows más arriba):
    # un solo insert batch con TODOS los buckets evaluados en este ciclo --
    # mismo criterio que record_indicator_snapshots, no sumar round-trips
    # al presupuesto de 25s. Envuelto en try/except propio: si esto falla,
    # no debe tirar abajo la respuesta del ciclo (que ya mandó las señales
    # reales si las hubo) -- es instrumentación para calibrar más adelante,
    # no una señal.
    if candidate_rows and time_left() > 1.0:
        try:
            db.record_weather_candidates(candidate_rows)
        except Exception as e:
            print(f"[weather_candidates] no se pudo loguear ({len(candidate_rows)} filas): {e}")

    return {
        "status": "ok",
        # CORREGIDO (14/09/2026): antes era len(events) DESPUÉS del recorte
        # a top_n, así que nunca podía superar top_n (=5) y daba la falsa
        # impresión de que Polymarket solo había devuelto 5 eventos.
        "events_fetched": len(all_events),
        "fetch_limit": fetch_limit,
        "events_with_station": sum(1 for c in candidates if c["station"]),
        "events_found": len(events),
        "events_scanned": scanned,
        "signals_sent": sent,
        "candidates_logged": len(candidate_rows),
        "candidates": candidates,
        "detail": detail,
    }

async def _weather_cycle_endpoint(request: Request):
    expected = os.environ.get("CRON_SECRET")
    auth = request.headers.get("Authorization", "")
    if expected and auth != f"Bearer {expected}":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        result = run_weather_cycle()
        return JSONResponse(result, status_code=200)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

@app.get("/api/weather_cycle")
async def weather_cycle_get(request: Request):
    return await _weather_cycle_endpoint(request)

@app.post("/api/weather_cycle")
async def weather_cycle_post(request: Request):
    return await _weather_cycle_endpoint(request)


def run_mlb_cycle():
    """
    Ciclo de MLB: escanea mercados activos de Polymarket, se queda con los
    que resolve_team_id() reconoce como moneyline de MLB (dos equipos
    válidos en yes_label/no_label), y les corre generate_mlb_signal().

    Mismo patrón de dedupe que run_weather_cycle(): un condition_id ya
    abierto no se vuelve a insertar en mlb_signals aunque vuelva a
    aparecer en el scan (el envío de Telegram si acaso sí se repite --
    ver AUDITORÍA de should_notify en el flujo de clima; acá todavía no
    hay ese reenvío por mejora de EV, se agrega si hace falta más adelante).

    AUDITORÍA (05/09/2026, usuario reportó 18 señales abiertas para 15
    partidos): el dedupe de arriba es por condition_id, pero Polymarket
    puede listar más de un mercado moneyline para el mismo partido con
    condition_id DISTINTO (confirmado en producción: game_pk 823335 tenía
    dos filas abiertas, mismo partido y misma pregunta "Los Angeles Angels
    vs. Pittsburgh Pirates", condition_id distinto, 15 minutos de
    diferencia). Deduplicar solo por condition_id no detecta esto -- se
    agrega un segundo dedupe por game_pk (un partido = una sola señal
    abierta a la vez, sin importar cuántos mercados/condition_id distintos
    lo referencien), mismo espíritu que has_open_trade_for_symbol() en
    risk_manager.py para cripto: no duplicar exposición al mismo riesgo
    subyacente por venir de una fuente distinta.

    NOTA (04/09/2026): mientras este ciclo y el genérico de Polymarket
    corran los dos, un mercado de MLB puede recibir señal de ambos --
    todavía no se agregó el salteo en polymarket_main.py a propósito (ver
    conversación de diseño), para no dejar una ventana sin ninguna señal
    de MLB mientras esto se prueba. Agregar el salteo una vez que este
    ciclo esté generando señales razonables.
    """
    config = Config
    if not getattr(config, "MLB_ANALYSIS_ENABLED", True):
        return {"status": "disabled"}

    started = time.monotonic()
    time_budget = float(os.environ.get("MLB_TIME_BUDGET_SECONDS", "18.0"))

    def time_left():
        return time_budget - (time.monotonic() - started)

    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    client = PolymarketClient(config)
    notifier = TelegramNotifier(config)

    open_signals_now = db.get_open_mlb_signals()
    open_condition_ids = {s["condition_id"] for s in open_signals_now}
    open_game_pks = {s["game_pk"] for s in open_signals_now}
    # AUDITORÍA (16/09/2026): ver get_todays_stopped_mlb_keys() en
    # supabase_db.py -- complementa el dedupe de arriba (que solo cubre
    # señales todavía abiertas) para no re-señalar la misma apuesta ya
    # cortada por stop en el día.
    todays_stopped_keys = db.get_todays_stopped_mlb_keys()

    # AUDITORÍA (05/09/2026): ver comentario de current_mlb_date() en
    # mlb_signal_engine.py -- time.strftime() usa la hora del servidor
    # (UTC en Vercel), que durante el horario pico de partidos de MLB
    # (7-10pm ET) ya está en el día calendario siguiente respecto a
    # Eastern, y pedía el schedule del día equivocado.
    mlb_date = current_mlb_date()
    today_games = fetch_probable_pitchers_for_date(mlb_date)
    if not today_games:
        return {"status": "no_games_today"}

    scan_limit = int(os.environ.get("MLB_MARKET_SCAN_LIMIT", "150"))

    # AUDITORÍA (05/09/2026): antes esto era un único fetch_active_markets
    # genérico (top-N por volume24hr de TODO Polymarket), y se detectó en
    # producción un ciclo con games_today=15 y markets_scanned=0 -- los
    # mercados de MLB de temporada regular tienen volumen bajo frente a
    # cripto/política y simplemente no entraban en ese top-N. Se prueba
    # primero por tag_id (targeted, mismo patrón que fetch_weather_events
    # con WEATHER_TAG_ID) y solo si eso falla o no devuelve nada se cae al
    # scan genérico de antes, como respaldo.
    mlb_tag_id = resolve_mlb_tag_id(client)
    markets_raw = []
    fetch_path = "tag_id"
    if mlb_tag_id is not None:
        markets_raw = client.fetch_active_markets(limit=scan_limit, extra_params={"tag_id": mlb_tag_id}, timeout=8)
    if not markets_raw:
        fetch_path = "scan_generico_respaldo"
        markets_raw = client.fetch_active_markets(limit=scan_limit, timeout=8)
    if not markets_raw:
        return {"status": "no_markets"}

    max_sent_per_cycle = getattr(config, "MAX_MLB_SIGNALS_PER_CYCLE", 3)
    min_confidence = getattr(config, "MLB_MIN_CONFIDENCE", 2)

    sent = 0
    scanned = 0
    detail = []
    for market_raw in markets_raw:
        if time_left() < 1.0:
            detail.append({"status": "sin_tiempo"})
            break
        if sent >= max_sent_per_cycle:
            detail.append({"status": "tope_de_ciclo_alcanzado"})
            break

        market = client.parse_market_for_analysis(market_raw)
        if not market:
            continue

        # Filtro de "¿esto es MLB?" -- si no matchea dos equipos, no es de
        # este motor, se lo deja pasar de largo (el genérico lo puede
        # tomar, si corresponde, sin que este ciclo interfiera).
        if not resolve_team_id(market.get("yes_label")) or not resolve_team_id(market.get("no_label")):
            continue

        scanned += 1
        if market["condition_id"] in open_condition_ids:
            detail.append({"question": market["question"], "status": "ya_abierta"})
            continue

        try:
            price_history = []
            if market.get("yes_token_id"):
                price_history = client.fetch_price_history(market["yes_token_id"], interval="1d", fidelity=60)
            signal = generate_mlb_signal(
                market, min_ev=getattr(config, "MLB_MIN_EV", 0.05),
                season=mlb_date[:4], today_games=today_games,
                price_history=price_history,
            )
        except Exception as e:
            detail.append({"question": market.get("question"), "status": "error", "error": str(e)})
            continue

        if not signal:
            continue
        if signal["game_pk"] in open_game_pks:
            detail.append({"question": market["question"], "status": "partido_ya_tiene_señal_abierta"})
            continue
        # AUDITORÍA (16/09/2026): ver get_todays_stopped_mlb_keys() en
        # supabase_db.py -- evita re-señalar la MISMA dirección de un
        # partido que ya se cortó por stop hoy. Si direction cambió
        # (el modelo pasó a favorecer al otro equipo), se deja pasar.
        if (signal["game_pk"], signal["direction"]) in todays_stopped_keys:
            detail.append({"question": market["question"], "status": "misma_direccion_ya_cortada_por_stop_hoy"})
            continue
        if signal["confidence"] < min_confidence:
            detail.append({"question": market["question"], "status": "confianza_insuficiente"})
            continue

        memo = build_mlb_memo(signal)
        if not memo:
            continue
        try:
            # FIX (08/09/2026): se invierte el orden -- antes se mandaba el
            # mensaje de Telegram y RECIÉN DESPUÉS se intentaba guardar en
            # Supabase. Si el insert fallaba (como pasó de hecho: las 6
            # columnas nuevas de estimate_win_probability no existían
            # todavía en la tabla real, ver migración
            # 2026-09-07_add_win_probability_components_to_mlb_signals.sql),
            # la alerta ya había salido pero la señal nunca quedaba
            # registrada -- ni en open_game_pks/open_condition_ids, así que
            # el mismo partido podía volver a alertarse en el próximo
            # ciclo, sin límite. Guardar primero: si el insert falla, no
            # sale ninguna alerta (falso negativo, silenciable) en vez de
            # una alerta que después se repite sin parar (falso positivo
            # que además ensucia el chat).
            # AUDITORÍA (16/09/2026): ver MLB_STOP_LOSS_ENABLED en config.py --
            # desactivado por default, el análisis con datos reales
            # (analyze_mlb_stop_losses.py) mostró que este stop cortaba ~80%
            # de señales que terminaban ganando. stop=None hace que
            # run_mlb_track_results ni siquiera chequee el book contra un
            # stop (mismo `if stop is not None:` que ya usa el flujo de
            # clima), la señal corre hasta la resolución real del partido.
            stop = (
                signal["market_price"] * (1 - config.WEATHER_MLB_STOP_LOSS_PCT)
                if getattr(config, "MLB_STOP_LOSS_ENABLED", False) else None
            )
            # NUEVO (24/09/2026): evidencia de ejecutabilidad. La señal se
            # genera con el precio de Gamma (último trade); acá se registra,
            # sin operar ni filtrar, el ask/bid reales del book, la fee taker
            # estimada y el EV neto contra el ask, para medir cuánto del
            # edge sobrevive al precio real antes de considerar ejecución.
            # Si el book no responde o no queda tiempo, quedan en None.
            ask_at_signal = bid_at_signal = est_fee = ev_at_ask_net = None
            if signal.get("token_id") and time_left() > 3.0:
                book = client.fetch_order_book_snapshot(
                    signal["token_id"], timeout=min(6.0, time_left() - 1.0),
                )
                if book:
                    ask_at_signal = book.get("best_ask")
                    bid_at_signal = book.get("best_bid")
                    if ask_at_signal:
                        fee_rate = getattr(config, "MLB_TAKER_FEE_RATE", 0.05)
                        est_fee = round(fee_rate * ask_at_signal * (1 - ask_at_signal), 5)
                        ev_at_ask_net = round(signal["my_prob"] / (ask_at_signal + est_fee) - 1, 4)
            # NUEVO (03/10/2026, pedido del usuario): no operar si, contra el ask
            # real y después de comisión, el EV esperado ya es menor al mínimo
            # (ver MLB_MIN_EV_NET en config.py). Si no hay ask, no bloquea.
            min_ev_net = getattr(config, "MLB_MIN_EV_NET", 0.02)
            if ev_at_ask_net is not None and ev_at_ask_net < min_ev_net:
                detail.append({
                    "question": market["question"],
                    "status": "descartada_ev_neto",
                    "ev_at_ask_net": ev_at_ask_net,
                })
                continue
            db.record_mlb_signal(
                signal["condition_id"], signal["game_pk"], signal["question"],
                signal["home_team"], signal["away_team"], signal["direction"],
                signal["my_prob"], signal["market_price"], signal["ev"],
                signal["confidence"], signal["confidence_penalty"], signal["token_id"],
                stop=stop,
                # AUDITORÍA (07/09/2026): componentes de estimate_win_probability()
                # propagados por generate_mlb_signal() -- ver auditoría en
                # mlb_signal_engine.py y supabase_db.py.
                home_win_pct=signal.get("home_win_pct"), away_win_pct=signal.get("away_win_pct"),
                era_home=signal.get("era_home"), era_away=signal.get("era_away"),
                pitcher_edge=signal.get("pitcher_edge"), home_field_edge=signal.get("home_field_edge"),
                raw_my_prob=signal.get("raw_my_prob"), model_version=signal.get("model_version"),
                ask_at_signal=ask_at_signal, bid_at_signal=bid_at_signal,
                est_fee_per_share=est_fee, ev_at_ask_net=ev_at_ask_net,
                game_start_ts=signal.get("game_date"),
            )
            notifier.send_message(memo)
            open_condition_ids.add(signal["condition_id"])
            open_game_pks.add(signal["game_pk"])
            sent += 1
            detail.append({"question": market["question"], "status": "enviada"})
        except Exception as e:
            detail.append({"question": market["question"], "status": "error_registro_o_envio", "error": str(e)})

    return {
        "status": "ok",
        "games_today": len(today_games),
        "markets_scanned": scanned,
        "signals_sent": sent,
        "mlb_market_fetch": fetch_path,
        "mlb_tag_id": mlb_tag_id,
        "detail": detail,
    }


async def _mlb_cycle_endpoint(request: Request):
    expected = os.environ.get("CRON_SECRET")
    auth = request.headers.get("Authorization", "")
    if expected and auth != f"Bearer {expected}":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        result = run_mlb_cycle()
        return JSONResponse(result, status_code=200)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

@app.get("/api/mlb_cycle")
async def mlb_cycle_get(request: Request):
    return await _mlb_cycle_endpoint(request)

@app.post("/api/mlb_cycle")
async def mlb_cycle_post(request: Request):
    return await _mlb_cycle_endpoint(request)

# ────────────────────────────────────────────────────────────────────
# /api/mlb_track_results
# ────────────────────────────────────────────────────────────────────
# RESTAURADO (17/09/2026): esta función se había perdido en producción --
# el commit 216146e ("Remove decision_id variable assignment from
# log_decision calls") la borró de acá, camuflada dentro de un commit sobre
# un tema completamente distinto (decision_id de cripto). No hubo forma de
# verlo en el diffstat del commit sin abrirlo entero. Sus 2 call sites de
# más abajo (el atajo "no_open_signals" y el return final) y el logging
# inline dentro del loop de stops también se perdieron en el mismo commit
# -- se restauran los 3 puntos juntos. La tabla mlb_price_snapshots en
# Supabase nunca se tocó (116 filas del 16/09 entre 12:16 y 19:16, justo
# hasta que se cortó esto); esto solo restaura el código.
def _track_mlb_stop_shadows(db, client, time_left):
    """NUEVO (16/09/2026, pedido del usuario): sigue observando el precio de
    señales de MLB YA cerradas por stop, un rato más, solo para calibración
    -- ver record_mlb_price_snapshot en supabase_db.py y la auditoría larga
    en el bloque de stop más abajo (82.2% de los stops de MLB terminaron
    ganando el partido real). No reabre ni modifica la señal ni el equity
    -- la posición real ya está cerrada, esto es puramente instrumentación
    para responder en unas semanas si el 20% fijo (WEATHER_MLB_STOP_LOSS_PCT)
    es un ancho razonable para MLB o si conviene ensancharlo/hacerlo
    adaptativo como en cripto.

    Se corre al final de run_mlb_track_results(), con el mismo presupuesto
    de tiempo ya agotándose (time_left compartido) -- si no queda margen,
    simplemente no se llega a loguear nada este ciclo y se reintenta en el
    próximo, sin arriesgar el 504 que ya se diagnosticó en la auditoría del
    12/09."""
    if time_left() < 2.0:
        return {"checked": 0, "note": "sin tiempo"}
    candidates = db.get_recent_stopped_mlb_signals_for_shadow(hours=5)
    checked = 0
    for sig in candidates:
        if time_left() < 1.0:
            break
        token_id = sig.get("token_id")
        if not token_id:
            continue
        book = client.fetch_order_book_snapshot(token_id)
        if not book:
            continue
        db.record_mlb_price_snapshot(
            sig["id"], sig.get("game_pk"),
            best_bid=book.get("best_bid"), best_ask=book.get("best_ask"),
            phase="post_stop",
        )
        checked += 1
    return {"checked": checked, "candidates": len(candidates)}


def run_mlb_track_results():
    """NUEVO (06/09/2026): resolve_mlb_signal() existía en supabase_db.py
    desde que se agregó el motor de MLB, pero nada lo llamaba -- las
    señales quedaban abiertas para siempre incluso después de terminado
    el partido, a diferencia de clima (run_weather_track_results) y
    Polymarket (polymarket_track_results.check_open_signals), que sí
    tienen su ciclo de cierre. Mismo patrón que esos dos: se revisa cada
    señal abierta, se consulta si el partido real ya terminó
    (fetch_game_result -- status Final), y si sí, se resuelve.

    outcome: "win" si el lado comprado ganó el partido, "loss" si
    perdió -- direction="YES" compró al home_team, "NO" compró al
    away_team (mismo esquema que ya usa schema.sql para mlb_signals).

    AUDITORÍA (12/09/2026, timeout real en producción a las 12:00:06 con
    504 FUNCTION_INVOCATION_TIMEOUT a los 25s): esta función no tenía
    ningún presupuesto de tiempo -- a diferencia de run_cycle() (time_left())
    y check_open_signals() de Polymarket (time_budget_seconds) -- pese a
    hacer, por CADA señal abierta con stop, una llamada de red real a
    fetch_order_book_snapshot() (timeout=15s) antes incluso de llegar a
    fetch_game_result() (timeout=6s). Confirmado en Supabase: las 14
    señales de MLB abiertas en ese momento tenían TODAS stop y token_id
    cargados, o sea las 14 entraban a esa rama -- con solo 2 de esas 14
    llamadas tardando cerca de su timeout de 15s ya se superaban los 25s
    del maxDuration de vercel.json, sin ninguna forma de cortar antes.
    Se agrega el mismo patrón de time_left() que ya usa run_cycle(): si el
    presupuesto se agota a mitad del loop, se corta ahí, se devuelven las
    señales ya resueltas hasta ese punto (el trabajo hecho no se pierde --
    cada resolve_mlb_signal()/apply_binary_signal_pnl() ya commitea antes
    de pasar a la siguiente señal) y las que quedaron pendientes se
    reintentan solas en la próxima corrida del cron, en vez de que TODA la
    invocación termine en 504 sin dejar rastro de qué sí se alcanzó a
    procesar."""
    started = time.monotonic()
    time_budget = float(os.environ.get("MLB_TRACK_TIME_BUDGET_SECONDS", "20.0"))

    def time_left():
        return time_budget - (time.monotonic() - started)

    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    client = PolymarketClient(Config)

    open_signals = db.get_open_mlb_signals()
    if not open_signals:
        return {"status": "no_open_signals", "shadow_watch": _track_mlb_stop_shadows(db, client, time_left)}

    resolved = []
    checked = 0
    for sig in open_signals:
        if time_left() < 1.0:
            break
        checked += 1
        # NUEVO (06/09/2026): mismo mecanismo de stop-loss que
        # run_weather_track_results -- ver comentario ahí. Se chequea
        # antes de gastar la llamada a fetch_game_result.
        stop = sig.get("stop")
        if stop is not None and sig.get("token_id"):
            book = client.fetch_order_book_snapshot(sig["token_id"])
            # RESTAURADO (17/09/2026, adaptado a la refactorización de la
            # lógica de stop que pasó mientras esto estaba caído): antes
            # este logueo vivía dentro del bloque "ask_confirms" que ya no
            # existe -- se reengancha acá, apenas se tiene `book`, antes de
            # decidir si gatilla el stop o no, para conservar la intención
            # original ("se loguea SIEMPRE que hay stop configurado, haya
            # gatillado o no, para tener la trayectoria completa de la
            # señal"). Ver record_mlb_price_snapshot en supabase_db.py.
            if book is not None:
                db.record_mlb_price_snapshot(
                    sig["id"], sig.get("game_pk"),
                    best_bid=book.get("best_bid"), best_ask=book.get("best_ask"),
                    phase="open",
                )
            if book and book.get("best_bid") is not None and book["best_bid"] <= stop:
                if db.resolve_mlb_signal(sig["id"], "stop", exit_price=stop):
                    # DECISIÓN (27/09/2026): riesgo fijo % + piso + techo en
                    # vez de ½ Kelly -- ver apply_binary_signal_pnl en
                    # supabase_db.py. drawdown_mult extiende a MLB el
                    # throttle que antes solo tenía cripto.
                    dd_mult = module_drawdown_mult(Config, db, "mlb")
                    _safe_apply_pnl(db.apply_binary_signal_pnl, "mlb", sig["my_prob"], sig["market_price"], "stop", exit_price=stop, signal_id=sig["id"], signal_table="mlb_signals", drawdown_mult=dd_mult)
                    resolved.append({
                        "game_pk": sig.get("game_pk"), "question": sig.get("question"),
                        "outcome": "stop", "exit_price": stop,
                    })
                continue

        game_pk = sig.get("game_pk")
        if not game_pk:
            continue
        result = fetch_game_result(game_pk)
        if not result:
            continue  # partido todavía no terminó -- se reintenta en el próximo ciclo

        # FIX (07/09/2026): fetch_game_result ahora puede devolver un
        # partido terminado sin ganador real (cancelado, ver comentario en
        # mlb_signal_engine.py) -- antes esto no existía como caso posible
        # porque solo se aceptaba detailedState=="Final" con isWinner
        # siempre en alguno de los dos lados. Se resuelve como "void" en
        # vez de contarlo como derrota por default.
        if result.get("voided"):
            if not db.resolve_mlb_signal(sig["id"], "void"):
                continue
            resolved.append({
                "game_pk": game_pk, "question": sig.get("question"),
                "outcome": "void", "note": "Partido cancelado/sin resultado jugado",
            })
            continue

        bought_home = sig.get("direction") == "YES"
        won = result["home_won"] if bought_home else result["away_won"]
        outcome = "win" if won else "loss"

        if not db.resolve_mlb_signal(sig["id"], outcome):
            continue
        # DECISIÓN (27/09/2026): ver comentario de más arriba (stop) --
        # mismo riesgo fijo % + piso + techo + drawdown throttle,
        # actualizado también en la resolución completa.
        dd_mult = module_drawdown_mult(Config, db, "mlb")
        _safe_apply_pnl(db.apply_binary_signal_pnl, "mlb", sig["my_prob"], sig["market_price"], outcome, signal_id=sig["id"], signal_table="mlb_signals", drawdown_mult=dd_mult)
        resolved.append({
            "game_pk": game_pk,
            "question": sig.get("question"),
            "outcome": outcome,
            "final_score": f"{result['away_score']}-{result['home_score']} (visita-local)",
        })

    return {
        "status": "ok", "resolved": resolved,
        "still_open": len(open_signals) - len(resolved),
        "skipped_no_time": len(open_signals) - checked,
        "shadow_watch": _track_mlb_stop_shadows(db, client, time_left),
    }


async def _mlb_track_results_endpoint(request: Request):
    expected = os.environ.get("CRON_SECRET")
    auth = request.headers.get("Authorization", "")
    if expected and auth != f"Bearer {expected}":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        result = run_mlb_track_results()
        return JSONResponse(result, status_code=200)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

@app.get("/api/mlb_track_results")
async def mlb_track_results_get(request: Request):
    return await _mlb_track_results_endpoint(request)

@app.post("/api/mlb_track_results")
async def mlb_track_results_post(request: Request):
    return await _mlb_track_results_endpoint(request)

# ────────────────────────────────────────────────────────────────────
# /api/weather_track_results
# ────────────────────────────────────────────────────────────────────
WEATHER_RESOLVED_YES_THRESHOLD = 0.98
WEATHER_RESOLVED_NO_THRESHOLD = 0.02

def run_weather_track_results():
    """Hallazgo 01/09/2026: la versión anterior usaba fetch_price_history()
    y marcaba "resuelto" apenas el precio en vivo del token cruzaba 0.98/0.02
    — pero eso es solo el precio de mercado, no si el mercado resolvió de
    verdad. Un bucket barato (que es justo el perfil que el bot busca:
    "el mercado lo cree improbable, yo no") se queda cotizando cerca de
    cero mientras el día todavía no terminó, así que esto marcaba "no" a
    los 30-60 minutos de firmada la señal, mucho antes de que la máxima
    real del día se supiera. Resultado: 8/8 señales resueltas "no" en
    <2.5h, win rate 0% — eso no medía el modelo, medía si el precio
    seguía bajo en la primera hora (que para un long-shot pasa casi
    siempre, termine ganando o no). Fix: usar fetch_market_by_condition_id(),
    que trae el campo `closed` real de la Gamma API — solo se resuelve la
    señal cuando el mercado efectivamente cerró y liquidó.

    AUDITORÍA (12/09/2026): mismo problema encontrado y arreglado hoy en
    run_mlb_track_results() (ver comentario ahí, timeout real en
    producción con 14 señales de MLB) -- esta función hace el mismo tipo
    de loop sin presupuesto de tiempo, con hasta 3 llamadas de red por
    señal abierta con stop (fetch_order_book_snapshot timeout=15s,
    fetch_clob_market timeout=15s, fetch_station_max_today con
    DEFAULT_TIMEOUT=6s) y ninguna se cortaba si el ciclo se quedaba sin
    presupuesto. Todavía no dio timeout en producción (menos señales de
    clima abiertas que las 14 de MLB que sí lo gatillaron), pero es el
    mismo riesgo latente -- se aplica preventivamente el mismo time_left()
    que ya usan run_cycle() y run_mlb_track_results(). Bonus: se conecta
    time_left_fn a fetch_station_max_today(), que YA soporta ese parámetro
    (weather_signal_engine.py lo usa al generar la señal original, vía
    _capped_timeout) pero no estaba conectado acá -- ahora también acorta
    su propio timeout interno si queda poco presupuesto, en vez de arrancar
    una llamada de hasta 6s fijos sin importar cuánto quede.

    DESACTIVADO (22/09/2026): el módulo de clima se apagó (ver comentario
    en Config.WEATHER_ANALYSIS_ENABLED, config.py) por bajo rendimiento y
    consumo de recursos -- pero esta función NO respeta ese flag a propósito.
    Su trabajo es resolver señales ya abiertas contra el resultado real, y
    apagarla de golpe dejaría cualquier señal de clima pendiente "abierta"
    para siempre, rompiendo el historial/equity. Se deja correr hasta que
    open_signals quede vacío (ver chequeo debajo) -- a partir de ahí el
    costo de cada corrida es una sola query a Supabase, sin llamadas de red
    externas."""
    started = time.monotonic()
    time_budget = float(os.environ.get("WEATHER_TRACK_TIME_BUDGET_SECONDS", "20.0"))

    def time_left():
        return time_budget - (time.monotonic() - started)

    config = Config
    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    client = PolymarketClient(config)

    open_signals = db.get_open_weather_signals()
    if not open_signals:
        return {"status": "no_open_signals"}

    resolved = []
    checked = 0
    for sig in open_signals:
        if time_left() < 1.0:
            break
        checked += 1
        condition_id = sig.get("condition_id")
        if not condition_id:
            continue

        # NUEVO (06/09/2026): stop-loss -- antes de chequear si el mercado
        # ya resolvió del todo, ver si el precio actual ya cayó por debajo
        # del stop calculado al emitir la señal (WEATHER_MLB_STOP_LOSS_PCT
        # en config.py). Se usa el book real (best_bid = lo que se podría
        # cobrar vendiendo AHORA), no el último precio operado, mismo
        # criterio que ya usa check_open_signals() en
        # polymarket_track_results.py para Polymarket genérico.
        #
        # FIX (07/09/2026, usuario reportó señales de clima perdidas al
        # 100% pese al stop del 20%): best_bid sale de max(bids) del book
        # -- si el book no tiene NINGÚN bid, da None y este chequeo se
        # salteaba entero, cayendo directo al chequeo de "¿ya cerró del
        # todo?" de más abajo. El problema: un bucket barato e ilíquido
        # (el perfil que este motor busca a propósito) es justo el que se
        # queda sin bids cuando el precio se derrumba hacia 0 -- nadie
        # quiere comprar algo que el mercado ya da por descartado. O sea,
        # el book se vacía EXACTAMENTE cuando más hace falta el stop, y la
        # señal terminaba corriendo hasta la resolución completa (-100%)
        # en vez de cortarse en -20%. Se agrega un respaldo: si no hay
        # bid contra qué comparar, se usa el último precio operado
        # (fetch_clob_market -- mismo dato que ya se pedía más abajo para
        # el chequeo de cierre, ahora reusado acá para no duplicar la
        # llamada) como proxy de que el precio ya cruzó el stop.
        stop = sig.get("stop")
        market = None
        book = None
        if stop is not None:
            triggered_stop = False
            if sig.get("yes_token_id"):
                book = client.fetch_order_book_snapshot(sig["yes_token_id"])
                if book and book.get("best_bid") is not None and book["best_bid"] <= stop:
                    triggered_stop = True
            if not triggered_stop:
                # AUDITORÍA (10/09/2026, 32/32 señales de clima cerradas por
                # stop desde que se agregó este fallback el 07/09): un
                # bucket barato e ilíquido -- el perfil que este motor
                # busca a propósito -- casi nunca tiene bids, así que casi
                # todas las señales caían acá. El fallback confiaba en
                # `yes_price` (último precio operado) solo, sin chequear
                # el lado ASK del book que `fetch_order_book_snapshot` ya
                # trae -- un print viejo y sin volumen real por debajo del
                # stop bastaba para cerrar la posición aunque el mercado en
                # vivo (vendedores reales pidiendo más) todavía la valorara
                # por encima. Ahora se exige que el ASK real confirme el
                # precio bajo antes de aceptar el print viejo como señal de
                # que el stop se cruzó de verdad. Si no hay book en
                # absoluto (fallo real de red/API al leerlo, no "sin
                # bids") se mantiene el comportamiento anterior como red
                # de seguridad de última instancia -- mejor cerrar tarde
                # que no cerrar nunca si de verdad no hay forma de leer el
                # mercado en vivo.
                market = client.fetch_clob_market(condition_id)
                if market and market.get("yes_price") is not None and market["yes_price"] <= stop:
                    ask_confirms = (
                        book is None
                        or book.get("best_ask") is None
                        or book["best_ask"] <= stop
                    )
                    if ask_confirms:
                        triggered_stop = True
                    else:
                        print(
                            f"[weather stop] {condition_id}: último precio {market['yes_price']:.3f} <= "
                            f"stop {stop:.3f}, pero ask real del book ({book['best_ask']:.3f}) todavía "
                            f"está por encima -- no se confía en el print viejo, se reintenta el próximo ciclo."
                        )
            if triggered_stop:
                if db.resolve_weather_signal(sig["id"], "stop", exit_price=stop):
                    # DECISIÓN (27/09/2026): riesgo fijo % + piso + techo en
                    # vez de ½ Kelly -- mismo cambio que MLB, ver
                    # apply_binary_signal_pnl en supabase_db.py.
                    dd_mult = module_drawdown_mult(Config, db, "weather")
                    _safe_apply_pnl(db.apply_binary_signal_pnl, "weather", sig["my_prob"], sig["market_price"], "stop", exit_price=stop, signal_id=sig["id"], signal_table="weather_signals", drawdown_mult=dd_mult)
                    resolved.append({"condition_id": condition_id, "outcome": "stop", "exit_price": stop})
                continue

        # FIX (02/09/2026): fetch_market_by_condition_id() pega a la Gamma API
        # con un filtro que Gamma no soporta (ver nota en polymarket_client.py)
        # y nunca traía el mercado real -- se usa fetch_clob_market(), que
        # busca por condition_id vía la CLOB API (donde sí es un path param
        # válido) y por eso resuelve de verdad.
        if market is None:
            market = client.fetch_clob_market(condition_id)
        if not market or not market.get("closed"):
            continue  # todavía no resolvió de verdad -- se revisa en el próximo ciclo

        yes_price = market.get("yes_price", 0.0)
        if yes_price >= WEATHER_RESOLVED_YES_THRESHOLD:
            outcome = "yes"
        elif yes_price <= WEATHER_RESOLVED_NO_THRESHOLD:
            outcome = "no"
        else:
            # Cerrado pero sin precio final claro en 0/1 -- no debería pasar
            # en la práctica una vez closed=True, pero por las dudas no se
            # fuerza un outcome ambiguo; se reintenta en el próximo ciclo.
            continue

        # NUEVO (08/09/2026, a pedido del usuario): se vuelve a pedir el
        # máximo real observado ese día vía fetch_station_max_today() --
        # mismo helper que usa generate_weather_signal() al armar la
        # señal, ahora reusado acá para completar el dato que faltaba
        # para poder investigar el sesgo horario (ver AUDITORÍA en
        # supabase_db.py.resolve_weather_signal). Requiere station_icao +
        # target_date guardados en la señal (record_weather_signal, ambos
        # NUEVO 08/09/2026); señales viejas de antes de este cambio no
        # van a tener target_date y este bloque simplemente no encuentra
        # nada que pedir -- no rompe la resolución normal, solo se queda
        # sin el dato extra para esas filas.
        actual_high_f = None
        target_date_str = sig.get("target_date")
        station_icao = sig.get("station_icao")
        if target_date_str and station_icao:
            try:
                station = station_by_icao(station_icao)
                if station:
                    target_date = date.fromisoformat(target_date_str)
                    station_max = fetch_station_max_today(station_icao, station, config, target_date=target_date, time_left_fn=time_left)
                    if station_max:
                        actual_high_f = station_max.get("max_so_far_f")
            except Exception:
                # No crítico -- si falla, se resuelve igual sin el dato
                # extra en vez de dejar la señal sin resolver.
                pass

        if not db.resolve_weather_signal(sig["id"], outcome, actual_high_f=actual_high_f):
            continue
        # DECISIÓN (27/09/2026): ver comentario de más arriba (stop).
        dd_mult = module_drawdown_mult(Config, db, "weather")
        _safe_apply_pnl(db.apply_binary_signal_pnl, "weather", sig["my_prob"], sig["market_price"], outcome, signal_id=sig["id"], signal_table="weather_signals", drawdown_mult=dd_mult)
        resolved.append({"condition_id": condition_id, "outcome": outcome, "actual_high_f": actual_high_f})

    return {
        "status": "ok", "resolved": resolved,
        "still_open": len(open_signals) - len(resolved),
        "skipped_no_time": len(open_signals) - checked,
    }

async def _weather_track_results_endpoint(request: Request):
    expected = os.environ.get("CRON_SECRET")
    auth = request.headers.get("Authorization", "")
    if expected and auth != f"Bearer {expected}":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        result = run_weather_track_results()
        return JSONResponse(result, status_code=200)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

@app.get("/api/weather_track_results")
async def weather_track_results_get(request: Request):
    return await _weather_track_results_endpoint(request)

@app.post("/api/weather_track_results")
async def weather_track_results_post(request: Request):
    return await _weather_track_results_endpoint(request)

# ────────────────────────────────────────────────────────────────────
# /api/manage_positions
# ────────────────────────────────────────────────────────────────────

def run_manage_positions():
    """FIX (auditoría 02/09/2026): esta función reimplementaba su propia
    lógica de cierre por target/stop, en paralelo a PositionManager (que
    corre dentro de run_cycle() y SÍ tiene trailing stop). Dos handlers
    independientes cerrando las mismas posiciones, disparados por triggers
    distintos (cron-job.org vs GitHub Actions) que pueden solaparse, era la
    causa de una carrera real: ambos podían detectar el mismo hit_target/
    hit_stop y competir por cerrarlo primero, y esta versión nunca aplicaba
    trailing stop (dejaba la posición sin proteger ganancias entre corridas
    de /api/cycle). Ahora delega 100% en PositionManager — una sola
    implementación de la lógica de cierre, con el guard de carrera ya
    aplicado ahí (ver position_manager.py)."""
    config = Config
    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    exchange_client = ExchangeClient(config)
    notifier = TelegramNotifier(config)
    position_manager = PositionManager(config, db, exchange_client, notifier)

    # NUEVO (Semana 1): Health Check antes de intentar cerrar posiciones reales.
    if config.LIVE_TRADING:
        try:
            test_symbol = config.SYMBOLS[0] if config.SYMBOLS else "BTC/USDT"
            exchange_client.fetch_ticker(test_symbol)
        except Exception as e:
            notifier.send_message(f"🚨 ALERTA CRÍTICA: Fallo de conexión con el exchange al gestionar posiciones. Error: {e}")
            return {"status": "exchange_error", "detail": str(e)}

    if not db.get_open_trades():
        return {"status": "no_open_trades"}

    position_manager.manage_open_positions()
    return {"status": "ok"}

async def _manage_positions_endpoint(request: Request):
    expected = os.environ.get("CRON_SECRET")
    auth = request.headers.get("Authorization", "")
    if expected and auth != f"Bearer {expected}":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        result = run_manage_positions()
        return JSONResponse(result, status_code=200)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

@app.get("/api/manage_positions")
async def manage_positions_get(request: Request):
    return await _manage_positions_endpoint(request)

@app.post("/api/manage_positions")
async def manage_positions_post(request: Request):
    return await _manage_positions_endpoint(request)

# ────────────────────────────────────────────────────────────────────
# /api/reset_halt
# ────────────────────────────────────────────────────────────────────

@app.post("/api/reset_halt")
async def reset_halt(request: Request):
    expected = os.environ.get("CRON_SECRET")
    auth = request.headers.get("Authorization", "")
    if expected and auth != f"Bearer {expected}":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
        db.set_state("trading_halted", "0")
        db.set_state("halt_reason", "")
        db.set_state("halt_notified", "0")
        # FIX (16/12/2026): igualado a RiskManager.manual_reset() -- antes no
        # limpiaba halt_ts/halt_reminder_ts y el próximo halt heredaba un
        # "desde hace N días" y un recordatorio ya vencido.
        db.set_state("halt_ts", "")
        db.set_state("halt_reminder_ts", "0")
        return JSONResponse({"status": "reset"}, status_code=200)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

# ────────────────────────────────────────────────────────────────────
# /api/telegram_webhook
# ────────────────────────────────────────────────────────────────────

DECISION_MAP = {"approve": "approved", "watchlist": "watchlist", "reject": "rejected"}

def handle_update(update):
    config = Config
    db = SupabaseDatabase(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    notifier = TelegramNotifier(config)

    cq = update.get("callback_query")
    if not cq:
        return {"status": "ignored"}

    data = cq.get("data")
    message_id = cq.get("message", {}).get("message_id")
    decision = DECISION_MAP.get(data)

    if not decision or message_id is None:
        notifier.answer_callback(cq["id"], "Acción no reconocida")
        return {"status": "ignored"}

    pending = db.claim_pending_decision(message_id)
    if not pending:
        notifier.answer_callback(cq["id"], "Esta decisión ya fue resuelta o expiró")
        return {"status": "not_found"}

    symbol = pending["symbol"]
    signal = pending["signal"]
    risk_report = pending["risk_report"]
    plan = pending["plan"]

    order_detail = None
    if decision == "approved":
        exchange_client = ExchangeClient(config)
        from executor import Executor
        executor = Executor(exchange_client, config)
        order_detail = executor.execute(symbol, plan)
        notifier.answer_callback(cq["id"], "Orden ejecutada")
        notifier.send_message(
            f"\u2705 Orden ejecutada en {symbol}: {order_detail.get('status')}\n"
            f"Entrada ~{format_money(plan['entry'])} | Stop {format_money(plan['stop'])} | "
            f"Objetivo {format_money(plan['target'])}"
        )

        # NUEVO (16/09/2026): log_decision() se mueve antes de add_open_trade
        # (antes iba al final de la función) para poder usar el decision_id
        # que devuelve y vincular la posición con la fila de la bitácora que
        # la originó -- ver mismo patrón en run_cycle() más arriba.
        # REAPLICADO (16/09/2026): un commit paralelo (216146e) había
        # revertido justo este bloque -- volvió a la versión vieja (elif +
        # log_decision al final, sin decision_id) sin tocar
        # supabase_db.py/db.py, que sí conservaron el soporte.
        decision_id = db.log_decision(symbol, signal, risk_report, plan, decision, order_detail)

        if order_detail.get("status") in ("filled", "simulated"):
            stop_order = order_detail.get("stop_order")
            order_id = (
                stop_order.get("id") if isinstance(stop_order, dict)
                else order_detail.get("order", {}).get("id") if isinstance(order_detail, dict) else None
            )
            # FIX (18/09/2026, auditoría — mismo bug y mismo fix que en
            # run_cycle()/AUTO_EXECUTE más arriba): este flujo de aprobación
            # manual tenía el mismo problema, plan["entry"] en vez del fill
            # real. En "simulated" (modo papel) fill_price es None y el
            # fallback usa plan["entry"] como siempre.
            real_entry = (
                order_detail.get("fill_price") if isinstance(order_detail, dict) else None
            ) or plan["entry"]
            db.add_open_trade(
                symbol, signal["direction"], real_entry, plan["stop"],
                plan["target"], plan["position_size"], order_id,
                setup_type=signal.get("type"), confidence=signal.get("confidence"), score=signal.get("score"),
                decision_id=decision_id, stake_dollars=plan.get("risk_amount") if plan else None,
                btc_bias=signal.get("btc_bias"), btc_momentum=signal.get("btc_momentum"),
            )
            if order_detail.get("stop_order_error"):
                notifier.send_message(
                    f"\u26A0\uFE0F {symbol}: la entrada se ejecutó pero el STOP-LOSS real "
                    f"NO se pudo colocar en el exchange ({order_detail['stop_order_error']}) — "
                    f"posición desprotegida, revisar a mano."
                )
        return {"status": "resolved", "decision": decision, "symbol": symbol}

    if decision == "watchlist":
        notifier.answer_callback(cq["id"], "Agregado a watchlist")
    else:
        notifier.answer_callback(cq["id"], "Rechazado")

    db.log_decision(symbol, signal, risk_report, plan, decision, order_detail)
    return {"status": "resolved", "decision": decision, "symbol": symbol}

@app.post("/api/telegram_webhook")
async def telegram_webhook(request: Request):
    secret_header = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
    expected = os.environ.get("TELEGRAM_WEBHOOK_SECRET")
    if expected and secret_header != expected:
        return JSONResponse({"error": "unauthorized"}, status_code=401)

    body = await request.body()
    try:
        import json
        update = json.loads(body or b"{}")
        result = handle_update(update)
        return JSONResponse(result, status_code=200)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=200)
