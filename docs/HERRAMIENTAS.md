# Herramientas: backtests, calibración y reportes

## Backtesting del motor de señales

`backtest.py` responde una pregunta que el proyecto no tenía forma de contestar antes: si
`generate_signal()`, tal como está hoy (con sus pesos de score y umbrales fijos), tiene una
edge real contra datos históricos, o si nadie lo validó todavía.

```bash
# los símbolos de SYMBOLS en tu .env, últimos 180 días
python backtest.py --days 180

# un solo símbolo, con el detalle de cada trade en un CSV
python backtest.py --symbol ETH/USDT --days 90 --output resultados.csv

# simulando el trailing stop real de position_manager.py (no stop/target fijos)
python backtest.py --days 365 --simulate-trailing --output resultados.csv

# validación walk-forward: últimos 30% del período aparte, como out-of-sample
python backtest.py --days 365 --oos-frac 0.3
```

Corre símbolo por símbolo: cada vez que `generate_signal()` da señal (usando exactamente las
mismas ventanas de velas y el mismo sesgo de BTC que usa `main.py` en producción), abre una
posición simulada con el stop y el target que definen `ATR_STOP_MULT` (o el multiplicador
adaptativo si `ADAPTIVE_ATR_STOP=true`, ver más abajo) y `MIN_RR`, y camina vela a vela hasta
que uno de los dos se toque. Al final te da win rate, expectancy en R, drawdown máximo y
profit factor — por símbolo y en total.

**Limitaciones a tener en cuenta al leer los resultados:**
- Por defecto (sin `--simulate-trailing`) cada trade cierra en el stop o el target fijo, sin
  gestión activa. Con `--simulate-trailing` se replica la lógica exacta de breakeven a 1 ATR
  y trailing a 1.5 ATR — usá esta variante si querés que el número se parezca a lo que corre
  en producción de verdad.
- No simula comisiones ni slippage (escenario optimista).
- No simula exposición cruzada entre símbolos ni el circuit breaker de drawdown del sistema
  completo — es un backtest por símbolo, no una simulación del portafolio entero.

### Calibrar los pesos del score con datos reales

Los pesos del score (`momentum*1.2 + trend_align*0.8 - vol*1.5`, etc.) en `signal_engine.py`
son constantes elegidas a mano. `calibrate_weights.py` corre una regresión logística simple
sobre el CSV que genera el backtest para ver qué features predicen de verdad un trade ganador:

```bash
python backtest.py --days 365 --simulate-trailing --output resultados.csv
python calibrate_weights.py resultados.csv
```

No reemplaza los pesos automáticamente — imprime los coeficientes para que decidas si aplicarlos
(y re-backtestear después de cualquier cambio).

### ATR stop adaptativo por volatilidad

`ADAPTIVE_ATR_STOP=true` (default desde 08/09/2026 — antes había que activarlo a mano) hace que
el múltiplo de ATR del stop escale según qué tan alta esté la volatilidad reciente, en vez de
usar siempre `ATR_STOP_MULT` fijo. Configurable con `ATR_STOP_VOL_REF_PCT`, `ATR_STOP_MULT_MIN`
y `ATR_STOP_MULT_MAX`. Se aplica igual en `risk_manager.py` (producción) y `backtest.py`, para
que no diverjan.

### Filtro de calidad de señal (cripto)

`CRYPTO_MIN_SCORE` (default 0.035) es el score mínimo que debe dar `generate_signal()` para que
una señal de cripto se considere — antes no existía este knob y el bot corría siempre con el
0.03 hardcodeado en `signal_engine.py`. Subilo si querés menos señales pero de más calidad,
bajalo si el bot te queda muy callado.

### Trailing stop configurable

`TRAIL_BREAKEVEN_ATR_MULT` (default 1.0) y `TRAIL_ATR_MULT` (default 1.2, antes 1.5 hardcodeado)
controlan `position_manager.py`: a cuántos ATR de ganancia se mueve el stop a breakeven, y a
cuántos ATR de distancia se persigue el precio una vez ahí. Bajar `TRAIL_ATR_MULT` protege antes
la ganancia ya hecha (menos trades que vuelven a breakeven/pérdida tras estar en verde), a costa
de cortar antes algunos que hubieran seguido corriendo. Los mismos dos valores se usan en
`backtest.py --simulate-trailing`, para que no diverja de producción.

