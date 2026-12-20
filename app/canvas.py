"""Canvas (read-only): what's due, announcements, grades, syllabus summaries, and alerts for Telegram.
The Canvas address + token live in the encrypted vault. Nothing here ever changes anything in Canvas (GET requests only)."""
import html
import io
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from . import config, db, prompts, vault


class CanvasError(Exception):
    pass


def _cfg():
    return vault.get("canvas") or {}


def configured():
    c = _cfg()
    return bool(c.get("base") and c.get("token"))


# ---------------------------------------------------------------- connection (the Canvas button in the window)
# The last check's result. Checked once at start, after a new key is saved, and on "Check now"; never on every poll.
STATUS = {"ok": None, "detail": "", "courses": 0, "checked": None}
_checking = threading.Lock()


def _normal_base(base):
    """'school.instructure.com/courses/1' -> 'https://school.instructure.com'. Only https Canvas addresses."""
    b = (base or "").strip()
    if not re.match(r"^https?://", b, re.I):
        b = "https://" + b
    u = urllib.parse.urlparse(b)
    host = (u.hostname or "").lower()
    if u.scheme.lower() != "https" or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host):
        raise ValueError("That doesn't look like a Canvas address, e.g. https://school.instructure.com")
    return "https://" + host + (f":{u.port}" if u.port else "")


def _probe(base, token):
    """Reads your Canvas profile and active courses with this address + token. Returns (name, course count)."""
    def one(path):
        req = urllib.request.Request(f"{base}/api/v1/{path}", headers={"Authorization": f"Bearer {token}",
                                                                       "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            raise CanvasError("Canvas refused the token (wrong, expired or deleted)" if e.code in (401, 403)
                              else f"Canvas answered with error {e.code}") from None
        except (urllib.error.URLError, OSError) as e:
            raise CanvasError(f"Couldn't reach {base} ({getattr(e, 'reason', e)})") from None
    me = one("users/self/profile")
    if not isinstance(me, dict) or not me.get("id"):
        raise CanvasError("That address answered, but not like Canvas")
    courses = one("courses?enrollment_state=active&per_page=100")
    return me.get("short_name") or me.get("name") or "", len(courses) if isinstance(courses, list) else 0


def check():
    """Tests the saved key (read-only) and stores the result in STATUS."""
    with _checking:
        c = _cfg()
        if not configured():
            STATUS.update(ok=None, detail="Not connected", courses=0)
        else:
            try:
                _name, n = _probe(c["base"], c["token"])
                STATUS.update(ok=True, detail=f"Connected · {n} active course{'s' if n != 1 else ''}", courses=n)
            except CanvasError as e:
                STATUS.update(ok=False, detail=str(e), courses=0)
        STATUS["checked"] = config.now().strftime("%Y-%m-%d %H:%M")
    return status()


def status():
    if STATUS["checked"] is None and not _checking.locked():
        threading.Thread(target=check, daemon=True).start()
    c = _cfg()
    return {"connected": configured(), "base": c.get("base", ""), **STATUS}


def connect(base, token):
    """Saves a new Canvas address and/or token, but only after Canvas accepts it. An empty token keeps the saved one."""
    base = _normal_base(base)
    token = (token or "").strip() or _cfg().get("token", "")
    if not token:
        raise ValueError("Paste your Canvas access token")
    _probe(base, token)                                  # raises CanvasError if Canvas says no: nothing is saved
    vault.put("canvas", {"base": base, "token": token})
    config.log("canvas: saved a new connection for", base)
    return check()


def disconnect():
    vault.put("canvas", None)
    STATUS.update(ok=None, detail="Not connected", courses=0, checked=config.now().strftime("%Y-%m-%d %H:%M"))
    config.log("canvas: disconnected")
    return status()


def get(path, params=None, all_pages=True):
    c = _cfg()
    if not configured():
        raise CanvasError("Canvas isn't connected")
    url = f"{c['base']}/api/v1/{path.lstrip('/')}" + ("?" + urllib.parse.urlencode(params or {}, doseq=True) if params else "")
    out, pages = [], 0
    while url and pages < 10:
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {c['token']}", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data, link = json.loads(r.read() or b"null"), r.headers.get("Link", "")
        except urllib.error.HTTPError as e:
            raise CanvasError("Canvas refused the token (it may have expired)" if e.code in (401, 403)
                              else f"Canvas error {e.code}") from None
        if not isinstance(data, list):
            return data
        out.extend(data)
        pages += 1
        m = re.search(r'<([^>]+)>;\s*rel="next"', link or "")
        url = m.group(1) if (m and all_pages) else None
    return out


def strip_html(s):
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s or "")
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", s)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    s = re.sub(r"[ \t]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def fmt(iso):
    if not iso:
        return "no due date"
    d = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(config.now().tzinfo)
    return d.strftime("%a %b %d, %I:%M %p").replace(" 0", " ")


_courses = {"t": 0, "data": []}


