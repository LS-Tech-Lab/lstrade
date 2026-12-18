"""
NUEVO (17/12/2026, pedido del usuario): motor de señales para mercados de
cripto de Kalshi (BTC/ETH). Funciones PURAS -- sin red ni base de datos -- para
poder probarlas sin dependencias (ver test_kalshi.py).

Idea: todos los mercados soportados preguntan lo mismo, "¿el precio del activo
al vencer estará por encima / por debajo / entre umbrales?":
  - KXBTC15M / KXETH15M: "¿sube en los próximos 15 min?" (umbral = valor final
    de la ventana anterior, viene en floor_strike).
  - KXBTCD / KXETHD: escalera "above/below" por hora/día (un umbral por mercado).
  - (opcional) series de rango: strike_type "between" con floor y cap.
Se estima la probabilidad con un modelo lognormal (volatilidad realizada de
velas de 1 min), se la compara con el precio de venta de cada lado (SÍ y NO)
y se compra el lado con mayor valor esperado NETO de comisión, si supera un
mínimo.

AVISO HONESTO: estudios independientes (15-min BTC y escaleras diarias) muestran
que comprar el lado favorito al ask pierde dinero tras la comisión; el edge,
si existe, tiene que salir de esta calibración. Por eso el módulo arranca en
simulado y registra todo para medirla antes de arriesgar dinero.
"""
import math
from datetime import datetime, timezone

# Comisión del tomador de Kalshi: round_up(M * 0.07 * C * P * (1-P)) por orden.
# Acá se usa la versión SIN redondear por contrato (el redondeo al centavo es
# por orden completa, no por contrato) -- M viene de GET /series/{ticker}.
TAKER_FEE_RATE = 0.07

MODEL_VERSION = "kalshi-lognormal-v1"


def norm_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def kalshi_fee_per_contract(price, multiplier=1.0):
    """Comisión (en dólares) por contrato comprado a `price` (0-1)."""
    if price is None or price <= 0 or price >= 1:
        return 0.0
    return multiplier * TAKER_FEE_RATE * price * (1.0 - price)


def parse_dollars(value):
    """Kalshi devuelve precios como texto en dólares ("0.5600"). None si no hay."""
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _num(value):
    """Número o None (Kalshi puede mandar umbrales como número o como texto)."""
    try:
        return None if value is None or value == "" else float(value)
    except (TypeError, ValueError):
        return None


