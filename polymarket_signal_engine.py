"""
Motor de señales para Polymarket MEJORADO.
Filtra mercados extremos (trampas de liquidez) y se enfoca en ineficiencias reales.
"""
import logging
from datetime import datetime

log = logging.getLogger("polymarket_signal_engine")

def analyze_probability_momentum(price_history, window=12):
    if len(price_history) < window + 1:
        return None

    prices = [p["p"] for p in price_history[-(window + 1):]]
    momentum = (prices[-1] - prices[0]) / prices[0] if prices[0] > 0 else 0
    avg_price = sum(prices[:-1]) / len(prices[:-1])
    trend = (prices[-1] - avg_price) / avg_price if avg_price > 0 else 0
    
    returns = []
    for i in range(1, len(prices)):
        if prices[i - 1] > 0:
            returns.append((prices[i] - prices[i - 1]) / prices[i - 1])
    
    if len(returns) < 2:
        volatility = 0
    else:
        mean_ret = sum(returns) / len(returns)
        variance = sum((r - mean_ret) ** 2 for r in returns) / len(returns)
        volatility = variance ** 0.5
    
    return {
        "momentum": momentum,
        "trend": trend,
        "volatility": volatility,
        "current_price": prices[-1],
        "min_price": min(prices),
        "max_price": max(prices),
    }

def detect_inefficiency(market):
    yes = market["yes_price"]
    no = market["no_price"]
    total = yes + no
    inefficiency = abs(total - 1.0)
    
    # NUEVO: Evitar trampas de liquidez en precios extremos
    is_extreme_trap = (yes < 0.05 or yes > 0.95 or no < 0.05 or no > 0.95)
    
    return {
        "inefficiency": inefficiency,
        "is_extreme_trap": is_extreme_trap,
        "total_implied_prob": total,
    }

def calculate_time_to_resolution(market):
    if not market.get("end_date"):
        return None
    try:
        end_date = datetime.fromisoformat(market["end_date"].replace("Z", "+00:00"))
        now = datetime.now(end_date.tzinfo)
        delta = end_date - now
        return delta.total_seconds() / 86400
    except Exception:
        return None

