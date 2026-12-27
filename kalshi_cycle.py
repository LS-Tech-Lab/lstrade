"""
NUEVO (17/12/2026, pedido del usuario): ciclo y resolución del módulo Kalshi
(cripto, SIMULADO). Las dependencias (db, client, spot, notifier, reloj) se
inyectan para poder probar todo sin red (ver test_kalshi.py).

Flujo, igual que MLB/Polymarket:
  - run_kalshi_cycle  (cron cada ~2 min): busca mercados cercanos al vencimiento,
    los evalúa con kalshi_signal_engine y guarda señales nuevas en kalshi_signals.
  - run_kalshi_resolve (cron cada ~5 min): cuando Kalshi liquida un mercado, marca
    win/loss y aplica el P&L simulado al equity del módulo "kalshi" (riesgo fijo %,
    con la comisión incluida en el precio de entrada).
No se envían órdenes: es papel.
"""
import logging
import time
from datetime import datetime, timedelta, timezone

from kalshi_signal_engine import (
    asset_of, build_result_message, build_signal_message, compute_spot_features, evaluate_market,
    parse_ts, realized_sigma_per_min, select_shadow_rows, shadow_row, sigma_parts,
)

log = logging.getLogger(__name__)

MODULE = "kalshi"
SPOT_MAX_AGE_SECONDS = 180      # una vela de 1 min más vieja que esto = feed congelado
VOID_AFTER = timedelta(hours=72)  # mercado que Kalshi nunca liquida: se anula sin P&L


def _now():
    return datetime.now(timezone.utc)


def _feed_health(db, notifier, config, ok, detail=""):
    """Alerta por Telegram si el precio spot o la API de Kalshi fallan varios ciclos
    seguidos (mismo patrón que la alerta de historial de Polymarket). Nunca lanza."""
    try:
        streak = int(float(db.get_state("kalshi_feed_fail_streak", "0") or 0))
        alert_ts = float(db.get_state("kalshi_feed_alert_ts", "0") or 0)
        if ok:
            if streak >= config.KALSHI_FEED_ALERT_STREAK and alert_ts and notifier is not None:
                notifier.send_message("✅ *Kalshi*: el feed de precios volvió a funcionar.")
            if streak:
                db.set_state("kalshi_feed_fail_streak", "0")
            if alert_ts:
                db.set_state("kalshi_feed_alert_ts", "0")
            return "healthy"
        streak += 1
        db.set_state("kalshi_feed_fail_streak", str(streak))
        if streak < config.KALSHI_FEED_ALERT_STREAK or notifier is None or not getattr(notifier, "enabled", False):
            return "failing"
        now = time.time()
        if alert_ts and now - alert_ts < config.KALSHI_FEED_ALERT_INTERVAL_SECONDS:
            return "failing"
        notifier.send_message(
            "⚠️ *Kalshi sin datos*\n"
            f"Los últimos {streak} ciclos no pudieron obtener precios ({detail or 'sin detalle'}). "
            "Mientras tanto no se generan señales. Revisá los logs de Vercel de /api/kalshi\\_cycle."
        )
        db.set_state("kalshi_feed_alert_ts", str(now))
        return "alerted"
    except Exception:
        return "error"