### Exposición correlacionada

`MAX_CORRELATED_POSITIONS` (default 2) limita cuántas posiciones abiertas simultáneas puede
haber en la misma dirección (LONG o SHORT), sin importar el símbolo — varias altcoins LONG a
la vez suelen ser, en la práctica, una sola apuesta direccional concentrada.

### Desglose de performance por tipo de setup

Cada trade de cripto guarda ahora `setup_type`/`confidence`/`score` (propagados desde
`generate_signal()`) en `open_trades`/`closed_trades` — antes solo quedaba el resultado
agregado, sin forma de saber si un tipo de setup (RUPTURA/PULLBACK/CONTINUACION/REVERSION/
MOMENTUM) o un nivel de confianza en particular estaba arrastrando el win rate para abajo.

```bash
python analyze_crypto_setups.py                # todo el historial
python analyze_crypto_setups.py --days 14       # últimos 14 días
```

Nota: `win_rate`/`profit_factor` (acá y en el dashboard) se definen por el signo real de
`r_multiple`, no por el motivo de cierre (`outcome`) — un trade que sale por trailing stop
pero cierra en verde es una victoria real, aunque `outcome=="stop"`.

## Cierre de posiciones con resultado + estadísticas reales

Antes, una posición abierta quedaba en `open_trades` indefinidamente — `position_manager.py`
sólo movía el trailing stop, pero nunca detectaba ni registraba si el precio realmente había
tocado el stop o el target. Ahora sí: cuando eso pasa, la posición se cierra, se guarda el
resultado (`target`/`stop` y el R múltiplo) en `closed_trades`, y se manda un aviso a Telegram.

Con eso ya hay estadísticas reales disponibles:

```bash
# Dashboard local (SQLite) — sin depender de Vercel/Supabase, corre en tu VPS/PC
python local_dashboard.py            # http://localhost:8787

# Resumen semanal (win rate, expectancy, mejor/peor símbolo) a Telegram
python weekly_summary.py                  # últimos 7 días
python weekly_summary.py --days 30        # últimos 30 días
python weekly_summary.py --dry-run        # solo consola, no manda nada
```

Si usás el modo serverless (Vercel + Supabase), `schema.sql` ya trae las tablas
`open_trades`/`closed_trades`/`polymarket_signals` — volvé a correrlo en el SQL Editor si tu
proyecto es de antes de este cambio, y el dashboard de Next.js (`dashboard/`) ya muestra las
mismas tarjetas de win rate/expectancy/profit factor.

## Backtesting y tracking de resultados — Polymarket

Hasta ahora el módulo Polymarket no tenía ninguna forma de saber si `generate_polymarket_signal()`
tiene edge real. Dos piezas nuevas cierran ese gap:

**`polymarket_backtest.py`** — equivalente de `backtest.py` pero para mercados de Polymarket ya
resueltos: trae mercados cerrados, descarga el historial real de precios de los tokens YES/NO,
y camina el historial punto a punto simulando entrada/target/stop.

```bash
python polymarket_backtest.py --limit 100
python polymarket_backtest.py --limit 200 --output resultados_pm.csv
```

Ver las limitaciones documentadas al principio del archivo (liquidez/volumen usados son los
actuales, no los históricos de cada punto en el tiempo).

**Tracking de señales en vivo** — cada señal con plan de salida que `polymarket_main.py` manda
por Telegram ahora se registra en la base (`polymarket_signals`). `polymarket_track_results.py`,
corrido periódicamente, revisa esas señales pendientes y registra si tocaron el target o el stop:

```bash
python polymarket_track_results.py              # un chequeo y termina
python polymarket_track_results.py --loop 1800  # cada 30 min, en loop
```

Con eso, `db.polymarket_stats_summary()` (visible en `local_dashboard.py` y en el dashboard de
Next.js) ya refleja win rate real sobre señales resueltas, no solo señales enviadas.

**Gráfico de la señal** — cada señal con plan de salida ahora también manda una imagen a
Telegram con la curva de precio y la entrada/target/stop marcados (`polymarket_chart.py`),
usando el mismo historial que ya se descargaba para generar la señal.
