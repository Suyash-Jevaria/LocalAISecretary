"""Qwen4 through llama-server: start/stop it, chat with it (streaming, tools, JSON), and keep speed stats for the UI."""
import json
import os
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request

from . import config

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STATE = {"status": "off", "detail": "", "proc": None, "started": None, "warming": False}   # off | loading | ready | error
_start_lock = threading.Lock()
WARMUP = None   # set by the agent: pre-reads the chat's instructions + recent conversation so the first message is quick


def healthy(timeout=2):
    try:
        with urllib.request.urlopen(config.LLAMA_URL + "/health", timeout=timeout) as r:
            return json.loads(r.read() or b"{}").get("status") == "ok"
    except Exception:
        return False


def _warm_up():
    """Runs in the background after loading. Reading the real instructions fills the GPU expert cache AND leaves them in
    Qwen4's prompt cache, so the first message only reads what's new. You can chat while it runs."""
    if not WARMUP:
        return
    STATE["warming"] = True
    t = time.time()
    try:
        WARMUP()
        config.log(f"warm-up done in {time.time() - t:.0f}s")
    except Preempted:
        config.log(f"warm-up stopped after {time.time() - t:.0f}s: a message came in first")
    except Exception as e:
        config.log("warm-up failed:", type(e).__name__, e)
    finally:
        STATE["warming"] = False


def start():
    """Start Qwen4 if it isn't running (about 60-90 s including warm-up). Safe to call from several threads."""
    with _start_lock:
        if STATE["status"] == "ready" and healthy():
            return True
        if healthy():                                   # already running (started earlier by this app or by hand)
            STATE.update(status="ready", detail="")
            return True
        STATE.update(status="loading", detail="Loading Qwen4 (about a minute)", started=time.time())
        config.log("starting llama-server")
        logf = open(os.path.join(config.LOGS, "llama-server.log"), "w", encoding="utf-8", errors="replace")
        try:
            STATE["proc"] = subprocess.Popen([config.LLAMA_EXE, *config.LLAMA_ARGS], cwd=config.LLAMA_DIR,
                                             stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
                                             creationflags=NO_WINDOW)
        except OSError as e:
            STATE.update(status="error", detail=f"Couldn't start Qwen4: {e}")
            return False
        while time.time() - STATE["started"] < 600:
            if STATE["proc"].poll() is not None:
                STATE.update(status="error", detail="Qwen4 failed to load (see logs\\llama-server.log)")
                config.log("llama-server exited with", STATE["proc"].returncode)
                return False
            if healthy():
                break
            time.sleep(2)
        else:
            STATE.update(status="error", detail="Qwen4 took too long to load")
            return False
        STATE.update(status="ready", detail="")
        config.log(f"llama-server ready after {time.time() - STATE['started']:.0f}s")
        threading.Thread(target=_warm_up, daemon=True).start()
        return True


def stop():
    p = STATE.get("proc")
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(15)
        except subprocess.TimeoutExpired:
            p.kill()
    STATE.update(status="off", detail="", proc=None)


