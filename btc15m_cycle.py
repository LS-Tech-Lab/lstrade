"""Ciclo y resolutor de PAPER TRADING: Polymarket BTC Up/Down 15 min.

  /api/btc15m_cycle    abre a lo sumo 1 señal por contrato si hay EV neto ≥ umbral
  /api/btc15m_resolve  marca win/loss con el outcome oficial y aplica P&L al equity

Módulo de equity: `btc15m` (arranque $10, stake piso $1).
Resolución: Chainlink BTC/USD TWAP 60s (reglas Polymarket).
Kalshi no se usa.
"""
import logging
import random
import time
from datetime import datetime, timezone

from btc15m_engine import (
    MODEL_VERSION, window_start, slug_for, parse_event, evaluate_entry,
    diagnose_market, realized_sigma_per_min, build_signal_message, build_result_message,
)

from resolution_health import check_resolution_health

log = logging.getLogger("btc15m_cycle")
MODULE = "btc15m"
# Antes 180s: en Vercel a veces la última vela de Coinbase/Kraken llega con
# 2–3 min de retraso y el ciclo enteraba en "spot BTC viejo" aunque el feed
# respondía. 300s sigue siendo fresco para un mercado de 15 min.
SPOT_MAX_AGE_S = 300


def _bump_skip(db, reason):
    """Acumula motivos de no-entrada en bot_state (histograma del panel)."""
    if db is None or not reason:
        return
    try:
        raw = db.get_state("btc15m_skip_tally") or "{}"
        import json as _json
        data = _json.loads(raw) if isinstance(raw, str) else (raw or {})
        if not isinstance(data, dict):
            data = {}
        data[reason] = int(data.get(reason) or 0) + 1
        data["_updated"] = _now().isoformat()
        db.set_state("btc15m_skip_tally", _json.dumps(data))
    except Exception as e:
        log.debug(f"skip tally: {e}")


def _log_shadow(db, contract, spot_px, sigma, books, fee, diag, config):
    """Registro métrico (no opera) para calibración / Brier sombra."""
    if db is None or not contract:
        return
    try:
        up = (books or {}).get("up") or {}
        dn = (books or {}).get("down") or {}
        row = {
            "slug": contract.get("slug"),
            "condition_id": contract.get("condition_id"),
            "t_start": contract.get("t_start"),
            "t_end": contract.get("t_end"),
            "elapsed_s": diag.get("elapsed_s"),
            "price_to_beat": contract.get("price_to_beat"),
            "ptb_source": contract.get("ptb_source"),
            "spot": spot_px,
            "sigma_min": sigma,
            "vol_mult": getattr(config, "BTC15M_VOL_MULT", 1.3),
            "model_p_up": diag.get("model_p_up"),
            "bid_up": up.get("best_bid"),
            "ask_up": up.get("best_ask"),
            "bid_down": dn.get("best_bid"),
            "ask_down": dn.get("best_ask"),
            "mid_up": diag.get("mid_up"),
            "fee_rate": (fee or {}).get("rate"),
            "fee_exponent": (fee or {}).get("exponent"),
            "ev_up_net": (diag.get("up") or {}).get("ev_net"),
            "ev_down_net": (diag.get("down") or {}).get("ev_net"),
        }
        db.insert_btc15m_shadow(row)
    except Exception as e:
        log.warning(f"shadow log: {e}")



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


