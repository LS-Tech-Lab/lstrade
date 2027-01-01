"""
Módulo de riesgo — con filtro de Spread/Liquidez añadido.
"""
import logging
import time

from format_utils import format_money, direction_label

log = logging.getLogger("risk_manager")


def drawdown_risk_multiplier(config, dd_pct):
    """
    NUEVO (15/09/2026, pedido del usuario): reemplaza el bloqueo binario de
    drawdown por un throttle continuo -- ver AUDITORÍA larga en
    DRAWDOWN_THROTTLE_START_PCT (config.py) sobre por qué: el equity de
    cripto está aislado de Polymarket/MLB/clima, así que "esperar a que
    suba el equity" para destrabar dependía solo del paso del tiempo
    (peak_equity_window saliendo de la ventana), que podía tardar más de
    un día sin que el bot operara nada mientras tanto.

    Por debajo de DRAWDOWN_THROTTLE_START_PCT: riesgo normal (mult=1.0).
    Entre ese punto y MAX_DRAWDOWN_PCT: decae linealmente hasta el piso
    DRAWDOWN_MIN_RISK_MULT. Por encima de MAX_DRAWDOWN_PCT (el límite que
    antes bloqueaba del todo): se mantiene en ese piso -- nunca llega a
    cero, así que position_size nunca da cero por esto solo y el trade
    sigue pudiendo abrirse, con tamaño reducido. El circuit breaker real
    (MAX_DRAWDOWN_KILL_PCT, contra el máximo histórico) es el que sigue
    parando todo de verdad, sin cambios acá.
    """
    start = config.DRAWDOWN_THROTTLE_START_PCT
    cap = config.MAX_DRAWDOWN_PCT
    min_mult = config.DRAWDOWN_MIN_RISK_MULT
    if dd_pct <= start:
        return 1.0
    if dd_pct >= cap or cap <= start:
        return min_mult
    progress = (dd_pct - start) / (cap - start)
    return 1.0 - progress * (1.0 - min_mult)


def adaptive_atr_stop_mult(config, volatility_pct):
    """
    Múltiplo de ATR para el stop, escalado por régimen de volatilidad si
    ADAPTIVE_ATR_STOP está activo (ver config.py). Compartido entre
    risk_manager.check() (producción) y backtest.py, para que el backtest
    mida exactamente lo mismo que corre en vivo.
    """
    if not getattr(config, "ADAPTIVE_ATR_STOP", False):
        return config.ATR_STOP_MULT
    ref = getattr(config, "ATR_STOP_VOL_REF_PCT", 1.0) or 1.0
    scale = volatility_pct / ref if ref > 0 else 1.0
    mult = config.ATR_STOP_MULT * scale
    return max(config.ATR_STOP_MULT_MIN, min(config.ATR_STOP_MULT_MAX, mult))


def volatility_regime(config, vol_pct):
    """
    Clasifica el régimen de volatilidad actual (misma métrica vol_pct que
    ya usa adaptive_atr_stop_mult() para el ancho del stop) en
    low/normal/high/extreme y devuelve un multiplicador de TAMAÑO de
    posición -- a diferencia de adaptive_atr_stop_mult(), que solo cambia
    el ancho del stop, esto reduce cuánto capital se arriesga cuando el
    mercado está más violento de lo normal (y lo aumenta levemente cuando
    está calmo).

    NUEVO (15/09/2026, investigación sobre CloddsBot -- src/risk/volatility.ts):
    mismo concepto de régimen con multiplicadores low=1.2x/normal=1.0x/
    high=0.5x/extreme=0.25x, adaptado a los umbrales de vol_pct que ya usa
    este codebase. Los umbrales (VOL_REGIME_*_PCT en config.py) quedan
    deliberadamente por debajo de MAX_VOLATILITY_PCT (el bloqueo duro) a
    propósito -- dan un degradado de tamaño antes de la pared dura, en vez
    de pasar de tamaño completo a bloqueo total de un salto. Mismo
    principio que ya llevó a reemplazar el bloqueo binario de drawdown por
    un throttle continuo (ver drawdown_risk_multiplier() arriba). Punto de
    partida sin validar todavía contra resultados reales.
    """
    low = getattr(config, "VOL_REGIME_LOW_PCT", 0.5)
    high = getattr(config, "VOL_REGIME_HIGH_PCT", 1.5)
    extreme = getattr(config, "VOL_REGIME_EXTREME_PCT", 3.0)
    mults = {
        "low": getattr(config, "VOL_REGIME_MULT_LOW", 1.2),
        "normal": getattr(config, "VOL_REGIME_MULT_NORMAL", 1.0),
        "high": getattr(config, "VOL_REGIME_MULT_HIGH", 0.5),
        "extreme": getattr(config, "VOL_REGIME_MULT_EXTREME", 0.25),
    }
    if vol_pct <= low:
        regime = "low"
    elif vol_pct <= high:
        regime = "normal"
    elif vol_pct <= extreme:
        regime = "high"
    else:
        regime = "extreme"
    return regime, mults[regime]


