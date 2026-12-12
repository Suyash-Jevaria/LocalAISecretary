"""Time zones, the one place for them (owner: Email & Calendar). identity.home_tz / parse_tz pass through to here.
- parse_tz("EST" / "ET" / "PT" / "CET" / "GMT+1" / "London" / "IST" ...) -> a DST-aware tzinfo, or None.
- home_tz(): the user's zone: Settings "my_tz" if set, else this PC's zone (Windows' DST rules, any date).
- zone_in(text): the zone written next to a time ("3pm EST", "10am London time"); both_times(): "8 PM (3 PM New York)".
Python's zoneinfo needs the tzdata package, which this PC doesn't have, so the common zones and their daylight-saving
rules (US, EU, Australia, New Zealand) are written out here. Plain code, no AI, nothing runs while idle."""
import re
import time
from datetime import datetime, timedelta, timezone, tzinfo


def _nth_sunday(y, m, n):
    """n-th Sunday of a month (n=-1: the last one)."""
    if n > 0:
        d = datetime(y, m, 1)
        d += timedelta(days=(6 - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)
    d = datetime(y, m + 1, 1) - timedelta(days=1) if m < 12 else datetime(y, 12, 31)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def _dst_window(rule, y):
    """(start, end) of daylight time in STANDARD local wall time, or None. Southern zones return the gap instead."""
    if rule == "us":                     # 2nd Sun Mar 2:00 -> 1st Sun Nov 2:00 daylight (= 1:00 standard)
        return _nth_sunday(y, 3, 2).replace(hour=2), _nth_sunday(y, 11, 1).replace(hour=1)
    if rule == "au":                     # daylight OFF from 1st Sun Apr 3:00 daylight (2:00 std) to 1st Sun Oct 2:00
        return _nth_sunday(y, 4, 1).replace(hour=2), _nth_sunday(y, 10, 1).replace(hour=2)
    if rule == "nz":                     # daylight OFF from 1st Sun Apr 2:00 std to last Sun Sep 2:00
        return _nth_sunday(y, 4, 1).replace(hour=2), _nth_sunday(y, 9, -1).replace(hour=2)
    return None


class Zone(tzinfo):
    """A fixed standard offset + one daylight-saving rule (us / eu / au / nz / None)."""

    def __init__(self, hours, rule=None, name=""):
        self.std, self.rule, self.name = timedelta(hours=hours), rule, name

    def __repr__(self):
        return f"Zone({self.name})"

    def _dst_std(self, w):
        """Is daylight time on, given the STANDARD-time wall clock w (naive)?"""
        if not self.rule:
            return False
        if self.rule == "eu":            # 01:00 UTC on the last Sundays of March and October
            u = w - self.std
            return _nth_sunday(w.year, 3, -1).replace(hour=1) <= u < _nth_sunday(w.year, 10, -1).replace(hour=1)
        a, b = _dst_window(self.rule, w.year)
        return a <= w < b if self.rule == "us" else not (a <= w < b)

    def utcoffset(self, dt):
        return self.std + self.dst(dt)

    def dst(self, dt):
        if dt is None or not self.rule:
            return timedelta(0)
        # dt is a wall-clock time; read as daylight time its standard clock is an hour earlier
        return timedelta(hours=1) if self._dst_std(dt.replace(tzinfo=None) - timedelta(hours=1)) else timedelta(0)

    def tzname(self, dt):
        return self.name

    def fromutc(self, dt):
        w = dt.replace(tzinfo=None) + self.std
        if self._dst_std(w):
            w += timedelta(hours=1)
        return w.replace(tzinfo=self)


_Z = [  # (names, comma-separated; standard hours; DST rule; label)
    ("est, edt, et, eastern, new york, nyc, boston, toronto, miami, atlanta", -5, "us", "New York"),
    ("cst, cdt, ct, central, chicago, dallas, houston, austin", -6, "us", "Chicago"),
    ("mst, mdt, mt, mountain, denver", -7, "us", "Denver"),
    ("arizona, phoenix", -7, None, "Phoenix"),
    ("pst, pdt, pt, pacific, los angeles, san francisco, seattle, vancouver, bay area", -8, "us", "Los Angeles"),
    ("akst, alaska, anchorage", -9, "us", "Alaska"),
    ("hst, hawaii, honolulu", -10, None, "Hawaii"),
    ("gmt, utc", 0, None, "UTC"),
    ("bst, london, uk, britain, england, edinburgh, dublin, ireland, lisbon", 0, "eu", "London"),
    ("cet, cest, paris, berlin, madrid, rome, amsterdam, brussels, vienna, zurich, geneva, stockholm, oslo, "
     "copenhagen, prague, warsaw, munich, milan, barcelona", 1, "eu", "Paris"),
    ("eet, eest, athens, helsinki, kyiv, kiev, bucharest, sofia", 2, "eu", "Athens"),
    ("msk, moscow, istanbul", 3, None, "Moscow"),
    ("dubai, abu dhabi, uae", 4, None, "Dubai"),
    ("pkt, karachi, pakistan", 5, None, "Karachi"),
    ("ist, india, delhi, new delhi, mumbai, bangalore, bengaluru, kolkata, chennai, hyderabad, pune", 5.5, None, "India"),
    ("dhaka, bangladesh", 6, None, "Dhaka"),
    ("bangkok, jakarta, hanoi, vietnam", 7, None, "Bangkok"),
    ("sgt, singapore, hkt, hong kong, beijing, shanghai, china, manila, taipei, perth, awst, kuala lumpur", 8, None,
     "Singapore"),
    ("jst, tokyo, japan, kst, seoul, korea", 9, None, "Tokyo"),
    ("acst, acdt, adelaide", 9.5, "au", "Adelaide"),
    ("brisbane, queensland", 10, None, "Brisbane"),
    ("aest, aedt, sydney, melbourne, canberra", 10, "au", "Sydney"),
    ("nzst, nzdt, auckland, wellington, new zealand", 12, "nz", "Auckland"),
    ("brt, sao paulo, brazil, rio, buenos aires, argentina", -3, None, "Sao Paulo"),
    ("mexico city", -6, None, "Mexico City"),
]
_ZONES = {}
for _names, _h, _r, _lab in _Z:
    _zone = Zone(_h, _r, _lab)
    for _n in [_lab.lower()] + [x.strip() for x in _names.split(",")]:
        _ZONES.setdefault(_n, _zone)
_NAMES = sorted(_ZONES, key=len, reverse=True)
_OFFSET = re.compile(r"\b(?:gmt|utc)\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?\b", re.I)
_TIME = r"(?:\b\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)|\b\d{1,2}:\d{2}\b|\bnoon\b|\bmidnight\b)"
_RX = {}


def _zone_rx():
    """The "time + zone" patterns, built the first time they're needed (keeps idle memory down)."""
    if not _RX:
        names = "|".join(re.escape(n) for n in _NAMES)
        # a zone right after a time ("3pm EST", "10am London time", "15:00 (CET)") or "London time" on its own
        _RX["near"] = re.compile(_TIME + r"\s*(?:\(|,|-)?\s*(?:in\s+|at\s+)?(" + names + r")\b", re.I)
        _RX["time"] = re.compile(r"\b(" + "|".join(re.escape(n) for n in _NAMES if len(n) > 3) + r")\s+time\b", re.I)
        longs = "|".join(re.escape(n) for n in _NAMES if len(n) > 3)
        shorts = "|".join(re.escape(n.upper()) for n in _NAMES if len(n) <= 4 and n.isalpha())
        # a bare hour + zone ("11 and 1 Central", "2 to 4 Eastern", "1-3 ET"), "UK time", "I'm in London"
        _RX["bare"] = re.compile(r"\b\d{1,2}(?::\d{2})?\s*\)?\s+(?:(?i:(" + longs + r"))|(" + shorts + r"))\b")
        _RX["abbr_time"] = re.compile(r"\b(" + shorts + r")\s+time\b")
        _RX["based"] = re.compile(r"\b(?:i'?m|i am|based|located|living|live)\s+(?:in|on|out of)\s+(?:the\s+)?("
                                  + longs + r")\b", re.I)
    return _RX


def zone(name):
    """"EST", "ET", "London", "GMT+1", "IST"... -> a DST-aware tzinfo, or None."""
    if not name:
        return None
    s = str(name).strip()
    m = _OFFSET.search(s)
    if m:
        mins = int(m.group(2)) * 60 + int(m.group(3) or 0)
        return timezone(timedelta(minutes=mins if m.group(1) == "+" else -mins), f"GMT{m.group(1)}{m.group(2)}")
    k = re.sub(r"[^a-z ]", " ", s.lower())
    k = re.sub(r"\s+(time|timezone|time zone|standard|daylight)\b.*$", "", k).strip()
    return _ZONES.get(k) or _ZONES.get(k.split(" ")[0] if k.count(" ") else "")


def zone_in(text):
    """The time zone written next to a time in some text ("3pm EST", "10am London", "4pm GMT+1"), or None."""
    t = str(text or "")
    m = _OFFSET.search(t)
    if m and re.search(_TIME, t[max(0, m.start() - 25):m.start()], re.I):
        return zone(m.group(0))
    rx = _zone_rx()
    m = rx["near"].search(t) or rx["time"].search(t)
    if not m:
        for k in ("bare", "abbr_time", "based"):
            m2 = rx[k].search(t)
            if m2:
                return zone(next(g for g in m2.groups() if g))
        return None
    word = m.group(1)
    if len(word) <= 3 and not word.isupper():               # "et", "pt", "uk" in lowercase prose: too risky
        return None
    return zone(word)


class LocalZone(tzinfo):
    """This PC's zone with Windows' own daylight-saving rules, for ANY date (config.now().tzinfo is a fixed offset,
    which is an hour off for dates on the other side of a DST change)."""

    def _off(self, dt):
        w = dt.replace(tzinfo=None)
        t = time.mktime((w.year, w.month, w.day, w.hour, w.minute, w.second, w.weekday(), 0, -1))
        return timedelta(seconds=time.localtime(t).tm_gmtoff)

    def utcoffset(self, dt):
        return self._off(dt) if dt is not None else timedelta(seconds=time.localtime().tm_gmtoff)

    def dst(self, dt):
        if dt is None:
            return timedelta(0)
        w = dt.replace(tzinfo=None)
        t = time.mktime((w.year, w.month, w.day, w.hour, w.minute, w.second, w.weekday(), 0, -1))
        return timedelta(hours=1) if time.localtime(t).tm_isdst > 0 else timedelta(0)

    def tzname(self, dt):
        return "local"

    def fromutc(self, dt):
        lt = time.localtime((dt.replace(tzinfo=timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)).total_seconds())
        return datetime(*lt[:6], dt.microsecond, tzinfo=self)

    def __repr__(self):
        return "LocalZone()"


LOCAL = LocalZone()


def home_tz():
    """The user's own zone: Settings "my_tz" (e.g. "London", "EST") if set, else this PC's zone. DST-correct."""
    try:
        from . import config
        mine = (config.settings() or {}).get("my_tz")
    except Exception:
        mine = None
    return (zone(mine) if mine else None) or LOCAL


def to_home(dt):
    """An aware datetime -> the user's zone (DST-correct for that date)."""
    return dt.astimezone(home_tz())


def zone_label(z, dt=None):
    return getattr(z, "name", "") or (z.tzname(dt) if z else "")


def both_times(home_dt, other_zone):
    """"8:00 PM (3:00 PM New York)" when the other zone's clock differs from the user's, else just "8:00 PM"."""
    f = lambda d: d.strftime("%I:%M %p").lstrip("0")
    if not other_zone:
        return f(home_dt)
    there = home_dt.astimezone(other_zone)
    if there.replace(tzinfo=None) == home_dt.replace(tzinfo=None):
        return f(home_dt)
    day = "" if there.date() == home_dt.date() else there.strftime(" %a")
    return f"{f(home_dt)} ({f(there)}{day} {zone_label(other_zone, there)})"


def local_from(date_s, time_s, zone_text=""):
    """("2026-03-10", "15:00", "EST") -> (aware datetime in the user's zone, the other zone or None, all_day)."""
    try:
        d = datetime.strptime(str(date_s), "%Y-%m-%d")
    except (ValueError, TypeError):
        return None, None, False
    if not time_s:
        return d.replace(tzinfo=home_tz()), None, True
    try:
        h, m = map(int, str(time_s).split(":")[:2])
    except ValueError:
        return d.replace(tzinfo=home_tz()), None, True
    z = zone_text if isinstance(zone_text, tzinfo) else (zone(zone_text) if zone_text else None)
    if z:
        start = to_home(d.replace(hour=h, minute=m, tzinfo=z))
        return start, z, False
    return d.replace(hour=h, minute=m, tzinfo=home_tz()), None, False


def parse_tz(text):
    """"EST", "ET", "London", "GMT+1", "IST"... -> tzinfo or None (the CONTRACTS.md name for zone())."""
    return zone(text)
