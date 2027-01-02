# Trader IA 24/7 (lstrade)

Bot de señales y operaciones **simuladas** en cripto y mercados de predicción, con avisos por Telegram y un panel web.
Corre en Vercel (bot y panel) con Supabase como base de datos; cron-job.org lo dispara cada pocos minutos.

> ⚠️ Con `LIVE_TRADING=true`, el módulo de cripto opera con dinero real. No es asesoría financiera.

## Módulos

| Módulo | Qué hace | Estado |
|---|---|---|
| **Cripto** | Señales en spot (ccxt) con stop y objetivo; tamaño según el riesgo | Activo. Real solo si `LIVE_TRADING=true` |
| **Polymarket** | Detecta mercados con movimiento y los compra en simulado (máx. 3 a la vez) | Activo, simulado |
| **BTC 15m** | Contratos "Bitcoin sube o baja en 15 minutos" de Polymarket | Activo, simulado |
| **MLB** | Béisbol en Polymarket | Activo, simulado |
| **Clima** | Temperatura en Polymarket | Detenido por decisión (acertaba poco); oculto en el panel |
| **Kalshi** | Reemplazado por BTC 15m | Apagado (`KALSHI_ENABLED=false`) |

### BTC 15m: la regla

Compra el lado que va ganando y espera a la resolución oficial (Chainlink BTC/USD, promedio de 60 s) si:

- BTC está al menos **$20** a favor de ese lado,
- la compra cuesta entre **70¢ y 89¢**, con spread de 5¢ o menos,
- faltan entre **1 y 9 minutos**,
- no hay ya una señal en ese contrato y hay menos de 3 abiertas.

Apuesta $1 como mínimo, desde un saldo de $10. En los datos medidos hasta el 02/01/2027 la regla **ni gana ni pierde**
(244 apuestas, 81% de acierto, +0,3 centavos por dólar): es un experimento en simulado, no una ventaja probada.

Cada corrida guarda una muestra en `btc15m_shadow`. Para volver a medir, pega `tools/medir_btc15m.sql` en el
SQL Editor de Supabase.

### Polymarket

Cada señal llega en un solo mensaje: "Nueva apuesta" si se compró, o "Señal" con el motivo si no
(lo más común: ya hay 3 abiertas, `POLYMARKET_MAX_OPEN_POSITIONS`). Las no compradas se siguen, pero no mueven el saldo.

## Avisos y panel

- **Telegram:** señales, cierres con ganancia o pérdida y saldo, frenos de seguridad, y un "todo en orden" tras 6 h sin avisos.
  En cripto con `AUTO_EXECUTE=false`, el aviso trae botones para aprobar o rechazar.
- **Panel** (`dashboard/`, Next.js): entra con contraseña y abre en **Resumen** (cuánto vas ganando o perdiendo,
  qué necesita atención y qué está abierto). Cada módulo tiene su pestaña.

## Freno de seguridad (cripto)

Si el saldo cae `MAX_DRAWDOWN_KILL_PCT` (15%) desde su máximo, cripto se detiene hasta que lo reinicies desde el
panel o con `python main.py --reset-halt`. Antes de eso, el tamaño de las posiciones se va reduciendo.

## Despliegue

### 1. Supabase
En una base **nueva**, corre en el *SQL Editor* `schema.sql` y después los archivos de `migrations/`.
No repitas las migraciones en una base en uso: `btc15m_paper_and_reset_kalshi.sql` borra el historial de Kalshi.
Guarda la URL del proyecto y la clave `service_role` (solo del lado del servidor).

### 2. Vercel: el bot (raíz del repo)
Un solo punto de entrada, `app.py` (FastAPI). Variables mínimas:
`SUPABASE_URL`, `SUPABASE_KEY`, `CRON_SECRET`, `NOTIFY_TELEGRAM=true`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`,
`TELEGRAM_WEBHOOK_SECRET`, `EXCHANGE_ID`, `API_KEY`, `API_SECRET`, `SYMBOLS`, `LIVE_TRADING`, `AUTO_EXECUTE`.
La lista completa está en `.env.example`. La API key del exchange debe ir **sin permiso de retiro**.

### 3. Vercel: el panel (`dashboard/`)
Variables: `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `DASHBOARD_PASSWORD`, y `LSTRADE_API_URL` (URL del bot, para la
tarjeta en vivo de BTC 15m) con `LSTRADE_CRON_SECRET`.