def run_btc15m_cycle(config, db, client, spot, notifier=None, now=None):
    if not getattr(config, "BTC15M_ENABLED", False):
        return {"status": "disabled"}
    now = now or _now()
    t = now.timestamp()
    t0 = window_start(t)
    slug = slug_for(t0)

    open_sigs = db.get_open_btc15m_signals()
    max_open = int(getattr(config, "BTC15M_MAX_OPEN", 3))
    if len(open_sigs) >= max_open:
        _bump_skip(db, "max_open")
        return {"status": "ok", "new_signals": 0, "reason": "max_open", "open": len(open_sigs)}

    # Una sola posición por contrato (slug)
    if any(s.get("slug") == slug for s in open_sigs):
        _bump_skip(db, "ya_hay_señal_en_este_contrato")
        return {"status": "ok", "new_signals": 0, "reason": "ya_hay_señal_en_este_contrato", "slug": slug}

    closes = spot.get_closes_1m("BTC")
    src = getattr(spot, "last_source", None)
    if not closes:
        _bump_skip(db, "spot_stale")
        return {
            "status": "error",
            "detail": "spot BTC sin datos (Coinbase/Kraken/OKX/Bitstamp/Bybit/Binance.US fallaron)",
            "spot_source": src,
        }
    age = t - closes[-1][0]
    if age > SPOT_MAX_AGE_S:
        _bump_skip(db, "spot_stale")
        return {
            "status": "error",
            "detail": f"spot BTC viejo ({int(age)}s > {SPOT_MAX_AGE_S}s)",
            "spot_source": src,
            "last_ts": closes[-1][0],
        }
    series = [c for _, c in closes]
    sigma = realized_sigma_per_min(series)
    if not sigma:
        return {"status": "error", "detail": "volatilidad no calculable (mín. 10 retornos 1m)", "spot_source": src}

    ev = _fetch_event(client, slug)
    contract = parse_event(ev, t0) if ev else None
    if not contract:
        return {"status": "error", "detail": "contrato no encontrado en Gamma"}
    if not contract.get("price_to_beat"):
        _bump_skip(db, "sin_price_to_beat")
        return {"status": "skip", "reason": "sin price_to_beat (TWAP inicio aún no publicado)"}

    books = {
        "up": client.fetch_order_book_snapshot(contract["token_up"], timeout=6),
        "down": client.fetch_order_book_snapshot(contract["token_down"], timeout=6),
    }
    fee = (
        client.fetch_market_fee_details(contract["condition_id"], timeout=6)
        if contract.get("condition_id") else None
    )

    cand, why = evaluate_entry(contract, t, series[-1], sigma, books, fee, config)
    # Sombra métrica + histograma de skips (no bloquea el cycle)
    try:
        from btc15m_engine import diagnose_market
        diag = diagnose_market(contract, t, series[-1], sigma, books, fee, config)
        _log_shadow(db, contract, series[-1], sigma, books, fee, diag, config)
    except Exception as e:
        log.warning(f"diagnose/shadow: {e}")
    if cand is None:
        _bump_skip(db, why or "sin_edge")
        return {
            "status": "ok",
            "new_signals": 0,
            "reason": why,
            "slug": slug,
            "model_version": MODEL_VERSION,
        }

    # Confirmación: el edge debe sostenerse BTC15M_CONFIRM_S (modo manual).
    confirm_s = float(getattr(config, "BTC15M_CONFIRM_S", 0) or 0)
    if getattr(config, "BTC15M_MANUAL_MODE", False) and confirm_s > 0 and db is not None:
        import json as _json
        key = f"btc15m_confirm:{slug}:{cand['side']}"
        try:
            raw = db.get_state(key)
            prev = _json.loads(raw) if isinstance(raw, str) and raw else None
        except Exception:
            prev = None
        now_ts = t
        if not prev or prev.get("side") != cand["side"] or abs(float(prev.get("ev_net", 0)) - float(cand["ev_net"])) > 0.08:
            db.set_state(key, _json.dumps({"side": cand["side"], "ev_net": cand["ev_net"], "since": now_ts, "my_prob": cand["my_prob"]}))
            _bump_skip(db, "confirmando")
            return {
                "status": "ok",
                "new_signals": 0,
                "reason": "confirmando",
                "slug": slug,
                "side": cand["side"],
                "ev_net": cand["ev_net"],
                "confirm_left_s": confirm_s,
                "confidence_tier": cand.get("confidence_tier"),
                "model_version": MODEL_VERSION,
            }
        elapsed_conf = now_ts - float(prev.get("since") or now_ts)
        if elapsed_conf < confirm_s:
            _bump_skip(db, "confirmando")
            return {
                "status": "ok",
                "new_signals": 0,
                "reason": "confirmando",
                "slug": slug,
                "side": cand["side"],
                "ev_net": cand["ev_net"],
                "confirm_left_s": round(confirm_s - elapsed_conf, 1),
                "confidence_tier": cand.get("confidence_tier"),
                "model_version": MODEL_VERSION,
            }
        # confirmado: limpiar clave
        try:
            db.set_state(key, "")
        except Exception:
            pass

    close_iso = datetime.fromtimestamp(cand["t_end"], tz=timezone.utc).isoformat()
    row = {
        "slug": cand["slug"],
        "condition_id": cand.get("condition_id"),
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
    }
    saved = db.insert_btc15m_signal(row)
    if not saved:
        return {"status": "ok", "new_signals": 0, "reason": "duplicado_o_no_insertado", "slug": slug}

    if notifier is not None and getattr(notifier, "enabled", False) and getattr(config, "BTC15M_NOTIFY", True):
        try:
            notifier.send_message(build_signal_message(cand, config))
        except Exception as e:
            log.warning(f"btc15m: aviso Telegram falló: {e}")

    return {
        "status": "ok",
        "venue": "polymarket",
        "new_signals": 1,
        "side": cand["side"],
        "ev_net": cand["ev_net"],
        "slug": slug,
        "stake_usd": getattr(config, "BTC15M_STAKE_USD", 1.0),
        "model_version": MODEL_VERSION,
    }



