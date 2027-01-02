"""BTC 'Up or Down' de 15 minutos en Polymarket — motor puro (sin red).

Reglas oficiales:
  UP si el TWAP 60s Chainlink BTC/USD al final del rango ≥ TWAP al inicio (price_to_beat).
  Fuente: https://data.chain.link/streams/btc-usd-twap-60s-streams

Operación: papel (señales + equity del módulo `btc15m`), comprar al ask y mantener
hasta la resolución oficial. Sin scalping en tiempo real.

Regla de entrada (02/01/2027, tomada de la estrategia principal "MKx" del robot anterior):
comprar el lado que va ganando cuando BTC está al menos $20 a su favor, cuesta 70–89¢ y
faltan 1–9 minutos. El modelo p_up ya NO decide: medido en 646 contratos, el precio del
mercado acierta más que cualquier mezcla con él. Se sigue guardando para compararlo.
Con esos datos la regla queda en tablas (ni gana ni pierde); ver tools/medir_btc15m.sql.
"""
import json
import math

from telegram_format import cents, message, money, result

WINDOW_SEC = 900
SQRT2 = math.sqrt(2.0)
MODEL_VERSION = "btc15m-favorito-v5"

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


def _limits(cfg):
    return {
        "min_left_s": getattr(cfg, "BTC15M_MIN_LEFT_S", 60),
        "max_left_s": getattr(cfg, "BTC15M_MAX_LEFT_S", 540),
        "min_dist_usd": getattr(cfg, "BTC15M_MIN_DIST_USD", 20.0),
        "min_price": getattr(cfg, "BTC15M_MIN_PRICE", 0.70),
        "max_price": getattr(cfg, "BTC15M_MAX_PRICE", 0.89),
        "max_spread": getattr(cfg, "BTC15M_MAX_SPREAD", 0.05),
    }


def _model_p_up(contract, now_ts, spot, sigma_min, cfg):
    """Solo informativo: se guarda para poder compararlo con el mercado."""
    return p_up(
        spot, contract["price_to_beat"], sigma_min / math.sqrt(60.0), contract["t_end"] - now_ts,
        getattr(cfg, "BTC15M_VOL_MULT", 1.3),
        getattr(cfg, "BTC15M_P_FLOOR", P_FLOOR), getattr(cfg, "BTC15M_P_CEIL", P_CEIL),
    )


def evaluate_entry(contract, now_ts, spot, sigma_min, books, fee, cfg):
    """Compra al ask el lado que va ganando, si cumple la regla; se mantiene hasta resolver.

    Devuelve (candidato_dict | None, motivo_descarte | None).
    """
    if not contract or not contract.get("price_to_beat"):
        return None, "sin_price_to_beat"
    if not sigma_min or sigma_min <= 0:
        return None, "sin_volatilidad"
    lim = _limits(cfg)
    remaining = contract["t_end"] - now_ts
    if remaining < lim["min_left_s"] or remaining > lim["max_left_s"]:
        return None, "ventana_de_tiempo"
    dist = spot - contract["price_to_beat"]
    if abs(dist) < lim["min_dist_usd"]:
        return None, "btc_cerca"

    side = "UP" if dist > 0 else "DOWN"
    book = (books or {}).get("up" if side == "UP" else "down") or {}
    ask, bid = book.get("best_ask"), book.get("best_bid")
    if ask is None or not (lim["min_price"] <= ask <= lim["max_price"]):
        return None, "precio_fuera_rango"
    if bid is not None and (ask - bid) > lim["max_spread"]:
        return None, "spread_alto"

    p_model = _model_p_up(contract, now_ts, spot, sigma_min, cfg)
    # Probabilidad = la que dice el mercado (punto medio), no la del modelo.
    prob = mid_of(bid, ask) or ask
    fee_v = fee_ps(ask, (fee or {}).get("rate"), (fee or {}).get("exponent") or 1.0) or 0.0
    eff = ask + fee_v
    return {
        "slug": contract["slug"],
        "condition_id": contract.get("condition_id"),
        "token_id": contract["token_up" if side == "UP" else "token_down"],
        "side": side,
        "direction": side,
        "my_prob": round(prob, 4),
        "model_p_up": round(p_model, 4) if p_model is not None else None,
        "market_price": round(ask, 4),
        "fee_per_share": round(fee_v, 5),
        "eff_price": round(eff, 5),
        "ev_net": round(prob - eff, 4),
        "bid": bid,
        "ask": ask,
        "spot": spot,
        "price_to_beat": contract["price_to_beat"],
        "sigma_min": sigma_min,
        "remaining_s": round(remaining, 1),
        "t_start": contract["t_start"],
        "t_end": contract["t_end"],
        "close_time": contract["t_end"],
        "model_version": MODEL_VERSION,
        "resolution": "chainlink_btc_usd_twap_60s",
        "confidence_tier": None,
    }, None


