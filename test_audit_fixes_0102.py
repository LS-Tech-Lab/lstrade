"""Sin red: cupo y P&L del paper de Polymarket, y precio a batir de Binance 15m."""
from types import SimpleNamespace

import pytest

import binance15m_cycle as bn
from db import Database
from polymarket_track_results import _settle_paper


def _add(db, cid, mode, fill=None, shares=None):
    db.record_polymarket_signal(cid, "q", "YES", "t", 0.5, 0.7, 0.3, is_paper=True,
                                stake_dollars=fill * shares if fill else None,
                                shares=shares, fill_price=fill, execution_mode=mode)


def test_only_fills_take_a_slot():
    db = Database(":memory:")
    _add(db, "a", "paper", 0.5, 2)
    _add(db, "b", "rejected")
    _add(db, "c", None)
    assert db.count_open_polymarket_positions(is_paper=True) == 1


def test_paper_pnl_uses_fill_and_fees():
    db = Database(":memory:")
    _add(db, "a", "paper", 0.52, 2.0)
    sig = dict(db.get_open_polymarket_signals()[0])
    cfg = SimpleNamespace(POLYMARKET_TAKER_FEE_RATE=0.05, POLYMARKET_FEE_ON_TARGET_EXIT=False)
    pnl, pct, fill = _settle_paper(db, sig, 0.30, "stop", cfg)
    expected = 2.0 * (0.30 - 0.52 - 0.05 * 0.52 * 0.48 - 0.05 * 0.30 * 0.70)
    assert pnl == pytest.approx(expected)
    assert pct == pytest.approx(expected / 1.04 * 100) and fill == 0.52
    assert db.last_equity("polymarket") == pytest.approx(20.0 + expected)


class _Resp:
    def __init__(self, rows):
        self.rows = rows

    def raise_for_status(self):
        pass

    def json(self):
        return self.rows


class _Session:
    def __init__(self, rows):
        self.rows = rows

    def get(self, url, params=None, timeout=None):
        return _Resp(self.rows)


def test_price_to_beat_is_window_open_never_current_price():
    start = 1_800_000_000
    topic = {"slug": "s", "startDate": start, "endDate": start + 900}
    ok = bn._build_contract_from_topic(topic, {}, None, None, start + 300,
                                       _Session([[start * 1000, "100.5", "0", "0", "999"]]))
    assert ok["price_to_beat"] == 100.5
    later = _Session([[(start + 60) * 1000, "100.5", "0", "0", "999"]])
    assert bn._build_contract_from_topic(topic, {}, None, None, start + 300, later)["price_to_beat"] is None
