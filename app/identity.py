"""Who the user is, ONLY from what the user typed in the app (settings "my_names" and "my_emails"). Nothing is learned
or looked up: no Google account, Gmail, About me, memories or files are read for this.

Used so the Secretary never treats the user as another person (no "Save <you> to People?", no meeting "with" yourself).
Cached; re-read only when settings.json changes (one file stat, at most every 10 s).
Time zones live in app/tz.py (Email & Calendar); home_tz() / parse_tz() here only pass through to it."""
import os
import re
import threading
import time
from email.utils import parseaddr

from . import config

EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
SELF_WORDS = {"me", "myself", "i", "self", "user", "the user", "yourself"}
_CHECK_EVERY = 10.0

_lock = threading.Lock()
_cache = {"mtime": None, "checked": 0.0, "emails": frozenset(), "names": frozenset(), "typed": ()}


def _split(v):
    if isinstance(v, (list, tuple, set)):
        return [str(x) for x in v]
    return re.split(r"[,;\n]+", str(v or ""))


def _clean(n):
    return re.sub(r"\s+", " ", str(n or "")).strip(" \t\"'“”‘’.,:;()<>")


def _fresh():
    now = time.monotonic()
    if _cache["mtime"] is not None and now - _cache["checked"] < _CHECK_EVERY:
        return _cache
    with _lock:
        try:
            mtime = os.stat(config.SETTINGS_FILE).st_mtime_ns
        except OSError:
            mtime = 0
        if mtime != _cache["mtime"]:
            s = config.settings()
            emails = {e.strip().lower() for e in _split(s.get("my_emails")) if EMAIL.fullmatch(e.strip())}
            typed = tuple(dict.fromkeys(n for n in (_clean(x) for x in _split(s.get("my_names"))) if n and not EMAIL.search(n)))
            names = {n.lower() for n in typed}
            names |= {n.split()[0].lower() for n in typed if len(n.split()) > 1}   # "Alex Rivera" -> "alex" too
            _cache.update(emails=frozenset(emails), names=frozenset(names), typed=typed, mtime=mtime)
        _cache["checked"] = now
    return _cache


def refresh():
    """Re-read the settings on the next call (e.g. right after the user saves them)."""
    _cache.update(mtime=None, checked=0.0)


# ---------------------------------------------------------------- the contract (CONTRACTS.md)
def my_emails():
    """Lowercase addresses the user entered as their own."""
    return set(_fresh()["emails"])


def my_names():
    """Lowercase names / nicknames the user entered (plus the first name of each full name)."""
    return set(_fresh()["names"])


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip(" \t\"'“”‘’.,:;()").lower()


def is_me(who):
    """True for one of the user's own addresses, "Name <address>", one of their names, or "me"/"myself". No AI call."""
    if not who:
        return False
    c = _fresh()
    raw = str(who).strip()
    if EMAIL.search(raw):
        name, addr = parseaddr(raw)
        if {e.lower() for e in EMAIL.findall(raw)} & c["emails"]:
            return True
        n = _norm(name if addr else "")              # "Alex Rivera <other@x.com>": a full name still counts
        return len(n.split()) > 1 and n in c["names"]
    n = _norm(raw)
    return bool(n) and (n in SELF_WORDS or n in c["names"])


def home_tz():
    """The user's own zone. Thin wrapper: app/tz.py owns time zones. Until it exists, this PC's zone."""
    try:
        from . import tz
    except ImportError:
        return config.now().tzinfo
    return tz.home_tz()


def parse_tz(text):
    """"EST", "London", "GMT+1"... -> tzinfo or None. Thin wrapper around app/tz.py (None until it exists)."""
    try:
        from . import tz
    except ImportError:
        return None
    return tz.parse_tz(text)


def summary():
    """1-3 short lines for prompts, from what the user entered. Empty if they entered nothing."""
    c = _fresh()
    lines = []
    if c["typed"]:
        lines.append("The user's name: " + c["typed"][0] + (f" (also goes by {', '.join(c['typed'][1:4])})"
                                                             if len(c["typed"]) > 1 else "") + ".")
    if c["emails"]:
        lines.append("The user's own email addresses: " + ", ".join(sorted(c["emails"])[:6]) + ".")
    if lines:
        lines.append("Those names and addresses are the user themself: never save them as a contact or person, and never "
                     "plan a meeting 'with' them.")
    return "\n".join(lines)
