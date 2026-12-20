"""Google Calendar + Gmail through Google's REST APIs (standard library only).

Sign-in: reuses the user's own Google OAuth client (copied once from the old Secretary into the encrypted vault). Google
only accepts the return address that client was set up with, http://localhost:5679/rest/oauth2-credential/callback,
so during sign-in a tiny listener runs on that port and stops right after.
"""
import base64
import hashlib
import html
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import getaddresses, parseaddr
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import config, vault

OLD_CREDENTIALS = os.path.join(os.path.dirname(config.ROOT), "LocalSecretary", "credentials", "credentials.json")
REDIRECT_PORT = 5679
REDIRECT_PATH = "/rest/oauth2-credential/callback"
REDIRECT = f"http://localhost:{REDIRECT_PORT}{REDIRECT_PATH}"
SCOPES = ["https://www.googleapis.com/auth/calendar", "https://www.googleapis.com/auth/gmail.modify"]
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
CAL = "https://www.googleapis.com/calendar/v3"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"

SIGNIN = {"state": None, "status": "idle", "detail": ""}     # idle | waiting | done | error
_token = {"value": None, "expires": 0}
_tlock = threading.Lock()


class NotConnected(Exception):
    pass


# ---------------------------------------------------------------- the OAuth client (id + secret)
def client():
    """The Google key. First use: copied from the old Secretary's credentials file into the encrypted vault."""
    c = vault.get("google_client")
    if c:
        return c
    try:
        with open(OLD_CREDENTIALS, encoding="utf-8") as f:
            entries = json.load(f)
    except (OSError, ValueError):
        return None
    for e in entries:
        if e.get("type") in ("gmailOAuth2", "googleCalendarOAuth2Api"):
            d = e.get("data") or {}
            if d.get("clientId") and d.get("clientSecret"):
                c = {"id": d["clientId"], "secret": d["clientSecret"]}
                vault.put("google_client", c)
                config.log("google: copied the OAuth client into the encrypted vault")
                return c
    return None


def status():
    g = vault.load()
    return {"connected": bool(g.get("google_refresh")), "email": g.get("google_email", ""),
            "has_client": bool(g.get("google_client")) or os.path.exists(OLD_CREDENTIALS),
            "signin": SIGNIN["status"], "detail": SIGNIN["detail"]}


# ---------------------------------------------------------------- sign-in
def start_signin():
    """Returns the Google sign-in address and starts the one-time listener on localhost:5679."""
    c = client()
    if not c:
        raise NotConnected("No Google key found")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    SIGNIN.update(state=state, status="waiting", detail="Finish signing in in your browser")
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": c["id"], "redirect_uri": REDIRECT, "response_type": "code", "scope": " ".join(SCOPES),
        "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path != REDIRECT_PATH:
                self.send_response(404)
                self.end_headers()
                return
            p = urllib.parse.parse_qs(u.query)
            ok, msg = False, ""
            if (p.get("state") or [""])[0] != SIGNIN["state"]:
                msg = "This sign-in link is stale. Press Connect Google in the Secretary again."
            elif p.get("error"):
                msg = "Google sign-in was cancelled."
            else:
                try:
                    _finish_signin(p["code"][0], verifier)
                    ok, msg = True, f"Google connected ({vault.get('google_email', '')}). You can close this tab."
                except Exception as e:
                    msg = f"Sign-in failed: {e}"
            SIGNIN.update(status="done" if ok else "error", detail="" if ok else msg, state=None)
            page = ("<!doctype html><meta charset=utf-8><title>Secretary</title><body style='background:#000;color:#eee;"
                    "font:15px Segoe UI,sans-serif;display:grid;place-items:center;height:90vh'><div style='text-align:center'>"
                    "<div style='font:600 13px Consolas,monospace;letter-spacing:.45em'>SECRETARY</div><p>"
                    + html.escape(msg) + "</p></div>").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            threading.Thread(target=self.server.shutdown, daemon=True).start()

    try:
        srv = HTTPServer(("127.0.0.1", REDIRECT_PORT), Callback)
    except OSError:
        SIGNIN.update(status="error", detail=f"Port {REDIRECT_PORT} is in use (is the old n8n still running?)")
        raise
    def serve():
        deadline = time.time() + 600
        with srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            while time.time() < deadline and SIGNIN["status"] == "waiting":
                time.sleep(0.5)
            srv.shutdown()
        if SIGNIN["status"] == "waiting":
            SIGNIN.update(status="error", detail="Sign-in timed out. Press Connect Google again.", state=None)

    threading.Thread(target=serve, daemon=True).start()
    return url


