# Ajuste señales — BTC 15m + Cripto (2027-01-01)

## Problema
- **BTC 15m**: casi nunca emitía (EV manual 6%, confirmación 45s, ventana ≥5 min).
- **Cripto**: score penalizaba mucho la volatilidad y admitía REVERSION (ruido); acierto flojo.

## BTC 15m (`btc15m-manual-v4`)
| Parámetro | Antes | Ahora |
|-----------|-------|-------|
| MIN_EV_NET | 0.04 | **0.03** |
| MIN_EV_MANUAL | 0.06 | **0.035** |
| CONFIRM_S | 45 | **25** |
| MIN_LEFT_MANUAL_S | 300 | **210** |
| MAX_LEFT_MANUAL_S | 720 | **780** |
| MIN_PROB | 0.45 | **0.48** |

## Cripto
- Penalización de vol en score: `×1.5` → **`×0.7`**
- REVERSION **desactivada** por defecto (`CRYPTO_ALLOW_REVERSION=false`)
- Filtro **tendencia desalineada** (momentum vs SMA)
- `CRYPTO_MIN_SCORE` 0.05 → **0.035**
- `DEFAULT_ROUND_TRIP_COST=0` en llamadas bare (CI); producción sigue pasando `CRYPTO_ROUND_TRIP_COST`

## Archivos a subir
- `config.py`
- `signal_engine.py`
- `app.py`
- `btc15m_engine.py`
- `btc15m_cycle.py`

## Tras deploy
1. Cron BTC 15m debería empezar a devolver `status=signal` o `confirmando` con más frecuencia.
2. Panel: `model_version` = `btc15m-manual-v4`.
3. Cripto: menos señales de tipo REVERSION; historial de acierto debería mejorar en 1–2 semanas.
4. Si BTC 15m sigue seco, bajar en Vercel env `BTC15M_MIN_EV_MANUAL=0.025` (no tocar código).