def run_btc15m_status(config, db, client, spot, now=None):
    """Evaluación en vivo del contrato BTC 15m actual (sin abrir señal).

    Usado por el panel tradels (tarjeta de señal actual) y por /api/btc15m_status.
    """
    now = now or _now()
    t = now.timestamp()
    t0 = window_start(t)
    slug = slug_for(t0)
    open_sigs = []
    try:
        open_sigs = db.get_open_btc15m_signals() if db is not None else []
    except Exception as e:
        log.warning(f"btc15m status open_sigs: {e}")

    base = {
        "status": "ok",
        "venue": "polymarket",
        "mode": "paper",
        "enabled": bool(getattr(config, "BTC15M_ENABLED", False)),
        "slug": slug,
        "ts": now.isoformat(),
        "window_start": int(t0),
        "window_end": int(t0) + 900,
        "open_count": len(open_sigs),
        "max_open": int(getattr(config, "BTC15M_MAX_OPEN", 3)),
        "stake_usd": float(getattr(config, "BTC15M_STAKE_USD", 1.0)),
        "starting_equity": float(getattr(config, "BTC15M_STARTING_EQUITY", 10.0)),
        "has_open_on_slug": any(s.get("slug") == slug for s in open_sigs),
        "open_on_slug": next((s for s in open_sigs if s.get("slug") == slug), None),
        "model_version": MODEL_VERSION,
    }
    if not base["enabled"]:
        base["status"] = "disabled"
        base["skip_reason"] = "disabled"
        return base

    closes = spot.get_closes_1m("BTC") if spot is not None else None
    base["spot_source"] = getattr(spot, "last_source", None) if spot is not None else None
    if not closes or t - closes[-1][0] > SPOT_MAX_AGE_S:
        base["status"] = "error"
        age = (t - closes[-1][0]) if closes else None
        base["detail"] = (
            f"spot BTC viejo ({int(age)}s)" if age is not None
            else "spot BTC sin datos (todas las fuentes fallaron)"
        )
        base["skip_reason"] = "spot_stale"
        if age is not None:
            base["spot_age_s"] = round(age, 1)
        return base
    series = [c for _, c in closes]
    sigma = realized_sigma_per_min(series)
    if not sigma:
        base["status"] = "error"
        base["detail"] = "volatilidad no calculable"
        base["skip_reason"] = "sin_volatilidad"
        return base

    ev = _fetch_event(client, slug)
    contract = parse_event(ev, t0) if ev else None
    if not contract:
        base["status"] = "ok"
        base["skip_reason"] = "contrato_no_encontrado"
        base["detail"] = "contrato no encontrado en Gamma"
        return base

    books = {
        "up": client.fetch_order_book_snapshot(contract["token_up"], timeout=6),
        "down": client.fetch_order_book_snapshot(contract["token_down"], timeout=6),
    }
    fee = (
        client.fetch_market_fee_details(contract["condition_id"], timeout=6)
        if contract.get("condition_id") else None
    )
    diag = diagnose_market(contract, t, series[-1], sigma, books, fee, config)
    base.update(diag)
    # Gates de capacidad (además del edge)
    if base.get("has_open_on_slug"):
        base["would_trade"] = False
        base["skip_reason"] = "ya_hay_señal_en_este_contrato"
    elif base["open_count"] >= base["max_open"]:
        base["would_trade"] = False
        base["skip_reason"] = "max_open"
    base["polymarket_url"] = f"https://polymarket.com/event/{slug}"
    # Sparkline: últimos cierres 1m (máx 30)
    try:
        base["spot_series"] = [{"ts": int(ts), "px": float(px)} for ts, px in closes[-30:]]
    except Exception:
        base["spot_series"] = []
    try:
        import json as _json
        raw = db.get_state("btc15m_skip_tally") if db is not None else None
        base["skip_tally"] = _json.loads(raw) if isinstance(raw, str) and raw else (raw if isinstance(raw, dict) else {})
    except Exception:
        base["skip_tally"] = {}
    if base.get("has_open_on_slug"):
        base["gate_label"] = "abierta"
    elif base.get("would_trade"):
        base["gate_label"] = "edge"
    elif not base.get("gate_label"):
        base["gate_label"] = base.get("skip_reason") or "evaluando"
    return base


