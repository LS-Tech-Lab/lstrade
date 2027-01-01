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
MODEL_VERSION = "btc15m-manual-v4"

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
        # Umbral EV: manual usa buffer extra (lag de ejecución humana)
        min_ev_use = min_ev
        if getattr(cfg, "BTC15M_MANUAL_MODE", False):
            min_ev_use = max(min_ev, float(getattr(cfg, "BTC15M_MIN_EV_MANUAL", 0.035)))
        if ev < min_ev_use:
            continue
        min_prob = float(getattr(cfg, "BTC15M_MIN_PROB", 0.0) or 0.0)
        if p_side < min_prob:
            continue
        # No pelear demasiado al mid (el robot empírico castiga divergencias grandes)
        max_div = float(getattr(cfg, "BTC15M_MAX_DIVERGENCE", 0.25) or 0.25)
        if mid_u is not None and abs(p_model - mid_u) > max_div:
            continue
        # Spot debe estar del lado de la señal (UP: S>=K, DOWN: S<K) si se exige
        if getattr(cfg, "BTC15M_REQUIRE_SPOT_AGREE", False):
            K = contract["price_to_beat"]
            if side == "UP" and spot < K:
                continue
            if side == "DOWN" and spot >= K:
                continue
        if best is None or ev > best["ev_net"]:
            # Tier de confianza para el humano
            tier = "C"
            if ev >= float(getattr(cfg, "BTC15M_TIER_A_EV", 0.10)) and p_side >= float(getattr(cfg, "BTC15M_TIER_A_PROB", 0.65)):
                tier = "A"
            elif ev >= min_ev_use + 0.02 and p_side >= (min_prob + 0.04 if min_prob else 0.55):
                tier = "B"
            best = {
                "slug": contract["slug"],
                "condition_id": contract.get("condition_id"),
                "token_id": token,
                "side": side,
                "direction": side,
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
                "close_time": contract["t_end"],
                "model_version": MODEL_VERSION,
                "resolution": "chainlink_btc_usd_twap_60s",
                "confidence_tier": tier,
                "manual": bool(getattr(cfg, "BTC15M_MANUAL_MODE", False)),
            }
    if best is None:
        return None, "sin_edge"
    # Ventana temporal más estricta en modo manual (tiempo para comprar a mano)
    if getattr(cfg, "BTC15M_MANUAL_MODE", False):
        ml = float(getattr(cfg, "BTC15M_MIN_LEFT_MANUAL_S", 210))
        xl = float(getattr(cfg, "BTC15M_MAX_LEFT_MANUAL_S", 720))
        if remaining < ml or remaining > xl:
            return None, "ventana_manual"
    return best, None