def compute_var_cvar(pnl_pct_series, confidence=0.95):
    """
    VaR/CVaR históricos sobre una serie de retornos % (uno por trade
    cerrado/resuelto del módulo, ver Database.recent_equity_returns()).

    NUEVO (15/09/2026, investigación sobre CloddsBot -- src/risk/var.ts):
    VaR = la pérdida en el percentil (1-confidence) de la distribución
    observada; CVaR (Expected Shortfall) = pérdida PROMEDIO en la cola más
    allá de ese percentil -- más informativo que VaR solo porque VaR no
    dice nada de qué tan mala es la cola, solo dónde empieza.

    Puramente informativo por ahora (no bloquea ningún trade, se muestra
    en risk_report y en la bitácora) -- mismo criterio de "punto de
    partida sin validar todavía contra resultados reales" que ya se aplicó
    a otros umbrales de este archivo. Devuelve None con muestra chica (< 5
    retornos) en vez de un número que no significa nada todavía.
    """
    if not pnl_pct_series or len(pnl_pct_series) < 5:
        return None
    sorted_pnls = sorted(pnl_pct_series)
    n = len(sorted_pnls)
    idx = max(0, min(n - 1, int((1 - confidence) * n)))
    tail = sorted_pnls[:idx + 1]
    var_pct = -sorted_pnls[idx]
    cvar_pct = -(sum(tail) / len(tail))
    return {
        "var_pct": max(0.0, var_pct),
        "cvar_pct": max(0.0, cvar_pct),
        "confidence": confidence,
        "sample_size": n,
    }


def module_drawdown_mult(config, db, module, days=None):
    """
    NUEVO (27/09/2026, pedido del usuario): extiende a MLB, clima y
    Polymarket el mismo throttle de drawdown que hasta ahora solo tenía
    cripto (ver drawdown_risk_multiplier() arriba, y risk_manager.check()
    donde cripto ya lo calcula contra peak_equity_window()). Reusa
    peak_equity_window(module=...) -- ya era genérico por módulo, solo que
    nada fuera de cripto lo llamaba todavía.

    Se calcula en el momento de RESOLVER cada señal (no al abrirla), igual
    que ya hace apply_binary_signal_pnl/apply_r_multiple_pnl con el
    equity base -- estos 3 módulos no reservan capital al abrir una
    señal, simulan el tamaño contra el equity/drawdown vigente recién al
    resolver (ver docstring de apply_binary_signal_pnl en supabase_db.py).

    Devuelve 1.0 (sin throttle) si el módulo todavía no tiene equity
    registrado -- primera señal del módulo, nada que diluir todavía.
    """
    equity = db.last_equity(module)
    if equity is None:
        return 1.0
    window_days = days if days is not None else getattr(config, "MAX_DRAWDOWN_WINDOW_DAYS", 7.0)
    peak = db.peak_equity_window(module=module, days=window_days) or equity
    dd_pct = ((peak - equity) / peak * 100) if peak > 0 else 0.0
    return drawdown_risk_multiplier(config, dd_pct)


def clamp_r_multiple(r_multiple, max_loss_r):
    """NUEVO (28/09/2026, pedido del usuario): limita la pérdida de una
    señal a -max_loss_r (ver Config.MAX_LOSS_R en config.py para el
    motivo). Solo recorta pérdidas: un R-múltiplo positivo pasa igual."""
    if r_multiple is None:
        return None
    return max(r_multiple, -abs(max_loss_r))


