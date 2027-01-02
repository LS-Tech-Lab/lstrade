"""Tests sin red del módulo Kalshi (simulado). Ejecutar: python -m pytest test_kalshi.py -q"""
import math
import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("SUPABASE_URL", "http://x")
os.environ.setdefault("SUPABASE_KEY", "x")

import time

import pytest

from config import Config
import kalshi_signal_engine as eng
import kalshi_cycle as cyc
from kalshi_client import KalshiClient, SpotFeed

NOW = datetime(2026, 12, 17, 18, 0, 0, tzinfo=timezone.utc)


# ───────────────────────── motor ─────────────────────────
def test_fee_formula_matches_kalshi_schedule():
    # 100 contratos a 50c con multiplicador 1 => $1.75 (tabla oficial)
    assert eng.kalshi_fee_per_contract(0.5) * 100 == pytest.approx(1.75)
    assert eng.kalshi_fee_per_contract(0.5, multiplier=0) == 0
    assert eng.kalshi_fee_per_contract(0.0) == 0 and eng.kalshi_fee_per_contract(1.0) == 0


def test_parse_helpers():
    assert eng.parse_dollars("0.5600") == 0.56
    assert eng.parse_dollars("") is None and eng.parse_dollars(None) is None and eng.parse_dollars("x") is None
    assert eng.parse_ts("2026-12-17T18:15:00Z") == datetime(2026, 12, 17, 18, 15, tzinfo=timezone.utc)
    assert eng.parse_ts("basura") is None


def test_realized_sigma():
    # v2: con suficientes muestras y precio plano se usa el piso (nunca σ=0).
    flat = [100.0] * 60
    assert eng.realized_sigma_per_min(flat) == pytest.approx(eng.VOL_FLOOR)
    assert eng.realized_sigma_per_min([100.0] * 5) is None   # pocos datos
    zig = [100.0 * (1 + 0.001 * (-1) ** i) for i in range(120)]
    s = eng.realized_sigma_per_min(zig)
    assert 0.001 < s < 0.003
    assert s >= eng.VOL_FLOOR


def test_prob_yes_basics():
    kw = dict(sigma_per_min=0.0005, minutes_left=8)
    above = eng.prob_yes("greater_or_equal", 60000, None, spot=60060, **kw)
    at = eng.prob_yes("greater_or_equal", 60000, None, spot=60000, **kw)
    below = eng.prob_yes("greater_or_equal", 60000, None, spot=59940, **kw)
    assert above > at > below
    assert 0.45 < at < 0.5          # sin deriva: apenas bajo 50% por el término -σ²/2
    assert 0.70 < above < 0.76
    # less es el complemento de greater
    lt = eng.prob_yes("less", None, 60000, spot=60060, **kw)
    assert lt == pytest.approx(1 - above, abs=1e-9)
    # between: P(entre) = P(>lo) - P(>hi)
    btw = eng.prob_yes("between", 59900, 60100, spot=60000, **kw)
    assert 0 < btw < 1
    assert eng.prob_yes("custom", 1, 2, spot=60000, **kw) is None       # tipo no soportado
    assert eng.prob_yes("greater", None, None, spot=60000, **kw) is None  # sin umbral: no se adivina
    assert eng.prob_yes("greater", 60000, None, spot=60000, sigma_per_min=None, minutes_left=5) is None


def test_prob_is_clamped():
    # v2: clamp 2–98% (antes 1–99%)
    p = eng.prob_yes("greater", 10, None, spot=60000, sigma_per_min=0.0005, minutes_left=5)
    assert p == eng.P_CEIL == 0.98
    p = eng.prob_yes("greater", 1e9, None, spot=60000, sigma_per_min=0.0005, minutes_left=5)
    assert p == eng.P_FLOOR == 0.02


def test_effective_tau_never_collapses():
    assert eng.effective_tau_minutes(10) == pytest.approx(10 - 2 / 3)
    assert eng.effective_tau_minutes(0.1) == pytest.approx(1 / 3)


def mk_market(**over):
    m = {
        "ticker": "KXBTC15M-26DEC171815-15", "event_ticker": "KXBTC15M-26DEC171815",
        "status": "active", "close_time": (NOW + timedelta(minutes=8)).isoformat().replace("+00:00", "Z"),
        "strike_type": "greater_or_equal", "floor_strike": 60000.0, "cap_strike": None,
        "yes_bid_dollars": "0.5500", "yes_ask_dollars": "0.5700", "no_bid_dollars": "0.4300",
        "no_ask_dollars": "0.4500", "yes_ask_size_fp": "100.00", "title": "BTC price up in next 15 mins?",
    }
    m.update(over)
    return m


def test_evaluate_finds_yes_edge():
    cand, why = eng.evaluate_market(mk_market(), "KXBTC15M", 60060.0, 0.0005, NOW, Config)
    assert why is None and cand["direction"] == "YES"
    assert cand["market_kind"] == "up15m" and cand["asset"] == "BTC"
    assert cand["eff_price"] == pytest.approx(cand["market_price"] + cand["fee_per_contract"], abs=1e-4)
    assert cand["ev_net"] >= Config.KALSHI_MIN_EV_NET
    assert cand["my_prob"] - cand["eff_price"] == pytest.approx(cand["ev_net"], abs=2e-4)


