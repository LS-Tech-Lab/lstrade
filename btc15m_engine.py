"""BTC 'Up or Down' de 15 minutos en Polymarket — motor puro (sin red).

Reglas oficiales:
  UP si el TWAP 60s Chainlink BTC/USD al final del rango ≥ TWAP al inicio (price_to_beat).
  Fuente: https://data.chain.link/streams/btc-usd-twap-60s-streams

Operación: papel (señales + equity del módulo `btc15m`), comprar al ask y mantener
hasta la resolución oficial. Sin scalping en tiempo real.
"""
import json
import math

WINDOW_SEC = 900
SQRT2 = math.sqrt(2.0)
MODEL_VERSION = "btc15m-paper-v1"

VOL_FLOOR_BP_MIN = 2.0
VOL_FLOOR_PER_MIN = VOL_FLOOR_BP_MIN / 1e4
VOL_MIN_1M_RETURNS = 10
P_FLOOR = 0.02
P_CEIL = 0.98


def phi(x):
    return 0.5 * (1.0 + math.erf(x / SQRT2))


def window_start(t):
    return int(t) // WINDOW_SEC * WINDOW_SEC


def slug_for(t0, asset="btc"):
    return f"{asset}-updown-15m-{int(t0)}"


def fee_ps(p, rate, exp):
    if rate is None or p is None or not (0.0 < p < 1.0):
        return None if rate is None else 0.0
    return rate * (p * (1.0 - p)) ** (exp if exp else 1.0)


def eff_time_s(remaining_s):
    r = max(float(remaining_s), 0.0)
    return r - 40.0 if r > 60 else r ** 3 / 10800.0


def p_up(spot, strike, sigma_per_sec, remaining_s, vol_mult=1.3, p_floor=P_FLOOR, p_ceil=P_CEIL):
    """P(UP); empate (TWAP_final >= price_to_beat) gana UP."""
    if not spot or spot <= 0 or not strike or strike <= 0 or not sigma_per_sec or sigma_per_sec <= 0:
        return None
    te = eff_time_s(remaining_s)
    if te <= 0:
        return p_ceil if spot >= strike else p_floor
    z = math.log(spot / strike) / (sigma_per_sec * vol_mult * math.sqrt(te))
    return min(max(phi(z), p_floor), p_ceil)


def realized_sigma_per_min(closes, short_n=30, long_n=240, half_life_min=20.0):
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
    if p_model is None:
        return None
    if mid_up is None or not (0.0 < mid_up < 1.0):
        return p_model
    w = float(model_weight)
    if abs(p_model - mid_up) > 0.25:
        w = min(w, 0.40)
    return min(max(w * p_model + (1.0 - w) * mid_up, P_FLOOR), P_CEIL)