def _post_form(url, data):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read())
        except ValueError:
            err = {}
        raise RuntimeError(err.get("error_description") or err.get("error") or f"HTTP {e.code}") from None


def _finish_signin(code, verifier):
    c = client()
    t = _post_form(TOKEN_URL, {"code": code, "client_id": c["id"], "client_secret": c["secret"], "redirect_uri": REDIRECT,
                               "grant_type": "authorization_code", "code_verifier": verifier})
    if not t.get("refresh_token"):
        raise RuntimeError("Google didn't give a lasting sign-in. Try again.")
    vault.put("google_refresh", t["refresh_token"])
    with _tlock:
        _token.update(value=t["access_token"], expires=time.time() + int(t.get("expires_in", 3600)) - 60)
    granted = set((t.get("scope") or "").split())
    missing = [s.rsplit("/", 1)[-1] for s in SCOPES if s not in granted]
    try:
        vault.put("google_email", api("GET", GMAIL + "/profile").get("emailAddress", ""))
    except Exception:
        pass
    config.log("google: connected" + (f" (not granted: {', '.join(missing)})" if missing else ""))
    if missing:
        raise RuntimeError("Some permissions weren't ticked (" + ", ".join(missing) + "). Connect again and allow all of them.")


def disconnect():
    tok = vault.get("google_refresh")
    vault.put("google_refresh", None)
    vault.put("google_email", None)
    with _tlock:
        _token.update(value=None, expires=0)
    if tok:
        try:
            _post_form("https://oauth2.googleapis.com/revoke", {"token": tok})
        except Exception:
            pass


def token():
    with _tlock:
        if _token["value"] and time.time() < _token["expires"]:
            return _token["value"]
        refresh, c = vault.get("google_refresh"), client()
        if not refresh or not c:
            raise NotConnected("Google isn't connected. Press Connect Google at the top of the window.")
        try:
            t = _post_form(TOKEN_URL, {"client_id": c["id"], "client_secret": c["secret"], "refresh_token": refresh,
                                       "grant_type": "refresh_token"})
        except RuntimeError as e:
            if "invalid_grant" in str(e) or "expired" in str(e).lower() or "revoked" in str(e).lower():
                vault.put("google_refresh", None)
                raise NotConnected("The Google sign-in expired. Press Connect Google at the top of the window.") from None
            raise
        _token.update(value=t["access_token"], expires=time.time() + int(t.get("expires_in", 3600)) - 60)
        return _token["value"]


# ---------------------------------------------------------------- HARD SAFETY LOCK
# Every request that changes anything in Google (anything but GET) is refused unless it runs inside approved(), and only
# tools.execute() enters approved(), right after the user pressed Approve (in the window or on Telegram) for that exact
# action. The model cannot reach approved(): its tools only read, or queue a request for the user to approve.
_guard = threading.local()


class Blocked(PermissionError):
    pass


class approved:
    """with google.approved(action_id): ...   (only used by tools.execute after the user's click)"""

    def __init__(self, action_id):
        self.aid = int(action_id)

    def __enter__(self):
        _guard.aid = self.aid
        return self

    def __exit__(self, *exc):
        _guard.aid = None
        return False


class only:
    """A narrow exception to the lock, for Email: with google.only("draft") may ONLY create a Gmail draft (never send);
    with google.only("archive") may ONLY remove the INBOX label (used right after the user pressed Approve on a tidy-up)."""

    def __init__(self, what):
        assert what in ("draft", "archive")
        self.what = what

    def __enter__(self):
        _guard.only = self.what
        return self

    def __exit__(self, *exc):
        _guard.only = None
        return False


def _narrow_ok(method, url, body):
    what, path = getattr(_guard, "only", None), url.split("?")[0]
    if method.upper() != "POST" or not what:
        return False
    if what == "draft":
        return path == GMAIL + "/drafts"
    if what == "archive":
        return (path.startswith(GMAIL + "/messages/") and path.endswith("/modify") and path.count("/") == GMAIL.count("/") + 3
                and body == {"addLabelIds": [], "removeLabelIds": ["INBOX"]})
    return False