def test_evaluate_finds_no_edge_on_overpriced_ladder_strike():
    m = mk_market(
        ticker="KXBTCD-26DEC1719-T61000", event_ticker="KXBTCD-26DEC1719", strike_type="greater",
        floor_strike=61000.0, close_time=(NOW + timedelta(minutes=60)).isoformat().replace("+00:00", "Z"),
        yes_bid_dollars="0.1400", yes_ask_dollars="0.1600", no_ask_dollars="0.8600",
    )
    cand, why = eng.evaluate_market(m, "KXBTCD", 60000.0, 0.0005, NOW, Config)
    assert why is None and cand["direction"] == "NO" and cand["market_kind"] == "ladder"


def test_evaluate_no_edge_when_market_agrees_with_model():
    m = mk_market(yes_bid_dollars="0.7200", yes_ask_dollars="0.7400", no_ask_dollars="0.2900")
    cand, why = eng.evaluate_market(m, "KXBTC15M", 60060.0, 0.0005, NOW, Config)
    assert cand is None and why == "sin_edge"


@pytest.mark.parametrize("over,reason", [
    ({"status": "closed"}, "status"),
    ({"floor_strike": None}, "sin_probabilidad"),
    ({"close_time": None}, "sin_close_time"),
    ({"yes_ask_dollars": "0.6500"}, "spread"),                       # spread 0.10 > 0.06
    ({"yes_bid_dollars": ""}, "libro_incompleto"),
])
def test_evaluate_filters(over, reason):
    cand, why = eng.evaluate_market(mk_market(**over), "KXBTC15M", 60060.0, 0.0005, NOW, Config)
    assert cand is None and why == reason


def test_evaluate_time_window():
    too_soon = mk_market(close_time=(NOW + timedelta(minutes=1)).isoformat().replace("+00:00", "Z"))
    too_far = mk_market(close_time=(NOW + timedelta(minutes=14)).isoformat().replace("+00:00", "Z"))
    assert eng.evaluate_market(too_soon, "KXBTC15M", 60060.0, 0.0005, NOW, Config)[1] == "ventana_de_tiempo"
    assert eng.evaluate_market(too_far, "KXBTC15M", 60060.0, 0.0005, NOW, Config)[1] == "ventana_de_tiempo"


def test_evaluate_price_bounds_and_size():
    # lado favorito demasiado caro (>0.90) no se compra
    m = mk_market(yes_bid_dollars="0.9300", yes_ask_dollars="0.9500", no_ask_dollars="0.0800")
    cand, _ = eng.evaluate_market(m, "KXBTC15M", 61000.0, 0.0005, NOW, Config)
    assert cand is None or cand["direction"] != "YES"
    # poco tamaño al ask del SÍ => no se compra el SÍ
    thin = mk_market(yes_ask_size_fp="1.00")
    cand, why = eng.evaluate_market(thin, "KXBTC15M", 60060.0, 0.0005, NOW, Config)
    assert cand is None or cand["direction"] == "NO"


def test_fee_multiplier_zero_improves_edge():
    a, _ = eng.evaluate_market(mk_market(), "KXBTC15M", 60060.0, 0.0005, NOW, Config, fee_multiplier=1.0)
    b, _ = eng.evaluate_market(mk_market(), "KXBTC15M", 60060.0, 0.0005, NOW, Config, fee_multiplier=0.0)
    assert b["ev_net"] > a["ev_net"] and b["fee_per_contract"] == 0


# ───────────────────────── ciclo / resolución ─────────────────────────
class FakeDB:
    def __init__(self, open_signals=None):
        self.open = list(open_signals or [])
        self.inserted, self.state, self.pnl_calls, self.resolved = [], {}, [], []
        self._id = 100

    def get_open_kalshi_signals(self):
        return list(self.open)

    def insert_kalshi_signal(self, row):
        if any(r["ticker"] == row["ticker"] for r in self.inserted + self.open):
            return None
        self._id += 1
        saved = dict(row, id=self._id)
        self.inserted.append(saved)
        return saved

    def resolve_kalshi_signal(self, signal_id, outcome, expiration_value=None):
        if signal_id in [r[0] for r in self.resolved]:
            return False
        self.resolved.append((signal_id, outcome, expiration_value))
        return True

    def apply_binary_signal_pnl(self, module, my_prob, price, outcome, **kw):
        self.pnl_calls.append(dict(module=module, my_prob=my_prob, price=price, outcome=outcome, **kw))

    def last_equity(self, module="crypto"):
        return 20.0

    def peak_equity_window(self, module="crypto", days=7.0):
        return 20.0

    def get_state(self, k, d=None):
        return self.state.get(k, d)

    def set_state(self, k, v):
        self.state[k] = str(v)


class FakeNotifier:
    enabled = True

    def __init__(self):
        self.sent = []

    def send_message(self, t):
        self.sent.append(t)


class FakeClient:
    def __init__(self, by_series=None, markets=None, fail=False):
        self.by_series, self.markets, self.fail = by_series or {}, markets or {}, fail

    def get_markets_closing_between(self, series, lo, hi):
        return None if self.fail else self.by_series.get(series, [])

    def get_fee_multiplier(self, series):
        return 1.0

    def get_market(self, ticker):
        return self.markets.get(ticker)


