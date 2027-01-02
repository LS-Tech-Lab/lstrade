"""
Orquestador principal para Polymarket — módulo independiente del bot de cripto.
Ahora envía tanto las señales como el Market Watch a Telegram.
"""
import argparse
import logging
import sys
import time
import concurrent.futures  # NUEVO (Semana 2): Para concurrencia en descargas de red
from config import Config
from db import Database
from format_utils import format_days
from polymarket_categories import categorize
from polymarket_client import PolymarketClient
from polymarket_signal_engine import (
    compute_opportunity_score,
    detect_inefficiency,
    generate_polymarket_signal,
    verify_entry_against_book,
    entry_below_floor,
    EARLY_ENTRY_FLOOR_MARGIN,
)
from polymarket_state import PolymarketStateStore
from polymarket_executor import PolymarketExecutor
from telegram_notifier import TelegramNotifier

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
log = logging.getLogger("polymarket_main")

MARKET_WATCH_INTERVAL_SECONDS = 6 * 3600  # 6 horas

# AUDITORÍA (03/09/2026, pedido de reducir volumen y subir calidad de
# señales): antes se enviaban hasta 3 señales NUEVAS por corrida del
# cron, sin ningún tope agregado por día -- con el cron corriendo cada
# pocos minutos, eso multiplicaba rápido el volumen aunque cada señal
# individual pasara los filtros de score/confidence. Se baja a 1 por
# corrida: menos señales, pero siempre la de mayor score de ese ciclo
# (new_signals ya viene ordenada por score desc.).
MAX_SIGNALS_PER_CYCLE = 1

def build_market_watch_text(parsed_markets, markdown=False):
    """Construye el resumen de los top 5 mercados por volumen."""
    lines = []
    title = "👁️ *MARKET WATCH — Top 5 por Volumen*" if markdown else "👁️ MARKET WATCH — Top 5 por Volumen"
    lines.append(title)
    lines.append("")
    
    sorted_markets = sorted(parsed_markets, key=lambda x: x["volume_24h"], reverse=True)[:5]
    for i, m in enumerate(sorted_markets, 1):
        q = m['question'][:55] + "..." if len(m['question']) > 55 else m['question']
        lines.append(f"{i}. {q}")
        lines.append(f"   💰 YES: ${m['yes_price']:.3f} | NO: ${m['no_price']:.3f} | 💧 Liq: ${m['liquidity']:,.0f}")
        lines.append("")
    
    return "\n".join(lines)

