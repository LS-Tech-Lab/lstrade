"""Tests sin red de los ajustes de cripto de la auditoría del 19/12/2026: tope diario de aperturas,
seguimiento de extremos (MFE/MAE) y registro del régimen de BTC."""
import os
from types import SimpleNamespace

os.environ.setdefault("SUPABASE_URL", "http://x")
os.environ.setdefault("SUPABASE_KEY", "x")

import pytest

from config import Config
import risk_manager as rm
import supabase_db
from position_manager import PositionManager


# ───────────── tope diario de aperturas ─────────────
class RiskDB:
    def __init__(self, entries=0, raises=False, has_method=True):
        self.entries, self.raises, self.has_method = entries, raises, has_method
        if has_method:
            self.count_crypto_entries_since = self._count

    def _count(self, since_iso):
        if self.raises:
            raise RuntimeError("db caída")
        self.since = since_iso
        return self.entries

    def get_state(self, k, d=None):
        return "0"

    def peak_equity_window(self, module="crypto", days=7.0):
        return 20.0

    def current_exposure_pct(self, equity):
        return 0.0

    def recent_equity_returns(self, **kw):
        return []

    def count_open_trades_by_direction(self, d):
        return 0

    def has_open_trade_for_symbol(self, s):
        return False


SIGNAL = {"atr": 1.0, "price": 100.0, "volatility": 0.01, "direction": "LONG"}
TICKER = {"bid": 99.99, "ask": 100.0}


def cap_check(report):
    return [c for c in report["checks"] if c["label"].startswith("Aperturas hoy")]


def test_default_cap_is_ten_per_day():
    assert Config.CRYPTO_MAX_NEW_ENTRIES_PER_DAY == 10


def test_cap_blocks_when_reached_and_explains(monkeypatch):
    monkeypatch.setattr(Config, "CRYPTO_MAX_NEW_ENTRIES_PER_DAY", 2)
    r = rm.RiskManager(Config, RiskDB(entries=2)).check("ADA/USDT", SIGNAL, 20.0, ticker=TICKER)
    (c,) = cap_check(r)
    assert c["ok"] is False and r["pass"] is False
    assert "tope 2 por día" in c["fail_reason"] and "2 < 2" in c["label"]


def test_cap_allows_below_limit():
    db = RiskDB(entries=1)
    (c,) = cap_check(rm.RiskManager(Config, db).check("ADA/USDT", SIGNAL, 20.0, ticker=TICKER))
    assert c["ok"] is True
    assert db.since.endswith("+00:00") and db.since[11:19] == "00:00:00"       # desde las 00:00 UTC


def test_cap_disabled_with_zero(monkeypatch):
    monkeypatch.setattr(Config, "CRYPTO_MAX_NEW_ENTRIES_PER_DAY", 0)
    assert cap_check(rm.RiskManager(Config, RiskDB(entries=99)).check("ADA/USDT", SIGNAL, 20.0, ticker=TICKER)) == []


def test_cap_skipped_if_db_cannot_count():
    for db in (RiskDB(has_method=False), RiskDB(raises=True)):                  # VPS/SQLite sin método, o lectura fallida
        r = rm.RiskManager(Config, db).check("ADA/USDT", SIGNAL, 20.0, ticker=TICKER)
        assert cap_check(r) == []                                                # no bloquea por no poder medir


# ───────────── extremos de precio en PositionManager ─────────────
class Exch:
    def __init__(self):
        self.price = 100.0

    def fetch_ticker(self, symbol):
        return {"last": self.price}

    def fetch_ohlcv(self, symbol, timeframe=None, limit=20):
        return [{"o": 100, "h": 101, "l": 99, "c": 100} for _ in range(20)]       # ATR ~2


class PMDB:
    def __init__(self, trade):
        self.trade, self.extremes_calls, self.closed = trade, [], []

    def get_open_trades(self):
        return [self.trade] if self.trade else []

    def update_trade_extremes(self, trade_id, hi, lo):
        self.extremes_calls.append((hi, lo))
        self.trade["max_price"], self.trade["min_price"] = hi, lo               # lo que haría la base

    def update_trade_stop(self, *a, **k):
        pass

    def close_trade_with_outcome(self, trade, exit_price, outcome):
        self.closed.append(dict(trade=dict(trade) if isinstance(trade, dict) else trade, exit_price=exit_price, outcome=outcome))
        self.trade = None
        return -1.0, -0.2


