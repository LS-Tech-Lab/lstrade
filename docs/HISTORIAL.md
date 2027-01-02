# Historial de cambios

## 02/01/2027

- **BTC 15m:** nueva regla de entrada (`btc15m-favorito-v5`), tomada de la estrategia "MKx" del robot anterior: lado que va
  ganando, BTC ≥ $20 a favor, precio 70–89¢, faltando 1–9 minutos. El modelo de probabilidad deja de decidir: en 646
  contratos el precio del mercado acertó más que cualquier mezcla con él. La sombra se guarda en cada corrida.
  El cron de `/api/btc15m_cycle` corre cada minuto.
- **Binance 15m:** eliminado (se conserva la tabla `bn15m_signals` con sus datos).
- **Panel:** nueva pestaña Resumen, listas compactas y análisis plegado. **Telegram:** mensajes más cortos, uno por señal de Polymarket.
- **Polymarket:** saldo reiniciado a $20 desde 02/01 02:37 UTC (el anterior estaba inflado).

## 01/01/2027 — ajuste de señales y parámetros de cripto

### Ajuste señales — BTC 15m + Cripto (2027-01-01)

#### Problema
- **BTC 15m**: casi nunca emitía (EV manual 6%, confirmación 45s, ventana ≥5 min).
- **Cripto**: score penalizaba mucho la volatilidad y admitía REVERSION (ruido); acierto flojo.

#### BTC 15m (`btc15m-manual-v4`)
| Parámetro | Antes | Ahora |
|-----------|-------|-------|
| MIN_EV_NET | 0.04 | **0.03** |
| MIN_EV_MANUAL | 0.06 | **0.035** |
| CONFIRM_S | 45 | **25** |
| MIN_LEFT_MANUAL_S | 300 | **210** |
| MAX_LEFT_MANUAL_S | 720 | **780** |
| MIN_PROB | 0.45 | **0.48** |

#### Cripto
- Penalización de vol en score: `×1.5` → **`×0.7`**
- REVERSION **desactivada** por defecto (`CRYPTO_ALLOW_REVERSION=false`)
- Filtro **tendencia desalineada** (momentum vs SMA)
- `CRYPTO_MIN_SCORE` 0.05 → **0.035**
- `DEFAULT_ROUND_TRIP_COST=0` en llamadas bare (CI); producción sigue pasando `CRYPTO_ROUND_TRIP_COST`

#### Archivos a subir
- `config.py`
- `signal_engine.py`
- `app.py`
- `btc15m_engine.py`
- `btc15m_cycle.py`

#### Tras deploy
1. Cron BTC 15m debería empezar a devolver `status=signal` o `confirmando` con más frecuencia.
2. Panel: `model_version` = `btc15m-manual-v4`.
3. Cripto: menos señales de tipo REVERSION; historial de acierto debería mejorar en 1–2 semanas.
4. Si BTC 15m sigue seco, bajar en Vercel env `BTC15M_MIN_EV_MANUAL=0.025` (no tocar código).

### Parámetros mesa de trading → módulo cripto (2027-01-01)

Mapeo de las 10 fichas a knobs reales de lstrade/tradels.

#### Guardián (ficha 8)
| Parámetro | Valor | Antes |
|-----------|-------|-------|
| `RISK_PCT_PER_TRADE` | **0,5 %** | 1,0 % |
| `CRYPTO_PRICE_MAX_AGE_S` | **60 s** | 90 s |
| `CRYPTO_MAX_DAILY_LOSS_PCT` | **2 %** | 3 % |
| `CRYPTO_MAX_OPEN_RISK_PCT` | **3 %** | (nuevo) |
| `MAX_DRAWDOWN_KILL_PCT` | 15 % | ya existía |

Stop obligatorio y circuit breaker por DD ya estaban.

#### Datos (ficha 2)
| Parámetro | Valor |
|-----------|-------|
| `CRYPTO_MAD_LIMIT` | 3,5 (rareza MAD) |
| `CRYPTO_TICK_VS_CANDLE_MAX_PCT` | **0,5 %** ticker vs precio de vela |
| No inventar precios | sin cambios (OHLCV del exchange) |

#### Volatilidad (ficha 4)
| Parámetro | Valor |
|-----------|-------|
| `CRYPTO_USE_TARGET_VOL_SIZING` | true |
| `CRYPTO_TARGET_VOL_PCT` | 1,0 (métrica de barra del bot) |
| `tamaño` | `min(1, max(0,25, target/vol))` × régimen low/normal/high/extreme |
| Régimen extreme mult | 0,25 (≈ vol 40 % → 25 % tamaño en la ficha) |

