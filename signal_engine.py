"""
Motor de señales cripto — filtros de Volumen, RSI, MTF, calidad de dato y coste.

Auditoría 28/12/2026 (marco mesa de trading):
  - Datos: rareza MAD sobre el último retorno; no operar vela outlier sin confirmación.
  - Explorador: score neto tras coste round-trip estimado.
  - Volatilidad: etiqueta calma/normal/caos en la señal (el tamaño lo aplica RiskManager).
  - Diagnóstico: evaluate_crypto_setup devuelve motivo de descarte (para panel / bitácora).
"""
import math
import indicators as ind

# Coste round-trip por defecto (0,1 % por lado ≈ 0,2 % ida y vuelta).
DEFAULT_ROUND_TRIP_COST = 0.0  # CI/bare calls; producción pasa CRYPTO_ROUND_TRIP_COST desde app
# Límite de rareza MAD (misma idea: 0,6745 × |x−mediana| / MAD). Por encima → bloqueo.
DEFAULT_MAD_LIMIT = 3.5
MAD_CONST = 0.6745


def compute_indicator_snapshot(candles):
    """Indicadores informativos para dashboard; no decide operaciones."""
    if len(candles) < 30:
        return None

    closes = [c["c"] for c in candles]
    sma_short = ind.sma(candles, 10)
    sma_long = ind.sma(candles, 30)
    ema_mid = ind.ema(candles, 20)
    ema_trend = ind.ema(candles, 50)
    rsi_val = ind.rsi(candles, 14)
    atr_val = ind.atr(candles, 14)
    vol_ratio = ind.volume_ratio(candles, 20)
    vol = ind.rolling_return_stdev(candles, 10)

    if sma_short is None or sma_long is None:
        return None

    momentum = (closes[-1] - closes[-6]) / closes[-6] if len(closes) > 6 and closes[-6] else None
    trend_align = (sma_short - sma_long) / sma_long if sma_long else None
    mad_score, mad_ok = last_return_mad_score(closes)

    return {
        "price": float(closes[-1]),
        "rsi": float(rsi_val) if rsi_val is not None else None,
        "atr": float(atr_val) if atr_val is not None else None,
        "atr_pct": float(atr_val / closes[-1] * 100) if atr_val is not None and closes[-1] else None,
        "volume_ratio": float(vol_ratio) if vol_ratio is not None else None,
        "volatility": float(vol) if vol is not None else None,
        "volatility_regime": classify_vol_regime(vol),
        "momentum": float(momentum) if momentum is not None else None,
        "trend_align": float(trend_align) if trend_align is not None else None,
        "ema_mid": float(ema_mid) if ema_mid is not None else None,
        "ema_trend": float(ema_trend) if ema_trend is not None else None,
        "trend_bias": "LONG" if (ema_mid and ema_trend and ema_mid > ema_trend) else "SHORT",
        "mad_score": mad_score,
        "mad_ok": mad_ok,
    }


def classify_vol_regime(vol, calm=0.008, chaos=0.025):
    """vol = stdev de retornos ~10 velas (fracción, no %)."""
    if vol is None:
        return "unknown"
    if vol < calm:
        return "calma"
    if vol >= chaos:
        return "caos"
    return "normal"


def last_return_mad_score(closes, lookback=30, limit=DEFAULT_MAD_LIMIT):
    """
    Rareza del último retorno 1-barra vs mediana/MAD de los retornos recientes.
    rareza = 0,6745 × |r − mediana| / MAD. Si MAD≈0, solo bloquea si el salto es material.
    Devuelve (score|None, ok:bool).
    """
    if len(closes) < lookback + 2:
        return None, True
    rets = []
    window = closes[-(lookback + 1):]
    for i in range(1, len(window)):
        if window[i - 1]:
            rets.append((window[i] - window[i - 1]) / window[i - 1])
    if len(rets) < 10:
        return None, True
    last = rets[-1]
    hist = sorted(rets[:-1])
    mid = len(hist) // 2
    median = hist[mid] if len(hist) % 2 else 0.5 * (hist[mid - 1] + hist[mid])
    abs_dev = sorted(abs(r - median) for r in hist)
    mid2 = len(abs_dev) // 2
    mad = abs_dev[mid2] if len(abs_dev) % 2 else 0.5 * (abs_dev[mid2 - 1] + abs_dev[mid2])
    if mad < 1e-12:
        # Serie plana: un salto > 1% se considera sospechoso
        score = abs(last) / 0.01
        return round(score, 2), abs(last) < 0.015
    score = MAD_CONST * abs(last - median) / mad
    return round(score, 2), score <= limit


