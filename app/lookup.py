"""Questions about the user's own data ("what's on my calendar", "what are my grades"): the app does the lookup itself,
before Qwen4 writes anything, then checks the answer against what came back. Plain code: no Qwen4 call, nothing in the
background. Read-only: it never prepares a change."""
import re

# Anything that could be a request to change something is left to Qwen4 and the Approve cards.
_CHANGE = re.compile(r"\b(add|create|make|book|put|move|cancel|delete|remove|draft|write|reply|respond|send|archive|trash|mark|remind|"
                     r"change|reschedule|block|set|invite|email (him|her|them|my)|schedule (a|an|the|my|it|this|that|some|time|lunch|"
                     r"coffee|dinner|call|meeting))\b", re.I)
_MINE = re.compile(r"\b(my\w*|i|i'?m|me|today|tonight|tomorrow|tmrw?|this|next|any|anything|new|unread|inbox|"
                   r"(mon|tues|wednes|thurs|fri|satur|sun)day)\b", re.I)
_GRADES = re.compile(r"(\b|my)(grades?|gpa)\b|\bhow am i doing in\b", re.I)
_DUE = re.compile(r"\bdue\b|(\b|my)(assignments?|homework|hw)\b|\bdeadlines?\b", re.I)
_CAL = re.compile(r"(\b|my)(cal[ea]nd[aeo]rs?|calender|schedule|events?|meetings?|appointments?)\b|\bam i (free|busy)\b|\bdo i have (anything|plans|"
                  r"something)\b|\bwhat do i have\b|\bwhat'?s on (today|tonight|tomorrow|this|next|for|my)\b", re.I)
_MAIL = re.compile(r"(\b|my)(e-?mails?|gmail|inbox)\b|\bunread\b", re.I)
_DAY = r"(today|tonight|tomorrow|tmrw?|this week(end)?|next week|(on |next |this )?(mon|tues|wednes|thurs|fri|satur|sun)day)"
_WHAT_ABOUT = re.compile(r"^\s*(and |so |ok(ay)? )*((what|how) about )?" + _DAY + r"\s*\?*\s*$", re.I)
_FAR = re.compile(r"\b(yesterday|last|ago|past|month|year|semester|\d{1,2}/\d{1,2}|"
                  r"(jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*|may \d)\b", re.I)
_SPECIFIC = re.compile(r"\b(from|about|regarding|with|find|search|say|says|said|read|open|summar\w+)\b", re.I)


def topics(text):
    """Which of the user's data a question is about: some of canvas, calendar, gmail ([] = not such a question)."""
    t = (text or "").replace("\u2019", "'")
    if len(t.split()) > 25 or _CHANGE.search(t):
        return []
    if _WHAT_ABOUT.match(t) and len(t.split()) <= 6:
        return ["calendar"]
    if not _MINE.search(t):
        return []
    out = []
    if _GRADES.search(t) or _DUE.search(t):
        out.append("canvas")
    if _CAL.search(t):
        out.append("calendar")
    if _MAIL.search(t):
        out.append("gmail")
    return out


def plan(text, now):
    """The lookups the app can do by itself for this question: [(tool, arguments)]. Unusual ones (an old date, one sender)
    are left to Qwen4, which must then call the tool."""
    from datetime import timedelta
    t, want, out = (text or "").replace("\u2019", "'"), topics(text), []
    if "canvas" in want:
        if _GRADES.search(t):
            out.append(("canvas", {"action": "grades"}))
        if _DUE.search(t) and not _FAR.search(t):
            out.append(("canvas", {"action": "upcoming", "days": 14}))
    if "calendar" in want and not _FAR.search(t):
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        out.append(("calendar", {"action": "list", "start": day.strftime("%Y-%m-%dT00:00"),
                                 "end": (day + timedelta(days=15)).strftime("%Y-%m-%dT00:00")}))
    if "gmail" in want and not _FAR.search(t) and not _SPECIFIC.search(t):
        out.append(("gmail", {"action": "search", "query": "in:inbox is:unread" if re.search(r"\b(unread|new)\b", t, re.I) else "in:inbox"}))
    return out


# ---------------------------------------------------------------- is the answer really in the results?
_PCT = re.compile(r"(\d+(?:\.\d+)?)\s?(?:%|percent)")
_TIME = re.compile(r"\b(\d{1,2})(?::(\d\d))?\s?([ap])\.?m\b", re.I)
_LETTER = re.compile(r"[:(\u2013\u2014-]\s*([A-DF][+-]?)(?=\s*[,);.\n]|$)", re.M)
_PLAIN = set("""about after all also and any anything are assignment assignments available before busy calendar canvas check class
classes clear course courses current currently date days deadline due during each email emails event events evening everything
first free from full gmail grade graded grades have here inbox last later list listed message messages more morning next none
nothing only open other posted read rest schedule scheduled score showing some starts still that there these they this through
today tomorrow tonight total unread until upcoming week weekend when with without your afternoon night noon going now yet
monday tuesday wednesday thursday friday saturday sunday january february march april june july august september october
november december want would could should like""".split())


def unsupported(reply, found, asked=""):
    """Parts of the answer that aren't in the lookup results: percentages, letter grades, clock times, and list lines that
    have no word in common with them. found = everything the tools returned, as text."""
    bad, low = [], found.lower()
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", found)]
    known = nums + [100 * a / b for a, b in zip(nums, nums[1:]) if b]       # "score": 18, "out_of": 20 -> 90%
    for m in _PCT.finditer(reply):
        if not any(abs(float(m[1]) - n) <= 0.6 for n in known):
            bad.append(m[0])
    if '"grades"' in found:
        bad += [m[1] for m in _LETTER.finditer(reply) if f'"{m[1]}"' not in found]
    if not re.search(r"\b(free|busy|available|time)\b", asked, re.I):       # "free until 3 PM" is worked out, not quoted
        times = {(int(h), n or "00", a.lower()) for h, n, a in _TIME.findall(found + " " + asked)}
        bad += [m[0] for m in _TIME.finditer(reply) if (int(m[1]), m[2] or "00", m[3].lower()) not in times]
    for line in reply.splitlines():
        if re.match(r"\s*([-*\u2022]|\d+[.)])\s+", line):
            words = [w for w in re.findall(r"[^\W\d_]{4,}", line.lower()) if w not in _PLAIN]
            if words and not any(w[:6] in low for w in words):
                bad.append(line.strip(" -*\u2022")[:80])
    return list(dict.fromkeys(bad))[:8]
