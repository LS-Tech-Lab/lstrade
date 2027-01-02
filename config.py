"""
Configuración central de Trader IA 24/7.
"""
import json
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# FIX (06/09/2026): default de POLYMARKET_EXCLUDED_CATEGORIES leído del
# mismo JSON que ya es fuente única de las reglas de categorización (ver
# dashboard/polymarket_categories.json) -- antes este string vivía
# hardcodeado acá Y por separado en dashboard/app/api/data/route.js, y ya
# se habían desincronizado una vez (route.js se había quedado sin
# "Clima"). Si por lo que sea el JSON no se puede leer (ej. build sin ese
# archivo presente), cae al mismo string de siempre como fallback.
def _default_excluded_categories():
    try:
        path = Path(__file__).resolve().parent / "dashboard" / "polymarket_categories.json"
        with open(path, encoding="utf-8") as f:
            return ",".join(json.load(f)["excluded"])
    except Exception:
        return "Política / geopolítica,Redes sociales / figuras públicas,Otros / sin clasificar,Cripto — objetivo de precio,Clima"

def _bool(name, default=False):
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")

def _float(name, default):
    val = os.getenv(name)
    return float(val) if val not in (None, "") else default

def _int(name, default):
    val = os.getenv(name)
    return int(val) if val not in (None, "") else default

