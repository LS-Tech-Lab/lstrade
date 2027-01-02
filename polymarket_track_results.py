"""
Revisa las señales de Polymarket que polymarket_main.py registró con plan
de salida (entrada/target/stop) y todavía no tienen resultado.
Semana 3: Agrega validación de liquidez para evitar falsos positivos por slippage.
"""
import argparse
import logging
import time
import concurrent.futures  # 2026-09-12: prefetch de historiales en paralelo (ver check_open_signals)

from config import Config
from db import Database
from polymarket_client import PolymarketClient
from telegram_notifier import TelegramNotifier
from risk_manager import calculate_stake, module_drawdown_mult, clamp_r_multiple
from polymarket_fees import net_r_multiple, accounting_exit_price, paper_pnl

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("polymarket_track_results")

def _safe_apply_pnl(fn, *args, **kwargs):
    """FIX (08/09/2026): ver el mismo helper en app.py -- un fallo en el
    tracking de equity por módulo (agregado 07/09/2026, migración SQL
    de `module` en equity_history no incluida en el repo) no debe poder
    abortar el resto del loop de resolución de señales de Polymarket."""
    try:
        fn(*args, **kwargs)
    except Exception as e:
        log.warning(f"[equity] no se pudo actualizar equity de {args[0] if args else '?'}: {e}")

def _safe_pnl_dollars(db, module, r_multiple, risk_pct):
    """AUDITORÍA (11/09/2026): el mensaje de Telegram mostraba el
    resultado solo en % ("Perdiste 22.5%"), pero no cuánto fue eso en
    plata real -- igual que se corrigió para cripto/clima/MLB con
    pnl_dollars. Se recalcula acá (mismo criterio que
    apply_r_multiple_pnl en supabase_db.py: base = último equity del
    módulo, o $20 si todavía no tiene historial) en vez de modificar
    esa función para que devuelva el monto, así un fallo al leer el
    equity no aborta el resto del loop -- devuelve None y el mensaje
    cae de nuevo a mostrar solo el %.
    FIX (15/09/2026): base bajada de $100 a $20 -- estaba desactualizada
    desde el cambio de default del 13/09 en apply_r_multiple_pnl, así que
    el $ mostrado en Telegram no coincidía con el que de verdad se
    guardaba en stake_dollars/pnl_dollars ni con el que movía el equity.
    FIX (27/09/2026): mismo tipo de bug -- ahora que apply_r_multiple_pnl
    tiene piso/techo/drawdown además del % nominal (ver calculate_stake en
    risk_manager.py), este preview tenía que quedar desactualizado de
    nuevo si no se le agregaba lo mismo. Se recalcula con el mismo
    drawdown_mult y calculate_stake que usa la llamada real, para que el
    número de Telegram nunca diverja del que efectivamente mueve el
    equity."""
    try:
        base = db.last_equity(module)
        if base is None:
            base = 20.0
        dd_mult = module_drawdown_mult(Config, db, module)
        risk_amount, executable = calculate_stake(
            base, risk_pct * dd_mult, Config.MIN_STAKE_USD, Config.HARD_CAP_PCT
        )
        if not executable:
            return None
        return risk_amount * r_multiple
    except Exception as e:
        log.warning(f"[equity] no se pudo calcular pnl en $ de {module}: {e}")
        return None

def _settle_paper(db, sig, exit_price, outcome, config):
    """Liquida un fill paper con su precio y tamaño reales. Devuelve (pnl, retorno_pct, compra)."""
    fill, shares = float(sig["fill_price"]), float(sig["shares"])
    stake = float(sig.get("stake_dollars") or shares * fill)
    pnl = paper_pnl(shares, fill, exit_price, getattr(config, "POLYMARKET_TAKER_FEE_RATE", 0.0), outcome,
                    getattr(config, "POLYMARKET_FEE_ON_TARGET_EXIT", False))
    try:
        db.settle_polymarket_paper(sig["id"], stake, pnl)
    except Exception as e:
        log.warning(f"[paper] no se pudo liquidar la señal {sig['id']}: {e}")
    return pnl, (pnl / stake * 100 if stake > 0 else 0.0), fill