def run_kalshi_cycle(config, db, client, spot, notifier=None, now=None):
    if not config.KALSHI_ENABLED:
        return {"status": "disabled"}
    now = now or _now()
    open_signals = db.get_open_kalshi_signals()
    slots = config.KALSHI_MAX_OPEN_SIGNALS - len(open_signals)
    open_by_event = {}
    for sig in open_signals:
        open_by_event[sig.get("event_ticker")] = open_by_event.get(sig.get("event_ticker"), 0) + 1

    market_data = {}   # asset -> (spot, sigma) | None
    asset_feats = {}   # asset -> variables del spot para la sombra (retornos, volatilidad corta/larga)
    candidates, per_series, problems, shadow_all = [], {}, [], []
    configured_assets = {asset_of(x) for x in config.KALSHI_SERIES}

    def load_asset(asset):
        """Spot + volatilidad (+ variables de la sombra) de un activo; cacheado en el ciclo."""
        if asset in market_data:
            return market_data[asset]
        report = asset in configured_assets   # BTC se carga también como factor de mercado, sin contar como falla
        closes = spot.get_closes_1m(asset)
        if not closes or now.timestamp() - closes[-1][0] > SPOT_MAX_AGE_SECONDS:
            market_data[asset] = None
            if report:
                problems.append(f"spot {asset} {'viejo' if closes else 'sin datos'}")
            return None
        series_closes = [c for _, c in closes]
        parts = sigma_parts(series_closes)
        sigma = parts.get("sigma")  # ya incluye piso y exige ≥10 retornos de 1 min
        market_data[asset] = (series_closes[-1], sigma, parts) if sigma else None
        if not sigma and report:
            n = parts.get("n_rets", 0)
            problems.append(f"volatilidad {asset} no calculable ({n} retornos 1m)")
        try:
            asset_feats[asset] = compute_spot_features(closes)
            asset_feats[asset]["vol_divergence"] = parts.get("divergence")
        except Exception:
            asset_feats[asset] = {}
        return market_data[asset]

    if config.KALSHI_SHADOW_ENABLED:
        load_asset("BTC")   # factor de mercado para las filas de ETH
    for series in config.KALSHI_SERIES:
        asset = asset_of(series)
        if asset is None:
            per_series[series] = {"error": "serie no soportada"}
            continue
        md = load_asset(asset)
        if md is None:
            per_series[series] = {"error": "sin precio spot"}
            continue
        spot_px, sigma, vol_parts = md
        feats = dict(asset_feats.get(asset, {}))
        btc = asset_feats.get("BTC", {})
        feats["btc_ret_15m"], feats["btc_ret_60m"] = btc.get("ret_15m"), btc.get("ret_60m")

        up15 = series.endswith("15M")
        max_min = config.KALSHI_UP15M_MAX_MINUTES if up15 else config.KALSHI_LADDER_MAX_MINUTES
        markets = client.get_markets_closing_between(series, now.timestamp(), now.timestamp() + (max_min + 1) * 60)
        if markets is None:
            per_series[series] = {"error": "API de Kalshi no respondió"}
            problems.append(f"API Kalshi {series}")
            continue
        fee_mult = client.get_fee_multiplier(series) if markets else 1.0
        reasons, found = {}, 0
        for m in markets:
            try:
                cand, why = evaluate_market(m, series, spot_px, sigma, now, config, fee_multiplier=fee_mult, vol_parts=vol_parts)
            except Exception as e:  # un mercado malformado no debe tumbar el ciclo entero
                log.warning(f"Kalshi: mercado {m.get('ticker')} descartado por error: {e}")
                cand, why = None, "error_de_datos"
            if cand:
                candidates.append(cand)
                found += 1
            else:
                reasons[why] = reasons.get(why, 0) + 1
            if config.KALSHI_SHADOW_ENABLED and (cand or why in ("sin_edge", "spread")):
                try:
                    srow = shadow_row(m, series, spot_px, sigma, now, config, "candidato" if cand else why, features=feats)
                except Exception:
                    srow = None
                if srow:
                    shadow_all.append(srow)
        per_series[series] = {"markets": len(markets), "candidates": found, "discarded": reasons}

    # Una sola apuesta por evento (una escalera son strikes casi idénticos): el mejor
    # candidato de cada evento, descontando los eventos que ya tienen señal abierta.
    by_event = {}
    for c in candidates:
        if open_by_event.get(c["event_ticker"], 0) >= config.KALSHI_MAX_OPEN_PER_EVENT:
            continue
        cur = by_event.get(c["event_ticker"])
        if cur is None or c["ev_net"] > cur["ev_net"]:
            by_event[c["event_ticker"]] = c

    # NUEVO (19/12/2026): con KALSHI_TRADING_ENABLED=false (por defecto) el ciclo solo MIDE:
    # no abre señales ni avisa; la sombra y el resolutor siguen funcionando.
    trading_enabled = bool(config.KALSHI_TRADING_ENABLED)
    if not trading_enabled:
        by_event = {}
    new_signals, traded_tickers = [], set()
    for c in sorted(by_event.values(), key=lambda x: x["ev_net"], reverse=True):
        if slots <= 0:
            break
        row = {
            "ticker": c["ticker"], "event_ticker": c["event_ticker"], "series_ticker": c["series_ticker"],
            "asset": c["asset"], "market_kind": c["market_kind"], "title": c["title"],
            "strike_type": c["strike_type"], "floor_strike": c["floor_strike"], "cap_strike": c["cap_strike"],
            "direction": c["direction"], "my_prob": c["my_prob"], "model_prob_yes": c["model_prob_yes"],
            "market_price": c["market_price"], "fee_per_contract": c["fee_per_contract"],
            "eff_price": c["eff_price"], "ev_net": c["ev_net"], "spot": c["spot"],
            "sigma_per_min": c["sigma_per_min"], "minutes_left": c["minutes_left"],
            "close_time": c["close_time"], "model_version": c["model_version"],
        }
        saved = db.insert_kalshi_signal(row)
        if saved:
            new_signals.append({"ticker": c["ticker"], "side": c["direction"], "ev_net": c["ev_net"]})
            slots -= 1
            traded_tickers.add(c["ticker"])
            if notifier is not None and getattr(notifier, "enabled", False) and config.KALSHI_NOTIFY_SIGNALS:
                try:
                    notifier.send_message(build_signal_message(c, config))
                except Exception as e:  # un aviso fallido nunca debe frenar el ciclo
                    log.warning(f"Kalshi: no se pudo enviar el aviso de señal: {e}")

    shadow_logged = 0
    if config.KALSHI_SHADOW_ENABLED and shadow_all:
        try:
            for r in shadow_all:
                if r["ticker"] in traded_tickers:
                    r["decision"] = "traded"
                elif r["decision"] == "candidato":
                    r["decision"] = "candidato_no_operado"
            chosen = select_shadow_rows(shadow_all, config.KALSHI_SHADOW_PER_EVENT)
            shadow_logged = db.log_kalshi_shadow(chosen)
            for r in chosen:
                if r["decision"] == "traded":
                    db.mark_kalshi_shadow_traded(r["ticker"], r["bucket"])
        except Exception as e:  # la sombra es medición: nunca debe tumbar el ciclo
            log.warning(f"Kalshi: no se pudo registrar la sombra: {e}")

    # Sano si al menos una serie obtuvo precio spot Y respuesta de Kalshi (aunque no
    # haya mercados que operar: "sin edge" no es una falla del feed).
    feed_ok = any("error" not in v for v in per_series.values())
    health = _feed_health(db, notifier, config, feed_ok, "; ".join(problems))
    return {"status": "ok", "new_signals": new_signals, "open_before": len(open_signals),
            "series": per_series, "feed": health, "problems": problems, "shadow_logged": shadow_logged,
            "trading": "enabled" if trading_enabled else "paused"}


