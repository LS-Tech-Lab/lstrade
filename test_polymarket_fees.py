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


FULL = {"fd": {"r": 0.05, "e": 1, "to": True}, "tbf": 0}


def test_parse_fee_details_full():
    assert PolymarketClient._parse_fee_details(FULL) == {"rate": 0.05, "exponent": 1.0, "taker_only": True, "taker_base_fee_bps": 0.0}


@pytest.mark.parametrize("payload", [None, [], {}, {"fd": None}, {"fd": {}}, {"fd": {"r": "abc"}}, {"fd": {"r": -1}}, "x"])
def test_parse_fee_details_invalid(payload):
    assert PolymarketClient._parse_fee_details(payload) is None


def test_parse_fee_details_partial():
    assert PolymarketClient._parse_fee_details({"tbf": 25}) == {"rate": None, "exponent": None, "taker_only": None, "taker_base_fee_bps": 25.0}
    assert PolymarketClient._parse_fee_details({"fd": {"r": 0.03}})["rate"] == 0.03


def test_fetch_fee_details_never_raises():
    c = PolymarketClient.__new__(PolymarketClient)
    class S:
        def get(self, *a, **k): raise RuntimeError("red caída")
    c.session = S()
    assert c.fetch_market_fee_details("0xabc") is None


def test_fetch_fee_details_ok_and_url():
    c = PolymarketClient.__new__(PolymarketClient)
    class R:
        def raise_for_status(self): pass
        def json(self): return FULL
    class S:
        def get(self, url, timeout=None):
            assert url.endswith("/clob-markets/0xabc")
            return R()
    c.session = S()
    assert c.fetch_market_fee_details("0xabc")["rate"] == 0.05


class FakeTable:
    """Falla si el insert trae alguna de las columnas indicadas (migración ausente)."""
    def __init__(self, missing=()):
        self.rows, self.missing, self.patches = [], missing, []
    def insert(self, row):
        self.row = row; self.op = "insert"; return self
    def update(self, patch):
        self.patch = patch; self.op = "update"; return self
    def eq(self, col, val):
        return self
    def execute(self):
        if self.op == "update":
            self.patches.append(self.patch); return
        for c in self.missing:
            if c in self.row:
                raise Exception(f'column "{c}" does not exist')
        self.rows.append(self.row)


def _db(missing=()):
    d = supabase_db.SupabaseDatabase.__new__(supabase_db.SupabaseDatabase)
    t = FakeTable(missing)
    d.client = SimpleNamespace(table=lambda name: t)
    return d, t


DETAILS = {"rate": 0.05, "exponent": 1.0, "taker_only": True, "taker_base_fee_bps": 0.0}


def test_record_signal_full():
    d, t = _db()
    d.record_polymarket_signal("c", "q", "YES", "tok", 0.6, 0.75, 0.5, fee_details=DETAILS)
    r = t.rows[-1]
    assert r["fee_rate_r"] == 0.05 and r["fee_exponent"] == 1.0 and r["taker_base_fee_bps"] == 0.0
    assert r["max_price_seen"] == 0.6 and r["min_price_seen"] == 0.6


def test_record_signal_without_fee_migration():
    d, t = _db(("fee_rate_r", "fee_exponent", "taker_base_fee_bps"))
    d.record_polymarket_signal("c", "q", "YES", "tok", 0.6, 0.75, 0.5, fee_details=DETAILS)
    r = t.rows[-1]
    assert "fee_rate_r" not in r and r["max_price_seen"] == 0.6


def test_record_signal_without_any_audit_migration():
    d, t = _db(("fee_rate_r", "fee_exponent", "taker_base_fee_bps", "max_price_seen", "min_price_seen"))
    d.record_polymarket_signal("c", "q", "YES", "tok", 0.6, 0.75, 0.5, fee_details=DETAILS)
    r = t.rows[-1]
    assert "max_price_seen" not in r and r["entry"] == 0.6   # la señal se guarda igual


def test_record_signal_no_details():
    d, t = _db()
    d.record_polymarket_signal("c", "q", "YES", "tok", 0.6, 0.75, 0.5)
    assert "fee_rate_r" not in t.rows[-1]


def test_record_signal_real_error_still_raises():
    d, t = _db()
    t.execute = lambda: (_ for _ in ()).throw(Exception("network down"))
    with pytest.raises(Exception, match="network down"):
        d.record_polymarket_signal("c", "q", "YES", "tok", 0.6, 0.75, 0.5, fee_details=DETAILS)


