"""Tests sin red de los ajustes de Polymarket de la auditoría del 19/12/2026:
piso de precio de entrada y registro del precio observado al resolver."""
import os
from types import SimpleNamespace

os.environ.setdefault("SUPABASE_URL", "http://x")
os.environ.setdefault("SUPABASE_KEY", "x")

import pytest

from config import Config
import polymarket_signal_engine as eng
import polymarket_track_results as trk
import supabase_db


def cfg(floor=0.50):
    return SimpleNamespace(POLYMARKET_MIN_ENTRY_PRICE=floor, POLYMARKET_MIN_ENTRY_LIQUIDITY=500.0)


def signal(entry=0.50):
    return {"direction": "YES", "market": {"yes_price": entry, "no_price": 1 - entry},
            "trade_plan": {"entry": entry, "target": round(entry + 0.15, 3), "stop": round(entry - 0.10, 3)}}


def test_default_floor_is_50c():
    assert Config.POLYMARKET_MIN_ENTRY_PRICE == 0.50


def test_entry_below_floor_helper():
    c = cfg(0.50)
    assert eng.entry_below_floor(0.49, c) and not eng.entry_below_floor(0.50, c) and not eng.entry_below_floor(0.72, c)
    assert not eng.entry_below_floor(0.47, c, eng.EARLY_ENTRY_FLOOR_MARGIN)   # prefiltro: margen de 3c
    assert eng.entry_below_floor(0.40, c, eng.EARLY_ENTRY_FLOOR_MARGIN)
    assert not eng.entry_below_floor(0.10, cfg(0))                           # 0 desactiva el filtro
    assert not eng.entry_below_floor(None, c)


def test_verify_entry_uses_real_ask_against_floor():
    below = eng.verify_entry_against_book(signal(0.52), {"best_ask": 0.46, "liquidity": 2000}, cfg())
    assert below is None                                                   # el ask real manda, no el precio de Gamma
    ok = eng.verify_entry_against_book(signal(0.48), {"best_ask": 0.52, "liquidity": 2000}, cfg())
    assert ok is not None and ok["trade_plan"]["entry"] == 0.52 and ok["price_source"] == "book_real"
    assert eng.verify_entry_against_book(signal(0.30), {"best_ask": 0.31, "liquidity": 2000}, cfg(0)) is not None


def test_verify_entry_still_rejects_without_liquidity():
    assert eng.verify_entry_against_book(signal(0.6), {"best_ask": 0.6, "liquidity": 10}, cfg()) is None
    assert eng.verify_entry_against_book(signal(0.6), None, cfg()) is None


# ───────────── precio observado ─────────────
class Res:
    def __init__(self, data):
        self.data = data


class FakeTable:
    def __init__(self, owner):
        self.owner, self.payload = owner, None

    def update(self, payload):
        self.payload = payload
        return self

    def eq(self, *a):
        return self

    def is_(self, *a):
        return self

    def execute(self):
        self.owner.calls.append(dict(self.payload))
        if self.owner.fail_on_observed and any(k.startswith("observed_exit") for k in self.payload):
            raise Exception("column polymarket_signals.observed_exit_price does not exist")
        return Res([{"id": 1}])


class FakeSB:
    def __init__(self, fail_on_observed=False):
        self.calls, self.fail_on_observed = [], fail_on_observed

    def table(self, name):
        assert name == "polymarket_signals"
        return FakeTable(self)


def make_db(sb):
    db = supabase_db.SupabaseDatabase.__new__(supabase_db.SupabaseDatabase)
    db.client = sb
    return db


def test_db_resolve_sends_observed_columns():
    sb = FakeSB()
    assert make_db(sb).resolve_polymarket_signal(7, 0.35, "stop", observed_exit_price=0.1234567, observed_exit_bid=0.3) is True
    p = sb.calls[0]
    assert p["outcome"] == "stop" and p["exit_price"] == 0.35
    assert p["observed_exit_price"] == 0.1235 and p["observed_exit_bid"] == 0.3


def test_db_resolve_without_observed_keeps_old_behaviour():
    sb = FakeSB()
    make_db(sb).resolve_polymarket_signal(7, 0.35, "stop")
    assert "observed_exit_price" not in sb.calls[0] and "observed_exit_bid" not in sb.calls[0]


def test_db_resolve_falls_back_if_migration_missing():
    sb = FakeSB(fail_on_observed=True)
    assert make_db(sb).resolve_polymarket_signal(7, 0.35, "stop", observed_exit_price=0.2) is True
    assert len(sb.calls) == 2 and "observed_exit_price" not in sb.calls[1]   # nunca se pierde la resolución


def test_db_resolve_other_errors_still_raise():
    class Boom(FakeSB):
        def table(self, name):
            t = super().table(name)
            t.execute = lambda: (_ for _ in ()).throw(Exception("network down"))
            return t
    with pytest.raises(Exception, match="network down"):
        make_db(Boom()).resolve_polymarket_signal(7, 0.35, "stop", observed_exit_price=0.2)


class TrackDB:
    def __init__(self):
        self.resolved = []

    def resolve_polymarket_signal(self, signal_id, exit_price, outcome, **kw):
        self.resolved.append(dict(signal_id=signal_id, exit_price=exit_price, outcome=outcome, **kw))
        return True

    def apply_r_multiple_pnl(self, *a, **k):
        return 20.0

    def last_equity(self, module="crypto"):
        return 20.0

    def peak_equity_window(self, module="crypto", days=7.0):
        return 20.0


class TrackClient:
    def __init__(self, bid, ask):
        self.book = {"best_bid": bid, "best_ask": ask, "liquidity": 9999}

    def fetch_order_book_snapshot(self, token_id, timeout=None):
        return self.book

    def fetch_price_history(self, *a, **k):
        return []

    def fetch_clob_market(self, condition_id):
        return None

    def fetch_order_book_liquidity(self, token_id):
        return 9999


def open_sig(**o):
    s = {"id": 11, "token_id": "tok", "condition_id": "cid", "direction": "YES", "question": "Equipo A vs. Equipo B",
         "entry": 0.60, "target": 0.75, "stop": 0.50}
    s.update(o)
    return s


def run_track(sig, bid, ask):
    db = TrackDB()
    trk.check_open_signals(db, TrackClient(bid, ask), SimpleNamespace(enabled=False), Config, open_signals=[sig])
    return db


def test_stop_records_exit_at_level_and_observed_gap():
    db = run_track(open_sig(), bid=0.20, ask=0.30)      # el mercado cayó muy por debajo del stop
    r = db.resolved[0]
    assert r["outcome"] == "stop" and r["exit_price"] == 0.50          # contabilidad intacta: nivel del stop
    assert r["observed_exit_price"] == pytest.approx(0.25)             # lo observado: punto medio del libro
    assert r["observed_exit_bid"] == 0.20                              # y lo que realmente se podía vender


def test_target_records_observed_price():
    db = run_track(open_sig(), bid=0.77, ask=0.79)
    r = db.resolved[0]
    assert r["outcome"] == "target" and r["exit_price"] == 0.75
    assert r["observed_exit_price"] == pytest.approx(0.78) and r["observed_exit_bid"] == 0.77


def test_no_crossing_resolves_nothing():
    assert run_track(open_sig(), bid=0.58, ask=0.60).resolved == []