def build_polymarket_memo(signal, markdown=False):
    """
    Construye el memo de decisión para un mercado de Polymarket.

    FIX: el link nunca aparecía porque generate_polymarket_signal() arma
    signal["market"] a mano en polymarket_signal_engine.py y no copiaba
    "url" del dict original — el dato existía, se perdía en el camino.
    De paso se agregan yes_label/no_label (mismo origen): en mercados
    "A vs B" las opciones en Polymarket son los nombres de los dos lados,
    no "Yes"/"No" — mostrar solo la dirección interna sin el nombre real
    no le decía al usuario qué tocar en la página.

    AUDITORÍA (11/09/2026): mismo criterio de claridad que ya se aplicó
    al memo de cripto (format_utils.build_crypto_memo) — el plan de
    salida pasa de una sola línea corrida a mostrar también el % de
    distancia de cada nivel respecto a la entrada y el ratio riesgo/
    beneficio explícito (antes solo se podía inferir mirando los tres
    precios). El plazo de cierre usa format_days() en vez de días fijos
    ("0.1 días" es difícil de leer de un vistazo — ahora sale en horas
    o minutos cuando el mercado cierra pronto).
    """
    m = signal["market"]
    lines = []
    title = f"🎯 *SEÑAL POLYMARKET* — {m['question'][:70]}" if markdown else f"🎯 SEÑAL POLYMARKET — {m['question'][:70]}"
    lines.append(title)
    lines.append("")

    direction = signal["direction"]
    pick_label = m.get("yes_label", "Sí") if direction == "YES" else m.get("no_label", "No")
    other_label = m.get("no_label", "No") if direction == "YES" else m.get("yes_label", "Sí")
    pick_price = m["yes_price"] if direction == "YES" else m["no_price"]
    other_price = m["no_price"] if direction == "YES" else m["yes_price"]
    # AUDITORÍA (07/09/2026): estrellas de confianza, igual que ya muestran
    # los mensajes de Cripto y MLB — antes era el único de los cuatro
    # motores que mostraba "confianza X/5" en número pelado.
    stars = "★" * signal["confidence"] + "☆" * (5 - signal["confidence"])
    lines.append(f"📌 Comprar: \"{pick_label}\" @ ${pick_price:.3f}")
    lines.append(f"   (la otra opción, \"{other_label}\", está a ${other_price:.3f})")
    lines.append(f"⭐ Confianza: {stars} ({signal['confidence']}/5)")

    opp = signal.get("opportunity")
    if opp:
        b = opp["breakdown"]
        lines.append(
            f"📊 Score de oportunidad: {opp['opportunity_score']:.0f}/100 "
            f"(Edge {b['edge']:.0f} · Liquidez {b['liquidity']:.0f} · "
            f"Confianza {b['confidence']:.0f} · Ejecución {b['execution']:.0f}"
            + (f" · -{b['penalty']:.0f} penal." if b["penalty"] else "")
            + ")"
        )

    if signal.get("trade_plan"):
        tp = signal["trade_plan"]
        entry, target, stop = tp["entry"], tp["target"], tp["stop"]
        target_pct = (target - entry) / entry * 100 if entry else 0
        stop_pct = (entry - stop) / entry * 100 if entry else 0
        rr = (target - entry) / (entry - stop) if (entry - stop) > 0 else None

        lines.append("")
        lines.append("🎯 Plan sugerido (podés vender antes, no hace falta esperar a que se resuelva):")
        lines.append(f"   💰 Entrada: ${entry:.3f}")
        lines.append(f"   📈 Vender con ganancia en: ${target:.3f} (+{target_pct:.1f}%)")
        lines.append(f"   📉 Salir con pérdida en: ${stop:.3f} (-{stop_pct:.1f}%)")
        if rr is not None:
            lines.append(f"   📊 Riesgo/Beneficio: {rr:.1f}x")

    lines.append("")
    lines.append(f"💧 Liquidez: ${m['liquidity']:,.0f} | Volumen 24h: ${m['volume_24h']:,.0f}")
    if m.get("days_to_resolution") is not None:
        lines.append(
            f"📅 El mercado cierra en {format_days(m['days_to_resolution'])} "
            f"(fecha límite de Polymarket para resolverlo, no cuándo termina el partido/evento)"
        )

    if signal.get("reasons"):
        lines.append("")
        lines.append("🔍 Por qué salió esta señal:")
        for r in signal["reasons"]:
            lines.append(f"  • {r}")

    lines.append("")
    if m.get("url"):
        link_text = "Ver en Polymarket"
        lines.append(f"🔗 [{link_text}]({m['url']})" if markdown else m["url"])

    lines.append("")
    lines.append("_⚠️ MODO LECTURA — No se ejecutó ninguna operación real._" if markdown else "⚠️ MODO LECTURA — No se ejecutó ninguna operación real.")

    return "\n".join(lines)