def courses():
    if time.time() - _courses["t"] < 3600 and _courses["data"]:
        return _courses["data"]
    cs = [c for c in get("courses", {"enrollment_state": "active", "include[]": ["total_scores", "term"], "per_page": 100})
          if isinstance(c, dict) and c.get("name")]
    _courses.update(t=time.time(), data=cs)
    return cs


def find_course(name):
    cs, n = courses(), (name or "").lower().strip()
    if not n:
        return None
    for c in cs:
        if n in (c["name"].lower(), (c.get("course_code") or "").lower()):
            return c
    for c in cs:
        if n in c["name"].lower() or n in (c.get("course_code") or "").lower():
            return c
    words = set(re.findall(r"\w+", n))
    scored = [(len(words & set(re.findall(r"\w+", (c["name"] + " " + (c.get("course_code") or "")).lower()))), c) for c in cs]
    scored = [s for s in scored if s[0]]
    return max(scored, key=lambda s: s[0])[1] if scored else None


def upcoming(days=7):
    now = datetime.now(timezone.utc)
    items = []
    for p in get("planner/items", {"start_date": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                    "end_date": (now + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"), "per_page": 100}):
        pl, ptype = p.get("plannable") or {}, p.get("plannable_type", "")
        if ptype in ("announcement", "calendar_event", "planner_note"):
            continue
        due = pl.get("due_at") or pl.get("todo_date") or p.get("plannable_date")
        sub = p.get("submissions") or {}
        items.append({"id": f"{ptype}-{p.get('plannable_id')}", "title": pl.get("title") or pl.get("name"),
                      "course": p.get("context_name", ""), "type": ptype, "due_iso": due, "due": fmt(due),
                      "submitted": bool(sub.get("submitted")) if isinstance(sub, dict) else False,
                      "points": pl.get("points_possible")})
    items.sort(key=lambda i: i.get("due_iso") or "9999")
    return items


def announcements(days=14):
    cs = courses()
    if not cs:
        return []
    start = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    names = {f"course_{c['id']}": c["name"] for c in cs}
    return [{"id": a.get("id"), "course": names.get(a.get("context_code"), ""), "title": a.get("title"),
             "posted": fmt(a.get("posted_at")), "message": strip_html(a.get("message", ""))[:1200]}
            for a in get("announcements", {"context_codes[]": list(names), "start_date": start, "per_page": 50})]


def grades(recent=True):
    out = []
    for c in courses():
        enr = next((e for e in c.get("enrollments", []) if e.get("type") == "student"), None)
        if not enr:
            continue
        row = {"course": c["name"], "current_score": enr.get("computed_current_score"),
               "current_grade": enr.get("computed_current_grade")}
        if recent:
            try:
                subs = get(f"courses/{c['id']}/students/submissions", {"student_ids[]": "self", "workflow_state": "graded",
                                                                        "include[]": "assignment", "per_page": 100})
                subs = sorted([s for s in subs if s.get("graded_at")], key=lambda s: s["graded_at"], reverse=True)
                row["recent"] = [{"assignment": (s.get("assignment") or {}).get("name"), "score": s.get("score"),
                                  "out_of": (s.get("assignment") or {}).get("points_possible"), "grade": s.get("grade"),
                                  "graded": fmt(s.get("graded_at")), "key": f"grade-{s.get('id')}-{s.get('graded_at')}"}
                                 for s in subs[:5]]
            except CanvasError:
                row["recent"], row["recent_note"] = [], "Canvas couldn't load the recent scores just now"
        out.append(row)
    return out


def pdf_text(raw, max_pages=40):
    from pypdf import PdfReader
    return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(raw)).pages[:max_pages])


def syllabus_text(course):
    info = get(f"courses/{course['id']}", {"include[]": "syllabus_body"})
    body_html = info.get("syllabus_body") or ""
    body = strip_html(body_html)
    ids = re.findall(r"/files/(\d+)", body_html)
    try:
        ids += [str(f["id"]) for f in get(f"courses/{course['id']}/files", {"search_term": "syllabus", "per_page": 20},
                                          all_pages=False) if isinstance(f, dict)]
    except CanvasError:
        pass
    parts = []
    for fid in list(dict.fromkeys(ids))[:3]:
        try:
            f = get(f"files/{fid}")
            if "pdf" in (f.get("content-type") or f.get("mime_class") or "").lower() and f.get("url"):
                # Canvas file links carry their own verifier: don't send the token (it may redirect to a file host)
                with urllib.request.urlopen(urllib.request.Request(f["url"], headers={"User-Agent": "Secretary"}),
                                            timeout=60) as r:
                    t = pdf_text(r.read(25 * 1024 * 1024), 30)
                if t.strip():
                    parts.append(f"[File: {f.get('display_name')}]\n{t}")
        except Exception as e:
            config.log("syllabus file failed:", type(e).__name__)
    return (body + "\n\n" + "\n\n".join(parts)).strip()


def syllabus(course, refresh=False):
    from . import llm
    cache = db.kv_get("syllabus_cache", {})
    key = str(course["id"])
    if key in cache and not refresh:
        return {"course": course["name"], "summary": cache[key]["summary"], "summarised_on": cache[key]["date"]}
    text = syllabus_text(course)
    if len(text) < 80:
        return {"course": course["name"], "summary": None,
                "note": "No readable syllabus on Canvas (it may be a scanned PDF, a Word file, or on another site)."}
    prompt = (prompts.fill("syllabus", course=course['name'],
        syllabus=text[:30000]))
    r = llm.chat([{"role": "user", "content": prompt}], level="off", max_tokens=1200, temperature=0.2, purpose="quick")
    cache[key] = {"summary": r["content"], "date": config.now().strftime("%Y-%m-%d")}
    db.kv_set("syllabus_cache", cache)
    return {"course": course["name"], "summary": r["content"]}


def action(a):
    """The chat tool."""
    act = (a.get("action") or "upcoming").lower()
    if not configured():
        return {"error": "Canvas isn't connected."}
    try:
        if act == "courses":
            return {"courses": [{"name": c["name"], "code": c.get("course_code")} for c in courses()]}
        if act == "upcoming":
            items = upcoming(min(max(int(a.get("days") or 7), 1), 60))
            if a.get("course"):
                cn = a["course"].lower()
                items = [i for i in items if cn in (i["course"] or "").lower() or cn in (i["title"] or "").lower()]
            return {"items": [{k: v for k, v in i.items() if k not in ("id", "due_iso")} for i in items],
                    "note": None if items else "nothing due in that window"}
        if act == "announcements":
            res = announcements(int(a.get("days") or 14))
            if a.get("course"):
                res = [x for x in res if a["course"].lower() in x["course"].lower()]
            return {"announcements": res}
        if act == "grades":
            if time.time() - _courses["t"] > 300:
                _courses["t"] = 0                  # asked for grades: not an hour-old copy
            res = grades()
            if a.get("course"):
                c = find_course(a["course"])
                res = [g for g in res if c and g["course"] == c["name"]]
            for g in res:
                for r in g.get("recent", []):
                    r.pop("key", None)
                if g.get("current_score") is None and not g.get("current_grade"):
                    g["note"] = "no overall grade on Canvas (not graded yet, or the teacher hides it)"
            return {"grades": res} if res else {"grades": [], "note": "Canvas shows no grades for that."}
        if act == "syllabus":
            c = find_course(a.get("course", ""))
            if not c:
                return {"error": "course not found", "courses": [x["name"] for x in courses()]}
            return syllabus(c, refresh=bool(a.get("refresh")))
        return {"error": f"unknown action {act}"}
    except CanvasError as e:
        return {"error": str(e)}


# ---------------------------------------------------------------- alerts (scheduler, every 30 min)
def _new(keys):
    seen = db.kv_get("canvas_seen", {})
    fresh = [k for k in keys if k not in seen]
    if fresh:
        cutoff = time.time() - 120 * 86400
        seen = {k: t for k, t in seen.items() if t > cutoff}
        for k in fresh:
            seen[k] = time.time()
        db.kv_set("canvas_seen", seen)
    return fresh


def seed():
    """First run: everything already on Canvas counts as seen, so you aren't flooded."""
    if db.kv_get("canvas_seeded"):
        return
    keys = [f"ann-{x['id']}" for x in announcements(30)]
    for g in grades():
        keys += [r["key"] for r in g.get("recent", [])]
    _new(keys)
    db.kv_set("canvas_seeded", True)
    config.log(f"canvas: marked {len(keys)} existing announcements/grades as seen")


def alerts():
    """Messages worth a ping: due in 24 h / 3 h (unsubmitted), new announcements, new grades."""
    if not configured():
        return []
    seed()
    msgs, now = [], datetime.now(timezone.utc)
    for it in upcoming(2):
        if it.get("submitted") or not it.get("due_iso"):
            continue
        left = (datetime.fromisoformat(it["due_iso"].replace("Z", "+00:00")) - now).total_seconds() / 3600
        for hours in (3, 24):
            if 0 < left <= hours:
                from . import pings
                # "about a day" is skipped if the briefing or radar mentioned it in the last 4 hours;
                # "under 3 hours" always comes (it's the last warning).
                if _new([f"due-{hours}-{it['id']}-{it['due_iso']}"]) and (hours == 3 or pings.should_ping(it["title"], "deadline")):
                    pings.told(it["title"])
                    msgs.append(f"ðŸ“š Due in {'under 3 hours' if hours == 3 else 'about a day'}: {it['title']} "
                                f"({it['course']}), {it['due']}")
                break
    for x in announcements(3):
        if _new([f"ann-{x['id']}"]):
            msgs.append(f"ðŸ“¢ New announcement in {x['course']}: {x['title']}\n{x['message'][:500]}")
    for g in grades():
        for r in g.get("recent", []):
            if _new([r["key"]]):
                score = f"{r['score']}/{r['out_of']}" if r.get("score") is not None else r.get("grade")
                msgs.append(f"ðŸ“ New grade in {g['course']}: {r['assignment']}: {score}"
                            + (f" (class now {g['current_score']}%)" if g.get("current_score") is not None else ""))
    return msgs
