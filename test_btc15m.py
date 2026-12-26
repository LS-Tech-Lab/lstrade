"""Tests sin red de la sombra BTC 15 min en Polymarket (26/12/2026)."""
import json
import math
import os
from datetime import datetime, timezone
from types import SimpleNamespace

os.environ.setdefault("SUPABASE_URL", "http://x")
os.environ.setdefault("SUPABASE_KEY", "x")

import pytest

from config import Config
import btc15m_engine as eng
import btc15m_cycle as cyc

T0 = 1_800_000_000 // 900 * 900


def _event(t0=T0, ptb=87000.0, closed=False, prices=("0.5", "0.5"), outcomes=("Up", "Down"), tokens=("tU", "tD"), meta_in_market=False):
    mk = {"conditionId": "0xcond", "outcomes": json.dumps(list(outcomes)), "clobTokenIds": json.dumps(list(tokens)),
          "closed": closed, "outcomePrices": json.dumps(list(prices))}
    ev = {"slug": eng.slug_for(t0), "markets": [mk]}
    meta = json.dumps({"priceToBeat": ptb}) if ptb is not None else None
    if meta_in_market: mk["eventMetadata"] = meta
    else: ev["eventMetadata"] = meta
    return ev


# ---------------- motor
def test_window_and_slug():
    assert eng.window_start(T0 + 123) == T0
    assert eng.slug_for(T0) == f"btc-updown-15m-{T0}"


def test_eff_time():
    assert eng.eff_time_s(300) == 260
    assert eng.eff_time_s(60) == pytest.approx(60 ** 3 / 10800)
    assert eng.eff_time_s(-5) == 0


def test_p_up_basic_and_clamp():
    sigma_s = 0.0002
    assert eng.p_up(87000, 87000, sigma_s, 400) == pytest.approx(0.5)
    assert eng.p_up(87500, 87000, sigma_s, 400) > 0.5 > eng.p_up(86500, 87000, sigma_s, 400)
    assert eng.p_up(100000, 87000, sigma_s, 100) == 0.98          # nunca 100%
    assert eng.p_up(50000, 87000, sigma_s, 100) == 0.02           # nunca 0%
    assert eng.p_up(87000, 87000, sigma_s, 0) == 0.98             # empate gana UP
    assert eng.p_up(87000, None, sigma_s, 100) is None and eng.p_up(87000, 87000, 0, 100) is None


def test_vol_mult_pulls_toward_half():
    a = eng.p_up(87300, 87000, 0.0002, 300, vol_mult=1.0)
    b = eng.p_up(87300, 87000, 0.0002, 300, vol_mult=1.3)
    assert 0.5 < b < a


def test_fee_ps():
    assert eng.fee_ps(0.5, 0.05, 1) == pytest.approx(0.0125)
    assert eng.fee_ps(0.5, 0.25, 2) == pytest.approx(0.25 * 0.0625)
    assert eng.fee_ps(0.5, None, 1) is None
    assert eng.fee_ps(1.0, 0.05, 1) == 0.0


def test_ev_hold():
    # p=.60, ask .50, sin comisión -> .60/.50 - 1 = +20%
    assert eng.ev_hold_per_dollar(0.60, 0.50, None, None) == pytest.approx(0.20)
    # con comisión 0.05*(.25) = .0125 -> .60/.5125 - 1
    assert eng.ev_hold_per_dollar(0.60, 0.50, 0.05, 1) == pytest.approx(0.60 / 0.5125 - 1)
    assert eng.ev_hold_per_dollar(None, 0.5, 0, 1) is None and eng.ev_hold_per_dollar(0.6, None, 0, 1) is None
    assert eng.ev_hold_per_dollar(0.6, 1.0, 0, 1) is None


def test_parse_event_open_and_ptb():
    c = eng.parse_event(_event(), T0)
    assert c["token_up"] == "tU" and c["token_down"] == "tD" and c["price_to_beat"] == 87000.0
    assert c["t_end"] == T0 + 900 and c["winning_outcome"] is None and c["condition_id"] == "0xcond"
    assert eng.parse_event(_event(meta_in_market=True), T0)["price_to_beat"] == 87000.0
    assert eng.parse_event(_event(ptb=None), T0)["price_to_beat"] is None


def test_parse_event_outcome_order_and_winner():
    c = eng.parse_event(_event(outcomes=("Down", "Up"), tokens=("tD", "tU"), closed=True, prices=("0", "1")), T0)
    assert c["token_up"] == "tU" and c["winning_outcome"] == "UP"
    assert eng.parse_event(_event(closed=True, prices=("0", "1")), T0)["winning_outcome"] == "DOWN"
    assert eng.parse_event(_event(closed=False, prices=("1", "0")), T0)["winning_outcome"] is None   # no cerrado
    assert eng.parse_event(_event(closed=True, prices=("0.6", "0.4")), T0)["winning_outcome"] is None