def run_polymarket_cycle(config, client, notifier, state_store, db=None, top_n=None):
    """Ejecuta un ciclo de análisis de mercados de Polymarket (modo local/VPS)."""
    log.info("Escaneando mercados de Polymarket...")
    
    limit = top_n or 50
    markets_raw = client.fetch_active_markets(limit=limit)
    
    if not markets_raw:
        log.warning("No se pudieron obtener mercados de Polymarket.")
        return []
    
    log.info(f"Obtenidos {len(markets_raw)} mercados. Analizando...")
    
    signals = []
    parsed_markets = []
    market_by_condition_id = {}
    price_history_by_condition_id = {}
    
    for market_raw in markets_raw:
        market = client.parse_market_for_analysis(market_raw)
        if not market:
            continue
        
        parsed_markets.append(market)
        market_by_condition_id[market["condition_id"]] = market
        
        if market["liquidity"] < getattr(config, "POLYMARKET_MIN_LIQUIDITY", 1000):
            continue

        category = categorize(market["question"])
        if category in config.POLYMARKET_EXCLUDED_CATEGORIES:
            continue

        if not market.get("yes_token_id"):
            log.warning(f"Sin clobTokenId resuelto para '{market['question'][:50]}', se omite el historial de precios.")
            price_history = []
        else:
            price_history = client.fetch_price_history(market["yes_token_id"], interval="1d", fidelity=60)
        time.sleep(0.2)
        price_history_by_condition_id[market["condition_id"]] = price_history
        
        signal = generate_polymarket_signal(
            market, price_history,
            min_score=config.POLYMARKET_MIN_SCORE,
            stop_vol_mult=config.POLYMARKET_STOP_VOL_MULT,
            target_rr=config.POLYMARKET_TARGET_RR,
        )
        # 2026-09-02: filtro de confianza mínima (ver config.POLYMARKET_MIN_CONFIDENCE) —
        # antes cualquier señal por encima del piso de score (config.POLYMARKET_MIN_SCORE) se avisaba igual,
        # incluyendo confianza 1-2/5 que es la zona más floja que genera el motor.
        if signal and signal["confidence"] >= config.POLYMARKET_MIN_CONFIDENCE:
            signal["opportunity"] = compute_opportunity_score(signal, config)
            signals.append(signal)
    
    if parsed_markets:
        mw_console = build_market_watch_text(parsed_markets, markdown=False)
        print("\n" + "=" * 70)
        print(mw_console)
        print("=" * 70 + "\n")
        
        if notifier.enabled:
            mw_telegram = build_market_watch_text(parsed_markets, markdown=True)
            notifier.send_message(mw_telegram)
            time.sleep(0.5)
    
    # AUDITORÍA (15/09/2026): antes se ordenaba por el score crudo de
    # generate_polymarket_signal() -- mide fuerza de ineficiencia/momentum
    # pero no cuánta liquidez hay detrás ni si el timing es razonable.
    # Ver compute_opportunity_score() en polymarket_signal_engine.py.
    signals.sort(key=lambda s: s["opportunity"]["opportunity_score"], reverse=True)
    
    if not signals:
        log.info("Sin señales de alta probabilidad en Polymarket este ciclo.")
        return []
    
    log.info(f"🎯 {len(signals)} señales detectadas en Polymarket este ciclo.")

    new_signals = [
        s for s in signals
        if state_store.should_notify(s["market"]["condition_id"], s["direction"], s["score"])
    ]

    if not new_signals:
        log.info("Todas las señales ya fueron notificadas recientemente sin cambios — no se reenvía nada.")
        return signals

    log.info(f"Enviando {len(new_signals[:MAX_SIGNALS_PER_CYCLE])} señal(es) nueva(s) o actualizada(s) a Telegram...")

    for i, signal in enumerate(new_signals[:MAX_SIGNALS_PER_CYCLE], 1):
        memo_console = build_polymarket_memo(signal, markdown=False)
        print("\n" + "=" * 70)
        print(f"SEÑAL #{i}")
        print(memo_console)
        print("=" * 70)

        # AUDITORÍA (04/09/2026): verificar contra el book real ANTES de
        # armar el memo -- si se hiciera después (como antes, solo al
        # registrar en DB), el mensaje de Telegram ya mostraría el precio
        # viejo de Gamma aunque la señal terminara descartándose. Ver
        # verify_entry_against_book() para el porqué completo.
        condition_id = signal["market"]["condition_id"]
        original_market = market_by_condition_id.get(condition_id, {})
        token_id = original_market.get("yes_token_id") if signal["direction"] == "YES" \
            else original_market.get("no_token_id")
        book_snap = None
        if signal.get("trade_plan"):
            if not token_id:
                log.info(f"Señal sin token_id resuelto, se descarta: {signal['market']['question'][:60]}")
                continue
            # NUEVO (19/12/2026): prefiltro del piso de entrada ANTES de pedir el libro (ahorra
            # una request). La decisión final se toma con el ask real en verify_entry_against_book.
            if entry_below_floor(signal["trade_plan"]["entry"], config, EARLY_ENTRY_FLOOR_MARGIN):
                log.info(f"Señal descartada: entry {signal['trade_plan']['entry']:.3f} bajo el piso de entrada: {signal['market']['question'][:60]}")
                continue
            book_snap = client.fetch_order_book_snapshot(token_id)
            verified = verify_entry_against_book(signal, book_snap, config)
            if not verified:
                log.info(f"Señal descartada tras verificar el book real (sin liquidez/book o entry bajo el piso): {signal['market']['question'][:60]}")
                continue
            signal = verified

        memo_telegram = build_polymarket_memo(signal, markdown=True)
        notifier.send_message(memo_telegram)
        state_store.record_notified(signal["market"]["condition_id"], signal["direction"], signal["score"])

        if signal.get("trade_plan"):
            history = price_history_by_condition_id.get(signal["market"]["condition_id"])
            if history and len(history) >= 5:
                try:
                    # AUDITORÍA (08/09/2026): import diferido -- matplotlib.pyplot
                    # estaba en el top del módulo, y polymarket_main.py se importa
                    # desde app.py (el monolito FastAPI que sirve TODOS los
                    # endpoints, incluido /api/cycle, que no tiene nada que ver con
                    # gráficos). Cada cold start pagaba el costo de construir el
                    # cache de fuentes de matplotlib ("generated new fontManager"
                    # en los logs, varios segundos) sin importar qué endpoint se
                    # llamara -- confirmado como causa de al menos parte de los
                    # timeouts de 25s en /api/cycle (Vercel Runtime Logs, 08/09).
                    # ACTUALIZACIÓN (22/09/2026): polymarket_chart.py ya no usa
                    # matplotlib (ver ese archivo) -- el costo de fontManager que
                    # motivó este import diferido ya no existe. Se deja el import
                    # diferido de todas formas: no tiene downside y evita cargar
                    # Pillow en endpoints que nunca mandan un gráfico.
                    from polymarket_chart import build_signal_chart
                    chart_png = build_signal_chart(signal, history)
                    notifier.send_photo(chart_png, caption=f"📈 {signal['market']['question'][:80]}")
                except Exception as e:
                    log.warning(f"No se pudo generar/enviar el gráfico de la señal: {e}")

        if db is not None and signal.get("trade_plan") and token_id:
            tp = signal["trade_plan"]
            # NUEVO (23/12/2026): parámetros de comisión del mercado en el CLOB (solo auditoría, ver
            # PolymarketClient.fetch_market_fee_details). Con poco tiempo restante se omite.
            fee_details = None
            if getattr(config, "POLYMARKET_RECORD_FEE_RATE", True):
                fee_details = client.fetch_market_fee_details(condition_id)

            # NUEVO (01/01/2027): paper execution — misma config que live, historial separado (is_paper).
            is_paper = True
            stake_dollars = shares = fill_price = execution_mode = None
            if getattr(config, "POLYMARKET_PAPER_TRADING", True) or getattr(config, "POLYMARKET_LIVE_TRADING", False):
                if getattr(config, "POLYMARKET_AUTO_EXECUTE", True):
                    # Solo un fill real pasa a "paper"/"live"; lo demás queda "rejected":
                    # se sigue como señal, pero no ocupa cupo ni mueve equity.
                    execution_mode = "rejected"
                    executor = PolymarketExecutor(config, client, db)
                    exec_result = executor.execute_signal(signal, token_id, book_snapshot=book_snap)
                    if exec_result.get("status") == "filled":
                        is_paper = exec_result.get("mode", "paper") == "paper"
                        stake_dollars = exec_result.get("stake_dollars")
                        shares = exec_result.get("shares")
                        fill_price = exec_result.get("fill_price")
                        execution_mode = exec_result.get("mode")
                        if notifier.enabled and is_paper:
                            fee = exec_result.get("fee_usd") or 0
                            notifier.send_message(
                                f"📄 *PAPER FILL* — {signal['direction']}\n"
                                f"{signal['market']['question'][:80]}\n"
                                f"Fill `${fill_price:.3f}` · {shares} shares · stake `${stake_dollars:.2f}`\n"
                                f"Fee entrada ≈ `${fee:.4f}` · target `${tp['target']:.3f}` · stop `${tp['stop']:.3f}`"
                            )
                    else:
                        log.info(f"Ejecución no filled: {exec_result.get('status')} — {exec_result.get('reason')}")
                        if notifier.enabled and exec_result.get("status") == "rejected":
                            notifier.send_message(
                                f"⚠️ Señal NO ejecutada ({exec_result.get('mode', '?')}): {exec_result.get('reason', '')[:120]}"
                            )

            db.record_polymarket_signal(
                condition_id, signal["market"]["question"], signal["direction"], token_id,
                tp["entry"], tp["target"], tp["stop"],
                score=signal.get("score"), confidence=signal.get("confidence"),
                opportunity_score=(signal.get("opportunity") or {}).get("opportunity_score"),
                fee_details=fee_details,
                is_paper=is_paper,
                stake_dollars=stake_dollars,
                shares=shares,
                fill_price=fill_price,
                execution_mode=execution_mode,
            )

        time.sleep(0.5)
    
    return signals