def run_kalshi_resolve(config, db, client, notifier=None, now=None):
    if not config.KALSHI_ENABLED:
        return {"status": "disabled"}
    from risk_manager import module_drawdown_mult  # import perezoso: evita ciclos y mantiene liviano el test

    now = now or _now()
    open_signals = db.get_open_kalshi_signals()
    resolved, still_open, errors = [], 0, 0
    for sig in open_signals:
        close = parse_ts(sig.get("close_time"))
        if close is None or now < close:
            still_open += 1
            continue
        market = client.get_market(sig["ticker"])
        if market is None:           # la request falló: se reintenta en el próximo ciclo
            errors += 1
            still_open += 1
            continue
        result = (market or {}).get("result")
        if result in ("yes", "no"):
            bought_yes = sig.get("direction") == "YES"
            outcome = "win" if (result == "yes") == bought_yes else "loss"
            if not db.resolve_kalshi_signal(sig["id"], outcome, expiration_value=market.get("expiration_value")):
                continue  # otro resolutor ya la cerró
            new_equity = None
            try:
                dd_mult = module_drawdown_mult(config, db, MODULE)
                new_equity = db.apply_binary_signal_pnl(
                    MODULE, sig["my_prob"], sig["eff_price"], outcome,
                    signal_id=sig["id"], signal_table="kalshi_signals",
                    drawdown_mult=dd_mult, min_stake_usd=config.KALSHI_MIN_STAKE_USD,
                )
            except Exception as e:  # igual que _safe_apply_pnl: el resultado ya quedó guardado
                log.error(f"Kalshi: no se pudo aplicar el P&L de la señal {sig['id']}: {e}")
            resolved.append({"ticker": sig["ticker"], "outcome": outcome})
            if notifier is not None and getattr(notifier, "enabled", False) and config.KALSHI_NOTIFY_RESOLUTIONS:
                try:
                    notifier.send_message(build_result_message(
                        dict(sig, expiration_value=market.get("expiration_value")), outcome, new_equity))
                except Exception as e:
                    log.warning(f"Kalshi: no se pudo enviar el aviso de resultado: {e}")
        elif now - close > VOID_AFTER:
            if db.resolve_kalshi_signal(sig["id"], "void"):
                resolved.append({"ticker": sig["ticker"], "outcome": "void"})
        else:
            still_open += 1  # todavía sin liquidar (puede tardar horas)
    shadow_resolved = _resolve_shadow(config, db, client, now)
    return {"status": "ok", "resolved": resolved, "still_open": still_open, "request_errors": errors,
            "shadow_resolved": shadow_resolved}


