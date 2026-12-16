"""Tests sin red: snapshots resilientes, monitoreo en halt y recordatorio de halt."""
import math
import os
import time

os.environ.setdefault("SUPABASE_URL", "http://x")
os.environ.setdefault("SUPABASE_KEY", "x")

import app
from supabase_db import SupabaseDatabase, _sanitize_row


class FakeTable:
    def __init__(self, store, fail_batch=False, bad_symbol=None):
        self.store, self.fail_batch, self.bad_symbol, self._payload = store, fail_batch, bad_symbol, None

    def insert(self, payload):
        self._payload = payload
        return self

    def execute(self):
        p = self._payload
        if isinstance(p, list):
            if self.fail_batch:
                raise ValueError("Out of range float values are not JSON compliant")
            self.store.extend(p)
        else:
            if p["symbol"] == self.bad_symbol:
                raise ValueError("fila inválida")
            self.store.append(p)


class FakeClient:
    def __init__(self, **kw):
        self.store, self.kw = [], kw

    def table(self, _):
        return FakeTable(self.store, **self.kw)


def _db(**kw):
    db = SupabaseDatabase.__new__(SupabaseDatabase)
    db.client = FakeClient(**kw)
    return db


SNAPS = [("BTC/USDT", {"price": 1.0, "volume_ratio": math.nan}), ("ETH/USDT", {"price": 2.0})]


def test_sanitize_nan_inf():
    out = _sanitize_row({"a": math.nan, "b": math.inf, "c": 1.5, "d": "x"})
    assert out == {"a": None, "b": None, "c": 1.5, "d": "x"}


def test_batch_ok_with_nan_saves_all():
    db = _db()
    db.record_indicator_snapshots(SNAPS)
    assert len(db.client.store) == 2 and db.client.store[0]["volume_ratio"] is None


def test_batch_failure_falls_back_row_by_row():
    db = _db(fail_batch=True, bad_symbol="BTC/USDT")
    try:
        db.record_indicator_snapshots(SNAPS)
    except RuntimeError as e:
        assert "1/2" in str(e)
    else:
        raise AssertionError("debía avisar del guardado parcial")
    assert [r["symbol"] for r in db.client.store] == ["ETH/USDT"]


class FakeCfg:
    def all_symbols(self):
        return ["BTC/USDT", "ETH/USDT"]


class FakeEx:
    def fetch_ohlcv(self, symbol):
        if symbol == "ETH/USDT":
            raise RuntimeError("boom")
        return [symbol]


class RecDB:
    def __init__(self):
        self.rows = None
        self.state = {}

    def record_indicator_snapshots(self, s):
        self.rows = s

    def get_state(self, k, d=None):
        return self.state.get(k, d)

    def set_state(self, k, v):
        self.state[k] = v


def test_record_market_snapshots_isolates_failures(monkeypatch=None):
    app.compute_indicator_snapshot = lambda c: {"price": 1.0}
    db = RecDB()
    snaps, errs = app._record_market_snapshots(FakeCfg(), db, FakeEx(), lambda: 10.0)
    assert [s for s, _ in snaps] == ["BTC/USDT"] and db.rows and any("ETH/USDT" in e for e in errs)


def test_record_market_snapshots_respects_time_budget():
    db = RecDB()
    snaps, errs = app._record_market_snapshots(FakeCfg(), db, FakeEx(), lambda: 0.5)
    assert snaps == [] and errs and db.rows is None


class FakeNotifier:
    enabled = True

    def __init__(self):
        self.sent = []

    def send_message(self, m):
        self.sent.append(m)


def test_halt_reminder_cadence():
    db, n = RecDB(), FakeNotifier()
    app._maybe_send_halt_reminder(db, n, "dd")          # primera vez: avisa
    app._maybe_send_halt_reminder(db, n, "dd")          # dentro de 24h: no
    assert len(n.sent) == 1
    db.state["halt_reminder_ts"] = str(time.time() - app.HALT_REMINDER_INTERVAL_SECONDS - 5)
    app._maybe_send_halt_reminder(db, n, "dd")          # vencido: avisa
    assert len(n.sent) == 2


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)


class PruneDB(RecDB):
    def __init__(self):
        super().__init__()
        self.pruned = []

    def prune_telemetry(self, snapshot_days, notify_days):
        self.pruned.append((snapshot_days, notify_days))
        return {"ok": True}


def test_prune_runs_once_per_interval():
    db = PruneDB()
    assert app._maybe_prune(db) == {"ok": True}      # primera vez: limpia
    assert app._maybe_prune(db) is None              # dentro de 24h: no
    assert len(db.pruned) == 1
    db.state["last_prune_ts"] = str(time.time() - app.PRUNE_INTERVAL_SECONDS - 5)
    assert app._maybe_prune(db) == {"ok": True}      # vencido: limpia de nuevo
    assert len(db.pruned) == 2


def test_prune_failure_never_raises_and_does_not_retry_every_cycle():
    class Boom(PruneDB):
        def prune_telemetry(self, *a):
            raise RuntimeError("rpc caída")
    db = Boom()
    assert app._maybe_prune(db) is None
    assert "last_prune_ts" in db.state               # ya marcado: reintenta mañana