def diagnose_market(contract, now_ts, spot, sigma_min, books, fee, cfg):
    """Snapshot completo del contrato actual (siempre), más candidato de entrada si hay edge.

    Pensado para el panel en vivo (tradels / BTC 15m): no filtra el detalle cuando
    no hay trade; solo marca would_trade y skip_reason.
    """
    remaining = (contract["t_end"] - now_ts) if contract else None
    elapsed = (now_ts - contract["t_start"]) if contract else None
    lim = _limits(cfg)
    out = {
        "slug": (contract or {}).get("slug"),
        "t_start": (contract or {}).get("t_start"),
        "t_end": (contract or {}).get("t_end"),
        "remaining_s": round(remaining, 1) if remaining is not None else None,
        "elapsed_s": round(elapsed, 1) if elapsed is not None else None,
        "spot": spot,
        "price_to_beat": (contract or {}).get("price_to_beat"),
        "sigma_min": round(sigma_min, 6) if sigma_min else None,
        "sigma_bp_min": round(sigma_min * 10000, 2) if sigma_min else None,
        "model_p_up": None,
        "mid_up": None,
        "mid_down": None,
        "up": None,
        "down": None,
        "window_ok": False,
        "would_trade": False,
        "side": None,
        "ev_net": None,
        "my_prob": None,
        "market_price": None,
        "skip_reason": None,
        "model_version": MODEL_VERSION,
        "resolution": "chainlink_btc_usd_twap_60s",
        "thresholds": lim,
    }
    if not contract:
        out["skip_reason"] = "sin_contrato"
        return out
    if not contract.get("price_to_beat"):
        out["skip_reason"] = "sin_price_to_beat"
        return out
    if not sigma_min or sigma_min <= 0:
        out["skip_reason"] = "sin_volatilidad"
        return out
    if remaining is None:
        out["skip_reason"] = "sin_tiempo"
        return out

    out["window_ok"] = lim["min_left_s"] <= remaining <= lim["max_left_s"]
    p_model = _model_p_up(contract, now_ts, spot, sigma_min, cfg)
    out["model_p_up"] = round(p_model, 4) if p_model is not None else None

    up_book = (books or {}).get("up") or {}
    dn_book = (books or {}).get("down") or {}
    mid_u = mid_of(up_book.get("best_bid"), up_book.get("best_ask"))
    mid_d = mid_of(dn_book.get("best_bid"), dn_book.get("best_ask"))
    out["mid_up"] = round(mid_u, 4) if mid_u is not None else None
    out["mid_down"] = round(mid_d, 4) if mid_d is not None else None

    rate = (fee or {}).get("rate")
    exp = (fee or {}).get("exponent") or 1.0
    ahead = spot - contract["price_to_beat"]

    def side_view(side, prob, book):
        ask = book.get("best_ask")
        bid = book.get("best_bid")
        fee_v = (fee_ps(ask, rate, exp) if ask is not None else None) or 0.0
        eff = (ask + fee_v) if ask is not None else None
        reasons = []
        if not out["window_ok"]:
            reasons.append("ventana_de_tiempo")
        if (ahead if side == "UP" else -ahead) < lim["min_dist_usd"]:
            reasons.append("btc_cerca")
        if ask is None or not (lim["min_price"] <= ask <= lim["max_price"]):
            reasons.append("precio_fuera_rango")
        elif bid is not None and (ask - bid) > lim["max_spread"]:
            reasons.append("spread_alto")
        return {
            "side": side,
            "prob": round(prob, 4) if prob is not None else None,
            "bid": round(bid, 4) if bid is not None else None,
            "ask": round(ask, 4) if ask is not None else None,
            "fee": round(fee_v, 5),
            "eff_price": round(eff, 5) if eff is not None else None,
            "ev_net": round(prob - eff, 4) if prob is not None and eff is not None else None,
            "pass": not reasons,
            "blockers": reasons,
        }

    out["up"] = side_view("UP", mid_u, up_book)
    out["down"] = side_view("DOWN", mid_d, dn_book)

    cand, why = evaluate_entry(contract, now_ts, spot, sigma_min, books, fee, cfg)
    if cand:
        out["would_trade"] = True
        out["side"] = cand["side"]
        out["ev_net"] = cand["ev_net"]
        out["my_prob"] = cand["my_prob"]
        out["market_price"] = cand["market_price"]
        out["skip_reason"] = None
        out["gate_label"] = "edge"
    else:
        out["would_trade"] = False
        out["skip_reason"] = why
        lead = out["up"] if ahead >= 0 else out["down"]
        out["side"] = lead["side"]
        out["market_price"] = lead["ask"]
        out["my_prob"] = lead["prob"]
        out["gate_label"] = "fuera_ventana" if why == "ventana_de_tiempo" else "sin_entrada"
    # Book raw for mini-orderbook UI
    out["book_up"] = {
        "bid": up_book.get("best_bid"),
        "ask": up_book.get("best_ask"),
    }
    out["book_down"] = {
        "bid": dn_book.get("best_bid"),
        "ask": dn_book.get("best_ask"),
    }
    if out.get("price_to_beat") and out.get("spot"):
        out["distance"] = out["spot"] - out["price_to_beat"]
        out["distance_bps"] = (out["distance"] / out["price_to_beat"]) * 10000.0
    return out