class SupabaseNotifyStateAdapter:
    """
    Mismo interfaz que PolymarketStateStore (should_notify/record_notified),
    pero respaldado en Supabase en vez de un JSON en disco — necesario en 
    serverless porque el filesystem no persiste entre invocaciones.
    """
    def __init__(self, db, resend_cooldown_hours=6.0, min_score_increase_pct=0.20):
        self.db = db
        self.resend_cooldown_hours = resend_cooldown_hours
        self.min_score_increase_pct = min_score_increase_pct
        self._recent_pairs_cache = None  # ver preload_recent_pairs()

    def preload_recent_pairs(self, condition_ids):
        """
        2026-09-12: trae en UNA sola llamada las señales abiertas/recientes
        para todos los condition_ids del ciclo, en vez de 2 queries por
        candidato. Llamar una vez por ciclo antes de should_notify().
        """
        self._recent_pairs_cache = self.db.bulk_recent_polymarket_pairs(
            condition_ids, self.resend_cooldown_hours
        )

    def should_notify(self, condition_id, direction, score):
        return self.db.should_notify_polymarket(
            condition_id, direction, score,
            self.resend_cooldown_hours, self.min_score_increase_pct,
            recent_pairs_cache=self._recent_pairs_cache,
        )

    def record_notified(self, condition_id, direction, score):
        self.db.record_notified_polymarket(condition_id, direction, score)