def evaluate_entry(contract, now_ts, spot, sigma_min, books, fee, cfg):
    """Elige el mejor lado (UP o DOWN) para comprar al ask y mantener hasta resolver.

    Devuelve (candidato_dict | None, motivo_descarte | None).
    """
    if not contract or not contract.get("price_to_beat"):
        return None, "sin_price_to_beat"
    if not sigma_min or sigma_min <= 0:
        return None, "sin_volatilidad"
    remaining = contract["t_end"] - now_ts
    elapsed = now_ts - contract["t_start"]
    min_left = getattr(cfg, "BTC15M_MIN_LEFT_S", 180)
    max_left = getattr(cfg, "BTC15M_MAX_LEFT_S", 720)
    if remaining < min_left or remaining > max_left:
        return None, "ventana_de_tiempo"
    if elapsed < getattr(cfg, "BTC15M_MIN_ELAPSED_S", 60):
        return None, "muy_temprano"

    sigma_s = sigma_min / math.sqrt(60.0)
    vol_mult = getattr(cfg, "BTC15M_VOL_MULT", 1.3)
    p_model = p_up(
        spot, contract["price_to_beat"], sigma_s, remaining, vol_mult,
        getattr(cfg, "BTC15M_P_FLOOR", P_FLOOR), getattr(cfg, "BTC15M_P_CEIL", P_CEIL),
    )
    if p_model is None:
        return None, "sin_probabilidad"

    up_book = (books or {}).get("up") or {}
    dn_book = (books or {}).get("down") or {}
    mid_u = mid_of(up_book.get("best_bid"), up_book.get("best_ask"))
    p_blended = blend_p_up(p_model, mid_u, getattr(cfg, "BTC15M_MODEL_WEIGHT", 0.6))

    rate = (fee or {}).get("rate")
    exp = (fee or {}).get("exponent") or 1.0
    min_price = getattr(cfg, "BTC15M_MIN_PRICE", 0.15)
    max_price = getattr(cfg, "BTC15M_MAX_PRICE", 0.85)
    max_spread = getattr(cfg, "BTC15M_MAX_SPREAD", 0.05)
    min_ev = getattr(cfg, "BTC15M_MIN_EV_NET", 0.04)

    best = None
    for side, p_side, book, token in (
        ("UP", p_blended, up_book, contract["token_up"]),
        ("DOWN", 1.0 - p_blended if p_blended is not None else None, dn_book, contract["token_down"]),
    ):
        if p_side is None:
            continue
        ask = book.get("best_ask")
        bid = book.get("best_bid")
        if ask is None or not (min_price <= ask <= max_price):
            continue
        if bid is not None and (ask - bid) > max_spread:
            continue
        fee = fee_ps(ask, rate, exp) or 0.0
        eff = ask + fee
        ev = p_side - eff  # EV por contrato (pago $1 si gana)
        if ev < min_ev:
            continue
        if best is None or ev > best["ev_net"]:
            best = {
                "slug": contract["slug"],
                "condition_id": contract.get("condition_id"),
                "token_id": token,
                "side": side,
                "direction": side,  # alias
                "my_prob": round(p_side, 4),
                "model_p_up": round(p_model, 4),
                "blended_p_up": round(p_blended, 4) if p_blended is not None else None,
                "market_price": round(ask, 4),
                "fee_per_share": round(fee, 5),
                "eff_price": round(eff, 5),
                "ev_net": round(ev, 4),
                "bid": bid,
                "ask": ask,
                "spot": spot,
                "price_to_beat": contract["price_to_beat"],
                "sigma_min": sigma_min,
                "remaining_s": round(remaining, 1),
                "t_start": contract["t_start"],
                "t_end": contract["t_end"],
                "close_time": contract["t_end"],  # unix; cycle formatea ISO
                "model_version": MODEL_VERSION,
                "resolution": "chainlink_btc_usd_twap_60s",
            }
    if best is None:
        return None, "sin_edge"
    return best, None


def build_signal_message(c, cfg):
    stake = getattr(cfg, "BTC15M_STAKE_USD", 1.0)
    lines = [
        f"🪙 *POLYMARKET BTC 15m (papel)*",
        "",
        f"🟢 *SEÑAL: COMPRAR {c['side']}*",
        f"   Contrato: `{c['slug']}`",
        f"   Prob modelo: {c['my_prob']*100:.0f}%  ·  Ask: {c['market_price']*100:.0f}¢",
        f"   EV neto: {c['ev_net']*100:+.1f}¢/contrato  ·  Stake: ${stake:.2f}",
        f"   Spot≈{c['spot']:,.0f}  ·  a superar {c['price_to_beat']:,.0f}",
        f"   Quedan {c['remaining_s']/60:.1f} min · Chainlink TWAP 60s",
        "",
        f"🔗 https://polymarket.com/event/{c['slug']}",
    ]
    return "\n".join(lines)


def build_result_message(sig, outcome, new_equity=None):
    won = outcome == "win"
    eff = sig.get("eff_price") or sig.get("market_price") or 0
    ret = ((1 - eff) / eff * 100) if (won and eff > 0) else -100.0
    lines = [
        f"{'✅' if won else '🛑'} *BTC 15m resuelto* — {sig.get('side')} ({'ganó' if won else 'perdió'})",
        f"   `{sig.get('slug')}`",
        f"   Entrada: ${eff:.3f} → {'+'+format(ret,'.0f') if won else format(ret,'.0f')}%",
    ]
    if new_equity is not None:
        lines.append(f"   Equity módulo btc15m: ${new_equity:,.2f}")
    return "\n".join(lines)
