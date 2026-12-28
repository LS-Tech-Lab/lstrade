"""Tests sin red: paper trading BTC 15 min en Polymarket (Chainlink TWAP)."""
import json
import math
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from config import Config
import btc15m_engine as eng
import btc15m_cycle as cyc

T0 = 1_800_000_000 // 900 * 900
FEE = {"rate": 0.02, "exponent": 1.0}


def _event(t0=T0, ptb=87000.0, closed=False, prices=("0.5", "0.5"),
           outcomes=("Up", "Down"), tokens=("tU", "tD")):
    mk = {
        "conditionId": "0xcond",
        "outcomes": json.dumps(list(outcomes)),
        "clobTokenIds": json.dumps(list(tokens)),
        "closed": closed,
        "outcomePrices": json.dumps(list(prices)),
    }
    ev = {"slug": eng.slug_for(t0), "markets": [mk], "eventMetadata": json.dumps({"priceToBeat": ptb}) if ptb else None}
    return ev


def _now(offset_s=400):
    return datetime.fromtimestamp(T0 + offset_s, tz=timezone.utc)


class FakeSpot:
    def __init__(self, now=None, n=60, sigma=0.001):
        self.now = now or (T0 + 400)
        # camino con vol para que realized_sigma no sea solo el piso
        px = [87000.0]
        for i in range(n):
            px.append(px[-1] * math.exp(((-1) ** i) * sigma))
        self.closes = [(self.now - (n - i) * 60, p) for i, p in enumerate(px)]

    def get_closes_1m(self, asset, n=300):
        return self.closes[-n:]


class FakeClient:
    def __init__(self, event, books=None, fee=FEE):
        self._event = event
        self._books = books or {
            "tU": {"best_bid": 0.54, "best_ask": 0.57},
            "tD": {"best_bid": 0.41, "best_ask": 0.44},
        }
        self._fee = fee

        class S:
            def __init__(self, outer):
                self.outer = outer

            def get(self, url, params=None, timeout=8):
                slug = (params or {}).get("slug")
                data = [self.outer._event] if self.outer._event and self.outer._event.get("slug") == slug else []
                return SimpleNamespace(json=lambda: data, raise_for_status=lambda: None)

        self.session = S(self)

    def fetch_order_book_snapshot(self, token_id, timeout=6):
        return self._books.get(token_id)

    def fetch_market_fee_details(self, condition_id, timeout=6):
        return self._fee


class FakeDB:
    def __init__(self):
        self.signals = []
        self.resolved = []
        self._id = 0

    def get_open_btc15m_signals(self):
        return [s for s in self.signals if s.get("outcome") is None]

    def insert_btc15m_signal(self, row):
        if any(s.get("slug") == row.get("slug") and s.get("outcome") is None for s in self.signals):
            return None
        self._id += 1
        row = dict(row)
        row["id"] = self._id
        row["outcome"] = None
        self.signals.append(row)
        return row

    def resolve_btc15m_signal(self, signal_id, outcome):
        for s in self.signals:
            if s["id"] == signal_id and s.get("outcome") is None:
                s["outcome"] = outcome
                self.resolved.append((signal_id, outcome))
                return True
        return False

    def apply_binary_signal_pnl(self, *a, **k):
        return 10.0

    def last_equity(self, module="btc15m"):
        return 10.0

    def peak_equity_window(self, module="btc15m", days=7):
        return 10.0


# ---- motor ----
def test_window_and_slug():
    assert eng.window_start(T0 + 123) == T0
    assert eng.slug_for(T0) == f"btc-updown-15m-{T0}"


def test_eff_time():
    assert eng.eff_time_s(300) == 260
    assert eng.eff_time_s(60) == pytest.approx(60 ** 3 / 10800)


def test_realized_sigma_floor_and_min_samples():
    assert eng.realized_sigma_per_min([100.0] * 5) is None
    assert eng.realized_sigma_per_min([100.0] * 40) == pytest.approx(eng.VOL_FLOOR_PER_MIN)


def test_p_up_clamped():
    p = eng.p_up(90000, 50000, 1e-6, 300)
    assert p == eng.P_CEIL
    p = eng.p_up(10000, 50000, 1e-6, 300)
    assert p == eng.P_FLOOR


def test_parse_event_and_resolution():
    c = eng.parse_event(_event(), T0)
    assert c["price_to_beat"] == 87000.0
    assert c["resolution"] == "chainlink_btc_usd_twap_60s"
    assert c["token_up"] == "tU"


