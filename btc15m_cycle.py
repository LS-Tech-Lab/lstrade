"""Ciclo y resolutor de la SOMBRA de BTC 15 min en Polymarket (solo lectura).

Único mercado soportado:
  Polymarket · Bitcoin Up or Down · 15 minutos
  Resolución: TWAP 60 s Chainlink BTC/USD al final >= TWAP al inicio (price_to_beat) → UP
  Fuente: https://data.chain.link/streams/btc-usd-twap-60s-streams

Endpoints:
  /api/btc15m_cycle    cada ~2 min: contrato en curso, libro, fee, spot → fila sombra
  /api/btc15m_resolve  cada ~5 min: resultado oficial UP/DOWN en filas vencidas

Con BTC15M_ENABLED=false no hace nada. No envía órdenes ni gestiona P&L: mide si el
modelo (Chainlink TWAP) le gana al precio del CLOB (Brier / EV neto).

Kalshi queda desactivado por defecto (KALSHI_ENABLED=false): este módulo no opera allí.
"""
import logging
from datetime import datetime, timezone

from btc15m_engine import (
    window_start, slug_for, parse_event, shadow_row, realized_sigma_per_min, MODEL_VERSION,
)

log = logging.getLogger("btc15m_cycle")
SPOT_MAX_AGE_S = 180


def _now():
    return datetime.now(timezone.utc)


def client_gamma(client):
    from polymarket_client import GAMMA_API
    return GAMMA_API


def _fetch_event(client, slug, timeout=8):
    try:
        resp = client.session.get(
            f"{client_gamma(client)}/events", params={"slug": slug}, timeout=timeout
        )
        resp.raise_for_status()
        data = resp.json()
        return data[0] if isinstance(data, list) and data else None
    except Exception as e:
        log.info(f"Gamma {slug} falló: {e}")
        return None


def run_btc15m_cycle(config, db, client, spot, now=None):
    """Una muestra sombra del contrato BTC Up/Down de 15 min en curso en Polymarket."""
    if not getattr(config, "BTC15M_ENABLED", False):
        return {"status": "disabled"}
    now = now or _now()
    t = now.timestamp()
    t0 = window_start(t)
    elapsed = t - t0
    if not (
        getattr(config, "BTC15M_MIN_ELAPSED_S", 60)
        <= elapsed
        <= getattr(config, "BTC15M_MAX_ELAPSED_S", 840)
    ):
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
        n = max(0, len(series) - 1)
        return {
            "status": "error",
            "detail": f"volatilidad no calculable ({n} retornos 1m; mínimo 10)",
        }

    ev = _fetch_event(client, slug_for(t0))
    contract = parse_event(ev, t0) if ev else None
    if not contract:
        return {"status": "error", "detail": "contrato btc-updown-15m no encontrado en Gamma"}
    if not contract.get("price_to_beat"):
        return {
            "status": "skip",
            "reason": "Polymarket aún no publica price_to_beat (TWAP Chainlink de inicio)",
        }

    books = {
        "up": client.fetch_order_book_snapshot(contract["token_up"], timeout=6),
        "down": client.fetch_order_book_snapshot(contract["token_down"], timeout=6),
    }
    if not books["up"] and not books["down"]:
        return {"status": "error", "detail": "libro CLOB no disponible"}
    fee = (
        client.fetch_market_fee_details(contract["condition_id"], timeout=6)
        if contract.get("condition_id")
        else None
    )

    row = shadow_row(contract, t, series[-1], sigma, books, fee, config)
    db.insert_btc15m_shadow(row)
    return {
        "status": "ok",
        "venue": "polymarket",
        "resolution": "chainlink_btc_usd_twap_60s",
        "slug": contract["slug"],
        "price_to_beat": contract["price_to_beat"],
        "model_p_up": row.get("model_p_up"),
        "blended_p_up": row.get("blended_p_up"),
        "mid_up": row.get("mid_up"),
        "ev_up_net": row.get("ev_up_net"),
        "ev_down_net": row.get("ev_down_net"),
        "model_version": MODEL_VERSION,
    }


def run_btc15m_resolve(config, db, client, now=None):
    """Marca UP/DOWN oficiales (outcomePrices) en filas de contratos ya cerrados."""
    if not getattr(config, "BTC15M_ENABLED", False):
        return {"status": "disabled"}
    now = now or _now()
    t = now.timestamp()
    resolved, pending, errors = 0, 0, 0
    for slug, t_end in db.get_btc15m_unresolved(before_ts=t - 20):
        ev = _fetch_event(client, slug)
        try:
            t0 = int(slug.rsplit("-", 1)[1])
        except (IndexError, ValueError):
            errors += 1
            continue
        c = parse_event(ev, t0) if ev else None
        if c and c.get("winning_outcome"):
            db.resolve_btc15m_slug(slug, 1 if c["winning_outcome"] == "UP" else 0)
            resolved += 1
        elif t > t_end + 3600:
            db.resolve_btc15m_slug(slug, None, expired=True)
            errors += 1
        else:
            pending += 1
    return {
        "status": "ok",
        "venue": "polymarket",
        "resolved": resolved,
        "pending": pending,
        "expired": errors,
    }