class Config:
    EXCHANGE_ID = os.getenv("EXCHANGE_ID", "binance")
    API_KEY = os.getenv("API_KEY", "")
    API_SECRET = os.getenv("API_SECRET", "")
    API_PASSWORD = os.getenv("API_PASSWORD", "")
    # NUEVO: ccxt sin `timeout` explícito espera hasta su default (10s) POR
    # CADA request HTTP individual — y fetch_ohlcv() dispara un load_markets()
    # implícito la primera vez que se usa en el proceso (ver exchange_client.py),
    # que en serverless es SIEMPRE la primera vez, porque cada invocación
    # arranca un proceso nuevo sin caché entre ciclos. Con 2+ símbolos, eso es
    # load_markets() + N×fetch_ohlcv(), cada uno pudiendo tardar hasta el
    # default — fácil de exceder el maxDuration de Vercel sin que ninguna
    # request individual "esté mal", solo que se van sumando. Bajar esto
    # fuerza que una request lenta falle rápido (se loguea en `errors` y se
    # sigue con el próximo símbolo) en vez de colgar todo el ciclo.
    EXCHANGE_TIMEOUT_MS = _int("EXCHANGE_TIMEOUT_MS", 8000)

    SYMBOLS = [s.strip() for s in os.getenv("SYMBOLS", "BTC/USDT,ETH/USDT").split(",") if s.strip()]

    # NUEVO (01/10/2026, pedido del usuario): acciones tokenizadas en spot
    # (OKX "Acciones" > Spot, pares tipo xMU/USDT). Van en su propia lista
    # para no mezclarlas con cripto: vacía por default = el bot se comporta
    # exactamente igual que antes. Los nombres deben ser EXACTAMENTE como los
    # lista ccxt (correr list_okx_stocks.py para verlos).
    # - Spread: los libros de acciones tokenizadas son más finos que BTC/ETH,
    #   por eso tienen su propio tope (STOCK_MAX_SPREAD_PCT).
    # - Sesgo BTC: una acción no sigue a BTC, así que por default no se le
    #   aplica el filtro btc_bias (STOCK_USE_BTC_BIAS=true para activarlo).
    STOCK_SYMBOLS = [s.strip() for s in os.getenv("STOCK_SYMBOLS", "").split(",") if s.strip()]
    STOCK_MAX_SPREAD_PCT = _float("STOCK_MAX_SPREAD_PCT", 1.0)
    STOCK_USE_BTC_BIAS = _bool("STOCK_USE_BTC_BIAS", False)

    @classmethod
    def all_symbols(cls):
        """Cripto + acciones, sin duplicados, en ese orden."""
        return list(dict.fromkeys(list(cls.SYMBOLS) + list(cls.STOCK_SYMBOLS)))

    @classmethod
    def is_stock(cls, symbol):
        return symbol.upper() in {s.upper() for s in cls.STOCK_SYMBOLS}

    @classmethod
    def max_spread_for(cls, symbol):
        return cls.STOCK_MAX_SPREAD_PCT if cls.is_stock(symbol) else cls.MAX_SPREAD_PCT
    TIMEFRAME = os.getenv("TIMEFRAME", "1h")
    CANDLE_LIMIT = _int("CANDLE_LIMIT", 100)

    RISK_PCT_PER_TRADE = _float("RISK_PCT_PER_TRADE", 0.5)  # Guardián: riesgo máx ~0,5% por orden
    MAX_EXPOSURE_PCT = _float("MAX_EXPOSURE_PCT", 20.0)
    MAX_DRAWDOWN_PCT = _float("MAX_DRAWDOWN_PCT", 8.0)
    # NUEVO (15/09/2026, pedido del usuario): antes MAX_DRAWDOWN_PCT
    # comparaba contra el equity MÁXIMO HISTÓRICO (peak_equity(), sin
    # ventana de tiempo) -- una vez que el drawdown cruzaba el 8%, el bot
    # quedaba trabado para siempre: la única forma de bajar el drawdown es
    # que el equity suba, y la única forma de que el equity suba es
    # cerrando un trade ganador, pero abrir un trade nuevo estaba
    # bloqueado por este mismo check (confirmado en vivo: 41.5h sin
    # abrir ni cerrar nada, drawdown congelado en 8.53%). Con esta
    # ventana, el "peak" contra el que se mide el drawdown es el máximo
    # de los últimos N días -- si no hay trades ganadores que lo superen,
    # el peak antiguo eventualmente queda fuera de la ventana y el
    # drawdown se diluye solo con el paso del tiempo, sin necesitar un
    # trade ganador para destrabar el check. No afecta al circuit breaker
    # real (MAX_DRAWDOWN_KILL_PCT) -- ese sigue midiendo contra el
    # máximo histórico a propósito (ver update_equity_and_check_kill_switch
    # en risk_manager.py).
    MAX_DRAWDOWN_WINDOW_DAYS = _float("MAX_DRAWDOWN_WINDOW_DAYS", 7.0)
    MAX_DRAWDOWN_KILL_PCT = _float("MAX_DRAWDOWN_KILL_PCT", 15.0)
    # NUEVO (15/09/2026, pedido del usuario): el gate de drawdown en
    # risk_manager.check() era binario -- por debajo de MAX_DRAWDOWN_PCT
    # operaba a tamaño normal, por encima bloqueaba TODO hasta que el peak
    # de la ventana (MAX_DRAWDOWN_WINDOW_DAYS) decayera solo con el paso
    # del tiempo. Como el equity de cripto está aislado de los otros
    # módulos (Polymarket/MLB/clima no lo alimentan), esa espera podía ser
    # de más de un día sin que el bot operara nada en cripto mientras
    # tanto. Reemplazado por un throttle continuo: entre
    # DRAWDOWN_THROTTLE_START_PCT y MAX_DRAWDOWN_PCT el tamaño de posición
    # se reduce linealmente hasta un piso de DRAWDOWN_MIN_RISK_MULT (nunca
    # llega a cero, así que el trade sigue pudiendo abrirse, solo que más
    # chico) en vez de bloquear del todo. El circuit breaker real
    # (MAX_DRAWDOWN_KILL_PCT, contra el máximo histórico) sigue siendo el
    # freno duro, sin cambios.
    DRAWDOWN_THROTTLE_START_PCT = _float("DRAWDOWN_THROTTLE_START_PCT", 4.0)
    DRAWDOWN_MIN_RISK_MULT = _float("DRAWDOWN_MIN_RISK_MULT", 0.20)
    MAX_VOLATILITY_PCT = _float("MAX_VOLATILITY_PCT", 4.0)
    ATR_STOP_MULT = _float("ATR_STOP_MULT", 1.5)
    MIN_RR = _float("MIN_RR", 1.8)

    # NUEVO: ATR_STOP_MULT adaptativo por régimen de volatilidad. Antes era un
    # número fijo sin importar si el mercado está calmo o violento — eso hace
    # que en regímenes de alta volatilidad el stop quede relativamente
    # "angosto" (más probabilidad de que lo saque el ruido) y en regímenes
    # calmos quede relativamente "ancho" (peor RR real del que parece). Con
    # ADAPTIVE_ATR_STOP=true, el múltiplo escala según qué tan alta esté la
    # volatilidad reciente (signal["volatility"], en %) respecto a
    # ATR_STOP_VOL_REF_PCT, entre ATR_STOP_MULT_MIN y ATR_STOP_MULT_MAX.
    # AUDITORÍA (08/09/2026): default cambiado de False a True. Estaba
    # implementado desde hace rato (risk_manager.adaptive_atr_stop_mult) pero
    # nunca se activó -- con stop fijo, en volatilidad alta el stop queda
    # relativamente angosto (más fácil que lo saque el ruido) y en calma
    # queda relativamente ancho. Se puede volver a False por env var si al
    # medir con analyze_crypto_setups.py resulta que empeora el win rate.
    ADAPTIVE_ATR_STOP = _bool("ADAPTIVE_ATR_STOP", True)
    ATR_STOP_VOL_REF_PCT = _float("ATR_STOP_VOL_REF_PCT", 1.0)
    ATR_STOP_MULT_MIN = _float("ATR_STOP_MULT_MIN", 1.0)
    ATR_STOP_MULT_MAX = _float("ATR_STOP_MULT_MAX", 2.5)

    # NUEVO (15/09/2026, investigación sobre CloddsBot -- src/risk/volatility.ts):
    # régimen de volatilidad que escala el TAMAÑO de la posición, distinto
    # de ADAPTIVE_ATR_STOP de arriba (que solo cambia el ANCHO del stop).
    # Usa la misma métrica vol_pct que ya compara MAX_VOLATILITY_PCT (no un
    # stddev normalizado aparte) -- los umbrales quedan deliberadamente por
    # debajo de MAX_VOLATILITY_PCT (4.0% default) para dar un degradado de
    # tamaño antes del bloqueo duro, en vez de pasar de tamaño completo a
    # bloqueo total de un salto (mismo principio que ya llevó a reemplazar
    # el bloqueo binario de drawdown por un throttle continuo, ver
    # DRAWDOWN_THROTTLE_START_PCT). Se aplica multiplicado con
    # drawdown_risk_mult en risk_manager.check() -- ver volatility_regime()
    # ahí. Punto de partida sin validar todavía contra resultados reales.
    VOL_REGIME_LOW_PCT = _float("VOL_REGIME_LOW_PCT", 0.5)
    VOL_REGIME_HIGH_PCT = _float("VOL_REGIME_HIGH_PCT", 1.5)
    VOL_REGIME_EXTREME_PCT = _float("VOL_REGIME_EXTREME_PCT", 3.0)
    VOL_REGIME_MULT_LOW = _float("VOL_REGIME_MULT_LOW", 1.2)
    VOL_REGIME_MULT_NORMAL = _float("VOL_REGIME_MULT_NORMAL", 1.0)
    VOL_REGIME_MULT_HIGH = _float("VOL_REGIME_MULT_HIGH", 0.5)
    VOL_REGIME_MULT_EXTREME = _float("VOL_REGIME_MULT_EXTREME", 0.25)

    # NUEVO (15/09/2026, misma investigación -- src/risk/var.ts): VaR/CVaR
    # históricos de cripto sobre los últimos VAR_LOOKBACK_TRADES retornos %
    # entre snapshots consecutivos de equity_history (module="crypto", uno
    # por trade cerrado -- ver Database.recent_equity_returns()).
    # Puramente INFORMATIVO por ahora (aparece en risk_report y en la
    # bitácora, no bloquea ningún trade) -- no hay todavía evidencia de qué
    # techo tendría sentido real, mismo criterio de "punto de partida" que
    # el resto de los umbrales de este archivo.
    VAR_CONFIDENCE = _float("VAR_CONFIDENCE", 0.95)
    VAR_LOOKBACK_TRADES = _int("VAR_LOOKBACK_TRADES", 100)

    # AUDITORÍA (08/09/2026): antes generate_signal() se llamaba desde
    # app.py/main.py sin pasar min_score, así que cripto corría siempre con
    # el default hardcodeado de la función (0.03, signal_engine.py) sin
    # ningún knob para subirlo -- a diferencia de Polymarket, que ya tenía
    # POLYMARKET_MIN_SCORE configurable. Se centraliza acá y se sube el
    # default a 0.05 para filtrar los setups al límite que hoy pasan
    # raspando (con 34.4% de win rate real reportado y RR=1.8, cualquier
    # setup marginal pesa proporcionalmente más).
    CRYPTO_MIN_SCORE = _float("CRYPTO_MIN_SCORE", 0.035)
    # REVERSION suele ser ruido en 1h; off por defecto mejora acierto
    CRYPTO_ALLOW_REVERSION = _bool("CRYPTO_ALLOW_REVERSION", False)
    # 02/01/2027: RUPTURA sumaba -15R en 43 operaciones cerradas.
    CRYPTO_ALLOW_RUPTURA = _bool("CRYPTO_ALLOW_RUPTURA", False)
    CRYPTO_MIN_VOLUME_RATIO = _float("CRYPTO_MIN_VOLUME_RATIO", 1.0)

    # NUEVO (08/09/2026): antes hardcodeado en position_manager.py -- el
    # trailing movía el stop a breakeven recién a 1.0 ATR de ganancia y
    # perseguía a 1.5 ATR detrás del precio. TRAIL_ATR_MULT más chico
    # protege antes las ganancias ya hechas (menos trades que vuelven a
    # breakeven o pérdida después de haber estado en verde), a costa de
    # cortar antes algunos trades que hubieran seguido corriendo.
    TRAIL_BREAKEVEN_ATR_MULT = _float("TRAIL_BREAKEVEN_ATR_MULT", 1.0)
    TRAIL_ATR_MULT = _float("TRAIL_ATR_MULT", 1.2)

    # NUEVO (17/09/2026, pedido del usuario -- "¿no podría ser un valor no
    # fijo, que lo analice según el movimiento que lleve?"): auditoría con
    # check_stop_noise.py (ventana 24h) mostró que 8 de 43 stops puros
    # (18.6%) hubieran llegado igual al target si el trailing les daba más
    # margen, y otros 11 se quedaron a mitad de camino (0.86R a 2.37R de
    # ganancia real después del stop, sin llegar al 1.8R completo) -- en
    # ambos casos son trades que YA venían corriendo bien cuando el
    # trailing fijo de 1.2 ATR los sacó con una sacudida normal. En vez de
    # ensanchar TRAIL_ATR_MULT para todos los trades (lo que también
    # dejaría correr más a los que sí se estaban por dar vuelta de verdad),
    # el trailing ahora se ensancha progresivamente según cuántos ATR de
    # ganancia ya lleva el trade -- mismo principio que un "chandelier
    # stop": a un trade que recién pasó breakeven se le sigue dando el
    # mismo margen de siempre (TRAIL_ATR_MULT, sin cambios para el caso
    # común), pero a uno que ya corrió varios ATR a favor se le da más
    # espacio para respirar, porque una sacudida de esa magnitud es
    # proporcionalmente más normal en un movimiento que ya se demostró
    # fuerte. TRAIL_ATR_MULT_MAX pone un techo para no aflojar sin límite
    # en una racha excepcional. Ver _trailing_mult() en position_manager.py.
    TRAIL_ATR_MULT_GROWTH = _float("TRAIL_ATR_MULT_GROWTH", 0.4)
    TRAIL_ATR_MULT_MAX = _float("TRAIL_ATR_MULT_MAX", 2.5)
    
    # NUEVO: Filtro de Spread/Liquidez
    MAX_SPREAD_PCT = _float("MAX_SPREAD_PCT", 0.5)  # Máximo 0.5% de diferencia entre bid y ask

    # NUEVO: Límite de exposición correlacionada — máximo de posiciones abiertas
    # simultáneas en la MISMA dirección (LONG o SHORT). MAX_EXPOSURE_PCT ya
    # limita el % de equity comprometido, pero no distingue si esas posiciones
    # están correlacionadas (varias altcoins moviéndose junto con BTC son, en
    # la práctica, una sola apuesta direccional concentrada).
    # CAMBIO (16/12/2026): default 5 -> 2. El halt del 23/11 vino de 6 stops LONG
    # seguidos con 4-5 posiciones correlacionadas abiertas a la vez (~5% del
    # equity apostado a la misma dirección). Si en el entorno (Vercel) existe
    # MAX_CORRELATED_POSITIONS, esa variable tiene prioridad sobre este default.
    MAX_CORRELATED_POSITIONS = _int("MAX_CORRELATED_POSITIONS", 2)
    # NUEVO (19/12/2026, auditoría de números): tope de aperturas nuevas por día UTC (0 = sin tope).
    # Sobre las 92 operaciones del 3/10 al 23/11, el 72% de la pérdida (-17.5R de -24.3R) vino de
    # 14 días "de ráfaga" con 3 o más LONG casi simultáneos (alts que caen juntas). Con un tope de
    # 2 por día el mismo historial habría dado +2.3R en lugar de -24.3R. Es un cálculo a posteriori
    # con muestra chica: se activa como medida de contención y se revalida tras 50 operaciones nuevas.
    # (Se probó también una pausa tras 2 pérdidas seguidas y NO se implementó: habría bloqueado 28
    # operaciones que sumaron +3.2R.)
    CRYPTO_MAX_NEW_ENTRIES_PER_DAY = _int("CRYPTO_MAX_NEW_ENTRIES_PER_DAY", 10)

    # Auditoría cripto 28/12/2026 — calidad de dato y coste (marco Datos/Explorador).
    CRYPTO_ROUND_TRIP_COST = _float("CRYPTO_ROUND_TRIP_COST", 0.002)  # ~0,1% por lado
    CRYPTO_MAD_LIMIT = _float("CRYPTO_MAD_LIMIT", 3.5)               # rareza MAD del último retorno
    CRYPTO_PRICE_MAX_AGE_S = _float("CRYPTO_PRICE_MAX_AGE_S", 60)    # Guardián: precio <60s
    CRYPTO_MAX_DAILY_LOSS_PCT = _float("CRYPTO_MAX_DAILY_LOSS_PCT", 2.0)  # Guardián: pérdida del día <2%

    # --- Mesa de trading (Datos / Volatilidad / Guardián / Ejecución) 01/2027 ---
    # Datos: ticker vs último close de vela; si difieren más de esto, no operar
    CRYPTO_TICK_VS_CANDLE_MAX_PCT = _float("CRYPTO_TICK_VS_CANDLE_MAX_PCT", 0.5)
    # Guardián: riesgo abierto total (suma risk_amount de open_trades) vs equity
    CRYPTO_MAX_OPEN_RISK_PCT = _float("CRYPTO_MAX_OPEN_RISK_PCT", 3.0)
    # Volatilidad: tamaño ∝ target / vol actual (topea en 100%)
    CRYPTO_TARGET_VOL_PCT = _float("CRYPTO_TARGET_VOL_PCT", 1.0)
    CRYPTO_USE_TARGET_VOL_SIZING = _bool("CRYPTO_USE_TARGET_VOL_SIZING", True)
    # Ejecución: no ocupar más del X% del volumen de la última vela (si se conoce)
    CRYPTO_MAX_ORDER_BAR_VOL_FRAC = _float("CRYPTO_MAX_ORDER_BAR_VOL_FRAC", 0.01)



    LIVE_TRADING = _bool("LIVE_TRADING", False)
    AUTO_EXECUTE = _bool("AUTO_EXECUTE", False)
    ORDER_TYPE = os.getenv("ORDER_TYPE", "market")

    # NUEVO (activación OKX live, 20/09/2026): permite correr contra el
    # demo trading del exchange (misma API real, sin plata real) antes de
    # pasar a producción. ccxt expone set_sandbox_mode() para esto; OKX en
    # particular lo implementa vía el header x-simulated-trading:1, así
    # que basta con este flag genérico para cualquier exchange soportado
    # por ccxt, no solo OKX. Default False para no cambiar el comportamiento
    # de nadie que ya esté corriendo en real o en papel.
    EXCHANGE_SANDBOX = _bool("EXCHANGE_SANDBOX", False)

    # NUEVO (activación OKX live, 20/09/2026): signal_engine.py genera
    # señales LONG y SHORT indistintamente, pero una cuenta OKX *spot*
    # (sin margin/futuros habilitado) no puede vender un activo que no
    # tiene -- una señal SHORT ejecutada ahí falla o, si la cuenta sí
    # tiene margin habilitado sin que se haya decidido a propósito, abre
    # una posición apalancada no planeada. Default False (spot-only) hasta
    # que se confirme explícitamente que la cuenta soporta short selling.
    ALLOW_SHORT = _bool("ALLOW_SHORT", False)

    # Exchanges ccxt que exigen passphrase (API_PASSWORD) además de
    # key/secret -- OKX es el caso que nos ocupa, pero se deja la lista
    # abierta para no repetir este bug con otro exchange más adelante.
    _EXCHANGES_REQUIRING_PASSWORD = {"okx", "kucoin", "kucoinfutures", "bitget"}

    LOOP_INTERVAL_SECONDS = _int("LOOP_INTERVAL_SECONDS", 300)
    DB_PATH = os.getenv("DB_PATH", "trader_ia_247.db")

    # Horas mínimas antes de reavisar la misma señal de Polymarket si no cambió
    # de dirección ni subió de score de forma relevante (evita spam en Telegram)
    POLYMARKET_RESEND_COOLDOWN_HOURS = _float("POLYMARKET_RESEND_COOLDOWN_HOURS", 6.0)

    # Plan de salida sugerido para señales de Polymarket: mismo principio que
    # ATR_STOP_MULT/MIN_RR del módulo cripto, pero usando la volatilidad del
    # historial de precios de Polymarket en vez de ATR. Sin validar todavía
    # contra resultados reales — punto de partida, no un valor probado.
    POLYMARKET_STOP_VOL_MULT = _float("POLYMARKET_STOP_VOL_MULT", 3.0)
    POLYMARKET_TARGET_RR = _float("POLYMARKET_TARGET_RR", 1.5)

    # AUDITORÍA (03/09/2026, fix de polymarket_backtest.py): score mínimo
    # para que generate_polymarket_signal() devuelva señal. Antes vivía solo
    # como el default hardcodeado 0.06 dentro de la firma de la función
    # (nunca pasado explícito desde polymarket_main.py) mientras
    # polymarket_backtest.py pasaba un 0.03 propio hardcodeado -- dos
    # valores distintos sin que nada lo hiciera evidente, así que el
    # backtest terminaba midiendo una estrategia más permisiva que la que
    # corre en vivo. Se saca a config como única fuente para que ambos
    # coincidan siempre, igual que ya se hace con STOP_VOL_MULT/TARGET_RR
    # arriba y con POLYMARKET_MIN_CONFIDENCE más abajo.
    POLYMARKET_MIN_SCORE = _float("POLYMARKET_MIN_SCORE", 0.06)

    # AUDITORÍA (03/09/2026, pedido de reducir volumen y subir calidad):
    # $1,000 de liquidez era el piso hardcodeado en polymarket_main.py desde
    # el principio, sin revisar. Un book tan fino no solo tiene más riesgo
    # de slippage al ejecutar, también es más fácil que el precio se mueva
    # 2-5% con muy poco volumen real detrás -- exactamente el tipo de
    # "momentum" que generate_polymarket_signal ahora exige como factor
    # primario. Subir el piso de liquidez reduce candidatos ruidosos antes
    # de que lleguen siquiera al motor de señales.
    POLYMARKET_MIN_LIQUIDITY = _float("POLYMARKET_MIN_LIQUIDITY", 5000.0)

    # NUEVO: categorías de mercado (ver polymarket_categories.py) que no se
    # avisan más — basado en polymarket_backtest.py + analyze_polymarket_categories.py
    # sobre 216 trades reales: "Política / geopolítica" dio profit factor 0.80
    # con n=41 (pierde plata en promedio, muestra suficiente para no ser
    # ruido). El resto de categorías con muestra chica (Deportes/vanity,
    # Macro, IA/tech) todavía no tienen evidencia suficiente para excluirlas
    # — se dejan corriendo para seguir juntando datos.
    #
    # FIX: el string por defecto decía "Política / elecciones", que no
    # coincide con ningún nombre real de polymarket_categories.py (la
    # categoría se llama "Política / geopolítica") — el filtro nunca
    # excluyó nada en producción pese al comentario de arriba.
    #
    # 2026-09-01: agregada "Redes sociales / figuras públicas" — sobre 47
    # señales resueltas en polymarket_signals (Supabase, proyecto lstrade),
    # esa categoría dio 0% win rate y -5.00R en n=5 (todas perdedoras).
    # Muestra chica — sigue siendo la peor categoría del corte por lejos,
    # pero conviene revalidar cuando haya más señales antes de darla por
    # sentado como edge negativo estructural.
    #
    # 2026-09-02: agregada "Otros / sin clasificar" (el fallback de
    # polymarket_categories.py cuando ninguna regla matchea la pregunta).
    # Sobre 104 señales resueltas ese día, esta categoría fue apenas n=2
    # (ambas "stop") — muestra demasiado chica para hablar de edge negativo
    # real, a diferencia de "Redes sociales" arriba. Se excluye igual por
    # costo de oportunidad casi nulo: por definición un mercado que no
    # matcheó ninguna categoría conocida (deportes, esports, cripto, etc.)
    # no tiene un patrón identificable detrás del momentum de precio, así
    # que no hay razón a priori para esperar que la señal generada tenga
    # fundamento. Revisar de nuevo con más muestra si en algún momento se
    # quiere reactivar.
    #
    # 2026-09-02: agregada "Cripto — objetivo de precio". Esta categoría ya
    # está cubierta por el módulo cripto propio (ccxt sobre SYMBOLS, con su
    # propio motor de riesgo/ATR/stop) — dejar pasar además señales de
    # Polymarket sobre el mismo subyacente (ej. "price of Bitcoin above $X")
    # duplica exposición direccional a BTC/ETH sin agregar una fuente de
    # edge distinta. Se excluye por solapamiento de exposición, no porque
    # el corte de resultados ya la muestre negativa.
    # "Clima" excluida (04/09/2026): backtest histórico mostró 25% de win
    # rate y -6.46R en 16 trades para esta categoría en el motor GENÉRICO
    # (ineficiencia de precio + momentum, polymarket_signal_engine.py) --
    # la peor de todas las categorías medidas. Es una vía completamente
    # aparte del módulo dedicado de clima (weather_signal_engine.py, que
    # usa pronóstico NWS/METAR/TAF); esa exclusión no le pega, esa función
    # nunca importa categorize() ni esta lista.
    POLYMARKET_EXCLUDED_CATEGORIES = [
        c.strip() for c in os.getenv(
            "POLYMARKET_EXCLUDED_CATEGORIES",
            _default_excluded_categories(),
        ).split(",") if c.strip()
    ]

    # 2026-09-02: filtro de confianza mínima para avisar una señal de
    # Polymarket. confidence = round(score*20), 1-5 (ver
    # polymarket_signal_engine.py) — confidence=2 corresponde a un score
    # apenas por encima del piso (0.03) de generate_polymarket_signal().
    # Igual que POLYMARKET_STOP_VOL_MULT en su momento: punto de partida
    # sin validar todavía contra resultados reales, porque
    # polymarket_signals no guardaba score/confidence hasta ahora (ver
    # record_polymarket_signal) — no había forma de confirmar con datos
    # reales si las señales de confianza baja rendían peor. Se agregan esas
    # columnas en este mismo cambio para poder revisar esto con evidencia
    # dentro de unos días en vez de a ojo.
    #
    # AUDITORÍA (03/09/2026, pedido de reducir volumen y subir calidad): 3
    # era demasiado permisivo — confidence=3 corresponde a score≈0.15, que
    # con los umbrales viejos de generate_polymarket_signal se alcanzaba con
    # una ineficiencia de precio de apenas 2% (spread normal de book, no
    # necesariamente arbitraje real) o un momentum de sólo 3% en 12 velas
    # (ruido común). Se sube a 4 -- score≈0.175+ -- junto con el
    # endurecimiento de los umbrales primarios en polymarket_signal_engine.py
    # (ver ese archivo), para que pasen menos señales pero con ineficiencia o
    # momentum genuinamente más fuertes que el ruido típico del book.
    POLYMARKET_MIN_CONFIDENCE = _int("POLYMARKET_MIN_CONFIDENCE", 4)

    # NUEVO (15/09/2026): score compuesto de oportunidad (0-100) para
    # RANKEAR señales de Polymarket dentro de un mismo ciclo -- no
    # reemplaza a POLYMARKET_MIN_SCORE/MIN_CONFIDENCE (siguen siendo el
    # piso), solo decide cuál de las señales que ya pasaron el piso se
    # manda cuando hay más de una candidata (MAX_SIGNALS_PER_CYCLE=1 en
    # polymarket_main.py). Inspirado en el Opportunity Finder de CloddsBot
    # (Edge 35% + Liquidez 25% + Confianza 25% + Ejecución 15%) -- ver
    # compute_opportunity_score() en polymarket_signal_engine.py.
    #
    # POLYMARKET_EDGE_SCORE_REF: score crudo (generate_polymarket_signal)
    # que ya satura el componente Edge a 35/35. Referencia: un momentum
    # apenas por encima del umbral (~0.05*1.5=0.075) sumado a una
    # ineficiencia también apenas por encima del umbral (~0.035*2=0.07) ya
    # da ~0.15 -- una señal bien por encima de eso es notablemente más
    # fuerte que el piso mínimo.
    POLYMARKET_EDGE_SCORE_REF = _float("POLYMARKET_EDGE_SCORE_REF", 0.15)

    # POLYMARKET_LIQUIDITY_SCORE_REF: liquidez agregada del mercado que ya
    # satura el componente Liquidez a 25/25 -- por encima de este monto
    # más liquidez no cambia la ejecución real de un trade de este tamaño.
    POLYMARKET_LIQUIDITY_SCORE_REF = _float("POLYMARKET_LIQUIDITY_SCORE_REF", 20000.0)

    # Módulo de análisis de clima (weather_signal_engine.py) — usa fuentes
    # oficiales gratis (NWS + METAR/TAF de aviationweather.gov) para
    # estimar la distribución de probabilidad de la máxima del día y
    # compararla contra los precios de los buckets de Polymarket. Corre
    # separado del ciclo de precio/momentum (/api/weather_cycle en app.py,
    # propio cron externo) porque las llamadas de red que necesita (NWS points +
    # forecast + METAR + TAF por evento) no entran cómodas en el
    # presupuesto de 10s del ciclo principal.
    #
    # DESACTIVADO (22/09/2026): decisión del usuario de apagar el módulo --
    # no estaba mejorando los números (a diferencia de MLB/Polymarket
    # genérico, nunca mostró edge real sostenido) y competía por recursos
    # (tiempo de ciclo, cron-jobs, llamadas de red) con los otros tres
    # módulos activos (cripto, Polymarket genérico, MLB). No es un bug ni
    # un hallazgo de auditoría -- es una decisión de producto. run_weather_cycle()
    # (app.py) respeta este flag y no genera señales nuevas ni consume
    # presupuesto de tiempo/red cuando está en False. run_weather_track_results()
    # (app.py) sigue activo a propósito para resolver limpiamente cualquier
    # señal que haya quedado abierta antes de este cambio -- una vez que no
    # queden señales de clima abiertas, ese endpoint también pasa a ser
    # prácticamente gratis (una sola query a Supabase, sin llamadas de red
    # externas). Para reactivar el módulo: volver este flag a True (o
    # setear WEATHER_ANALYSIS_ENABLED=true en Vercel) y reactivar los
    # cron-jobs de /api/weather_cycle y /api/weather_track_results en
    # cron-job.org.
    WEATHER_ANALYSIS_ENABLED = _bool("WEATHER_ANALYSIS_ENABLED", False)

    # api.weather.gov exige un User-Agent identificable (no un navegador
    # genérico) — poné acá un contacto real (app + email/repo), si no NWS
    # puede empezar a bloquear las requests. Ver
    # https://www.weather.gov/documentation/services-web-api
    WEATHER_USER_AGENT = os.getenv(
        "WEATHER_USER_AGENT", "lstrade-weather-bot/1.0 (contacto no configurado)"
    )

    # Umbral de EV mínimo para avisar un bucket de clima. Más alto que el
    # umbral de precio/momentum a propósito: acá el "edge" depende de un
    # pronóstico meteorológico con error real (±1-2°F típico en el día),
    # no de un patrón de precio — conviene exigir más margen antes de
    # operar. Sin validar todavía contra resultados reales, igual que
    # POLYMARKET_STOP_VOL_MULT en su momento — punto de partida.
    WEATHER_MIN_EV = _float("WEATHER_MIN_EV", 0.15)

    # Piso de precio de mercado para considerar una señal operable (hallazgo
    # 01/09/2026: EV = mi_prob/precio - 1 se dispara a miles de % cuando el
    # precio está pegado al piso de Polymarket, ej. $0.0005 — no porque haya
    # ventaja real, sino porque dividir por casi-cero infla cualquier
    # probabilidad, por chica que sea. Un bucket tan "muerto" para el
    # mercado normalmente tampoco tiene book real detrás. Se descarta como
    # candidato a mejor señal (best_trade) por debajo de este precio, aunque
    # sigue apareciendo en el detalle de buckets del reporte para
    # referencia.
    #
    # AUDITORÍA (03/09/2026, tras 8 fallos de 10 en la primera corrida real):
    # 0.01 NO cumplía el propósito de arriba — es el piso real de precio de
    # Polymarket (ningún book cotiza más barato que $0.01), así que el
    # filtro nunca se activaba y el problema que el comentario describe
    # (EV inflado por dividir casi entre cero) seguía pasando en cada
    # corrida. Se sube a un piso que sí excluye contratos "muertos".
    WEATHER_MIN_PRICE = _float("WEATHER_MIN_PRICE", 0.05)

    # Desvío estándar base (°F) para repartir la masa de probabilidad entre
    # buckets adyacentes — punto de partida de la skill wu-airport-weather
    # ("normalmente ±1-2°F"). Ajustable sin tocar código a medida que se
    # calibre contra resultados reales.
    #
    # AUDITORÍA (03/09/2026): 1.6°F resultó demasiado angosto para un solo
    # día de datos reales — la skill de referencia advierte explícitamente
    # contra "overconfident single-bucket distributions" y exige que el
    # RANGO COMPLETO de confianza limpie el precio (regla de Silver), no
    # solo el punto central. Con sigma tan chico, casi toda la masa de
    # probabilidad caía en 1-2 buckets y generaba EV altos que no
    # sobrevivían al error real de pronóstico del día. Se sube a un valor
    # más conservador mientras se junta historial suficiente para calibrar
    # esto con datos en vez de a ojo.
    WEATHER_BASE_SIGMA_F = _float("WEATHER_BASE_SIGMA_F", 2.4)

    # Forzar una estación ICAO específica en vez de resolverla por el texto
    # del evento (STATION_MAP en weather_signal_engine.py) — útil para
    # debug o para cubrir una ciudad que el mapeo automático todavía no
    # tiene. Cuando se usa, el ajuste por trayectoria matutina asume UTC
    # (no se puede geocodificar sin lat/lon).
    WEATHER_STATION_OVERRIDE = os.getenv("WEATHER_STATION_OVERRIDE", "") or None

    # Horas mínimas antes de reavisar el mismo bucket de clima si el EV no
    # subió lo suficiente — mismo mecanismo que POLYMARKET_RESEND_COOLDOWN_HOURS
    # pero con ventana más corta porque el pronóstico se actualiza más rápido
    # que un patrón de precio.
    WEATHER_RESEND_COOLDOWN_HOURS = _float("WEATHER_RESEND_COOLDOWN_HOURS", 3.0)

    # AUDITORÍA (03/09/2026): a diferencia de polymarket_main.py
    # (MAX_SIGNALS_PER_CYCLE=1), run_weather_cycle() en app.py no tenía
    # ningún tope de cuántos best_trade se mandan por corrida -- podía
    # enviar y registrar hasta WEATHER_TOP_N (5) señales en un solo ciclo.
    # Con /api/weather_cycle disparado cada 30 min (ver README, sección de
    # cron-job.org) eso son 48 corridas/día × 5 = 240 avisos/día en el
    # techo teórico, muy por encima del volumen que llevó a bajar
    # MAX_SIGNALS_PER_CYCLE a 1 en el módulo de Polymarket por el mismo
    # motivo (ver ese comentario en polymarket_main.py). En la práctica el
    # número real es más bajo porque WEATHER_TOP_N ya filtra a las 5
    # ciudades con más liquidez y el cooldown de reenvío evita repetir la
    # MISMA ciudad seguido -- pero nada impedía que las 5 califberan y se
    # mandaran juntas en una sola corrida. Punto de partida sin validar
    # todavía contra resultados reales (no hay backtest de este módulo,
    # ver nota más abajo) -- se elige 2 en vez de 1 porque acá cada
    # "señal" es una ciudad distinta, no el mismo activo, así que hay más
    # razón a priori para no descartar automáticamente la segunda mejor
    # oportunidad del ciclo.
    MAX_WEATHER_SIGNALS_PER_CYCLE = _int("MAX_WEATHER_SIGNALS_PER_CYCLE", 2)

    # NUEVO (07/09/2026, usuario reportó "compra varias veces al día para
    # la misma ciudad a medida que sube la temperatura"): tope duro de
    # intentos totales por (estación, evento) en el día, sin importar si
    # ya se cerraron -- ver count_weather_signals_for_event en
    # supabase_db.py para el porqué. 2 en vez de 1: deja margen para un
    # reintento legítimo (ej. la primera señal se descartó por un ajuste
    # menor de trayectoria y no por estar mal apuntada), pero corta la
    # cadena de "perseguir" la temperatura bucket por bucket toda la tarde.
    WEATHER_MAX_SIGNALS_PER_EVENT = _int("WEATHER_MAX_SIGNALS_PER_EVENT", 2)

    # Motor de MLB (04/09/2026, primer draft -- ver mlb_signal_engine.py).
    # MLB_MIN_EV en 0.05 (mucho más bajo que WEATHER_MIN_EV=0.15) a
    # propósito: todavía no hay ninguna señal resuelta para saber si el
    # modelo (log5 + localía + ERA de pitchers) está bien calibrado, así
    # que se arranca permisivo para juntar datos rápido y, después de un
    # puñado de semanas de señales resueltas, subir esto según lo que diga
    # el backtest -- mismo camino que ya se recorrió con WEATHER_BASE_SIGMA_F.
    MLB_ANALYSIS_ENABLED = _bool("MLB_ANALYSIS_ENABLED", True)
    MLB_MIN_EV = _float("MLB_MIN_EV", 0.05)
    MLB_MIN_CONFIDENCE = _int("MLB_MIN_CONFIDENCE", 2)
    MAX_MLB_SIGNALS_PER_CYCLE = _int("MAX_MLB_SIGNALS_PER_CYCLE", 3)

    # NUEVO (06/09/2026): Clima y MLB simulaban "comprar y aguantar hasta
    # la resolución" sin ningún mecanismo de salida anticipada -- a
    # diferencia de Polymarket genérico (que sí calcula stop/target al
    # generar la señal, ver polymarket_signal_engine.py) y de cripto (que
    # sí tiene stop-loss real vía risk_manager.py), una señal perdedora
    # de clima/MLB siempre resolvía -100% del nocional, sin importar el
    # precio pagado -- eso es correcto para un mercado binario que se
    # sostiene hasta la resolución, pero no hay ninguna razón para
    # sostenerlo ciegamente si el precio ya se movió fuerte en contra
    # antes de que el evento termine. Umbral elegido por el usuario:
    # cerrar la señal si el precio cae 20% desde el precio de entrada.
    # Ver run_weather_track_results / run_mlb_track_results en app.py.
    WEATHER_MLB_STOP_LOSS_PCT = _float("WEATHER_MLB_STOP_LOSS_PCT", 0.20)

    # RETIRADO (27/09/2026, pedido del usuario): MAX_KELLY_STAKE_PCT y todo
    # ½ Kelly quedaron reemplazados por riesgo fijo % + piso + techo (ver
    # MIN_STAKE_USD/HARD_CAP_PCT abajo y calculate_stake() en
    # risk_manager.py). Motivo: Kelly es sensible a que `my_prob` esté
    # calibrado, y el bucket 40-50% de MLB tiene sesgo de calibración
    # confirmado (ver AUDITORÍA de calibración en supabase_db.py) -- apostar
    # tamaño proporcional a un edge sobre una probabilidad sesgada fue lo
    # que llevó el equity de MLB de $482,209 a $8,651. El comentario
    # original sobre por qué Kelly sin techo era peligroso (price bajo +
    # prob alta -> ½ Kelly de ~45-49% del bankroll, pago hasta 19x el
    # stake) se preserva acá como contexto histórico de la decisión.

    # NUEVO (27/09/2026, pedido del usuario): piso ejecutable en USD -- con
    # equity chico (ej. $20), risk_pct% nominal puede dar menos que el
    # mínimo de orden real (~$1 en Polymarket/exchanges). El piso gana
    # sobre el nominal para que la señal siempre sea ejecutable, salvo que
    # ni el piso entre bajo HARD_CAP_PCT (ver calculate_stake en
    # risk_manager.py).
    MIN_STAKE_USD = _float("MIN_STAKE_USD", 1.0)

    # NUEVO (27/09/2026, pedido del usuario): timestamp (UTC, ISO 8601) del
    # reset de equity a $20 en los 4 módulos. peak_equity_window() en
    # supabase_db.py/db.py no mira nada anterior a este corte -- sin esto,
    # el peak viejo (ej. MLB $8,651) seguía dentro de la ventana de
    # MAX_DRAWDOWN_WINDOW_DAYS y module_drawdown_mult() veía ~99% de
    # drawdown justo después del reset, dejando el riesgo en el mínimo
    # (DRAWDOWN_MIN_RISK_MULT) hasta que ese peak saliera de la ventana.
    # Para un próximo reset: actualizar este valor (o la variable de
    # entorno EQUITY_RESET_TS) con el timestamp del nuevo INSERT.
    EQUITY_RESET_TS = os.getenv("EQUITY_RESET_TS", "2026-09-27T21:21:35+00:00")

    # NUEVO (28/09/2026, pedido del usuario): reset propio de Polymarket a
    # $20 (tras el fix de MAX_LOSS_R) sin tocar los otros módulos. Si un
    # módulo aparece acá, su corte es este; si no, vale EQUITY_RESET_TS.
    # Se usa vía Config.equity_reset_ts(module) -- peak_equity() y
    # peak_equity_window() en supabase_db.py/db.py. route.js tiene el mismo
    # mapa (EQUITY_RESET_TS_BY_MODULE): actualizar ambos en cada reset.
    EQUITY_RESET_TS_BY_MODULE = {
        # 02/01/2027: reset a $20 (saldo inflado por señales antiguas sin límite de liquidez).
        "polymarket": "2027-01-02T12:17:18.588438+00:00",
        # 03/10/2026: reset propio de cripto a $20 tras el freno por drawdown 15%.
        "crypto": "2026-10-03T13:21:32.801784+00:00",
    }

    @classmethod
    def equity_reset_ts(cls, module):
        return cls.EQUITY_RESET_TS_BY_MODULE.get(module, cls.EQUITY_RESET_TS)

    # NUEVO (27/09/2026, pedido del usuario): techo absoluto de emergencia,
    # gana SIEMPRE (incluso sobre el piso) -- reemplaza al viejo
    # MAX_KELLY_STAKE_PCT (que era 0.15 en escala 0-1; este queda en escala
    # 0-100 como el resto de los *_PCT de este archivo, ej.
    # MAX_DRAWDOWN_PCT). Evita que el piso mismo reproduzca el problema de
    # "15% de casino" que tenía Kelly sin techo en equity muy chico.
    HARD_CAP_PCT = _float("HARD_CAP_PCT", 15.0)
    # NUEVO (03/10/2026, pedido del usuario): en CRIPTO el piso de MIN_STAKE_USD
    # se aplicaba al RIESGO (lo que se pierde si salta el stop), pero el mínimo
    # real del exchange es sobre el NOTIONAL (precio x cantidad), que ya valida
    # executor.py. Con equity $20 eso convertía el 1% nominal ($0.20) en $1 de
    # riesgo = 5% por operación: 3-4 stops seguidos llegaban al 15% y frenaban
    # el bot (pasó el 30/09). Ahora cripto arriesga el % nominal y el piso se
    # exige sobre el notional (CRYPTO_MIN_NOTIONAL_USD). Spot sin apalancamiento:
    # el notional tampoco puede superar CRYPTO_MAX_NOTIONAL_PCT del equity.
    CRYPTO_MIN_NOTIONAL_USD = _float("CRYPTO_MIN_NOTIONAL_USD", 2.0)
    CRYPTO_MAX_NOTIONAL_PCT = _float("CRYPTO_MAX_NOTIONAL_PCT", 50.0)


    # NUEVO (28/09/2026, pedido del usuario): pérdida máxima por señal en
    # múltiplos de R (Polymarket). HARD_CAP_PCT limita el stake (lo que se
    # arriesga), pero no cuánto pierde una señal cuando el precio salta por
    # encima del stop: la señal 2201 (entrada 0.73, stop 0.627) se resolvió
    # en 0 y dio -7.09R, o sea ~30% del equity con un stake de $1. Se limita
    # el R-múltiplo a -MAX_LOSS_R antes de aplicarlo (solo del lado de la
    # pérdida; las ganancias no se tocan). Costo: la simulación subestima
    # los saltos reales de Polymarket.
    MAX_LOSS_R = _float("MAX_LOSS_R", 2.0)

    # NUEVO (20/12/2026): comisión taker de deportes de Polymarket en el P&L simulado
    # (fee por acción = rate * p * (1-p)). Antes el equity del módulo era bruto. Con 7,539
    # señales (entry >= 0.50, stop/target): E = +0.200R bruto -> +0.107R con rate 0.05
    # (entrada + stop taker, target maker). La tasa 0.05 viene de fuentes secundarias
    # (igual que MLB_TAKER_FEE_RATE) y NO está verificada en la doc oficial: por eso
    # también se guardan fee_rate_r / fee_exponent / taker_base_fee_bps del mercado (CLOB /clob-markets/{id}, campo fd)
    # para contrastarla. La doc oficial indica 0.05 taker y 0 maker en deportes (revisada 23/12/2026).
    # Poner POLYMARKET_TAKER_FEE_RATE=0 vuelve al comportamiento anterior (equity bruto).
    POLYMARKET_TAKER_FEE_RATE = _float("POLYMARKET_TAKER_FEE_RATE", 0.05)
    POLYMARKET_FEE_ON_TARGET_EXIT = _bool("POLYMARKET_FEE_ON_TARGET_EXIT", False)
    POLYMARKET_RECORD_FEE_RATE = _bool("POLYMARKET_RECORD_FEE_RATE", True)
    # NUEVO (25/12/2026): contabilizar las salidas por stop/target con el mejor bid observado al
    # detectar el cruce (en vez del nivel). 404 salidas: nivel +0.280R vs bid +0.172R por señal
    # (diferencia -0.109R, IC95% +/-0.097). false = comportamiento anterior (contabilidad al nivel).
    POLYMARKET_ACCOUNT_AT_OBSERVED_BID = _bool("POLYMARKET_ACCOUNT_AT_OBSERVED_BID", True)

    # NUEVO (26/12/2026): sombra de BTC "Up or Down" 15 min en Polymarket (modelo del repo
    # robot-polymarket, ver btc15m_engine.py). Solo mide modelo vs mercado: NO abre señales ni opera.
    # Polymarket BTC Up/Down 15m — paper trading (Chainlink TWAP 60s). No Kalshi.
    BTC15M_ENABLED = _bool("BTC15M_ENABLED", True)
    BTC15M_STARTING_EQUITY = _float("BTC15M_STARTING_EQUITY", 10.0)  # equity inicial del módulo
    BTC15M_STAKE_USD = _float("BTC15M_STAKE_USD", 1.0)              # piso de stake por señal ($1)
    BTC15M_MAX_OPEN = _int("BTC15M_MAX_OPEN", 3)
    BTC15M_MIN_EV_NET = _float("BTC15M_MIN_EV_NET", 0.03)
    BTC15M_MIN_PRICE = _float("BTC15M_MIN_PRICE", 0.15)
    BTC15M_MAX_PRICE = _float("BTC15M_MAX_PRICE", 0.85)
    BTC15M_MAX_SPREAD = _float("BTC15M_MAX_SPREAD", 0.05)
    BTC15M_MIN_LEFT_S = _float("BTC15M_MIN_LEFT_S", 180)   # no entrar con <3 min
    BTC15M_MAX_LEFT_S = _float("BTC15M_MAX_LEFT_S", 720)   # ni con >12 min
    BTC15M_VOL_MULT = _float("BTC15M_VOL_MULT", 1.3)
    BTC15M_P_FLOOR = _float("BTC15M_P_FLOOR", 0.02)
    BTC15M_P_CEIL = _float("BTC15M_P_CEIL", 0.98)
    BTC15M_MODEL_WEIGHT = _float("BTC15M_MODEL_WEIGHT", 0.6)
    BTC15M_MIN_ELAPSED_S = _float("BTC15M_MIN_ELAPSED_S", 60)
    BTC15M_MAX_ELAPSED_S = _float("BTC15M_MAX_ELAPSED_S", 840)
    BTC15M_MIN_GAP_S = _float("BTC15M_MIN_GAP_S", 270)  # legado sombra; ya no limita entradas
    BTC15M_NOTIFY = _bool("BTC15M_NOTIFY", True)
    # Señales para compra MANUAL en Polymarket (humano ~30–90s de lag).
    # Más selectivo que el paper auto: menos señales, más calidad esperada.
    BTC15M_MANUAL_MODE = _bool("BTC15M_MANUAL_MODE", True)
    BTC15M_MIN_PROB = _float("BTC15M_MIN_PROB", 0.48)       # un poco más de lado, menos coin-flip
    BTC15M_MIN_EV_MANUAL = _float("BTC15M_MIN_EV_MANUAL", 0.035)  # 0.06 era demasiado estricto en mercados eficientes
    BTC15M_MIN_LEFT_MANUAL_S = _float("BTC15M_MIN_LEFT_MANUAL_S", 210)  # ≥3.5 min para ejecutar a mano
    BTC15M_MAX_LEFT_MANUAL_S = _float("BTC15M_MAX_LEFT_MANUAL_S", 780)
    BTC15M_CONFIRM_S = _float("BTC15M_CONFIRM_S", 25)       # 45s bloqueaba casi todo el edge efímero
    BTC15M_MAX_DIVERGENCE = _float("BTC15M_MAX_DIVERGENCE", 0.22)  # |p_model−mid| máx
    BTC15M_REQUIRE_SPOT_AGREE = _bool("BTC15M_REQUIRE_SPOT_AGREE", True)  # spot del lado
    BTC15M_TIER_A_EV = _float("BTC15M_TIER_A_EV", 0.10)
    BTC15M_TIER_A_PROB = _float("BTC15M_TIER_A_PROB", 0.65)

    # NUEVO (01/01/2027): Binance Prediction BTC Up/Down 15m — Fase 1 paper/señales.
    # Requiere API key firmada para listar mercados. NO envía órdenes (solo paper).
    BINANCE_API_KEY = os.getenv("BINANCE_API_KEY", "").strip()
    BINANCE_API_SECRET = os.getenv("BINANCE_API_SECRET", "").strip()
    BN15M_ENABLED = _bool("BN15M_ENABLED", False)  # off hasta configurar keys
    BN15M_STAKE_USD = _float("BN15M_STAKE_USD", 1.0)
    BN15M_MAX_OPEN = _int("BN15M_MAX_OPEN", 3)
    BN15M_MIN_EV_NET = _float("BN15M_MIN_EV_NET", 0.03)
    BN15M_MIN_PRICE = _float("BN15M_MIN_PRICE", 0.15)
    BN15M_MAX_PRICE = _float("BN15M_MAX_PRICE", 0.85)
    BN15M_MAX_SPREAD = _float("BN15M_MAX_SPREAD", 0.06)
    BN15M_MIN_LEFT_S = _float("BN15M_MIN_LEFT_S", 180)
    BN15M_MAX_LEFT_S = _float("BN15M_MAX_LEFT_S", 720)
    BN15M_MIN_ELAPSED_S = _float("BN15M_MIN_ELAPSED_S", 60)
    BN15M_MIN_PROB = _float("BN15M_MIN_PROB", 0.48)
    BN15M_VOL_MULT = _float("BN15M_VOL_MULT", 1.3)
    BN15M_MODEL_WEIGHT = _float("BN15M_MODEL_WEIGHT", 0.6)
    BN15M_P_FLOOR = _float("BN15M_P_FLOOR", 0.02)
    BN15M_P_CEIL = _float("BN15M_P_CEIL", 0.98)
    BN15M_REQUIRE_SPOT_AGREE = _bool("BN15M_REQUIRE_SPOT_AGREE", True)
    BN15M_FEE_RATE = _float("BN15M_FEE_RATE", 0.0)
    BN15M_NOTIFY = _bool("BN15M_NOTIFY", True)

    # AUDITORÍA (09/09/2026, pedido del usuario -- backtest de calibración
    # sobre 51 señales de MLB ya resueltas): el modelo de estimate_win_probability()
    # está BIEN calibrado en 30-60% de probabilidad (44.4% predicho -> 44.4%
    # ganado real; 56.2% -> 56.2% real), pero se rompe en cuanto pasa de
    # 60%: 65.6% predicho -> solo 15.4% ganó de verdad (2 de 13 señales);
    # 73.1% predicho -> 30.0% real; 82.9% predicho -> 33.3% real. O sea que
    # justo donde el modelo dice estar MÁS seguro es donde menos confiable
    # es -- probablemente algo en cómo se combinan home_field_edge/
    # pitcher_edge/ERA sobre-amplifica la probabilidad cuando ya venía
    # inclinada hacia un lado. Mientras no se identifique y corrija ese
    # componente, se recorta la probabilidad del modelo a esta banda
    # (validada empíricamente) antes de usarla para EV, confianza o tamaño
    # de apuesta -- ver generate_mlb_signal() en mlb_signal_engine.py.
    # OJO: reemplaza al guardarraíl de "desacuerdo con el mercado" que se
    # había puesto antes (MLB_MAX_PROB_MARKET_DISAGREEMENT) -- ese filtro
    # apuntaba al lado equivocado: el mismo backtest muestra que las
    # señales con mayor desacuerdo crudo (mercado muy barato + modelo
    # calibrado 30-60%) en realidad ganaron MÁS seguido (5 de 7), no
    # menos -- un umbral de desacuerdo las habría bloqueado a ellas, no a
    # las realmente rotas.
    MLB_PROB_CLIP_MIN = _float("MLB_PROB_CLIP_MIN", 0.40)
    MLB_PROB_CLIP_MAX = _float("MLB_PROB_CLIP_MAX", 0.60)

    # AUDITORÍA (10/09/2026, sesión con Claude a partir de un caso real en
    # el dashboard -- Mets @ Marlins, market_price=$0.024, my_prob=0.6,
    # retorno simulado +4067%, equity de MLB inflado de $100 a >$2M en 48hs
    # por interés compuesto de ½ Kelly sobre estas mismas señales).
    # MLB_EXTREME_PRICE_FLOOR vivía hardcodeado en 0.02 dentro de
    # generate_mlb_signal() (mlb_signal_engine.py) desde el 06/09, puesto
    # ahí para el caso extremo de un partido ya Final que el chequeo de
    # status todavía no había detectado (ver AUDITORÍA 06/09 en ese
    # archivo). Se sube a Config y a 0.10 porque 0.02 no alcanza: de las
    # señales MLB win/loss resueltas hasta hoy, las que cerraron con
    # market_price < 10c o > 90c acertaron 7 de 8 (87.5%) -- muy por
    # encima de lo que el modelo de fundamentos (log5 + ERA + localía, sin
    # ningún dato de estado EN VIVO del partido) puede justificar. La
    # lectura más simple es que a esos precios el partido ya estaba de
    # hecho decidido (últimas entradas o recién terminado, status "Final"
    # sin propagar todavía) y el modelo, ciego a eso, seguía calculando
    # my_prob como si fuera antes del primer pitch -- de ahí el EV
    # artificialmente gigante (hasta 2400% en estos casos). El 1 de 8 que
    # perdió (Blue Jays @ Athletics, 5.5c) muestra que ni siquiera es una
    # apuesta seria de baja varianza: a ese nivel de precio un mercado
    # realmente decidido debería fallar mucho menos seguido que eso. Subir
    # el piso a 10% no es una calibración fina (no hay dato de estado en
    # vivo todavía para hacer eso bien) -- es sacar del universo de señales
    # operables la franja de precio donde se concentró toda la
    # contaminación observada. Revisar de nuevo apenas haya más señales
    # resueltas con este piso puesto, y considerar en el futuro chequear
    # el inning/marcador real (linescore de la MLB Stats API) en vez de
    # inferirlo indirectamente por precio.
    MLB_EXTREME_PRICE_FLOOR = _float("MLB_EXTREME_PRICE_FLOOR", 0.10)

    # NUEVO (24/09/2026, auditoría de "qué falta para operar MLB"):
    # (1) MLB_PREGAME_ONLY: solo se emiten señales de partidos que todavía
    # no empezaron (abstractGameState == "Preview" y hora actual anterior
    # a gameDate). El modelo (log5 + ERA + localía) no tiene estado en
    # vivo del partido -- ver AUDITORÍA 10/09 sobre MLB_EXTREME_PRICE_FLOOR --
    # así que una señal con el partido ya en juego se calcula como si fuera
    # antes del primer pitch. Poner en false para volver al comportamiento
    # anterior. NO cambia MODEL_VERSION (no es una constante del modelo).
    # (2) MLB_TAKER_FEE_RATE: coeficiente de la comisión taker de deportes
    # de Polymarket, fee por acción = rate * p * (1 - p). Valor vigente
    # según fuentes secundarias (julio 2026); verificar en la doc oficial.
    # Solo se usa para ESTIMAR y registrar est_fee_per_share/ev_at_ask_net
    # en cada señal -- no filtra ni opera nada.
    # NUEVO (03/10/2026, pedido del usuario): filtro por EV NETO contra el
    # ask real del book (ev_at_ask_net en app.py: my_prob / (ask + fee) - 1).
    # La señal #423 salió con EV neto -1.3% -- o sea, ya perdía dinero
    # esperado antes de jugarse. Si el book no responde (ev_at_ask_net=None)
    # NO se bloquea (comportamiento anterior). 0.02 = exige al menos +2%
    # después de comisión.
    MLB_MIN_EV_NET = _float("MLB_MIN_EV_NET", 0.02)
    MLB_PREGAME_ONLY = _bool("MLB_PREGAME_ONLY", True)
    MLB_TAKER_FEE_RATE = _float("MLB_TAKER_FEE_RATE", 0.05)

    # AUDITORÍA (04/09/2026, tras 20 señales cerradas con 15% de aciertos):
    # best_trade se elegía con yes_price de Gamma (outcomePrices), que es el
    # ÚLTIMO PRECIO OPERADO, no el ask real -- en un bucket barato e ilíquido
    # (el perfil que este motor busca) ese trade puede tener horas y estar
    # muy por debajo de lo que cuesta comprar ahora. Tampoco había piso de
    # liquidez: se calculaba `liquidity` por fila pero nunca se usaba para
    # descartar candidatos. Ahora, antes de fijar best_trade, se verifica el
    # candidato contra el order book real (fetch_order_book_snapshot) y se
    # exige este piso de liquidez en $ notional (bids+asks sumados).
    WEATHER_MIN_LIQUIDITY = _float("WEATHER_MIN_LIQUIDITY", 200.0)

    # Techo de sanidad para el EV verificado contra el book real. EV =
    # mi_prob/precio - 1 diverge fácil cuando el precio es muy bajo -- un EV
    # por encima de este techo es más probable un error de modelo (cola mal
    # calibrada) que una ventaja real explotable, mismo criterio que ya se
    # usó para los stops de Polymarket (ver auditoría de stops, 03/09/2026).
    # Punto de partida sin validar todavía contra resultados reales.
    WEATHER_MAX_EV = _float("WEATHER_MAX_EV", 3.0)

    NOTIFY_TELEGRAM = _bool("NOTIFY_TELEGRAM", False)
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
    APPROVAL_TIMEOUT_SECONDS = _int("APPROVAL_TIMEOUT_SECONDS", 900)
    # NUEVO: distinto del anterior — ese es para el modo VPS bloqueante
    # (ask_approval hace polling y espera esto antes de rechazar solo). Este
    # es para el modo serverless no bloqueante: si una decisión pendiente
    # (creada por /api/cycle, esperando que toques un botón en Telegram)
    # sigue sin resolver después de este tiempo, se vence sola en el
    # siguiente ciclo — sin esto, un aviso que se te pasa deja el bot entero
    # mudo para siempre (has_open_pending_decision() corta el ciclo antes de
    # llegar a generar señales nuevas O al heartbeat).
    PENDING_DECISION_EXPIRY_SECONDS = _int("PENDING_DECISION_EXPIRY_SECONDS", 3600)

    # Semana 3: Liquidez mínima requerida para marcar una señal de Polymarket como "resuelta" (target/stop).
    # Evita falsos positivos donde el precio "mid" toca el nivel pero no hay profundidad de libro para ejecutar.
    # NUEVO (19/12/2026, auditoría de números): piso de precio de entrada. Sobre 6,691
    # señales resueltas desde octubre, las entradas por debajo de 50c dieron -0.21R
    # (<30c, n=307) y 0.00R (30-50c, n=960); todo el beneficio está en 50-85c
    # (+0.23R y +0.31R, intervalos de confianza claramente positivos). El patrón se
    # repite en ganador, hándicap y total, y mes a mes. Se aplica sobre el ASK REAL
    # del libro (verify_entry_against_book). 0 desactiva el filtro.
    POLYMARKET_MIN_ENTRY_PRICE = _float("POLYMARKET_MIN_ENTRY_PRICE", 0.50)
    POLYMARKET_MIN_EXIT_LIQUIDITY = _float("POLYMARKET_MIN_EXIT_LIQUIDITY", 500.0)

    # AUDITORÍA (04/09/2026): piso de liquidez del token puntual (no del
    # mercado agregado, ver POLYMARKET_MIN_LIQUIDITY) exigido por
    # verify_entry_against_book() antes de confirmar entry/target/stop
    # contra el book real. Mismo valor que POLYMARKET_MIN_EXIT_LIQUIDITY a
    # propósito: no tiene sentido exigir menos liquidez para entrar que
    # para salir.
    POLYMARKET_MIN_ENTRY_LIQUIDITY = _float("POLYMARKET_MIN_ENTRY_LIQUIDITY", 500.0)

    # ── NUEVO (01/01/2027): Polymarket paper / live execution (Fase 1) ──────────
    # Paper mode simula fills reales (book, fees, size) pero NO envía órdenes on-chain.
    # Historial separado con is_paper=1 en polymarket_signals.
    # POLYMARKET_LIVE_TRADING=false → solo paper (recomendado al empezar).
    # POLYMARKET_LIVE_TRADING=true  → órdenes reales (requiere private key + pUSD).
    POLYMARKET_PAPER_TRADING = _bool("POLYMARKET_PAPER_TRADING", True)
    POLYMARKET_LIVE_TRADING = _bool("POLYMARKET_LIVE_TRADING", False)
    POLYMARKET_AUTO_EXECUTE = _bool("POLYMARKET_AUTO_EXECUTE", True)  # en paper suele ir true
    POLYMARKET_MAX_POSITION_USD = _float("POLYMARKET_MAX_POSITION_USD", 1.0)
    POLYMARKET_MIN_POSITION_USD = _float("POLYMARKET_MIN_POSITION_USD", 0.5)
    POLYMARKET_MAX_OPEN_POSITIONS = _int("POLYMARKET_MAX_OPEN_POSITIONS", 3)
    POLYMARKET_MAX_SLIPPAGE_PCT = _float("POLYMARKET_MAX_SLIPPAGE_PCT", 0.03)
    POLYMARKET_ORDER_TYPE = os.getenv("POLYMARKET_ORDER_TYPE", "limit")  # limit | market
    POLYMARKET_POST_ONLY = _bool("POLYMARKET_POST_ONLY", True)
    # Private key solo necesaria cuando POLYMARKET_LIVE_TRADING=true
    POLYMARKET_PRIVATE_KEY = os.getenv("POLYMARKET_PRIVATE_KEY", "")
    POLYMARKET_FUNDER_ADDRESS = os.getenv("POLYMARKET_FUNDER_ADDRESS", "")

    # ── NUEVO (17/12/2026, pedido del usuario): módulo Kalshi (cripto, SIMULADO) ──
    # Bot "tipo Kalshi": opera en papel los mercados de cripto de Kalshi (BTC/ETH):
    # ventanas "¿sube en 15 min?" (KXBTC15M/KXETH15M) y escaleras above/below por
    # hora/día (KXBTCD/KXETHD). Ver kalshi_signal_engine.py y kalshi_cycle.py.
    # Equity propio (módulo "kalshi"), arranca en $20 como el resto. NO envía órdenes.
    KALSHI_ENABLED = _bool("KALSHI_ENABLED", False)  # solo Polymarket BTC15M; Kalshi apagado
    # NUEVO (19/12/2026, auditoría de números): OPERACIÓN EN PAUSA por defecto. En 123 señales
    # resueltas el modelo prometía +39% por dólar y rindió -3.7%; en el modo sombra (636
    # mercados) el mercado acierta más que el modelo (Brier 0.1678 vs 0.1767) y cuando
    # discrepan acierta el mercado. La ventaja aparente de comprar SÍ fue deriva del día.
    # Con KALSHI_TRADING_ENABLED=false NO se abren señales ni se avisa por Telegram, pero el
    # ciclo sigue midiendo (sombra) y el resolutor sigue cerrando las señales abiertas.
    # Volver a true solo si la sombra muestra que el modelo supera al mercado.
    KALSHI_TRADING_ENABLED = _bool("KALSHI_TRADING_ENABLED", False)
    KALSHI_API_BASE = os.getenv("KALSHI_API_BASE", "")  # vacío = hosts por defecto
    KALSHI_SERIES = [s.strip() for s in os.getenv("KALSHI_SERIES", "KXBTC15M,KXETH15M,KXBTCD,KXETHD").split(",") if s.strip()]
    # Ventana de tiempo hasta el vencimiento en la que se opera (minutos).
    KALSHI_UP15M_MIN_MINUTES = _float("KALSHI_UP15M_MIN_MINUTES", 3.0)
    KALSHI_UP15M_MAX_MINUTES = _float("KALSHI_UP15M_MAX_MINUTES", 13.0)
    KALSHI_LADDER_MIN_MINUTES = _float("KALSHI_LADDER_MIN_MINUTES", 10.0)
    KALSHI_LADDER_MAX_MINUTES = _float("KALSHI_LADDER_MAX_MINUTES", 360.0)
    # Modelo: multiplicador de volatilidad (colas gordas) y peso del modelo frente
    # al punto medio del mercado (1.0 = solo modelo, 0.0 = solo mercado).
    KALSHI_VOL_MULT = _float("KALSHI_VOL_MULT", 1.2)
    KALSHI_MODEL_WEIGHT = _float("KALSHI_MODEL_WEIGHT", 0.6)
    # v2 (27/12/2026): piso de σ (pb/min), retornos mínimos y umbral de divergencia
    # corta/larga para bajar el peso del modelo en regímenes inestables.
    KALSHI_VOL_FLOOR_BP = _float("KALSHI_VOL_FLOOR_BP", 2.0)
    KALSHI_VOL_MIN_RETURNS = _int("KALSHI_VOL_MIN_RETURNS", 10)
    KALSHI_VOL_DIVERGENCE = _float("KALSHI_VOL_DIVERGENCE", 1.40)
    # Filtros de entrada: valor esperado NETO de comisión por contrato, rango de
    # precio del lado comprado (evita extremos donde la comisión pesa), spread
    # máximo yes_ask-yes_bid y tamaño mínimo disponible al ask.
    KALSHI_MIN_EV_NET = _float("KALSHI_MIN_EV_NET", 0.04)
    KALSHI_MIN_PRICE = _float("KALSHI_MIN_PRICE", 0.10)
    KALSHI_MAX_PRICE = _float("KALSHI_MAX_PRICE", 0.90)
    KALSHI_MAX_SPREAD = _float("KALSHI_MAX_SPREAD", 0.06)
    KALSHI_MIN_ASK_SIZE = _float("KALSHI_MIN_ASK_SIZE", 5.0)
    # Concurrencia: máximo de señales abiertas a la vez y por evento (una escalera
    # son strikes casi idénticos: apostar a varios es la misma apuesta repetida).
    KALSHI_MAX_OPEN_SIGNALS = _int("KALSHI_MAX_OPEN_SIGNALS", 4)
    KALSHI_MAX_OPEN_PER_EVENT = _int("KALSHI_MAX_OPEN_PER_EVENT", 1)
    # Piso de stake propio de Kalshi (el global MIN_STAKE_USD=1.0 sería 5% de $20 por
    # señal, demasiado para un módulo que opera muchas veces al día).
    KALSHI_MIN_STAKE_USD = _float("KALSHI_MIN_STAKE_USD", 0.25)
    # Alerta por Telegram si el precio spot o la API de Kalshi fallan N ciclos seguidos.
    # Avisos por Telegram como los demás módulos: una al abrir cada señal y otra al
    # resolverse. Con ~10 señales por hora conviene poder silenciar una de las dos.
    KALSHI_NOTIFY_SIGNALS = _bool("KALSHI_NOTIFY_SIGNALS", True)
    KALSHI_NOTIFY_RESOLUTIONS = _bool("KALSHI_NOTIFY_RESOLUTIONS", True)
    # Modo sombra: registra modelo y precio de los mercados EVALUADOS (no solo los
    # operados) para medir si el modelo le gana al mercado sin sesgo de selección.
    # Por evento se guardan los más cercanos al 50% y los de mayor desacuerdo con el
    # mercado; una fila por (ticker, tramo de tiempo). Ver tabla kalshi_shadow.
    KALSHI_SHADOW_ENABLED = _bool("KALSHI_SHADOW_ENABLED", True)
    KALSHI_SHADOW_PER_EVENT = _int("KALSHI_SHADOW_PER_EVENT", 3)
    KALSHI_SHADOW_RETENTION_DAYS = _int("KALSHI_SHADOW_RETENTION_DAYS", 14)
    KALSHI_SHADOW_RESOLVE_PER_RUN = _int("KALSHI_SHADOW_RESOLVE_PER_RUN", 30)
    KALSHI_FEED_ALERT_STREAK = _int("KALSHI_FEED_ALERT_STREAK", 5)
    KALSHI_FEED_ALERT_INTERVAL_SECONDS = _int("KALSHI_FEED_ALERT_INTERVAL_SECONDS", 24 * 3600)

    @classmethod
    def validate(cls):
        problems = []
        if cls.LIVE_TRADING and (not cls.API_KEY or not cls.API_SECRET):
            problems.append("LIVE_TRADING=true pero falta API_KEY/API_SECRET en .env")
        # NUEVO (activación OKX live, 20/09/2026): antes esto no se
        # chequeaba -- con EXCHANGE_ID=okx y API_PASSWORD vacío, ccxt
        # recién fallaba al hacer la primera request autenticada real
        # (create_order), no acá. Ver también el fix en app.py: esta
        # función ahora se llama también al arrancar run_cycle(), no solo
        # en main.py (que ni siquiera corre en Vercel).
        if (
            cls.LIVE_TRADING
            and cls.EXCHANGE_ID.lower() in cls._EXCHANGES_REQUIRING_PASSWORD
            and not cls.API_PASSWORD
        ):
            problems.append(
                f"LIVE_TRADING=true con EXCHANGE_ID={cls.EXCHANGE_ID} pero falta "
                f"API_PASSWORD (passphrase) en .env"
            )
        if not cls.SYMBOLS:
            problems.append("SYMBOLS está vacío")
        if cls.NOTIFY_TELEGRAM and (not cls.TELEGRAM_BOT_TOKEN or not cls.TELEGRAM_CHAT_ID):
            problems.append("NOTIFY_TELEGRAM=true pero falta TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID en .env")
        return problems