class FakeSpot:
    def __init__(self, px=60060.0, fresh=True, none=False):
        self.px, self.fresh, self.none = px, fresh, none

    def get_closes_1m(self, asset):
        if self.none:
            return None
        end = int(NOW.timestamp()) - (30 if self.fresh else 900)
        # camino determinista con oscilación ~0.05% por minuto
        return [(end - 60 * (299 - i), self.px * (1 + 0.0005 * math.sin(i))) for i in range(300)]




@pytest.fixture
def cfg(monkeypatch):
    monkeypatch.setattr(Config, "KALSHI_SERIES", ["KXBTC15M"])
    monkeypatch.setattr(Config, "KALSHI_ENABLED", True)
    monkeypatch.setattr(Config, "KALSHI_TRADING_ENABLED", True)   # por defecto está en pausa (ver config.py)
    return Config


def test_cycle_inserts_one_signal_per_event(cfg):
    good = mk_market()
    better = mk_market(ticker="KXBTC15M-26DEC171815-20", yes_bid_dollars="0.4500", yes_ask_dollars="0.4700",
                       no_ask_dollars="0.5500")  # mismo evento, más edge
    db = FakeDB()
    out = cyc.run_kalshi_cycle(cfg, db, FakeClient({"KXBTC15M": [good, better]}), FakeSpot(), now=NOW)
    assert out["status"] == "ok" and len(db.inserted) == 1
    assert db.inserted[0]["ticker"].endswith("-20")        # el mejor del evento
    assert db.inserted[0]["close_time"] and db.inserted[0]["eff_price"] > db.inserted[0]["market_price"]


def test_cycle_skips_event_with_open_signal_and_respects_max_open(cfg, monkeypatch):
    open_sig = [{"id": 1, "ticker": "KXBTC15M-26DEC171815-00", "event_ticker": "KXBTC15M-26DEC171815"}]
    db = FakeDB(open_sig)
    cyc.run_kalshi_cycle(cfg, db, FakeClient({"KXBTC15M": [mk_market()]}), FakeSpot(), now=NOW)
    assert db.inserted == []                                # ese evento ya tiene señal abierta
    monkeypatch.setattr(Config, "KALSHI_MAX_OPEN_SIGNALS", 1)
    db2 = FakeDB(open_sig)
    other = mk_market(ticker="KXBTC15M-26DEC171830-15", event_ticker="KXBTC15M-26DEC171830")
    cyc.run_kalshi_cycle(cfg, db2, FakeClient({"KXBTC15M": [other]}), FakeSpot(), now=NOW)
    assert db2.inserted == []                               # sin cupos


def test_cycle_no_duplicate_ticker(cfg):
    db = FakeDB()
    client = FakeClient({"KXBTC15M": [mk_market()]})
    cyc.run_kalshi_cycle(cfg, db, client, FakeSpot(), now=NOW)
    db.open = list(db.inserted)
    cyc.run_kalshi_cycle(cfg, db, client, FakeSpot(), now=NOW)
    assert len(db.inserted) == 1


def test_cycle_disabled(monkeypatch):
    monkeypatch.setattr(Config, "KALSHI_ENABLED", False)
    assert cyc.run_kalshi_cycle(Config, FakeDB(), FakeClient(), FakeSpot(), now=NOW) == {"status": "disabled"}


def test_stale_or_missing_spot_blocks_trading_and_counts_as_failure(cfg):
    for spot in (FakeSpot(fresh=False), FakeSpot(none=True)):
        db = FakeDB()
        out = cyc.run_kalshi_cycle(cfg, db, FakeClient({"KXBTC15M": [mk_market()]}), spot, now=NOW)
        assert db.inserted == [] and out["feed"] == "failing"
        assert db.state["kalshi_feed_fail_streak"] == "1"


def test_feed_alert_after_streak_throttle_and_recovery(cfg, monkeypatch):
    monkeypatch.setattr(Config, "KALSHI_FEED_ALERT_STREAK", 3)
    db, n = FakeDB(), FakeNotifier()
    bad = FakeClient(fail=True)
    outs = [cyc.run_kalshi_cycle(cfg, db, bad, FakeSpot(), notifier=n, now=NOW)["feed"] for _ in range(4)]
    assert outs == ["failing", "failing", "alerted", "failing"]
    assert len(n.sent) == 1 and "Kalshi sin datos" in n.sent[0]
    ok = cyc.run_kalshi_cycle(cfg, db, FakeClient({"KXBTC15M": []}), FakeSpot(), notifier=n, now=NOW)
    assert ok["feed"] == "healthy" and len(n.sent) == 2 and "volvió" in n.sent[1]
    assert db.state["kalshi_feed_fail_streak"] == "0"


def open_sig(direction="YES", close_minutes_ago=5, **over):
    s = {"id": 7, "ticker": "KXBTC15M-26DEC171815-15", "event_ticker": "E", "direction": direction,
         "my_prob": 0.66, "eff_price": 0.587,
         "close_time": (NOW - timedelta(minutes=close_minutes_ago)).isoformat()}
    s.update(over)
    return s