def long_trade(**o):
    t = {"id": 1, "symbol": "ADA/USDT", "direction": "LONG", "entry_price": 100.0, "current_stop": 95.0,
         "target_price": 110.0, "position_size": 0.1, "order_id": None, "max_price": 100.0, "min_price": 100.0}
    t.update(o)
    return t


def manager(db, exch):
    return PositionManager(Config, db, exch, SimpleNamespace(send_message=lambda *a, **k: None, enabled=False))


def test_extremes_follow_price_and_are_written_only_on_change():
    db, ex = PMDB(long_trade()), Exch()
    pm = manager(db, ex)
    ex.price = 101.0
    pm.manage_open_positions()
    assert db.extremes_calls == [(101.0, 100.0)]
    pm.manage_open_positions()                                                  # mismo precio: sin escritura nueva
    assert db.extremes_calls == [(101.0, 100.0)]
    ex.price = 97.0
    pm.manage_open_positions()
    assert db.extremes_calls[-1] == (101.0, 97.0)


def test_close_receives_extremes_including_the_closing_poll():
    db, ex = PMDB(long_trade()), Exch()
    pm = manager(db, ex)
    for px in (101.0, 97.0, 94.0):                                              # el último cruza el stop (95)
        ex.price = px
        pm.manage_open_positions()
    assert len(db.closed) == 1
    c = db.closed[0]
    assert c["outcome"] == "stop" and c["exit_price"] == 95.0
    assert c["trade"]["max_price"] == 101.0 and c["trade"]["min_price"] == 94.0   # incluye la lectura que disparó el cierre


def test_extremes_failure_never_blocks_management():
    db, ex = PMDB(long_trade()), Exch()

    def boom(*a):
        raise RuntimeError("db caída")
    db.update_trade_extremes = boom
    ex.price = 94.0
    manager(db, ex).manage_open_positions()
    assert len(db.closed) == 1                                                  # igual se cierra por stop


def test_vps_sqlite_rows_do_not_break_the_manager():
    class Row:                                                                  # sqlite3.Row: indexable pero sin .get / sin asignación
        def __init__(self, d):
            self._d = d

        def __getitem__(self, k):
            return self._d[k]
    db = PMDB(None)
    db.trade = Row(long_trade())
    db.get_open_trades = lambda: [db.trade]
    ex = Exch()
    ex.price = 94.0
    manager(db, ex).manage_open_positions()
    assert len(db.closed) == 1 and db.extremes_calls == []


# ───────────── supabase_db: cierre con MFE/MAE y aperturas con respaldo ─────────────
class Res:
    def __init__(self, data=None, count=None):
        self.data, self.count = data, count


class T:
    def __init__(self, sb, name):
        self.sb, self.name, self.op, self.payload = sb, name, None, None

    def delete(self):
        self.op = "delete"
        return self

    def insert(self, payload):
        self.op, self.payload = "insert", payload
        return self

    def select(self, *a, **k):
        self.op = "select"
        return self

    def eq(self, *a):
        return self

    def gte(self, *a):
        return self

    def limit(self, n):
        return self

    def execute(self):
        self.sb.log.append((self.name, self.op, self.payload))
        if self.op == "delete":
            return Res([{"id": 1}])
        if self.op == "insert":
            msg = self.sb.fail_insert_with
            if msg and any(k in (self.payload or {}) for k in self.sb.fail_keys):
                raise Exception(msg)
        if self.op == "select":
            return Res([], count=self.sb.counts.get(self.name, 0))
        return Res([{"id": 1}])


class SB:
    def __init__(self, fail_insert_with=None, fail_keys=(), counts=None):
        self.log, self.fail_insert_with, self.fail_keys, self.counts = [], fail_insert_with, fail_keys, counts or {}

    def table(self, name):
        return T(self, name)

    def rpc(self, *a, **k):
        return T(self, "rpc")


def make_db(sb):
    db = supabase_db.SupabaseDatabase.__new__(supabase_db.SupabaseDatabase)
    db.client = sb
    return db


def inserted(sb, table):
    return [p for (t, op, p) in sb.log if t == table and op == "insert"]