@pytest.mark.parametrize("bad", [None, {}, {"markets": []}, {"markets": [{"clobTokenIds": "[\"a\"]"}]}, "x"])
def test_parse_event_invalid(bad):
    assert eng.parse_event(bad, T0) is None


# ---------------- ciclo
class FakeDB:
    def __init__(self, last_ts=None, unresolved=()):
        self.rows, self.last_ts, self.unres, self.resolved = [], last_ts, list(unresolved), []
    def get_btc15m_last_shadow_ts(self, slug): return self.last_ts
    def insert_btc15m_shadow(self, row): self.rows.append(row)
    def get_btc15m_unresolved(self, before_ts): return [(s, e) for s, e in self.unres if e < before_ts]
    def resolve_btc15m_slug(self, slug, y, expired=False): self.resolved.append((slug, y, expired))


class FakeResp:
    def __init__(self, data): self.data = data
    def raise_for_status(self): pass
    def json(self): return self.data


class FakeClient:
    def __init__(self, event=None, books=None, fee=None):
        self.event, self.books, self.fee = event, books if books is not None else {
            "tU": {"best_bid": 0.55, "best_ask": 0.57, "liquidity": 500}, "tD": {"best_bid": 0.42, "best_ask": 0.44, "liquidity": 500}}, fee
        outer = self
        class S:
            def get(self, url, params=None, timeout=None):
                if outer.event is None: raise RuntimeError("sin red")
                return FakeResp([outer.event] if outer.event else [])
        self.session = S()
    def fetch_order_book_snapshot(self, token, timeout=None): return self.books.get(token)
    def fetch_market_fee_details(self, cid, timeout=None): return self.fee


class FakeSpot:
    def __init__(self, price=87100.0, age=30, n=60, now=None):
        base = (now or (T0 + 400)) - age
        # serie con algo de movimiento para que haya volatilidad
        self.c = [(int(base - 60 * (n - 1 - i)), price * (1 + 0.0003 * math.sin(i))) for i in range(n)]
        self.c[-1] = (int(base), price)
    def get_closes_1m(self, asset): return self.c


def _now(offset): return datetime.fromtimestamp(T0 + offset, tz=timezone.utc)


FEE = {"rate": 0.05, "exponent": 1.0}


def test_cycle_disabled():
    class Cfg(Config): BTC15M_ENABLED = False
    assert cyc.run_btc15m_cycle(Cfg, FakeDB(), FakeClient(_event()), FakeSpot(), now=_now(400))["status"] == "disabled"


def test_cycle_records_row():
    db = FakeDB()
    r = cyc.run_btc15m_cycle(Config, db, FakeClient(_event(), fee=FEE), FakeSpot(now=T0 + 400), now=_now(400))
    assert r["status"] == "ok" and len(db.rows) == 1
    row = db.rows[0]
    assert row["slug"] == eng.slug_for(T0) and row["price_to_beat"] == 87000.0
    assert 0.02 <= row["model_p_up"] <= 0.98 and row["mid_up"] == pytest.approx(0.56)
    assert row["fee_rate"] == 0.05 and row["ask_up"] == 0.57 and row["ask_down"] == 0.44
    assert row["ev_up_net"] is not None and row["ev_down_net"] is not None
    assert row["elapsed_s"] == 400


def test_cycle_skips_outside_window_and_recent_row():
    spot = FakeSpot(now=T0 + 30)
    assert cyc.run_btc15m_cycle(Config, FakeDB(), FakeClient(_event()), spot, now=_now(30))["status"] == "skip"
    assert cyc.run_btc15m_cycle(Config, FakeDB(), FakeClient(_event()), FakeSpot(now=T0 + 880), now=_now(880))["status"] == "skip"
    db = FakeDB(last_ts=T0 + 300)
    assert cyc.run_btc15m_cycle(Config, db, FakeClient(_event()), FakeSpot(now=T0 + 400), now=_now(400))["status"] == "skip"
    assert db.rows == []


def test_cycle_errors_do_not_insert():
    for client, spot in ((FakeClient(None), FakeSpot(now=T0 + 400)),                         # Gamma caída
                         (FakeClient(_event(), books={}), FakeSpot(now=T0 + 400)),           # sin libros
                         (FakeClient(_event()), FakeSpot(age=900, now=T0 + 400))):           # spot viejo
        db = FakeDB()
        assert cyc.run_btc15m_cycle(Config, db, client, spot, now=_now(400))["status"] == "error"
        assert db.rows == []


