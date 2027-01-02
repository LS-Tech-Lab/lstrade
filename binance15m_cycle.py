"""Fase 1 — paper/señales BTC Up/Down 15m en Binance Prediction.

- /api/binance15m_cycle   evalúa el mercado activo y abre señal paper (sin órdenes)
- /api/binance15m_resolve cierra por precio BTCUSDT de Binance, inicio vs fin (aproximación)
- /api/binance15m_status  diagnóstico

Requisitos: BINANCE_API_KEY + BINANCE_API_SECRET + BN15M_ENABLED=true
Resolución paper: BTCUSDT al t_end vs price_to_beat (metadata o BTCUSDT al t_start).
Empate exacto → VOID (0 PnL), alineado a la regla 50-50 de Binance a nivel paper simple.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timezone

from binance_prediction_client import (
    BinancePredictionClient,
    best_ask_from_book,
    best_bid_from_book,
    extract_up_down_tokens,
    pick_active_btc_15m,
)
from btc15m_engine import (
    MODEL_VERSION as POLY_MODEL_VERSION,
    blend_p_up,
    mid_of,
    p_up,
    realized_sigma_per_min,
    window_start,
)

log = logging.getLogger("binance15m_cycle")
MODULE = "binance15m"
MODEL_VERSION = "bn15m-paper-v1"
SPOT_MAX_AGE_S = 300
WINDOW_SEC = 900


def _now():
    return datetime.now(timezone.utc)


def _bump_skip(db, reason):
    if db is None or not reason:
        return
    try:
        import json as _json
        raw = db.get_state("bn15m_skip_tally") or "{}"
        data = _json.loads(raw) if isinstance(raw, str) else (raw or {})
        if not isinstance(data, dict):
            data = {}
        data[reason] = int(data.get(reason) or 0) + 1
        data["_updated"] = _now().isoformat()
        db.set_state("bn15m_skip_tally", _json.dumps(data))
    except Exception as e:
        log.debug("skip tally: %s", e)


# data-api.binance.vision es el host público de datos; api.binance.com bloquea algunas regiones.
KLINE_HOSTS = ("https://data-api.binance.vision", "https://api.binance.com")


def _fetch_klines(session=None, **params):
    """Velas 1m BTCUSDT de Binance (públicas, sin key) o None."""
    import requests
    for host in KLINE_HOSTS:
        try:
            r = (session or requests).get(
                f"{host}/api/v3/klines",
                params={"symbol": "BTCUSDT", "interval": "1m", **params}, timeout=6,
            )
            r.raise_for_status()
            rows = r.json()
            if rows:
                return rows
        except Exception as e:
            log.warning("klines %s: %s", host, e)
    return None


def _fetch_btcusdt_price_at(session, ts_sec: float) -> float | None:
    """Precio al instante ts_sec: apertura de la vela 1m que empieza ahí. Sin vela exacta, None."""
    minute_ms = int(ts_sec // 60 * 60) * 1000
    rows = _fetch_klines(session, startTime=minute_ms, limit=1)
    if not rows or int(rows[0][0]) != minute_ms:
        return None
    return float(rows[0][1])


class BinanceSpotFeed:
    """Mismo formato que SpotFeed, pero con el precio de Binance (el mismo con el que se resuelve)."""
    last_source = "binance"

    def __init__(self, session=None):
        self.session = session

    def get_closes_1m(self, asset, n=300):
        rows = _fetch_klines(self.session, limit=n) if asset == "BTC" else None
        return [(int(r[0]) // 1000, float(r[4])) for r in rows] if rows else None


def evaluate_binance_entry(contract, now_ts, spot, sigma_min, books, cfg):
    """Misma lógica de EV que Polymarket 15m, adaptada a books Binance.

    contract: slug, t_start, t_end, price_to_beat, token_up, token_down
    books: {"up": {best_bid, best_ask}, "down": {...}}
    """
    if not contract or not contract.get("price_to_beat"):
        return None, "sin_price_to_beat"
    if not sigma_min or sigma_min <= 0:
        return None, "sin_volatilidad"
    remaining = contract["t_end"] - now_ts
    elapsed = now_ts - contract["t_start"]
    min_left = float(getattr(cfg, "BN15M_MIN_LEFT_S", 180))
    max_left = float(getattr(cfg, "BN15M_MAX_LEFT_S", 720))
    if remaining < min_left or remaining > max_left:
        return None, "ventana_de_tiempo"
    if elapsed < float(getattr(cfg, "BN15M_MIN_ELAPSED_S", 60)):
        return None, "muy_temprano"

    sigma_s = sigma_min / math.sqrt(60.0)
    vol_mult = float(getattr(cfg, "BN15M_VOL_MULT", getattr(cfg, "BTC15M_VOL_MULT", 1.3)))
    p_model = p_up(
        spot,
        contract["price_to_beat"],
        sigma_s,
        remaining,
        vol_mult,
        float(getattr(cfg, "BN15M_P_FLOOR", 0.02)),
        float(getattr(cfg, "BN15M_P_CEIL", 0.98)),
    )
    if p_model is None:
        return None, "sin_probabilidad"

    up_book = (books or {}).get("up") or {}
    dn_book = (books or {}).get("down") or {}
    mid_u = mid_of(up_book.get("best_bid"), up_book.get("best_ask"))
    p_blended = blend_p_up(p_model, mid_u, float(getattr(cfg, "BN15M_MODEL_WEIGHT", 0.6)))

    min_price = float(getattr(cfg, "BN15M_MIN_PRICE", 0.15))
    max_price = float(getattr(cfg, "BN15M_MAX_PRICE", 0.85))
    max_spread = float(getattr(cfg, "BN15M_MAX_SPREAD", 0.06))
    min_ev = float(getattr(cfg, "BN15M_MIN_EV_NET", 0.03))
    min_prob = float(getattr(cfg, "BN15M_MIN_PROB", 0.48))
    fee_rate = float(getattr(cfg, "BN15M_FEE_RATE", 0.0))  # paper: fee lineal simple

    best = None
    for side, p_side, book, token in (
        ("UP", p_blended, up_book, contract.get("token_up")),
        ("DOWN", 1.0 - p_blended if p_blended is not None else None, dn_book, contract.get("token_down")),
    ):
        if p_side is None:
            continue
        ask = book.get("best_ask")
        bid = book.get("best_bid")
        if ask is None or not (min_price <= ask <= max_price):
            continue
        if bid is not None and (ask - bid) > max_spread:
            continue
        fee = fee_rate * ask * (1.0 - ask) if fee_rate else 0.0
        eff = ask + fee
        ev = p_side - eff
        if ev < min_ev:
            continue
        if p_side < min_prob:
            continue
        if getattr(cfg, "BN15M_REQUIRE_SPOT_AGREE", True):
            K = contract["price_to_beat"]
            if side == "UP" and spot < K:
                continue
            if side == "DOWN" and spot >= K:
                continue
        if best is None or ev > best["ev_net"]:
            tier = "C"
            if ev >= 0.10 and p_side >= 0.65:
                tier = "A"
            elif ev >= min_ev + 0.02 and p_side >= min_prob + 0.04:
                tier = "B"
            best = {
                "slug": contract["slug"],
                "market_topic_id": contract.get("market_topic_id"),
                "token_id": token,
                "side": side,
                "my_prob": round(p_side, 4),
                "model_p_up": round(p_model, 4),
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
                "model_version": MODEL_VERSION,
                "confidence_tier": tier,
                "venue": "binance",
            }
    if best is None:
        return None, "sin_edge"
    return best, None


def _build_contract_from_topic(topic, detail, up, down, now_ts, session=None):
    topic_id = topic.get("marketTopicId") or topic.get("id")
    slug = topic.get("slug") or f"bn-btc-15m-{topic_id}"
    # Tiempos
    end = topic.get("endDate") or topic.get("endTime") or (detail or {}).get("endDate")
    start = topic.get("startDate") or topic.get("startTime") or (detail or {}).get("startDate")
    try:
        end_s = int(end)
        if end_s > 10_000_000_000:
            end_s //= 1000
    except (TypeError, ValueError):
        end_s = int(window_start(now_ts) + WINDOW_SEC)
    try:
        start_s = int(start)
        if start_s > 10_000_000_000:
            start_s //= 1000
    except (TypeError, ValueError):
        start_s = end_s - WINDOW_SEC

    # price_to_beat: metadata; si no, precio de Binance al INICIO de la ventana. Nunca el actual.
    ptb = None
    for src in (detail, topic):
        if not isinstance(src, dict):
            continue
        for k in ("priceToBeat", "price_to_beat", "openPrice", "strikePrice", "targetPrice"):
            if src.get(k) not in (None, ""):
                try:
                    ptb = float(src[k])
                    break
                except (TypeError, ValueError):
                    pass
        if ptb:
            break
    if not ptb and start_s <= now_ts:
        ptb = _fetch_btcusdt_price_at(session, start_s)

    return {
        "slug": str(slug),
        "market_topic_id": topic_id,
        "token_up": (up or {}).get("token_id"),
        "token_down": (down or {}).get("token_id"),
        "t_start": start_s,
        "t_end": end_s,
        "price_to_beat": ptb,
        "venue": "binance",
    }


def run_binance15m_cycle(config, db, spot, notifier=None, client=None, now=None):
    if not getattr(config, "BN15M_ENABLED", False):
        return {"status": "disabled"}
    now = now or _now()
    t = now.timestamp()
    client = client or BinancePredictionClient(config)
    if not client.configured:
        return {
            "status": "error",
            "detail": "Faltan BINANCE_API_KEY / BINANCE_API_SECRET (requeridos para market list)",
            "diagnostics": client.diagnostics(),
        }
    try:
        client.sync_time()
    except Exception:
        pass

    open_sigs = []
    try:
        open_sigs = db.get_open_bn15m_signals() if db is not None else []
    except Exception as e:
        log.warning("get_open_bn15m_signals: %s", e)
        open_sigs = []

    max_open = int(getattr(config, "BN15M_MAX_OPEN", 3))
    if len(open_sigs) >= max_open:
        _bump_skip(db, "max_open")
        return {"status": "ok", "new_signals": 0, "reason": "max_open", "open": len(open_sigs)}

    closes = spot.get_closes_1m("BTC") if spot is not None else None
    if not closes or t - closes[-1][0] > SPOT_MAX_AGE_S:
        _bump_skip(db, "spot_stale")
        return {"status": "error", "detail": "spot BTC viejo o sin datos", "spot_source": getattr(spot, "last_source", None)}
    series = [c for _, c in closes]
    sigma = realized_sigma_per_min(series)
    if not sigma:
        return {"status": "error", "detail": "volatilidad no calculable"}
    spot_px = series[-1]

    # Descubrir mercado BTC 15m
    topics = []
    errors = []
    for q in ("BTC 15m", "BTC up or down 15", "BTCUSDT 15"):
        try:
            found = client.search_markets(q, limit=30) or []
            if found:
                topics = found
                break
        except Exception as e:
            errors.append(f"search[{q}]: {e}")
            log.warning("search %s: %s", q, e)
    if not topics:
        try:
            topics = client.list_markets(limit=50) or []
        except Exception as e:
            errors.append(f"list: {e}")
            log.warning("list markets: %s", e)
            return {
                "status": "error",
                "detail": f"Binance market list/search falló: {errors[-1] if errors else e}",
                "attempts": errors[-3:],
                "diagnostics": client.diagnostics(),
                "hint": (
                    "Si code=-1022: BINANCE_API_SECRET debe ser el secret HMAC de esa misma API key "
                    "(sin comillas). Key tipo Ed25519/RSA no sirve con este cliente. "
                    "Creá una key Enable Reading; para probar, sin restricción de IP."
                ),
            }

    topic = pick_active_btc_15m(topics, int(t * 1000))
    if not topic:
        _bump_skip(db, "sin_mercado_15m")
        return {
            "status": "ok",
            "new_signals": 0,
            "reason": "sin_mercado_15m",
            "topics_seen": len(topics),
        }

    topic_id = topic.get("marketTopicId") or topic.get("id")
    slug = str(topic.get("slug") or f"bn-btc-15m-{topic_id}")
    if any(s.get("slug") == slug for s in open_sigs):
        _bump_skip(db, "ya_hay_señal_en_este_contrato")
        return {"status": "ok", "new_signals": 0, "reason": "ya_hay_señal_en_este_contrato", "slug": slug}

    detail = {}
    try:
        if topic_id is not None:
            detail = client.market_detail(topic_id) or {}
    except Exception as e:
        log.warning("market_detail %s: %s", topic_id, e)

    up, down = extract_up_down_tokens(detail if detail else topic)
    contract = _build_contract_from_topic(topic, detail, up, down, t, getattr(spot, "session", None))

    books = {"up": {}, "down": {}}
    for side, outcome in (("up", up), ("down", down)):
        token = (outcome or {}).get("token_id")
        ask = bid = (outcome or {}).get("chance")
        if token:
            try:
                book = client.order_book(token)
                ask = best_ask_from_book(book) or client.last_trade_price(token) or ask
                bid = best_bid_from_book(book) or bid
            except Exception as e:
                log.debug("order_book %s: %s", token, e)
        books[side] = {"best_ask": ask, "best_bid": bid}

    cand, why = evaluate_binance_entry(contract, t, spot_px, sigma, books, config)
    if not cand:
        _bump_skip(db, why or "sin_edge")
        return {
            "status": "ok",
            "new_signals": 0,
            "reason": why or "sin_edge",
            "slug": slug,
            "spot": spot_px,
            "model_version": MODEL_VERSION,
        }

    close_iso = datetime.fromtimestamp(cand["t_end"], tz=timezone.utc).isoformat()
    row = {
        "slug": cand["slug"],
        "market_topic_id": str(cand.get("market_topic_id") or ""),
        "token_id": cand.get("token_id"),
        "side": cand["side"],
        "my_prob": cand["my_prob"],
        "model_p_up": cand.get("model_p_up"),
        "market_price": cand["market_price"],
        "fee_per_share": cand.get("fee_per_share"),
        "eff_price": cand["eff_price"],
        "ev_net": cand["ev_net"],
        "spot": cand["spot"],
        "price_to_beat": cand["price_to_beat"],
        "sigma_min": cand["sigma_min"],
        "remaining_s": cand["remaining_s"],
        "t_start": cand["t_start"],
        "t_end": cand["t_end"],
        "close_time": close_iso,
        "model_version": MODEL_VERSION,
        "confidence_tier": cand.get("confidence_tier"),
        "stake_dollars": float(getattr(config, "BN15M_STAKE_USD", 1.0)),
        "venue": "binance",
        "is_paper": 1,
    }
    saved = None
    try:
        saved = db.insert_bn15m_signal(row) if db is not None else row
    except Exception as e:
        log.warning("insert_bn15m_signal: %s", e)
        return {"status": "error", "detail": f"insert falló: {e}", "slug": slug}

    if not saved:
        return {"status": "ok", "new_signals": 0, "reason": "duplicado_o_no_insertado", "slug": slug}

    if notifier is not None and getattr(notifier, "enabled", False) and getattr(config, "BN15M_NOTIFY", True):
        try:
            msg = (
                f"📄 PAPER · Binance BTC 15m\n"
                f"Side: {cand['side']}  ·  Tier {cand.get('confidence_tier')}\n"
                f"Ask≈{cand['market_price']:.3f}  EV≈{cand['ev_net']:.3f}\n"
                f"p_model UP={cand.get('model_p_up'):.3f}  my_p={cand['my_prob']:.3f}\n"
                f"Spot≈{cand['spot']:,.0f}  batir {cand['price_to_beat']:,.0f}\n"
                f"Stake ${getattr(config, 'BN15M_STAKE_USD', 1.0):.2f}  ·  {slug}\n"
                f"model={MODEL_VERSION}"
            )
            notifier.send_message(msg)
        except Exception as e:
            log.debug("notify: %s", e)

    return {
        "status": "ok",
        "new_signals": 1,
        "slug": slug,
        "side": cand["side"],
        "ev_net": cand["ev_net"],
        "market_price": cand["market_price"],
        "stake_usd": getattr(config, "BN15M_STAKE_USD", 1.0),
        "model_version": MODEL_VERSION,
    }


def run_binance15m_resolve(config, db, notifier=None, now=None):
    if not getattr(config, "BN15M_ENABLED", False):
        return {"status": "disabled"}
    now = now or _now()
    t = now.timestamp()
    try:
        open_sigs = db.get_open_bn15m_signals()
    except Exception as e:
        return {"status": "error", "detail": str(e)}

    resolved, still, errors = [], 0, 0
    import requests
    sess = requests.Session()

    for sig in open_sigs:
        t_end = float(sig.get("t_end") or 0)
        if t < t_end + 20:
            still += 1
            continue
        ptb = sig.get("price_to_beat")
        if ptb is None:
            ptb = sig.get("spot")
        final = _fetch_btcusdt_price_at(sess, t_end)
        if final is None or ptb is None:
            errors += 1
            continue
        ptb = float(ptb)
        final = float(final)
        # Binance: igual → 50-50; paper simple = VOID
        if abs(final - ptb) < 1e-8:
            outcome = "VOID"
            pnl = 0.0
        else:
            went_up = final > ptb
            side = (sig.get("side") or "").upper()
            win = (side == "UP" and went_up) or (side == "DOWN" and not went_up)
            outcome = "WIN" if win else "LOSS"
            stake = float(sig.get("stake_dollars") or getattr(config, "BN15M_STAKE_USD", 1.0))
            px = float(sig.get("eff_price") or sig.get("market_price") or 0.5)
            # PnL paper: si gana, (1-px)/px * stake; si pierde, -stake
            if win and px > 0:
                pnl = stake * ((1.0 - px) / px)
            else:
                pnl = -stake
        try:
            db.resolve_bn15m_signal(sig["id"], outcome, pnl_dollars=pnl, final_price=final)
            resolved.append({"id": sig["id"], "slug": sig.get("slug"), "outcome": outcome, "pnl": pnl})
            if notifier is not None and getattr(notifier, "enabled", False) and getattr(config, "BN15M_NOTIFY", True):
                try:
                    notifier.send_message(
                        f"Binance 15m paper {outcome}: {sig.get('side')} {sig.get('slug')}\n"
                        f"ptb={ptb:.2f} final={final:.2f} pnl={pnl:+.3f}"
                    )
                except Exception:
                    pass
        except Exception as e:
            log.warning("resolve bn15m %s: %s", sig.get("id"), e)
            errors += 1

    return {
        "status": "ok",
        "resolved": len(resolved),
        "still_open": still,
        "errors": errors,
        "details": resolved[:10],
    }


def run_binance15m_status(config, db, spot, client=None, now=None):
    now = now or _now()
    t = now.timestamp()
    client = client or BinancePredictionClient(config)
    base = {
        "status": "ok",
        "enabled": bool(getattr(config, "BN15M_ENABLED", False)),
        "configured": client.configured,
        "model_version": MODEL_VERSION,
        "poly_model_ref": POLY_MODEL_VERSION,
        "venue": "binance",
    }
    if not base["enabled"]:
        base["status"] = "disabled"
        return base
    if not client.configured:
        base["status"] = "error"
        base["detail"] = "Faltan BINANCE_API_KEY / BINANCE_API_SECRET"
        return base
    closes = spot.get_closes_1m("BTC") if spot else None
    if not closes:
        base["status"] = "error"
        base["skip_reason"] = "spot_stale"
        return base
    base["spot"] = closes[-1][1]
    base["spot_source"] = getattr(spot, "last_source", None)
    try:
        topics = []
        for q in ("BTC 15m", "BTC up or down 15"):
            try:
                topics = client.search_markets(q, limit=20) or []
                if topics:
                    break
            except Exception as e:
                base.setdefault("search_errors", []).append(str(e)[:160])
        if not topics:
            topics = client.list_markets(limit=40) or []
        topic = pick_active_btc_15m(topics, int(t * 1000))
        base["topics_seen"] = len(topics)
        if not topic:
            base["skip_reason"] = "sin_mercado_15m"
            # Muestra 3 títulos para afinar la heurística si hace falta
            base["sample_titles"] = [
                (t.get("title") or t.get("slug") or "")[:80] for t in (topics or [])[:5]
            ]
            return base
        base["slug"] = topic.get("slug")
        base["market_topic_id"] = topic.get("marketTopicId") or topic.get("id")
        base["title"] = topic.get("title") or topic.get("question")
    except Exception as e:
        base["status"] = "error"
        base["detail"] = str(e)[:300]
    return base