def generate_polymarket_signal(market, price_history=None, min_score=0.06,
                                stop_vol_mult=3.0, target_rr=1.5):
    if not market or market.get("closed"):
        return None
    
    if market["yes_price"] <= 0 or market["no_price"] <= 0:
        return None
    
    inefficiency_data = detect_inefficiency(market)
    
    # 🚨 FILTRO CRÍTICO: Rechazar mercados con probabilidad extrema (< 5% o > 95%)
    # No hay edge real ahí, solo riesgo de liquidez.
    if inefficiency_data["is_extreme_trap"]:
        return None

    momentum_data = None
    # AUDITORÍA (04/09/2026): analyze_probability_momentum(window=12) exige
    # len(price_history) >= window+1 = 13 (necesita 12 retornos, que salen
    # de 13 precios) -- el chequeo de acá pedía solo 12, un punto menos de
    # lo que la función realmente necesita. Con datos típicos (~24 velas
    # por fetch_price_history con fidelity=60) esto casi nunca se nota,
    # pero en el caso borde de exactamente 12 puntos, analyze_probability_momentum
    # devolvía None de entrada y la señal perdía el factor de momentum en
    # silencio, sin ningún aviso.
    if price_history and len(price_history) >= 13:
        momentum_data = analyze_probability_momentum(price_history)
    
    days_to_resolution = calculate_time_to_resolution(market)
    
    score = 0.0
    reasons = []
    has_primary_signal = False

    # AUDITORÍA (03/09/2026, pedido de reducir volumen y subir calidad):
    # 0.02 (2%) de desvío en yes+no y 0.03 (3%) de momentum en 12 velas eran
    # umbrales demasiado bajos -- ambos caen dentro del ruido normal de
    # spread/book de Polymarket, no de una ineficiencia real explotable.
    # Se suben a 3.5% y 5% respectivamente para exigir una desviación que
    # de verdad se distinga del ruido antes de contarla como señal primaria.
    INEFFICIENCY_THRESHOLD = 0.035
    MOMENTUM_THRESHOLD = 0.05

    # 1. Ineficiencia de precios (suma != 1.00) — factor primario
    if inefficiency_data["inefficiency"] > INEFFICIENCY_THRESHOLD:
        score += inefficiency_data["inefficiency"] * 2
        reasons.append(f"Ineficiencia de precio: {inefficiency_data['total_implied_prob']:.3f}")
        has_primary_signal = True

    # 2. Momentum fuerte y real (cambio > 5% en el período) — factor primario
    if momentum_data:
        abs_momentum = abs(momentum_data["momentum"])
        if abs_momentum > MOMENTUM_THRESHOLD:
            score += abs_momentum * 1.5
            # FIX (07/09/2026): el reason mostraba el signo crudo del
            # momentum del token "YES" ("Momentum fuerte: -23.30%"),
            # aunque el bot compra el lado NO exactamente cuando ese
            # momentum es negativo (ver "direction" más abajo: el bot
            # siempre compra el lado que está SUBIENDO). Resultado: un
            # mensaje que recomendaba comprar algo mostrando un número
            # negativo al lado, como si el precio de lo comprado estuviera
            # cayendo -- cuando en realidad el lado elegido siempre sube
            # (por eso se lo elige). Se muestra en la perspectiva del lado
            # que se va a recomendar, que por construcción siempre es
            # positivo acá.
            reasons.append(f"El precio del lado elegido viene subiendo con fuerza: +{abs_momentum*100:.2f}% recientemente")
            has_primary_signal = True

        if momentum_data["volatility"] > 0.02:
            score += 0.01

    # Sin ineficiencia real NI momentum real no hay edge — no seguir sumando
    # factores secundarios que por sí solos no significan nada (evita señales
    # como "0.59x de rotación + resolución en 6.9 días" sin ningún fundamento).
    if not has_primary_signal:
        return None

    # 3. Volumen alto relativo a liquidez (interés real) — solo suma como bonus
    if market["liquidity"] > 0:
        vol_liq_ratio = market["volume_24h"] / market["liquidity"]
        if vol_liq_ratio > 0.5:
            score += 0.02
            reasons.append(f"Alta rotación de capital: {vol_liq_ratio:.2f}x")

    # 4. Resolución próxima (catalizador de volatilidad) — solo suma como bonus
    if days_to_resolution is not None:
        if 1 <= days_to_resolution <= 7:
            score += 0.02
            reasons.append(f"Resolución inminente: {days_to_resolution:.1f} días")

    if score < min_score:
        return None

    # Determinar dirección: solo si hay momentum real. Sin eso no hay
    # fundamento para elegir un lado — antes acá había un fallback que
    # apostaba en contra del precio más caro sin ninguna base real.
    #
    # AUDITORÍA (03/09/2026): antes esto pedía apenas 0.02 (2%) de momentum
    # para elegir dirección -- por debajo incluso del viejo umbral "fuerte"
    # de 0.03. Eso permitía que una señal se armara casi enteramente sobre
    # ineficiencia de precio (factor 1) con un momentum apenas por encima
    # del ruido decidiendo el lado, sin que ese momentum aportara nada real
    # al score. Se sube al mismo umbral que ahora cuenta como "momentum
    # fuerte" (MOMENTUM_THRESHOLD) para que la dirección se elija con el
    # mismo nivel de convicción que exige el resto del motor.
    if not (momentum_data and abs(momentum_data["momentum"]) > MOMENTUM_THRESHOLD):
        return None
    direction = "YES" if momentum_data["momentum"] > 0 else "NO"

    confidence = max(1, min(5, round(score * 20)))

    # Plan de salida sugerido: no hace falta llegar a la resolución del mercado
    # para ganar — como cualquier libro de órdenes, se puede vender la acción
    # antes si el precio se mueve a favor. stop/target usan la volatilidad del
    # historial de precios (mismo principio que ATR_STOP_MULT/MIN_RR en cripto).
    entry_price = market["yes_price"] if direction == "YES" else market["no_price"]
    volatility = momentum_data["volatility"]
    trade_plan = None
    if volatility > 0:
        # AUDITORÍA (03/09/2026, pedido de cortar pérdidas más rápido —
        # usuario reportó señales con pérdidas de 60% hasta 100%):
        #
        # `volatility` es un desvío estándar de RETORNOS relativos (ver
        # analyze_probability_momentum: cada return ya es (p1-p0)/p0, un
        # porcentaje sin unidades de precio) -- pero acá se restaba
        # directamente de entry_price como si ya fuera una distancia de
        # precio absoluta. Eso funciona más o menos por casualidad cuando
        # entry_price ronda 1.0 (ahí % relativo ≈ delta absoluto), pero se
        # rompe fuerte en entradas baratas: con entry=0.05 y una
        # volatilidad relativa de apenas 10%, el cálculo viejo daba
        # stop_distance=0.10*3=0.30 -- más que el precio entero de
        # entrada -- y el clamp `max(0.01, entry - stop_distance)` lo
        # aplastaba contra el piso de $0.01, es decir, un stop que de
        # entrada ya implicaba ~80% de pérdida, y si el bot no llegaba a
        # detectarlo a tiempo (ver fix en polymarket_track_results.py),
        # terminaba en el 100% real reportado. La distancia de stop ahora
        # se escala por el precio de entrada, así que una volatilidad
        # relativa del 10% en una entrada de $0.05 da un stop de $0.015
        # (30% de pérdida), no $0.30.
        #
        # FIX (17/09/2026, pedido del usuario -- auditoría con
        # check_stop_noise_polymarket.py sobre datos reales, segmentada por
        # tipo de mercado): `volatility` sale de fetch_price_history con
        # interval="1d"/fidelity=60 -- desvío estándar de retornos HORARIOS
        # de las últimas 24h, sin importar cuánto le queda de vida real al
        # mercado. Eso calibra bien una pregunta política que tarda
        # semanas en resolver (65% de esas señales, promedio ~17h abiertas,
        # solo 16.4% de los stops resultaron cortes de más), pero para un
        # partido/esports que arranca y termina en 2-4h, usar la
        # volatilidad horaria de un día ENTERO (con 20+ horas donde el
        # mercado ni se movía) subestima el ruido real por unidad de
        # tiempo -- resultado medido: 26.7% de falsos cortes en deportes
        # moneyline, 39.1% en esports, contra apenas 3-5% en cripto/clima
        # (que sí tienen stop calibrado a su propia escala temporal). Se
        # ensancha el stop cuando quedan menos de 24h para resolver,
        # escalando por raíz cuadrada del tiempo restante (supuesto
        # estándar de que la volatilidad escala con sqrt(tiempo) -- mismo
        # principio que ATR_STOP_MULT en cripto, adaptado acá al tiempo de
        # vida del mercado en vez de al indicador de precio). Tope en 2x
        # para no ensanchar sin límite en mercados que resuelven en
        # minutos -- MAX_STOP_LOSS_PCT más abajo sigue siendo el techo
        # final de todas formas.
        effective_stop_vol_mult = stop_vol_mult
        if days_to_resolution is not None:
            hours_to_resolution = days_to_resolution * 24.0
            if 0 < hours_to_resolution < 24:
                widen_factor = min(2.0, (24.0 / hours_to_resolution) ** 0.5)
                effective_stop_vol_mult = stop_vol_mult * widen_factor
        stop_distance = entry_price * volatility * effective_stop_vol_mult

        # AUDITORÍA (03/09/2026): además del fix de unidades de arriba, se
        # agrega un techo duro a cuánto puede perder un solo trade según el
        # plan sugerido -- una volatilidad puntual inusualmente alta en el
        # historial reciente ya no puede generar un stop_distance gigante.
        # Con MAX_STOP_LOSS_PCT=0.35, ningún trade queda planeado para
        # perder más del 35% de la entrada si el stop se ejecuta a tiempo
        # (ver también el fix de detección de stop en
        # polymarket_track_results.py, que es lo que ahora garantiza que
        # se llegue a intentar salir en ese nivel en vez de recién
        # enterarse al resolver el mercado).
        MAX_STOP_LOSS_PCT = 0.35
        stop_distance = min(stop_distance, entry_price * MAX_STOP_LOSS_PCT)
        target_distance = stop_distance * target_rr
        trade_plan = {
            "entry": round(entry_price, 3),
            "target": round(min(0.99, entry_price + target_distance), 3),
            "stop": round(max(0.01, entry_price - stop_distance), 3),
        }
    
    return {
        "type": "POLYMARKET_SIGNAL",
        "direction": direction,
        "confidence": confidence,
        "score": score,
        "reasons": reasons,
        "market": {
            "question": market["question"],
            "condition_id": market["condition_id"],
            "yes_price": market["yes_price"],
            "no_price": market["no_price"],
            "yes_label": market.get("yes_label", "Sí"),
            "no_label": market.get("no_label", "No"),
            "volume_24h": market["volume_24h"],
            "liquidity": market["liquidity"],
            "days_to_resolution": days_to_resolution,
            "url": market.get("url"),
        },
        "momentum": momentum_data,
        "inefficiency": inefficiency_data,
        "trade_plan": trade_plan,
    }