def test_cycle_waits_for_price_to_beat():
    db = FakeDB()
    r = cyc.run_btc15m_cycle(Config, db, FakeClient(_event(ptb=None)), FakeSpot(now=T0 + 400), now=_now(400))
    assert r["status"] == "skip" and db.rows == []


def test_cycle_one_side_book_still_records():
    books = {"tU": {"best_bid": 0.55, "best_ask": 0.57, "liquidity": 1}, "tD": None}
    db = FakeDB()
    assert cyc.run_btc15m_cycle(Config, db, FakeClient(_event(), books=books), FakeSpot(now=T0 + 400), now=_now(400))["status"] == "ok"
    assert db.rows[0]["ev_down_net"] is None and db.rows[0]["ask_down"] is None


# ---------------- resolutor
def test_resolve_up_down_pending_expired():
    s_up, s_dn, s_pend, s_old = (eng.slug_for(T0 - 900 * k) for k in (1, 2, 3, 6))
    db = FakeDB(unresolved=[(s_up, T0 - 0), (s_dn, T0 - 900), (s_pend, T0 - 1800), (s_old, T0 - 4500)])
    events = {s_up: _event(T0 - 900, closed=True, prices=("1", "0")), s_dn: _event(T0 - 1800, closed=True, prices=("0", "1"))}

    class C(FakeClient):
        def __init__(self):
            super().__init__(_event())
            outer = self
            class S:
                def get(self, url, params=None, timeout=None):
                    ev = events.get(params["slug"])
                    return FakeResp([ev] if ev else [])
            self.session = S()
    r = cyc.run_btc15m_resolve(Config, db, C(), now=_now(300))
    assert (s_up, 1, False) in db.resolved and (s_dn, 0, False) in db.resolved
    assert (s_old, None, True) in db.resolved                 # >1 h sin resultado: se descarta
    assert r == {"status": "ok", "resolved": 2, "pending": 1, "expired": 1}


# ---------------- métodos de Supabase (con tabla falsa)
import supabase_db


class Q:
    def __init__(self, data=None): self.data, self.calls = data or [], []
    def __getattr__(self, name):
        def f(*a, **k): self.calls.append((name, a, k)); return self
        return f
    def execute(self): return SimpleNamespace(data=self.data)


def _sdb(data=None):
    d = supabase_db.SupabaseDatabase.__new__(supabase_db.SupabaseDatabase)
    q = Q(data); d.client = SimpleNamespace(table=lambda n: q); return d, q


def test_supabase_last_ts_and_unresolved():
    d, q = _sdb([{"ts": "2026-12-26T10:00:00+00:00"}])
    assert d.get_btc15m_last_shadow_ts("s") == datetime(2026, 12, 26, 10, 0, tzinfo=timezone.utc).timestamp()
    d, q = _sdb([])
    assert d.get_btc15m_last_shadow_ts("s") is None
    d, q = _sdb([{"slug": "b", "t_end": 20}, {"slug": "a", "t_end": 10}, {"slug": "a", "t_end": 10}])
    assert d.get_btc15m_unresolved(100) == [("a", 10), ("b", 20)]


def test_supabase_resolve_and_expire():
    d, q = _sdb()
    d.resolve_btc15m_slug("s", 1)
    assert ("update", ({"y": 1, "resolved_at": q.calls[0][1][0]["resolved_at"]},), {}) == q.calls[0]
    d, q = _sdb()
    d.resolve_btc15m_slug("s", None, expired=True)
    assert q.calls[0][0] == "delete"


# ---------------- los jobs de app.py (regresión 26/12/2026: PolymarketClient() sin config daba 500)
def test_app_jobs_build_real_clients(monkeypatch):
    import app
    captured = {}
    class DBStub:
        def __init__(self, *a, **k): pass
    monkeypatch.setattr(app, "SupabaseDatabase", DBStub)
    monkeypatch.setattr(app, "_btc15m_cycle_impl", lambda config, db, client, spot: captured.update(cycle=(client, spot)) or {"status": "ok"})
    monkeypatch.setattr(app, "_btc15m_resolve_impl", lambda config, db, client: captured.update(resolve=client) or {"status": "ok"})
    assert app.run_btc15m_cycle_job()["status"] == "ok"
    assert app.run_btc15m_resolve_job()["status"] == "ok"
    from polymarket_client import PolymarketClient
    assert isinstance(captured["cycle"][0], PolymarketClient) and isinstance(captured["resolve"], PolymarketClient)
    assert hasattr(captured["cycle"][0], "fetch_market_fee_details") and hasattr(captured["cycle"][0].session, "get")