#### Explorador (ficha 3)
| Parámetro | Valor |
|-----------|-------|
| `CRYPTO_ROUND_TRIP_COST` | 0,002 (~0,1 % por lado) |
| `CRYPTO_MIN_SCORE` | 0,035 |
| `CRYPTO_ALLOW_REVERSION` | false |
| `CRYPTO_MIN_VOLUME_RATIO` | 1,0 |

#### Ejecución (ficha 9)
| Parámetro | Valor |
|-----------|-------|
| `CRYPTO_MAX_ORDER_BAR_VOL_FRAC` | 0,01 (reservado; plan/order book) |
| Paper / fill real | ya implementado |
| Stop en exchange | ya implementado |
| Sin IA entre señal y orden | sí |

#### Jefe / Auditor / Juez
- Halt + reminder Telegram (Jefe operativo)
- `crypto_skip_tally` + stats por setup (Auditor)
- No se baja el listón estadístico automáticamente (Juez)

#### Archivos
`config.py` · `risk_manager.py` · `signal_engine.py` · `app.py`

#### Env opcionales (Vercel)
```
RISK_PCT_PER_TRADE=0.5
CRYPTO_PRICE_MAX_AGE_S=60
CRYPTO_MAX_DAILY_LOSS_PCT=2
CRYPTO_MAX_OPEN_RISK_PCT=3
CRYPTO_TARGET_VOL_PCT=1
CRYPTO_USE_TARGET_VOL_SIZING=true
```

## Anteriores

- **Rediseño del dashboard** (`dashboard/` — 18/12/2026): interfaz minimalista y legible, con tema claro y
  oscuro (sigue al sistema; botón en la cabecera, se recuerda la elección). Una sola tipografía (Inter variable,
  autoalojada) con cifras tabulares, color solo con significado (verde gana / rojo pierde / ámbar atención),
  superficies planas y contraste ≥ 4,5:1 en ambos temas. **Información a la vista:** las listas ya no son
  carruseles de un registro por vez sino tablas reales (en móvil, cada fila es una tarjeta "etiqueta: valor",
  con "Mostrar más"); los 14 símbolos se ven a la vez en una grilla (en móvil, con detalle plegable); la pestaña
  Cripto ordena avisos → resumen → rendimiento → equity → mercado → posiciones → historial → bitácora. Gráfico de
  equity rehecho (ejes con decimales, etiquetas sin deformar, punto y tooltip, navegable con teclado) y el texto
  de títulos y subtítulos acortado. Cabecera con estado y "Actualizado hace…", pestañas subrayadas y fijas al
  hacer scroll, avisos de halt con el botón de reinicio dentro. Verificado con axe-core (0 violaciones en login y
  las 3 pestañas, ambos temas, escritorio y móvil) y pruebas en navegador (teclado, tema, tablas, móvil, sin
  scroll horizontal desde 320 px). Dependencias: se reemplazan `@fontsource/jetbrains-mono` y
  `@fontsource/archivo-black` por `@fontsource-variable/inter`.
