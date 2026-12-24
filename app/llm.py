"""Qwen4 through llama-server: start/stop it, chat with it (streaming, tools, JSON), and keep speed stats for the UI."""
import http.client
import json
import os
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request

from . import config, engine, monitor

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STATE = {"status": "off", "detail": "", "proc": None, "started": None, "warming": False, "vision": False}   # off | loading | ready | error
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
    WARM.update(running=True, read=0, total=0, first=not os.path.isfile(os.path.join(config.KVCACHE, SLOT_FILE)))
    threading.Thread(target=_watch_reading, daemon=True).start()
    t = time.time()
    done = False
    try:
        slot_restore()                          # yesterday's / last run's already-read copy: seconds instead of ~70 s
        WARMUP()
        done = True
        config.log(f"warm-up done in {time.time() - t:.0f}s")
    except Preempted:
        # A message came in first. It finishes the reading itself, so the status stays "warming up" until that
        # reply is done (chat() clears it); it used to say "ready" here while the message still had ~1 min to go.
        config.log(f"warm-up stopped after {time.time() - t:.0f}s: a message came in first")
    except Exception as e:
        done = True
        config.log("warm-up failed:", type(e).__name__, e)
    finally:
        WARM["running"] = False
        if done:
            STATE["warming"] = False
    if done:
        slot_save()


WARM = {"running": False, "read": 0, "total": 0, "first": False}


def _watch_reading():
    """While the instructions are being read: how far it is, for the progress bar. It only looks, every 2 seconds."""
    while WARM["running"]:
        try:
            with urllib.request.urlopen(config.LLAMA_URL + "/slots", timeout=30) as r:
                s = next((s for s in json.loads(r.read()) if s.get("id") == SLOTS["warmup"]), {})
            if s.get("is_processing") and s.get("n_prompt_tokens"):
                WARM.update(read=int(s.get("n_prompt_tokens_processed") or 0) + int(s.get("n_prompt_tokens_cache") or 0),
                            total=int(s["n_prompt_tokens"]))
        except Exception:                               # the bar just stays where it is
            pass
        time.sleep(2)


def start_progress():
    """{"pct", "text"} while the AI gets ready, or None. Loading is 25%, reading the instructions is the rest."""
    now = time.time()
    if STATE["status"] == "loading":
        usual = float(config.settings().get("load_seconds") or 90)
        t = now - (STATE["started"] or now)
        return {"pct": int(25 * min(0.95, t / usual)), "text": "Loading the AI" + ("" if t < 2 * usual else ". This is taking longer than usual")}
    if STATE["status"] == "ready" and STATE["warming"]:
        pct = min(1.0, WARM["read"] / WARM["total"]) if WARM["total"] else 0
        text = "Reading its instructions"
        spent = now - (STATE.get("ready_at") or now)
        if pct > 0.1 and spent > 10:
            left = spent * (1 - pct) / pct
            text += f", about {max(1, round(left / 60))} min left" if left > 45 else ", almost done"
        if WARM["first"]:
            text += ". Later starts are much quicker"
        return {"pct": 25 + int(74 * pct), "text": text}
    return None
SLOT_FILE = "chat.bin"