def compute_opportunity_score(signal, config):
    """
    Score compuesto 0-100 para RANKEAR señales de Polymarket dentro de un
    mismo ciclo, en vez de ordenar solo por el `score` crudo de
    generate_polymarket_signal() (que mide fuerza de ineficiencia/momentum,
    pero no dice nada de cuánta plata hay detrás para ejecutar esa entrada,
    ni de si el timing es razonable). No reemplaza a POLYMARKET_MIN_SCORE/
    POLYMARKET_MIN_CONFIDENCE -- esos siguen siendo el piso que decide si
    una señal existe. Esto decide CUÁL de las que ya pasaron el piso se
    manda cuando hay más de una candidata en el ciclo (ver
    MAX_SIGNALS_PER_CYCLE=1 en polymarket_main.py).

    Inspirado en el scoring del Opportunity Finder de CloddsBot
    (docs/OPPORTUNITY_FINDER.md): Edge 35% + Liquidez 25% + Confianza 25%
    + Ejecución 15%, con las mismas penalizaciones de liquidez/confianza
    floja. Adaptado a los datos que ya produce este motor -- no agrega
    ningún fetch de red nuevo.

    AUDITORÍA (15/09/2026): igual que combine_components() en
    mlb_signal_engine.py, se centraliza acá como única fuente para que
    run_polymarket_cycle() y run_polymarket_cycle_serverless() (dos
    codepaths separados en polymarket_main.py) no dupliquen la matemática.
    """
    m = signal["market"]

    # 1. Edge (0-35): normaliza el score crudo del motor contra un techo de
    # referencia configurable (POLYMARKET_EDGE_SCORE_REF) en vez de un
    # rango fijo -- el score no tiene un máximo natural, así que "35/35"
    # significa "score al nivel de una señal sólida", no "score máximo
    # posible".
    edge_ref = getattr(config, "POLYMARKET_EDGE_SCORE_REF", 0.15)
    edge_score = min(signal["score"] / edge_ref, 1.0) * 35 if edge_ref > 0 else 0.0

    # 2. Liquidez (0-25): agregada del mercado (yes+no del book de Gamma),
    # contra un techo de referencia (POLYMARKET_LIQUIDITY_SCORE_REF) -- a
    # partir de cierto punto más liquidez no cambia la ejecución real de
    # un trade de este tamaño.
    liq_ref = getattr(config, "POLYMARKET_LIQUIDITY_SCORE_REF", 20000.0)
    liquidity_score = min(m["liquidity"] / liq_ref, 1.0) * 25 if liq_ref > 0 else 0.0

    # 3. Confianza (0-25): la confianza 1-5 que ya calcula el motor
    # (round(score*20), clamp 1-5) normalizada a 0-1.
    confidence_score = (signal["confidence"] / 5.0) * 25

    # 4. Ejecución (0-15): penaliza poca rotación de capital real detrás
    # del precio (vol_24h/liquidez bajo) y resolución demasiado inminente
    # (menos de 6 horas -- riesgo de no alcanzar a verificar el book real
    # ni a salir a tiempo si hace falta, ver verify_entry_against_book()).
    execution_score = 15.0
    vol_liq_ratio = (m["volume_24h"] / m["liquidity"]) if m["liquidity"] > 0 else 0.0
    if vol_liq_ratio < 0.1:
        execution_score -= 5.0
    days = m.get("days_to_resolution")
    if days is not None and days < 0.25:
        execution_score -= 5.0
    execution_score = max(0.0, execution_score)

    # Penalizaciones: liquidez apenas por encima del piso configurado
    # (POLYMARKET_MIN_LIQUIDITY ya la dejó pasar, pero sigue siendo un book
    # fino) o confianza en el extremo bajo del rango que ya pasó el filtro.
    penalty = 0.0
    min_liq = getattr(config, "POLYMARKET_MIN_LIQUIDITY", 5000.0)
    if m["liquidity"] < min_liq * 1.5:
        penalty += 3.0
    if signal["confidence"] < 3:
        penalty += 3.0

    total = edge_score + liquidity_score + confidence_score + execution_score - penalty
    total = max(0.0, min(100.0, total))

    return {
        "opportunity_score": round(total, 1),
        "breakdown": {
            "edge": round(edge_score, 1),
            "liquidity": round(liquidity_score, 1),
            "confidence": round(confidence_score, 1),
            "execution": round(execution_score, 1),
            "penalty": round(penalty, 1),
        },
    }