- **Corregido + Nuevo** (`app.py`, `supabase_db.py`, `risk_manager.py`, `schema.sql`, `dashboard/` — 15/12/2026):
  el aviso "los símbolos no se actualizan, revisá el cron" no era el cron: el bot estaba en **halt**
  desde el 23/11 (drawdown 15.7% > 15%) y en halt (o esperando aprobación) `run_cycle` retornaba antes
  de escanear, así que no se grababan indicadores y nadie lo notó 22 días. Ahora:
  (1) en halt y en espera de aprobación se siguen grabando los indicadores (solo lectura de mercado);
  (2) recordatorio de halt por Telegram cada `HALT_REMINDER_INTERVAL_SECONDS` (24h) y `halt_ts` guardado;
  (3) `/api/cycle` guarda `last_cycle` en `bot_state` y responde **503** ante `error`/`exchange_error`/
  `config_error` (antes 200, y cron-job.org nunca lo marcaba como fallo);
  (4) insert de snapshots robusto: NaN/inf → null y reintento fila por fila si falla el batch;
  (5) retención diaria (`prune_telemetry()` en `schema.sql`): `indicator_snapshots` > `SNAPSHOT_RETENTION_DAYS`
  (30) y claves `poly_notify_*` > `NOTIFY_RETENTION_DAYS` (14). Se aplicó en producción: 145.966 snapshots
  y 7.064 claves eliminadas.
  **Dashboard:** `/api/data` cachea en memoria las consultas pesadas (20–60s), pagina en paralelo y
  sirve el último dato bueno si Supabase falla (`Server-Timing` y `X-Generated-At` para diagnóstico);
  `bot_state` ya no trae las claves `poly_*` (el tope de 1000 filas de PostgREST podía ocultar
  `trading_halted`); los indicadores salen de la vista `latest_indicator_snapshots` (1 fila por símbolo);
  `page.js` se partió en módulos por pestaña con carga diferida; sondeo con backoff, sin solapes y en
  pausa con la pestaña oculta; pestañas accesibles (ARIA, flechas, `#hash`); `:focus-visible`;
  iconos SVG en vez de emojis; gráfico de equity navegable con teclado; indicador "Actualizado hace…";
  esqueletos de carga; fuentes autoalojadas (`@fontsource`); favicon; login con `label`/`autocomplete`;
  tamaños mínimos de texto y contraste (`--ink-soft`) corregidos.
- **Corregido** (documentación, `vercel.json`, cron-job.org — auditoría 12/09/2026): esta sección y la
  tabla de rutas de `app.py` decían 9 rutas serverless y no mencionaban `/api/mlb_cycle` ni
  `/api/mlb_track_results`, agregadas junto con `mlb_signal_engine.py` el 04-05/09/2026 — descuido de
  documentación, no un bug de código (ambas rutas responden `200 OK`, verificado con `curl` el
  12/09/2026). De paso: `maxDuration` en `vercel.json` subido de 25s a 45s (el plan Hobby permite hasta
  60s sin Fluid Compute) — `weather_cycle` y `mlb_track_results` ya corrían a 22-23s reales, muy cerca
  del límite viejo. Y los 8 cron jobs externos se re-cargaron en cron-job.org con expresiones cron
  escalonadas (ver tabla de frecuencias sugeridas más arriba) en vez del modo simple "cada N minutos",
  que los tenía a 6 de los 8 disparando casi al mismo segundo en cada hora en punto.
- **Nuevo** (`schema.sql`, `db.py`, `supabase_db.py`, `app.py`, `main.py`, `analyze_crypto_setups.py`):
  cada trade de cripto guarda ahora `setup_type`/`confidence`/`score` — antes no había forma de
  saber si un tipo de setup o nivel de confianza en particular arrastraba el win rate para abajo.
  `CRYPTO_MIN_SCORE` (nuevo knob, default 0.05) filtra señales marginales antes del risk check.
  `ADAPTIVE_ATR_STOP` pasa a `true` por default. El trailing stop de `position_manager.py`
  (y su réplica en `backtest.py --simulate-trailing`) usa ahora `TRAIL_BREAKEVEN_ATR_MULT`/
  `TRAIL_ATR_MULT` en vez de 1.0/1.5 hardcodeado. Ver las secciones de arriba en "Backtesting
  del motor de señales" para el detalle de cada knob.
- **Corregido** (`db.py`, `supabase_db.py`, mismo criterio que el fix en paralelo de
  `dashboard/app/api/data/route.js`): `win_rate`/`profit_factor` definían ganador/perdedor por
  el motivo de cierre (`outcome=="target"`/`"stop"`) en vez del signo real de `r_multiple` — un
  trade que sale por trailing stop pero cierra en verde contaba como derrota, subestimando ambas
  métricas. Con los 58 trades de cripto cerrados al 08/09/2026, esto mostraba 34.5%/1.71 en vez
  de los 51.7%/1.93 reales.
- **Eliminado** (`app.py`, `.github/workflows/`, `cron-job.org`): la ruta `/api/polymarket_track_results`
  era un alias de `/api/polymarket_resolve` (mismo `check_open_signals`), pero estaba dada de alta como
  un cron *separado* en cron-job.org, disparando casi al mismo segundo que `polymarket_resolve` cada 30
  min — trabajo duplicado sobre Supabase/Polymarket sin ningún beneficio. Se borró el alias de `app.py`,
  el workflow `trigger-polymarket-track.yml`, la entrada correspondiente en `ci.yml`, y hay que borrar
  el job viejo en cron-job.org a mano (no se puede desde acá). El endpoint que queda,
  `/api/polymarket_resolve`, sigue en la misma franja de 30 min — el cambio es solo de cuántos jobs
  apuntan a la misma lógica, no de frecuencia.
