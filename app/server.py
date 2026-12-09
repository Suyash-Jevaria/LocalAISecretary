"""Local web server for the app window (127.0.0.1 only). Requests from other websites are refused."""
import base64
import json
import os
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import agent, canvas, config, db, google, hotkeys, imagegen, llm, pages, recycle, research, telegram

ALLOWED_HOSTS = {f"127.0.0.1:{config.PORT}", f"localhost:{config.PORT}"}
ALLOWED_ORIGINS = {f"http://{h}" for h in ALLOWED_HOSTS}
_quit = threading.Event()


def state():
    jobs = []
    for j in list(agent.JOBS.values()):
        if not j["done"]:
            jobs.append({"id": j["id"], "elapsed": int(time.time() - j["started"]), "steps": j["steps"][-6:],
                         "now": j["now"], "partial": j["partial"][-4000:], "text": j["text"]})
    s = config.settings()
    return {"conversation": [{"role": m["role"], "text": m["text"], "ts": m["ts"], "source": m["source"],
                              "tools": m["tools"]} for m in db.messages(limit=120)],
            "jobs": jobs,
            "todos": db.notes("todo"), "memories": db.notes("profile"), "notes": db.notes("note"),
            "about": db.kv_get("about", ""),
            "model": {"status": llm.STATE["status"], "detail": llm.STATE["detail"], "warming": llm.STATE["warming"]},
            "actions": [{"id": a["id"], "summary": a["summary"], "details": a["details"], "kind": a["kind"]}
                        for a in db.waiting_actions()],
            "google": google.status(),
            "canvas": canvas.status(),
            "images": imagegen.status(),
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
            return self._file("about.html", "text/html; charset=utf-8")
        if u.path == "/api/ping":
            return self._send(200, {"app": "secretary"})
        if u.path == "/api/state":
            return self._send(200, state())
        if u.path == "/api/stats":
            since = float((urllib.parse.parse_qs(u.query).get("since") or ["0"])[0] or 0)
            return self._send(200, llm.TRACK.summary(since, purpose="chat"))
        if u.path == "/api/about":
            return self._send(200, {"text": db.kv_get("about", "")})
        qs = urllib.parse.parse_qs(u.query)
        if u.path == "/research":
            return self._send(200, pages.research_list().encode("utf-8"), "text/html; charset=utf-8")
        m = re.fullmatch(r"/research/(\d+)", u.path)
        if m:
            page = pages.research_doc(int(m.group(1)), (qs.get("v") or [None])[0], printing=bool(qs.get("print")))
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
            return self._send(200, pages.research_new(job.get("text") or "").encode("utf-8"), "text/html; charset=utf-8")
        if u.path == "/quick":
            qid = int((qs.get("id") or ["0"])[0] or 0)
            job = hotkeys.QUICK.get(qid)
            if not job:
                return self._send(404, {"error": "not found"})
            return self._send(200, pages.quick(qid, job["title"], job["text"], job.get("solve"), job.get("mode")).encode("utf-8"), "text/html; charset=utf-8")
        if u.path == "/images":                        # the Image maker window
            return self._send(200, pages.images_window().encode("utf-8"), "text/html; charset=utf-8")
        if u.path == "/api/images":
            jobs = [imagegen.job_view(j) for j in sorted(imagegen.JOBS.values(), key=lambda j: -j["id"])[:12]]
            hidden = bool(urllib.parse.parse_qs(u.query).get("hidden"))
            return self._send(200, {"maker": imagegen.status(), "jobs": jobs,
                                    "gallery": imagegen.gallery(hidden=hidden), "hidden": hidden,
                                    "hidden_count": len(imagegen.gallery(hidden=True))})
        m = re.fullmatch(r"/api/images/file/([^/]+)", u.path)
        if m:                                          # a saved picture (only files in Documents\Secretary Images)
            fp = imagegen.file_path(urllib.parse.unquote(m.group(1)), bool(urllib.parse.parse_qs(u.query).get("hidden")))
            if not fp:
                return self._send(404, {})
            with open(fp, "rb") as f:
                return self._send(200, f.read(), "image/png" if fp.lower().endswith(".png") else "image/jpeg")
        if u.path == "/solve":                         # the one Screen Solve window (Ctrl+Alt+A)
            return self._send(200, pages.solve_window().encode("utf-8"), "text/html; charset=utf-8")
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
        sent, last_meta = 0, None

        def emit(obj):
            self.wfile.write(b"data: " + json.dumps(obj, ensure_ascii=False).encode("utf-8") + b"\n\n")
            self.wfile.flush()

        try:
            while True:
                text = job["partial"]
                if len(text) < sent:                       # a new round started (after a tool ran)
                    emit({"reset": True})
                    sent = 0
                if len(text) > sent:
                    emit({"t": text[sent:]})
                    sent = len(text)
                s = llm.TRACK.summary(job["started"], purpose="chat")
                meta = {"now": job["now"], "steps": job["steps"], "tokens": s["live_tokens"] + s["gen_tokens"],
                        "elapsed": round(time.time() - job["started"], 1)}
                if meta != last_meta and int(meta["elapsed"] * 2) != int((last_meta or {}).get("elapsed", -1) * 2) \
                        or (last_meta and meta["steps"] != last_meta["steps"]):
                    emit(meta)
                    last_meta = meta
                if job["done"]:
                    s = llm.TRACK.summary(job["started"], purpose="chat")
                    emit({"done": True, "reply": job["reply"], "tokens": s["gen_tokens"], "tps": s["gen_tps"],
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
        if p == "/api/chat":
            text = str(body.get("text") or "").strip()
            if not text:
                return self._send(400, {"error": "empty"})
            job = agent.new_job(text, "app")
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
        if p == "/api/about":
            db.kv_set("about", str(body.get("text") or "")[:6000].strip())
            return self._send(200, {"ok": True})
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
        if p in ("/api/history/chat", "/api/history/images"):   # delete history: saved to a file in the Recycle Bin
            try:
                r = recycle.chat_history() if p.endswith("chat") else recycle.image_history()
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
        if p == "/api/new":
            db.new_session()
            return self._send(200, {"ok": True})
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


def wait_for_quit():
    _quit.wait()
