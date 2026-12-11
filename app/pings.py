"""Ping center: remembers which deadlines the user was already told about, and when, across every place that
mentions them (9 AM briefing, deadline radar, the day-before nudge, Canvas alerts). Each of those asks
recently_told() first, so the same deadline isn't pinged twice within a few hours."""
import re
import time

from . import db

KEY = "pings_told"
KEEP = 3 * 24 * 3600                    # forget mentions older than 3 days
WINDOW = 4 * 3600                       # "already told" = within the last 4 hours


def topic(title):
    """Same deadline, whatever the source calls it: 'Due: Lab 4 report' == 'Lab 4 Report'."""
    t = re.sub(r"^\s*due:\s*", "", str(title or ""), flags=re.I)
    return re.sub(r"[^a-z0-9]", "", t.lower())[:40]


def _load():
    told = db.kv_get(KEY) or {}
    now = time.time()
    return {k: v for k, v in told.items() if now - v < KEEP}


def told(*titles):
    """Record that these deadlines were just mentioned to the user."""
    d, now = _load(), time.time()
    for t in titles:
        if topic(t):
            d[topic(t)] = now
    db.kv_set(KEY, d)


def recently_told(title, window=WINDOW):
    k = topic(title)
    return bool(k) and time.time() - _load().get(k, 0) < window