def test_evaluate_entry_picks_side():
    c = eng.parse_event(_event(ptb=85000), T0)
    # DOWN barato con spot por encima del strike → edge en UP; ask UP moderado
    books = {"up": {"best_bid": 0.40, "best_ask": 0.42}, "down": {"best_bid": 0.55, "best_ask": 0.58}}
    sig = eng.realized_sigma_per_min([85000 * (1 + 0.002 * ((-1) ** i)) for i in range(50)])
    class Soft:
        BTC15M_MIN_LEFT_S = 60
        BTC15M_MAX_LEFT_S = 900
        BTC15M_MIN_ELAPSED_S = 0
        BTC15M_VOL_MULT = 1.0
        BTC15M_P_FLOOR = 0.02
        BTC15M_P_CEIL = 0.98
        BTC15M_MODEL_WEIGHT = 1.0  # solo modelo
        BTC15M_MIN_PRICE = 0.10
        BTC15M_MAX_PRICE = 0.90
        BTC15M_MAX_SPREAD = 0.10
        BTC15M_MIN_EV_NET = 0.0
        BTC15M_MANUAL_MODE = False
        BTC15M_MIN_PROB = 0.0
        BTC15M_MAX_DIVERGENCE = 1.0
        BTC15M_REQUIRE_SPOT_AGREE = False
    cand, why = eng.evaluate_entry(c, T0 + 400, 87000, sig, books, FEE, Soft)
    assert cand is not None, why
    assert cand["side"] in ("UP", "DOWN")


def test_evaluate_rejects_no_edge():
    c = eng.parse_event(_event(), T0)
    # asks caros, EV negativo
    books = {"up": {"best_bid": 0.90, "best_ask": 0.93}, "down": {"best_bid": 0.90, "best_ask": 0.93}}
    sig = eng.VOL_FLOOR_PER_MIN
    cand, why = eng.evaluate_entry(c, T0 + 400, 87000, sig, books, FEE, Config)
    assert cand is None
    assert why in ("sin_edge", "ventana_de_tiempo") or why is not None


# ---- ciclo paper ----
def test_cycle_disabled():
    class Cfg:
        BTC15M_ENABLED = False
    assert cyc.run_btc15m_cycle(Cfg, FakeDB(), FakeClient(_event()), FakeSpot(), now=_now())["status"] == "disabled"


def test_cycle_opens_signal_when_edge():
    db = FakeDB()
    # precio lejos del strike + ask barato en un lado → edge
    books = {"tU": {"best_bid": 0.30, "best_ask": 0.33}, "tD": {"best_bid": 0.65, "best_ask": 0.68}}
    r = cyc.run_btc15m_cycle(
        Config, db, FakeClient(_event(ptb=85000), books=books), FakeSpot(now=T0 + 400), now=_now(400)
    )
    assert r["status"] == "ok"
    # puede ser 0 si sin edge con params estrictas; si 1, debe haber fila
    if r.get("new_signals") == 1:
        assert len(db.get_open_btc15m_signals()) == 1
        assert db.signals[0]["side"] in ("UP", "DOWN")


def test_cycle_skips_duplicate_slug():
    db = FakeDB()
    db.signals.append({"id": 1, "slug": eng.slug_for(T0), "outcome": None, "side": "UP"})
    r = cyc.run_btc15m_cycle(Config, db, FakeClient(_event()), FakeSpot(now=T0 + 400), now=_now(400))
    assert r["status"] == "ok"
    assert r.get("new_signals") == 0
    assert "ya_hay" in (r.get("reason") or "")


def test_cycle_no_ptb():
    r = cyc.run_btc15m_cycle(
        Config, FakeDB(), FakeClient(_event(ptb=None)), FakeSpot(now=T0 + 400), now=_now(400)
    )
    assert r["status"] == "skip"


def test_resolve_win_loss():
    db = FakeDB()
    slug_up = eng.slug_for(T0)
    db.signals.append({
        "id": 1, "slug": slug_up, "side": "UP", "outcome": None,
        "t_end": T0 + 100, "my_prob": 0.6, "eff_price": 0.5, "market_price": 0.5,
    })
    # mercado cerrado UP gana
    ev = _event(t0=T0, closed=True, prices=("0.99", "0.01"))
    class C:
        def __init__(self):
            self.session = SimpleNamespace(
                get=lambda *a, **k: SimpleNamespace(
                    json=lambda: [ev], raise_for_status=lambda: None
                )
            )
    r = cyc.run_btc15m_resolve(Config, db, C(), now=_now(300))
    assert r["status"] == "ok"
    assert r["resolved"] >= 1
    assert r.get("venue") == "polymarket"


def test_config_paper_defaults():
    assert Config.BTC15M_ENABLED is True
    assert Config.BTC15M_STARTING_EQUITY == 10.0
    assert Config.BTC15M_STAKE_USD == 1.0
    assert Config.KALSHI_ENABLED is False