def api(method, url, params=None, body=None):
    if method.upper() != "GET" and _narrow_ok(method, url, body):
        config.log("google: allowed", getattr(_guard, "only", ""), "(email feature)")
    elif method.upper() != "GET":
        aid = getattr(_guard, "aid", None)
        if not aid:
            config.log("BLOCKED a Google change without approval:", method, url.split("?")[0].rsplit("/", 2)[-2:])
            raise Blocked("Blocked: changes to Calendar or Gmail only happen after the user presses Approve.")
        config.log(f"google change for approved request #{aid}:", method, "/".join(url.split("?")[0].rsplit("/", 2)[-2:]))
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    for attempt in (1, 2, 3, 4):
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            if e.code == 401 and attempt == 1:
                with _tlock:
                    _token.update(value=None, expires=0)
                continue
            if method.upper() == "GET" and e.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep((0.5, 1.5, 3)[attempt - 1])   # a hiccup at Google: ask again. Reads only, a change never runs twice
                continue
            try:
                msg = json.loads(e.read()).get("error", {}).get("message", "")
            except (ValueError, AttributeError):
                msg = ""
            raise RuntimeError(f"Google said {e.code}: {msg or e.reason}") from None


# ---------------------------------------------------------------- calendar
_cals = {"at": 0, "list": []}
_event_cal = {}   # event id -> calendar id (so update/delete find the right calendar)


def calendars():
    if time.time() - _cals["at"] > 600:
        items = api("GET", CAL + "/users/me/calendarList").get("items", [])
        _cals["list"] = [{"id": c["id"], "name": c.get("summaryOverride") or c.get("summary", ""),
                          "primary": bool(c.get("primary")), "writable": c.get("accessRole") in ("owner", "writer")}
                         for c in items if c.get("selected") or c.get("primary")]
        _cals["at"] = time.time()
    return _cals["list"]


def _local(dt_str):
    d = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
    try:
        from . import tz                          # DST-correct for the event's own date (fixed offset was 1 h off)
        return d.astimezone(tz.home_tz())
    except Exception:
        return d.astimezone(config.now().tzinfo)


def _fmt(d):
    return d.strftime("%a %b %d, %I:%M %p").replace(" 0", " ")


def _day_word(first, last):
    """'today', 'tomorrow', 'in 5 days', '2 days ago': worked out here, so Qwen4 never has to."""
    t = config.now().date()
    n = (first - t).days
    if n <= 0 <= (last - t).days:
        return "today" if first == last else "going on now"
    if n > 0:
        return "tomorrow" if n == 1 else f"in {n} days"
    n = (t - last).days
    return "yesterday" if n == 1 else f"{n} days ago"


def _event_out(e, cal):
    s, en = e.get("start", {}), e.get("end", {})
    all_day = "date" in s
    if all_day:
        start = datetime.fromisoformat(s["date"]).strftime("%a %b %d")
        last = datetime.fromisoformat(en.get("date", s["date"])) - timedelta(days=1)
        day = _day_word(datetime.fromisoformat(s["date"]).date(), max(last, datetime.fromisoformat(s["date"])).date())
        end = last.strftime("%a %b %d") if en.get("date") and last.date() != datetime.fromisoformat(s["date"]).date() else ""
    else:
        day = _day_word(_local(s["dateTime"]).date(), _local(en.get("dateTime") or s["dateTime"]).date())
        start, end = _fmt(_local(s["dateTime"])), _local(en["dateTime"]).strftime("%I:%M %p").lstrip("0") if en.get("dateTime") else ""
    _event_cal[e["id"]] = cal["id"]
    out = {"id": e["id"], "title": e.get("summary", "(no title)"), "start": start, "end": end, "day": day, "all_day": all_day}
    if e.get("location"):
        out["location"] = e["location"]
    if not cal["primary"]:
        out["calendar"] = cal["name"]
    if e.get("description"):
        out["notes"] = re.sub(r"<[^>]+>", " ", e["description"])[:300]
    return out


def list_events(start, end, query=None, missed=None):
    """missed: a list that gets the names of calendars Google couldn't read."""
    found, failed = [], []
    for cal in calendars():
        p = {"timeMin": start.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true", "orderBy": "startTime",
             "maxResults": 100}
        if query:
            p["q"] = query
        try:
            items = api("GET", f"{CAL}/calendars/{urllib.parse.quote(cal['id'])}/events", p).get("items", [])
        except RuntimeError as e:
            config.log("calendar list failed for one calendar:", e)
            failed.append((cal.get("name") or "a calendar", e))
            continue
        for e in items:
            if e.get("status") != "cancelled":
                found.append((e.get("start", {}).get("dateTime") or e.get("start", {}).get("date"), _event_out(e, cal)))
    if failed and len(failed) == len(calendars()):
        raise failed[0][1]                         # nothing could be read: that isn't "no events"
    if missed is not None:
        missed += [n for n, _ in failed]
    found.sort(key=lambda x: _local(x[0]) if "T" in x[0] else datetime.fromisoformat(x[0]).replace(tzinfo=config.now().tzinfo))
    return [f for _, f in found]