def parse_ts(value):
    """ISO-8601 (con Z) -> datetime UTC; None si no se puede."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def realized_sigma_per_min(closes, short_n=30, long_n=240):
    """Volatilidad por minuto (desvío de log-retornos de velas de 1 min).

    Mezcla ventana corta (reciente) y larga (estable) en varianza 50/50: la corta
    reacciona a un cambio de régimen, la larga evita subestimar tras un rato
    tranquilo. `closes` en orden ascendente por tiempo. None si hay pocos datos.
    """
    if not closes or len(closes) < 12:
        return None
    rets = [math.log(b / a) for a, b in zip(closes, closes[1:]) if a > 0 and b > 0]
    if len(rets) < 10:
        return None

    def var(xs):
        m = sum(xs) / len(xs)
        return sum((x - m) ** 2 for x in xs) / max(len(xs) - 1, 1)

    short = rets[-short_n:]
    long_ = rets[-long_n:]
    v = 0.5 * var(short) + 0.5 * var(long_)
    return math.sqrt(v) if v > 0 else None


def effective_tau_minutes(minutes_left):
    """Minutos efectivos de incertidumbre. Kalshi liquida con el PROMEDIO de los
    60 valores del índice en el último minuto (no con el último tick): la varianza
    de ese promedio equivale a restar 2/3 de minuto al horizonte."""
    return max(minutes_left - 2.0 / 3.0, 1.0 / 3.0)


def prob_yes(strike_type, floor_strike, cap_strike, spot, sigma_per_min, minutes_left, vol_mult=1.2):
    """P(el mercado liquida en SÍ) bajo un modelo lognormal de deriva cero.
    Devuelve None si el tipo de umbral no está soportado o faltan datos.
    """
    if spot is None or spot <= 0 or sigma_per_min is None or sigma_per_min <= 0:
        return None
    s_eff = sigma_per_min * vol_mult * math.sqrt(effective_tau_minutes(minutes_left))

    def p_above(k):
        if k is None or k <= 0:
            return None
        d = (math.log(spot / k) - 0.5 * s_eff * s_eff) / s_eff
        return norm_cdf(d)

    if strike_type in ("greater", "greater_or_equal"):
        p = p_above(floor_strike)
    elif strike_type in ("less", "less_or_equal"):
        pa = p_above(cap_strike)
        p = None if pa is None else 1.0 - pa
    elif strike_type == "between":
        lo, hi = p_above(floor_strike), p_above(cap_strike)
        p = None if lo is None or hi is None else max(lo - hi, 0.0)
    else:
        return None
    if p is None:
        return None
    return min(max(p, 0.01), 0.99)


def classify_market(series_ticker):
    """'up15m' para las ventanas de 15 min, 'ladder' para el resto."""
    return "up15m" if str(series_ticker).endswith("15M") else "ladder"


def asset_of(series_ticker):
    s = str(series_ticker).upper()
    if s.startswith("KXBTC"):
        return "BTC"
    if s.startswith("KXETH"):
        return "ETH"
    return None


def evaluate_market(market, series_ticker, spot, sigma_per_min, now, cfg, fee_multiplier=1.0):
    """Evalúa un mercado. Devuelve (candidato | None, motivo_de_descarte | None).

    `cfg` es un objeto con los parámetros KALSHI_* (ver config.py). El candidato es
    un dict listo para guardar en kalshi_signals.
    """
    kind = classify_market(series_ticker)
    status = market.get("status")
    if status not in ("active", "open"):
        return None, "status"
    close = parse_ts(market.get("close_time"))
    if close is None:
        return None, "sin_close_time"
    minutes_left = (close - now).total_seconds() / 60.0
    lo, hi = (cfg.KALSHI_UP15M_MIN_MINUTES, cfg.KALSHI_UP15M_MAX_MINUTES) if kind == "up15m" \
        else (cfg.KALSHI_LADDER_MIN_MINUTES, cfg.KALSHI_LADDER_MAX_MINUTES)
    if not (lo <= minutes_left <= hi):
        return None, "ventana_de_tiempo"

    floor_k, cap_k = _num(market.get("floor_strike")), _num(market.get("cap_strike"))
    p_yes_model = prob_yes(market.get("strike_type"), floor_k, cap_k, spot, sigma_per_min,
                           minutes_left, vol_mult=cfg.KALSHI_VOL_MULT)
    if p_yes_model is None:
        return None, "sin_probabilidad"  # p.ej. floor_strike ausente: nunca se adivina el umbral

    yes_bid = parse_dollars(market.get("yes_bid_dollars"))
    yes_ask = parse_dollars(market.get("yes_ask_dollars"))
    no_ask = parse_dollars(market.get("no_ask_dollars"))
    if yes_bid is None or yes_ask is None or no_ask is None or yes_ask <= 0 or no_ask <= 0:
        return None, "libro_incompleto"
    if (yes_ask - yes_bid) > cfg.KALSHI_MAX_SPREAD:
        return None, "spread"

    # Se encoge hacia el punto medio del mercado: el modelo es simple y el mercado
    # incorpora información que acá no se ve (flujo de órdenes, otros exchanges).
    mid = (yes_bid + yes_ask) / 2.0
    w = cfg.KALSHI_MODEL_WEIGHT
    p_yes = w * p_yes_model + (1.0 - w) * mid

    best = None
    for side, ask, p_side, size_key in (
        ("YES", yes_ask, p_yes, "yes_ask_size_fp"),
        ("NO", no_ask, 1.0 - p_yes, None),
    ):
        if not (cfg.KALSHI_MIN_PRICE <= ask <= cfg.KALSHI_MAX_PRICE):
            continue
        if size_key:
            size = parse_dollars(market.get(size_key))
            if size is not None and size < cfg.KALSHI_MIN_ASK_SIZE:
                continue
        fee = kalshi_fee_per_contract(ask, fee_multiplier)
        eff = ask + fee
        ev_net = p_side - eff
        if ev_net >= cfg.KALSHI_MIN_EV_NET and (best is None or ev_net > best["ev_net"]):
            best = {
                "ticker": market.get("ticker"),
                "event_ticker": market.get("event_ticker"),
                "series_ticker": series_ticker,
                "asset": asset_of(series_ticker),
                "market_kind": kind,
                "title": market.get("title") or market.get("yes_sub_title"),
                "strike_type": market.get("strike_type"),
                "floor_strike": floor_k,
                "cap_strike": cap_k,
                "direction": side,
                "my_prob": round(p_side, 4),
                "model_prob_yes": round(p_yes_model, 4),
                "market_price": round(ask, 4),
                "fee_per_contract": round(fee, 5),
                "eff_price": round(eff, 5),
                "ev_net": round(ev_net, 4),
                "spot": spot,
                "sigma_per_min": sigma_per_min,
                "minutes_left": round(minutes_left, 2),
                "close_time": close.isoformat(),
                "model_version": MODEL_VERSION,
            }
    if best is None:
        return None, "sin_edge"
    return best, None


def pick_best(candidates):
    """Mejor candidato por valor esperado neto (o None)."""
    return max(candidates, key=lambda c: c["ev_net"]) if candidates else None