def test_close_long_computes_mfe_mae_in_r_and_copies_regime():
    sb = SB()
    trade = {"id": 1, "symbol": "ADA/USDT", "direction": "LONG", "entry_price": 100.0, "stop_distance": 5.0,
             "position_size": 0.1, "ts_opened": "2026-12-19T00:00:00Z", "max_price": 108.0, "min_price": 97.0,
             "btc_bias": "NEUTRAL", "btc_momentum": 0.004}
    r, pnl = make_db(sb).close_trade_with_outcome(trade, 95.0, "stop")
    row = inserted(sb, "closed_trades")[0]
    assert r == pytest.approx(-1.0)
    assert row["mfe_r"] == pytest.approx(1.6) and row["mae_r"] == pytest.approx(1.0)      # lo = min(97, 95, 100) = 95
    assert row["max_price"] == 108.0 and row["min_price"] == 97.0
    assert row["btc_bias"] == "NEUTRAL" and row["btc_momentum"] == 0.004


def test_close_short_mirrors_the_excursions():
    sb = SB()
    trade = {"id": 1, "symbol": "X/USDT", "direction": "SHORT", "entry_price": 100.0, "stop_distance": 5.0,
             "position_size": 0.1, "ts_opened": "t", "max_price": 104.0, "min_price": 92.0}
    make_db(sb).close_trade_with_outcome(trade, 105.0, "stop")
    row = inserted(sb, "closed_trades")[0]
    assert row["mfe_r"] == pytest.approx(1.6) and row["mae_r"] == pytest.approx(1.0)


def test_close_without_extremes_leaves_nulls_and_still_closes():
    sb = SB()
    trade = {"id": 1, "symbol": "X/USDT", "direction": "LONG", "entry_price": 100.0, "stop_distance": 5.0,
             "position_size": 0.1, "ts_opened": "t"}                                 # operación abierta antes de la migración
    make_db(sb).close_trade_with_outcome(trade, 95.0, "stop")
    row = inserted(sb, "closed_trades")[0]
    assert row["mfe_r"] is None and row["mae_r"] is None and row["outcome"] == "stop"


def test_close_falls_back_if_migration_missing():
    sb = SB(fail_insert_with="Could not find the 'mfe_r' column (PGRST204)", fail_keys=("mfe_r",))
    trade = {"id": 1, "symbol": "X/USDT", "direction": "LONG", "entry_price": 100.0, "stop_distance": 5.0,
             "position_size": 0.1, "ts_opened": "t", "max_price": 101.0, "min_price": 99.0}
    r, pnl = make_db(sb).close_trade_with_outcome(trade, 95.0, "stop")
    rows = inserted(sb, "closed_trades")
    assert len(rows) == 2 and "mfe_r" not in rows[1] and rows[1]["symbol"] == "X/USDT"   # nunca se pierde el cierre
    assert r == pytest.approx(-1.0)


def test_open_trade_stores_regime_and_initial_extremes():
    sb = SB()
    assert make_db(sb).add_open_trade("ADA/USDT", "LONG", 100.0, 95.0, 109.0, 0.1, btc_bias="LONG", btc_momentum=0.02) is True
    row = inserted(sb, "open_trades")[0]
    assert row["btc_bias"] == "LONG" and row["btc_momentum"] == 0.02
    assert row["max_price"] == 100.0 and row["min_price"] == 100.0                  # arrancan en la entrada


def test_open_trade_falls_back_but_duplicates_are_not_retried():
    sb = SB(fail_insert_with="column open_trades.btc_bias does not exist", fail_keys=("btc_bias",))
    assert make_db(sb).add_open_trade("ADA/USDT", "LONG", 100.0, 95.0, 109.0, 0.1) is True
    rows = inserted(sb, "open_trades")
    assert len(rows) == 2 and "btc_bias" not in rows[1]
    dup = SB(fail_insert_with='duplicate key value violates unique constraint "uq_open_trades_symbol" (23505)', fail_keys=("symbol",))
    assert make_db(dup).add_open_trade("ADA/USDT", "LONG", 100.0, 95.0, 109.0, 0.1) is False
    assert len(inserted(dup, "open_trades")) == 1                                   # el duplicado no se reintenta


def test_count_entries_sums_open_and_closed():
    sb = SB(counts={"open_trades": 1, "closed_trades": 2})
    assert make_db(sb).count_crypto_entries_since("2026-12-19T00:00:00+00:00") == 3


def test_app_passes_regime_to_all_four_open_trade_sites():
    src = open(os.path.join(os.path.dirname(__file__), "app.py"), encoding="utf-8").read()
    assert src.count('btc_bias=best_signal.get("btc_bias")') == 3                  # run_cycle: paper, auto y sin Telegram
    assert src.count('btc_bias=signal.get("btc_bias")') == 1                       # aprobación manual
    assert 'best_signal["btc_bias"] =' in src