- **Corregido** (`polymarket_track_results.py`): `check_open_signals()` pedía el historial de precios
  con `interval="1h"` — la API CLOB de Polymarket interpreta `interval` como la VENTANA de tiempo hacia
  atrás (no el tamaño de la vela), así que para un token que no tuvo ningún trade en la última hora
  exacta (típico de un favorito perdedor ya cerca de 0) el historial volvía vacío, `current_price`
  quedaba en `None` para siempre, y la señal nunca detectaba el cruce de stop — quedaba esperando el
  fallback de "mercado cerrado", que en Polymarket puede tardar horas por el período de disputa del
  oráculo UMA (caso real detectado: una señal tardó 43h en resolver por este camino en vez de minutos
  por cruce de precio normal). Es el mismo bug de semántica de `interval` ya corregido el 31/08 en
  `polymarket_main.py`, pero ese fix no había tocado este segundo call site. Cambiado a `interval="1d"`,
  igual que en `polymarket_main.py`.
- **Corregido** (`risk_manager.py`, `db.py`, `supabase_db.py`): faltaba un chequeo de "¿ya hay una
  posición abierta en este símbolo?" antes de abrir una nueva. El único guardrail existente
  (`MAX_CORRELATED_POSITIONS`) contaba posiciones totales por dirección, sin importar el símbolo —
  así que una señal que seguía activa en escaneos consecutivos podía abrir el mismo símbolo 2-3 veces
  antes de que ese límite recién ahí bloqueara, por volumen, no por duplicado. Nuevo método
  `has_open_trade_for_symbol()` en ambos backends de persistencia, y nuevo check independiente en
  `risk_manager.check()` que bloquea siempre que el símbolo ya tenga posición abierta, sin importar
  cuánto margen quede de posiciones correlacionadas.
- **Eliminada** la carpeta `api/` — eran copias de referencia de cada endpoint (nunca se desplegaban,
  ver el punto siguiente), y habían quedado desincronizadas de la lógica real en `app.py` en más de un
  lugar (ej. el registro en `open_trades` tras una orden aprobada por Telegram, ya corregido en `app.py`
  pero nunca portado a `api/telegram_webhook.py`). `app.py` es ahora la única fuente de verdad para los
  8 endpoints serverless. `ci.yml` actualizado: se quitó el paso que compilaba `api/*.py` y se agregó
  `app.py`/`supabase_db.py` al compile check general.
- **Corregido** (`app.py`, `vercel.json`, `.github/workflows/ci.yml`): `/api/weather_cycle` y
  `/api/polymarket_track_results` estaban en `api/*.py`, en los workflows y en `vercel.json`, pero
  nunca se habían registrado como endpoint dentro de `app.py` — Vercel construye una sola función
  desde ahí, así que cualquier cron externo apuntando a esas rutas recibía 404 real de FastAPI en
  silencio. Agregadas ambas rutas a `app.py`. De paso: `api/polymarket_track_results.py` resultó ser
  lógica duplicada de `/api/polymarket_resolve` (mismo `check_open_signals`) — quedó como alias en vez
  de reimplementarla, para no tener que tocar la URL ya cargada en el cron externo. `vercel.json`
  limpiado de entradas de `api/*.py` que la arquitectura real ignora. `ci.yml` ahora importa `app.py`
  y falla si falta alguna de las 8 rutas que usan los cron externos.
- **Corregido** (`indicators.py`): `ema()` sembraba con `closes[0]` sin importar `window`, y como
  `signal_engine` pasa una ventana rolling que se recorta distinto en cada ciclo, el punto de
  arranque cambiaba cada vez y el EMA "saltaba" en vez de evolucionar suavemente. Ahora siembra
  con `SMA(window)`, el estándar para reducir ese sesgo de arranque.
- **Nuevo** (`backtest.py`): `--simulate-trailing` (replica el trailing stop real de
  `position_manager.py`) y `--oos-frac` (split walk-forward in-sample/out-of-sample) — ver
  sección "Backtesting del motor de señales".
- **Nuevo** (`calibrate_weights.py`): calibración de los pesos del score con regresión logística
  sobre resultados reales del backtest.