# ---------------------------------------------------------------- speed stats (for the line above the message box)
class Tracker:
    def __init__(self):
        self.lock, self.calls, self.n = threading.Lock(), [], 0

    def start(self, purpose):
        with self.lock:
            self.n += 1
            self.calls.append({"id": self.n, "purpose": purpose, "start": time.time(), "end": None, "live": 0,
                               "prompt_n": 0, "gen_n": 0, "prompt_ms": 0.0, "gen_ms": 0.0, "cached_n": 0})
            self.calls = self.calls[-200:]
            return self.n

    def _get(self, cid):
        return next((c for c in self.calls if c["id"] == cid), None)

    def tick(self, cid):
        with self.lock:
            c = self._get(cid)
            if c:
                c["live"] += 1

    def finish(self, cid, t=None):
        t = t or {}
        with self.lock:
            c = self._get(cid)
            if c:
                c.update(end=time.time(), prompt_n=t.get("prompt_n") or 0, gen_n=t.get("predicted_n") or c["live"],
                         prompt_ms=t.get("prompt_ms") or 0.0, gen_ms=t.get("predicted_ms") or 0.0,
                         cached_n=t.get("cache_n") or 0)

    def summary(self, since, purpose=None):
        with self.lock:
            cs = [dict(c) for c in self.calls if (c["start"] >= since - 0.5 or c["end"] is None)
                  and (purpose is None or c["purpose"] == purpose)]
        now = time.time()
        done = [c for c in cs if c["end"]]
        active = [c for c in cs if not c["end"]]
        gen_n, gen_ms = sum(c["gen_n"] for c in done), sum(c["gen_ms"] for c in done)
        pr_n, pr_ms = sum(c["prompt_n"] for c in done), sum(c["prompt_ms"] for c in done)
        return {"now": now, "calls": len(cs), "active": len(active), "live_tokens": sum(c["live"] for c in active),
                "last_end": max((c["end"] for c in done), default=None),
                "gen_tokens": gen_n, "gen_tps": round(gen_n / (gen_ms / 1000), 1) if gen_ms else None,
                "prompt_tokens": pr_n, "cached_tokens": sum(c["cached_n"] for c in done),
                "prompt_tps": round(pr_n / (pr_ms / 1000), 1) if pr_ms else None}


TRACK = Tracker()