def diagnose_market(contract, now_ts, spot, sigma_min, books, fee, cfg):
    """Snapshot completo del contrato actual (siempre), más candidato de entrada si hay edge.

    Pensado para el panel en vivo (tradels / BTC 15m): no filtra el detalle cuando
    no hay trade; solo marca would_trade y skip_reason.
    """
    remaining = (contract["t_end"] - now_ts) if contract else None
    elapsed = (now_ts - contract["t_start"]) if contract else None
    min_left = getattr(cfg, "BTC15M_MIN_LEFT_S", 180)
    max_left = getattr(cfg, "BTC15M_MAX_LEFT_S", 720)
    min_elapsed = getattr(cfg, "BTC15M_MIN_ELAPSED_S", 60)
    min_price = getattr(cfg, "BTC15M_MIN_PRICE", 0.15)
    max_price = getattr(cfg, "BTC15M_MAX_PRICE", 0.85)
    max_spread = getattr(cfg, "BTC15M_MAX_SPREAD", 0.05)
    min_ev = getattr(cfg, "BTC15M_MIN_EV_NET", 0.04)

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
        "blended_p_up": None,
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
        "thresholds": {
            "min_left_s": min_left,
            "max_left_s": max_left,
            "min_elapsed_s": min_elapsed,
            "min_ev_net": min_ev,
            "min_price": min_price,
            "max_price": max_price,
            "max_spread": max_spread,
        },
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

    out["window_ok"] = (remaining >= min_left and remaining <= max_left and elapsed >= min_elapsed)

    sigma_s = sigma_min / math.sqrt(60.0)
    vol_mult = getattr(cfg, "BTC15M_VOL_MULT", 1.3)
    p_model = p_up(
        spot, contract["price_to_beat"], sigma_s, remaining, vol_mult,
        getattr(cfg, "BTC15M_P_FLOOR", P_FLOOR), getattr(cfg, "BTC15M_P_CEIL", P_CEIL),
    )
    out["model_p_up"] = round(p_model, 4) if p_model is not None else None

    up_book = (books or {}).get("up") or {}
    dn_book = (books or {}).get("down") or {}
    mid_u = mid_of(up_book.get("best_bid"), up_book.get("best_ask"))
    mid_d = mid_of(dn_book.get("best_bid"), dn_book.get("best_ask"))
    out["mid_up"] = round(mid_u, 4) if mid_u is not None else None
    out["mid_down"] = round(mid_d, 4) if mid_d is not None else None
    p_blended = blend_p_up(p_model, mid_u, getattr(cfg, "BTC15M_MODEL_WEIGHT", 0.6)) if p_model is not None else None
    out["blended_p_up"] = round(p_blended, 4) if p_blended is not None else None

    rate = (fee or {}).get("rate")
    exp = (fee or {}).get("exponent") or 1.0

    def side_view(side, p_side, book):
        if p_side is None:
            return None
        ask = book.get("best_ask")
        bid = book.get("best_bid")
        fee_v = fee_ps(ask, rate, exp) if ask is not None else None
        fee_v = fee_v or 0.0
        eff = (ask + fee_v) if ask is not None else None
        ev = (p_side - eff) if (eff is not None) else None
        reasons = []
        if ask is None:
            reasons.append("sin_ask")
        elif not (min_price <= ask <= max_price):
            reasons.append("precio_fuera_rango")
        if bid is not None and ask is not None and (ask - bid) > max_spread:
            reasons.append("spread_alto")
        if ev is not None and ev < min_ev:
            reasons.append("ev_bajo")
        if not out["window_ok"]:
            if remaining < min_left or remaining > max_left:
                reasons.append("ventana_de_tiempo")
            if elapsed < min_elapsed:
                reasons.append("muy_temprano")
        return {
            "side": side,
            "prob": round(p_side, 4),
            "bid": round(bid, 4) if bid is not None else None,
            "ask": round(ask, 4) if ask is not None else None,
            "fee": round(fee_v, 5),
            "eff_price": round(eff, 5) if eff is not None else None,
            "ev_net": round(ev, 4) if ev is not None else None,
            "pass": len(reasons) == 0 and ev is not None and ev >= min_ev,
            "blockers": reasons,
        }

    out["up"] = side_view("UP", p_blended, up_book) if p_blended is not None else None
    out["down"] = side_view("DOWN", (1.0 - p_blended) if p_blended is not None else None, dn_book) if p_blended is not None else None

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
        out["skip_reason"] = why or "sin_edge"
        for s in (out["up"], out["down"]):
            if s and s.get("ev_net") is not None:
                if out["ev_net"] is None or s["ev_net"] > out["ev_net"]:
                    out["ev_net"] = s["ev_net"]
                    out["side"] = s["side"]
                    out["my_prob"] = s["prob"]
                    out["market_price"] = s["ask"]
        reason = out["skip_reason"]
        if reason in ("ventana_de_tiempo", "muy_temprano"):
            out["gate_label"] = "fuera_ventana"
        elif reason == "sin_price_to_beat":
            out["gate_label"] = "sin_ptb"
        elif reason in ("sin_volatilidad", "sin_probabilidad"):
            out["gate_label"] = "datos"
        else:
            out["gate_label"] = "sin_edge"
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
    tier = c.get("confidence_tier") or "?"
    manual = c.get("manual") or getattr(cfg, "BTC15M_MANUAL_MODE", False)
    head = "MANUAL · Polymarket BTC 15m" if manual else "POLYMARKET BTC 15m (papel)"
    lines = [
        f"🪙 *{head}*",
        "",
        f"{'🟢' if tier == 'A' else '🟡' if tier == 'B' else '⚪'} *COMPRAR {c['side']}* · tier *{tier}*",
        f"   Contrato: `{c['slug']}`",
        f"   Prob: {c['my_prob']*100:.0f}%  ·  Ask: {c['market_price']*100:.0f}¢  ·  EV {c['ev_net']*100:+.1f}¢",
        f"   Spot≈{c['spot']:,.0f}  ·  TWAP a superar {c['price_to_beat']:,.0f}",
        f"   Quedan {c['remaining_s']/60:.1f} min · hold hasta resolución Chainlink",
        "",
        "Checklist manual:",
        "  1) Abrir el link y verificar ask ≈ el de la señal",
        "  2) Si el ask subió >3¢ o el lado se invirtió → no entrar",
        "  3) Comprar al ask (taker) y mantener hasta el cierre del 15m",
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