### 4. Telegram
```bash
curl -X POST "https://api.telegram.org/bot<TOKEN>/setWebhook" \
  -d "url=https://<tu-bot>.vercel.app/api/telegram_webhook" \
  -d "secret_token=<TELEGRAM_WEBHOOK_SECRET>"
```

### 5. cron-job.org
Un trabajo por ruta, con la cabecera `Authorization: Bearer <CRON_SECRET>`. El cron propio de Vercel (plan gratis)
solo corre una vez al día. Usa minutos distintos para que no arranquen todos a la vez.

| Ruta | Frecuencia | Expresión |
|---|---|---|
| `/api/cycle` | 10 min | `1,11,21,31,41,51 * * * *` |
| `/api/manage_positions` | 5 min | `4-59/5 * * * *` |
| `/api/polymarket_cycle` | 10 min | `7,17,27,37,47,57 * * * *` |
| `/api/polymarket_resolve` | 30 min | `12,42 * * * *` |
| `/api/btc15m_cycle` | 2 min | `*/2 * * * *` |
| `/api/btc15m_resolve` | 5 min | `3-59/5 * * * *` |
| `/api/mlb_cycle` | 30 min | `2,32 * * * *` |
| `/api/mlb_track_results` | 60 min | `16 * * * *` |

Clima (`/api/weather_cycle`, `/api/weather_track_results`) y Kalshi (`/api/kalshi_cycle`, `/api/kalshi_resolve`)
no necesitan cron mientras estén apagados.

Rutas sin cron: `/api/btc15m_status` y `/api/polymarket_history` (las consulta el panel), `/api/reset_halt` y
`/api/telegram_webhook`.

## Correrlo en tu equipo o en un VPS

```bash
git clone https://github.com/LS-Tech-Lab/lstrade.git && cd lstrade
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # completa tus claves
python main.py --once         # cripto, un ciclo
python polymarket_main.py --once
```

En este modo se guarda en SQLite (`db.py`). BTC 15m necesita Supabase. Para dejarlo fijo en un VPS hay un servicio
de systemd en `deploy/trader-ia.service`.

## Pruebas

```bash
pip install pytest
python -m pytest -q $(grep -o 'pytest -q .*' .github/workflows/ci.yml | cut -d' ' -f3-)
node --test dashboard/test/*.mjs
cd dashboard && npm ci && npm run build
```

## Dónde está cada cosa

| Ruta | Contenido |
|---|---|
| `app.py` | Rutas del bot en Vercel |
| `config.py` | Todos los ajustes y sus valores por defecto |
| `signal_engine.py`, `risk_manager.py`, `position_manager.py` | Cripto |
| `polymarket_*.py` | Polymarket |
| `btc15m_engine.py`, `btc15m_cycle.py` | BTC 15m |
| `mlb_signal_engine.py`, `weather_signal_engine.py`, `kalshi_*.py` | MLB, Clima, Kalshi |
| `telegram_format.py`, `telegram_notifier.py` | Formato y envío de mensajes |
| `supabase_db.py`, `db.py` | Base de datos (Supabase / SQLite) |
| `dashboard/` | Panel web |
| `migrations/`, `schema.sql` | Base de datos |
| `tools/medir_btc15m.sql` | Medición de BTC 15m |
| [`docs/HERRAMIENTAS.md`](docs/HERRAMIENTAS.md) | Backtests, calibración y reportes |
| [`docs/HISTORIAL.md`](docs/HISTORIAL.md) | Historial de cambios |

Al cambiar reglas, rutas o variables, actualiza este README, `.env.example` y `docs/HISTORIAL.md`.