- **Nuevo** (`risk_manager.py`, `db.py`, `config.py`): chequeo de exposición correlacionada
  (`MAX_CORRELATED_POSITIONS`) y ATR stop mult adaptativo por régimen de volatilidad
  (`ADAPTIVE_ATR_STOP`).
- **Nuevo** (`position_manager.py`, `db.py`): las posiciones abiertas ahora se cierran de verdad
  cuando el precio toca el stop o el target — antes solo se les movía el trailing stop, nunca se
  detectaba el cierre ni se registraba el resultado. Nueva tabla `closed_trades` con el R múltiplo
  de cada trade.
- **Nuevo** (`local_dashboard.py`, `weekly_summary.py`): dashboard local sin depender de
  Vercel/Supabase, y resumen semanal de performance real por Telegram.
- **Nuevo** (`dashboard/`, `schema.sql`, `supabase_db.py`): tarjetas de win rate/expectancy/profit
  factor real en el dashboard de Next.js, con las tablas y métodos equivalentes agregados también
  al modo serverless (Supabase) para que `risk_manager.check()` no rompa en `api/cycle.py`.
- **Corregido** (`polymarket_client.py`, `polymarket_backtest.py`): `fetch_active_markets()`
  mandaba siempre `active=true`, incluso pidiendo `closed=true` — combinación contradictoria en
  el modelo de datos de Polymarket (un mercado resuelto no puede seguir "activo"), que hacía que
  el backtest paginara sin encontrar nada útil hasta pegarle a un 422 de la API. Ahora `active`
  se ajusta solo según `closed` (override disponible si hace falta), y `polymarket_backtest.py`
  filtra mercados cerrados por volumen total en vez de liquidez — la liquidez de un mercado
  resuelto es ~0 estructuralmente (el order book se cierra), así que filtrar por ahí descartaba
  prácticamente todo.
- **Nuevo** (`polymarket_backtest.py`): backtest del motor de señales de Polymarket sobre mercados
  ya resueltos — antes no había ninguna forma de medir si tenía edge real.
- **Nuevo** (`polymarket_track_results.py`, `db.py`): tracking de resultados de señales de
  Polymarket con plan de salida (antes solo existía deduplicación de avisos, sin registro de
  resultado).
- **Nuevo** (`polymarket_chart.py`, `telegram_notifier.py`): gráfico de la curva de precio con
  entrada/target/stop marcados, enviado junto al memo de texto de cada señal de Polymarket.
- **Corregido** (`polymarket_client.py`): el historial de precios se pedía con el `conditionId`
  del mercado, pero la API CLOB (`/prices-history`) necesita el `clobTokenId` del outcome
  específico (YES o NO). Con el id equivocado, el endpoint devolvía historial vacío en
  silencio y el componente de momentum del score de Polymarket nunca se activaba.
- **Nuevo** (`polymarket_state.py`): deduplicación de señales de Polymarket entre ciclos —
  ver sección "Módulo Polymarket" más arriba.
- **Corregido** (`api/cycle.py`): el filtro de spread (`MAX_SPREAD_PCT`) no se aplicaba en modo
  serverless porque `risk_manager.check()` se llamaba sin el `ticker` del exchange. Ahora se
  trae el ticker antes de correr el chequeo de riesgo, igual que ya hacía `main.py` en modo VPS.
- **Nuevo** (`backtest.py`): backtest del motor de señales sobre histórico real — ver sección
  "Backtesting del motor de señales" más arriba. Requirió agregar el parámetro opcional
  `since` a `ExchangeClient.fetch_ohlcv()` para poder paginar histórico completo.
- **Corregido** (`polymarket_signal_engine.py`): el score podía dispararse solo con factores
  secundarios (rotación de capital, resolución próxima) sin ineficiencia de precio ni momentum
  real detrás — y sin momentum, la dirección se elegía apostando en contra de lo que ya fuera
  el precio más caro, sin ningún fundamento. Ahora ineficiencia o momentum son requisito para
  que la señal exista, rotación/resolución solo suman como bonus encima de eso, y sin momentum
  real no se elige dirección.
- **Nuevo** (`polymarket_signal_engine.py`, `polymarket_main.py`): plan de salida sugerido
  (entrada/target/stop) para señales con momentum real — no hace falta esperar a la
  resolución del mercado para tomar ganancia o cortar pérdida. Configurable con
  `POLYMARKET_STOP_VOL_MULT` y `POLYMARKET_TARGET_RR`.