def calculate_stake(base_equity, risk_pct, min_stake_usd, hard_cap_pct):
    """
    DECISIÓN (27/09/2026, pedido del usuario): un solo lugar de la verdad
    para el tamaño de apuesta/posición en los 4 módulos (cripto, MLB,
    clima, Polymarket). Reemplaza ½ Kelly (MLB/clima, ver
    MAX_KELLY_STAKE_PCT retirado de config.py) y el riesgo fijo % sin piso
    ni techo que ya usaban cripto/Polymarket -- ninguno de los dos tenía
    resuelto que, con equity chico (ej. $20), el 1% nominal ($0.20) queda
    por debajo del mínimo de orden ejecutable real (~$1 en Polymarket/
    exchanges).

    Tres niveles, en orden de autoridad creciente:
      1. Nominal = base_equity * risk_pct / 100
      2. Piso    = min_stake_usd (gana sobre el nominal -- así la señal
                   siempre es ejecutable con equity chico)
      3. Techo   = hard_cap_pct de base_equity (gana SIEMPRE, incluso
                   sobre el piso -- evita que el piso mismo reproduzca el
                   problema de "15% de casino" que tenía Kelly sin techo,
                   ver AUDITORÍA 09/09/2026 preservada en config.py)

    risk_pct ya debe traer aplicado cualquier throttle de drawdown (ver
    drawdown_risk_multiplier() arriba) y cualquier régimen de volatilidad
    (ver volatility_regime()) antes de llegar acá -- esta función no sabe
    de ninguno de los dos, solo aplica los 3 niveles sobre el risk_pct que
    le pasen.

    Devuelve (stake, executable). executable=False solo cuando ni el piso
    entra bajo el techo (equity muy castigado) -- el caller debe SALTAR la
    señal ese ciclo, nunca forzar el trade por debajo del piso real.
    """
    if base_equity is None or base_equity <= 0:
        return 0.0, False

    nominal_stake = base_equity * (risk_pct / 100.0)
    hard_cap_stake = base_equity * (hard_cap_pct / 100.0)

    stake = max(nominal_stake, min_stake_usd)
    stake = min(stake, hard_cap_stake)

    if stake < min_stake_usd:
        return 0.0, False

    return round(stake, 2), True


def format_blocked_message(symbol, signal, failed_checks):
    """
    Arma el mensaje de Telegram para una señal bloqueada por riesgo.
    Antes era una sola línea con todos los checks fallidos pegados por
    coma (`', '.join(failed)`) — ilegible en el celular apenas fallaba más
    de un check, y sin contexto de la señal (había que scrollear al mensaje
    anterior de "Señal detectada" para ver dirección/confianza/precio).
    Ahora: un check fallido por línea, más el contexto de la señal arriba.
    Centralizado acá porque los dos entrypoints (app.py y main.py)
    mandaban este mensaje por separado con el mismo texto.

    FIX (07/09/2026): failed_checks ahora es la lista de dicts de check
    completos (no solo los labels) para poder usar "fail_reason" cuando
    existe -- algunos labels (pensados para el checklist neutral del
    dashboard) leen como doble negación al mostrarse solos con ✕ delante
    (ver el check de "posición ya abierta" más abajo en este archivo).

    AUDITORÍA (11/09/2026): se agrega espacio en blanco entre el título,
    la frase de contexto y la línea de la señal (antes iban todas
    pegadas, apretado de leer en el celular) -- mismo criterio de
    respiración que ya se aplicó a los memos de cripto/Polymarket. Se
    agrega también una línea de cierre aclarando que no hace falta
    ninguna acción (el mensaje podía leerse como un aviso que requiere
    respuesta, cuando en realidad es puramente informativo -- el bot ya
    decidió no operar).
    """
    stars = "★" * signal.get("confidence", 0)
    price_str = format_money(signal.get("price"))
    control_word = "control" if len(failed_checks) == 1 else "controles"
    lines = [
        f"\u26D4 *{symbol} bloqueado por riesgo*",
        "",
        # AUDITORÍA (06/09/2026): se agrega esta frase en criollo antes de
        # la lista de checks — antes iba directo a la lista técnica y no
        # quedaba explícito que la conclusión es "el bot vio la señal pero
        # NO va a operar esto".
        "El bot detectó esta señal pero decidió no operarla:",
        f"{signal.get('type', '—')} · {direction_label(signal.get('direction'))} · Confianza {stars or '—'} · Precio {price_str}",
        "",
        f"No pasó {'este' if len(failed_checks) == 1 else 'estos'} {control_word} de seguridad:",
    ]
    lines.extend(f"\u2715 {c.get('fail_reason') or c['label']}" for c in failed_checks)
    lines.append("")
    lines.append("_No hace falta que hagas nada — es solo informativo._")
    return "\n".join(lines)