def busy(start, end):
    """Read-only: timed events between start and end as (start_dt, end_dt, title), for finding free time.
    All-day events (holidays, birthdays) don't block time; they're returned separately as (date, title)."""
    timed, all_day = [], []
    for cal in calendars():
        p = {"timeMin": start.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true", "orderBy": "startTime",
             "maxResults": 250}
        try:
            items = api("GET", f"{CAL}/calendars/{urllib.parse.quote(cal['id'])}/events", p).get("items", [])
        except RuntimeError as e:
            config.log("calendar busy read failed for one calendar:", e)
            continue
        for e in items:
            if e.get("status") == "cancelled" or e.get("transparency") == "transparent":
                continue
            s, en = e.get("start", {}), e.get("end", {})
            if s.get("dateTime"):
                timed.append((_local(s["dateTime"]), _local(en.get("dateTime") or s["dateTime"]), e.get("summary", "")))
            elif s.get("date"):
                d0 = datetime.fromisoformat(s["date"])     # multi-day (a week of "Vacation"): every day, end excluded
                d1 = datetime.fromisoformat(en["date"]) if en.get("date") else d0 + timedelta(days=1)
                for i in range(max(1, min(60, (d1 - d0).days))):
                    all_day.append(((d0 + timedelta(days=i)).strftime("%Y-%m-%d"), e.get("summary", "")))
    timed.sort()
    return timed, all_day


def get_event(eid):
    cal_ids = [_event_cal[eid]] if eid in _event_cal else [c["id"] for c in calendars()]
    for cid in cal_ids:
        try:
            e = api("GET", f"{CAL}/calendars/{urllib.parse.quote(cid)}/events/{urllib.parse.quote(eid)}")
            return cid, e
        except RuntimeError:
            continue
    raise RuntimeError("event not found (list events first to get its id)")


def _time_body(start, end, all_day):
    if all_day:
        e = end or (start + timedelta(days=1))
        if e.date() <= start.date():
            e = start + timedelta(days=1)
        return {"date": start.date().isoformat()}, {"date": e.date().isoformat()}
    return {"dateTime": start.isoformat()}, {"dateTime": (end or start + timedelta(hours=1)).isoformat()}


def create_event(title, start, end=None, all_day=False, location="", description=""):
    s, e = _time_body(start, end, all_day)
    body = {"summary": title, "start": s, "end": e}
    if location:
        body["location"] = location
    if description:
        body["description"] = description
    ev = api("POST", f"{CAL}/calendars/primary/events", body=body)
    return _event_out(ev, {"id": "primary", "primary": True, "name": ""})


def update_event(eid, changes):
    cid, ev = get_event(eid)
    body = {}
    for k in ("summary", "location", "description"):
        if k in changes:
            body[k] = changes[k]
    if "start" in changes or "end" in changes:
        all_day = "date" in ev.get("start", {})
        old_s = (datetime.fromisoformat(ev["start"]["date"]).replace(tzinfo=config.now().tzinfo) if all_day
                 else _local(ev["start"]["dateTime"]))
        old_e = (datetime.fromisoformat(ev["end"]["date"]).replace(tzinfo=config.now().tzinfo) if all_day
                 else _local(ev["end"]["dateTime"]))
        start = changes.get("start") or old_s
        end = changes.get("end") or (start + (old_e - old_s))
        body["start"], body["end"] = _time_body(start, end, all_day)
    ev = api("PATCH", f"{CAL}/calendars/{urllib.parse.quote(cid)}/events/{urllib.parse.quote(eid)}", body=body)
    return _event_out(ev, next((c for c in calendars() if c["id"] == cid), {"id": cid, "primary": True, "name": ""}))


def delete_event(eid):
    cid, _ = get_event(eid)
    api("DELETE", f"{CAL}/calendars/{urllib.parse.quote(cid)}/events/{urllib.parse.quote(eid)}")
    return {"deleted": eid}


# ---------------------------------------------------------------- gmail
def _headers(msg):
    return {h["name"].lower(): h["value"] for h in (msg.get("payload") or {}).get("headers", [])}


def _short_from(v):
    name, addr = parseaddr(v or "")
    return f"{name} <{addr}>" if name else addr