def _setup_type(last, rolling_max, rolling_min, momentum, trend_align):
    if last >= rolling_max * 0.998 and momentum > 0:
        return "RUPTURA"
    if momentum > 0 and last < rolling_max * 0.99 and last > rolling_min * 1.01:
        return "PULLBACK"
    if abs(trend_align) > 0.004:
        return "CONTINUACION"
    if (momentum > 0) != (trend_align > 0) and abs(trend_align) > 0.0008:
        return "REVERSION"
    return "MOMENTUM"


def evaluate_crypto_setup(
    candles,
    higher_tf_candles=None,
    btc_bias=None,
    min_score=0.03,
    round_trip_cost=DEFAULT_ROUND_TRIP_COST,
    mad_limit=DEFAULT_MAD_LIMIT,
    allow_reversion=False,
    min_volume_ratio=1.0,
    allow_ruptura=True,
):
    """
    Evalúa un setup cripto. Devuelve (señal|None, motivo|None, diag:dict).

    motivo no-None implica señal None. diag siempre aporta contexto (panel / auditor).
    """
    diag = {"n_candles": len(candles) if candles else 0, "_allow_reversion": bool(allow_reversion),
            "_allow_ruptura": bool(allow_ruptura)}

    if not candles or len(candles) < 30:
        return None, "pocas_velas", diag

    closes = [c["c"] for c in candles]
    mad_score, mad_ok = last_return_mad_score(closes, limit=mad_limit)
    diag["mad_score"] = mad_score
    if not mad_ok:
        return None, "dato_raro_mad", diag

    sma_short = ind.sma(candles, 10)
    sma_long = ind.sma(candles, 30)
    ema_mid = ind.ema(candles, 20)
    ema_trend = ind.ema(candles, 50)

    if sma_short is None or sma_long is None or ema_mid is None or ema_trend is None:
        return None, "indicadores_incompletos", diag

    momentum = (closes[-1] - closes[-6]) / closes[-6] if closes[-6] else 0.0
    trend_align = (sma_short - sma_long) / sma_long
    vol = ind.rolling_return_stdev(candles, 10)
    rsi_val = ind.rsi(candles, 14)
    atr_val = ind.atr(candles, 14)
    vol_ratio = ind.volume_ratio(candles, 20)

    diag.update({
        "momentum": momentum,
        "trend_align": trend_align,
        "vol": vol,
        "rsi": rsi_val,
        "vol_ratio": vol_ratio,
    })

    if vol is None or atr_val is None or rsi_val is None or vol_ratio is None:
        return None, "indicadores_incompletos", diag

    # Volumen (Datos/Explorador): sin fuerza no hay entrada
    min_vol_ratio = float(min_volume_ratio if min_volume_ratio is not None else 1.0)
    if vol_ratio < min_vol_ratio:
        return None, "volumen_bajo", diag

    direction = "LONG" if momentum >= 0 else "SHORT"
    if direction == "LONG" and rsi_val > 78:
        return None, "rsi_sobrecompra", diag
    if direction == "SHORT" and rsi_val < 22:
        return None, "rsi_sobreventa", diag

    # Alineación tendencia: momentum y SMA deben apuntar al mismo lado
    # (salvo setups de reversión explícitos más abajo).
    if momentum * trend_align < 0 and abs(trend_align) > 0.001:
        # desalineado moderado → solo se permite si luego se clasifica REVERSION
        diag["trend_desalineado"] = True
    else:
        diag["trend_desalineado"] = False

    if higher_tf_candles and len(higher_tf_candles) >= 50:
        ht_ema_50 = ind.ema(higher_tf_candles, 50)
        ht_last_close = higher_tf_candles[-1]["c"]
        if ht_ema_50 is not None:
            if direction == "LONG" and ht_last_close < ht_ema_50:
                return None, "mtf_contra", diag
            if direction == "SHORT" and ht_last_close > ht_ema_50:
                return None, "mtf_contra", diag

    if btc_bias and btc_bias.get("direction") in ("LONG", "SHORT"):
        btc_dir = btc_bias["direction"]
        if direction == "LONG" and btc_dir == "SHORT":
            return None, "btc_bias_contra", diag
        if direction == "SHORT" and btc_dir == "LONG":
            return None, "btc_bias_contra", diag

    # Score bruto y neto tras coste (Explorador: si comisiones se comen la idea, fuera)
    score_gross = abs(momentum) * 1.2 + abs(trend_align) * 0.8 - vol * 0.7
    if vol_ratio > 1.5:
        score_gross += 0.02
    if vol_ratio > 2.0:
        score_gross += 0.02
    cost = float(round_trip_cost or 0.0)
    score = score_gross - cost
    diag["score_gross"] = score_gross
    diag["score_net"] = score
    diag["round_trip_cost"] = cost

    if score < min_score:
        return None, "score_bajo", diag

    last = closes[-1]
    rolling_max = max(c["h"] for c in candles[-20:])
    rolling_min = min(c["l"] for c in candles[-20:])
    setup_type = _setup_type(last, rolling_max, rolling_min, momentum, trend_align)

    # REVERSION en 1h suele ser ruido; off por defecto (CRYPTO_ALLOW_REVERSION).
    # Si el caller no pasa allow_reversion, usamos False.
    allow_rev = diag.get("_allow_reversion", False)
    if setup_type == "REVERSION" and not allow_rev:
        return None, "reversion_desactivada", diag
    if setup_type == "RUPTURA" and not diag.get("_allow_ruptura", True):
        return None, "ruptura_desactivada", diag
    # Si está desalineado y NO es reversión permitida, fuera
    if diag.get("trend_desalineado") and setup_type != "REVERSION":
        return None, "tendencia_desalineada", diag

    raw_conf = min(1.0, max(0.0, abs(momentum) * 30 + abs(trend_align) * 50 - vol * 3 + 0.3))
    confidence = max(1, min(5, round(raw_conf * 5)))
    vol_regime = classify_vol_regime(vol)

    # Tier A/B/C para priorizar (manual o auto)
    if confidence >= 4 and score >= min_score + 0.02 and vol_regime != "caos":
        tier = "A"
    elif confidence >= 3 and score >= min_score:
        tier = "B"
    else:
        tier = "C"

    signal = {
        "type": setup_type,
        "direction": direction,
        "confidence": confidence,
        "confidence_tier": tier,
        "momentum": float(momentum),
        "trend_align": float(trend_align),
        "volatility": float(vol),
        "volatility_regime": vol_regime,
        "rsi": float(rsi_val),
        "atr": float(atr_val),
        "volume_ratio": float(vol_ratio),
        "price": float(last),
        "score": float(score),
        "score_gross": float(score_gross),
        "mad_score": mad_score,
        "round_trip_cost": cost,
    }
    return signal, None, diag


def generate_signal(
    candles,
    higher_tf_candles=None,
    btc_bias=None,
    min_score=0.03,
    round_trip_cost=DEFAULT_ROUND_TRIP_COST,
    mad_limit=DEFAULT_MAD_LIMIT,
    allow_reversion=False,
    min_volume_ratio=1.0,
):
    """API estable: None si no hay setup; dict señal si pasa todos los filtros."""
    signal, _why, _diag = evaluate_crypto_setup(
        candles,
        higher_tf_candles=higher_tf_candles,
        btc_bias=btc_bias,
        min_score=min_score,
        round_trip_cost=round_trip_cost,
        mad_limit=mad_limit,
        allow_reversion=allow_reversion,
    )
    return signal
