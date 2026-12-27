"""BTC 'Up or Down' de 15 minutos en Polymarket — motor puro (sin red).

Reglas oficiales del mercado (Polymarket / Chainlink):
  - Resuelve UP si el TWAP de 60 s de Bitcoin (Chainlink BTC/USD) al FINAL del
    rango de 15 min es >= al TWAP de 60 s al INICIO de ese rango (price_to_beat).
  - En caso contrario resuelve DOWN.
  - Fuente única de resolución: stream Chainlink
    https://data.chain.link/streams/btc-usd-twap-60s-streams
  - No cuenta el spot de exchanges ni otras referencias: solo ese TWAP.

Contratos: slug `btc-updown-15m-<unix_inicio>`, ventanas de 900 s alineadas a epoch.

Modelo (sombra / hold-to-resolution):
  - P(UP) bajo lognormal con μ=0, tiempo efectivo del TWAP de 60 s (resta ~40 s
    de varianza cuando T>60).
  - σ por retornos de 1 min con piso, EWMA y mínimo de muestras (misma lógica
    robusta que el módulo de señales).
  - Probabilidad acotada en [2%, 98%].
  - Mezcla modelo ↔ mid del libro cuando hay desacuerdo grande.
  - EV neto de comprar al ask (comisión taker Polymarket) y mantener hasta resolver.

No hay scalping ni órdenes reales aquí: el ciclo solo mide modelo vs mercado.
"""
import json
import math

WINDOW_SEC = 900
SQRT2 = math.sqrt(2.0)
MODEL_VERSION = "btc15m-chainlink-twap-v2"

# Volatilidad robusta (alineada con kalshi_signal_engine v2)
VOL_FLOOR_BP_MIN = 2.0
VOL_FLOOR_PER_MIN = VOL_FLOOR_BP_MIN / 1e4
VOL_MIN_1M_RETURNS = 10
P_FLOOR = 0.02
P_CEIL = 0.98


def phi(x):
    return 0.5 * (1.0 + math.erf(x / SQRT2))


def window_start(t):
    """Inicio de la ventana de 15 min que contiene el timestamp t (unix)."""
    return int(t) // WINDOW_SEC * WINDOW_SEC


def slug_for(t0, asset="btc"):
    return f"{asset}-updown-15m-{int(t0)}"


def fee_ps(p, rate, exp):
    """Comisión taker por acción: tasa * (p*(1-p))**exponente. None si no se conoce la tasa."""
    if rate is None or p is None or not (0.0 < p < 1.0):
        return None if rate is None else 0.0
    return rate * (p * (1.0 - p)) ** (exp if exp else 1.0)


def eff_time_s(remaining_s):
    """Segundos efectivos de varianza bajo liquidación por TWAP de 60 s de Chainlink.

    La resolución compara TWAP_final vs TWAP_inicio (price_to_beat). El TWAP final
    promedia el último minuto: la varianza residual equivale a restar 40 s al
    horizonte cuando T>60, o T³/10800 cuando T≤60.
    """
    r = max(float(remaining_s), 0.0)
    return r - 40.0 if r > 60 else r ** 3 / 10800.0


def p_up(spot, strike, sigma_per_sec, remaining_s, vol_mult=1.3, p_floor=P_FLOOR, p_ceil=P_CEIL):
    """P(UP) = Φ(ln(S/K) / (σ·vol_mult·√T_eff)), μ=0.

    Empate (TWAP_final >= price_to_beat) gana UP, como en las reglas de Polymarket.
    Acotada en [p_floor, p_ceil]. None si faltan datos.
    `spot` debería aproximar el TWAP Chainlink vigente; si solo hay spot de exchange,
    es un proxy (el mercado ya incorpora el stream oficial en el precio del contrato).
    """
    if not spot or spot <= 0 or not strike or strike <= 0 or not sigma_per_sec or sigma_per_sec <= 0:
        return None
    te = eff_time_s(remaining_s)
    if te <= 0:
        return p_ceil if spot >= strike else p_floor
    z = math.log(spot / strike) / (sigma_per_sec * vol_mult * math.sqrt(te))
    return min(max(phi(z), p_floor), p_ceil)


def realized_sigma_per_min(closes, short_n=30, long_n=240, half_life_min=20.0):
    """σ por minuto a partir de cierres de 1 min. Piso + EWMA + mínimo de retornos."""
    only = [float(c) if not isinstance(c, (tuple, list)) else float(c[1]) for c in (closes or [])]
    only = [p for p in only if p and p > 0]
    if len(only) < VOL_MIN_1M_RETURNS + 1:
        return None
    rets = [math.log(b / a) for a, b in zip(only, only[1:]) if a > 0 and b > 0]
    n = len(rets)
    if n < VOL_MIN_1M_RETURNS:
        return None

    def var(xs):
        if len(xs) < 2:
            return 0.0
        m = sum(xs) / len(xs)
        return sum((x - m) ** 2 for x in xs) / max(len(xs) - 1, 1)

    short = rets[-min(short_n, n):]
    long_ = rets[-min(long_n, n):]
    sq = [r * r for r in rets]
    weights = [0.5 ** ((n - 1 - i) / half_life_min) for i in range(n)]
    wsum = sum(weights) or 1.0
    ewma = sum(s * w for s, w in zip(sq, weights)) / wsum
    simple = 0.5 * var(short) + 0.5 * var(long_)
    mid = 0.7 * ewma + 0.3 * simple
    sigma = math.sqrt(mid) if mid > 0 else 0.0
    return max(sigma, VOL_FLOOR_PER_MIN)