def build_signal_message(c, cfg):
    stake = getattr(cfg, "BTC15M_STAKE_USD", 1.0)
    lim = _limits(cfg)
    side = "sube (UP)" if c["side"] == "UP" else "baja (DOWN)"
    eff = c.get("eff_price") or c["market_price"]
    gain = stake * (1 - eff) / eff if eff else 0
    return message(
        "🟢", f"BTC {side}", "BTC 15m",
        f"Compra {c['side']} a {cents(c['market_price'])} · quedan {c['remaining_s'] / 60:.0f} min",
        f"Con {money(stake)}: ganas {money(gain)} o pierdes {money(stake)}",
        f"BTC va ${abs(c['spot'] - c['price_to_beat']):,.0f} a favor",
        f"No entres si ya cuesta más de {cents(min(c['market_price'] + 0.03, lim['max_price']))}.",
        f"[Abrir mercado](https://polymarket.com/event/{c['slug']})",
    )


def build_result_message(sig, outcome, new_equity=None):
    stake = float(sig.get("stake_dollars") or 1.0)
    eff = sig.get("eff_price") or sig.get("market_price") or 0
    if outcome == "win":
        pnl = stake * (1 - eff) / eff if eff else None
    else:
        pnl = -stake if outcome == "loss" else None
    return result(pnl, "BTC 15m", f"Apostaste a {sig.get('side')} a {cents(eff)}", balance=new_equity)