@pytest.mark.parametrize("direction,result,expected", [
    ("YES", "yes", "win"), ("YES", "no", "loss"), ("NO", "no", "win"), ("NO", "yes", "loss"),
])
def test_resolve_win_loss_applies_pnl_with_fee_inclusive_price(cfg, direction, result, expected):
    db = FakeDB([open_sig(direction)])
    client = FakeClient(markets={"KXBTC15M-26DEC171815-15": {"result": result, "expiration_value": "60123.4"}})
    out = cyc.run_kalshi_resolve(cfg, db, client, now=NOW)
    assert out["resolved"] == [{"ticker": "KXBTC15M-26DEC171815-15", "outcome": expected}]
    call = db.pnl_calls[0]
    assert call["module"] == "kalshi" and call["outcome"] == expected
    assert call["price"] == 0.587                         # ask + comisión
    assert call["signal_table"] == "kalshi_signals" and call["min_stake_usd"] == Config.KALSHI_MIN_STAKE_USD
    assert db.resolved[0][2] == "60123.4"


def test_resolve_waits_before_close_and_when_unsettled_or_api_down(cfg):
    future = open_sig(close_minutes_ago=-3)
    db = FakeDB([future])
    assert cyc.run_kalshi_resolve(cfg, db, FakeClient(), now=NOW)["still_open"] == 1
    db = FakeDB([open_sig()])
    out = cyc.run_kalshi_resolve(cfg, db, FakeClient(markets={"KXBTC15M-26DEC171815-15": {"result": ""}}), now=NOW)
    assert out["resolved"] == [] and out["still_open"] == 1 and db.pnl_calls == []
    out = cyc.run_kalshi_resolve(cfg, FakeDB([open_sig()]), FakeClient(markets={}), now=NOW)  # get_market -> None
    assert out["request_errors"] == 1


def test_resolve_voids_after_72h_without_pnl(cfg):
    db = FakeDB([open_sig(close_minutes_ago=73 * 60)])
    out = cyc.run_kalshi_resolve(cfg, db, FakeClient(markets={"KXBTC15M-26DEC171815-15": {}}), now=NOW)
    assert out["resolved"][0]["outcome"] == "void" and db.pnl_calls == []


def test_resolve_pnl_failure_does_not_lose_the_result(cfg):
    db = FakeDB([open_sig()])

    def boom(*a, **k):
        raise RuntimeError("rpc caída")
    db.apply_binary_signal_pnl = boom
    out = cyc.run_kalshi_resolve(cfg, db, FakeClient(markets={"KXBTC15M-26DEC171815-15": {"result": "yes"}}), now=NOW)
    assert out["resolved"][0]["outcome"] == "win" and db.resolved


# ───────────────────────── cliente ─────────────────────────
class R:
    def __init__(self, status=200, body=None):
        self.status_code, self._b = status, body or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._b


class S:
    def __init__(self, handler):
        self.handler, self.calls, self.headers = handler, [], {}

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        return self.handler(url, params or {})


def test_client_falls_back_to_second_host_and_paginates():
    def h(url, params):
        if "external-api" in url:
            return R(503)
        if params.get("cursor") == "c2":
            return R(200, {"markets": [{"ticker": "B"}], "cursor": ""})
        return R(200, {"markets": [{"ticker": "A"}], "cursor": "c2"})
    c = KalshiClient(session=S(h))
    out = c.get_markets_closing_between("KXBTC15M", 100, 200)
    assert [m["ticker"] for m in out] == ["A", "B"]
    p = c.session.calls[0][1]
    assert p["series_ticker"] == "KXBTC15M" and p["min_close_ts"] == 100 and p["max_close_ts"] == 200
    assert "status" not in p      # min/max_close_ts solo es compatible con status vacío


def test_client_get_market_not_found_vs_failure():
    c = KalshiClient(session=S(lambda u, p: R(404)))
    assert c.get_market("X") == {}
    c = KalshiClient(session=S(lambda u, p: R(500)))
    assert c.get_market("X") is None


def test_client_fee_multiplier():
    c = KalshiClient(session=S(lambda u, p: R(200, {"series": {"fee_type": "quadratic", "fee_multiplier": 0.5}})))
    assert c.get_fee_multiplier("KXBTCD") == 0.5
    assert len(c.session.calls) == 1 and c.get_fee_multiplier("KXBTCD") == 0.5 and len(c.session.calls) == 1  # caché
    assert KalshiClient(session=S(lambda u, p: R(200, {"series": {"fee_type": "fee_free"}}))).get_fee_multiplier("X") == 0.0
    assert KalshiClient(session=S(lambda u, p: R(500))).get_fee_multiplier("X") == 1.0  # conservador


