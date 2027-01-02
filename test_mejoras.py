from datetime import datetime, timezone

import btc15m_cycle
from resolution_health import check_resolution_health


class _DB:
    def __init__(self, pending):
        self.pending, self.resolved = pending, {}

    def get_btc15m_unresolved(self, before):
        return self.pending

    def resolve_btc15m_slug(self, slug, y, expired=False):
        assert not expired  # nunca se borran filas
        self.resolved[slug] = y


def test_shadow_resolver(monkeypatch):
    monkeypatch.setattr(btc15m_cycle, "_fetch_event", lambda c, s, timeout=8: {"slug": s})
    monkeypatch.setattr(btc15m_cycle, "parse_event",
                        lambda ev, t0: {"winning_outcome": None if t0 == 2 else "UP"})
    db = _DB([("btc-1", 1), ("btc-2", 2), ("btc-3", 3)])
    assert btc15m_cycle._resolve_shadow(db, None, 100) == 2
    assert db.resolved == {"btc-1": 1, "btc-3": 1}


def test_health_without_supabase_is_noop():
    assert check_resolution_health(object(), None, datetime.now(timezone.utc)) == []