# Margen del prefiltro temprano: el precio de Gamma es el ÚLTIMO PRECIO OPERADO y el ask
# real suele diferir unos centavos; solo se descarta antes de pedir el libro lo que
# está claramente por debajo del piso (la decisión final se toma con el ask real).
EARLY_ENTRY_FLOOR_MARGIN = 0.03


def entry_below_floor(entry, config, margin=0.0):
    """True si `entry` queda por debajo del piso POLYMARKET_MIN_ENTRY_PRICE (menos `margin`)."""
    floor = getattr(config, "POLYMARKET_MIN_ENTRY_PRICE", 0.0) or 0.0
    return floor > 0 and entry is not None and entry < floor - margin


def verify_entry_against_book(signal, snapshot, config):
    """Recalcula el trade_plan de una señal ya generada contra el book real
    (bids/asks reales de ESE token) en vez de dejarlo anclado al
    yes_price/no_price de Gamma (outcomePrices) usado en generate_polymarket_signal
    -- que es el ÚLTIMO PRECIO OPERADO, no lo que cuesta comprar ahora.

    AUDITORÍA (04/09/2026, mismo defecto estructural encontrado y corregido
    en weather_signal_engine.py): el piso de liquidez AGREGADA del mercado
    (POLYMARKET_MIN_LIQUIDITY, $5,000, sumando ambos lados del book de
    Gamma) reduce el riesgo de operar contra un precio muy viejo, pero no
    lo elimina -- un book desbalanceado (mucha profundidad de un lado,
    casi nada del lado que el bot realmente va a comprar) puede pasar ese
    piso agregado sin que haya liquidez real detrás de ESE token puntual.
    Esta función es la misma verificación de último paso que ya se aplica
    en clima, adaptada acá: recibe el snapshot ya obtenido vía
    client.fetch_order_book_snapshot(token_id) (I/O queda en el
    orquestador, este motor sigue sin tocar la red) y devuelve una copia
    de `signal` con trade_plan y market[yes_price/no_price] reanclados al
    ask real -- o None si no se puede confirmar (sin book, o liquidez del
    token puntual por debajo de POLYMARKET_MIN_ENTRY_LIQUIDITY), en cuyo
    caso el llamador debe descartar la señal en vez de mandarla con un
    precio sin confirmar."""
    if not signal.get("trade_plan") or not snapshot or snapshot.get("best_ask") is None:
        return None
    min_liquidity = getattr(config, "POLYMARKET_MIN_ENTRY_LIQUIDITY", 500.0)
    real_liquidity = snapshot.get("liquidity") or 0.0
    if real_liquidity < min_liquidity:
        return None

    tp = signal["trade_plan"]
    old_entry = tp["entry"]
    if old_entry <= 0:
        return None
    # Se preservan las distancias RELATIVAS de stop/target (ya pasaron por
    # el fix de unidades y el techo MAX_STOP_LOSS_PCT del 03/09/2026 al
    # generarse) y se reanclan al precio real, en vez de recalcular todo
    # de cero acá.
    stop_pct = (old_entry - tp["stop"]) / old_entry
    target_pct = (tp["target"] - old_entry) / old_entry

    real_entry = snapshot["best_ask"]
    # NUEVO (19/12/2026): piso de precio de entrada sobre el ask REAL (ver
    # Config.POLYMARKET_MIN_ENTRY_PRICE). Devuelve None = descartar, igual que la
    # falta de liquidez, para que los dos orquestadores lo traten sin cambios.
    if entry_below_floor(real_entry, config):
        return None
    verified = dict(signal)
    verified["trade_plan"] = {
        "entry": round(real_entry, 3),
        "target": round(min(0.99, real_entry * (1 + target_pct)), 3),
        "stop": round(max(0.01, real_entry * (1 - stop_pct)), 3),
    }
    verified["market"] = dict(signal["market"])
    if signal["direction"] == "YES":
        verified["market"]["yes_price"] = real_entry
    else:
        verified["market"]["no_price"] = real_entry
    verified["price_source"] = "book_real"
    return verified