def test_spot_feed_coinbase_then_kraken_fallback():
    # velas recientes: el feed descarta series con más de 5 minutos
    t1 = int(time.time()) // 60 * 60
    t0 = t1 - 60
    cb = [[t1, 1, 2, 1, 101.0, 5], [t0, 1, 2, 1, 100.0, 5]]   # más nuevo primero

    def h(url, params):
        if "coinbase" in url:
            return R(200, cb)
        return R(500)
    out = SpotFeed(session=S(h)).get_closes_1m("BTC")
    assert out == [(t0, 100.0), (t1, 101.0)]                  # ascendente

    kr = {"result": {"XXBTZUSD": [[t1, "1", "2", "1", "99.5", "1", "1", 1]], "last": 1}}

    def h2(url, params):
        return R(500) if "coinbase" in url else R(200, kr)
    assert SpotFeed(session=S(h2)).get_closes_1m("BTC") == [(t1, 99.5)]
    assert SpotFeed(session=S(lambda u, p: R(500))).get_closes_1m("BTC") is None
    assert SpotFeed(session=S(h)).get_closes_1m("DOGE") is None


def test_string_strikes_are_accepted_and_malformed_market_does_not_break_cycle(cfg):
    cand, why = eng.evaluate_market(mk_market(floor_strike="60000.0"), "KXBTC15M", 60060.0, 0.0005, NOW, Config)
    assert why is None and cand["floor_strike"] == 60000.0
    bad = mk_market(ticker="BAD", event_ticker="EVT-BAD", yes_bid_dollars=object())   # float(object()) -> TypeError
    db = FakeDB()
    out = cyc.run_kalshi_cycle(cfg, db, FakeClient({"KXBTC15M": [bad, mk_market()]}), FakeSpot(), now=NOW)
    assert out["status"] == "ok" and [r["ticker"] for r in db.inserted] == ["KXBTC15M-26DEC171815-15"]
    assert out["series"]["KXBTC15M"]["discarded"].get("error_de_datos") == 1 or out["series"]["KXBTC15M"]["discarded"].get("libro_incompleto") == 1


# ───────────────────── modo sombra y avisos de Telegram ─────────────────────
class ShadowDB(FakeDB):
    def __init__(self, open_signals=None, unresolved=None):
        super().__init__(open_signals)
        self.shadow_logged, self.traded_marks, self.shadow_results, self.pruned = [], [], [], []
        self.unresolved = list(unresolved or [])

    def log_kalshi_shadow(self, rows):
        self.shadow_logged.extend(rows)
        return len(rows)

    def mark_kalshi_shadow_traded(self, ticker, bucket):
        self.traded_marks.append((ticker, bucket))

    def get_unresolved_kalshi_shadow(self, before_iso, limit=30):
        return self.unresolved[:limit]

    def set_kalshi_shadow_result(self, ticker, result, expiration_value=None):
        self.shadow_results.append((ticker, result, expiration_value))

    def prune_kalshi_shadow(self, days):
        self.pruned.append(days)


def test_shadow_row_fields_bucket_and_limits():
    r = eng.shadow_row(mk_market(), "KXBTC15M", 60060.0, 0.0005, NOW, Config, "sin_edge")
    assert r["ticker"] == "KXBTC15M-26DEC171815-15" and r["bucket"] == 1       # 8 min // 5
    assert r["mid"] == pytest.approx(0.56) and r["decision"] == "sin_edge" and 0.7 < r["model_prob_yes"] < 0.76
    ladder = mk_market(close_time=(NOW + timedelta(minutes=50)).isoformat().replace("+00:00", "Z"))
    assert eng.shadow_row(ladder, "KXBTCD", 60060.0, 0.0005, NOW, Config, "x")["bucket"] == 3   # 50 // 15
    assert eng.shadow_row(mk_market(close_time=(NOW + timedelta(minutes=1)).isoformat()), "KXBTC15M", 60060.0, 0.0005, NOW, Config, "x") is None
    assert eng.shadow_row(mk_market(yes_bid_dollars=""), "KXBTC15M", 60060.0, 0.0005, NOW, Config, "x") is None
    assert eng.shadow_row(mk_market(floor_strike=None), "KXBTC15M", 60060.0, 0.0005, NOW, Config, "x") is None


def test_select_shadow_rows_bounds_volume_and_keeps_traded():
    rows = []
    for i in range(10):   # 10 strikes de un mismo evento
        rows.append({"ticker": f"T{i}", "bucket": 0, "event_ticker": "E", "mid": 0.05 + i * 0.1,
                     "model_prob_yes": 0.05 + i * 0.1 + (0.2 if i == 0 else 0.0), "decision": "sin_edge"})
    rows[9]["decision"] = "traded"
    out = eng.select_shadow_rows(rows, per_event=2)
    tickers = {r["ticker"] for r in out}
    assert {"T4", "T5"} <= tickers                     # los más cercanos al 50%
    assert "T0" in tickers                             # el de mayor desacuerdo (modelo +20 pts)
    assert "T9" in tickers                             # el operado se conserva siempre
    assert len(out) <= 2 + 2 + 1


