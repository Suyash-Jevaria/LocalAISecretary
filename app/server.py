"""Local web server for the app window (127.0.0.1 only). Requests from other websites are refused."""
import base64
import json
import os
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import (agent, canvas, config, db, engine, google, hotkeys, imagegen, llm, monitor, pages, prompts, recycle, research, setup, telegram,
               tools, update, watcher, window)

ALLOWED_HOSTS = {f"127.0.0.1:{config.PORT}", f"localhost:{config.PORT}"}
ALLOWED_ORIGINS = {f"http://{h}" for h in ALLOWED_HOSTS}
_quit = threading.Event()


def _person_card(x):
    from . import people
    i = x["info"]
    sub = " · ".join(v for v in (i.get("role"), i.get("org") or i.get("school")) if v)
    return {"id": x["id"], "name": x["name"], "sub": sub, "met": i.get("met_where") or "", "met_when": i.get("met_when") or "",
            "tags": x["tags"], "important": bool(x["important"]), "archived": bool(x["archived"]), "photo": x["photo"],
            "followup": x["followup_state"] in ("scheduled", "asked"), "best": i.get("best_contact") or "",
            "brief": people.brief(x, 2), "updated": x["updated"]}


def _mail_count():
    try:
        from . import mail
        return len(mail.needs())
    except Exception:
        return 0


def _people_count():
    try:
        from . import people
        return len(people.needs())
    except Exception:
        return 0


def _inbox_count():
    """Cards waiting for the user in the Inbox (Autopilot finds + new habits to keep or skip)."""
    from . import inbox
    try:
        return inbox.waiting_count() + db.q("SELECT COUNT(*) n FROM habits WHERE status='proposed'", one=True)["n"]
    except Exception:
        return 0


def _download():
    """The AI download, for the main window: {"pct", "text"} or None."""
    j = setup.STATE
    if j["status"] not in ("downloading", "checking", "unpacking", "paused", "error"):
        return None
    pct = int(100 * j["done"] / j["total"]) if j["total"] else 0
    word = {"paused": "paused", "error": "stopped", "checking": "checking", "unpacking": "almost done"}.get(j["status"], "")
    return {"pct": pct, "text": f"Downloading the AI: {pct}%" + (f", {word}" if word else ""), "busy": j["status"] not in ("paused", "error")}