def _resolve_shadow(db, client, now_ts, newest=5, backlog=10, budget_s=6.0):
    """Anota el resultado oficial en btc15m_shadow. Nunca borra filas.

    Procesa los contratos más recientes y una muestra al azar del atraso, para que
    contratos sin resultado no bloqueen la cola.
    """
    pending = db.get_btc15m_unresolved(now_ts - 60)
    if not pending:
        return 0
    pending = pending[::-1]  # más recientes primero
    rest = pending[newest:]
    batch = pending[:newest] + random.sample(rest, min(backlog, len(rest)))
    done, start = 0, time.monotonic()
    for slug, _t_end in batch:
        if time.monotonic() - start > budget_s:
            break
        try:
            t0 = int(slug.rsplit("-", 1)[1])
            ev = _fetch_event(client, slug, timeout=4)
            c = parse_event(ev, t0) if ev else None
            side = c.get("winning_outcome") if c else None
            if side in ("UP", "DOWN"):
                db.resolve_btc15m_slug(slug, 1 if side == "UP" else 0)
                done += 1
        except Exception as e:
            log.warning(f"shadow resolve {slug}: {e}")
    return done


def run_btc15m_resolve(config, db, client, notifier=None, now=None):
    if not getattr(config, "BTC15M_ENABLED", False):
        return {"status": "disabled"}
    from risk_manager import module_drawdown_mult

    now = now or _now()
    t = now.timestamp()
    open_sigs = db.get_open_btc15m_signals()
    resolved, still_open, errors = [], 0, 0

    for sig in open_sigs:
        t_end = sig.get("t_end") or 0
        if t < float(t_end) + 15:  # margen post-cierre para que Gamma publique outcome
            still_open += 1
            continue
        slug = sig.get("slug")
        if not slug:
            still_open += 1
            continue
        try:
            t0 = int(slug.rsplit("-", 1)[1])
        except (IndexError, ValueError):
            errors += 1
            continue
        ev = _fetch_event(client, slug)
        c = parse_event(ev, t0) if ev else None
        win_side = c.get("winning_outcome") if c else None
        if win_side not in ("UP", "DOWN"):
            if t > float(t_end) + 3600:
                db.resolve_btc15m_signal(sig["id"], "void")
                errors += 1
            else:
                still_open += 1
            continue

        bought = sig.get("side")
        outcome = "win" if bought == win_side else "loss"
        if not db.resolve_btc15m_signal(sig["id"], outcome):
            continue

        new_equity = None
        try:
            dd_mult = module_drawdown_mult(config, db, MODULE)
            new_equity = db.apply_binary_signal_pnl(
                MODULE,
                sig.get("my_prob") or 0.5,
                sig.get("eff_price") or sig.get("market_price") or 0.5,
                outcome,
                signal_id=sig["id"],
                signal_table="btc15m_signals",
                drawdown_mult=dd_mult,
                min_stake_usd=getattr(config, "BTC15M_STAKE_USD", 1.0),
                default_equity=getattr(config, "BTC15M_STARTING_EQUITY", 10.0),
            )
        except Exception as e:
            log.error(f"btc15m: P&L señal {sig.get('id')}: {e}")

        resolved.append({"slug": slug, "side": bought, "outcome": outcome})
        if notifier is not None and getattr(notifier, "enabled", False) and getattr(config, "BTC15M_NOTIFY", True):
            try:
                notifier.send_message(build_result_message(sig, outcome, new_equity))
            except Exception as e:
                log.warning(f"btc15m: aviso resolución falló: {e}")

    try:
        shadow_resolved = _resolve_shadow(db, client, t)
    except Exception as e:
        shadow_resolved = 0
        log.warning(f"shadow resolve: {e}")
    check_resolution_health(db, notifier, now)

    return {
        "status": "ok",
        "venue": "polymarket",
        "resolved": len(resolved),
        "pending": still_open,
        "void_or_error": errors,
        "details": resolved,
        "shadow_resolved": shadow_resolved,
    }