def run_polymarket_cycle_serverless(config, client, notifier, db, state_store,
                                     top_n=15, time_budget_seconds=7.5,
                                     request_timeout=5):
    """
    Ciclo de Polymarket para correr como función serverless (Vercel Hobby).
    Actualizado con concurrencia (Semana 2) para descargar historiales de precios
    en paralelo y evitar el timeout de 25s de Vercel.
    """
    started = time.monotonic()

    def time_left():
        return time_budget_seconds - (time.monotonic() - started)

    log.info("Escaneando mercados de Polymarket (modo serverless)...")
    markets_raw = client.fetch_active_markets(limit=50, timeout=request_timeout)
    if not markets_raw:
        return {"status": "no_markets"}

    parsed_markets = []
    candidates = []
    for market_raw in markets_raw:
        market = client.parse_market_for_analysis(market_raw)
        if not market:
            continue
        parsed_markets.append(market)

        if market["liquidity"] < getattr(config, "POLYMARKET_MIN_LIQUIDITY", 1000):
            continue
        if market["yes_price"] <= 0 or market["no_price"] <= 0:
            continue
        category = categorize(market["question"])
        if category in config.POLYMARKET_EXCLUDED_CATEGORIES:
            continue

        ineff = detect_inefficiency(market)
        if ineff["is_extreme_trap"]:
            continue
        candidates.append((ineff["inefficiency"], market))

    candidates.sort(key=lambda c: c[0], reverse=True)
    candidates = candidates[:top_n]

    if parsed_markets and notifier.enabled and db is not None:
        now = time.time()
        last_watch = float(db.get_state("last_market_watch_ts", "0") or 0)
        if not last_watch or (now - last_watch) >= MARKET_WATCH_INTERVAL_SECONDS:
            try:
                notifier.send_message(build_market_watch_text(parsed_markets, markdown=True))
                db.set_state("last_market_watch_ts", str(now))
            except Exception as e:
                log.warning(f"No se pudo enviar el Market Watch: {e}")

    signals = []
    market_by_condition_id = {}
    analyzed = 0
    
    # NUEVO (Semana 2): Concurrencia para descarga de historiales de precios.
    # Antes se hacía en secuencia (14 candidatos * ~1.5s = 21s), acercando
    # peligrosamente el ciclo al límite de 25s de Vercel. Con ThreadPoolExecutor,
    # las llamadas de red se ejecutan en paralelo, reduciendo el tiempo a ~2-3s.
    def fetch_history_for_market(market):
        if not market.get("yes_token_id"):
            return market["condition_id"], []
        try:
            history = client.fetch_price_history(
                market["yes_token_id"], interval="1d", fidelity=60, timeout=request_timeout
            )
            return market["condition_id"], history
        except Exception as e:
            log.warning(f"Error fetching history for {market['condition_id']}: {e}")
            return market["condition_id"], []

    history_results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        future_to_market = {
            executor.submit(fetch_history_for_market, market): market
            for _, market in candidates
        }
        for future in concurrent.futures.as_completed(future_to_market):
            if time_left() < 1.0:
                log.warning("Presupuesto de tiempo agotado durante la descarga de historiales.")
                break
            condition_id, price_history = future.result()
            history_results[condition_id] = price_history

    for _, market in candidates:
        if time_left() < 1.0:
            log.warning(
                f"Presupuesto de tiempo agotado — analizados {analyzed}/{len(candidates)} candidatos."
            )
            break
        
        market_by_condition_id[market["condition_id"]] = market
        price_history = history_results.get(market["condition_id"], [])
        analyzed += 1

        signal = generate_polymarket_signal(
            market, price_history,
            min_score=config.POLYMARKET_MIN_SCORE,
            stop_vol_mult=config.POLYMARKET_STOP_VOL_MULT,
            target_rr=config.POLYMARKET_TARGET_RR,
        )
        # 2026-09-02: mismo filtro de confianza mínima que run_polymarket_cycle
        # (ver config.POLYMARKET_MIN_CONFIDENCE) — debe replicarse acá porque
        # este es un codepath separado (modo serverless), no una llamada
        # compartida.
        if signal and signal["confidence"] >= config.POLYMARKET_MIN_CONFIDENCE:
            signal["opportunity"] = compute_opportunity_score(signal, config)
            signals.append(signal)

    # AUDITORÍA (15/09/2026): mismo criterio de ranking que run_polymarket_cycle
    # -- ver compute_opportunity_score() en polymarket_signal_engine.py.
    # Debe replicarse acá porque este es un codepath separado (modo serverless).
    signals.sort(key=lambda s: s["opportunity"]["opportunity_score"], reverse=True)
    if not signals:
        return {
            "status": "no_signal",
            "markets_scanned": len(parsed_markets),
            "candidates_analyzed": analyzed,
        }

    # 2026-09-12: una sola llamada a Supabase para todas las señales del ciclo,
    # en vez de 2 por candidato (ver SupabaseNotifyStateAdapter.preload_recent_pairs
    # y bulk_recent_polymarket_pairs en supabase_db.py).
    if hasattr(state_store, "preload_recent_pairs"):
        state_store.preload_recent_pairs([s["market"]["condition_id"] for s in signals])

    new_signals = [
        s for s in signals
        if state_store.should_notify(s["market"]["condition_id"], s["direction"], s["score"])
    ]

    sent = 0
    for signal in new_signals[:MAX_SIGNALS_PER_CYCLE]:
        if time_left() < 0.5:
            log.warning("Presupuesto de tiempo agotado antes de enviar todas las señales nuevas.")
            break

        condition_id = signal["market"]["condition_id"]
        original_market = market_by_condition_id.get(condition_id, {})
        token_id = original_market.get("yes_token_id") if signal["direction"] == "YES" \
            else original_market.get("no_token_id")

        # AUDITORÍA (04/09/2026): mismo fix que en el modo local -- verificar
        # contra el book real ANTES de armar/mandar el memo, no solo al
        # registrar en DB, para no avisar un precio que después se descarta.
        # Gate por tiempo propio (más alto que el 0.5 general de arriba)
        # porque acá se suma una request de red más al presupuesto ya
        # ajustado del ciclo serverless.
        book_snap = None
        if signal.get("trade_plan"):
            if not token_id or time_left() < 1.5:
                log.info(f"Señal sin token_id o sin tiempo para verificar book, se descarta: {signal['market']['question'][:60]}")
                continue
            # NUEVO (19/12/2026): prefiltro del piso de entrada antes de pedir el libro.
            if entry_below_floor(signal["trade_plan"]["entry"], config, EARLY_ENTRY_FLOOR_MARGIN):
                log.info(f"Señal descartada: entry {signal['trade_plan']['entry']:.3f} bajo el piso de entrada: {signal['market']['question'][:60]}")
                continue
            book_snap = client.fetch_order_book_snapshot(token_id, timeout=min(request_timeout, max(1.0, time_left() - 0.5)))
            verified = verify_entry_against_book(signal, book_snap, config)
            if not verified:
                log.info(f"Señal descartada tras verificar el book real (sin liquidez/book o entry bajo el piso): {signal['market']['question'][:60]}")
                continue
            signal = verified

        memo_telegram = build_polymarket_memo(signal, markdown=True)
        notifier.send_message(memo_telegram)
        state_store.record_notified(signal["market"]["condition_id"], signal["direction"], signal["score"])

        if db is not None and signal.get("trade_plan") and token_id:
            tp = signal["trade_plan"]
            # NUEVO (23/12/2026): parámetros de comisión del mercado en el CLOB (solo auditoría, ver
            # PolymarketClient.fetch_market_fee_details). Con poco tiempo restante se omite.
            fee_details = None
            if getattr(config, "POLYMARKET_RECORD_FEE_RATE", True) and time_left() > 1.5:
                fee_details = client.fetch_market_fee_details(condition_id, timeout=min(request_timeout, max(1.0, time_left() - 0.5)))

            # NUEVO (01/01/2027): paper execution (mismo path que modo local).
            is_paper = True
            stake_dollars = shares = fill_price = execution_mode = None
            auto_exec = (getattr(config, "POLYMARKET_PAPER_TRADING", True) or getattr(config, "POLYMARKET_LIVE_TRADING", False)) \
                and getattr(config, "POLYMARKET_AUTO_EXECUTE", True)
            if auto_exec:
                execution_mode = "rejected"  # ver comentario en el camino local
            if auto_exec and time_left() > 1.0:
                executor = PolymarketExecutor(config, client, db)
                exec_result = executor.execute_signal(signal, token_id, book_snapshot=book_snap)
                if exec_result.get("status") == "filled":
                    is_paper = exec_result.get("mode", "paper") == "paper"
                    stake_dollars = exec_result.get("stake_dollars")
                    shares = exec_result.get("shares")
                    fill_price = exec_result.get("fill_price")
                    execution_mode = exec_result.get("mode")
                    if notifier.enabled and is_paper:
                        fee = exec_result.get("fee_usd") or 0
                        notifier.send_message(
                            f"📄 *PAPER FILL* — {signal['direction']}\n"
                            f"{signal['market']['question'][:80]}\n"
                            f"Fill `${fill_price:.3f}` · {shares} shares · stake `${stake_dollars:.2f}`\n"
                            f"Fee entrada ≈ `${fee:.4f}` · target `${tp['target']:.3f}` · stop `${tp['stop']:.3f}`"
                        )
                else:
                    log.info(f"Ejecución no filled: {exec_result.get('status')} — {exec_result.get('reason')}")

            db.record_polymarket_signal(
                condition_id, signal["market"]["question"], signal["direction"], token_id,
                tp["entry"], tp["target"], tp["stop"],
                score=signal.get("score"), confidence=signal.get("confidence"),
                opportunity_score=(signal.get("opportunity") or {}).get("opportunity_score"),
                fee_details=fee_details,
                is_paper=is_paper,
                stake_dollars=stake_dollars,
                shares=shares,
                fill_price=fill_price,
                execution_mode=execution_mode,
            )
        sent += 1

    return {
        "status": "ok",
        "markets_scanned": len(parsed_markets),
        "candidates_analyzed": analyzed,
        "signals_found": len(signals),
        "signals_sent": sent,
    }

