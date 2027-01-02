"""Aviso cuando un módulo lleva horas sin anotar resultados."""
import logging
from datetime import timedelta

log = logging.getLogger("resolution_health")
MAX_HOURS = 6
SIGNAL_TABLES = ("btc15m_signals", "bn15m_signals", "kalshi_signals")


def stale_modules(db, now):
    limit = now - timedelta(hours=MAX_HOURS)
    stale = []
    for table in SIGNAL_TABLES:
        try:
            res = (db.client.table(table).select("id").is_("outcome", "null")
                   .lt("close_time", limit.isoformat()).limit(1).execute())
            if res.data:
                stale.append(table)
        except Exception as e:
            log.warning(f"health {table}: {e}")
    try:
        pending = (db.client.table("btc15m_shadow").select("id").is_("y", "null")
                   .lt("t_end", int(limit.timestamp())).limit(1).execute()).data
        recent = (db.client.table("btc15m_shadow").select("id")
                  .gte("resolved_at", limit.isoformat()).limit(1).execute()).data
        if pending and not recent:
            stale.append("btc15m_shadow")
    except Exception as e:
        log.warning(f"health btc15m_shadow: {e}")
    return stale


def check_resolution_health(db, notifier, now):
    """Avisa como máximo una vez al día. Nunca interrumpe el ciclo."""
    if getattr(db, "client", None) is None:
        return []
    try:
        stale = stale_modules(db, now)
        if not stale:
            return []
        msg = f"Sin resolver resultados hace más de {MAX_HOURS}h: {', '.join(stale)}"
        log.warning(msg)
        today = now.date().isoformat()
        if (notifier is not None and getattr(notifier, "enabled", False)
                and db.get_state("resolution_health_alert") != today):
            notifier.send_message(msg)
            db.set_state("resolution_health_alert", today)
        return stale
    except Exception as e:
        log.warning(f"health: {e}")
        return []