def search_mail(query="", limit=10):
    query = query or "in:inbox"
    ids = api("GET", GMAIL + "/messages", {"q": query, "maxResults": max(1, min(int(limit or 10), 25))}).get("messages", [])
    out, failed = [], None
    for m in ids:
        try:
            full = api("GET", f"{GMAIL}/messages/{m['id']}", {"format": "metadata",
                                                                "metadataHeaders": ["From", "Subject", "Date"]})
        except RuntimeError as e:                  # one email Google can't open doesn't hide the rest
            if failed and not out:
                raise                              # nothing but errors: stop asking
            failed = e
            continue
        h = _headers(full)
        out.append({"id": m["id"], "from": _short_from(h.get("from")), "subject": h.get("subject", "(no subject)"),
                    "date": _fmt(datetime.fromtimestamp(int(full.get("internalDate", 0)) / 1000).astimezone()),
                    "unread": "UNREAD" in full.get("labelIds", []), "snippet": html.unescape(full.get("snippet", ""))})
    if failed and not out:
        raise failed
    if len(out) < len(ids):
        config.log(f"gmail: {len(ids) - len(out)} of {len(ids)} emails couldn't be opened")
    return out


def _b64(data):
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")


def _body(payload):
    """Best plain-text body of a message (text/plain, else text/html with tags removed)."""
    plain, rich = [], []

    def walk(p):
        mt, data = p.get("mimeType", ""), (p.get("body") or {}).get("data")
        if data and mt == "text/plain":
            plain.append(_b64(data))
        elif data and mt == "text/html":
            rich.append(_b64(data))
        for c in p.get("parts") or []:
            walk(c)

    walk(payload)
    if plain:
        return "\n".join(plain)
    if rich:
        t = re.sub(r"(?is)<(script|style|head).*?</\1>", " ", "\n".join(rich))
        t = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", t)
        return html.unescape(re.sub(r"<[^>]+>", " ", t))
    return ""


def read_mail(mid):
    m = api("GET", f"{GMAIL}/messages/{urllib.parse.quote(mid)}", {"format": "full"})
    h = _headers(m)
    body = re.sub(r"[ \t]+", " ", _body(m.get("payload") or {}))
    body = re.sub(r"\n\s*\n+", "\n\n", body).strip()
    return {"id": mid, "thread_id": m.get("threadId"), "from": _short_from(h.get("from")), "to": h.get("to", ""),
            "cc": h.get("cc", ""), "subject": h.get("subject", ""), "date": h.get("date", ""),
            "unread": "UNREAD" in m.get("labelIds", []), "body": body[:6000],
            "_message_id": h.get("message-id", ""), "_references": h.get("references", "")}


def _addresses(s):
    return ", ".join(a for _, a in getaddresses([s or ""]) if "@" in a)


def build_mail(to, subject, body, cc="", reply_to=None):
    """Returns (raw, thread_id, shown) for a new email or a reply to message id reply_to."""
    msg, thread = EmailMessage(), None
    if reply_to:
        orig = read_mail(reply_to)
        thread = orig["thread_id"]
        to = to or _addresses(orig["from"])
        subject = subject or (orig["subject"] if orig["subject"].lower().startswith("re:") else "Re: " + orig["subject"])
        if orig["_message_id"]:
            msg["In-Reply-To"] = orig["_message_id"]
            msg["References"] = (orig["_references"] + " " + orig["_message_id"]).strip()
    to, cc = _addresses(to), _addresses(cc)
    if not to:
        raise ValueError("who should it go to? (an email address)")
    msg["To"] = to
    if cc:
        msg["Cc"] = cc
    msg["Subject"] = subject or "(no subject)"
    msg.set_content(body or "")
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    shown = f"To: {to}\n" + (f"Cc: {cc}\n" if cc else "") + f"Subject: {msg['Subject']}\n\n{body}"
    return raw, thread, shown


def save_draft(raw, thread=None):
    m = {"raw": raw}
    if thread:
        m["threadId"] = thread
    return {"draft_id": api("POST", GMAIL + "/drafts", body={"message": m}).get("id")}


def send_mail(raw, thread=None):
    body = {"raw": raw}
    if thread:
        body["threadId"] = thread
    return {"sent_id": api("POST", GMAIL + "/messages/send", body=body).get("id")}


def modify_mail(mid, add=(), remove=()):
    api("POST", f"{GMAIL}/messages/{urllib.parse.quote(mid)}/modify",
        body={"addLabelIds": list(add), "removeLabelIds": list(remove)})
    return {"ok": True}


def trash_mail(mid):
    api("POST", f"{GMAIL}/messages/{urllib.parse.quote(mid)}/trash")
    return {"ok": True}