def test_cycle_logs_shadow_for_traded_and_not_traded(cfg):
    traded = mk_market()
    quiet = mk_market(ticker="KXBTC15M-26DEC171830-15", event_ticker="KXBTC15M-26DEC171830",
                      yes_bid_dollars="0.7200", yes_ask_dollars="0.7400", no_ask_dollars="0.2900")  # sin edge
    db = ShadowDB()
    out = cyc.run_kalshi_cycle(cfg, db, FakeClient({"KXBTC15M": [traded, quiet]}), FakeSpot(), now=NOW)
    by_ticker = {r["ticker"]: r for r in db.shadow_logged}
    assert by_ticker["KXBTC15M-26DEC171815-15"]["decision"] == "traded"
    assert by_ticker["KXBTC15M-26DEC171830-15"]["decision"] == "sin_edge"      # también se mide lo que NO se opera
    assert db.traded_marks == [("KXBTC15M-26DEC171815-15", by_ticker["KXBTC15M-26DEC171815-15"]["bucket"])]
    assert out["shadow_logged"] == 2


def test_shadow_disabled_and_shadow_failure_never_break_the_cycle(cfg, monkeypatch):
    monkeypatch.setattr(Config, "KALSHI_SHADOW_ENABLED", False)
    db = ShadowDB()
    cyc.run_kalshi_cycle(cfg, db, FakeClient({"KXBTC15M": [mk_market()]}), FakeSpot(), now=NOW)
    assert db.shadow_logged == [] and len(db.inserted) == 1
    monkeypatch.setattr(Config, "KALSHI_SHADOW_ENABLED", True)
    db2 = ShadowDB()

    def boom(rows):
        raise RuntimeError("tabla caída")
    db2.log_kalshi_shadow = boom
    out = cyc.run_kalshi_cycle(cfg, db2, FakeClient({"KXBTC15M": [mk_market()]}), FakeSpot(), now=NOW)
    assert out["status"] == "ok" and len(db2.inserted) == 1 and out["shadow_logged"] == 0


def test_signal_message_content_and_telegram_flag(cfg, monkeypatch):
    db, n = ShadowDB(), FakeNotifier()
    cyc.run_kalshi_cycle(cfg, db, FakeClient({"KXBTC15M": [mk_market()]}), FakeSpot(), notifier=n, now=NOW)
    assert len(n.sent) == 1
    msg = n.sent[0]
    assert 'COMPRAR "SÍ"' in msg and "BTC ≥ 60,000" in msg and "KALSHI (simulado)" in msg
    assert "Mi prob:" in msg and "EV neto:" in msg and "https://kalshi.com/markets/kxbtc15m" in msg
    monkeypatch.setattr(Config, "KALSHI_NOTIFY_SIGNALS", False)
    n2 = FakeNotifier()
    cyc.run_kalshi_cycle(cfg, ShadowDB(), FakeClient({"KXBTC15M": [mk_market()]}), FakeSpot(), notifier=n2, now=NOW)
    assert n2.sent == []
    monkeypatch.setattr(Config, "KALSHI_NOTIFY_SIGNALS", True)
    n3 = FakeNotifier()
    n3.enabled = False
    cyc.run_kalshi_cycle(cfg, ShadowDB(), FakeClient({"KXBTC15M": [mk_market()]}), FakeSpot(), notifier=n3, now=NOW)
    assert n3.sent == []


def test_telegram_failure_does_not_block_signal_or_cycle(cfg):
    class BrokenNotifier(FakeNotifier):
        def send_message(self, t):
            raise RuntimeError("telegram caído")
    db = ShadowDB()
    out = cyc.run_kalshi_cycle(cfg, db, FakeClient({"KXBTC15M": [mk_market()]}), FakeSpot(), notifier=BrokenNotifier(), now=NOW)
    assert out["status"] == "ok" and len(db.inserted) == 1


def test_describe_strike_and_levels():
    assert eng.describe_strike({"asset": "BTC", "strike_type": "greater", "floor_strike": 44509.25}) == "BTC ≥ 44,509"
    assert eng.describe_strike({"asset": "ETH", "strike_type": "greater_or_equal", "floor_strike": 1425.65}) == "ETH ≥ 1,425.65"
    assert eng.describe_strike({"asset": "ETH", "strike_type": "less", "cap_strike": 1425.0}) == "ETH < 1,425"
    assert eng.describe_strike({"asset": "BTC", "strike_type": "between", "floor_strike": 44000, "cap_strike": 44500}) == "BTC 44,000–44,500"


def test_result_message_win_loss_and_equity(cfg):
    sig = open_sig("YES", expiration_value="60123.4", asset="BTC", strike_type="greater_or_equal", floor_strike=60000.0)
    win = eng.build_result_message(sig, "win", 20.18)
    assert win.startswith("✅") and "ganó" in win and "Ganaste 70%" in win and "$20.18" in win and "60123.4" in win
    loss = eng.build_result_message(sig, "loss", None)
    assert loss.startswith("🛑") and "perdió" in loss and "Perdiste 100%" in loss and "Equity" not in loss


def test_resolve_sends_result_message_and_respects_flag(cfg, monkeypatch):
    sig = open_sig("NO", asset="BTC", strike_type="greater_or_equal", floor_strike=60000.0)
    client = FakeClient(markets={"KXBTC15M-26DEC171815-15": {"result": "no", "expiration_value": "59990"}})
    db, n = ShadowDB([sig]), FakeNotifier()
    db.apply_binary_signal_pnl = lambda *a, **k: 20.31
    cyc.run_kalshi_resolve(cfg, db, client, notifier=n, now=NOW)
    assert len(n.sent) == 1 and n.sent[0].startswith("✅") and "$20.31" in n.sent[0]
    monkeypatch.setattr(Config, "KALSHI_NOTIFY_RESOLUTIONS", False)
    n2 = FakeNotifier()
    cyc.run_kalshi_resolve(cfg, ShadowDB([open_sig("NO")]), client, notifier=n2, now=NOW)
    assert n2.sent == []