def _slot(action):
    req = urllib.request.Request(f"{config.LLAMA_URL}/slots/0?action={action}", method="POST",
                                 data=json.dumps({"filename": SLOT_FILE}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read() or b"{}")


def slot_restore():
    """Load the saved copy of the already-read instructions into the chat slot (if there is one)."""
    if not os.path.isfile(os.path.join(config.KVCACHE, SLOT_FILE)):
        return
    t = time.time()
    try:
        r = _slot("restore")
        config.log(f"warm-up: loaded {r.get('n_restored', '?')} saved tok in {time.time() - t:.1f}s")
    except urllib.error.HTTPError as e:
        # Qwen4 answered and refused the file (old format, other model): it's really unusable.
        config.log("warm-up: saved copy not usable, re-reading:", type(e).__name__, e.code)
        try:
            os.remove(os.path.join(config.KVCACHE, SLOT_FILE))
        except OSError:
            pass
    except Exception as e:
        # No answer (the app is turning off, Qwen4 stopped): the file is fine, keep it for the next start.
        config.log("warm-up: saved copy not loaded this time (kept):", type(e).__name__)


def slot_save():
    """Save the chat slot's already-read instructions for the next start (a few hundred MB, in data\\kvcache)."""
    if chat_active():
        return
    try:
        t = time.time()
        r = _slot("save")
        config.log(f"warm-up: saved {r.get('n_saved', '?')} tok for next start in {time.time() - t:.1f}s")
    except Exception as e:
        config.log("warm-up: couldn't save:", type(e).__name__)


def forget_saved():
    """Delete history: the saved copy holds recent chat, so it goes too."""
    try:
        os.remove(os.path.join(config.KVCACHE, SLOT_FILE))
    except OSError:
        pass


PAUSED = {"why": ""}     # set while the Image maker has the graphics cards: Qwen4 stays off until it's turned off


def start():
    """Start Qwen4 if it isn't running (about 60-90 s including warm-up). Safe to call from several threads."""
    if PAUSED["why"]:
        STATE.update(status="paused", detail=PAUSED["why"])
        return False
    if not engine.installed():
        STATE.update(status="error", detail="The AI isn't downloaded yet. Open Settings > Setup.")
        return False
    with _start_lock:
        if STATE["status"] == "ready" and healthy():
            return True
        if healthy():                                   # already running (started earlier by this app or by hand)
            STATE.update(status="ready", detail="")
            return True
        p = STATE.get("proc")
        if p and p.poll() is None:                      # running but slow to answer: wait, never start a second copy
            t = time.time()
            while time.time() - t < 30 and p.poll() is None:
                if healthy(5):
                    STATE.update(status="ready", detail="")
                    return True
                time.sleep(1)
            _kill("it stopped answering")
        vision = bool(config.settings().get("image_mode")) and config.vision_ready()
        STATE.update(status="loading", detail="Loading Qwen4" + (" with image mode" if vision else "") + " (about a minute)",
                     started=time.time(), vision=vision)
        config.log("starting llama-server", "(image mode)" if vision else "(text mode)")
        log = os.path.join(config.LOGS, "llama-server.log")
        try:
            os.replace(log, log[:-4] + ".prev.log")     # keep the last run's log: it says why Qwen4 stopped
        except OSError:
            pass
        logf = open(log, "w", encoding="utf-8", errors="replace")
        os.makedirs(config.KVCACHE, exist_ok=True)
        try:
            STATE["proc"] = subprocess.Popen([config.LLAMA_EXE, *engine.args(vision)], cwd=config.LLAMA_DIR,
                                             env={**os.environ, **engine.ENV}, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
                                             creationflags=NO_WINDOW)
        except OSError as e:
            STATE.update(status="error", detail=f"Couldn't start Qwen4: {e}")
            return False
        while time.time() - STATE["started"] < 600:
            if STATE["proc"].poll() is not None:
                if vision:                              # image mode didn't fit: go back to normal mode by itself
                    _back_to_normal(STATE["proc"], "Image mode didn't load; back to normal mode")
                    return False
                if engine.step_down():                  # most likely out of graphics memory: ask for less, try again
                    config.log("the AI didn't load; trying again with less graphics memory")
                    STATE.update(status="off", proc=None, detail="Trying again with less graphics memory")
                    threading.Thread(target=start, daemon=True).start()
                    return False
                STATE.update(status="error", detail="The AI failed to load (see logs\\llama-server.log)")
                config.log("llama-server exited with", STATE["proc"].returncode)
                return False
            if healthy():
                break
            time.sleep(2)
        else:
            STATE.update(status="error", detail="Qwen4 took too long to load")
            return False
        STATE.update(status="ready", detail="", ready_at=time.time())
        config.save_setting("load_seconds", round(max(5, time.time() - STATE["started"])))
        config.log(f"llama-server ready after {time.time() - STATE['started']:.0f}s on {engine.NOW['on']}")
        threading.Thread(target=_warm_up, daemon=True).start()
        threading.Thread(target=_watch, args=(STATE["proc"],), daemon=True).start()
        return True


def _back_to_normal(proc, why):
    """Image mode crashed or didn't fit in GPU memory: turn it off and start Qwen4 the normal way."""
    config.log("image mode failed (code", proc.returncode, "); switching back to normal mode")
    config.save_setting("image_mode", False)
    STATE.update(status="off", proc=None, vision=False, detail=why)
    threading.Thread(target=lambda: (time.sleep(1), start()), daemon=True).start()


_crashes = []


def _watch(proc):
    """If Qwen4 crashes, start it again by itself (image mode: go back to normal mode)."""
    code = proc.wait()
    if STATE.get("proc") is not proc:                   # stopped on purpose
        return
    if STATE.get("vision"):
        return _back_to_normal(proc, "Image mode crashed; back to normal mode")
    config.log("Qwen4 stopped by itself, code", code)
    STATE.update(status="off", proc=None, detail="Qwen4 stopped by itself")
    _crashes[:] = [t for t in _crashes if time.time() - t < 600] + [time.time()]
    if len(_crashes) == 2 and engine.step_down():       # twice in 10 minutes: give it more headroom
        config.log("the AI stopped twice; using less graphics memory from now on")
    if len(_crashes) > 3:                               # something is really wrong: don't restart forever
        STATE.update(status="error", detail="Qwen4 keeps stopping (3 restarts in 10 minutes). A message will try again.")
        return
    start()


def _kill(why):
    """Qwen4 is frozen: end it, so the next start() loads a fresh one."""
    config.log("Qwen4 is being restarted:", why)
    p = STATE.get("proc")
    STATE.update(status="off", proc=None, detail="Qwen4 stopped answering")
    try:
        if p:
            p.kill()
            p.wait(15)
        else:                                           # started outside this app run: stop it by name
            subprocess.run(["taskkill", "/IM", os.path.basename(config.LLAMA_EXE), "/F"], capture_output=True,
                           creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        config.log("couldn't end Qwen4:", type(e).__name__)


SWITCH = {"started": None, "on": False}     # image mode switch in progress (for the loading bar)


def switch_progress():
    """Loading bar for an image mode switch: None when nothing is switching. Estimates from the times measured on this PC
    (stop ~3 s, load ~25 s, warm-up ~70 s)."""
    if not SWITCH["started"]:
        return None
    el = time.time() - SWITCH["started"]
    done = STATE["status"] == "ready" and not STATE["warming"] and bool(STATE.get("vision")) == SWITCH["on"]
    if done or STATE["status"] == "error" or el > 600:
        SWITCH["started"] = None
        return None
    if STATE["status"] == "ready" and STATE["warming"]:
        step, lo, hi, span = "Warming up (you can already chat)", 35, 99, 75
        base = STATE.get("ready_at") or time.time()
        p = lo + (hi - lo) * min(1, (time.time() - base) / span)
    elif STATE["status"] == "loading":
        step, lo, hi, span = "Loading Qwen4" + (" with the image add-on" if SWITCH["on"] else ""), 8, 35, 25
        p = lo + (hi - lo) * min(1, (time.time() - (STATE.get("started") or time.time())) / span)
    else:
        step, p = "Stopping Qwen4", min(8, el * 2)
    return {"on": SWITCH["on"], "elapsed": int(el), "pct": round(min(p, 99), 1), "step": step}


def set_image_mode(on):
    """Turn image mode on/off: saves the choice and restarts Qwen4 (about a minute). Off = exactly the normal setup."""
    on = bool(on)
    if on and not config.vision_ready():
        raise ValueError("The image add-on isn't downloaded (ai/model/vision).")
    config.save_setting("image_mode", on)
    if STATE.get("vision") == on and STATE["status"] in ("ready", "loading"):
        return
    SWITCH.update(started=time.time(), on=on)
    def restart():
        stop()
        t = time.time()
        while healthy(1) and time.time() - t < 20:       # wait for the old one to let go of the port
            if time.time() - t > 3:                      # started outside this app run: stop it by name
                subprocess.run(["taskkill", "/IM", os.path.basename(config.LLAMA_EXE), "/F"], capture_output=True,
                               creationflags=NO_WINDOW)
            time.sleep(0.5)
        start()
    threading.Thread(target=restart, daemon=True).start()


def stop():
    p = STATE.get("proc")
    STATE["proc"] = None                                # tells _watch this stop is on purpose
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
            cid = self.n
        monitor.call_start(cid, purpose)
        return cid

    def _get(self, cid):
        return next((c for c in self.calls if c["id"] == cid), None)

    def tick(self, cid, thinking=False):
        with self.lock:
            c = self._get(cid)
            if c:
                c["live"] += 1
        monitor.tick(cid, thinking)

    def finish(self, cid, t=None):
        t = t or {}
        with self.lock:
            c = self._get(cid)
            if c:
                c.update(end=time.time(), prompt_n=t.get("prompt_n") or 0, gen_n=t.get("predicted_n") or c["live"],
                         prompt_ms=t.get("prompt_ms") or 0.0, gen_ms=t.get("predicted_ms") or 0.0,
                         cached_n=t.get("cache_n") or 0)
        if c:
            monitor.call_end(cid, dict(c))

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


class Dropped(RuntimeError):
    """Qwen4 stopped in the middle of an answer (crashed or froze). Asking again starts it again."""


QUIET = 40          # seconds without a single word before checking that Qwen4 is still alive
_beat = [0.0]       # last sign of life from any call


def _alive():
    """/slots is answered by the same loop that runs the model, so a frozen graphics card can't fake it (/health can)."""
    try:
        with urllib.request.urlopen(config.LLAMA_URL + "/slots", timeout=150 if STATE.get("vision") else 40) as r:
            r.read()
        return True
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


def _guard(end, resp):
    """Runs beside one call. A long silence is normal while a long text is being read; being frozen isn't."""
    while not end.wait(1):
        if time.monotonic() - _beat[0] < QUIET:
            continue
        if _alive():
            _beat[0] = time.monotonic()
        elif not end.is_set() and time.monotonic() - _beat[0] >= QUIET:
            _beat[0] = time.monotonic()                 # several calls can be waiting: only one restarts it
            _kill("frozen, no answer")
            if resp.get("r"):
                _abort(resp["r"])
            return


_chat_active = [0]
_chat_count_lock = threading.Lock()
_background = set()   # open streams of background calls (research, check-ins, memory): a chat closes them at once
# Which of Qwen4's 3 cache slots each kind of work uses. Slot 0 keeps the chat's instructions + conversation pre-read;
# if anything else used it, the next chat would have to re-read ~3,400 tokens (30-90 s). So nothing else may.
SLOTS = {"chat": 0, "warmup": 0, "research": 1, "screen": 1}   # screen reading keeps its instructions in slot 1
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
         on_text=None, on_thinking=None, tool_choice=None, control=None):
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
                     tool_choice, control)
    finally:
        with _chat_count_lock:
            _chat_active[0] -= 1
        if STATE["warming"] and not WARM["running"] and not chat_active():
            STATE["warming"] = False             # the first message finished the reading the warm-up started
            threading.Thread(target=slot_save, daemon=True).start()