# ---------------------------------------------------------------- chat
def _post(body, timeout=1800, stream=False):
    req = urllib.request.Request(config.LLAMA_URL + "/v1/chat/completions", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    r = urllib.request.urlopen(req, timeout=timeout)
    return r if stream else json.loads(r.read())


class Preempted(Exception):
    """A background call was stopped because a chat message needs Qwen4 (two at once slows both a lot)."""


_chat_active = [0]
_chat_count_lock = threading.Lock()
_background = set()   # open streams of background calls (research, check-ins, memory): a chat closes them at once
# Which of Qwen4's 3 cache slots each kind of work uses. Slot 0 keeps the chat's instructions + conversation pre-read;
# if anything else used it, the next chat would have to re-read ~3,400 tokens (30-90 s). So nothing else may.
SLOTS = {"chat": 0, "warmup": 0, "research": 1}
OTHER_SLOT = 2                                    # quick answers (hotkeys, syllabus), memory, check-ins
FOREGROUND = {"chat", "quick"}                    # someone is waiting: these interrupt background work


def chat_active():
    return _chat_active[0] > 0


def _abort(resp):
    """Cut a streaming response from any thread: shutting the socket wakes a blocked read, and llama-server sees the
    client leave and cancels that request (it checks while it reads the prompt, too)."""
    try:
        resp.fp.raw._sock.shutdown(socket.SHUT_RDWR)
    except Exception:
        pass
    try:
        resp.close()
    except Exception:
        pass


def chat(messages, tools=None, level=None, max_tokens=None, json_mode=False, temperature=None, purpose="chat",
         on_text=None, on_thinking=None, tool_choice=None):
    """One model call. Returns {"content", "tool_calls" [(name, args_dict)], "finish", "timings"}.
    on_text / on_thinking get streamed pieces (for the live reply in the window).
    purpose="chat" has priority: background calls wait for it, and are stopped (Preempted) if one starts."""
    if not start():
        raise RuntimeError(STATE["detail"] or "Qwen4 isn't running")
    background = purpose not in FOREGROUND
    if background:
        while chat_active():
            time.sleep(0.3)
        return _chat(messages, tools, level, max_tokens, json_mode, temperature, purpose, on_text, on_thinking, True,
                     tool_choice)
    with _chat_count_lock:
        _chat_active[0] += 1
        live = list(_background)
    for resp in live:            # stop background work right now, even mid-way through reading a long prompt
        _abort(resp)
    try:
        return _chat(messages, tools, level, max_tokens, json_mode, temperature, purpose, on_text, on_thinking, False,
                     tool_choice)
    finally:
        with _chat_count_lock:
            _chat_active[0] -= 1


def _chat(messages, tools, level, max_tokens, json_mode, temperature, purpose, on_text, on_thinking, background,
          tool_choice=None):
    level = level or config.settings().get("reasoning", "low")
    body = {"messages": messages, "stream": True, "stream_options": {"include_usage": True}, "cache_prompt": True,
            "reasoning_effort": level, "id_slot": SLOTS.get(purpose, OTHER_SLOT)}
    if tools:
        body["tools"] = tools
        if tool_choice:
            body["tool_choice"] = tool_choice          # "required": the model must call a tool this round
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if temperature is not None:
        body["temperature"] = temperature
    if max_tokens:
        body["max_tokens"] = max_tokens + (config.THINK_HEADROOM.get(level, 0) if max_tokens > 1 else 0)
    cid = TRACK.start(purpose)
    content, calls, fin, timings = [], {}, None, None
    try:
        if background:
            with _chat_count_lock:
                if chat_active():
                    raise Preempted()
        try:
            resp = _post(body, stream=True)
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Qwen4 error {e.code}: {e.read().decode('utf-8', 'replace')[:300]}")
        except OSError:
            if background and chat_active():
                raise Preempted() from None
            raise
        if background:
            with _chat_count_lock:
                _background.add(resp)
                if chat_active():                  # a chat started while we were connecting
                    _abort(resp)
        try:
            lines = iter(resp)
        except Exception:
            lines = iter(())
        while True:
            try:
                raw = next(lines)
            except StopIteration:
                break
            except (OSError, ValueError, AttributeError):
                if background and chat_active():   # closed by a chat: llama-server drops this request
                    raise Preempted() from None
                raise
            if background and chat_active():
                resp.close()                       # closing the stream makes llama-server stop this request
                raise Preempted()
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                ev = json.loads(payload)
            except json.JSONDecodeError:
                continue
            timings = ev.get("timings") or timings
            for ch in ev.get("choices") or []:
                d = ch.get("delta") or {}
                fin = ch.get("finish_reason") or fin
                if d.get("content") or d.get("reasoning_content") or d.get("tool_calls"):
                    TRACK.tick(cid)
                if d.get("content"):
                    content.append(d["content"])
                    if on_text:
                        on_text(d["content"])
                if d.get("reasoning_content") and on_thinking:
                    on_thinking(d["reasoning_content"])
                for tc in d.get("tool_calls") or []:
                    slot = calls.setdefault(tc.get("index", 0), {"name": "", "args": ""})
                    fn = tc.get("function") or {}
                    slot["name"] += fn.get("name") or ""
                    slot["args"] += fn.get("arguments") or ""
    finally:
        TRACK.finish(cid, timings)
        if timings:
            t = timings
            config.log(f"llm {purpose}: read {t.get('prompt_n', 0)} new tok in {t.get('prompt_ms', 0) / 1000:.1f}s "
                       f"(reused {t.get('cache_n', 0)} cached), wrote {t.get('predicted_n', 0)} tok in "
                       f"{t.get('predicted_ms', 0) / 1000:.1f}s")
        if background:
            with _chat_count_lock:
                _background.discard(locals().get("resp"))
    parsed = []
    for k in sorted(calls):
        try:
            args = json.loads(calls[k]["args"] or "{}")
        except json.JSONDecodeError:
            args = {}
        parsed.append((calls[k]["name"], args if isinstance(args, dict) else {}))
    return {"content": "".join(content).strip(), "tool_calls": parsed, "finish": fin, "timings": timings or {}}


def json_call(prompt, max_tokens=700, purpose="side"):
    """Small side job that must answer in JSON (memory extraction etc.). Never thinks, to stay quick."""
    r = chat([{"role": "user", "content": prompt}], level="off", max_tokens=max_tokens, json_mode=True, temperature=0,
             purpose=purpose)
    try:
        return json.loads(r["content"] or "{}")
    except json.JSONDecodeError:
        return {}