def ev_hold_per_dollar(p_win, ask, rate, exp):
    """EV por dólar de comprar al ask (taker) y mantener hasta la resolución oficial."""
    if p_win is None or ask is None or not (0.0 < ask < 1.0):
        return None
    fee = fee_ps(ask, rate, exp)
    cost = ask + (fee or 0.0)
    return p_win / cost - 1.0


def _as_list(v):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except json.JSONDecodeError:
            return [v]
    return v or []


def parse_event(ev, t0):
    """Evento Gamma -> contrato Up/Down, o None.

    price_to_beat = TWAP Chainlink de 60 s al inicio de la ventana (publicado por Polymarket).
    winning_outcome solo si el mercado está cerrado y un lado vale >= 0.99.
    """
    if not isinstance(ev, dict):
        return None
    mk = (ev.get("markets") or [None])[0]
    if not isinstance(mk, dict):
        return None
    outcomes = [str(o).lower() for o in _as_list(mk.get("outcomes"))]
    tokens = _as_list(mk.get("clobTokenIds"))
    if len(tokens) != 2:
        return None
    i_up = outcomes.index("up") if "up" in outcomes else 0
    ptb = None
    for meta in (ev.get("eventMetadata"), mk.get("eventMetadata")):
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except json.JSONDecodeError:
                meta = None
        if isinstance(meta, dict) and meta.get("priceToBeat") not in (None, ""):
            try:
                ptb = float(meta["priceToBeat"])
            except (TypeError, ValueError):
                ptb = None
            if ptb:
                break
    winning = None
    prices = _as_list(mk.get("outcomePrices"))
    if mk.get("closed") and len(prices) == 2:
        try:
            p = [float(x) for x in prices]
            if max(p) >= 0.99:
                winning = "UP" if p[i_up] >= 0.99 else "DOWN"
        except ValueError:
            pass
    return {
        "slug": ev.get("slug") or slug_for(t0),
        "condition_id": mk.get("conditionId"),
        "token_up": str(tokens[i_up]),
        "token_down": str(tokens[1 - i_up]),
        "t_start": int(t0),
        "t_end": int(t0) + WINDOW_SEC,
        "price_to_beat": ptb,
        "ptb_source": "polymarket_eventMetadata" if ptb else None,
        "resolution": "chainlink_btc_usd_twap_60s",
        "winning_outcome": winning,
    }


def mid_of(bid, ask):
    if bid is not None and ask is not None:
        return (bid + ask) / 2.0
    return None


def blend_p_up(p_model, mid_up, model_weight=0.6):
    """Mezcla modelo y mid del libro; si discrepan >25¢ baja el peso del modelo."""
    if p_model is None:
        return None
    if mid_up is None or not (0.0 < mid_up < 1.0):
        return p_model
    w = float(model_weight)
    if abs(p_model - mid_up) > 0.25:
        w = min(w, 0.40)
    p = w * p_model + (1.0 - w) * mid_up
    return min(max(p, P_FLOOR), P_CEIL)


def shadow_row(contract, now_ts, spot, sigma_min, books, fee, cfg):
    """Fila de sombra: P(UP) del modelo (reglas Chainlink TWAP) vs precio del mercado.

    books = {"up": {"best_bid","best_ask"}|None, "down": ...}
    fee = {"rate","exponent"}|None
    """
    elapsed = now_ts - contract["t_start"]
    remaining = contract["t_end"] - now_ts
    sigma_s = sigma_min / math.sqrt(60.0) if sigma_min else None
    vol_mult = getattr(cfg, "BTC15M_VOL_MULT", 1.3)
    p_floor = getattr(cfg, "BTC15M_P_FLOOR", P_FLOOR)
    p_ceil = getattr(cfg, "BTC15M_P_CEIL", P_CEIL)
    p_model = p_up(spot, contract.get("price_to_beat"), sigma_s, remaining, vol_mult, p_floor, p_ceil) if sigma_s else None
    up, dn = (books or {}).get("up") or {}, (books or {}).get("down") or {}
    mid_u = mid_of(up.get("best_bid"), up.get("best_ask"))
    w = getattr(cfg, "BTC15M_MODEL_WEIGHT", 0.6)
    pu = blend_p_up(p_model, mid_u, w)
    rate = (fee or {}).get("rate")
    exp = (fee or {}).get("exponent")
    return {
        "slug": contract["slug"],
        "condition_id": contract.get("condition_id"),
        "t_start": contract["t_start"],
        "t_end": contract["t_end"],
        "elapsed_s": float(elapsed),
        "price_to_beat": contract.get("price_to_beat"),
        "ptb_source": contract.get("ptb_source"),
        "resolution": contract.get("resolution") or "chainlink_btc_usd_twap_60s",
        "spot": spot,
        "sigma_min": sigma_min,
        "vol_mult": vol_mult,
        "model_p_up": p_model,
        "blended_p_up": pu,
        "bid_up": up.get("best_bid"),
        "ask_up": up.get("best_ask"),
        "bid_down": dn.get("best_bid"),
        "ask_down": dn.get("best_ask"),
        "mid_up": mid_u,
        "fee_rate": rate,
        "fee_exponent": exp,
        "ev_up_net": ev_hold_per_dollar(pu, up.get("best_ask"), rate, exp),
        "ev_down_net": ev_hold_per_dollar(None if pu is None else 1.0 - pu, dn.get("best_ask"), rate, exp),
        "model_version": MODEL_VERSION,
    }