class RiskManager:
    def __init__(self, config, db):
        self.config = config
        self.db = db

    def is_halted(self):
        return self.db.get_state("trading_halted", "0") == "1"

    def halt(self, reason):
        self.db.set_state("trading_halted", "1")
        self.db.set_state("halt_reason", reason)
        self.db.set_state("halt_ts", str(time.time()))
        self.db.set_state("halt_reminder_ts", "0")
        log.error(f"CIRCUIT BREAKER ACTIVADO: {reason}. El sistema no operará hasta reinicio manual.")

    def manual_reset(self):
        self.db.set_state("trading_halted", "0")
        self.db.set_state("halt_reason", "")
        self.db.set_state("halt_ts", "")
        self.db.set_state("halt_reminder_ts", "0")

    def update_equity_and_check_kill_switch(self, equity):
        self.db.record_equity(equity)
        peak = self.db.peak_equity() or equity
        dd_pct = ((peak - equity) / peak * 100) if peak > 0 else 0.0
        if dd_pct >= self.config.MAX_DRAWDOWN_KILL_PCT and not self.is_halted():
            self.halt(f"Drawdown {dd_pct:.2f}% superó el límite crítico de {self.config.MAX_DRAWDOWN_KILL_PCT}%")
        return dd_pct

    def _entries_today(self):
        """Aperturas de cripto desde las 00:00 UTC (abiertas + cerradas hoy); None si no se puede medir."""
        try:
            from datetime import datetime, timezone
            midnight = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            return int(self.db.count_crypto_entries_since(midnight.isoformat()))
        except Exception as e:
            log.warning(f"No se pudo contar las aperturas de hoy: {e}")
            return None


    def _daily_loss_pct(self, equity):
        """Pérdida desde el equity de apertura UTC de hoy (módulo crypto). None si no medible."""
        try:
            from datetime import datetime, timezone
            midnight = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            start = None
            if hasattr(self.db, "equity_at_or_after"):
                start = self.db.equity_at_or_after("crypto", midnight)
            if start is None and hasattr(self.db, "first_equity_since"):
                start = self.db.first_equity_since("crypto", midnight)
            # Fallback: peak del día vía peak_equity_window(1) como proxy débil
            if start is None:
                return None
            if start <= 0 or equity is None:
                return None
            return max(0.0, (start - equity) / start * 100.0)
        except Exception:
            return None

    def _ticker_age_s(self, ticker):
        """Edad del ticker en segundos si trae timestamp; None si no hay dato."""
        if not ticker or not isinstance(ticker, dict):
            return None
        for key in ("timestamp", "ts", "datetime", "time"):
            if key not in ticker or ticker[key] is None:
                continue
            val = ticker[key]
            try:
                if isinstance(val, (int, float)):
                    # ms vs s
                    ts = float(val)
                    if ts > 1e12:
                        ts /= 1000.0
                    return max(0.0, time.time() - ts)
                # ISO string
                from datetime import datetime, timezone
                s = str(val).replace("Z", "+00:00")
                dt = datetime.fromisoformat(s)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return max(0.0, time.time() - dt.timestamp())
            except Exception:
                continue
        return None

    def check(self, symbol, signal, equity, ticker=None):
        atr_val = signal["atr"]
        price = signal["price"]
        vol_pct = signal["volatility"] * 100
        stop_mult = adaptive_atr_stop_mult(self.config, vol_pct)
        stop_distance = atr_val * stop_mult

        # FIX (15/09/2026, pedido del usuario): peak_equity() (máximo
        # histórico, sin ventana) atrapaba el bot para siempre una vez
        # cruzado MAX_DRAWDOWN_PCT -- ver AUDITORÍA larga en
        # MAX_DRAWDOWN_WINDOW_DAYS (config.py). Este gate ahora mide contra
        # el peak de los últimos MAX_DRAWDOWN_WINDOW_DAYS días en vez del
        # histórico completo, así que un peak viejo que ya no se puede
        # alcanzar sin un trade ganador eventualmente sale de la ventana y
        # el drawdown se diluye solo. El circuit breaker real (15%,
        # update_equity_and_check_kill_switch más arriba) sigue midiendo
        # contra el máximo histórico a propósito -- ese es intencionalmente
        # permanente hasta reset manual.
        window_days = getattr(self.config, "MAX_DRAWDOWN_WINDOW_DAYS", 7.0)
        peak = self.db.peak_equity_window(module="crypto", days=window_days) or equity
        dd_pct = ((peak - equity) / peak * 100) if peak > 0 else 0.0

        # NUEVO (15/09/2026, pedido del usuario): el drawdown ya no bloquea
        # la señal entera -- ver drawdown_risk_multiplier() más arriba en
        # este archivo. En vez de eso reduce el tamaño de la posición, así
        # que se aplica ACÁ, antes de calcular risk_amount/position_size,
        # para que el tamaño reducido llegue solo a trade_planner.py sin
        # tocar ese archivo.
        drawdown_risk_mult = drawdown_risk_multiplier(self.config, dd_pct)

        # NUEVO (15/09/2026, investigación sobre CloddsBot): igual que el
        # throttle de drawdown de arriba, el régimen de volatilidad también
        # se aplica ACÁ como un multiplicador más sobre risk_amount, antes
        # de exposure_pct/checks -- ver volatility_regime() arriba en este
        # archivo. Se multiplica junto con drawdown_risk_mult (ambos son
        # reductores independientes del mismo tamaño base).
        vol_regime, regime_size_mult = volatility_regime(self.config, vol_pct)

        # Mesa Volatilidad (01/2027): tamaño ∝ target_vol / vol_actual (tope 100%).
        # Complementa el régimen discreto low/normal/high/extreme.
        target_vol_mult = 1.0
        if getattr(self.config, "CRYPTO_USE_TARGET_VOL_SIZING", False):
            target = float(getattr(self.config, "CRYPTO_TARGET_VOL_PCT", 1.0) or 1.0)
            if vol_pct and vol_pct > 0 and target > 0:
                target_vol_mult = min(1.0, max(0.25, target / vol_pct))

        # NUEVO (27/09/2026, pedido del usuario): cripto tampoco tenía piso
        # ejecutable ni techo absoluto -- ver calculate_stake() arriba en
        # este archivo (mismo helper que ahora usan MLB/clima/Polymarket,
        # un solo lugar de la verdad para los 4 módulos). El drawdown
        # throttle y el régimen de volatilidad ya vienen aplicados en el
        # risk_pct efectivo que se le pasa acá.
        effective_risk_pct = (
            self.config.RISK_PCT_PER_TRADE
            * drawdown_risk_mult
            * regime_size_mult
            * target_vol_mult
        )
        # CAMBIO (03/10/2026, pedido del usuario): para cripto el piso NO va
        # sobre el riesgo sino sobre el notional -- ver CRYPTO_MIN_NOTIONAL_USD
        # en config.py. min_stake_usd=0 deja el riesgo en el % nominal (con
        # el techo HARD_CAP_PCT igual de vigente).
        risk_amount, stake_executable = calculate_stake(
            equity, effective_risk_pct, 0.0, self.config.HARD_CAP_PCT
        )
        position_size = risk_amount / stop_distance if stop_distance > 0 and stake_executable else 0
        # Spot sin apalancamiento: no se puede comprar más que un % del equity.
        max_notional = equity * getattr(self.config, "CRYPTO_MAX_NOTIONAL_PCT", 50.0) / 100.0
        if position_size > 0 and price > 0 and position_size * price > max_notional:
            position_size = max_notional / price
            risk_amount = position_size * stop_distance
        min_notional = getattr(self.config, "CRYPTO_MIN_NOTIONAL_USD", 2.0)
        if position_size > 0 and price > 0 and position_size * price < min_notional:
            # Notional por debajo del mínimo operable: se salta la señal en vez de
            # forzar un tamaño de riesgo mayor al configurado.
            position_size = 0

        exposure_pct = self.db.current_exposure_pct(equity)

        # NUEVO (15/09/2026, investigación sobre CloddsBot -- src/risk/var.ts):
        # VaR/CVaR históricos de cripto, puramente informativos (ver
        # compute_var_cvar() arriba) -- nunca bloquean el trade ni cambian
        # el tamaño, solo quedan visibles en risk_report y en la bitácora
        # para poder mirarlos junto al resto de los checks. Envuelto en
        # try/except: un fallo acá (ej. DB momentáneamente no disponible)
        # no debe tumbar el check de riesgo completo, mismo criterio que ya
        # se aplica al resto de este método.
        try:
            recent_returns = self.db.recent_equity_returns(
                module="crypto", limit=getattr(self.config, "VAR_LOOKBACK_TRADES", 100)
            )
            var_result = compute_var_cvar(
                recent_returns, confidence=getattr(self.config, "VAR_CONFIDENCE", 0.95)
            )
        except Exception as e:
            log.warning(f"No se pudo calcular VaR/CVaR: {e}")
            var_result = None
        
        # NUEVO: las etiquetas ahora incluyen el valor actual, no solo el
        # umbral — antes decían por ejemplo "Exposición < 20%" tanto si
        # pasaba como si fallaba, así que un check bloqueado no decía por
        # cuánto se pasó (¿19.9% o 45%?). Eso obligaba a ir a mirar los
        # campos sueltos de risk_report en vez de leer el motivo solo.
        #
        # NUEVO (15/09/2026): el check de Drawdown pasó de bloqueante
        # ("ok": dd_pct < MAX_DRAWDOWN_PCT) a informativo ("ok" siempre
        # True) -- ya no puede tumbar la señal, solo informa el % de
        # drawdown y qué % de riesgo quedó aplicado por el throttle. Sigue
        # apareciendo en la bitácora para que quede visible cuándo el bot
        # está operando con tamaño reducido por esto.
        checks = [
            {"label": "Tamaño de posición calculable", "ok": stop_distance > 0 and position_size > 0},
            {"label": f"Exposición: {exposure_pct:.1f}% < {self.config.MAX_EXPOSURE_PCT}%", "ok": exposure_pct < self.config.MAX_EXPOSURE_PCT},
            {"label": f"Drawdown: {dd_pct:.1f}% (riesgo ajustado a {drawdown_risk_mult * 100:.0f}%)", "ok": True},
            # NUEVO (15/09/2026): la etiqueta ahora incluye el régimen de
            # volatilidad y el multiplicador de tamaño que le aplicó (ver
            # volatility_regime() arriba) -- el bloqueo real sigue siendo
            # el mismo de siempre (vol_pct < MAX_VOLATILITY_PCT), esto solo
            # hace visible el degradado de tamaño que ya venía antes del
            # bloqueo duro.
            {"label": f"Volatilidad: {vol_pct:.2f}% < {self.config.MAX_VOLATILITY_PCT}% (régimen {vol_regime}, tamaño ×{regime_size_mult:.2f})", "ok": vol_pct < self.config.MAX_VOLATILITY_PCT},
            {"label": "Sistema no detenido por circuit breaker", "ok": not self.is_halted(),
             "fail_reason": "El sistema está detenido por el circuit breaker"},
        ]

        # NUEVO (15/09/2026, investigación sobre CloddsBot): informativo
        # puro -- no tiene "fail_reason" porque ok siempre es True, nunca
        # bloquea nada. Solo aparece si ya hay muestra suficiente (ver
        # compute_var_cvar(), mínimo 5 retornos) para no mostrar un número
        # que todavía no significa nada con 1-2 trades cerrados.
        if var_result:
            checks.append({
                "label": (
                    f"VaR {var_result['confidence']*100:.0f}% (últimos {var_result['sample_size']} trades): "
                    f"-{var_result['var_pct']*100:.1f}% · CVaR: -{var_result['cvar_pct']*100:.1f}%"
                ),
                "ok": True,
            })
        
        # NUEVO: antes esto era "ok": True con el comentario "fallo seguro"
        # — pero aprobar automáticamente cuando FALTAN los datos es fail-OPEN,
        # no fail-safe. Un chequeo de riesgo que no puede verificarse debe
        # bloquear, no pasar de largo. (Y antes de esto, app.py ni siquiera
        # pasaba `ticker`, así que esta rama corría siempre — el spread
        # nunca bloqueó nada; ver el fix en app.py que ahora sí lo trae.)
        if ticker and "bid" in ticker and "ask" in ticker and ticker["bid"] > 0:
            spread_pct = ((ticker["ask"] - ticker["bid"]) / ticker["bid"]) * 100
            _max_spread = self.config.max_spread_for(symbol) if hasattr(self.config, "max_spread_for") else self.config.MAX_SPREAD_PCT
            checks.append({"label": f"Spread: {spread_pct:.2f}% < {_max_spread}%", "ok": spread_pct < _max_spread})
        else:
            checks.append({"label": "Spread (datos no disponibles — bloqueado por seguridad)", "ok": False})

        # NUEVO: Exposición correlacionada — evita que varias posiciones en la
        # misma dirección (LONG o SHORT), aunque sean símbolos distintos,
        # terminen siendo una sola apuesta concentrada disfrazada de cartera
        # diversificada. Ver MAX_CORRELATED_POSITIONS en config.py.
        correlated_count = self.db.count_open_trades_by_direction(signal["direction"])
        checks.append({
            "label": f"Posiciones correlacionadas ({signal['direction']}): {correlated_count} < {self.config.MAX_CORRELATED_POSITIONS}",
            "ok": correlated_count < self.config.MAX_CORRELATED_POSITIONS,
        })

        # FIX: faltaba bloquear señales repetidas del MISMO símbolo. El check
        # de arriba solo cuenta el total de posiciones por dirección, así que
        # dejaba abrir el mismo símbolo 2-3 veces seguidas (una por cada
        # escaneo donde la señal seguía activa) antes de que
        # MAX_CORRELATED_POSITIONS recién ahí bloqueara por volumen, no por
        # duplicado. Este check es independiente del de correlación: aunque
        # todavía quede margen de posiciones correlacionadas, una señal sobre
        # un símbolo que ya tiene posición abierta se bloquea siempre.
        # FIX (07/09/2026): "Sin posición abierta ya en X" con ok=not
        # already_open leía como doble negación en el mensaje de Telegram
        # cuando fallaba -- "✕ Sin posición abierta ya en DOT/USDT" se
        # interpreta al revés de lo que pasó (reportado en vivo). label seguí
        # useda para el checklist neutral del dashboard (ahí funciona: es un
        # ✓/✕ al lado de una condición, como cualquier checklist); fail_reason
        # es lo que se muestra en el mensaje de bloqueo, en voz activa sobre
        # lo que realmente pasó.
        already_open = self.db.has_open_trade_for_symbol(symbol)
        checks.append({
            "label": f"Sin posición abierta ya en {symbol}",
            "ok": not already_open,
            "fail_reason": f"Ya hay una posición abierta en {symbol} — no se abre otra hasta cerrarla",
        })

        # NUEVO (19/12/2026): tope de aperturas nuevas por día UTC (ver Config.CRYPTO_MAX_NEW_ENTRIES_PER_DAY).
        # Cuenta las posiciones abiertas Y las ya cerradas hoy. Si no se puede verificar (por ejemplo
        # el modo VPS con SQLite, sin ese método), el check se omite: es un límite de frecuencia, no
        # de capital, y bloquear toda operación por una lectura fallida sería peor.
        max_entries_day = getattr(self.config, "CRYPTO_MAX_NEW_ENTRIES_PER_DAY", 0) or 0
        if max_entries_day > 0:
            entries_today = self._entries_today()
            if entries_today is not None:
                checks.append({
                    "label": f"Aperturas hoy (UTC): {entries_today} < {max_entries_day}",
                    "ok": entries_today < max_entries_day,
                    "fail_reason": f"Ya se abrieron {entries_today} operaciones hoy (tope {max_entries_day} por día) — se espera a mañana",
                })


        # Guardián (28/12/2026): frescura del precio — no operar con ticker viejo.
        max_age = float(getattr(self.config, "CRYPTO_PRICE_MAX_AGE_S", 90) or 0)
        if max_age > 0 and ticker is not None:
            age = self._ticker_age_s(ticker)
            if age is not None:
                checks.append({
                    "label": f"Precio fresco: {age:.0f}s < {max_age:.0f}s",
                    "ok": age <= max_age,
                    "fail_reason": f"El precio del ticker tiene {age:.0f}s (máx {max_age:.0f}s) — se espera dato más reciente",
                })
            else:
                # Sin timestamp no bloqueamos (exchanges varían); informativo.
                checks.append({
                    "label": "Precio fresco: sin timestamp en ticker (no verificado)",
                    "ok": True,
                })

        # Guardián: pérdida del día — si ya se perdió X% hoy, no abrir más.
        max_daily = float(getattr(self.config, "CRYPTO_MAX_DAILY_LOSS_PCT", 0) or 0)
        if max_daily > 0 and equity is not None:
            daily_loss = self._daily_loss_pct(equity)
            if daily_loss is not None:
                checks.append({
                    "label": f"Pérdida del día: {daily_loss:.1f}% < {max_daily:.1f}%",
                    "ok": daily_loss < max_daily,
                    "fail_reason": f"Pérdida del día {daily_loss:.1f}% alcanzó el tope {max_daily:.1f}% — no se abren más hasta mañana",
                })

        # Stop siempre definido (Guardián: stop obligatorio)
        checks.append({
            "label": "Stop distance > 0 (stop obligatorio)",
            "ok": stop_distance is not None and stop_distance > 0,
            "fail_reason": "No se pudo calcular distancia de stop — orden bloqueada",
        })


        # Guardián: riesgo abierto total (además de MAX_EXPOSURE_PCT genérico)
        max_open_risk = float(getattr(self.config, "CRYPTO_MAX_OPEN_RISK_PCT", 0) or 0)
        if max_open_risk > 0:
            # exposure_pct ya es suma de risk_amount / equity
            projected = exposure_pct + (risk_amount / equity * 100 if equity and equity > 0 else 0)
            checks.append({
                "label": f"Riesgo abierto proyectado: {projected:.1f}% < {max_open_risk:.1f}%",
                "ok": projected < max_open_risk,
                "fail_reason": f"Riesgo abierto {projected:.1f}% superaría el tope Guardián {max_open_risk:.1f}%",
            })

        # Datos: ticker vs precio de la señal (última vela) — max 0,5%
        max_tick_div = float(getattr(self.config, "CRYPTO_TICK_VS_CANDLE_MAX_PCT", 0) or 0)
        if max_tick_div > 0 and ticker and isinstance(ticker, dict) and price:
            last = ticker.get("last") or ticker.get("close") or ticker.get("bid")
            try:
                last = float(last) if last is not None else None
            except (TypeError, ValueError):
                last = None
            if last and last > 0:
                div_pct = abs(last - price) / price * 100.0
                checks.append({
                    "label": f"Ticker vs vela: {div_pct:.2f}% ≤ {max_tick_div:.2f}%",
                    "ok": div_pct <= max_tick_div,
                    "fail_reason": f"Ticker ({last}) y precio señal ({price}) difieren {div_pct:.2f}% > {max_tick_div}% — dato no confiable",
                })

        overall_pass = all(c["ok"] for c in checks)
        return {
            "pass": overall_pass,
            "checks": checks,
            "risk_amount": risk_amount,
            "position_size": position_size,
            "stop_distance": stop_distance,
            "atr_stop_mult": stop_mult,
            "exposure_pct": exposure_pct,
            "drawdown_pct": dd_pct,
            "drawdown_risk_mult": drawdown_risk_mult,
            "volatility_pct": vol_pct,
            "volatility_regime": vol_regime,
            "regime_size_mult": regime_size_mult,
            "target_vol_mult": target_vol_mult,
            "var": var_result,
        }