def check_open_signals(db, client, notifier, config, open_signals=None, time_budget_seconds=18, request_timeout=6):
    """
    2026-09-12: FIX de FUNCTION_INVOCATION_TIMEOUT (Vercel, maxDuration=25s
    en vercel.json) -- esta función no tenía NINGÚN presupuesto de tiempo,
    a diferencia de run_polymarket_cycle_serverless (polymarket_main.py),
    que sí lo tiene desde la Semana 2. Con 11 señales abiertas, cada una
    haciendo 1-3 llamadas de red secuenciales a Polymarket (price history,
    y a veces clob_market/order_book_liquidity) más Telegram, el loop
    entero podía superar fácil los 25s y Vercel mataba la invocación a la
    mitad -- sin llegar siquiera a loguear un error propio (por eso el
    500 se veía como un 504 de Supabase: la función murió en medio de
    OTRA request, no por culpa de Supabase).

    Dos cambios:
    1. Se prefetchean los historiales de precio de TODAS las señales en
       PARALELO (ThreadPoolExecutor, mismo patrón que la Semana 2 de
       polymarket_main.py) en vez de uno por uno en el loop.
    2. Se corta el loop si el tiempo se está agotando, dejando las señales
       restantes para la PRÓXIMA corrida del cron -- es seguro porque
       resolve_polymarket_signal() ya es idempotente (guard is_("outcome",
       "null")) y las señales no resueltas simplemente se re-evalúan la
       próxima vez, no se pierden.

    `open_signals`: si se pasa (ver run_polymarket_resolve en app.py), evita
    repetir la query que ya hizo el caller. Si no, se busca acá (compatible
    con el uso desde main()/CLI).
    """
    started = time.monotonic()
    def time_left():
        return time_budget_seconds - (time.monotonic() - started)

    if open_signals is None:
        open_signals = db.get_open_polymarket_signals()
    if not open_signals:
        log.info("Sin señales de Polymarket pendientes de resultado.")
        return

    log.info(f"Revisando {len(open_signals)} señal(es) pendiente(s)...")
    min_liquidity = getattr(config, "POLYMARKET_MIN_EXIT_LIQUIDITY", 500.0)

    def fetch_snapshot_for_signal(sig):
        # FIX (23/09/2026, auditoría pedida por el usuario sobre expectancy
        # real de Polymarket vs. planeado): fetch_price_history con
        # fidelity=60 trae una vela por HORA -- el cron corre cada 10 min
        # (cron-job.org, /api/polymarket_cycle) pero el precio que este
        # chequeo usaba solo se actualizaba 1 de cada 6 corridas. Medido
        # sobre datos reales: 75% de los "target" y una fracción menor pero
        # cara de los "stop" se resolvían por el fallback de "mercado
        # cerrado sin cruce detectado" (ver más abajo) en vez de por un
        # cruce limpio de precio, capturando en promedio 0.63R en vez de
        # los 1.5R planeados (y hasta -3.7R en vez de -1R del lado de las
        # pérdidas). fetch_order_book_snapshot ya existe en
        # polymarket_client.py (lo usa weather_signal_engine.py para EV) y
        # da best_bid/best_ask EN VIVO -- se prefetchea acá en paralelo con
        # el historial, y el midpoint del book pasa a ser la fuente
        # primaria de current_price; el historial hourly queda como
        # fallback si el book no responde. Esto baja la ventana de
        # detección de "hasta 60 min" a "hasta 10 min" (la cadencia real
        # del cron), sin tocar la lógica de qué cuenta como target/stop.
        book = None
        try:
            book = client.fetch_order_book_snapshot(sig["token_id"], timeout=request_timeout)
        except Exception as e:
            log.warning(f"Error obteniendo book para señal {sig['id']}: {e}")
        history = []
        try:
            history = client.fetch_price_history(sig["token_id"], interval="1d", fidelity=60, timeout=request_timeout)
        except Exception as e:
            log.warning(f"Error obteniendo historial para señal {sig['id']}: {e}")
        return sig["id"], book, history

    book_by_signal_id = {}
    history_by_signal_id = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(fetch_snapshot_for_signal, sig): sig for sig in open_signals}
        for future in concurrent.futures.as_completed(futures):
            if time_left() < 3.0:
                log.warning("Presupuesto de tiempo agotado durante el prefetch de book/historiales.")
                break
            sig_id, book, history = future.result()
            book_by_signal_id[sig_id] = book
            history_by_signal_id[sig_id] = history

    processed = 0
    for sig in open_signals:
        if time_left() < 2.0:
            log.warning(
                f"Presupuesto de tiempo agotado -- procesadas {processed}/{len(open_signals)} señales. "
                f"Las restantes se reintentan en la próxima corrida."
            )
            break
        processed += 1
        # AUDITORÍA (03/09/2026, usuario reportó señales con pérdidas de
        # 60% hasta 100%): antes el chequeo de liquidez del order book iba
        # PRIMERO y, si estaba baja, hacía `continue` sin siquiera mirar el
        # historial de precios -- es decir, ni se evaluaba si ya había
        # tocado stop o target. El problema es que la liquidez de un
        # mercado binario típicamente se seca justo cuando el precio se
        # acerca a 0 o a 1 (resolución cerca), que es EXACTAMENTE cuando
        # más urgente es detectar que el stop ya voló. El resultado: la
        # señal quedaba "pospuesta" ciclo tras ciclo mientras el precio
        # real seguía cayendo, hasta terminar en 100% sin que nunca se
        # mandara el aviso de stop.
        #
        # Ahora el chequeo de precio/stop/target va SIEMPRE primero, sin
        # depender de la liquidez -- la liquidez del book sólo se usa
        # como dato informativo en el mensaje de salida (para que el
        # usuario sepa si puede haber slippage al ejecutar la salida real
        # en Polymarket), nunca como gate que bloquee la detección.
        # FIX (03/09/2026): interval="1h" traía como mucho 1 punto (o 0 si el
        # token no tuvo ningún trade en la última hora exacta, típico de un
        # favorito perdedor ya cerca de 0) -- mismo bug de semántica de
        # `interval` diagnosticado y arreglado el 31/08 en polymarket_main.py
        # (interval es la VENTANA hacia atrás, no el tamaño de vela), pero
        # ese fix no había tocado este call site. Con history=[] acá,
        # current_price quedaba en None para siempre y la señal nunca
        # detectaba el cruce de stop -- quedaba esperando el fallback de
        # "mercado cerrado" más abajo, que en Polymarket puede tardar horas
        # por el período de disputa del oráculo UMA (caso real: señal Porto
        # id=43, 43h para resolver via ese fallback en vez de segundos via
        # cruce de precio). interval="1d" trae ~24 puntos (uno por hora del
        # último día) incluso para tokens ilíquidos, así current_price casi
        # nunca es None salvo que el token no tenga NINGÚN trade en 24h.
        # FIX (23/09/2026): preferir el midpoint del book EN VIVO (prefetcheado
        # arriba) sobre la vela hourly -- ver comentario largo en
        # fetch_snapshot_for_signal más arriba. Solo cae al historial si el
        # book no vino (token sin liquidez en ese instante, error de red, etc.).
        book = book_by_signal_id.get(sig["id"])
        current_price = None
        if book and book.get("best_bid") is not None and book.get("best_ask") is not None:
            current_price = (book["best_bid"] + book["best_ask"]) / 2.0
        elif book and book.get("best_bid") is not None:
            current_price = book["best_bid"]

        if current_price is None:
            history = history_by_signal_id.get(sig["id"], [])
            current_price = history[-1]["p"] if history else None

        # NUEVO (23/12/2026): extremos de precio por señal abierta (máx/mín del punto medio), para
        # poder backtestear reglas tipo "asegurar ganancia al +10%". Solo se escribe cuando el extremo
        # se mueve >= 1 centavo, para no inflar las llamadas a la base.
        if current_price is not None:
            prev_max = sig.get("max_price_seen") if sig.get("max_price_seen") is not None else sig["entry"]
            prev_min = sig.get("min_price_seen") if sig.get("min_price_seen") is not None else sig["entry"]
            new_max = current_price if current_price >= prev_max + 0.01 else None
            new_min = current_price if current_price <= prev_min - 0.01 else None
            if new_max is not None or new_min is not None:
                try:
                    db.update_polymarket_price_extremes(sig["id"], new_max, new_min)
                except Exception as e:  # auditoría: nunca debe frenar la detección de stop/target
                    log.info(f"Extremos de precio no guardados para la señal {sig['id']}: {e}")

        hit_target = current_price is not None and current_price >= sig["target"]
        hit_stop = current_price is not None and current_price <= sig["stop"]

        if not (hit_target or hit_stop):
            # Todavía no tocó ni target ni stop según el historial de
            # precios. Antes de darlo por "sin novedad", chequear si el
            # mercado subyacente ya CERRÓ del todo (settlement real) --
            # eso puede pasar sin que el historial de precios muestre un
            # cruce limpio por el stop si los datos saltan directo a 0/1.
            # Sin esto, una señal así queda abierta para siempre en la DB,
            # nunca se resuelve ni se avisa, y el usuario se entera del
            # 100% de pérdida mirando Polymarket directamente, no por el
            # bot.
            clob_market = client.fetch_clob_market(sig["condition_id"])
            if clob_market and clob_market.get("closed"):
                final_yes = clob_market["yes_price"]
                final_price = final_yes if sig["direction"] == "YES" else (1.0 - final_yes)
                # Se usa "target"/"stop" (no una tercera etiqueta) para que
                # polymarket_stats_summary/el dashboard sigan contando esto
                # como win/loss real -- lo único distinto es que se detectó
                # al cerrar el mercado en vez de por un cruce de precio a
                # tiempo, y eso se deja explícito en el aviso de Telegram.
                late_outcome = "target" if final_price >= sig["entry"] else "stop"
                if not db.resolve_polymarket_signal(sig["id"], final_price, late_outcome, observed_exit_price=final_price):
                    continue
                # AUDITORÍA (07/09/2026, pedido del usuario): equity propio
                # del módulo Polymarket -- acá no hay my_prob (no es un
                # modelo de fundamentos como clima/MLB, es un plan de
                # entrada/target/stop), así que en vez de ½ Kelly se usa el
                # mismo esquema de riesgo fijo por operación que ya usa
                # risk_manager.py para cripto (RISK_PCT_PER_TRADE). Ver
                # apply_r_multiple_pnl en supabase_db.py.
                stop_distance = abs(sig["entry"] - sig["stop"])
                pnl_dollars = paper = None
                mode = sig.get("execution_mode")
                if mode == "paper":
                    paper = _settle_paper(db, sig, final_price, late_outcome, config)
                    pnl_dollars = paper[0]
                # "rejected" no mueve equity; sin modo = señal previa a la Fase 1 (cálculo de siempre).
                elif mode is None and stop_distance > 0:
                    # NUEVO (20/12/2026): R neto de comisión taker (ver polymarket_fees.py); el tope
                    # MAX_LOSS_R se aplica DESPUÉS de restarla.
                    r_multiple = net_r_multiple(sig["entry"], final_price, stop_distance,
                                                getattr(config, "POLYMARKET_TAKER_FEE_RATE", 0.0), late_outcome,
                                                getattr(config, "POLYMARKET_FEE_ON_TARGET_EXIT", False))
                    # NUEVO (28/09/2026): pérdida máxima por señal, ver Config.MAX_LOSS_R.
                    r_multiple = clamp_r_multiple(r_multiple, getattr(config, "MAX_LOSS_R", 2.0))
                    risk_pct = getattr(config, "RISK_PCT_PER_TRADE", 1.0)
                    dd_mult = module_drawdown_mult(config, db, "polymarket")
                    pnl_dollars = _safe_pnl_dollars(db, "polymarket", r_multiple, risk_pct)
                    _safe_apply_pnl(db.apply_r_multiple_pnl, "polymarket", r_multiple, risk_pct,
                                     signal_id=sig["id"], signal_table="polymarket_signals", drawdown_mult=dd_mult)
                log.warning(
                    f"[CERRADO SIN STOP DETECTADO A TIEMPO] {sig['question'][:60]} "
                    f"({sig['direction']}) — el mercado ya resolvió, precio final {final_price:.3f}, "
                    f"nunca se detectó cruce de stop/target antes del cierre."
                )
                if notifier.enabled:
                    late_return_pct = ((final_price - sig["entry"]) / sig["entry"]) * 100 if sig["entry"] > 0 else None
                    entry_shown = sig["entry"]
                    if paper:
                        late_return_pct, entry_shown = paper[1], paper[2]
                    pnl_txt = f" (${pnl_dollars:+.2f})" if pnl_dollars is not None else ""
                    late_word = "📈 Ganaste" if (late_return_pct or 0) >= 0 else "📉 Perdiste"
                    if mode == "rejected":
                        late_word = ("📈 No ejecutada; habría ganado" if (late_return_pct or 0) >= 0
                                     else "📉 No ejecutada; habría perdido")
                    late_profit_line = (
                        f"{late_word} {abs(late_return_pct):.1f}%{pnl_txt}\n"
                        f"💰 Entrada: ${entry_shown:.3f} → Cierre: ${final_price:.3f}"
                        if late_return_pct is not None
                        else f"💰 Entrada: ${entry_shown:.3f} → Cierre: ${final_price:.3f}"
                    )
                    # AUDITORÍA (11/09/2026): el aviso de "revisar
                    # manualmente" solo tiene sentido cuando el resultado
                    # es una PÉRDIDA -- ahí el stop debería haber saltado
                    # antes y el precio real de salida en la práctica pudo
                    # haber sido mejor que el final de mercado (0.00). En
                    # una GANANCIA, el mercado resolvió completo a favor
                    # (1.00) -- es el mejor resultado posible, no hay nada
                    # que "revisar" ni una salida mejor que se haya perdido.
                    if late_return_pct is not None and late_return_pct >= 0:
                        closing_note = (
                            "El mercado resolvió directo a favor de esta posición antes de que "
                            "el bot llegara a detectar un cruce de target — no hay nada que revisar, "
                            "es una ganancia real."
                        )
                    else:
                        closing_note = (
                            "El mercado ya cerró antes de que el bot detectara un cruce de stop.\n"
                            "Revisar manualmente si esta posición se sostuvo hasta acá en la práctica "
                            "— el precio real de salida pudo haber sido mejor que el cierre final."
                        )
                    notifier.send_message(
                        f"⚠️ *Señal Polymarket resuelta sin aviso previo* — {sig['question'][:70]}\n\n"
                        f"Dirección: {sig['direction']}\n"
                        f"{late_profit_line}\n\n"
                        f"{closing_note}"
                    )
            continue

        outcome = "target" if hit_target else "stop"
        exit_price = sig["target"] if hit_target else sig["stop"]
        # NUEVO (19/12/2026, auditoría de números): la señal se contabiliza en el NIVEL del
        # stop/target (exit_price), pero lo que se observó al detectar el cruce fue
        # current_price (punto medio del libro, o la última vela si el libro no vino) y lo
        # que se podía vender era el mejor bid. Se guardan los dos para medir cuánto
        # optimiza la simulación: en 2,513 de 2,540 stops (99%) la salida se registró
        # EXACTAMENTE en el nivel, y las 19 veces que se observó un salto la pérdida
        # promedió -3.5R (peor: -11.6R). No cambia el P&L del módulo, solo lo audita.
        observed_bid = book.get("best_bid") if book else None
        if not db.resolve_polymarket_signal(sig["id"], exit_price, outcome,
                                            observed_exit_price=current_price, observed_exit_bid=observed_bid):
            continue  # otra invocación ya la había resuelto

        fill_price = accounting_exit_price(exit_price, observed_bid,
                                           getattr(config, "POLYMARKET_ACCOUNT_AT_OBSERVED_BID", False))
        # AUDITORÍA (07/09/2026): ver comentario equivalente más arriba
        # (rama de cierre tardío sin cruce detectado a tiempo).
        stop_distance = abs(sig["entry"] - sig["stop"])
        pnl_dollars = paper = None
        mode = sig.get("execution_mode")
        if mode == "paper":
            paper = _settle_paper(db, sig, fill_price, outcome, config)
            pnl_dollars = paper[0]
        elif mode is None and stop_distance > 0:
            # NUEVO (20/12/2026): R neto de comisión taker (ver polymarket_fees.py).
            # NUEVO (25/12/2026): se contabiliza con el bid observado (ver accounting_exit_price).
            r_multiple = net_r_multiple(sig["entry"], fill_price, stop_distance,
                                        getattr(config, "POLYMARKET_TAKER_FEE_RATE", 0.0), outcome,
                                        getattr(config, "POLYMARKET_FEE_ON_TARGET_EXIT", False))
            # NUEVO (28/09/2026): pérdida máxima por señal, ver Config.MAX_LOSS_R.
            r_multiple = clamp_r_multiple(r_multiple, getattr(config, "MAX_LOSS_R", 2.0))
            risk_pct = getattr(config, "RISK_PCT_PER_TRADE", 1.0)
            dd_mult = module_drawdown_mult(config, db, "polymarket")
            pnl_dollars = _safe_pnl_dollars(db, "polymarket", r_multiple, risk_pct)
            _safe_apply_pnl(db.apply_r_multiple_pnl, "polymarket", r_multiple, risk_pct,
                             signal_id=sig["id"], signal_table="polymarket_signals", drawdown_mult=dd_mult)

        # FIX (07/09/2026, pedido explícito del usuario): el mensaje mostraba
        # "Liquidez al cierre" siempre, pero no el beneficio real -- lo único
        # que de verdad importa una vez resuelta la señal. La liquidez del
        # book sigue siendo útil, pero solo como AVISO cuando está baja
        # (riesgo real de slippage al salir); si está bien, no se menciona.
        # Misma fórmula de retorno que ya usa el dashboard (route.js
        # computePolymarketStats) para que el número coincida con las
        # estadísticas agregadas: (salida - entrada) / entrada.
        # AUDITORÍA (11/09/2026): se agrega el $ ganado/perdido (no solo el
        # %) y se separa la línea de entrada/salida del resultado, mismo
        # criterio de claridad que se aplicó al memo de cripto.
        entry_shown = sig["entry"]
        return_pct = ((fill_price - sig["entry"]) / sig["entry"]) * 100 if sig["entry"] > 0 else None
        if paper:
            return_pct, entry_shown = paper[1], paper[2]
        if return_pct is not None:
            result_word = "📈 Ganaste" if return_pct >= 0 else "📉 Perdiste"
            if mode == "rejected":
                result_word = "📈 No ejecutada; habría ganado" if return_pct >= 0 else "📉 No ejecutada; habría perdido"
            pnl_txt = f" (${pnl_dollars:+.2f})" if pnl_dollars is not None else ""
            profit_line = f"{result_word} {abs(return_pct):.1f}%{pnl_txt}\n💰 Entrada: ${entry_shown:.3f} → Salida: ${fill_price:.3f}"
        else:
            profit_line = f"💰 Entrada: ${entry_shown:.3f} → Salida: ${fill_price:.3f}"

        current_liquidity = client.fetch_order_book_liquidity(sig["token_id"])
        liquidity_warning = (
            f"⚠️ Liquidez baja al cierre (${current_liquidity:,.0f}) — puede haber costado más "
            f"caro salir de esta posición en la práctica."
            if current_liquidity is not None and current_liquidity < min_liquidity
            else None
        )

        # Mismo criterio que el fix de Cripto: el resultado real lo dice el
        # signo del retorno, no cuál nivel (target/stop) fue el que se tocó.
        won = return_pct >= 0 if return_pct is not None else outcome == "target"
        emoji = "✅" if won else "🛑"
        outcome_txt = "tocó el target" if outcome == "target" else "tocó el stop"
        log.info(f"[{outcome.upper()}] {sig['question'][:60]} ({sig['direction']}) — {profit_line}")
        if notifier.enabled:
            message = (
                f"{emoji} *Señal Polymarket resuelta* — {sig['question'][:70]}\n\n"
                f"Dirección: {sig['direction']} ({outcome_txt})\n"
                f"{profit_line}"
            )
            if liquidity_warning:
                message += f"\n\n{liquidity_warning}"
            notifier.send_message(message)
        time.sleep(0.2)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--loop", type=int, help="si se pasa, corre en loop cada N segundos")
    args = parser.parse_args()

    config = Config
    db = Database(config.DB_PATH)
    client = PolymarketClient(config)
    notifier = TelegramNotifier(config)

    if not args.loop:
        check_open_signals(db, client, notifier, config)
        return

    while True:
        try:
            check_open_signals(db, client, notifier, config)
        except KeyboardInterrupt:
            log.info("Detenido manualmente.")
            break
        except Exception as e:
            log.exception(f"Error revisando señales: {e}")
        time.sleep(args.loop)

if __name__ == "__main__":
    main()