def main():
    parser = argparse.ArgumentParser(description="Trader IA para Polymarket")
    parser.add_argument("--once", action="store_true", help="corre un solo ciclo")
    parser.add_argument("--top", type=int, default=20, help="cuántos mercados analizar (default: 20)")
    parser.add_argument("--loop-interval", type=int, default=600, help="segundos entre ciclos (default: 600)")
    args = parser.parse_args()
    
    config = Config
    
    log.info("=" * 70)
    paper_on = getattr(config, "POLYMARKET_PAPER_TRADING", True)
    live_on = getattr(config, "POLYMARKET_LIVE_TRADING", False)
    mode_label = "PAPER ($%.2f)" % getattr(config, "POLYMARKET_MAX_POSITION_USD", 1.0) if paper_on and not live_on else (
        "LIVE" if live_on else "SOLO SEÑALES"
    )
    log.info(f"POLYMARKET ANALYZER — modo {mode_label}")
    log.info("=" * 70)
    log.info(f"Analizando top {args.top} mercados por volumen")
    
    client = PolymarketClient(config)
    notifier = TelegramNotifier(config)
    db = Database(config.DB_PATH)
    state_store = PolymarketStateStore(
        resend_cooldown_hours=getattr(config, "POLYMARKET_RESEND_COOLDOWN_HOURS", 6.0)
    )

    telegram_status = "activado" if notifier.enabled else "desactivado"
    log.info(f"Telegram: {telegram_status}")
    
    if notifier.enabled:
        notifier.send_alert(
            f"🎰 *Polymarket Analyzer iniciado*\n"
            f"Modo: LECTURA (sin ejecución real)\n"
            f"Escaneando top {args.top} mercados"
        )
    
    if args.once:
        run_polymarket_cycle(config, client, notifier, state_store, db=db, top_n=args.top)
        return
    
    while True:
        try:
            run_polymarket_cycle(config, client, notifier, state_store, db=db, top_n=args.top)
        except KeyboardInterrupt:
            log.info("Detenido manualmente por el usuario.")
            if notifier.enabled:
                notifier.send_message("⏹️ Polymarket Analyzer detenido manualmente.")
            break
        except Exception as e:
            log.exception(f"Error inesperado en el ciclo: {e}")
            if notifier.enabled:
                notifier.send_message(f"⚠️ Error en Polymarket Analyzer: {e}")
        
        log.info(f"Próximo ciclo en {args.loop_interval} segundos...")
        time.sleep(args.loop_interval)

if __name__ == "__main__":
    main()
