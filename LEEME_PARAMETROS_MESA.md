# Parámetros mesa de trading → módulo cripto (2027-01-01)

Mapeo de las 10 fichas a knobs reales de lstrade/tradels.

## Guardián (ficha 8)
| Parámetro | Valor | Antes |
|-----------|-------|-------|
| `RISK_PCT_PER_TRADE` | **0,5 %** | 1,0 % |
| `CRYPTO_PRICE_MAX_AGE_S` | **60 s** | 90 s |
| `CRYPTO_MAX_DAILY_LOSS_PCT` | **2 %** | 3 % |
| `CRYPTO_MAX_OPEN_RISK_PCT` | **3 %** | (nuevo) |
| `MAX_DRAWDOWN_KILL_PCT` | 15 % | ya existía |

Stop obligatorio y circuit breaker por DD ya estaban.

## Datos (ficha 2)
| Parámetro | Valor |
|-----------|-------|
| `CRYPTO_MAD_LIMIT` | 3,5 (rareza MAD) |
| `CRYPTO_TICK_VS_CANDLE_MAX_PCT` | **0,5 %** ticker vs precio de vela |
| No inventar precios | sin cambios (OHLCV del exchange) |

## Volatilidad (ficha 4)
| Parámetro | Valor |
|-----------|-------|
| `CRYPTO_USE_TARGET_VOL_SIZING` | true |
| `CRYPTO_TARGET_VOL_PCT` | 1,0 (métrica de barra del bot) |
| `tamaño` | `min(1, max(0,25, target/vol))` × régimen low/normal/high/extreme |
| Régimen extreme mult | 0,25 (≈ vol 40 % → 25 % tamaño en la ficha) |

## Explorador (ficha 3)
| Parámetro | Valor |
|-----------|-------|
| `CRYPTO_ROUND_TRIP_COST` | 0,002 (~0,1 % por lado) |
| `CRYPTO_MIN_SCORE` | 0,035 |
| `CRYPTO_ALLOW_REVERSION` | false |
| `CRYPTO_MIN_VOLUME_RATIO` | 1,0 |

## Ejecución (ficha 9)
| Parámetro | Valor |
|-----------|-------|
| `CRYPTO_MAX_ORDER_BAR_VOL_FRAC` | 0,01 (reservado; plan/order book) |
| Paper / fill real | ya implementado |
| Stop en exchange | ya implementado |
| Sin IA entre señal y orden | sí |

## Jefe / Auditor / Juez
- Halt + reminder Telegram (Jefe operativo)
- `crypto_skip_tally` + stats por setup (Auditor)
- No se baja el listón estadístico automáticamente (Juez)

## Archivos
`config.py` · `risk_manager.py` · `signal_engine.py` · `app.py`

## Env opcionales (Vercel)
```
RISK_PCT_PER_TRADE=0.5
CRYPTO_PRICE_MAX_AGE_S=60
CRYPTO_MAX_DAILY_LOSS_PCT=2
CRYPTO_MAX_OPEN_RISK_PCT=3
CRYPTO_TARGET_VOL_PCT=1
CRYPTO_USE_TARGET_VOL_SIZING=true
```