def _chat(messages, tools, level, max_tokens, json_mode, temperature, purpose, on_text, on_thinking, background,
          tool_choice=None, control=None):
    level = level or config.settings().get("reasoning", "low")
    body = {"messages": messages, "stream": True, "stream_options": {"include_usage": True}, "cache_prompt": True,
            "reasoning_effort": level, "id_slot": SLOTS.get(purpose, OTHER_SLOT)}
    body.update(engine.request_extras(level))
    if tools:
        body["tools"] = tools
        if tool_choice:
            body["tool_choice"] = tool_choice          # "required": the model must call a tool this round
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if temperature is not None:
        body["temperature"] = temperature
    if purpose == "chat":
        body["stop"] = ["[done in that turn"]          # an old history label: end there, never write it over and over
    if max_tokens:
        body["max_tokens"] = max_tokens + (config.THINK_HEADROOM.get(level, 0) if max_tokens > 1 else 0)
    cid = TRACK.start(purpose)
    content, calls, fin, timings = [], {}, None, None
    end, held = threading.Event(), {}
    _beat[0] = time.monotonic()
    threading.Thread(target=_guard, args=(end, held), daemon=True).start()
    stopped = lambda: control is not None and control.get("stop")
    try:
        if background:
            with _chat_count_lock:
                if chat_active():
                    raise Preempted()
        try:
            resp = _post(body, stream=True)
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Qwen4 error {e.code}: {e.read().decode('utf-8', 'replace')[:300]}")
        except (OSError, http.client.HTTPException) as e:
            if background and chat_active():
                raise Preempted() from None
            raise Dropped(f"Qwen4 stopped answering ({type(e).__name__})") from None
        held["r"] = resp
        if control is not None:
            control["response"] = resp
            if control.get("stop"):
                _abort(resp)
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
            except (OSError, ValueError, AttributeError, http.client.HTTPException):
                break                              # cut off: sorted out below
            _beat[0] = time.monotonic()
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
            if ev.get("error"):
                err = ev["error"]
                err = str(err.get("message") if isinstance(err, dict) else err)[:300]
                config.log("Qwen4 error mid-answer:", err)
                if "compute" in err.lower():       # the graphics card failed: only a restart brings it back
                    _kill(err)
                raise Dropped(f"Qwen4 error: {err}")
            timings = ev.get("timings") or timings
            for ch in ev.get("choices") or []:
                d = ch.get("delta") or {}
                fin = ch.get("finish_reason") or fin
                if d.get("content") or d.get("reasoning_content") or d.get("tool_calls"):
                    TRACK.tick(cid, bool(d.get("reasoning_content")))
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
        if fin is None and not stopped():          # every finished answer says why it ended; this one was cut off
            if background and chat_active():       # closed by a chat: llama-server drops this request
                raise Preempted()
            raise Dropped("Qwen4 stopped in the middle of the answer")
    finally:
        end.set()
        if control is not None:
            control.pop("response", None)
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