def test_resolve_shadow_sets_results_voids_old_and_prunes_once(cfg):
    item = lambda t, mins_ago: {"ticker": t, "close_time": (NOW - timedelta(minutes=mins_ago)).isoformat()}
    db = ShadowDB(unresolved=[item("A", 10), item("B", 10), item("C", 73 * 60), item("D", 10)])
    client = FakeClient(markets={"A": {"result": "yes", "expiration_value": "1.5"}, "B": {"result": "no"},
                                 "C": {}, "D": {"result": ""}})
    out = cyc.run_kalshi_resolve(cfg, db, client, now=NOW)
    assert out["shadow_resolved"] == 2
    assert ("A", "yes", "1.5") in db.shadow_results and ("B", "no", None) in db.shadow_results
    assert ("C", "void", None) in db.shadow_results            # nunca liquidó en 72 h
    assert all(r[0] != "D" for r in db.shadow_results)         # aún sin resultado: se reintenta
    assert db.pruned == [cfg.KALSHI_SHADOW_RETENTION_DAYS]
    cyc.run_kalshi_resolve(cfg, db, client, now=NOW)
    assert len(db.pruned) == 1                                  # limpieza limitada a 1 vez cada 6 h


def test_resolve_shadow_failure_is_harmless(cfg):
    db = ShadowDB()

    def boom(*a, **k):
        raise RuntimeError("db caída")
    db.get_unresolved_kalshi_shadow = boom
    assert cyc.run_kalshi_resolve(cfg, db, FakeClient(), now=NOW)["status"] == "ok"


def test_describe_bet_in_plain_words():
    assert eng.describe_bet({"asset": "BTC", "strike_type": "greater", "direction": "YES"}) == "que BTC cierre por encima del umbral"
    assert eng.describe_bet({"asset": "BTC", "strike_type": "greater_or_equal", "direction": "NO"}) == "que BTC cierre por debajo del umbral"
    assert eng.describe_bet({"asset": "ETH", "strike_type": "less", "direction": "NO"}) == "que ETH cierre por encima del umbral"
    assert eng.describe_bet({"asset": "ETH", "strike_type": "between", "direction": "YES"}) == "que ETH cierre dentro del rango"
    msg = eng.build_signal_message({"asset": "ETH", "market_kind": "up15m", "series_ticker": "KXETH15M", "strike_type": "greater_or_equal",
                                    "floor_strike": 1425.65, "cap_strike": None, "direction": "NO", "my_prob": 0.44, "market_price": 0.36,
                                    "fee_per_contract": 0.016, "ev_net": 0.064, "spot": 1426.0, "sigma_per_min": 0.0009,
                                    "minutes_left": 12.0, "close_time": "2026-12-18T14:30:00+00:00"}, Config)
    assert "Apuesta: que ETH cierre por debajo del umbral" in msg



# ───────────────────── auditoría 19/12: pausa de operación y sombra ampliada ─────────────────────
def test_trading_is_paused_by_default():
    assert Config.KALSHI_TRADING_ENABLED is False or "KALSHI_TRADING_ENABLED" in os.environ


def test_paused_cycle_measures_but_does_not_trade_or_notify(cfg, monkeypatch):
    monkeypatch.setattr(Config, "KALSHI_TRADING_ENABLED", False)
    db, n = ShadowDB(), FakeNotifier()
    out = cyc.run_kalshi_cycle(cfg, db, FakeClient({"KXBTC15M": [mk_market()]}), FakeSpot(), notifier=n, now=NOW)
    assert out["status"] == "ok" and out["trading"] == "paused"
    assert db.inserted == [] and n.sent == []                       # ni señales ni Telegram
    assert len(db.shadow_logged) == 1                                # pero la sombra sigue midiendo
    assert db.shadow_logged[0]["decision"] == "candidato_no_operado"
    assert out["feed"] == "healthy"                                  # la salud del feed no depende de operar


def test_paused_resolver_still_closes_open_signals(cfg, monkeypatch):
    monkeypatch.setattr(Config, "KALSHI_TRADING_ENABLED", False)
    db = ShadowDB([open_sig("YES")])
    out = cyc.run_kalshi_resolve(cfg, db, FakeClient(markets={"KXBTC15M-26DEC171815-15": {"result": "yes"}}), now=NOW)
    assert out["resolved"][0]["outcome"] == "win" and db.pnl_calls


def test_enabled_cycle_reports_trading_enabled(cfg):
    out = cyc.run_kalshi_cycle(cfg, ShadowDB(), FakeClient({"KXBTC15M": [mk_market()]}), FakeSpot(), now=NOW)
    assert out["trading"] == "enabled"