def state():
    jobs = []
    for j in list(agent.JOBS.values()):
        if not j["done"]:
            jobs.append({"id": j["id"], "elapsed": int(time.time() - j["started"]), "steps": j["steps"][-6:],
                         "now": j["now"], "partial": j["partial"][-4000:], "text": j["text"]})
    s = config.settings()
    conversation = db.chat_view()
    cutoff = db.kv_get("chat_cutoff")
    return {"continue_id": cutoff if conversation and conversation[-1]["id"] == cutoff else None,
            "conversation": [{"role": m["role"], "text": m["text"] if m["role"] == "user" or "[done in that" not in m["text"]
                              else agent.TAG_RE.sub("", m["text"]).strip(), "ts": m["ts"], "source": m["source"],
                              "tools": m["tools"], "id": m["id"], "selected": m.get("selected", 0),
                              "total": m.get("total", 1)} for m in conversation],
            "jobs": jobs,
            "todos": db.notes("todo"), "memories": db.notes("profile"), "notes": db.notes("note"),
            "about": db.kv_get("about", ""),
            "model": {"status": llm.STATE["status"], "detail": llm.STATE["detail"], "warming": llm.STATE["warming"],
                      "secs": int(time.time() - llm.STATE["started"]) if llm.STATE.get("started") else None,
                      "start": llm.start_progress(), "on": engine.NOW["on"], "download": _download()},
            "app": {"version": config.VERSION, "folder": config.ROOT, "update": dict(update.STATE)},
            "actions": [{"id": a["id"], "summary": a["summary"], "details": a["details"], "kind": a["kind"],
                         "chat": a["id"] in (db.kv_get("chat_actions", []) or [])}   # made from the chat: Approve there too
                        for a in db.waiting_actions()],
            "google": google.status(), "demo": config.DEMO,
            "canvas": canvas.status(),
            "images": imagegen.status(),
            "autopilot": {"on": watcher.settings()["on"], "paused_until": watcher.status()["paused_until"]},
            "go_req": dict(__import__("app.inbox", fromlist=["OPEN_REQ"]).OPEN_REQ),   # "show this page" (main window)
            "wheel_key": hotkeys.STATE.get("wheel"),                                   # Shortcut Wheel key in use
            "inbox": _inbox_count(),
            "people_needs": _people_count(),
            "mail_needs": _mail_count(),
            "image_mode": {"on": bool(s.get("image_mode")), "running": bool(llm.STATE.get("vision")),
                           "available": config.vision_ready(), "switch": llm.switch_progress()},
            "research": [r for r in research.jobs(8) if r["status"] in ("queued", "running", "saving")],
            "reasoning": {"level": s["reasoning"], "levels": config.LEVELS, "names": config.LEVEL_NAMES,
                          "help": config.LEVEL_HELP}}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, obj, ctype="application/json; charset=utf-8"):
        data = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _trusted(self):
        if self.headers.get("Host") not in ALLOWED_HOSTS:          # blocks DNS-rebinding tricks
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin in ALLOWED_ORIGINS

    def _file(self, name, ctype):
        with open(os.path.join(config.UI, name), "rb") as f:
            self._send(200, f.read(), ctype)

    def do_GET(self):
        if not self._trusted():
            return self._send(403, {"error": "forbidden"})
        u = urllib.parse.urlparse(self.path)
        if u.path in ("/", "/index.html"):
            return self._file("index.html", "text/html; charset=utf-8")
        if u.path == "/about":
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "about.html"), encoding="utf-8") as f:
                doc = pages.app_page(f.read(), "#5fd38d").replace(
                    "</style>", "html body h1{font:700 22px var(--sans);letter-spacing:0;text-transform:none}"
                                "html body button{background:var(--acc)!important;color:#0a0c10!important;border:0!important}</style>", 1)
            return self._send(200, doc.encode("utf-8"), "text/html; charset=utf-8")
        if u.path == "/instructions":                 # Settings > Instructions: read and edit what Qwen4 is told
            with open(os.path.join(config.UI, "instructions.html"), encoding="utf-8") as f:
                return self._send(200, pages.app_page(f.read(), "#ffd9a8", "Instructions").encode("utf-8"), "text/html; charset=utf-8")
        if u.path in ("/logo.png", "/favicon.ico"):
            return self._file("logo.png", "image/png")
        if u.path == "/steps.css":                    # one look for the walkthrough and Setup
            return self._file("steps.css", "text/css; charset=utf-8")
        if u.path == "/journey.js":                   # the flight to the black hole, the first time it opens
            return self._file("journey.js", "text/javascript; charset=utf-8")
        if u.path == "/tips.js":
            return self._file("tips.js", "text/javascript; charset=utf-8")
        if u.path == "/setup":                        # first start, or Settings > Setup
            return self._file("setup.html", "text/html; charset=utf-8")
        if u.path == "/api/setup":
            from . import setup
            return self._send(200, {**setup.state(), "demo": config.DEMO})
        if u.path == "/api/prompts":
            return self._send(200, prompts.catalog(tools.SCHEMAS, tools.LABELS))
        if u.path == "/theme.css":                    # shared look for every page (colors per kind of thing)
            from .pages import THEME_CSS
            return self._send(200, THEME_CSS.encode("utf-8"), "text/css; charset=utf-8")
        if u.path == "/api/track":                    # Track page: work log, deadlines, subscriptions, meetings
            from . import meetings, tracking
            return self._send(200, {**tracking.data(), **meetings.upcoming(),
                                    "track": db.kv_get("track_settings") or {"where": True}})
        if u.path == "/api/mail":                     # the Email page (what was sorted; no email text is stored)
            from . import mail
            f = (urllib.parse.parse_qs(u.query).get("f") or ["all"])[0]
            rows = mail.items(f)
            counts = db.q("SELECT SUM(urgent=1 AND status='alerted') u, SUM(draft_id!='') d, COUNT(*) n FROM emails WHERE status!='error'", one=True)
            return self._send(200, {"emails": rows, "state": mail.STATE, "settings": mail.settings(),
                                    "tidy": db.kv_get("mail_tidy") or {}, "counts": dict(counts),
                                    "bills": db.q("SELECT service, amount, due, recurring, ts FROM bills ORDER BY ts DESC LIMIT 30"),
                                    "style": (db.kv_get("mail_style") or {}).get("text", "")})
        if u.path == "/api/chats":                    # past chats: the list, or a search in all of them
            qs3 = urllib.parse.parse_qs(u.query)
            return self._send(200, db.past_chats((qs3.get("q") or [""])[0][:200]))
        if u.path == "/api/people":                   # the People page: search / filter / tags
            from . import people
            qs2 = urllib.parse.parse_qs(u.query)
            g = lambda k: (qs2.get(k) or [""])[0]
            rows = people.search(g("q"), g("f") or "all", g("tag"))
            opened = db.kv_get("people_open")
            if opened:
                db.kv_set("people_open", None)
            return self._send(200, {"people": [_person_card(x) for x in rows], "tags": people.all_tags(),
                                    "pending": people.pending(), "open": opened,
                                    "counts": {"all": db.q("SELECT COUNT(*) n FROM people WHERE archived=0", one=True)["n"],
                                               "archived": db.q("SELECT COUNT(*) n FROM people WHERE archived=1", one=True)["n"]}})
        mp = re.fullmatch(r"/api/people/(\d+)", u.path)
        if mp:
            from . import people
            x = people.get(int(mp.group(1)))
            if not x:
                return self._send(404, {"error": "not found"})
            return self._send(200, {**_person_card(x), "info": x["info"], "facts": people.facts(x["id"]),
                                    "nudge_weeks": x["nudge_weeks"], "draft": db.kv_get(f"pdraft_{x['id']}", "")})
        mp = re.fullmatch(r"/people/photo/([0-9a-f]{16}\.jpg)", u.path)
        if mp:
            from . import people
            path = os.path.join(people.PHOTOS, mp.group(1))
            if not os.path.exists(path):
                return self._send(404, {"error": "not found"})
            with open(path, "rb") as f:
                return self._send(200, f.read(), "image/jpeg")
        if u.path == "/api/today":                    # the Today page (read-only)
            from . import today
            return self._send(200, today.data())
        if u.path == "/api/ping":
            return self._send(200, {"app": "orbitary"})
        if u.path == "/api/state":
            return self._send(200, state())
        if u.path == "/api/monitor":                  # the Brain panel (names and numbers only)
            return self._send(200, {**monitor.live(), "maker": imagegen.available(), "approve": db.q("SELECT COUNT(*) n FROM actions WHERE status='waiting'", one=True)["n"],
                                    "model": llm.STATE["status"], "minimized": window.minimized(), "covered": window.covered(), "images": imagegen.live()})
        if u.path == "/brain.js":
            return self._file("brain.js", "text/javascript; charset=utf-8")
        if u.path == "/api/stats":
            since = float((urllib.parse.parse_qs(u.query).get("since") or ["0"])[0] or 0)
            return self._send(200, llm.TRACK.summary(since, purpose="chat"))
        if u.path == "/api/about":
            s = config.settings()
            return self._send(200, {"text": db.kv_get("about", ""), "my_names": s.get("my_names", ""),
                                    "my_emails": s.get("my_emails", ""), "my_tz": s.get("my_tz", "")})
        qs = urllib.parse.parse_qs(u.query)
        if u.path == "/research":
            return self._send(200, pages.app_page(pages.research_list(), pages.ACC["research"]).encode("utf-8"),
                              "text/html; charset=utf-8")
        m = re.fullmatch(r"/research/(\d+)", u.path)
        if m:
            page = pages.research_doc(int(m.group(1)), (qs.get("v") or [None])[0], printing=bool(qs.get("print")))
            if page and not qs.get("print"):
                page = pages.app_page(page, pages.ACC["research"])
            return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8") if page else self._send(404, {"error": "not found"})
        m = re.fullmatch(r"/research/(\d+)/file", u.path)
        if m:
            rec = research.get(int(m.group(1)))
            ver = rec and next((x for x in rec["versions"] if str(x["v"]) == (qs.get("v") or [""])[0]), None)
            if not ver:
                return self._send(404, {"error": "not found"})
            md, pdf = research.paths(rec["id"], ver)
            path, ctype = (pdf, "application/pdf") if (qs.get("kind") or [""])[0] == "pdf" else (md, "text/markdown; charset=utf-8")
            if not os.path.exists(path):
                return self._send(404, {"error": "file missing"})
            with open(path, "rb") as f:
                return self._send(200, f.read(), ctype)
        if u.path == "/api/research":
            return self._send(200, {"briefs": research.jobs()})
        m = re.fullmatch(r"/api/research/(\d+)", u.path)
        if m:
            rec = research.get(int(m.group(1)))
            return self._send(200, {k: rec.get(k) for k in ("id", "status", "step", "progress", "elapsed")}) if rec else self._send(404, {})
        if u.path == "/research/new":                  # Ctrl+Alt+R window (or "Research this" in a quick popup)
            job = hotkeys.QUICK.get(int((qs.get("id") or ["0"])[0] or 0)) or {}
            return self._send(200, pages.app_page(pages.research_new(job.get("text") or ""), pages.ACC["research"]).encode("utf-8"),
                              "text/html; charset=utf-8")
        if u.path == "/quick":
            qid = int((qs.get("id") or ["0"])[0] or 0)
            job = hotkeys.QUICK.get(qid)
            if not job:
                return self._send(404, {"error": "not found"})
            return self._send(200, pages.app_page(pages.quick(qid, job["title"], job["text"], job.get("solve"), job.get("mode")),
                                                  pages.ACC["solve" if job.get("solve") else "quick"]).encode("utf-8"),
                              "text/html; charset=utf-8")
        if u.path == "/autopilot":                     # the Autopilot window (settings, pause, what it saw)
            return self._send(200, pages.app_page(pages.autopilot_window(), pages.ACC["autopilot"]).encode("utf-8"), "text/html; charset=utf-8")
        if u.path == "/api/autopilot":
            from . import planner, spotter
            return self._send(200, {"status": watcher.status(), "counts": watcher.counts(),
                                    "notes": watcher.recent_notes(), "today": watcher.activity_today(),
                                    "spotter": {k: spotter.STATE[k] for k in ("status", "checked", "found", "last")},
                                    "prefs": planner.prefs()})
        if u.path == "/suggest":                       # Autopilot suggestions (meeting times, things to approve)
            return self._send(200, pages.app_page(pages.suggest_window(), pages.ACC["suggest"], "Suggestions").encode("utf-8"), "text/html; charset=utf-8")
        if u.path == "/habits":                        # learned habits: confirm / wrong / edit / add
            return self._send(200, pages.app_page(pages.habits_window(), pages.ACC["habits"], "Habits").encode("utf-8"), "text/html; charset=utf-8")
        if u.path == "/api/popups":                    # the popup helper (app/popup.py) asks for new popups
            from . import notify
            try:
                after = int(urllib.parse.parse_qs(u.query).get("after", ["0"])[0])
            except ValueError:
                after = 0
            pops, seq = notify.popups_after(after)
            return self._send(200, {"popups": pops, "seq": seq, "keep": bool(watcher.settings().get("popup_keep"))})
        if u.path == "/api/inbox":                     # the Inbox panel in the main window
            from . import habits, inbox, spotter
            st = watcher.status()
            return self._send(200, {"items": inbox.items(40), "habits": habits.all_habits("proposed"),
                                    "autopilot": {"on": st["on"], "paused_until": st["paused_until"],
                                                  "status": st["status"], "last_scan": st["last_scan"],
                                                  "skipped": st["skipped"], "thinking": spotter.STATE["status"]}})
        if u.path == "/api/habits":
            from . import habits
            return self._send(200, {"habits": habits.all_habits(), "state": habits.STATE,
                                    "taps": db.q("SELECT COUNT(*) n FROM feedback", one=True)["n"]})
        if u.path == "/api/suggest":
            from . import spotter
            return self._send(200, {"items": spotter.recent(25)})
        if u.path == "/images":                        # the Image maker window
            return self._send(200, pages.app_page(pages.images_window(), pages.ACC["images"], "Image maker").encode("utf-8"), "text/html; charset=utf-8")
        if u.path == "/api/images":
            jobs = [imagegen.job_view(j) for j in sorted(imagegen.JOBS.values(), key=lambda j: -j["id"])[:12]]
            hidden = bool(urllib.parse.parse_qs(u.query).get("hidden"))
            return self._send(200, {"maker": imagegen.status(), "jobs": jobs,
                                    "gallery": imagegen.gallery(hidden=hidden), "hidden": hidden,
                                    "hidden_count": len(imagegen.gallery(hidden=True))})
        m = re.fullmatch(r"/api/images/file/([^/]+)", u.path)
        if m:                                          # a saved picture (only files in Documents\Orbitary Images)
            fp = imagegen.file_path(urllib.parse.unquote(m.group(1)), bool(urllib.parse.parse_qs(u.query).get("hidden")))
            if not fp:
                return self._send(404, {})
            with open(fp, "rb") as f:
                return self._send(200, f.read(), "image/png" if fp.lower().endswith(".png") else "image/jpeg")
        if u.path == "/solve":                         # the one Screen Solve window (Ctrl+Alt+A)
            return self._send(200, pages.app_page(pages.solve_window(), pages.ACC["solve"]).encode("utf-8"),
                              "text/html; charset=utf-8")
        if u.path == "/api/solve/feed":
            return self._solve_feed()
        m = re.fullmatch(r"/api/quick/(\d+)/shot", u.path)
        if m:                                          # the screenshot, from memory (never saved to disk)
            png = (hotkeys.QUICK.get(int(m.group(1))) or {}).get("png")
            return self._send(200, base64.b64decode(png), "image/png") if png else self._send(404, {})
        if u.path == "/api/image_mode":
            on = bool(config.settings().get("image_mode"))
            return self._send(200, {"on": on, "running": bool(llm.STATE.get("vision")), "available": config.vision_ready(),
                                    "switching": llm.STATE["status"] != "ready" or bool(llm.STATE.get("vision")) != on,
                                    "status": llm.STATE["status"], "switch": llm.switch_progress()})
        if u.path == "/api/quick/stream":
            return self._quick_stream(int((qs.get("id") or ["0"])[0] or 0))
        if u.path == "/api/stream":
            return self._stream(int((urllib.parse.parse_qs(u.query).get("job") or ["0"])[0] or 0))
        return self._send(404, {"error": "not found"})

    def _sse_start(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def _solve_feed(self):
        """Live list of screenshots for the Screen Solve window. While it's connected, Ctrl+Alt+A adds to it instead
        of opening another window."""
        self._sse_start()
        sent = 0
        try:
            while True:
                hotkeys.THREAD["seen"] = time.time()
                feed = hotkeys.THREAD["feed"]
                while sent < len(feed):
                    qid = feed[sent]
                    job = hotkeys.QUICK.get(qid) or {}
                    sent += 1
                    self.wfile.write(b"data: " + json.dumps({"id": qid, "mode": job.get("mode"), "text": job.get("text") or "",
                                                             "shot": bool(job.get("png"))}, ensure_ascii=False).encode("utf-8") + b"\n\n")
                self.wfile.write(b": ping\n\n")
                self.wfile.flush()
                time.sleep(1)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            return None

    def _quick_stream(self, qid):
        job = hotkeys.QUICK.get(qid)
        if not job:
            return self._send(404, {"error": "not found"})
        self._sse_start()
        sent = 0
        try:
            while True:
                out = job["out"]
                if len(out) > sent:
                    piece = "".join(out[sent:])
                    sent = len(out)
                    self.wfile.write(b"data: " + json.dumps({"t": piece}, ensure_ascii=False).encode("utf-8") + b"\n\n")
                    self.wfile.flush()
                if job["done"] and sent >= len(job["out"]):
                    self.wfile.write(b"data: " + json.dumps({"done": True, "error": job["error"], "meta": job["meta"]},
                                                            ensure_ascii=False).encode("utf-8") + b"\n\n")
                    self.wfile.flush()
                    return None
                time.sleep(0.04)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return None

    def _stream(self, jid):
        """Server-sent events for one message: each new piece of text as Qwen4 writes it, plus status and speed."""
        job = agent.JOBS.get(jid)
        if not job:
            return self._send(404, {"error": "no such job"})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        sent, last_meta, told = 0, None, 0

        def emit(obj):
            self.wfile.write(b"data: " + json.dumps(obj, ensure_ascii=False).encode("utf-8") + b"\n\n")
            self.wfile.flush()

        try:
            while True:
                thinking = job.get("thinking") or ""       # what Qwen4 is thinking, shown above the reply
                if len(thinking) > told:
                    emit({"th": thinking[told:]})
                    told = len(thinking)
                text = job["partial"]
                if len(text) < sent:                       # a new round started (after a tool ran)
                    emit({"reset": True})
                    sent = 0
                if len(text) > sent:
                    emit({"t": text[sent:]})
                    sent = len(text)
                s = llm.TRACK.summary(job["started"], purpose="chat")
                meta = {"now": job["now"], "steps": job["steps"], "tokens": s["live_tokens"] + s["gen_tokens"],
                        "elapsed": round(time.time() - job["started"], 1), "cards": len(job.get("approvals") or [])}
                if meta != last_meta and int(meta["elapsed"] * 2) != int((last_meta or {}).get("elapsed", -1) * 2) \
                        or (last_meta and (meta["steps"], meta["cards"]) != (last_meta["steps"], last_meta["cards"])):
                    emit(meta)
                    last_meta = meta
                if job["done"]:
                    s = llm.TRACK.summary(job["started"], purpose="chat")
                    emit({"done": True, "failed": bool(job.get("failed")), "saved": job.get("saved"), "reply": job["reply"], "tokens": s["gen_tokens"], "tps": s["gen_tps"],
                          "elapsed": round(time.time() - job["started"], 1)})
                    return None
                time.sleep(0.04)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return None

    def do_POST(self):
        if not self._trusted():
            return self._send(403, {"error": "forbidden"})
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        except ValueError:
            return self._send(400, {"error": "bad json"})
        p = urllib.parse.urlparse(self.path).path
        if p == "/api/chat/stop":
            job = agent.JOBS.get(body.get("job"))
            if job and job["source"] == "app" and not job["done"]:
                job["stop"] = True
                if job.get("response"):
                    llm._abort(job.get("response"))
            return self._send(200, {"ok": True})
        if p == "/api/chat/version":
            try:
                with agent._chat_lock:
                    db.chat_commit({"select_id": int(body["id"]), "index": body["index"]})
                return self._send(200, {"ok": True})
            except (ValueError, KeyError, TypeError):
                return self._send(409, {"error": "Reply unavailable."})
        if p == "/api/chat":
            mode = body.get("mode")
            if mode:
                try:
                    if mode not in ("edit","retry") or type(body.get("target")) is not int:
                        raise ValueError()
                    user, answer = db.target_turn(body["target"])
                    if user["text"] != body.get("original") or db.messages(limit=1)[0]["id"] != body.get("last_id"):
                        raise ValueError()
                except (ValueError, IndexError):
                    return self._send(409, {"error": "Conversation changed. Please refresh."})
            text = str(body.get("text") or "").strip()
            if not text:
                return self._send(400, {"error": "empty"})
            cid = body.get("continue_id")
            if cid is not None:
                if type(cid) is not int or not cid or cid != db.kv_get("chat_cutoff"):
                    return self._send(409, {"error": "This reply is no longer available."})
                text = "Continue"
            job = agent.new_job(text, "app")
            job["continue_id"] = cid
            if mode:
                job.update(mode=mode, target=body["target"], last_id=body["last_id"])
            threading.Thread(target=agent.handle, args=(text, "app", job), daemon=True).start()
            return self._send(200, {"job": job["id"]})
        if p == "/api/level":
            if body.get("level") not in config.LEVELS:
                return self._send(400, {"error": "unknown level"})
            config.save_setting("reasoning", body["level"])
            return self._send(200, {"level": body["level"]})
        if p == "/api/note":
            nid = int(body.get("id") or 0)
            if body.get("action") == "done":
                db.update_note(nid, done=1, completed=config.now().strftime("%Y-%m-%d %H:%M"))
            elif body.get("action") == "delete":
                db.delete_note(nid)
            return self._send(200, {"ok": True})
        if p == "/api/prompts":                       # edits stay in data/prompts.json on this PC
            ch = body.get("changes")
            try:
                if not isinstance(ch, dict) or not ch:
                    raise ValueError("Nothing to save.")
                prompts.save(ch, tools.SCHEMAS)
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except OSError:
                return self._send(500, {"error": "Couldn't write the file. Try again."})
            return self._send(200, prompts.catalog(tools.SCHEMAS, tools.LABELS))
        if p == "/api/about":
            db.kv_set("about", str(body.get("text") or "")[:6000].strip())
            for k in ("my_names", "my_emails", "my_tz"):   # who the user is + their zone: only what they type here
                if k in body:
                    config.save_setting(k, str(body.get(k) or "")[:1000].strip())
            return self._send(200, {"ok": True})
        if p == "/api/track/settings":                # travel time, prep time, "where was I?" on/off
            ms = db.kv_get("meet_settings") or {}
            for k in ("travel_min", "prep_min"):
                if k in body:
                    ms[k] = max(0, min(180, int(body[k] or 0)))
            if "meet_on" in body:
                ms["on"] = bool(body["meet_on"])
            db.kv_set("meet_settings", ms)
            if "where" in body:
                db.kv_set("track_settings", {"where": bool(body["where"])})
            return self._send(200, {"ok": True})
        if p.startswith("/api/mail/"):                # Email page: check now / settings / tidy-up scan (never sends)
            from . import mail
            act = p.rsplit("/", 1)[1]
            if act == "check":
                threading.Thread(target=mail.check, daemon=True).start()
                return self._send(200, {"ok": True})
            if act == "settings":
                return self._send(200, mail.set_settings(body))
            if act == "tidy":
                return self._send(200, mail.find_clutter())
            if act == "style":
                return self._send(200, {"style": mail.learn_style(force=True)})
            return self._send(404, {"error": "unknown"})
        if p.startswith("/api/people/"):              # People page actions (nothing here touches calendar or email)
            from . import people
            act = p.rsplit("/", 1)[1]
            if act == "add":
                return self._send(200, {"results": people.add_text(str(body.get("text") or "")[:4000], "page")})
            if act == "import":
                return self._send(200, people.import_vcf(str(body.get("vcf") or "")[:5_000_000]))
            if act == "photo":
                import base64
                try:
                    raw = base64.b64decode(str(body.get("b64") or "").split(",")[-1])
                except ValueError:
                    return self._send(400, {"error": "bad image"})
                res, text = people.add_photo(raw, str(body.get("caption") or "")[:500], "page")
                return self._send(200, {"results": res, "read": text[:500] if isinstance(text, str) else ""})
            if act == "update":
                return self._send(200, {"ok": people.update(int(body.get("id") or 0), body)})
            if act == "delete":
                people.delete(int(body.get("id") or 0))
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "unknown"})
        if p == "/api/open":                       # open an Orbitary window, or bring the open one to the front
            page = str(body.get("page") or "/")
            inside = {"/autopilot": "settings", "/settings": "settings", "/habits": "habits", "/images": "images",
                      "/inbox": "inbox", "/people": "people", "/email": "email", "/track": "track", "/today": "today", "/chat": "chat"}
            if page in inside:                     # these are pages inside the main window now
                import time
                from . import inbox
                inbox.OPEN_REQ.update(t=time.time(), page=inside[page])
                window.open_app(config.APP_URL + "/#" + inside[page])
            elif page in window.TITLES:
                window.open_app(config.APP_URL + page)
            return self._send(200, {"ok": True})
        if p == "/api/toast":                      # a button on an Orbitary notification (via app/act.py)
            from . import inbox
            ok, text = inbox.from_notification(str(body.get("link") or ""))
            return self._send(200, {"ok": ok, "text": text})
        if p == "/api/inbox/act":                  # a button on an Inbox card in the main window
            from . import inbox
            ok, text = inbox.do(str(body.get("action") or ""), "popup" if body.get("where") == "popup" else "app")
            return self._send(200, {"ok": ok, "text": text})
        if p == "/api/action":                     # Approve / Cancel a prepared Calendar or Gmail change
            ok, text = telegram.decide(int(body.get("id") or 0), "approve" if body.get("decision") == "approve" else "cancel",
                                       "app")
            return self._send(200, {"ok": ok, "text": text})
        m = re.fullmatch(r"/api/quick/(\d+)/resolve", p)
        if m:                                       # Screen Solve: solve again with the text the user corrected
            nid = hotkeys.resolve(int(m.group(1)), str(body.get("text") or "")[:12000], body.get("mode"))
            return self._send(200, {"id": nid, "mode": hotkeys.QUICK[nid].get("mode")})
        if p == "/api/images/mode":                 # Image maker on/off (pauses / brings back Qwen4)
            try:
                imagegen.turn_on() if body.get("on") else imagegen.turn_off()
            except ValueError as e:
                return self._send(200, {"ok": False, "error": str(e)})
            return self._send(200, {"ok": True})
        if p == "/api/images/generate":
            ref = str(body.get("ref") or "")
            ref = ref.split(",", 1)[1] if ref.startswith("data:") else ref
            if not ref and body.get("ref_file"):
                fp = imagegen.file_path(str(body["ref_file"]), bool(body.get("ref_hidden")))
                if fp:
                    with open(fp, "rb") as f:
                        ref = base64.b64encode(f.read()).decode("ascii")
            try:
                return self._send(200, {"ok": True, "id": imagegen.generate(str(body.get("prompt") or ""),
                                                                            str(body.get("size") or "square"),
                                                                            body.get("seed", -1), ref or None)})
            except ValueError as e:
                return self._send(200, {"ok": False, "error": str(e)})
        if p == "/api/images/cancel":
            imagegen.cancel(int(body.get("id") or 0))
            return self._send(200, {"ok": True})
        if p in ("/api/images/hide", "/api/images/delete"):   # move to / out of Non P, or to the Recycle Bin
            try:
                name, hidden = str(body.get("name") or ""), bool(body.get("hidden"))
                if p.endswith("hide"):
                    return self._send(200, {"ok": True, "name": imagegen.hide(name, hidden)})
                imagegen.delete(name, hidden)
                return self._send(200, {"ok": True})
            except (ValueError, RuntimeError, OSError) as e:
                return self._send(200, {"ok": False, "error": str(e)})
        if p == "/api/autopilot":                   # on/off, pause, how often, skip lists, scan now
            ch = {}
            if "on" in body:
                ch["on"] = bool(body["on"])
            if "scan_seconds" in body:
                ch["scan_seconds"] = max(3, min(3600, int(body["scan_seconds"] or 10)))
            if "popup_keep" in body:
                ch["popup_keep"] = bool(body["popup_keep"])
            for k in ("skip_apps", "skip_words"):
                if k in body:
                    ch[k] = [x.strip() for x in str(body[k]).replace(",", "\n").splitlines() if x.strip()][:200]
            if isinstance(body.get("prefs"), dict):        # meeting-time preferences
                from . import planner
                pr, new = planner.prefs(), body["prefs"]
                for k in ("earliest", "latest"):
                    if re.fullmatch(r"\d{1,2}:\d{2}", str(new.get(k, ""))):
                        pr[k] = new[k]
                for k, lo, hi in (("buffer_min", 0, 240), ("duration_min", 15, 480), ("days_ahead", 1, 30)):
                    if str(new.get(k, "")).isdigit():
                        pr[k] = max(lo, min(hi, int(new[k])))
                if isinstance(new.get("no_days"), list):
                    pr["no_days"] = [d for d in new["no_days"] if d in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")]
                ch["prefs"] = pr
            if ch:
                watcher.save(**ch)
            if "pause_minutes" in body:
                watcher.pause(None if body["pause_minutes"] == "tomorrow" else int(body["pause_minutes"]))
            if body.get("scan_now"):
                watcher.scan_now()
            return self._send(200, {"ok": True, "status": watcher.status()})
        if p.startswith("/api/habits/"):            # keep / wrong / remove / edit / add / learn now / thumbs
            from . import habits
            act, hid = p.rsplit("/", 1)[1], int(body.get("id") or 0)
            try:
                if act == "decide":
                    habits.decide(hid, bool(body.get("keep")))
                elif act == "remove":
                    habits.remove(hid)
                elif act in ("edit", "add"):
                    habits.from_text(str(body.get("text") or ""), hid if act == "edit" else None)
                elif act == "learn":
                    if habits.STATE["status"] != "idle":
                        return self._send(200, {"ok": False, "error": "Already learning."})
                    threading.Thread(target=habits.learn, daemon=True).start()
                elif act == "thumbs":
                    habits.thumbs(hid, bool(body.get("up")))
                else:
                    return self._send(404, {})
                return self._send(200, {"ok": True})
            except Exception as e:
                return self._send(200, {"ok": False, "error": str(e)})
        if p in ("/api/suggest/hold", "/api/suggest/dismiss"):   # Autopilot suggestion buttons
            from . import spotter
            if p.endswith("hold"):
                ok, text = spotter.hold(int(body.get("id") or 0), int(body.get("i") or 0), "app")
                return self._send(200, {"ok": ok, "text": text})
            spotter.dismiss(int(body.get("id") or 0))
            return self._send(200, {"ok": True})
        if p == "/api/autopilot/delete_note":
            watcher.delete_note(int(body.get("id") or 0))
            return self._send(200, {"ok": True})
        if p in ("/api/history/chat", "/api/history/images", "/api/history/autopilot"):   # saved to the Recycle Bin
            try:
                r = recycle.chat_history() if p.endswith("chat") else recycle.image_history() if p.endswith("images") \
                    else recycle.autopilot_history()
                return self._send(200, {"ok": True, **r})
            except Exception as e:
                config.log("history delete failed:", type(e).__name__, e)
                return self._send(200, {"ok": False, "error": str(e)})
        if p == "/api/images/open_folder":
            os.makedirs(imagegen.OUT, exist_ok=True)
            os.startfile(imagegen.OUT)
            return self._send(200, {"ok": True})
        if p == "/api/solve/new":                   # Screen Solve window: start a fresh conversation
            hotkeys.new_thread()
            return self._send(200, {"ok": True})
        if p == "/api/image_mode":                  # Image mode on/off (restarts Qwen4)
            try:
                llm.set_image_mode(bool(body.get("on")))
            except ValueError as e:
                return self._send(200, {"ok": False, "error": str(e)})
            return self._send(200, {"ok": True})
        m = re.fullmatch(r"/api/quick/(\d+)/ask", p)
        if m:                                       # a follow-up question in a quick popup
            q = str(body.get("question") or "").strip()
            if not q:
                return self._send(400, {"error": "empty"})
            nid = hotkeys.follow_up(int(m.group(1)), q)
            return self._send(200, {"id": nid, "mode": hotkeys.QUICK[nid].get("mode")})
        if p == "/api/research":
            try:
                return self._send(200, {"id": research.submit(str(body.get("topic") or ""), str(body.get("selection") or ""))})
            except ValueError as e:
                return self._send(200, {"error": str(e)})
        m = re.fullmatch(r"/api/research/(\d+)", p)
        if m:
            try:
                research.submit("", rid=int(m.group(1)), followup=(str(body.get("followup") or "").strip() or None),
                                remove=body.get("remove"))
                return self._send(200, {"ok": True})
            except ValueError as e:
                return self._send(200, {"ok": False, "error": str(e)})
        if p == "/api/setup":                      # a button on the Setup page
            from . import setup
            if config.DEMO:
                return self._send(400, {"error": "Setup is off in the demo. Close it and open Orbitary itself."})
            try:
                return self._send(200, setup.act(body))
            except ValueError as e:
                return self._send(400, {"error": str(e)})
        if p == "/api/google/connect":
            try:
                os.startfile(google.start_signin())     # the user's normal browser, where they're signed in to Google
            except Exception as e:
                return self._send(200, {"ok": False, "error": str(e)})
            return self._send(200, {"ok": True})
        if p == "/api/google/disconnect":
            google.disconnect()
            return self._send(200, {"ok": True})
        if p == "/api/canvas/connect":            # the token is checked with Canvas first, saved encrypted, never sent back
            try:
                return self._send(200, {"ok": True, "canvas": canvas.connect(str(body.get("base") or ""),
                                                                             str(body.get("token") or ""))})
            except (ValueError, canvas.CanvasError) as e:
                return self._send(200, {"ok": False, "error": str(e)})
        if p == "/api/canvas/check":
            return self._send(200, {"ok": True, "canvas": canvas.check()})
        if p == "/api/canvas/disconnect":
            return self._send(200, {"ok": True, "canvas": canvas.disconnect()})
        if p in ("/api/new", "/api/chats/open"):      # not while a reply is being written: it would land in the other chat
            if not agent._chat_lock.acquire(blocking=False):
                return self._send(200, {"ok": False, "error": "Qwen4 is still answering. Try again when it's done."})
            try:
                if p == "/api/new":
                    db.new_session()
                else:
                    db.open_session(int(body["id"]), int(body.get("mid") or 0) or None)
                return self._send(200, {"ok": True})
            except (ValueError, KeyError, TypeError) as e:
                return self._send(200, {"ok": False, "error": str(e)})
            finally:
                agent._chat_lock.release()
        if p == "/api/chats/rename":
            try:
                db.rename_session(int(body["id"]), str(body.get("title") or ""))
            except (ValueError, KeyError, TypeError):
                return self._send(400, {"error": "bad chat"})
            return self._send(200, {"ok": True})
        if p == "/api/folder":                     # Settings > Open folder
            if not config.DEMO:
                os.startfile(config.ROOT)
            return self._send(200, {"ok": True})
        if p == "/api/update":                     # Settings > Check for updates / Update
            try:
                update.install() if body.get("do") == "install" else update.check()
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            return self._send(200, dict(update.STATE))
        if p == "/api/quit":
            self._send(200, {"ok": True})
            _quit.set()
            return None
        return self._send(404, {"error": "not found"})


def serve():
    srv = ThreadingHTTPServer((config.HOST, config.PORT), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def request_quit():
    _quit.set()


def wait_for_quit():
    _quit.wait()
