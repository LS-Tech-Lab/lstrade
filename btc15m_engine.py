"""BTC 'Up or Down' de 15 minutos en Polymarket: motor puro del modelo (sin red).

Adaptado (26/12/2026) de worker/engine.py y worker/sources.py del repo robot-polymarket
(administracionvz83): contratos `btc-updown-15m-<inicio>`, tiempo efectivo del TWAP de 60 s de Chainlink,
volatilidad por retornos de 1 minuto con piso, probabilidad acotada en [2%, 98%] y comisión
taker de Polymarket = tasa * (p*(1-p))**exponente (maker = 0).

NO se copió su estrategia de scalping (+10% con stop -25%, Monte Carlo sobre libro de 1 s): exige un
proceso permanente con WebSocket; nuestro bot corre por cron cada ~2 min. Aquí se mide el modelo
contra el mercado (sombra) y se calcula el EV de comprar y mantener hasta la resolución.
"""
import json
import math
import re

WINDOW_SEC = 900
SQRT2 = math.sqrt(2.0)


def phi(x):
    return 0.5 * (1.0 + math.erf(x / SQRT2))


def window_start(t):
    return int(t) // WINDOW_SEC * WINDOW_SEC


def slug_for(t0, asset="btc"):
    return f"{asset}-updown-15m-{int(t0)}"


def fee_ps(p, rate, exp):
    """Comisión taker por acción: tasa * (p*(1-p))**exponente. None si no se conoce la tasa."""
    if rate is None or p is None or not (0.0 < p < 1.0):
        return None if rate is None else 0.0
    return rate * (p * (1.0 - p)) ** (exp if exp else 1.0)


def eff_time_s(remaining_s):
    """Segundos efectivos de varianza: liquida con el TWAP de 60 s, cuya varianza equivale a restar 40 s
    al horizonte (T>60) o a T^3/10800 (T<=60)."""
    r = max(float(remaining_s), 0.0)
    return r - 40.0 if r > 60 else r ** 3 / 10800.0


def p_up(spot, strike, sigma_per_sec, remaining_s, vol_mult=1.3, p_floor=0.02, p_ceil=0.98):
    """P(UP) = Phi(ln(S/K) / (sigma*vol_mult*sqrt(T_eff))), deriva 0, empate (>=) gana UP.
    Acotada en [p_floor, p_ceil]. None si faltan datos."""
    if not spot or spot <= 0 or not strike or strike <= 0 or not sigma_per_sec or sigma_per_sec <= 0:
        return None
    te = eff_time_s(remaining_s)
    if te <= 0:
        return p_ceil if spot >= strike else p_floor
    z = math.log(spot / strike) / (sigma_per_sec * vol_mult * math.sqrt(te))
    return min(max(phi(z), p_floor), p_ceil)


def ev_hold_per_dollar(p_win, ask, rate, exp):
    """EV por dólar invertido de comprar al ask (con comisión taker) y mantener hasta resolver.
    Paga $1 por acción si gana. None si no hay ask o probabilidad."""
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
    """Evento de Gamma -> dict del contrato, o None si no es un contrato válido Up/Down.
    winning_outcome solo si el mercado está cerrado y un lado vale >= 0.99."""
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
        "slug": ev.get("slug") or slug_for(t0), "condition_id": mk.get("conditionId"),
        "token_up": str(tokens[i_up]), "token_down": str(tokens[1 - i_up]),
        "t_start": int(t0), "t_end": int(t0) + WINDOW_SEC,
        "price_to_beat": ptb, "ptb_source": "polymarket_eventMetadata" if ptb else None,
        "winning_outcome": winning,
    }


def mid_of(bid, ask):
    if bid is not None and ask is not None:
        return (bid + ask) / 2.0
    return None


def shadow_row(contract, now_ts, spot, sigma_min, books, fee, cfg):
    """Fila de sombra: probabilidad del modelo frente al mercado en este instante.
    books = {"up": {"best_bid","best_ask"}|None, "down": ...}; fee = {"rate","exponent"}|None."""
    elapsed = now_ts - contract["t_start"]
    remaining = contract["t_end"] - now_ts
    sigma_s = sigma_min / math.sqrt(60.0) if sigma_min else None
    vol_mult = getattr(cfg, "BTC15M_VOL_MULT", 1.3)
    pu = p_up(spot, contract.get("price_to_beat"), sigma_s, remaining, vol_mult,
              getattr(cfg, "BTC15M_P_FLOOR", 0.02), getattr(cfg, "BTC15M_P_CEIL", 0.98)) if sigma_s else None
    up, dn = (books or {}).get("up") or {}, (books or {}).get("down") or {}
    rate = (fee or {}).get("rate")
    exp = (fee or {}).get("exponent")
    return {
        "slug": contract["slug"], "condition_id": contract.get("condition_id"),
        "t_start": contract["t_start"], "t_end": contract["t_end"],
        "elapsed_s": float(elapsed), "price_to_beat": contract.get("price_to_beat"),
        "ptb_source": contract.get("ptb_source"), "spot": spot, "sigma_min": sigma_min, "vol_mult": vol_mult,
        "model_p_up": pu,
        "bid_up": up.get("best_bid"), "ask_up": up.get("best_ask"),
        "bid_down": dn.get("best_bid"), "ask_down": dn.get("best_ask"),
        "mid_up": mid_of(up.get("best_bid"), up.get("best_ask")),
        "fee_rate": rate, "fee_exponent": exp,
        "ev_up_net": ev_hold_per_dollar(pu, up.get("best_ask"), rate, exp),
        "ev_down_net": ev_hold_per_dollar(None if pu is None else 1.0 - pu, dn.get("best_ask"), rate, exp),
    }
