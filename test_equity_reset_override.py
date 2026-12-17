"""Tests sin red: el reset de equity puede vivir en bot_state (lo escribe el dashboard)."""
import os
os.environ.setdefault("SUPABASE_URL", "http://x")
os.environ.setdefault("SUPABASE_KEY", "x")

from config import Config
import supabase_db


def make_db(state):
    db = supabase_db.SupabaseDatabase.__new__(supabase_db.SupabaseDatabase)
    db.get_state = lambda key, default=None: state.get(key, default)
    return db


def test_without_key_uses_config():
    assert make_db({}).equity_reset_ts("crypto") == Config.equity_reset_ts("crypto")


def test_newer_override_wins():
    newer = "2026-12-17T10:00:00.000Z"
    assert make_db({"equity_reset_ts_crypto": newer}).equity_reset_ts("crypto") == newer


def test_older_override_is_ignored():
    assert make_db({"equity_reset_ts_crypto": "2020-01-01T00:00:00Z"}).equity_reset_ts("crypto") == Config.equity_reset_ts("crypto")


def test_garbage_or_db_error_falls_back_to_config():
    assert make_db({"equity_reset_ts_crypto": "no-es-fecha"}).equity_reset_ts("crypto") == Config.equity_reset_ts("crypto")
    db = make_db({})
    def boom(*a, **k): raise RuntimeError("db caída")
    db.get_state = boom
    assert db.equity_reset_ts("crypto") == Config.equity_reset_ts("crypto")


def test_override_is_per_module():
    db = make_db({"equity_reset_ts_crypto": "2026-12-17T10:00:00Z"})
    assert db.equity_reset_ts("polymarket") == Config.equity_reset_ts("polymarket")


def test_default_correlated_positions_is_2_unless_env():
    if "MAX_CORRELATED_POSITIONS" not in os.environ:
        assert Config.MAX_CORRELATED_POSITIONS == 2