def test_compute_spot_features_windows_and_vol():
    base = 1_700_000_000
    closes = [(base + 60 * i, 100.0 * math.exp(0.0002 * i + (0.0003 if i % 2 else -0.0003))) for i in range(300)]
    f = eng.compute_spot_features(closes)
    assert f["ret_5m"] == pytest.approx(math.log(closes[-1][1] / closes[-1 - 5][1]))
    assert f["ret_60m"] == pytest.approx(math.log(closes[-1][1] / closes[-1 - 60][1]))
    assert f["ret_240m"] is not None and f["sigma_short"] > 0 and f["sigma_long"] > 0
    short = eng.compute_spot_features(closes[-50:])
    assert short["ret_60m"] is None and short["ret_240m"] is None and short["ret_15m"] is not None   # sin historial: None
    assert eng.compute_spot_features([])["ret_5m"] is None


def test_features_skip_missing_candles_by_timestamp():
    base = 1_700_000_000
    closes = [(base, 100.0), (base + 60, 101.0), (base + 600, 110.0)]      # hueco de 9 minutos
    f = eng.compute_spot_features(closes)
    assert f["ret_5m"] == pytest.approx(math.log(110.0 / 101.0))           # la vela de hace >=5 min es la de +60s


def test_shadow_row_includes_book_fields_and_features():
    m = mk_market(yes_bid_size_fp="40.00", yes_ask_size_fp="10.00", last_price_dollars="0.5600",
                  volume_24h_fp="1234.00", open_interest_fp="55.00")
    feats = {"ret_5m": 0.0012, "ret_15m": 0.003, "sigma_short": 0.0006, "btc_ret_15m": 0.001, "no_es_columna": 9}
    r = eng.shadow_row(m, "KXBTC15M", 60060.0, 0.0005, NOW, Config, "sin_edge", features=feats)
    assert r["yes_bid_size"] == 40.0 and r["yes_ask_size"] == 10.0 and r["last_price"] == 0.56
    assert r["volume_24h"] == 1234.0 and r["open_interest"] == 55.0
    assert r["ret_5m"] == 0.0012 and r["btc_ret_15m"] == 0.001 and "no_es_columna" not in r
    bare = eng.shadow_row(mk_market(), "KXBTC15M", 60060.0, 0.0005, NOW, Config, "sin_edge")
    assert bare["yes_bid_size"] is None and "ret_5m" not in bare


def test_cycle_attaches_asset_and_btc_factor_features(cfg, monkeypatch):
    monkeypatch.setattr(Config, "KALSHI_SERIES", ["KXETH15M"])
    eth = mk_market(ticker="KXETH15M-26DEC171815-15", event_ticker="KXETH15M-26DEC171815", floor_strike=1425.0)

    class TwoAssets(FakeSpot):
        def get_closes_1m(self, asset):
            return super().get_closes_1m(asset)
    db = ShadowDB()
    cyc.run_kalshi_cycle(cfg, db, FakeClient({"KXETH15M": [eth]}), TwoAssets(px=1426.0), now=NOW)
    row = db.shadow_logged[0]
    assert row["asset"] == "ETH" and row["ret_15m"] is not None
    assert row["btc_ret_15m"] is not None and row["btc_ret_60m"] is not None       # BTC se carga como factor aunque no se opere
    assert row["sigma_short"] > 0 and row["sigma_long"] > 0


def test_btc_factor_failure_is_not_a_feed_failure(cfg, monkeypatch):
    monkeypatch.setattr(Config, "KALSHI_SERIES", ["KXETH15M"])

    class OnlyEth(FakeSpot):
        def get_closes_1m(self, asset):
            return None if asset == "BTC" else super().get_closes_1m(asset)
    eth = mk_market(ticker="KXETH15M-26DEC171815-15", event_ticker="KXETH15M-26DEC171815", floor_strike=1425.0)
    db = ShadowDB()
    out = cyc.run_kalshi_cycle(cfg, db, FakeClient({"KXETH15M": [eth]}), OnlyEth(px=1426.0), now=NOW)
    assert out["feed"] == "healthy" and out["problems"] == []
    assert db.shadow_logged[0]["btc_ret_15m"] is None                  # el dato falta, la fila se guarda igual


def test_db_shadow_falls_back_to_base_columns_if_migration_missing():
    import supabase_db

    class T:
        def __init__(self, owner):
            self.owner = owner

        def upsert(self, rows, **kw):
            self.rows = rows
            return self

        def execute(self):
            self.owner.calls.append(self.rows)
            if len(self.owner.calls) == 1:
                raise Exception("Could not find the 'ret_5m' column of 'kalshi_shadow' (PGRST204)")

    class SB:
        def __init__(self):
            self.calls = []

        def table(self, name):
            return T(self)
    db = supabase_db.SupabaseDatabase.__new__(supabase_db.SupabaseDatabase)
    db.client = SB()
    row = eng.shadow_row(mk_market(), "KXBTC15M", 60060.0, 0.0005, NOW, Config, "sin_edge", features={"ret_5m": 0.001})
    assert "ret_5m" in row and "yes_bid_size" in row
    assert db.log_kalshi_shadow([row]) == 1
    assert len(db.client.calls) == 2
    retry = db.client.calls[1][0]
    assert set(retry) <= set(eng.SHADOW_BASE_COLUMNS) and "ret_5m" not in retry and retry["ticker"] == row["ticker"]