SHADOW_TIME_BUDGET_SECONDS = 22     # la función de Vercel dura 45 s: se deja margen
SHADOW_PRUNE_EVERY_SECONDS = 6 * 3600


def _resolve_shadow(config, db, client, now):
    """Pone el resultado oficial (yes/no) a las filas de sombra de mercados ya liquidados
    y, de vez en cuando, borra las más viejas que la retención. Nunca lanza."""
    if not config.KALSHI_SHADOW_ENABLED:
        return 0
    done = 0
    try:
        started = time.time()
        pending = db.get_unresolved_kalshi_shadow(
            (now - timedelta(minutes=1)).isoformat(), limit=config.KALSHI_SHADOW_RESOLVE_PER_RUN)
        for item in pending:
            if time.time() - started > SHADOW_TIME_BUDGET_SECONDS:
                break
            market = client.get_market(item["ticker"])
            if market is None:
                continue
            result = (market or {}).get("result")
            if result in ("yes", "no"):
                db.set_kalshi_shadow_result(item["ticker"], result, market.get("expiration_value"))
                done += 1
            else:
                close = parse_ts(item.get("close_time"))
                if close is not None and now - close > VOID_AFTER:
                    db.set_kalshi_shadow_result(item["ticker"], "void")  # no cuenta en el resumen
        last = float(db.get_state("kalshi_shadow_pruned_ts", "0") or 0)
        if time.time() - last > SHADOW_PRUNE_EVERY_SECONDS:
            db.prune_kalshi_shadow(config.KALSHI_SHADOW_RETENTION_DAYS)
            db.set_state("kalshi_shadow_pruned_ts", str(time.time()))
    except Exception as e:
        log.warning(f"Kalshi: no se pudo resolver/limpiar la sombra: {e}")
    return done
