"""Ciclo y resolutor de la SOMBRA de BTC 15 min en Polymarket (sin señales ni dinero).

  /api/btc15m_cycle    cada ~2 min: lee el contrato en curso, el libro de ambos lados, la comisión del
                       mercado y el spot; guarda modelo vs mercado (máx. una fila cada BTC15M_MIN_GAP_S).
  /api/btc15m_resolve  cada ~5 min: pone el resultado oficial (y) a las filas de contratos terminados.

Con BTC15M_ENABLED=false el ciclo no hace nada. No hay código de órdenes ni de P&L: primero se mide
si el modelo le gana al precio del mercado (Brier por contrato), igual que se hizo con la sombra de Kalshi.
"""
import logging
import time
from datetime import datetime, timezone

from btc15m_engine import window_start, slug_for, parse_event, shadow_row
from kalshi_signal_engine import realized_sigma_per_min

log = logging.getLogger("btc15m_cycle")
SPOT_MAX_AGE_S = 180


def _now():
    return datetime.now(timezone.utc)


def _fetch_event(client, slug, timeout=8):
    try:
        resp = client.session.get(f"{client_gamma(client)}/events", params={"slug": slug}, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        return data[0] if isinstance(data, list) and data else None
    except Exception as e:
        log.info(f"Gamma {slug} falló: {e}")
        return None


def client_gamma(client):
    from polymarket_client import GAMMA_API
    return GAMMA_API


def run_btc15m_cycle(config, db, client, spot, now=None):
    if not getattr(config, "BTC15M_ENABLED", False):
        return {"status": "disabled"}
    now = now or _now()
    t = now.timestamp()
    t0 = window_start(t)
    elapsed = t - t0
    if not (getattr(config, "BTC15M_MIN_ELAPSED_S", 60) <= elapsed <= getattr(config, "BTC15M_MAX_ELAPSED_S", 840)):
        return {"status": "skip", "reason": f"fuera de la ventana útil ({elapsed:.0f}s)"}

    last = db.get_btc15m_last_shadow_ts(slug_for(t0))
    if last is not None and t - last < getattr(config, "BTC15M_MIN_GAP_S", 270):
        return {"status": "skip", "reason": "ya hay una fila reciente de este contrato"}

    closes = spot.get_closes_1m("BTC")
    if not closes or t - closes[-1][0] > SPOT_MAX_AGE_S:
        return {"status": "error", "detail": "spot BTC viejo o sin datos"}
    series = [c for _, c in closes]
    sigma = realized_sigma_per_min(series)
    if not sigma:
        return {"status": "error", "detail": "volatilidad no calculable"}

    ev = _fetch_event(client, slug_for(t0))
    contract = parse_event(ev, t0) if ev else None
    if not contract:
        return {"status": "error", "detail": "contrato no encontrado en Gamma"}
    if not contract.get("price_to_beat"):
        return {"status": "skip", "reason": "Polymarket aún no publica el precio a superar"}

    books = {"up": client.fetch_order_book_snapshot(contract["token_up"], timeout=6),
             "down": client.fetch_order_book_snapshot(contract["token_down"], timeout=6)}
    if not books["up"] and not books["down"]:
        return {"status": "error", "detail": "libro no disponible"}
    fee = client.fetch_market_fee_details(contract["condition_id"], timeout=6) if contract.get("condition_id") else None

    row = shadow_row(contract, t, series[-1], sigma, books, fee, config)
    db.insert_btc15m_shadow(row)
    return {"status": "ok", "slug": contract["slug"], "model_p_up": row["model_p_up"], "mid_up": row["mid_up"],
            "ev_up_net": row["ev_up_net"], "ev_down_net": row["ev_down_net"]}


def run_btc15m_resolve(config, db, client, now=None):
    if not getattr(config, "BTC15M_ENABLED", False):
        return {"status": "disabled"}
    now = now or _now()
    t = now.timestamp()
    resolved, pending, errors = 0, 0, 0
    for slug, t_end in db.get_btc15m_unresolved(before_ts=t - 20):
        ev = _fetch_event(client, slug)
        c = parse_event(ev, int(slug.rsplit("-", 1)[1])) if ev else None
        if c and c.get("winning_outcome"):
            db.resolve_btc15m_slug(slug, 1 if c["winning_outcome"] == "UP" else 0)
            resolved += 1
        elif t > t_end + 3600:
            db.resolve_btc15m_slug(slug, None, expired=True)   # sin resultado oficial tras 1 h: se descarta
            errors += 1
        else:
            pending += 1
    return {"status": "ok", "resolved": resolved, "pending": pending, "expired": errors}
