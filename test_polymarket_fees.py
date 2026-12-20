"""Tests sin red de la comisión taker de Polymarket (20/12/2026)."""
import os
from types import SimpleNamespace

os.environ.setdefault("SUPABASE_URL", "http://x")
os.environ.setdefault("SUPABASE_KEY", "x")

import pytest

from config import Config
import polymarket_fees as fees
from polymarket_client import PolymarketClient
import supabase_db


def test_defaults():
    assert Config.POLYMARKET_TAKER_FEE_RATE == 0.05
    assert Config.POLYMARKET_FEE_ON_TARGET_EXIT is False
    assert Config.POLYMARKET_RECORD_FEE_RATE is True


def test_fee_per_share():
    assert fees.fee_per_share(0.5, 0.05) == pytest.approx(0.0125)
    assert fees.fee_per_share(0.7, 0.05) == pytest.approx(0.0105)
    assert fees.fee_per_share(0.5, 0) == 0.0
    assert fees.fee_per_share(0.0, 0.05) == 0.0 and fees.fee_per_share(1.0, 0.05) == 0.0
    assert fees.fee_per_share(None, 0.05) == 0.0


def test_net_r_stop_pays_entry_and_exit():
    # entry .60 stop .50 (dist .10) -> bruto -1R; fee = .05*(.6*.4 + .5*.5)/.10 = .245
    r = fees.net_r_multiple(0.60, 0.50, 0.10, 0.05, "stop")
    assert r == pytest.approx(-1.0 - 0.245)


def test_net_r_target_maker_by_default():
    # target .75: bruto +1.5R; solo entrada: .05*.24/.10 = .12
    r = fees.net_r_multiple(0.60, 0.75, 0.10, 0.05, "target")
    assert r == pytest.approx(1.5 - 0.12)
    r2 = fees.net_r_multiple(0.60, 0.75, 0.10, 0.05, "target", fee_on_target_exit=True)
    assert r2 == pytest.approx(1.5 - 0.12 - 0.05 * 0.75 * 0.25 / 0.10)


def test_rate_zero_is_gross():
    assert fees.net_r_multiple(0.60, 0.50, 0.10, 0, "stop") == pytest.approx(-1.0)


def test_zero_stop_distance():
    assert fees.net_r_multiple(0.6, 0.5, 0, 0.05, "stop") is None
    assert fees.fee_in_r(0.6, 0.5, 0, 0.05, "stop") == 0.0


def test_loss_cap_applies_after_fee():
    from risk_manager import clamp_r_multiple
    r = fees.net_r_multiple(0.60, 0.50, 0.10, 0.05, "stop")  # -1.245
    assert clamp_r_multiple(r, 2.0) == pytest.approx(r)
    assert clamp_r_multiple(fees.net_r_multiple(0.6, 0.35, 0.10, 0.05, "stop"), 2.0) == -2.0


@pytest.mark.parametrize("payload,expected", [
    ({"base_fee": 0}, 0.0), ({"base_fee": "200"}, 200.0), ({"baseFee": 30}, 30.0),
    ({"fee_rate_bps": 50}, 50.0), ({"feeRateBps": "7.5"}, 7.5),
    ({"base_fee": -1}, None), ({"base_fee": "abc"}, None), ({}, None), ([], None), (None, None),
])
def test_parse_fee_rate_bps(payload, expected):
    assert PolymarketClient._parse_fee_rate_bps(payload) == expected


def test_fetch_fee_rate_never_raises():
    c = PolymarketClient.__new__(PolymarketClient)
    class S:
        def get(self, *a, **k): raise RuntimeError("red caída")
    c.session = S()
    assert c.fetch_fee_rate_bps("tok") is None


def test_fetch_fee_rate_ok():
    c = PolymarketClient.__new__(PolymarketClient)
    class R:
        def raise_for_status(self): pass
        def json(self): return {"base_fee": 25}
    class S:
        def get(self, url, params=None, timeout=None):
            assert url.endswith("/fee-rate") and params == {"token_id": "tok"}
            return R()
    c.session = S()
    assert c.fetch_fee_rate_bps("tok") == 25.0


class FakeTable:
    def __init__(self, fail_with_col): self.rows, self.fail = [], fail_with_col
    def insert(self, row):
        self.row = row; return self
    def execute(self):
        if self.fail and "fee_rate_bps_at_signal" in self.row:
            raise Exception('column "fee_rate_bps_at_signal" does not exist')
        self.rows.append(self.row)


def _db(fail):
    d = supabase_db.SupabaseDatabase.__new__(supabase_db.SupabaseDatabase) if hasattr(supabase_db, "SupabaseDatabase") else None
    t = FakeTable(fail)
    d.client = SimpleNamespace(table=lambda name: t)
    return d, t


def test_record_signal_with_and_without_migration():
    d, t = _db(False)
    d.record_polymarket_signal("c", "q", "YES", "tok", 0.6, 0.75, 0.5, fee_rate_bps=25)
    assert t.rows[-1]["fee_rate_bps_at_signal"] == 25
    d, t = _db(True)  # migración ausente -> reintenta sin la columna
    d.record_polymarket_signal("c", "q", "YES", "tok", 0.6, 0.75, 0.5, fee_rate_bps=25)
    assert "fee_rate_bps_at_signal" not in t.rows[-1]
    d, t = _db(False)  # sin tasa -> no manda la columna
    d.record_polymarket_signal("c", "q", "YES", "tok", 0.6, 0.75, 0.5)
    assert "fee_rate_bps_at_signal" not in t.rows[-1]
