"""Tests del motor cripto post-auditoría (MAD, score neto, evaluate_crypto_setup)."""
import math
import pytest
import signal_engine as se


def _candles(n=80, start=100.0, drift=0.002, noise=0.001):
    import random
    random.seed(7)
    price = start
    out = []
    for i in range(n):
        o = price
        c = price * (1 + drift + random.uniform(-noise, noise))
        h = max(o, c) * 1.001
        l = min(o, c) * 0.999
        out.append({"ts": i, "o": o, "h": h, "l": l, "c": c, "v": 100 + i})
        price = c
    return out


def test_mad_flags_spike():
    closes = [100.0] * 40 + [100.0, 150.0]  # spike
    # build fake closes list via function
    score, ok = se.last_return_mad_score(closes, lookback=30, limit=3.5)
    assert score is not None
    assert ok is False
    assert score > 3.5


def test_mad_ok_on_calm():
    closes = [100 + 0.1 * i for i in range(50)]
    score, ok = se.last_return_mad_score(closes, lookback=30, limit=3.5)
    assert ok is True


def test_evaluate_returns_diag_on_reject():
    candles = _candles(n=40, drift=0.0, noise=0.0001)  # flat → low vol_ratio maybe
    # force low volume
    for c in candles:
        c["v"] = 1
    sig, why, diag = se.evaluate_crypto_setup(candles, min_score=0.03, round_trip_cost=0.0)
    assert sig is None
    assert why is not None
    assert "n_candles" in diag


def test_generate_signal_trend_can_pass():
    candles = _candles(n=90, drift=0.004, noise=0.001)
    for c in candles:
        c["v"] = 500
    sig = se.generate_signal(candles, min_score=0.01, round_trip_cost=0.0)
    # may or may not pass RSI/score; at least no crash
    if sig is not None:
        assert sig["direction"] in ("LONG", "SHORT")
        assert "confidence_tier" in sig
        assert "volatility_regime" in sig
        assert sig["score"] <= sig.get("score_gross", sig["score"]) + 1e-9


def test_classify_vol_regime():
    assert se.classify_vol_regime(0.001) == "calma"
    assert se.classify_vol_regime(0.015) == "normal"
    assert se.classify_vol_regime(0.04) == "caos"
