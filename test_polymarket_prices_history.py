"""Tests sin red: fetch_price_history con Data API v2 (el CLOB /prices-history da 410)."""
import requests

from polymarket_client import PolymarketClient


class FakeResp:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error")

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, handler):
        self.handler, self.calls = handler, []
        self.headers = {}

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        return self.handler(url, params or {})


def make_client(handler):
    c = PolymarketClient(config=None)
    c.session = FakeSession(handler)
    return c


def test_v2_maps_to_t_p_and_converts_fidelity_to_seconds():
    def h(url, params):
        return FakeResp(200, {"data": [{"timestamp": 100, "price": 0.4, "resolution_seconds": 3600},
                                       {"timestamp": 3700, "price": 0.45, "resolution_seconds": 0}],
                              "pagination": {"next_cursor": None, "has_more": False}})
    c = make_client(h)
    out = c.fetch_price_history("tok", interval="1d", fidelity=60)
    assert out == [{"t": 100, "p": 0.4}, {"t": 3700, "p": 0.45}]
    url, params = c.session.calls[0]
    assert url.endswith("/v2/prices-history")
    assert params == {"token_id": "tok", "interval": "1d", "bucket_seconds": 3600}


def test_v2_max_uses_permanent_bucket_and_follows_cursor():
    pages = iter([
        {"data": [{"timestamp": 1, "price": 0.1, "resolution_seconds": 10800}], "pagination": {"next_cursor": "abc"}},
        {"data": [{"timestamp": 2, "price": 0.2, "resolution_seconds": 10800}], "pagination": {"next_cursor": None}},
    ])
    c = make_client(lambda url, params: FakeResp(200, next(pages)))
    out = c.fetch_price_history("tok", interval="max", fidelity=60)
    assert [p["p"] for p in out] == [0.1, 0.2]
    assert c.session.calls[0][1]["bucket_seconds"] == 10800
    assert c.session.calls[1][1] == {"cursor": "abc"}


def test_falls_back_to_clob_when_v2_fails():
    def h(url, params):
        if "data-api" in url:
            return FakeResp(503)
        return FakeResp(200, {"history": [{"t": 5, "p": 0.7}]})
    c = make_client(h)
    assert c.fetch_price_history("tok", interval="1d") == [{"t": 5, "p": 0.7}]


def test_clob_410_is_remembered_and_not_retried():
    def h(url, params):
        return FakeResp(410) if "clob" in url else FakeResp(503)
    c = make_client(h)
    assert c.fetch_price_history("a", interval="1d") == []
    n = len(c.session.calls)          # v2 + clob
    assert c.fetch_price_history("b", interval="1d") == []
    assert len(c.session.calls) == n + 1  # segunda vez: solo v2, ya no insiste con el CLOB


def test_empty_v2_series_is_valid_and_skips_fallback():
    c = make_client(lambda url, params: FakeResp(200, {"data": [], "pagination": {"next_cursor": None}}))
    assert c.fetch_price_history("tok", interval="1d") == []
    assert len(c.session.calls) == 1


# ── Alerta de salud del historial (app._check_polymarket_history_health) ──
import os
os.environ.setdefault("SUPABASE_URL", "http://x")
os.environ.setdefault("SUPABASE_KEY", "x")
import app


class FakeDB:
    def __init__(self):
        self.state = {}

    def get_state(self, k, default=None):
        return self.state.get(k, default)

    def set_state(self, k, v):
        self.state[k] = str(v)


class FakeNotifier:
    enabled = True

    def __init__(self):
        self.sent = []

    def send_message(self, text):
        self.sent.append(text)


class FakeClient:
    def __init__(self, ok=0, empty=0, fail=0):
        self.history_stats = {"ok": ok, "empty": empty, "fail": fail}


def test_client_counts_ok_empty_fail():
    c = make_client(lambda url, params: FakeResp(200, {"data": [{"timestamp": 1, "price": 0.5, "resolution_seconds": 0}], "pagination": {}}))
    c.fetch_price_history("a", interval="1d")
    assert c.history_stats == {"ok": 1, "empty": 0, "fail": 0}
    c2 = make_client(lambda url, params: FakeResp(200, {"data": [], "pagination": {}}))
    c2.fetch_price_history("a", interval="1d")
    assert c2.history_stats["empty"] == 1
    c3 = make_client(lambda url, params: FakeResp(503))
    c3.fetch_price_history("a", interval="1d")
    assert c3.history_stats["fail"] == 1


def test_alert_after_streak_then_throttled_then_recovery():
    db, n = FakeDB(), FakeNotifier()
    bad = FakeClient(fail=8)
    assert app._check_polymarket_history_health(db, n, bad) == "failing"   # racha 1
    assert app._check_polymarket_history_health(db, n, bad) == "failing"   # racha 2
    assert n.sent == []
    assert app._check_polymarket_history_health(db, n, bad) == "alerted"   # racha 3 -> avisa
    assert len(n.sent) == 1 and "sin historial" in n.sent[0]
    assert app._check_polymarket_history_health(db, n, bad) == "failing"   # dentro de 24h: no repite
    assert len(n.sent) == 1
    db.state["poly_history_alert_ts"] = str(__import__("time").time() - app.POLY_HISTORY_ALERT_INTERVAL_SECONDS - 5)
    assert app._check_polymarket_history_health(db, n, bad) == "alerted"   # vencido: repite
    assert len(n.sent) == 2
    assert app._check_polymarket_history_health(db, n, FakeClient(ok=4)) == "healthy"
    assert len(n.sent) == 3 and "volvió" in n.sent[2]
    assert db.state["poly_history_fail_streak"] == "0" and db.state["poly_history_alert_ts"] == "0"


def test_few_attempts_do_not_change_streak_and_healthy_run_resets():
    db, n = FakeDB(), FakeNotifier()
    assert app._check_polymarket_history_health(db, n, FakeClient()) == "no_data"
    assert app._check_polymarket_history_health(db, n, FakeClient(empty=2)) == "no_data"
    assert "poly_history_fail_streak" not in db.state
    app._check_polymarket_history_health(db, n, FakeClient(fail=5))
    assert db.state["poly_history_fail_streak"] == "1"
    assert app._check_polymarket_history_health(db, n, FakeClient(ok=1, fail=4)) == "healthy"
    assert db.state["poly_history_fail_streak"] == "0" and n.sent == []


def test_disabled_notifier_and_db_errors_never_raise():
    db, n = FakeDB(), FakeNotifier()
    n.enabled = False
    for _ in range(4):
        assert app._check_polymarket_history_health(db, n, FakeClient(fail=5)) == "failing"
    assert n.sent == []

    class BrokenDB:
        def get_state(self, *a, **k):
            raise RuntimeError("db caída")
    assert app._check_polymarket_history_health(BrokenDB(), n, FakeClient(fail=5)) == "error"