def test_update_extremes_patch_and_never_raises():
    d, t = _db()
    d.update_polymarket_price_extremes(5, 0.70, None)
    assert t.patches[-1] == {"max_price_seen": 0.70}
    d.update_polymarket_price_extremes(5, None, None)
    assert len(t.patches) == 1                      # nada que guardar
    t.execute = lambda: (_ for _ in ()).throw(Exception("boom"))
    d.update_polymarket_price_extremes(5, 0.8, 0.4)  # no lanza


# ---- seguimiento: extremos de precio
import polymarket_track_results as trk


class ExtDB:
    def __init__(self): self.resolved, self.ext = [], []
    def resolve_polymarket_signal(self, *a, **k): self.resolved.append((a, k)); return True
    def apply_r_multiple_pnl(self, *a, **k): return 20.0
    def last_equity(self, module="crypto"): return 20.0
    def peak_equity_window(self, module="crypto", days=7.0): return 20.0
    def update_polymarket_price_extremes(self, sid, mx, mn): self.ext.append((sid, mx, mn))


class ExtClient:
    def __init__(self, bid, ask): self.book = {"best_bid": bid, "best_ask": ask, "liquidity": 9999}
    def fetch_order_book_snapshot(self, token_id, timeout=None): return self.book
    def fetch_price_history(self, *a, **k): return []
    def fetch_clob_market(self, cid): return None
    def fetch_order_book_liquidity(self, t): return 9999


def _sig(**o):
    s = {"id": 11, "token_id": "t", "condition_id": "c", "direction": "YES", "question": "A vs. B",
         "entry": 0.60, "target": 0.90, "stop": 0.40}
    s.update(o); return s


def _track(sig, bid, ask):
    db = ExtDB()
    trk.check_open_signals(db, ExtClient(bid, ask), SimpleNamespace(enabled=False), Config, open_signals=[sig])
    return db


def test_tracking_saves_new_max_and_min():
    assert _track(_sig(), 0.65, 0.67).ext == [(11, pytest.approx(0.66), None)]          # +6c sobre el entry
    assert _track(_sig(), 0.51, 0.53).ext == [(11, None, pytest.approx(0.52))]          # -8c


def test_tracking_ignores_small_moves_and_respects_stored_extremes():
    assert _track(_sig(), 0.595, 0.605).ext == []                                        # <1c
    assert _track(_sig(max_price_seen=0.70), 0.65, 0.67).ext == []                       # no supera el máximo previo


def test_tracking_extremes_failure_does_not_block_resolution():
    class BoomDB(ExtDB):
        def update_polymarket_price_extremes(self, *a): raise RuntimeError("db caída")
    db = BoomDB()
    trk.check_open_signals(db, ExtClient(0.30, 0.34), SimpleNamespace(enabled=False), Config, open_signals=[_sig()])
    assert db.resolved                                                                   # el stop igual se resolvió


# ---- contabilidad al bid observado (25/12/2026)
from polymarket_fees import accounting_exit_price


def test_accounting_exit_price():
    assert accounting_exit_price(0.40, 0.31) == 0.31
    assert accounting_exit_price(0.40, 0.31, enabled=False) == 0.40
    for bad in (None, 0, 0.0, 1.0, 1.2, -0.1, "x"):
        assert accounting_exit_price(0.40, bad) == 0.40


def test_default_account_at_bid():
    assert Config.POLYMARKET_ACCOUNT_AT_OBSERVED_BID is True


class CaptureDB(ExtDB):
    def __init__(self): super().__init__(); self.r = []
    def apply_r_multiple_pnl(self, module, r, *a, **k): self.r.append(r); return 20.0


def _resolve(bid, ask, at_bid=True):
    class Cfg(Config):
        POLYMARKET_ACCOUNT_AT_OBSERVED_BID = at_bid
        POLYMARKET_TAKER_FEE_RATE = 0.0
        MAX_LOSS_R = 99.0
    db = CaptureDB()
    trk.check_open_signals(db, ExtClient(bid, ask), SimpleNamespace(enabled=False), Cfg, open_signals=[_sig()])
    return db


def test_stop_booked_at_observed_bid():
    # entry .60 stop .40 (dist .20); el libro se cayó: bid .30 -> R = (.30-.60)/.20 = -1.5 (al nivel sería -1.0)
    db = _resolve(0.30, 0.34, at_bid=True)
    assert db.resolved[0][0][1] == 0.40                 # la tabla guarda el NIVEL
    assert db.resolved[0][1]["observed_exit_bid"] == 0.30
    assert db.r == [pytest.approx(-1.5)]
    assert _resolve(0.30, 0.34, at_bid=False).r == [pytest.approx(-1.0)]


def test_target_booked_at_observed_bid():
    # target .90: bid .93 -> R = (.93-.60)/.20 = +1.65 (al nivel +1.5)
    db = _resolve(0.93, 0.95, at_bid=True)
    assert db.r == [pytest.approx(1.65)]
