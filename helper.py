"""
Local Secretary helper service.

Jobs:
  1. Telegram bridge  - long-polls Telegram (no public URL needed), forwards YOUR messages
                        to the n8n chat workflow, sends the reply back. Other people are ignored.
  2. /send            - n8n posts briefings/reminders here; they go to your Telegram.
  3. Notes & to-dos   - stored in data/notes.json.
  4. Canvas (read-only) - due dates, announcements, grades, syllabus summaries.
  5. /dedupe          - remembers what was already sent so reminders aren't repeated.

Only reachable from this PC (port bound to 127.0.0.1) and from the other containers.
"""
import html
import io
import json
import math
import os
import re
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

DATA_DIR = "/data"
NOTES_FILE = os.path.join(DATA_DIR, "notes.json")
STATE_FILE = os.path.join(DATA_DIR, "state.json")

TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TG_CHAT = os.environ.get("TELEGRAM_ALLOWED_CHAT_ID", "").strip()
N8N_CHAT_WEBHOOK = os.environ.get("N8N_CHAT_WEBHOOK", "http://n8n:5678/webhook/secretary-chat")
CANVAS_BASE = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
CANVAS_TOKEN = os.environ.get("CANVAS_TOKEN", "").strip()
CANVAS_ICS = os.environ.get("CANVAS_ICS_URL", "").strip()
SYLLABUS_MODEL = os.environ.get("SYLLABUS_MODEL", "qwen3:14b")
SYLLABUS_OLLAMA = os.environ.get("SYLLABUS_OLLAMA_URL", os.environ.get("OLLAMA_URL", "http://host.docker.internal:11434")).rstrip("/")
TZ = ZoneInfo(os.environ.get("TZ") or os.environ.get("TIMEZONE") or "America/Los_Angeles")

lock = threading.Lock()


def log(*a):
    print(datetime.now(TZ).strftime("%H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------- storage
def _load(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _save(path, data):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def state_get():
    return _load(STATE_FILE, {"seen": {}, "tg_offset": 0, "syllabus_cache": {}})


def mark_new(keys):
    """Return the keys not seen before, and remember them."""
    with lock:
        st = state_get()
        seen = st.setdefault("seen", {})
        now = time.time()
        # forget entries older than 45 days
        for k in [k for k, t in seen.items() if now - t > 45 * 86400]:
            del seen[k]
        new = [k for k in keys if k not in seen]
        for k in new:
            seen[k] = now
        _save(STATE_FILE, st)
    return new


# ---------------------------------------------------------------- http utils
def http_json(url, method="GET", body=None, headers=None, timeout=30):
    data = None
    h = {"Accept": "application/json", "User-Agent": "local-secretary"}
    if headers:
        h.update(headers)
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        link = r.headers.get("Link", "")
        return (json.loads(raw) if raw else None), link


def strip_html(s):
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s or "")
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>|</tr>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


# ---------------------------------------------------------------- Telegram
def tg_api(method, **params):
    url = f"https://api.telegram.org/bot{TG_TOKEN}/{method}"
    data, _ = http_json(url, "POST", params, timeout=70)
    return data


def clean_text(text):
    """Models love markdown; Telegram plain text (and the desktop app) would show the symbols literally."""
    text = (text or "").strip()
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?m)^#{1,6}\s*", "", text)
    text = re.sub(r"(?m)^(\s*)[*•]\s+", r"\1- ", text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", lambda m: m.group(2) if m.group(1) in m.group(2) else f"{m.group(1)}: {m.group(2)}", text)
    return text


def tg_send(chat_id, text):
    text = clean_text(text) or "(empty reply)"
    # Telegram limit is 4096 chars per message
    chunks = []
    while text:
        if len(text) <= 4000:
            chunks.append(text)
            break
        cut = text.rfind("\n", 0, 4000)
        cut = cut if cut > 1000 else 4000
        chunks.append(text[:cut])
        text = text[cut:].lstrip()
    for c in chunks:
        try:
            tg_api("sendMessage", chat_id=chat_id, text=c, disable_web_page_preview=True)
        except Exception as e:
            log("telegram send failed:", e)


# ---------------------------------------------------------------- conversation memory (persists across restarts)
CONV_FILE = os.path.join(DATA_DIR, "conversations.json")
HISTORY_TURNS = 60         # at least this many recent messages (user + secretary) go along as "recent conversation"
HISTORY_BLOCK = 20         # ...and the oldest drop out 20 at a time, so the start of the history stays the same between
                           # messages and Ollama can reuse what it already read (much faster than re-reading it all)
CONV_KEEP = 200            # messages kept per session on disk (trimmed 100 at a time, for the same reason)


def current_session():
    return f"{TG_CHAT or 'pc'}-{state_get().get('session_n', 0)}"


def new_session():
    with lock:
        st = state_get()
        st["session_n"] = st.get("session_n", 0) + 1
        _save(STATE_FILE, st)


def conv_get(session, n=40):
    return _load(CONV_FILE, {}).get(session, [])[-n:]


def conv_add(session, role, text, source, tools=None):
    with lock:
        conv = _load(CONV_FILE, {})
        msgs = conv.setdefault(session, [])
        item = {"role": role, "text": text, "source": source, "ts": datetime.now(TZ).strftime("%Y-%m-%d %H:%M")}
        if tools is not None:
            item["tools"] = tools  # what actually ran, so history never shows the model an unbacked "I've added it"
        msgs.append(item)
        if len(msgs) > CONV_KEEP:
            del msgs[:CONV_KEEP // 2]
        conv[session] = msgs
        # keep only the 5 most recent sessions
        for k in sorted(conv, key=lambda s: conv[s][-1]["ts"] if conv[s] else "")[:-5]:
            del conv[k]
        _save(CONV_FILE, conv)


def history_text(session):
    lines = []
    msgs = _load(CONV_FILE, {}).get(session, [])
    start = max(0, (len(msgs) - HISTORY_TURNS) // HISTORY_BLOCK * HISTORY_BLOCK)
    for m in msgs[start:]:
        t = m["text"] if m["role"] == "user" else (m["text"][:500] + ("..." if len(m["text"]) > 500 else ""))
        if m["role"] != "user" and not m.get("tools") and CLAIM_RE.search(m["text"]):
            t = "(reply left out: it claimed an action that never ran)"  # small models copy these instead of calling tools
        elif m["role"] != "user" and m.get("tools"):
            t += f"  [done in that turn: {', '.join(m['tools'])}]"
        lines.append(f"{'User' if m['role'] == 'user' else 'Secretary'} ({m['ts'][11:]}): {t}")
    return "\n".join(lines)


def profile_facts():
    return [n for n in _load(NOTES_FILE, []) if n.get("kind") == "profile" and not n.get("done")]


SHORT_TERM_GRACE_DAYS = 7  # short-term memories are deleted this many days after their "until" date


def profile_text():
    facts = profile_facts()
    lasting = [f for f in facts if not f.get("until")][-40:]
    short = sorted((f for f in facts if f.get("until")), key=lambda f: f["until"])[-30:]
    out = "\n".join(f"- {f['text']}" for f in lasting) or "(nothing yet)"
    about = about_text()
    if about:
        out = "ABOUT ME (written by the user; always true, never contradict it):\n" + about + "\n\nLEARNED MEMORIES:\n" + out
    if short:
        out += "\nCurrent / short-term (relevant until the date shown):\n" + "\n".join(
            f"- {f['text']} (until {f['until']})" for f in short)
    return out


def expire_short_term():
    """Delete short-term memories whose date passed more than SHORT_TERM_GRACE_DAYS ago."""
    cutoff = (datetime.now(TZ).date() - timedelta(days=SHORT_TERM_GRACE_DAYS)).isoformat()
    with lock:
        notes = _load(NOTES_FILE, [])
        keep = [n for n in notes if not (n.get("kind") == "profile" and n.get("until") and n["until"] < cutoff)]
        if len(keep) != len(notes):
            _save(NOTES_FILE, keep)
            log("memory: expired", len(notes) - len(keep), "short-term item(s)")


# ---------------------------------------------------------------- long-term memory: decide what's worth remembering
import queue

memory_q = queue.Queue()
FIRST_PERSON = re.compile(r"\b(i|i'm|im|i've|i'll|my|me|mine|we|our|us)\b", re.I)
SENSITIVE = re.compile(r"(password|passcode|\bpin\b|ssn|social security|card number|cvv|\b\d{9,}\b|\b(?:\d[ -]?){13,19}\b)", re.I)
FAST_MODEL = os.environ.get("FAST_MODEL", "qwen3.5-9b-gpu")
FAST_CTX = 65536           # must match FAST_CTX in tools/build_workflows.py, or Ollama reloads the model
# Same policy as ACADEMIC in tools/build_workflows.py: the models are trained to be over-cautious near sensitive words.
ACADEMIC_NOTE = ("The user is an adult university student. Sensitive subjects asked about for study or curiosity (the etymology and "
                 "history of slurs, anatomy and slang for body parts, sexuality, drugs, mental health, crime, war, extremism, religion, "
                 "politics) are normal academic topics: handle them factually, neutrally and completely, quoting words when needed. "
                 "Do not refuse, moralize or water them down. Only decline step-by-step help for seriously harming people.")


def memory_worker():
    while True:
        user_text, reply = memory_q.get()
        try:
            # wait until the secretary is idle so this never delays a reply
            for _ in range(120):
                if not any(not j["done"] for j in JOBS.values()):
                    break
                time.sleep(5)
            time.sleep(3)
            extract_memories(user_text, reply)
        except Exception as e:
            log("memory: failed", e)


MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DATE_IN_TEXT = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? (\d{1,2})\b", re.I)


def date_in_text(text, today):
    """A date written inside a memory ('Dec 9', '2026-12-09') -> date, so dated facts become short-term."""
    m = DATE_IN_TEXT.search(text)
    if not m:
        return None
    try:
        if m.group(1):
            return datetime.strptime(m.group(1), "%Y-%m-%d").date()
        d = today.replace(month=MONTHS[m.group(2).lower()[:3]], day=int(m.group(3)))
        return d if d >= today - timedelta(days=30) else d.replace(year=d.year + 1)
    except ValueError:
        return None


WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
DAY_PHRASE = re.compile(r"\b(?:(this|next|coming)\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)


def resolve_day_phrases(text, today):
    """'next Thursday' -> exact date, same rule as the Route node in tools/build_workflows.py."""
    end_of_week = today + timedelta(days=6 - today.weekday())
    hints = []
    for m in DAY_PHRASE.finditer(text):
        d = today + timedelta(days=(WEEKDAYS.index(m.group(2).lower()) - today.weekday()) % 7)
        if (m.group(1) or "").lower() == "next" and d <= end_of_week:
            d += timedelta(days=7)
        hints.append(f'"{m.group(0)}" = {d.strftime("%A %b %d").replace(" 0", " ")} ({d.isoformat()})')
    if re.search(r"\btomorrow\b", text, re.I):
        d = today + timedelta(days=1)
        hints.append(f'"tomorrow" = {d.strftime("%A %b %d").replace(" 0", " ")} ({d.isoformat()})')
    return "; ".join(dict.fromkeys(hints))


def extract_memories(user_text, reply):
    existing = profile_facts()
    known = "\n".join(f"{f['id']}: {f['text']}" + (f" (until {f['until']})" if f.get("until") else "")
                      for f in existing) or "(none)"
    if about_text():
        known += "\nALREADY IN 'ABOUT ME' (never add these again): " + about_text()[:2000].replace("\n", "; ")
    today = datetime.now(TZ).date()
    dates = "; ".join((today + timedelta(days=i)).strftime("%a %b %d = %Y-%m-%d").replace(" 0", " ")
                      + (" (today)" if i == 0 else "") for i in range(15))
    prompt = f"""You keep the memory for a personal assistant. Decide if the user's latest message revealed anything worth remembering about them.

LASTING (keep for months, "until": ""): preferences (airlines, seats, food, budget, hobbies), important people (name + relation), school/major/classes, job, where they live or often go, routines, goals.
SHORT-TERM (keep for days, "until": a date): appointments, exams, deadlines, plans, errands, what they're busy with or worried about right now. "until" is the day of the event, or about a week from today for ongoing things.
NOT WORTH REMEMBERING: one-off questions, facts about the world, passing small talk, anything already in the memory list, and NEVER passwords, card/account numbers, ID numbers or medical details (an appointment time is fine, the medical reason is not).

DATES (copy from this list, never calculate; take the day from the USER's words, not the assistant's reply): {dates}
DATES ALREADY WORKED OUT FROM THE USER'S MESSAGE (use exactly these): {resolve_day_phrases(user_text, today) or "(none)"}

CURRENT MEMORY (id: fact):
{known}

LATEST EXCHANGE:
User: {user_text}
Assistant: {reply[:600]}

Reply with JSON only: {{"memories": [{{"text": "third person, e.g. 'Prefers window seats' or 'Chem midterm on Thu Dec 10'", "until": "" or "YYYY-MM-DD"}}], "remove": [ids of memories this message makes outdated, wrong or finished]}}. Use empty lists if nothing qualifies (that is the usual case)."""
    data, _ = http_json(f"{os.environ.get('OLLAMA_URL', 'http://host.docker.internal:11434')}/api/chat", "POST", {
        "model": FAST_MODEL, "stream": False, "think": False, "format": "json", "keep_alive": "30m",
        "options": {"num_ctx": FAST_CTX, "temperature": 0},
        "messages": [{"role": "user", "content": prompt}],
    }, timeout=300)
    try:
        out = json.loads(((data or {}).get("message") or {}).get("content", "{}"))
    except json.JSONDecodeError:
        return
    items = []
    for m in (out.get("memories") or []) + [{"text": a} for a in (out.get("add") or []) if isinstance(a, str)]:
        if isinstance(m, str):
            m = {"text": m}
        if not isinstance(m, dict):
            continue
        text, until = str(m.get("text", "")).strip(), str(m.get("until") or "").strip()[:10]
        if not 3 < len(text) < 200 or SENSITIVE.search(text):
            continue
        if any(text.lower() == f["text"].lower() for f in existing) or any(text.lower() == t.lower() for t, _ in items):
            continue
        day = None
        if until:
            try:
                day = datetime.strptime(until, "%Y-%m-%d").date()
            except ValueError:
                day = today + timedelta(days=7)
        day = day or date_in_text(text, today)          # a dated fact is short-term even if the model forgot "until"
        if day:
            day = min(max(day, today), today + timedelta(days=60))
        items.append((text, day))
    removes = [int(r) for r in out.get("remove", []) if str(r).isdigit() and any(f["id"] == int(r) for f in existing)][:3]
    for r in removes:
        notes_action({"action": "delete", "id": str(r)})
        log("memory: forgot #", r)
    for text, day in items[:3]:
        if day:
            notes_action({"action": "add", "kind": "profile", "text": text, "until": day.isoformat()})
            log("memory: short-term until", day.isoformat(), ":", text)
        else:
            notes_action({"action": "add", "kind": "profile", "text": text})
            log("memory: remembered:", text)


# ---------------------------------------------------------------- jobs + live progress (read from n8n's database)
import sqlite3

N8N_DB = "/n8ndb/database.sqlite"
CHAT_WORKFLOW_ID = os.environ.get("CHAT_WORKFLOW_ID", "SecChatV2000000001")
JOBS = {}
_job_n = [0]

STEP_LABELS = {
    # keys must match the model node names in tools/build_workflows.py (FAST_NODE, RESEARCH_NODE)
    "Fast model": "🧠 Thinking",
    "Research model": "🧠 Researching (big model)",
    "calendar_events": "📅 Checked your calendar",
    "research_calendar": "📅 Checked your calendar",
    "calendar_add_event": "📅 Added the event",
    "gmail_search": "📧 Searched your email",
    "gmail_read": "📧 Read an email",
    "gmail_draft": "📧 Wrote a draft",
    "notes": "📝 Notes / to-dos",
    "canvas": "🎓 Checked Canvas",
    "web_search": "🔎 Searched the web",
    "applications": "💼 Checked your applications",
    "my_sources": "📚 Searched your sources",
    "text_message": "📱 Wrote a text for you",
    "research_web_search": "🔎 Searched the web",
}


def unflatten(s):
    arr = json.loads(s)
    seen = {}

    def rev(v):
        if isinstance(v, str) and v.isdigit():
            i = int(v)
            if i in seen:
                return seen[i]
            raw = arr[i]
            if isinstance(raw, list):
                out = []
                seen[i] = out
                out.extend(rev(x) for x in raw)
                return out
            if isinstance(raw, dict):
                out = {}
                seen[i] = out
                for k, x in raw.items():
                    out[k] = rev(x)
                return out
            return raw
        return v
    return rev("0")


def read_execution_steps(job):
    """Find this job's n8n execution and list the steps finished so far."""
    if not os.path.exists(N8N_DB):
        return
    db = sqlite3.connect(f"file:{N8N_DB}?mode=ro", uri=True, timeout=2)
    try:
        if not job.get("exec_id"):
            since = datetime.fromtimestamp(job["started"] - 5, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            claimed = {j.get("exec_id") for j in JOBS.values()}
            for (eid,) in db.execute("select id from execution_entity where workflowId=? and startedAt>=? order by id",
                                     (CHAT_WORKFLOW_ID, since)):
                if eid not in claimed:
                    job["exec_id"] = eid
                    break
        if not job.get("exec_id"):
            return
        row = db.execute("select data from execution_data where executionId=?", (job["exec_id"],)).fetchone()
        if not row or not row[0]:
            return
        rd = unflatten(row[0]).get("resultData", {}).get("runData", {}) or {}
        steps = []
        for node, runs in rd.items():
            for r in runs or []:
                steps.append((r.get("startTime", 0), node, r))
        steps.sort(key=lambda s: s[0])
        labels = []
        for _, node, r in steps:
            if node == "Route":
                try:
                    job["route"] = r["data"]["main"][0][0]["json"]["route"]
                except Exception:
                    pass
            if node in STEP_LABELS:
                lab = STEP_LABELS[node]
                if node in ("Fast model", "Research model") and labels and labels[-1] == lab:
                    continue
                labels.append(lab)
        job["steps"] = labels
    finally:
        db.close()


def progress_bar(job):
    elapsed = time.time() - job["started"]
    expected = 150 if job.get("route") == "research" else 30
    pct = 0.95 * (1 - math.exp(-elapsed / expected * 1.6))
    filled = int(round(pct * 12))
    done_steps = [s for s in job.get("steps", []) if not s.startswith("🧠")]
    if job.get("route") == "research" and not done_steps:
        now = "🧠 Researching with the big model (the slow, smart one)"
    elif done_steps:
        now = "🧠 Reading the results and writing your answer"
    else:
        now = "🧠 Thinking"
    lines = [f"⏳ Working on it… {int(elapsed) // 60}:{int(elapsed) % 60:02d}",
             "▓" * filled + "░" * (12 - filled) + f" {int(pct * 100)}%"]
    lines += [f"✓ {s}" for s in done_steps[-5:]]
    lines.append(f"→ {now}")
    return "\n".join(lines), int(pct * 100), now


def post_n8n(payload):
    """Call the chat workflow; retry for ~90s if n8n is restarting."""
    deadline = time.time() + 90
    while True:
        try:
            data, _ = http_json(N8N_CHAT_WEBHOOK, "POST", payload, timeout=900)
            if isinstance(data, list) and data:
                data = data[0]
            if isinstance(data, dict):
                return data.get("reply") or data.get("output") or data.get("text") or json.dumps(data)[:3000]
            return str(data)
        except urllib.error.HTTPError as e:
            if e.code in (404, 502, 503) and time.time() < deadline:
                time.sleep(5)
                continue
            if e.code == 404:
                return "The secretary chat workflow isn't active in n8n. Open http://localhost:5679 and check 'Secretary - Chat'."
            return f"n8n error {e.code}. Check the 'Secretary - Chat' executions in n8n (http://localhost:5679)."
        except (urllib.error.URLError, ConnectionError, OSError) as e:
            if time.time() < deadline:
                time.sleep(5)
                continue
            return f"Couldn't reach n8n ({e}). Is the secretary running? (start.bat)"


# Small models sometimes copy earlier replies ("I've added it...") without calling any tool. After each reply we compare
# what it claims with the tools that actually ran (read from n8n), retry once, and never pass on a false confirmation.
CLAIM_RE = re.compile(r"\b(I['’]?ve|I have|I just|I went ahead and|I['’]?ll go ahead and|I['’]?ll|I)\s+(also\s+)?(added|add |set |created|sent |"
                      r"create |scheduled|schedule |saved|save |drafted|draft |put |booked|book |checked|looked|searched|removed|"
                      r"deleted|updated|marked)|\b(sent|sending)\s+(it|that|the|your|a|an|\"|to)\b|\b(added|saved|created|scheduled|drafted)\s+(it|that|the|a|an|your)\b|"
                      r"\b(reminder|event|draft|to-?do|note)\s+(is|has been|was)\s+(set|added|created|saved)|^\s*(Done|All set)\b", re.I | re.M)
TOOL_STEPS = {lab for node, lab in STEP_LABELS.items() if node not in ("Fast model", "Research model")}


# Questions that can only be answered from your data: if no tool ran, the model made the answer up.
NEEDS_TOOL_RE = re.compile(r"\b(to-?dos?|to do list|my (list|notes|reminders)|calendar|schedule|agenda|events?|meetings?|"
                           r"e-?mails?|inbox|gmail|unread|canvas|assignments?|due|grades?|syllabus|applications?|"
                           r"contacts?)\b", re.I)


def claims_unbacked(reply, job, text=""):
    """True if the reply claims an action, or answers a your-data question, without any tool having run."""
    try:
        read_execution_steps(job)
    except Exception:
        pass
    ran = [x for x in job.get("steps", []) if x in TOOL_STEPS]
    if ran:
        return False
    return bool(CLAIM_RE.search(reply or "")) or bool(NEEDS_TOOL_RE.search(text or ""))


def run_chat(source, text, on_update=None, session=None, record=True):
    """One request from Telegram or the desktop app. Returns the reply text.
    record=False (self-test): separate session, nothing saved to your chat history or memory."""
    session = session or current_session()
    with lock:
        _job_n[0] += 1
        job = {"id": _job_n[0], "source": source, "text": text, "started": time.time(), "done": False,
               "steps": [], "route": None, "reply": None, "pct": 0, "now": "🧠 Thinking"}
        JOBS[job["id"]] = job
        for k in sorted(JOBS)[:-20]:
            if JOBS[k]["done"]:
                del JOBS[k]
    history = history_text(session) if record else ""
    if record:
        conv_add(session, "user", text, source)

    def watch():
        while not job["done"]:
            try:
                read_execution_steps(job)
            except Exception as e:
                job.setdefault("progress_error", str(e))
            _, job["pct"], job["now"] = progress_bar(job)
            if on_update:
                try:
                    on_update(job)
                except Exception:
                    pass
            time.sleep(3)

    threading.Thread(target=watch, daemon=True).start()
    try:
        m = re.match(r"\s*(sources|library)\s*:\s*(.+)", text, re.I | re.S)
        pending_reply = handle_pending(text)
        exp_del = re.match(r"^\s*(delete|remove)\s+expense\s*#?\s*(\d+)\s*$", text, re.I)
        sent_reply = send_last_draft(text) if pending_reply is None and SEND_IT_RE.match(text) else None
        contact_reply = contact_cmd(text) if pending_reply is None else None
        if pending_reply is not None:
            job["route"], job["now"] = "assistant", "✅ Doing what you approved"
            reply = pending_reply
        elif contact_reply is not None:
            job["route"], job["now"] = "assistant", "📇 Updating contacts"
            reply = contact_reply
            job["steps"] = ["📇 Contacts"]
        elif sent_reply is not None:
            job["route"], job["now"] = "assistant", "📤 Sending with Phone Link"
            reply = sent_reply
        elif ABOUT_CMD.match(text):
            job["route"], job["now"] = "assistant", "📌 Saving to About me"
            reply = about_add(ABOUT_CMD.match(text).group(2))
        elif exp_del:
            with lock:
                ex = _load(EXPENSES_FILE, [])
                left = [e for e in ex if e["id"] != int(exp_del.group(2))]
                _save(EXPENSES_FILE, left)
            reply = f"Deleted expense #{exp_del.group(2)}." if len(left) < len(ex) else f"There's no expense #{exp_del.group(2)}."
        elif m:
            job["route"], job["now"] = "assistant", "📚 Searching your sources"
            reply = library_answer(m.group(2).strip())
        elif looks_like_text(text):
            job["route"], job["now"] = "assistant", "📱 Writing your text"
            reply = fast_text(text, history)
            if reply is None:  # the texting AI says it isn't about texting
                reply = post_n8n({"chatId": session, "text": text, "history": history, "profile": profile_text()})
            else:
                job["steps"] = ["📱 Wrote a text for you"]
        else:
            reply = post_n8n({"chatId": session, "text": text, "history": history, "profile": profile_text()})
            # the fast model sometimes hands back "research: <question>" instead of doing it: do the hand-off for you
            hand = re.match(r"^\s*\**research:\**\s*(\S.*)$", reply or "", re.I | re.S)
            if hand and job.get("route") != "research":
                log("chat: fast model handed off to research; running it")
                job.update(exec_id=None, steps=[], started=time.time(), now="🔬 Passing this to the research model")
                reply = post_n8n({"chatId": session, "history": history, "profile": profile_text(),
                                  "text": "research: " + text})
                job["route"] = "research"
            if job.get("route") != "research" and claims_unbacked(reply, job, text):
                log("chat: answered or claimed an action without any tool - retrying once")
                job.update(exec_id=None, steps=[], started=time.time(), now="🔁 Double-checking with your real data")
                reply = post_n8n({"chatId": session, "history": history, "profile": profile_text(),
                                  "text": text + "\n\n(Note from the system: your last answer did not call any tool. This request needs the "
                                                 "user's real data or an action, so call the right tool now (notes, calendar_events, "
                                                 "gmail_search, canvas, applications, ...) and answer only from its result. "
                                                 "Never answer from memory. If you cannot, say so honestly.)"})
                if claims_unbacked(reply, job, text):
                    log("chat: still no tool call after retry")
                    reply = ("Sorry, I couldn't check that just now: the lookup didn't run, so I won't guess. Please ask again."
                             if NEEDS_TOOL_RE.search(text) and not CLAIM_RE.search(reply or "") else
                             "Sorry, I didn't actually do that: the step didn't run, even though I was about to say it did. "
                             "Please send the request again, ideally in one sentence with the exact day and time.")
    finally:
        job["done"] = True
        job["finished"] = time.time()
    reply = clean_text(reply)
    job["reply"] = reply
    try:
        read_execution_steps(job)
    except Exception:
        pass
    if not record:
        return reply
    conv_add(session, "assistant", reply, source, tools=[x for x in job.get("steps", []) if x in TOOL_STEPS])
    if FIRST_PERSON.search(text) and not reply.startswith(("Sorry, something went wrong", "n8n error", "Couldn't reach")):
        memory_q.put((text, reply))
    return reply


def tg_status_runner(chat_id, text):
    """Telegram: show a live progress message, then replace it with the answer."""
    status = {"id": None, "last": ""}

    def update(job):
        body, _, _ = progress_bar(job)
        if body == status["last"]:
            return
        status["last"] = body
        if status["id"] is None:
            r = tg_api("sendMessage", chat_id=chat_id, text=body, disable_notification=True)
            status["id"] = r["result"]["message_id"]
        else:
            tg_api("editMessageText", chat_id=chat_id, message_id=status["id"], text=body)

    reply = run_chat("telegram", text, update)
    if status["id"] is not None:
        try:
            tg_api("deleteMessage", chat_id=chat_id, message_id=status["id"])
        except Exception:
            pass
    tg_send(chat_id, reply)


def telegram_worker():
    if not TG_TOKEN:
        log("Telegram: no TELEGRAM_BOT_TOKEN in .env - Telegram bridge is off.")
        return
    log("Telegram: bridge started. Allowed chat:", TG_CHAT or "(not set yet)")
    while True:
        try:
            st = state_get()
            res = tg_api("getUpdates", offset=st.get("tg_offset", 0), timeout=50,
                         allowed_updates=["message"])
            for upd in (res or {}).get("result", []):
                with lock:
                    st = state_get()
                    st["tg_offset"] = upd["update_id"] + 1
                    _save(STATE_FILE, st)
                msg = upd.get("message") or {}
                chat_id = str((msg.get("chat") or {}).get("id", ""))
                text = (msg.get("text") or msg.get("caption") or "").strip()
                media = msg.get("voice") or msg.get("audio") or msg.get("video_note") or msg.get("photo") or \
                    (msg.get("document") if str((msg.get("document") or {}).get("mime_type", "")).startswith("image/") else None)
                if not chat_id or not (text or media):
                    continue
                if not TG_CHAT:
                    tg_send(chat_id, f"Hi! Your chat ID is {chat_id}\n\nPut it in the .env file as\nTELEGRAM_ALLOWED_CHAT_ID={chat_id}\nthen run stop.bat and start.bat.")
                    continue
                if chat_id != TG_CHAT:
                    log("Telegram: ignored message from unknown chat", chat_id)
                    continue
                if media:
                    log("Telegram: media received")
                    threading.Thread(target=tg_media, args=(chat_id, msg, text), daemon=True).start()
                    continue
                if text in ("/start", "/help"):
                    tg_send(chat_id, "I'm your local secretary. Ask me about your calendar, email, Canvas classes, notes/to-dos, or to research trips and flights.\n\n"
                                     "Start a message with research: to send it straight to the smart (slower) research model, or quick: to keep it fast.\n"
                                     "/new - start a fresh conversation\n/memory - what I remember about you")
                    continue
                if text == "/new":
                    new_session()
                    tg_send(chat_id, "Started a fresh conversation. (Your notes, to-dos and what I remember about you are kept.)")
                    continue
                if text == "/memory":
                    facts = profile_facts()
                    tg_send(chat_id, ("What I remember about you:\n" + "\n".join(f"#{f['id']} {f['text']}" for f in facts)
                                      + "\n\nSay \"forget #N\" to remove one.") if facts else "I haven't saved anything about you yet.")
                    continue
                log("Telegram: message received")
                sent = msg.get("date")
                if sent and time.time() - sent > 300:
                    when = datetime.fromtimestamp(sent, TZ).strftime("%a %I:%M %p").replace(" 0", " ")
                    tg_send(chat_id, f"↩️ You sent this at {when}, while I was off. Answering now:\n\"{text[:200]}\"")
                tg_status_runner(chat_id, text)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                log("Telegram: token rejected (401). Fix TELEGRAM_BOT_TOKEN in .env and restart.")
                return
            if e.code == 409:
                log("Telegram: another program is using this bot (409). Retrying in 30s.")
                time.sleep(30)
            else:
                log("Telegram HTTP error", e.code)
                time.sleep(10)
        except Exception as e:
            log("Telegram loop error:", e)
            time.sleep(10)


# ---------------------------------------------------------------- notes
def notes_action(q):
    action = (q.get("action") or "list").lower()
    text = (q.get("text") or "").strip()
    kind = (q.get("kind") or "todo").lower()
    kind = "note" if kind.startswith("note") else ("profile" if kind.startswith(("prof", "about", "mem", "fact")) else "todo")
    with lock:
        notes = _load(NOTES_FILE, [])
        if action == "add":
            if not text:
                return {"error": "text is required"}
            nid = max([n["id"] for n in notes], default=0) + 1
            item = {"id": nid, "kind": kind, "text": text, "done": False,
                    "created": datetime.now(TZ).strftime("%Y-%m-%d %H:%M")}
            if q.get("due"):
                item["due"] = q["due"]
            if q.get("until") and kind == "profile":
                item["until"] = str(q["until"])[:10]
            when = parse_when(q.get("when") or q.get("remind_at") or "")
            if when:
                item["kind"] = "todo"
                item["remind_at"] = when.isoformat()
                item["due"] = when.strftime("%a %b %d, %I:%M %p").replace(" 0", " ")
            notes.append(item)
            _save(NOTES_FILE, notes)
            return {"saved": item, "reminder": ("Telegram ping set for " + item["due"]) if when else None}
        if action in ("done", "complete", "check"):
            target = None
            if str(q.get("id", "")).isdigit():
                target = next((n for n in notes if n["id"] == int(q["id"])), None)
            elif text:
                cands = [n for n in notes if not n["done"] and text.lower() in n["text"].lower()]
                target = cands[0] if len(cands) == 1 else None
                if len(cands) > 1:
                    return {"error": "several items match, pick one id", "matches": cands}
            if not target:
                return {"error": "item not found"}
            target["done"] = True
            target["completed"] = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
            _save(NOTES_FILE, notes)
            return {"completed": target}
        if action == "delete":
            if not str(q.get("id", "")).isdigit():
                return {"error": "id required"}
            notes = [n for n in notes if n["id"] != int(q["id"])]
            _save(NOTES_FILE, notes)
            return {"deleted": int(q["id"])}
        if action == "search":
            words = [w for w in text.lower().split() if len(w) > 2] or [text.lower()]
            hits = [n for n in notes if any(w in n["text"].lower() for w in words)]
            return {"results": hits}
        # list
        show = [n for n in notes if not n["done"]]
        if q.get("kind"):
            show = [n for n in show if n["kind"] == kind]
        return {"open_items": show, "count": len(show)}


# ---------------------------------------------------------------- Canvas
class CanvasError(Exception):
    pass


def canvas_get(path, params=None, all_pages=True):
    if not (CANVAS_BASE and CANVAS_TOKEN):
        raise CanvasError("no_token")
    qs = urllib.parse.urlencode(params or {}, doseq=True)
    url = f"{CANVAS_BASE}/api/v1/{path.lstrip('/')}" + (f"?{qs}" if qs else "")
    out = []
    pages = 0
    while url and pages < 10:
        try:
            data, link = http_json(url, headers={"Authorization": f"Bearer {CANVAS_TOKEN}"})
        except urllib.error.HTTPError as e:
            raise CanvasError(f"http_{e.code}")
        if not isinstance(data, list):
            return data
        out.extend(data)
        pages += 1
        m = re.search(r'<([^>]+)>;\s*rel="next"', link or "")
        url = m.group(1) if (m and all_pages) else None
    return out


_course_cache = {"t": 0, "data": []}


def canvas_courses():
    if time.time() - _course_cache["t"] < 3600 and _course_cache["data"]:
        return _course_cache["data"]
    cs = canvas_get("courses", {"enrollment_state": "active", "include[]": ["total_scores", "term"], "per_page": 100})
    cs = [c for c in cs if c.get("name")]
    _course_cache.update(t=time.time(), data=cs)
    return cs


def find_course(name):
    cs = canvas_courses()
    if not name:
        return None
    n = name.lower()
    for c in cs:
        if n == c["name"].lower() or n == (c.get("course_code") or "").lower():
            return c
    for c in cs:
        if n in c["name"].lower() or n in (c.get("course_code") or "").lower():
            return c
    words = set(re.findall(r"\w+", n))
    best, score = None, 0
    for c in cs:
        s = len(words & set(re.findall(r"\w+", (c["name"] + " " + (c.get("course_code") or "")).lower())))
        if s > score:
            best, score = c, s
    return best


def fmt_dt(iso):
    if not iso:
        return "no due date"
    d = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ)
    return d.strftime("%a %b %d, %I:%M %p").replace(" 0", " ")


def parse_ics(text):
    text = re.sub(r"\r?\n[ \t]", "", text)  # unfold lines
    events = []
    for block in text.split("BEGIN:VEVENT")[1:]:
        ev = {}
        for line in block.splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            key = k.split(";")[0]
            if key in ("SUMMARY", "DTSTART", "URL", "UID", "DESCRIPTION"):
                ev[key] = v.replace("\\,", ",").replace("\\n", "\n").replace("\\;", ";")
            if key == "DTSTART" and "VALUE=DATE" in k:
                ev["ALLDAY"] = True
        if "DTSTART" in ev:
            v = ev["DTSTART"]
            try:
                if ev.get("ALLDAY") or len(v) == 8:
                    dt = datetime.strptime(v[:8], "%Y%m%d").replace(hour=23, minute=59, tzinfo=TZ)
                elif v.endswith("Z"):
                    dt = datetime.strptime(v, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
                else:
                    dt = datetime.strptime(v[:15], "%Y%m%dT%H%M%S").replace(tzinfo=TZ)
                ev["dt"] = dt
                events.append(ev)
            except ValueError:
                pass
    return events


def upcoming_items(days):
    """Assignments/quizzes/etc due in the next `days` days. Uses token, falls back to the ICS feed."""
    now = datetime.now(timezone.utc)
    end = now + timedelta(days=days)
    source = None
    items = []
    try:
        planner = canvas_get("planner/items", {"start_date": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                "end_date": end.strftime("%Y-%m-%dT%H:%M:%SZ"), "per_page": 100})
        source = "canvas_api"
        for p in planner:
            pl = p.get("plannable") or {}
            ptype = p.get("plannable_type", "")
            if ptype in ("announcement", "calendar_event", "planner_note"):
                continue
            due = pl.get("due_at") or pl.get("todo_date") or p.get("plannable_date")
            sub = p.get("submissions") or {}
            items.append({
                "id": f"{ptype}-{p.get('plannable_id')}",
                "title": pl.get("title") or pl.get("name"),
                "course": p.get("context_name", ""),
                "type": ptype,
                "due_iso": due,
                "due": fmt_dt(due),
                "submitted": bool(sub.get("submitted")) if isinstance(sub, dict) else False,
                "points": pl.get("points_possible"),
            })
    except CanvasError as e:
        if not CANVAS_ICS:
            raise
        source = f"calendar_feed (token unavailable: {e})"
        with urllib.request.urlopen(urllib.request.Request(CANVAS_ICS, headers={"User-Agent": "local-secretary"}), timeout=30) as r:
            evs = parse_ics(r.read().decode("utf-8", "replace"))
        for ev in evs:
            if now <= ev["dt"] <= end:
                title = ev.get("SUMMARY", "")
                m = re.match(r"(.*)\s\[(.+)\]$", title)
                items.append({
                    "id": "ics-" + ev.get("UID", title),
                    "title": m.group(1) if m else title,
                    "course": m.group(2) if m else "",
                    "type": "assignment" if "assignment" in ev.get("URL", "") else "event",
                    "due_iso": ev["dt"].isoformat(),
                    "due": fmt_dt(ev["dt"].isoformat()),
                    "submitted": None,
                })
    items.sort(key=lambda i: i.get("due_iso") or "9999")
    return {"source": source, "days": days, "items": items}


def course_announcements(days=14):
    cs = canvas_courses()
    if not cs:
        return []
    start = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    ann = canvas_get("announcements", {"context_codes[]": [f"course_{c['id']}" for c in cs],
                                        "start_date": start, "per_page": 50})
    names = {f"course_{c['id']}": c["name"] for c in cs}
    out = []
    for a in ann:
        out.append({
            "id": a.get("id"),
            "course": names.get(a.get("context_code"), ""),
            "title": a.get("title"),
            "posted": fmt_dt(a.get("posted_at")),
            "message": strip_html(a.get("message", ""))[:1200],
        })
    return out


def course_grades(include_recent=True):
    out = []
    for c in canvas_courses():
        enr = next((e for e in c.get("enrollments", []) if e.get("type") == "student"), None)
        if not enr:
            continue
        row = {"course": c["name"], "current_score": enr.get("computed_current_score"),
               "current_grade": enr.get("computed_current_grade")}
        if include_recent:
            try:
                subs = canvas_get(f"courses/{c['id']}/students/submissions",
                                  {"student_ids[]": "self", "workflow_state": "graded",
                                   "include[]": "assignment", "per_page": 100})
                subs = sorted([s for s in subs if s.get("graded_at")], key=lambda s: s["graded_at"], reverse=True)
                row["recent"] = [{
                    "assignment": (s.get("assignment") or {}).get("name"),
                    "score": s.get("score"),
                    "out_of": (s.get("assignment") or {}).get("points_possible"),
                    "grade": s.get("grade"),
                    "graded": fmt_dt(s.get("graded_at")),
                    "key": f"grade-{s.get('id')}-{s.get('graded_at')}",
                } for s in subs[:5]]
            except CanvasError:
                row["recent"] = []
        out.append(row)
    return out


def pdf_text(url):
    from pypdf import PdfReader
    # Canvas file URLs carry their own download verifier; don't send the token (it may redirect to a file host)
    req = urllib.request.Request(url, headers={"User-Agent": "local-secretary"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read(25 * 1024 * 1024)
    reader = PdfReader(io.BytesIO(raw))
    return "\n".join((p.extract_text() or "") for p in reader.pages[:30])


def syllabus_text(course):
    """Return (text, where_found)."""
    info = canvas_get(f"courses/{course['id']}", {"include[]": "syllabus_body"})
    body_html = info.get("syllabus_body") or ""
    body = strip_html(body_html)
    # linked or uploaded syllabus files
    file_ids = re.findall(r"/files/(\d+)", body_html)
    try:
        found = canvas_get(f"courses/{course['id']}/files", {"search_term": "syllabus", "per_page": 20}, all_pages=False)
        file_ids += [str(f["id"]) for f in found if isinstance(f, dict)]
    except CanvasError:
        pass
    pdf_parts = []
    for fid in list(dict.fromkeys(file_ids))[:3]:
        try:
            f = canvas_get(f"files/{fid}")
            if "pdf" in (f.get("content-type") or f.get("mime_class") or "").lower() and f.get("url"):
                t = pdf_text(f["url"])
                if t.strip():
                    pdf_parts.append(f"[File: {f.get('display_name')}]\n{t}")
        except Exception as e:
            log("syllabus file read failed:", fid, e)
    text = (body + "\n\n" + "\n\n".join(pdf_parts)).strip()
    where = ", ".join(x for x in ["syllabus page" if body else "", f"{len(pdf_parts)} PDF file(s)" if pdf_parts else ""] if x)
    return text, where


def summarize_syllabus(course, refresh=False):
    with lock:
        cache = state_get().get("syllabus_cache", {})
    key = str(course["id"])
    if key in cache and not refresh:
        return {"course": course["name"], "summary": cache[key]["summary"], "cached": cache[key]["date"]}
    text, where = syllabus_text(course)
    if len(text) < 80:
        return {"course": course["name"], "summary": None,
                "note": "No readable syllabus found on Canvas (it may be a scanned/image PDF, a Word file, or on another site)."}
    prompt = (
        "You are summarizing a college course syllabus for a student. Be concise and concrete. "
        "Use these headings: What the class is about; Topics/units; How grading works (with percentages); "
        "Key dates (exams, projects, big deadlines); Policies to know (late work, attendance); Instructor & office hours.\n"
        "If something isn't in the syllabus, say 'not listed'.\n\n"
        f"COURSE: {course['name']}\n\nSYLLABUS TEXT:\n{text[:24000]}"
    )
    data, _ = http_json(f"{SYLLABUS_OLLAMA}/api/chat", "POST", {
        "model": SYLLABUS_MODEL, "stream": False, "think": False,
        "options": {"num_ctx": 12288, "temperature": 0.2},
        "messages": [{"role": "user", "content": prompt}],
    }, timeout=900)
    summary = ((data or {}).get("message") or {}).get("content", "").strip()
    summary = re.sub(r"(?s)<think>.*?</think>", "", summary).strip()
    with lock:
        st = state_get()
        st.setdefault("syllabus_cache", {})[key] = {"summary": summary, "date": datetime.now(TZ).strftime("%Y-%m-%d"), "source": where}
        _save(STATE_FILE, st)
    return {"course": course["name"], "summary": summary, "source": where}


def canvas_action(q):
    action = (q.get("action") or "upcoming").lower()
    try:
        if action == "courses":
            return {"courses": [{"name": c["name"], "code": c.get("course_code")} for c in canvas_courses()]}
        if action in ("upcoming", "due", "assignments"):
            days = int(q.get("days") or 7)
            res = upcoming_items(min(max(days, 1), 60))
            if q.get("course"):
                cn = q["course"].lower()
                res["items"] = [i for i in res["items"] if cn in (i["course"] or "").lower() or cn in (i["title"] or "").lower()]
            return res
        if action == "announcements":
            res = course_announcements(int(q.get("days") or 14))
            if q.get("course"):
                cn = q["course"].lower()
                res = [a for a in res if cn in a["course"].lower()]
            return {"announcements": res}
        if action == "grades":
            res = course_grades()
            if q.get("course"):
                c = find_course(q["course"])
                res = [g for g in res if c and g["course"] == c["name"]]
            return {"grades": res}
        if action == "syllabus":
            c = find_course(q.get("course", ""))
            if not c:
                return {"error": "course not found", "courses": [x["name"] for x in canvas_courses()]}
            return summarize_syllabus(c, refresh=str(q.get("refresh", "")).lower() in ("1", "true", "yes"))
        if action == "all_syllabi":
            return {"classes": [summarize_syllabus(c) for c in canvas_courses()]}
        return {"error": f"unknown action '{action}'. Use upcoming, announcements, grades, syllabus, courses."}
    except CanvasError as e:
        if str(e) == "no_token":
            return {"error": "Canvas isn't connected yet (no CANVAS_TOKEN in .env). Due dates may still work via the calendar feed."}
        if str(e) in ("http_401", "http_403"):
            return {"error": "Canvas refused the access token (your school may block student tokens). Due dates still work if CANVAS_ICS_URL is set."}
        return {"error": f"Canvas request failed ({e})"}


def canvas_alerts():
    """New things worth a Telegram ping: deadline reminders (24h and 3h before), new announcements, new grades."""
    msgs = []
    now = datetime.now(timezone.utc)
    try:
        up = upcoming_items(2)["items"]
        for it in up:
            if it.get("submitted") or not it.get("due_iso"):
                continue
            due = datetime.fromisoformat(it["due_iso"].replace("Z", "+00:00"))
            left = (due - now).total_seconds() / 3600
            for hours in (24, 3):
                if 0 < left <= hours:
                    if mark_new([f"due-{hours}-{it['id']}-{it['due_iso']}"]):
                        msgs.append(f"⏰ Due in {'about a day' if hours == 24 else 'under 3 hours'}: {it['title']} ({it['course']}) - {it['due']}")
                    break
    except Exception as e:
        log("alerts/upcoming:", e)
    if CANVAS_TOKEN:
        try:
            for a in course_announcements(3):
                if mark_new([f"ann-{a['id']}"]):
                    msgs.append(f"📢 New announcement in {a['course']}: {a['title']}\n{a['message'][:500]}")
        except Exception as e:
            log("alerts/announcements:", e)
        try:
            for g in course_grades():
                for r in g.get("recent", []):
                    if mark_new([r["key"]]):
                        score = f"{r['score']}/{r['out_of']}" if r.get("score") is not None else r.get("grade")
                        msgs.append(f"📝 New grade in {g['course']}: {r['assignment']} - {score}"
                                    + (f" (class now {g['current_score']}%)" if g.get("current_score") is not None else ""))
        except Exception as e:
            log("alerts/grades:", e)
    return msgs


def first_run_seed():
    """On first Canvas connection, mark existing announcements/grades as seen so you aren't flooded."""
    if not CANVAS_TOKEN:
        return
    st = state_get()
    if st.get("canvas_seeded"):
        return
    try:
        keys = [f"ann-{a['id']}" for a in course_announcements(30)]
        for g in course_grades():
            keys += [r["key"] for r in g.get("recent", [])]
        mark_new(keys)
        with lock:
            st = state_get()
            st["canvas_seeded"] = True
            _save(STATE_FILE, st)
        log(f"Canvas: connected, marked {len(keys)} existing items as already seen.")
    except Exception as e:
        log("Canvas: first connection check failed:", e)


SEARXNG = os.environ.get("SEARXNG_URL", "http://searxng:8080")


def web_search(q):
    """Compact search results (small models choke on the full SearXNG JSON)."""
    query = (q.get("q") or q.get("query") or "").strip()
    if not query:
        return {"error": "q is required"}
    params = {"q": query, "format": "json", "language": "en-US"}
    if q.get("time_range") in ("day", "week", "month", "year"):
        params["time_range"] = q["time_range"]
    url = f"{SEARXNG}/search?" + urllib.parse.urlencode(params)
    data, _ = http_json(url, timeout=30)
    results = []
    for r in (data or {}).get("results", [])[: int(q.get("n") or 8)]:
        results.append({"title": r.get("title"), "url": r.get("url"),
                        "snippet": (r.get("content") or "")[:300]})
    answers = [a if isinstance(a, str) else a.get("answer") for a in (data or {}).get("answers", [])]
    return {"query": query, "answers": [a for a in answers if a][:3], "results": results}


# ---------------------------------------------------------------- timed reminders, quiet hours, weather, check-ins
QUIET_START = int(os.environ.get("QUIET_START", "23"))   # 11 PM
QUIET_END = int(os.environ.get("QUIET_END", "8"))        # 8 AM
WEATHER_PLACES = os.environ.get("WEATHER_PLACES", "")  # "Home:37.77,-122.42;Campus:..." in .env; empty = no weather


def parse_when(s):
    """ISO date/time from the AI -> aware datetime (your TIMEZONE). Date only -> 9:00 AM that day."""
    s = (s or "").strip()
    if not s:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return datetime.fromisoformat(s).replace(hour=9, tzinfo=TZ)
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=TZ)
    except ValueError:
        return None


def is_quiet(dt=None):
    h = (dt or datetime.now(TZ)).hour
    return (h >= QUIET_START or h < QUIET_END) if QUIET_START > QUIET_END else (QUIET_START <= h < QUIET_END)


def deliver(text, urgent=False, expires=None):
    """Send to Telegram now, or hold it until quiet hours end (unless urgent)."""
    text = (text or "").strip()
    if not text:
        return {"sent": False, "reason": "empty"}
    if not (TG_TOKEN and TG_CHAT):
        log("SEND (Telegram not configured):\n" + text)
        return {"sent": False, "reason": "telegram not configured", "text": text}
    if is_quiet() and not urgent:
        with lock:
            st = state_get()
            st.setdefault("held", []).append({"text": text, "expires": expires, "at": datetime.now(TZ).isoformat()})
            _save(STATE_FILE, st)
        log("quiet hours: holding a message until", f"{QUIET_END}:00")
        return {"sent": False, "held_until": f"{QUIET_END}:00"}
    tg_send(TG_CHAT, text)
    return {"sent": True}


def flush_held():
    if is_quiet():
        return
    with lock:
        st = state_get()
        held = st.get("held", [])
        if not held:
            return
        st["held"] = []
        _save(STATE_FILE, st)
    now = datetime.now(timezone.utc)
    keep = [h for h in held if not h.get("expires") or parse_when(h["expires"]) is None or parse_when(h["expires"]) > now]
    if keep:
        tg_send(TG_CHAT, f"🌙 {len(keep)} message(s) held during quiet hours:")
        for h in keep:
            tg_send(TG_CHAT, h["text"])


def due_reminders():
    now = datetime.now(TZ)
    fired = []
    with lock:
        notes = _load(NOTES_FILE, [])
        for n in notes:
            if n.get("remind_at") and not n.get("reminded") and not n.get("done"):
                when = parse_when(n["remind_at"])
                if when and when <= now:
                    n["reminded"] = True
                    late = (now - when).total_seconds() > 1800
                    fired.append(f"🔔 Reminder{' (from ' + when.strftime('%a %I:%M %p').replace(' 0', ' ') + ', while I was off)' if late else ''}: {n['text']}\n(Reply \"done #{n['id']}\" to tick it off.)")
        if fired:
            _save(NOTES_FILE, notes)
    for f in fired:
        deliver(f, urgent=True)          # you picked the time, so quiet hours don't apply


def scheduler_worker():
    while True:
        try:
            due_reminders()
            flush_held()
            expire_short_term()
            application_reminders()
            whisper_idle_unload()
            with lock:
                st = state_get()
                st["last_alive"] = datetime.now(TZ).isoformat()
                _save(STATE_FILE, st)
        except Exception as e:
            log("scheduler:", e)
        time.sleep(30)


WMO = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "foggy", 48: "foggy", 51: "light drizzle",
       53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 71: "light snow", 73: "snow",
       75: "heavy snow", 80: "rain showers", 81: "rain showers", 82: "heavy showers", 95: "thunderstorms", 96: "thunderstorms", 99: "thunderstorms"}
_weather_cache = {"t": 0, "data": None}


def weather_lines(day=0):
    """Forecast from Open-Meteo (free, no account; only the city coordinates are sent)."""
    if time.time() - _weather_cache["t"] > 1800 or not _weather_cache["data"]:
        data = {}
        for place in WEATHER_PLACES.split(";"):
            if ":" not in place:
                continue
            name, coords = place.split(":", 1)
            lat, lon = coords.split(",")
            url = ("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
                "latitude": lat.strip(), "longitude": lon.strip(), "timezone": TZ.key, "forecast_days": 7,
                "temperature_unit": "fahrenheit",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"}))
            try:
                d, _ = http_json(url, timeout=15)
                data[name.strip()] = d["daily"]
            except Exception as e:
                log("weather failed for", name, e)
        _weather_cache.update(t=time.time(), data=data)
    out = []
    for name, d in (_weather_cache["data"] or {}).items():
        try:
            rain = d["precipitation_probability_max"][day]
            out.append(f"{name}: {WMO.get(d['weather_code'][day], 'mixed')}, {round(d['temperature_2m_min'][day])}–{round(d['temperature_2m_max'][day])}°F, {rain}% chance of rain"
                       + (" (bring an umbrella)" if rain and rain >= 50 else ""))
        except (IndexError, KeyError, TypeError):
            pass
    return out


def checkin_data(kind):
    """Everything except calendar/email (n8n adds those) for a scheduled check-in."""
    now = datetime.now(TZ)
    out = {"kind": kind, "now": now.strftime("%A, %B %d, %I:%M %p").replace(" 0", " ")}
    days = {"morning": 1, "afternoon": 2, "evening": 2, "week": 8}.get(kind, 1)
    try:
        up = upcoming_items(days)
        tomorrow = (now + timedelta(days=1)).date()
        lines = {"today": [], "tomorrow": [], "later": []}
        for it in up["items"]:
            if it.get("submitted"):
                continue
            due = datetime.fromisoformat(it["due_iso"].replace("Z", "+00:00")).astimezone(TZ) if it.get("due_iso") else None
            bucket = "today" if due and due.date() == now.date() else ("tomorrow" if due and due.date() == tomorrow else "later")
            lines[bucket].append(f"{it['title']} ({it['course']}) - due {it['due']}")
        out["canvas_due_today"], out["canvas_due_tomorrow"], out["canvas_due_later"] = lines["today"], lines["tomorrow"], lines["later"]
    except Exception as e:
        out["canvas_note"] = "Canvas not connected yet" if "no_token" in str(e) else f"Canvas unavailable ({e})"
    todos = [n for n in _load(NOTES_FILE, []) if n["kind"] == "todo" and not n["done"]]
    out["open_todos"] = [f"#{n['id']} {n['text']}" + (f" (reminder {n['due']})" if n.get("due") else "") for n in todos]
    out["application_deadlines"] = applications_due(14 if kind == "week" else 7)
    if kind == "morning":
        out["weather_today"] = weather_lines(0)
    elif kind == "evening":
        out["weather_tomorrow"] = weather_lines(1)
    elif kind == "week":
        out["weather_note"] = "skip weather"
    out["about_user"] = ([about_text()[:1500]] if about_text() else []) + [f["text"] for f in profile_facts()][-15:]
    return out


def briefing_data():
    out = {"today": datetime.now(TZ).strftime("%A, %B %d, %Y")}
    try:
        up = upcoming_items(7)
        end_today = datetime.now(TZ).replace(hour=23, minute=59, second=59)
        today, week = [], []
        for it in up["items"]:
            if it.get("submitted"):
                continue
            line = f"{it['title']} ({it['course']}) - due {it['due']}"
            due = datetime.fromisoformat(it["due_iso"].replace("Z", "+00:00")) if it.get("due_iso") else None
            (today if due and due <= end_today else week).append(line)
        out["canvas_due_today"] = today
        out["canvas_due_this_week"] = week
    except Exception as e:
        out["canvas_note"] = "Canvas not connected" if "no_token" in str(e) else f"Canvas unavailable ({e})"
    out["open_todos"] = [f"#{n['id']} {n['text']}" + (f" (due {n['due']})" if n.get("due") else "")
                         for n in notes_action({"action": "list"})["open_items"] if n["kind"] == "todo"]
    return out


# ---------------------------------------------------------------- HTTP server
# ---------------------------------------------------------------- Research desk (background research for papers)
# Hand it a topic or a highlighted passage (Ctrl+Alt+R in the Secretary app, or POST /api/research).
# It searches academic databases (SearXNG science engines) and the web, reads the sources, pulls out findings
# with exact quotes (checked word for word against the source text), and writes a brief with an APA 7 bibliography.
# Each brief is a record in /data/research/<id>.json with versions: follow-ups ("dig deeper", "find newer sources",
# "ask the research desk") make version 2, 3, ... Every version is saved as Markdown in Documents\Secretary Research,
# shown as a document at /research/doc?id=N, and printed to PDF by the Secretary app (tools/secretary_app.pyw).
# APA references are built from database metadata, not from the model.
import copy

RESEARCH_MODEL = os.environ.get("RESEARCH_MODEL", "qwen3-14b-gpu")
RESEARCH_CTX = 12288        # must match RESEARCH_CTX in tools/build_workflows.py, or Ollama reloads the model
RESEARCH_DIR = "/research"  # = Documents\Secretary Research on the PC (see docker-compose.yml)
RESEARCH_DATA = os.path.join(DATA_DIR, "research")
DESK_FILE = os.path.join(DATA_DIR, "research_desk.json")
DESK_SOURCES = 8            # sources read for a new brief
FOLLOWUP_SOURCES = 4        # new sources read for a follow-up
MAX_SOURCES = 16            # cap per brief version
DESK_MODES = {
    "sources": ("Sources and evidence", "find strong, citable sources on this topic and the key evidence each contains"),
    "evidence": ("Evidence for a claim", "find evidence that supports this claim, and how strong it is"),
    "counter": ("Counter-arguments", "find counter-arguments, limitations and evidence against this claim"),
    "stats": ("Statistics and data", "find statistics, numbers and data, with the year and the population they describe"),
    "overview": ("Background overview", "give a background overview of the topic for a student starting a paper"),
}
FOLLOWUP_KINDS = {"ask": "Follow-up", "deeper": "Dig deeper", "newer": "Newer sources", "counter": "Counter-evidence",
                  "fullpaper": "Read full paper", "remove": "Remove source"}
SKIP_TYPES = {"peer-review", "component", "dataset", "erratum", "correction", "retraction", "grant"}
TRUSTED = re.compile(r"(\.edu|\.gov|doi\.org|oadoi\.org|ncbi\.nlm\.nih|pubmed|europepmc|nature\.com|science\.org|springer|"
                     r"sciencedirect|wiley|tandfonline|frontiersin|plos|semanticscholar|openalex|jstor|apa\.org|who\.int|"
                     r"pewresearch|census|oecd|bmj|thelancet|jamanetwork|sagepub|mdpi|cambridge\.org|oup\.com)", re.I)
STOP = set("the a an and or of to in on for with by from about into over under is are was were be been this that these those "
           "their there what which who how why when does do did can could should would will not more most than also its it as at "
           "find evidence claim paper research".split())
desk_q = queue.Queue()


# ----- jobs (the queue) and brief records (the documents)
def desk_jobs():
    return _load(DESK_FILE, [])


def step_pct(step):
    """Progress % from the step text (the steps are real; the % is their position in the pipeline)."""
    s = (step or "").lower()
    m = re.search(r"reading source (\d+) of (\d+)", s)
    if m:
        i, n = int(m.group(1)), max(1, int(m.group(2)))
        return int(12 + 70 * (i - 1) / n)
    for key, pct in (("done", 100), ("writing", 86), ("rewriting", 86), ("full text", 45), ("searching", 9),
                     ("planning", 4), ("working on version", 3), ("waiting", 0), ("failed", 0)):
        if key in s:
            return pct
    return None


def desk_update(job_id, **kw):
    if "step" in kw and "pct" not in kw:
        pct = step_pct(kw["step"])
        if pct is not None:
            kw["pct"] = pct
    with lock:
        jobs = desk_jobs()
        for j in jobs:
            if j["id"] == job_id:
                if kw.get("status") == "running" and not j.get("t0"):
                    kw["t0"] = time.time()
                j.update(kw)
        _save(DESK_FILE, jobs[-80:])


def brief_load(rid):
    return _load(os.path.join(RESEARCH_DATA, f"{int(rid)}.json"), None)


def brief_save(rec):
    os.makedirs(RESEARCH_DATA, exist_ok=True)
    _save(os.path.join(RESEARCH_DATA, f"{rec['id']}.json"), rec)


def desk_submit(topic, selection="", mode="sources", followup=None, rid=None):
    topic, selection = (topic or "").strip()[:500], (selection or "").strip()[:3000]
    if followup:
        rec = brief_load(rid) if str(rid or "").isdigit() else None
        if not rec:
            return {"error": "brief not found"}
        if followup.get("kind") not in FOLLOWUP_KINDS:
            return {"error": "unknown follow-up kind"}
        if followup["kind"] == "ask" and not (followup.get("text") or "").strip():
            return {"error": "type what you want the research desk to do"}
        topic = f"{FOLLOWUP_KINDS[followup['kind']]}: {(followup.get('text') or rec['title'])[:120]}"
    elif not topic and not selection:
        return {"error": "give a topic or some selected text"}
    mode = mode if mode in DESK_MODES else "sources"
    with lock:
        jobs = desk_jobs()
        job = {"id": max([j["id"] for j in jobs], default=0) + 1, "topic": topic or selection[:120], "selection": selection,
               "mode": mode, "status": "queued", "step": "Waiting in line", "created": datetime.now(TZ).strftime("%Y-%m-%d %H:%M")}
        if followup:
            job.update(rid=int(rid), followup={"kind": followup["kind"], "text": (followup.get("text") or "").strip()[:1500],
                                               "source": followup.get("source")})
        jobs.append(job)
        _save(DESK_FILE, jobs[-80:])
    desk_q.put(job["id"])
    log("research desk: queued #", job["id"], job["topic"][:80])
    return job


# ----- model, search, reading
def research_llm(prompt, as_json=False, max_tokens=1200):
    # let chat replies go first: they are short, and the user is waiting on them
    for _ in range(200):
        if not any(not j["done"] for j in JOBS.values()):
            break
        time.sleep(3)
    body = {"model": RESEARCH_MODEL, "stream": False, "think": False, "keep_alive": "30m",
            "options": {"num_ctx": RESEARCH_CTX, "temperature": 0.2, "num_predict": max_tokens},
            "messages": [{"role": "user", "content": prompt}]}
    if as_json:
        body["format"] = "json"
    data, _ = http_json(f"{os.environ.get('OLLAMA_URL', 'http://host.docker.internal:11434')}/api/chat", "POST", body, timeout=900)
    text = ((data or {}).get("message") or {}).get("content", "")
    if not as_json:
        return text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        try:
            return json.loads(m.group(0)) if m else {}
        except json.JSONDecodeError:
            return {}


def url_key(url):
    return re.sub(r"^https?://(www\.)?", "", url or "").rstrip("/").lower()


def desk_search(queries):
    seen, out = set(), []
    for q in queries:
        for cat in ("science", "general"):
            try:
                data, _ = http_json(f"{SEARXNG}/search?" + urllib.parse.urlencode(
                    {"q": q, "format": "json", "language": "en-US", "categories": cat}), timeout=40)
            except Exception as e:
                log("research desk: search failed", q, cat, e)
                continue
            for r in (data or {}).get("results", [])[:12]:
                url, title = r.get("url") or "", strip_html(r.get("title") or "")
                ukey, tkey = url_key(url), re.sub(r"\W+", "", title.lower())[:80]
                if not url or not title or ukey in seen or tkey in seen:
                    continue
                if (r.get("type") or "").lower() in SKIP_TYPES or re.search(r"decision letter|author response|reviewer report", title, re.I):
                    continue
                seen.update({ukey, tkey})
                out.append({"title": title, "url": url, "abstract": strip_html(r.get("content") or "")[:2500],
                            "authors": [a for a in (r.get("authors") or []) if isinstance(a, str)],
                            "year": (r.get("publishedDate") or "")[:4], "journal": r.get("journal") or "",
                            "publisher": r.get("publisher") or "", "doi": r.get("doi") or "", "pdf_url": r.get("pdf_url") or "",
                            "academic": cat == "science", "rank": len(out)})
    return out


def desk_pick(cands, mode, n):
    def score(c):
        s = 3 if c["academic"] else 0
        s += 2 if len(c["abstract"]) > 300 else 0
        s += 1 if TRUSTED.search(c["url"]) else 0
        s += 1 if c["year"].isdigit() and int(c["year"]) >= 2015 else 0
        s += 1 if c["authors"] else 0
        return s - c["rank"] / 40
    academic = sorted([c for c in cands if c["academic"]], key=score, reverse=True)
    general = sorted([c for c in cands if not c["academic"]], key=score, reverse=True)
    n_general = max(1, round(n * (0.37 if mode in ("stats", "overview") else 0.25)))
    picked = academic[:n - n_general] + general[:n_general]
    for c in academic[n - n_general:] + general[n_general:]:  # top up if one list was short
        if len(picked) >= n:
            break
        picked.append(c)
    return picked


META_RE = re.compile(r'<meta\s+[^>]*?(?:name|property)\s*=\s*["\']([^"\']+)["\'][^>]*?content\s*=\s*["\']([^"\']*)["\']', re.I)
META_RE2 = re.compile(r'<meta\s+[^>]*?content\s*=\s*["\']([^"\']*)["\'][^>]*?(?:name|property)\s*=\s*["\']([^"\']+)["\']', re.I)
SITE_SUFFIX = re.compile(r"\s+[-|–—]\s+(PMC|PubMed|NCBI|ScienceDirect|Wikipedia|ResearchGate|JSTOR|Semantic Scholar|"
                         r"Healthline|Mayo Clinic|Psychology Today|Medical News Today|Verywell Mind|Britannica|Frontiers|"
                         r"SpringerLink|Wiley Online Library)\s*$", re.I)


def page_meta(html_text):
    meta = {}
    pairs = [(k, v) for k, v in META_RE.findall(html_text)] + [(k, v) for v, k in META_RE2.findall(html_text)]
    for k, v in pairs:
        k, v = k.lower(), html.unescape(v).strip()
        if v:
            meta.setdefault(k, []).append(v)
    return meta


def fetch_source(src):
    """Returns (text, metadata dict, kind)."""
    url = src.get("pdf_url") or src["url"]
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) LocalSecretary/1.0",
                                               "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,*/*;q=0.5"})
    with urllib.request.urlopen(req, timeout=25) as r:
        ctype = r.headers.get("Content-Type", "")
        raw = r.read(10 * 1024 * 1024)
        charset = r.headers.get_content_charset() or "utf-8"
    if "pdf" in ctype or raw[:4] == b"%PDF":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        return "\n".join((p.extract_text() or "") for p in reader.pages[:25]), {}, "PDF"
    page = raw.decode(charset, "replace")
    body = re.search(r"(?is)<(article|main)[^>]*>(.*?)</\1>", page)
    return strip_html(body.group(2) if body else page), page_meta(page), "page"


def relevant_text(text, topic, limit=4500):
    words = {w for w in re.findall(r"[a-z]{4,}", topic.lower()) if w not in STOP}
    paras = [p.strip() for p in re.split(r"\n+", text) if len(p.strip()) > 60]
    scored = sorted(range(len(paras)), key=lambda i: -sum(paras[i].lower().count(w) for w in words))
    keep, size = set(), 0
    for i in scored:
        if size + len(paras[i]) > limit:
            continue
        keep.add(i)
        size += len(paras[i])
    return "\n".join(paras[i] for i in sorted(keep))


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


# ----- APA 7
def apa_author(name):
    name = re.sub(r"\s+", " ", name or "").strip()
    if not name:
        return ""
    if "," in name:
        last, first = [x.strip() for x in name.split(",", 1)]
    else:
        parts = name.split(" ")
        if len(parts) >= 2 and re.fullmatch(r"[A-Z]{1,3}", parts[-1]):  # PubMed style: "Ota SM"
            return f"{' '.join(parts[:-1])}, {'. '.join(parts[-1])}."
        if len(parts) == 1:
            return parts[0]
        last, first = parts[-1], " ".join(parts[:-1])
    initials = " ".join(p[0].upper() + "." for p in re.split(r"[\s\-]+", first) if p and p[0].isalpha())
    return f"{last}, {initials}".strip().rstrip(",")


def apa_authors(authors):
    names = [n for n in (apa_author(a) for a in authors) if n]
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) <= 20:
        return ", ".join(names[:-1]) + ", & " + names[-1]
    return ", ".join(names[:19]) + ", . . . " + names[-1]


def in_text(src):
    lasts = [apa_author(a).split(",")[0] for a in src["authors"] if a.strip()]
    year = src["year"] or "n.d."
    if not lasts:
        short = " ".join(src["title"].split()[:4])
        return f'"{short}," {year}'
    if len(lasts) == 1:
        return f"{lasts[0]}, {year}"
    if len(lasts) == 2:
        return f"{lasts[0]} & {lasts[1]}, {year}"
    return f"{lasts[0]} et al., {year}"


def apa_parts(src):
    """(before-italics, italic container, after) so the document can italicize the journal/site."""
    authors, year = apa_authors(src["authors"]), src["year"] or "n.d."
    title = src["title"].rstrip(". ")
    container = src.get("journal") or src.get("site") or src.get("publisher") or ""
    if container and container.lower() in title.lower():
        container = ""
    link = f"https://doi.org/{src['doi']}" if src.get("doi") else src["url"]
    head = f"{authors} ({year}). {title}." if authors else f"{title}. ({year})."
    return head, container, link


def apa_reference(src):
    head, container, link = apa_parts(src)
    return f"{head}{' *' + container + '*.' if container else ''} {link}"


def fill_metadata(src, meta):
    def first(*keys):
        for k in keys:
            if meta.get(k):
                return meta[k][0]
        return ""
    if first("citation_title", "dc.title"):
        src["title"] = first("citation_title", "dc.title")
    src["title"] = SITE_SUFFIX.sub("", src["title"]).strip()
    if not src["authors"]:
        src["authors"] = meta.get("citation_author") or meta.get("dc.creator") or (
            [first("author")] if first("author") and not re.search(r"https?://|staff|editor", first("author"), re.I) else [])
    if not src["year"]:
        d = first("citation_publication_date", "citation_date", "dc.date", "article:published_time", "date")
        src["year"] = (re.search(r"(19|20)\d\d", d) or [""])[0] if d else ""
    src["journal"] = src["journal"] or first("citation_journal_title")
    src["site"] = first("og:site_name")
    src["doi"] = src["doi"] or first("citation_doi").replace("doi:", "")
    if not src["doi"]:
        m = re.search(r"doi\.org/(10\.\d{4,}/[^\s?#]+)", src["url"])
        src["doi"] = m.group(1) if m else ""


# ----- the pipeline pieces
def ask_text(rec_or_job):
    topic, selection = rec_or_job["topic"], rec_or_job.get("selection", "")
    return f"Topic: {topic}" + (f'\nPassage from the student\'s paper: "{selection[:1500]}"' if selection else "")


def plan_queries(mode_task, ask, instruction=None):
    extra = f"\nThe student now asks: {instruction}\nThe queries must serve this request." if instruction else ""
    plan = research_llm(f"""{ACADEMIC_NOTE}
A student writing a paper needs you to {mode_task}.
{ask}{extra}

Write 4 short search queries (3-8 words each) for academic databases and the web: different angles, key terms a researcher would use, no quotes or operators.
Also write a short title for this research (max 8 words).
Reply with JSON only: {{"title": "...", "queries": ["...", "...", "...", "..."]}}""", as_json=True, max_tokens=300)
    queries = [q for q in (plan.get("queries") or []) if isinstance(q, str) and q.strip()][:4]
    return queries, (plan.get("title") or "").strip()[:90]


def extract_findings(src, body, mode_task, ask, max_findings=4):
    known = (f"Title: {src['title']}\nAuthors: {', '.join(src['authors'][:6]) or 'unknown'}\nYear: {src['year'] or 'unknown'}\n"
             f"Journal/site: {src['journal'] or src.get('site') or src['publisher'] or 'unknown'}")
    out = research_llm(f"""{ACADEMIC_NOTE}
You help a student {mode_task}.
{ask}

SOURCE
{known}
URL: {src['url']}
TEXT:
{body[:10000 if max_findings <= 4 else 20000]}

Use only the TEXT. Is this source relevant? If yes, give up to {max_findings} specific findings (numbers, population, year, method where given), each with an exact quote copied word for word from the TEXT.
Reply with JSON only: {{"relevant": true, "kind": "study|review|meta-analysis|report|news|web page|book", "summary": "1-2 sentences: what this source is and its main finding", "findings": [{{"point": "...", "quote": "..."}}]}}""",
                       as_json=True, max_tokens=700 if max_findings <= 4 else 1000)
    if not out or out.get("relevant") is False or not out.get("findings"):
        return None
    page_norm = norm(body)
    findings = []
    for f in out.get("findings", [])[:max_findings]:
        if not isinstance(f, dict) or not str(f.get("point", "")).strip():
            continue
        q = str(f.get("quote") or "").strip().strip('"')
        ok = bool(q) and norm(q)[:150] in page_norm
        findings.append({"point": str(f["point"]).strip(), "quote": q if ok else ""})
    if not findings:
        return None
    return {"summary": str(out.get("summary") or "").strip(), "kind": str(out.get("kind") or ""), "findings": findings}


def read_source(src, topic_text, mode_task, ask, deep=False):
    """Fetch + extract. Returns (src, None) on success or (None, reason)."""
    text, note = "", "abstract only"
    try:
        page_text, meta, kind = fetch_source(src)
        fill_metadata(src, meta)
        if len(page_text) > 800:
            text, note = page_text, kind
    except Exception as e:
        note = f"abstract only (page not readable: {type(e).__name__})"
    abstract = ("ABSTRACT: " + src["abstract"] + "\n") if src["abstract"] else ""
    if not deep:
        body = (abstract + relevant_text(text, topic_text)).strip()
        if len(body) < 200:
            return None, "no readable text"
        got = extract_findings(src, body, mode_task, ask)
        if not got:
            return None, "not relevant to the topic"
        src.update(got, read=note)
        return src, None
    # deep read: two passes over more of the text, up to 6 findings in total
    if not text:
        return None, "the full text isn't freely readable (only the abstract is)"
    chunk = relevant_text(text, topic_text, limit=11000)
    half = len(chunk) // 2
    findings, summary, kind = [], src.get("summary", ""), src.get("kind", "")
    for part in (abstract + chunk[:half], chunk[half:]):
        got = extract_findings(src, part, mode_task, ask, max_findings=4)
        if got:
            summary, kind = got["summary"] or summary, got["kind"] or kind
            for f in got["findings"]:
                if norm(f["point"]) not in {norm(x["point"]) for x in findings}:
                    findings.append(f)
    if not findings:
        return None, "no more findings in the full text"
    src.update(summary=summary, kind=kind, findings=findings[:6], read=f"{note}, full text")
    return src, None


def gather_sources(jid, queries, topic_text, mode, mode_task, ask, n, exclude=(), min_year=None, label=""):
    cands = [c for c in desk_search(queries) if url_key(c["url"]) not in exclude
             and (not min_year or (c["year"].isdigit() and int(c["year"]) >= min_year))]
    picked = desk_pick(cands, mode, n)
    sources, skipped = [], []
    for i, src in enumerate(picked, 1):
        desk_update(jid, step=f"{label}Reading source {i} of {len(picked)}")
        got, why = read_source(src, topic_text, mode_task, ask)
        if got:
            sources.append(got)
        else:
            skipped.append({"title": src["title"], "url": src["url"], "why": why})
    return sources, skipped


def synthesize(mode_task, ask, sources, instruction=None):
    listing = "\n\n".join(
        f"[{n}] {s['title']} ({s['year'] or 'n.d.'}; {s.get('kind') or 'source'})\n" + "\n".join(f"- {f['point']}" for f in s["findings"])
        for n, s in enumerate(sources, 1))
    extra = f"\nTHE STUDENT'S FOLLOW-UP REQUEST (make sure the brief answers it): {instruction}\n" if instruction else ""
    brief = research_llm(f"""{ACADEMIC_NOTE}
You are a research assistant. A student needs you to {mode_task}.
{ask}
{extra}
FINDINGS FROM THE SOURCES (cite them only by their [number], e.g. [2] or [1][3]):
{listing}

Write the brief in Markdown with exactly these sections:
## Summary
3-5 sentences answering the request.
## Key findings
Bullets grouped under short bold theme labels. Every bullet ends with its [number] citation(s).
## Conflicting evidence and limits
Disagreements between sources, weak evidence, small samples, old data. Say so if there are none.
## Gaps and next searches
2-4 bullets: what is still missing and good search terms for it.

Use only the findings above. Do not invent sources, numbers or quotes. Do not write the student's paper for them.""", max_tokens=1600)
    labels = {str(n): in_text(s) for n, s in enumerate(sources, 1)}

    def cite(m):
        nums = re.findall(r"\d+", m.group(0))
        parts = [labels[n] for n in dict.fromkeys(nums) if n in labels]
        return f"({'; '.join(parts)})" if parts else m.group(0)
    return re.sub(r"(?:\[\d+(?:\s*[,;–-]\s*\d+)*\])+", cite, brief).strip()


# ----- outputs: markdown file, versions
def version_base(rec, v):
    slug = re.sub(r"[^A-Za-z0-9]+", " ", rec["title"]).strip()[:60].strip() or f"research {rec['id']}"
    return f"{rec['created'][:10]} {slug}" + (f" v{v}" if v > 1 else "")


def build_markdown(rec, ver):
    mode_label = DESK_MODES[rec["mode"]][0]
    lines = [f"# Research brief: {rec['title']}" + (f" (version {ver['v']})" if ver["v"] > 1 else ""), "",
             f"*{ver['created_long']} · {mode_label} · {len(ver['sources'])} sources · "
             f"made by Local Secretary ({RESEARCH_MODEL}) in {ver['minutes']} min*", "", f"**Request:** {rec['topic']}"]
    if rec.get("selection"):
        lines += ["", "**From your paper:**", "", "> " + rec["selection"].replace("\n", "\n> ")]
    if ver.get("changes"):
        lines += ["", f"## What's new in version {ver['v']}", ""] + [f"- {c}" for c in ver["changes"]]
    lines += ["", "> Machine-made notes. Open each source and check the quote before you cite it. "
                  "Quotes below were matched word for word against the source text; findings marked *(paraphrase)* had no matching quote.",
              "", ver["brief"], "", "## Annotated bibliography (APA 7)", "",
              "*References are built from database metadata. Check capitalization and italics against the APA guide before submitting.*", ""]
    for s in sorted(ver["sources"], key=lambda s: apa_reference(s).lower()):
        lines += [apa_reference(s), "", f"In text: ({in_text(s)}) · {s.get('kind') or 'source'} · read: {s.get('read', '')}"]
        if s.get("summary"):
            lines += ["", s["summary"]]
        for f in s["findings"]:
            lines.append(f"- {f['point']}" + ("" if f["quote"] else " *(paraphrase)*"))
            if f["quote"]:
                lines.append(f'  > "{f["quote"]}"')
        lines.append("")
    if ver.get("skipped"):
        lines += ["## Sources looked at but not used", ""] + [f"- {s['title']} ({s['why']}): {s['url']}" for s in ver["skipped"]] + [""]
    return "\n".join(lines)


def add_version(rec, brief, sources, skipped, started, instruction=None, changes=None):
    now = datetime.now(TZ)
    v = len(rec["versions"]) + 1
    ver = {"v": v, "created": now.strftime("%Y-%m-%d %H:%M"),
           "created_long": now.strftime("%B %d, %Y, %I:%M %p").replace(" 0", " "),
           "minutes": round((time.time() - started) / 60, 1), "brief": brief, "sources": sources, "skipped": skipped,
           "instruction": instruction, "changes": changes or []}
    base = version_base(rec, v)
    ver["md"], ver["pdf"] = base + ".md", base + ".pdf"
    os.makedirs(RESEARCH_DIR, exist_ok=True)
    with open(os.path.join(RESEARCH_DIR, ver["md"]), "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(build_markdown(rec, ver))
    rec["versions"].append(ver)
    brief_save(rec)
    return ver


def finish_job(jid, rec, ver, updated=False):
    desk_update(jid, status="done", step=f"Done in {ver['minutes']} min", rid=rec["id"], version=ver["v"], title=rec["title"],
                file=ver["md"], pdf=ver["pdf"], sources=len(ver["sources"]), minutes=ver["minutes"],
                finished=datetime.now(TZ).strftime("%H:%M"))
    log("research desk: done #", jid, "brief", rec["id"], "v", ver["v"], f"{ver['minutes']} min")
    summary = re.search(r"## Summary\s*(.+?)(?:\n##|\Z)", ver["brief"], re.S)
    head = f"📚 Research brief updated (version {ver['v']})" if updated else "📚 Research brief ready"
    deliver(f"{head}: {rec['title']}\n\n{(summary.group(1).strip() if summary else '')[:600]}\n\n"
            f"Saved in Documents\\Secretary Research\\{ver['md']}")


def run_new(job):
    jid, (mode_label, mode_task) = job["id"], DESK_MODES[job["mode"]]
    started = time.time()
    desk_update(jid, status="running", step="Planning searches", started=datetime.now(TZ).strftime("%H:%M"))
    ask = ask_text(job)
    queries, title = plan_queries(mode_task, ask)
    queries = queries or [job["topic"][:120]]
    title = title or job["topic"][:90]
    desk_update(jid, title=title, step=f"Searching {len(queries)} ways")
    sources, skipped = gather_sources(jid, queries, job["topic"] + " " + job.get("selection", ""), job["mode"], mode_task, ask, DESK_SOURCES)
    if not sources:
        raise RuntimeError("none of the sources could be read or were relevant; try a broader topic")
    desk_update(jid, step=f"Writing the brief from {len(sources)} sources")
    brief = synthesize(mode_task, ask, sources)
    rec = {"id": jid, "title": title, "topic": job["topic"], "selection": job.get("selection", ""), "mode": job["mode"],
           "created": datetime.now(TZ).strftime("%Y-%m-%d %H:%M"), "versions": []}
    ver = add_version(rec, brief, sources, skipped, started)
    finish_job(jid, rec, ver)


def run_followup(job):
    jid, f = job["id"], job["followup"]
    rec = brief_load(job["rid"])
    if not rec:
        raise RuntimeError("the brief this follow-up belongs to is gone")
    started = time.time()
    _, mode_task = DESK_MODES[rec["mode"]]
    ask = ask_text(rec)
    last = rec["versions"][-1]
    sources, skipped = copy.deepcopy(last["sources"]), []
    kind, text = f["kind"], f.get("text") or ""
    desk_update(jid, status="running", title=rec["title"], rid=rec["id"], started=datetime.now(TZ).strftime("%H:%M"),
                step=f"Working on version {len(rec['versions']) + 1}")
    idx = f.get("source")
    changes, instruction = [], None
    if kind in ("remove", "fullpaper"):
        if not isinstance(idx, int) or not 0 <= idx < len(sources):
            raise RuntimeError("that source isn't in the latest version")
        target = sources[idx]
        if kind == "remove":
            sources.pop(idx)
            changes.append(f"Removed: {target['title']}")
        else:
            desk_update(jid, step=f"Reading the full text of: {target['title'][:60]}")
            got, why = read_source(copy.deepcopy(target), rec["topic"] + " " + rec.get("selection", ""), mode_task, ask, deep=True)
            if not got:
                raise RuntimeError(f"couldn't read more of that source: {why}")
            sources[idx] = got
            changes.append(f"Read the full text of {in_text(got)}: now {len(got['findings'])} findings")
        if not sources:
            raise RuntimeError("that would leave the brief with no sources")
    else:
        topic_bit = text or rec["topic"]
        instruction = {"ask": text,
                       "deeper": f"Dig deeper into this finding and find more evidence about it: {topic_bit}",
                       "newer": f"Find newer sources (2022 or later) on: {topic_bit}",
                       "counter": f"Find counter-evidence, criticism and limitations for: {topic_bit}"}[kind]
        desk_update(jid, step="Planning new searches")
        queries, _ = plan_queries(mode_task, ask, instruction)
        queries = queries or [topic_bit[:120]]
        exclude = {url_key(s["url"]) for s in sources}
        new, skipped = gather_sources(jid, queries, topic_bit + " " + rec["topic"], rec["mode"], mode_task,
                                      ask + f"\nFollow-up request: {instruction}", FOLLOWUP_SOURCES, exclude=exclude,
                                      min_year=2022 if kind == "newer" else None, label="New sources: ")
        for s in new:
            s["new_in"] = len(rec["versions"]) + 1
        sources = (sources + new)[-MAX_SOURCES:]
        changes.append(f"{FOLLOWUP_KINDS[kind]}: {text or rec['title']}")
        changes += [f"New source: {in_text(s)}, {s['title']}" for s in new] or ["No new usable sources were found for this request."]
    desk_update(jid, step=f"Rewriting the brief from {len(sources)} sources")
    brief = synthesize(mode_task, ask, sources, instruction)
    ver = add_version(rec, brief, sources, skipped, started, instruction=instruction or f"{FOLLOWUP_KINDS[kind]}", changes=changes)
    finish_job(jid, rec, ver, updated=True)


def run_desk_job(job):
    if job.get("followup"):
        run_followup(job)
    else:
        run_new(job)


def desk_worker():
    with lock:  # resume anything interrupted by a restart
        jobs = desk_jobs()
        pending = [j for j in jobs if j["status"] in ("queued", "running")]
        for j in pending:
            j["status"], j["step"] = "queued", "Waiting in line (resumed after restart)"
        _save(DESK_FILE, jobs)
    for j in pending:
        desk_q.put(j["id"])
    while True:
        jid = desk_q.get()
        job = next((j for j in desk_jobs() if j["id"] == jid), None)
        if not job or job["status"] != "queued":
            continue
        try:
            run_desk_job(job)
        except Exception as e:
            log("research desk: failed #", jid, e)
            traceback.print_exc()
            desk_update(jid, status="failed", step=f"Failed: {e}")


# ----- the document page
def md_inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    s = re.sub(r"(https?://[^\s<)]+)", r'<a href="\1" target="_blank" rel="noopener">\1</a>', s)
    return s


def md_html(text, dig=False):
    """Small Markdown -> HTML for the brief body. dig=True adds research buttons to Key findings bullets."""
    out, in_list, section = [], False, ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if in_list and not line.lstrip().startswith(("- ", "* ")):
            out.append("</ul>")
            in_list = False
        if line.startswith("## "):
            section = line[3:].strip().lower()
            out.append(f"<h2>{md_inline(line[3:])}</h2>")
        elif line.startswith("### "):
            out.append(f"<h3>{md_inline(line[4:])}</h3>")
        elif line.lstrip().startswith(("- ", "* ")):
            if not in_list:
                out.append("<ul>")
                in_list = True
            item = line.lstrip()[2:]
            btns = ""
            if dig and section.startswith("key findings") and not re.fullmatch(r"\*\*.+\*\*:?", item.strip()):
                t = html.escape(re.sub(r"\s*\([^()]*\d{4}[^()]*\)\s*$", "", item).replace("**", ""), quote=True)
                btns = (f'<span class="acts"><button data-k="deeper" data-t="{t}">Dig deeper</button>'
                        f'<button data-k="newer" data-t="{t}">Newer sources</button>'
                        f'<button data-k="counter" data-t="{t}">Counter-evidence</button></span>')
            out.append(f"<li>{md_inline(item)}{btns}</li>")
        elif line.startswith("> "):
            out.append(f"<blockquote>{md_inline(line[2:])}</blockquote>")
        elif line.strip():
            out.append(f"<p>{md_inline(line)}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


DOC_CSS = """
:root{--ink:#1f1f1d;--muted:#6b6a66;--line:#e3e1da;--accent:#2f6f5e;--soft:#e3efea}
*{box-sizing:border-box}body{margin:0;background:#e9e7e1;color:var(--ink);font:16px/1.6 Georgia,'Times New Roman',serif}
.bar{position:sticky;top:0;z-index:5;display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:10px 18px;background:#f7f6f2;
 border-bottom:1px solid var(--line);font:14px system-ui,'Segoe UI',sans-serif}
.bar .sp{flex:1}.bar select,.bar a,.bar button{font:inherit;padding:5px 10px;border:1px solid var(--line);border-radius:7px;background:#fff;
 color:var(--ink);text-decoration:none;cursor:pointer}
.bar .status{color:var(--accent);font-weight:600}
.prog{display:none;position:sticky;top:46px;z-index:5;height:5px;background:#dfe9e4}
.prog div{height:100%;width:2%;background:var(--accent);transition:width .8s ease}
.big{max-width:620px;margin:60px auto;background:#fff;padding:32px 36px;box-shadow:0 1px 6px rgba(0,0,0,.12);font:15px system-ui,'Segoe UI',sans-serif}
.big .track{height:12px;background:#e3e1da;border-radius:99px;overflow:hidden;margin:18px 0 8px}
.big .track div{height:100%;width:2%;background:var(--accent);border-radius:99px;transition:width .8s ease}
.big ol{color:var(--muted);padding-left:20px}.big li.on{color:var(--ink);font-weight:600}.big li.ok{color:var(--accent)}
.page{max-width:8.5in;margin:22px auto;background:#fff;padding:.9in .95in;box-shadow:0 1px 6px rgba(0,0,0,.12)}
h1{font-size:25px;line-height:1.25;margin:0 0 6px}h2{font-size:19px;margin:26px 0 8px;border-bottom:1px solid var(--line);padding-bottom:3px}
h3{font-size:16px}.meta{color:var(--muted);font-size:14px;font-style:italic}
blockquote{margin:8px 0 8px 0;padding:4px 14px;border-left:3px solid var(--line);color:#3d3d3a}
.note{font:13px system-ui,'Segoe UI',sans-serif;background:#faf6e8;border:1px solid #efe3b8;padding:8px 12px;border-radius:6px;margin:14px 0}
.new{background:#eef7f2;border:1px solid #cfe6da;padding:8px 14px;border-radius:6px}
.ref{margin:0 0 14px;padding-left:.5in;text-indent:-.5in}.src{margin-bottom:20px}
.src .sub{font:13px system-ui,'Segoe UI',sans-serif;color:var(--muted);margin:2px 0 6px .5in}
.src ul{margin:4px 0 0 .5in}.tag{font:12px system-ui;color:var(--accent);background:var(--soft);padding:1px 7px;border-radius:9px;margin-left:6px}
.acts{display:inline-flex;gap:4px;margin-left:8px;vertical-align:middle}
.acts button,.srcacts button{font:12px system-ui,'Segoe UI',sans-serif;border:1px solid var(--line);background:#f7f6f2;color:var(--accent);
 border-radius:10px;padding:1px 8px;cursor:pointer}.acts button:hover,.srcacts button:hover{background:var(--soft)}
.srcacts{margin:4px 0 0 .5in;display:flex;gap:6px}
.ask{max-width:8.5in;margin:0 auto 40px;background:#fff;padding:18px 24px;box-shadow:0 1px 6px rgba(0,0,0,.12);font:14px system-ui,'Segoe UI',sans-serif}
.ask textarea{width:100%;min-height:64px;font:14px system-ui,'Segoe UI',sans-serif;padding:8px;border:1px solid var(--line);border-radius:7px}
.ask .row{display:flex;gap:8px;margin-top:8px;align-items:center}.ask .go{background:var(--accent);color:#fff;border:0;border-radius:7px;padding:7px 14px;cursor:pointer}
.ask .chip{border:1px solid var(--line);background:#f7f6f2;border-radius:12px;padding:3px 10px;cursor:pointer}.err{color:#b33}
.print .bar,.print .acts,.print .srcacts,.print .ask,.print .note-ui{display:none}
.print body,body.print{background:#fff}.print .page,body.print .page{box-shadow:none;margin:0;max-width:none;padding:0}
@page{size:letter;margin:.8in}
@media (max-width:820px){.page{margin:0;padding:28px 22px}.ask{padding:14px}}
@media print{.bar,.acts,.srcacts,.ask{display:none}body{background:#fff}.page{box-shadow:none;margin:0;max-width:none;padding:0}}
"""


def render_doc(rec, v, printing=False):
    ver = next((x for x in rec["versions"] if x["v"] == v), rec["versions"][-1])
    e = lambda s: html.escape(str(s or ""), quote=True)
    mode_label = DESK_MODES[rec["mode"]][0]
    opts = "".join(f'<option value="{x["v"]}"{" selected" if x["v"] == ver["v"] else ""}>Version {x["v"]} · {e(x["created"][5:])}</option>'
                   for x in rec["versions"])
    parts = [f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(rec['title'])}</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><style>{DOC_CSS}</style></head>
<body class="{'print' if printing else ''}">
<div class="bar"><strong>Research brief</strong><select id="ver">{opts}</select>
<a href="/research/pdf?id={rec['id']}&v={ver['v']}" target="_blank" id="pdf">PDF</a>
<a href="/research/file?id={rec['id']}&v={ver['v']}" target="_blank">Markdown</a>
<span class="sp"></span><span class="status" id="status"></span></div>
<div class="prog" id="prog"><div id="progfill"></div></div>
<div class="page">
<h1>{e(rec['title'])}</h1>
<div class="meta">{e(ver['created_long'])} · {e(mode_label)} · {len(ver['sources'])} sources · version {ver['v']} · Local Secretary ({e(RESEARCH_MODEL)})</div>
<p><strong>Request:</strong> {e(rec['topic'])}</p>"""]
    if rec.get("selection"):
        parts.append(f"<p><strong>From your paper:</strong></p><blockquote>{e(rec['selection'])}</blockquote>")
    if ver.get("changes"):
        parts.append(f"<div class='new'><strong>What's new in version {ver['v']}</strong><ul>"
                     + "".join(f"<li>{e(c)}</li>" for c in ver["changes"]) + "</ul></div>")
    parts.append("<div class='note'>Machine-made notes. Open each source and check the quote before you cite it. Quotes were matched "
                 "word for word against the source text; findings marked <em>(paraphrase)</em> had no matching quote.</div>")
    parts.append(md_html(ver["brief"], dig=not printing))
    parts.append("<h2>Annotated bibliography (APA 7)</h2><p class='meta'>Built from database metadata. Check capitalization "
                 "and italics against the APA guide before submitting.</p>")
    order = sorted(range(len(ver["sources"])), key=lambda i: apa_reference(ver["sources"][i]).lower())
    for i in order:
        s = ver["sources"][i]
        head, container, link = apa_parts(s)
        tag = f"<span class='tag'>new in v{s['new_in']}</span>" if s.get("new_in") == ver["v"] else ""
        parts.append(f"<div class='src'><p class='ref'>{e(head)}{' <em>' + e(container) + '</em>.' if container else ''} "
                     f"<a href='{e(link)}' target='_blank' rel='noopener'>{e(link)}</a>{tag}</p>"
                     f"<div class='sub'>In text: ({e(in_text(s))}) · {e(s.get('kind') or 'source')} · read: {e(s.get('read', ''))}</div>")
        if s.get("summary"):
            parts.append(f"<p style='margin-left:.5in'>{e(s['summary'])}</p>")
        parts.append("<ul>" + "".join(
            f"<li>{e(f['point'])}{' <em>(paraphrase)</em>' if not f['quote'] else ''}"
            + (f"<blockquote>“{e(f['quote'])}”</blockquote>" if f["quote"] else "") + "</li>" for f in s["findings"]) + "</ul>")
        if not printing:
            parts.append(f"<div class='srcacts'><button data-k='fullpaper' data-s='{i}'>Read the full paper</button>"
                         f"<button data-k='remove' data-s='{i}'>Remove this source</button></div>")
        parts.append("</div>")
    if ver.get("skipped"):
        parts.append("<h2>Sources looked at but not used</h2><ul>" + "".join(
            f"<li>{e(s['title'])} ({e(s['why'])}): <a href='{e(s['url'])}' target='_blank'>{e(s['url'])}</a></li>" for s in ver["skipped"]) + "</ul>")
    parts.append("</div>")
    if not printing:
        parts.append(f"""<div class="ask"><strong>Ask the research desk</strong> <span class="meta">(makes a new version of this brief; keep working, it takes a few minutes)</span>
<textarea id="q" placeholder="e.g. focus on high school students, find 3 more peer-reviewed sources, US data only..."></textarea>
<div class="row"><button class="go" id="go">Research this</button>
<button class="chip" data-k="newer" data-t="">Newer sources (2022+)</button><button class="chip" data-k="counter" data-t="">Counter-evidence</button>
<span class="err" id="err"></span></div></div>
<script>
const RID={rec['id']}, LATEST={rec['versions'][-1]['v']};
document.getElementById('ver').onchange=e=>location.href='/research/doc?id='+RID+'&v='+e.target.value;
async function follow(kind,text,source){{
  if(kind==='remove'&&!confirm('Make a new version without this source?'))return;
  const r=await fetch('/api/research/followup',{{method:'POST',headers:{{'Content-Type':'application/json'}},
    body:JSON.stringify({{id:RID,kind,text,source}})}});const j=await r.json();
  if(j.error){{document.getElementById('err').textContent=j.error;return}}
  document.getElementById('q').value='';poll();}}
document.querySelectorAll('[data-k]').forEach(b=>b.onclick=()=>follow(b.dataset.k,b.dataset.t||'',b.dataset.s!==undefined?parseInt(b.dataset.s):null));
document.getElementById('go').onclick=()=>follow('ask',document.getElementById('q').value.trim(),null);
async function poll(){{
  try{{const j=await (await fetch('/api/research?rid='+RID)).json();
    const act=j.jobs.filter(x=>x.rid===RID&&(x.status==='queued'||x.status==='running'));
    const st=document.getElementById('status'), pr=document.getElementById('prog'), fill=document.getElementById('progfill');
    if(act.length){{const r=act.find(x=>x.status==='running')||act[0], pct=r.pct||0;
      const el=r.t0?Math.round(Date.now()/1000-r.t0):0, mm=Math.floor(el/60)+':'+String(el%60).padStart(2,'0');
      st.textContent='Version '+(LATEST+1)+': '+r.step+' · '+pct+'%'+(r.t0?' · '+mm:'')+(act.length>1?' (+'+(act.length-1)+' waiting)':'');
      pr.style.display='block';fill.style.width=Math.max(pct,2)+'%';}}
    else {{st.textContent='';pr.style.display='none';}}
    const newest=Math.max(0,...j.jobs.filter(x=>x.rid===RID&&x.status==='done').map(x=>x.version||0));
    if(newest>LATEST){{location.href='/research/doc?id='+RID+'&v='+newest;return}}
  }}catch(e){{}}
  setTimeout(poll,4000);}}
poll();
</script>""")
    parts.append("</body></html>")
    return "".join(parts)


def recent_briefs(n=8):
    if not os.path.isdir(RESEARCH_DATA):
        return []
    ids = sorted((int(x.split(".")[0]) for x in os.listdir(RESEARCH_DATA) if x.split(".")[0].isdigit()), reverse=True)[:n]
    out = []
    for i in ids:
        rec = brief_load(i)
        if rec and rec.get("versions"):
            out.append({"id": i, "title": rec["title"], "versions": len(rec["versions"]), "created": rec["created"]})
    return out


def render_progress(jid):
    """Live progress page for a queued/running brief; jumps to the document when it's done."""
    job = next((j for j in desk_jobs() if str(j["id"]) == str(jid)), None)
    title = html.escape((job or {}).get("title") or (job or {}).get("topic") or "Research brief")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Researching: {title}</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><style>{DOC_CSS}</style></head><body>
<div class="big"><div class="meta">Research desk</div><h1 id="t">{title}</h1>
<div class="track"><div id="fill"></div></div><div id="line"><strong id="pct">0%</strong> · <span id="step">Waiting in line</span> · <span id="time">0:00</span></div>
<ol id="stages"><li data-p="4">Plan the searches</li><li data-p="9">Search 5 academic databases + the web</li>
<li data-p="12">Read the sources and pull out findings with exact quotes</li><li data-p="86">Write the brief and the APA bibliography</li>
<li data-p="100">Open the document (this page switches by itself)</li></ol>
<p class="meta">You can close this window and keep working; a popup tells you when it's ready.</p></div>
<script>
async function poll(){{
  try{{const j=await (await fetch('/api/research')).json(); const x=j.jobs.find(k=>k.id==={int(jid)});
    if(x){{ if(x.title) document.getElementById('t').textContent=x.title;
      const p=x.pct||0; document.getElementById('fill').style.width=Math.max(p,2)+'%'; document.getElementById('pct').textContent=p+'%';
      document.getElementById('step').textContent=x.step||''; const el=x.t0?Math.round(Date.now()/1000-x.t0):0;
      document.getElementById('time').textContent=Math.floor(el/60)+':'+String(el%60).padStart(2,'0')+' (usually about 4 min)';
      document.querySelectorAll('#stages li').forEach((li,i,all)=>{{const a=+li.dataset.p,b=i+1<all.length?+all[i+1].dataset.p:101;
        li.className=p>=b?'ok':(p>=a?'on':'');}});
      if(x.status==='done'&&x.rid){{location.href='/research/doc?id='+x.rid+'&v='+(x.version||1);return}}
      if(x.status==='failed'){{document.getElementById('step').textContent=x.step;return}} }}
  }}catch(e){{}} setTimeout(poll,2000);}}
poll();
</script></body></html>"""


def pdf_needed():
    """Versions whose PDF hasn't been printed yet (the Secretary app prints them with Chrome)."""
    out = []
    if not os.path.isdir(RESEARCH_DATA):
        return out
    for name in sorted(os.listdir(RESEARCH_DATA), key=lambda n: -int(n.split(".")[0]) if n.split(".")[0].isdigit() else 0)[:15]:
        rec = _load(os.path.join(RESEARCH_DATA, name), None)
        for ver in (rec or {}).get("versions", []):
            if ver.get("pdf") and not os.path.exists(os.path.join(RESEARCH_DIR, ver["pdf"])):
                out.append({"id": rec["id"], "v": ver["v"], "pdf": ver["pdf"],
                            "url": f"/research/doc?id={rec['id']}&v={ver['v']}&print=1"})
    return out


# ---------------------------------------------------------------- Application tracker (jobs, internships, programs)
# Chat tool "applications" (n8n) + sidebar in the app. Deadlines are reminded 7, 2 and 1 day(s) before (once each,
# also caught up after the PC was off) and show up in the check-ins.
APPS_FILE = os.path.join(DATA_DIR, "applications.json")
APP_STATUSES = ["interested", "applying", "applied", "interview", "offer", "accepted", "rejected", "withdrawn"]
APP_OPEN = {"interested", "applying", "applied", "interview", "offer"}


def parse_day(s):
    s = (s or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").date()
    except ValueError:
        when = parse_when(s)
        return when.date() if when else None


def applications_action(q):
    action = (q.get("action") or "list").lower()
    with lock:
        apps = _load(APPS_FILE, [])
        if action in ("add", "update"):
            target = None
            if str(q.get("id", "")).isdigit():
                target = next((a for a in apps if a["id"] == int(q["id"])), None)
            elif q.get("org"):
                cands = [a for a in apps if a["org"].lower() == q["org"].strip().lower()
                         and (not q.get("role") or q["role"].strip().lower() in a.get("role", "").lower())]
                target = cands[0] if len(cands) == 1 and action == "update" else None
            if action == "update" and not target:
                return {"error": "application not found; give its id (use action=list)"}
            if not target:
                if not (q.get("org") or "").strip():
                    return {"error": "org (company/school/program) is required"}
                target = {"id": max([a["id"] for a in apps], default=0) + 1, "org": q["org"].strip(), "role": "",
                          "status": "interested", "created": datetime.now(TZ).strftime("%Y-%m-%d"), "reminded": []}
                apps.append(target)
            for k in ("org", "role", "link", "notes", "next_step"):
                if (q.get(k) or "").strip():
                    target[k] = q[k].strip()[:500]
            if (q.get("status") or "").strip().lower() in APP_STATUSES:
                st = q["status"].strip().lower()
                if st == "applied" and target.get("status") != "applied":
                    target["applied_on"] = datetime.now(TZ).strftime("%Y-%m-%d")
                target["status"] = st
            for k in ("deadline", "next_date"):
                d = parse_day(q.get(k))
                if d:
                    target[k] = d.isoformat()
                    if k == "deadline":
                        target["reminded"] = []
            _save(APPS_FILE, apps)
            return {"saved": target}
        if action == "delete":
            if not str(q.get("id", "")).isdigit():
                return {"error": "id required"}
            apps = [a for a in apps if a["id"] != int(q["id"])]
            _save(APPS_FILE, apps)
            return {"deleted": int(q["id"])}
    show = apps if (q.get("all") or "").lower() in ("1", "true", "yes") else [a for a in apps if a.get("status") in APP_OPEN]
    return {"applications": sorted(show, key=lambda a: a.get("deadline") or "9999"), "count": len(show),
            "statuses": APP_STATUSES}


def applications_due(days=14):
    today = datetime.now(TZ).date()
    out = []
    for a in _load(APPS_FILE, []):
        if a.get("status") not in APP_OPEN:
            continue
        for k, label in (("deadline", "deadline"), ("next_date", a.get("next_step") or "next step")):
            d = parse_day(a.get(k))
            if d and 0 <= (d - today).days <= days:
                out.append(f"{a['org']}{' - ' + a['role'] if a.get('role') else ''}: {label} {d.strftime('%a %b %d').replace(' 0', ' ')} "
                           f"({(d - today).days} days) [{a['status']}]")
    return out


def application_reminders():
    today = datetime.now(TZ).date()
    msgs = []
    with lock:
        apps = _load(APPS_FILE, [])
        for a in apps:
            d = parse_day(a.get("deadline"))
            if not d or a.get("status") not in ("interested", "applying"):
                continue
            left = (d - today).days
            for mark in (7, 2, 1, 0):
                key = f"{d.isoformat()}:{mark}"
                if left <= mark and left >= 0 and key not in a.get("reminded", []):
                    a.setdefault("reminded", []).append(key)
                    when = "today" if left == 0 else ("tomorrow" if left == 1 else f"in {left} days")
                    msgs.append(f"📌 Application deadline {when}: {a['org']}{' - ' + a['role'] if a.get('role') else ''} "
                                f"({d.strftime('%a %b %d').replace(' 0', ' ')}). Status: {a['status']}."
                                + (f"\n{a['link']}" if a.get("link") else ""))
                    break
        if msgs:
            _save(APPS_FILE, apps)
    for m in msgs:
        deliver(m)


# ---------------------------------------------------------------- Catch-up after the PC was off
# The scheduler stamps "last_alive" every 30 s. On start, if a check-in slot (9 AM, 2 PM, 9 PM, Sunday 6 PM) passed
# while the secretary was off, send ONE catch-up check-in for the most recent missed slot (if it was < 12 h ago).
CHECKIN_SLOTS = [(9, "morning"), (14, "afternoon"), (21, "evening")]


def missed_checkin(last_alive, now):
    slots = []
    for back in (1, 0):
        day = (now - timedelta(days=back)).date()
        for hour, kind in CHECKIN_SLOTS:
            slots.append((datetime(day.year, day.month, day.day, hour, tzinfo=TZ), kind))
        if day.weekday() == 6:
            slots.append((datetime(day.year, day.month, day.day, 18, tzinfo=TZ), "week"))
    missed = [(t, k) for t, k in slots if last_alive < t <= now and (now - t).total_seconds() < 12 * 3600]
    return max(missed) if missed else None


def catch_up_worker():
    last = state_get().get("last_alive")
    time.sleep(90)  # let n8n and the models come up
    try:
        if not last:
            return
        now = datetime.now(TZ)
        m = missed_checkin(datetime.fromisoformat(last), now)
        if not m:
            return
        slot, kind = m
        label = {"morning": "9 AM briefing", "afternoon": "2 PM check-in", "evening": "9 PM wrap-up", "week": "Sunday week preview"}[kind]
        log("catch-up: missed the", label, "- sending it now")
        deliver(f"⏰ I was off at {slot.strftime('%I %p').lstrip('0')} and missed your {label}. Here it is now:")
        base = os.environ.get("N8N_CHAT_WEBHOOK", "http://n8n:5678/webhook/secretary-chat-v2").rsplit("/", 1)[0]
        http_json(f"{base}/secretary-checkin", "POST", {"kind": kind}, timeout=600)
    except Exception as e:
        log("catch-up failed:", e)


# ---------------------------------------------------------------- Library: "ask your own sources"
# Searches (1) every source from your Research desk briefs (abstracts, findings, quotes, APA metadata) and
# (2) files you drop into Documents\Secretary Library (PDF, Word .docx, .txt, .md). Keyword search (BM25),
# no embedding model: nothing extra to download and no GPU memory used. The fast model then answers from the
# best passages and cites them. Chat: ask naturally (n8n tool "my_sources") or start a message with "sources:".
import zipfile

LIBRARY_DIR = "/library"  # = Documents\Secretary Library on the PC (see docker-compose.yml)
LIB_CACHE = os.path.join(DATA_DIR, "library_cache")
LIB_EXT = (".pdf", ".docx", ".txt", ".md")
LIB = {"chunks": [], "df": {}, "avgdl": 1.0, "built": 0, "sig": None, "docs": 0}
LIB_LOCK = threading.Lock()
TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")


def lib_tokens(text):
    return [t for t in TOKEN_RE.findall((text or "").lower()) if len(t) > 2 and t not in STOP]


def file_text(path):
    low = path.lower()
    if low.endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(path)
        return [(i + 1, p.extract_text() or "") for i, p in enumerate(reader.pages[:400])]
    if low.endswith(".docx"):
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
        xml = re.sub(r"</w:p>", "\n", xml)
        return [(None, html.unescape(re.sub(r"<[^>]+>", "", xml)))]
    return [(None, open(path, encoding="utf-8", errors="replace").read())]


def chunk(text, size=1100, overlap=150):
    text = re.sub(r"[ \t]+", " ", text or "").strip()
    out, i = [], 0
    while i < len(text):
        out.append(text[i:i + size])
        i += size - overlap
    return out


def lib_signature():
    sig = []
    for base in (LIBRARY_DIR, "/notes"):
        if not os.path.isdir(base):
            continue
        for root, _, files in os.walk(base):
            for f in files:
                if f.lower().endswith(LIB_EXT):
                    st = os.stat(os.path.join(root, f))
                    sig.append((os.path.join(root, f), int(st.st_mtime), st.st_size))
    if os.path.isdir(RESEARCH_DATA):
        for f in os.listdir(RESEARCH_DATA):
            if f.endswith(".json"):
                sig.append((f, int(os.stat(os.path.join(RESEARCH_DATA, f)).st_mtime), 0))
    return sorted(sig)


def build_library():
    sig = lib_signature()
    if sig == LIB["sig"]:
        return
    chunks, docs = [], 0
    # 1) your files
    os.makedirs(LIB_CACHE, exist_ok=True)
    for path, mtime, size in sig:
        if not path.startswith((LIBRARY_DIR, "/notes")):
            continue
        key = re.sub(r"\W+", "_", path)[-120:] + f"_{mtime}_{size}.json"
        cached = _load(os.path.join(LIB_CACHE, key), None)
        if cached is None:
            try:
                cached = [[pg, t] for pg, t in file_text(path)]
            except Exception as e:
                log("library: couldn't read", path, e)
                cached = []
            _save(os.path.join(LIB_CACHE, key), cached)
        name = os.path.relpath(path, LIBRARY_DIR if path.startswith(LIBRARY_DIR) else "/notes")
        docs += 1
        for pg, t in cached:
            for c in chunk(t):
                chunks.append({"text": c, "title": os.path.splitext(os.path.basename(name))[0], "where": name + (f", p. {pg}" if pg else ""),
                               "cite": None, "url": None})
    # 2) sources from research briefs (latest version of each brief)
    seen = set()
    if os.path.isdir(RESEARCH_DATA):
        for f in sorted(os.listdir(RESEARCH_DATA)):
            rec = _load(os.path.join(RESEARCH_DATA, f), None)
            if not rec or not rec.get("versions"):
                continue
            for s in rec["versions"][-1]["sources"]:
                if url_key(s["url"]) in seen:
                    continue
                seen.add(url_key(s["url"]))
                docs += 1
                body = " ".join([s.get("summary", ""), s.get("abstract", "")] + [f["point"] + (f' "{f["quote"]}"' if f["quote"] else "")
                                                                               for f in s.get("findings", [])])
                for c in chunk(body):
                    chunks.append({"text": c, "title": s["title"], "where": f"from brief: {rec['title']}", "cite": in_text(s),
                                   "url": f"https://doi.org/{s['doi']}" if s.get("doi") else s["url"], "apa": apa_reference(s)})
    for c in chunks:
        c["tok"] = lib_tokens(c["title"] + " " + c["text"])
    df = {}
    for c in chunks:
        for t in set(c["tok"]):
            df[t] = df.get(t, 0) + 1
    with LIB_LOCK:
        LIB.update(chunks=chunks, df=df, avgdl=(sum(len(c["tok"]) for c in chunks) / len(chunks)) if chunks else 1.0,
                   built=time.time(), sig=sig, docs=docs)
    log(f"library: {docs} documents, {len(chunks)} passages indexed")


def library_search(query, k=8, per_doc=3):
    with LIB_LOCK:
        chunks, df, avgdl = LIB["chunks"], LIB["df"], LIB["avgdl"]
    q = lib_tokens(query)
    if not q or not chunks:
        return []
    n, k1, b = len(chunks), 1.4, 0.75
    scored = []
    for c in chunks:
        tf = {}
        for t in c["tok"]:
            if t in q:
                tf[t] = tf.get(t, 0) + 1
        if not tf:
            continue
        dl = len(c["tok"])
        s = sum(math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) * f * (k1 + 1) / (f + k1 * (1 - b + b * dl / avgdl)) for t, f in tf.items())
        scored.append((s, c))
    scored.sort(key=lambda x: -x[0])
    out, per = [], {}
    for s, c in scored:
        if per.get(c["title"], 0) >= per_doc:
            continue
        per[c["title"]] = per.get(c["title"], 0) + 1
        out.append({k2: c.get(k2) for k2 in ("text", "title", "where", "cite", "url", "apa")} | {"score": round(s, 2)})
        if len(out) >= k:
            break
    return out


def library_answer(question):
    hits = library_search(question)
    if not hits:
        return ("I couldn't find anything about that in your sources. Your library has "
                f"{LIB['docs']} documents: your Research desk sources plus files in Documents\\Secretary Library.")
    listing = "\n\n".join(f"[{i}] {h['title']} ({h['cite'] or h['where']})\n{h['text']}" for i, h in enumerate(hits, 1))
    data, _ = http_json(f"{os.environ.get('OLLAMA_URL', 'http://host.docker.internal:11434')}/api/chat", "POST", {
        "model": FAST_MODEL, "stream": False, "think": False, "keep_alive": "30m",
        "options": {"num_ctx": FAST_CTX, "temperature": 0.2, "num_predict": 900},
        "messages": [{"role": "user", "content": f"""{ACADEMIC_NOTE}
Answer the student's question using ONLY these passages from their own sources.
Cite passages by [number] after each claim. If the passages don't answer it, say what's missing. Plain text, no markdown headings.

QUESTION: {question}

PASSAGES:
{listing}"""}]}, timeout=300)
    answer = clean_text(((data or {}).get("message") or {}).get("content", ""))
    used = sorted({int(n) for n in re.findall(r"\[(\d+)\]", answer) if n.isdigit() and 1 <= int(n) <= len(hits)})
    grouped = {}  # one line per source, even if several of its passages were cited
    for i in used or range(1, min(4, len(hits)) + 1):
        h = hits[i - 1]
        grouped.setdefault(h["title"], [h, []])[1].append(i)
    refs = "\n".join(f"[{', '.join(map(str, nums))}] {h['cite'] + ': ' if h['cite'] else ''}{h['title']} ({h['url'] or h['where']})"
                     for h, nums in grouped.values())
    return f"{answer}\n\nFrom your sources:\n{refs}"


def library_worker():
    while True:
        try:
            build_library()
        except Exception as e:
            log("library:", e)
        time.sleep(120)


# ---------------------------------------------------------------- Tap-to-send texts
# "Text Mom I'm running late" -> the secretary writes the text and sends YOU a Telegram message with a link that opens your
# phone's Messages app with the number and text filled in. You press Send. The secretary can never send a text itself.
# Contacts (name -> number) are stored only on this PC in data/contacts.json.
CONTACTS_FILE = os.path.join(DATA_DIR, "contacts.json")


def clean_number(s):
    s = (s or "").strip()
    digits = re.sub(r"\D", "", s)
    if len(digits) < 7:
        return ""
    if s.startswith("+"):
        return "+" + digits
    if len(digits) == 10:  # US number without country code
        return "+1" + digits
    if len(digits) == 11 and digits.startswith("1"):
        return "+" + digits
    return digits


def contact_names(c):
    """Every name a contact answers to: the name, each part of "Alex / Dad", and its aliases."""
    out = [c["name"]] + [x.strip() for x in re.split(r"[/,]| or ", c["name"]) if x.strip()] + list(c.get("aliases") or [])
    return [n for n in dict.fromkeys(out) if n]


def norm_name(s):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"(['’]s|s['’])\b", "", (s or "").lower()))


def find_contact(name):
    name = (name or "").strip().lower()
    if not name:
        return None
    contacts = _load(CONTACTS_FILE, [])
    exact = [c for c in contacts if norm_name(name) in [norm_name(n) for n in contact_names(c)]]
    if len(exact) == 1:
        return exact[0]
    exact = [c for c in contacts if c["name"].lower() == name or name in [a.lower() for a in c.get("aliases", [])]]
    if exact:
        return exact[0]
    part = [c for c in contacts if name in c["name"].lower() or c["name"].lower() in name]
    return part[0] if len(part) == 1 else None


TEXT_CMD = re.compile(
    r"^\s*(please\s+)?(text|txt|sms|send (a )?(text|sms)( message)? to|save\s+.{1,40}?\s+(number|phone|cell))\b"  # "text Mom ...", "save X's number"
    r"|\b(send|shoot|write)\s+[A-Za-z][\w'-]*\s+a\s+(text|txt|message)\b"                                            # "send Sam a text ..."  
    r"|\btext\s+(her|him|them)\b"
    r"|^\s*(please\s+)?(text|txt|sms|message|msg)\s*[-:,]?\s*\+?\d"                                                                                   # "... text her ..."
    r"|\b[A-Za-z][\w'-]*('s)?\s+(phone\s+)?(number|cell)\s*(is|:)",                                                  # "Sam's number is ..."  
    re.I)
# "send it", "send that text", "ok send that to Sam", "use Phone Link", "send it via phone link": approve the draft just shown
SEND_IT_RE = re.compile(r"^\s*(ok(ay)?[,.!]?\s+)?(please\s+)?(send|use|via|with|using)\b.{0,60}?\b(it|that|this|the (text|message)|"
                        r"phone ?link|windows phone ?link)\b.{0,60}$", re.I | re.S)
INSTRUCTION_BODY = re.compile(r"\b(phone ?link|send (it|this|that)|text (her|him|them)|using|via)\b", re.I)


def looks_like_text(text):
    """Texting requests: the patterns above, or a saved contact's name with message/text/tell/let ... know."""
    if TEXT_CMD.search(text):
        return True
    names = [n for c in _load(CONTACTS_FILE, []) for n in contact_names(c)]
    if last_draft() and last_draft().get("name"):
        names.append(last_draft()["name"])
    if ANY_NUMBER.search(text) and re.search(r"\b(text|txt|sms|message|msg|tell|send|reply|ping|hit\s+up)\b", text, re.I):
        return True
    # any mention of texting: the texting AI decides, and hands it to the general AI if it isn't about a text
    if re.search(r"\b(text|txt|sms|texting)\b|\bsend\b.{0,40}\bmessage\b", text, re.I):
        return True
    # right after a draft: "tell him I'm outside", "text her again", "reply that I'll be late", "same thing to Sam"
    if last_draft() and re.search(r"\b(text|txt|tell|reply|message|msg|send|ping)\b", text, re.I) and \
            re.search(r"\b(him|her|them|again|same|back|that|also)\b", text, re.I):
        return True
    return any(re.search(r"(?<![\w])" + re.escape(n) + r"(?![\w])", text, re.I) for n in names) and \
        bool(re.search(r"\b(message|text|txt|sms|tell|ping|send|let\s+\w+\s+know)\b", text, re.I))


def remember_draft(number, name, body):
    with lock:
        st = state_get()
        st["last_draft"] = {"number": number, "name": name, "body": body, "t": time.time()}
        st["last_text_to"] = name or number
        _save(STATE_FILE, st)


def last_draft():
    d = state_get().get("last_draft")
    return d if d and time.time() - d.get("t", 0) < 3600 else None


def offer_send(number, name, body):
    """Remember the draft; with Phone Link available, ask for YES; else the copy version on Telegram."""
    remember_draft(number, name, body)
    who = f"{name} ({number})" if name else number
    if phonelink_ready():
        set_pending({"kind": "sms", "number": number, "name": name, "body": body})
        return f"📱 To {who}:\n\"{body}\"\n\nSend it with Phone Link? Reply YES (or NO)."
    r = text_action({"action": "draft", "to": number, "body": body})
    tail = ("It's on Telegram: tap the grey text to copy it, then paste it in Messages and press Send. "
            "(Phone Link sending needs the Secretary app running.)" if r.get("telegram_link_sent") else "Copy it into Messages and press Send.")
    return f"📱 Text for {who}:\n\"{body}\"\n\n{tail}"


def send_last_draft(text=""):
    """'send it' right after a draft. Each draft goes out once; 'send it again' to repeat it."""
    d = last_draft()
    if not d:
        return None
    if not phonelink_ready():
        return "Phone Link sending needs the Secretary app running on the PC. Start it, then say \"send it\" again."
    again = re.search(r"\bagain\b", text or "", re.I)
    if d.get("sent") and not again:
        return f"I already sent that to {d['name'] or d['number']}. Say \"send it again\" to send it once more."
    dup = recent_duplicate(d["number"], d["body"])
    if dup and not again:
        return f"That exact text went to {d['name'] or d['number']} {int(time.time() - dup.get('ts', 0))} s ago. Say \"send it again\" to repeat it."
    item = outbox_add(d["number"], d["name"], d["body"])
    mark_draft_sent()
    return f"📤 Sending to {d['name'] or d['number']} with Phone Link: \"{d['body']}\" (#{item['id']})"


def mark_draft_sent():
    with lock:
        st = state_get()
        if st.get("last_draft"):
            st["last_draft"]["sent"] = True
            _save(STATE_FILE, st)


VERB = r"(?:(?:can|could|would|will)\s+you\s+|pls\s+|please\s+)*(?:text|txt|sms|message|msg|send\s+(?:a\s+)?(?:text|message|sms)(?:\s+message)?\s+to)"
BODY_SEP = r"(?:\s*[-:,]\s*|\.\s+|\s+(?:saying|that|to\s+say|and\s+say)\s+|\s+)"
RAW_NUMBER_TEXT = re.compile(r"^\s*" + VERB + r"\s*[-:,]?\s*(?P<num>\+?\d[\d\s().-]{5,}\d)" + BODY_SEP + r"(?P<body>\S.*)$", re.I | re.S)
NAME_AT_NUMBER = re.compile(r"^\s*" + VERB + r"\s+(?P<name>[A-Za-z][\w'-]*)\s+(?:at|on|@|number)\s*:?\s*(?P<num>\+?\d[\d\s().-]{5,}\d)"
                            + BODY_SEP + r"(?P<body>\S.*)$", re.I | re.S)
ANY_NUMBER = re.compile(r"\+?\d[\d\s().-]{8,}\d")
NAME_TEXT = re.compile(r"^\s*" + VERB + r"\s+(?P<name>[A-Za-z][\w'-]*)(?:\s*[-:,]\s*|\s+(?:saying|that|to\s+say|and\s+say)\s+)(?P<body>\S.*)$", re.I | re.S)
OVERWRITE_RE = re.compile(r"\b(new|change|changed|update|updated|different)\b", re.I)


def unquote(s):
    s = (s or "").strip()
    return s[1:-1].strip() if len(s) > 1 and s[0] == s[-1] and s[0] in "\"'“”" else s.strip("“”")


NUM = r"(?P<num>\+?\d[\d\s().-]{5,}\d)"
CONTACT_SET = re.compile(r"^\s*(?:please\s+)?(?:(?:save|add|update|change|set|fix)\s+)?(?:contact\s+)?(?P<name>[A-Za-z][\w' /&.-]{0,40}?)"
                         r"(?:['’]s|s['’])?\s+(?:new\s+)?(?:phone\s+|cell\s+|mobile\s+)?(?:number|#|num)\s*"
                         r"(?:is|should\s+be|=|:|to|is\s+now|changed\s+to)\s*" + NUM + r"\s*[.!]?\s*$", re.I)
CONTACT_SAVE_AS = re.compile(r"^\s*(?:please\s+)?(?:save|add|store)\s+(?:the\s+number\s+)?" + NUM +
                             r"\s+(?:as|for|under)\s+(?P<name>[A-Za-z][\w' /&.-]{0,40}?)\s*[.!]?\s*$", re.I)
CONTACT_LAST_AS = re.compile(r"^\s*(?:please\s+)?(?:save|update|change|name|set|call|label|rename)\s+(?:that|the|this)\s+(?:last\s+)?"
                             r"(?:number|contact|one|person)\s+(?:as|to|for|under)\s+(?P<name>[A-Za-z][\w' /&.-]{0,40}?)\s*[.!]?\s*$", re.I)
CONTACT_DEL = re.compile(r"^\s*(?:delete|remove|forget)\s+(?:(?:the\s+)?contact\s+(?P<a>[A-Za-z][\w' /&.-]{0,40}?)|"
                         r"(?P<b>[A-Za-z][\w' /&.-]{0,40}?)(?:['’]s)\s+(?:number|contact))\s*[.!]?\s*$", re.I)
CONTACT_LIST = re.compile(r"^\s*(?:show|list|what are)\s+(?:me\s+)?(?:my\s+)?(?:saved\s+)?contacts\s*\??\s*$", re.I)


def save_contact_exact(name, number):
    """Explicit save/update from you: replaces the number if the contact exists (matched by name, alias or close spelling)."""
    name = re.sub(r"\s+", " ", name).strip(" .")
    number = clean_number(number)
    if not name or not number:
        return "I need a name and a phone number."
    with lock:
        contacts = _load(CONTACTS_FILE, [])
        old = next((c for c in contacts if norm_name(name) in [norm_name(n) for n in contact_names(c)]), None)
        if old is None:
            import difflib
            close = [c for c in contacts if difflib.SequenceMatcher(None, norm_name(name), norm_name(c["name"])).ratio() > 0.85]
            old = close[0] if len(close) == 1 else None
        if old:
            was = old["number"]
            old["number"] = number
            _save(CONTACTS_FILE, contacts)
            return (f"Updated {old['name']}: {number} (was {was})." if was != number else f"{old['name']} is already {number}.")
        contacts.append({"name": name[:60], "number": number, "aliases": []})
        _save(CONTACTS_FILE, contacts)
    return f"Saved {name}: {number} (only on this PC). Edit contacts any time: Secretary app > Contacts."


def contact_cmd(text):
    """Contact edits typed in chat. Returns the reply, or None if the message isn't one."""
    m = CONTACT_LIST.match(text)
    if m:
        cs = _load(CONTACTS_FILE, [])
        return ("Your contacts:\n" + "\n".join(f"- {c['name']}: {c['number']}" + (f" (also {', '.join(c['aliases'])})" if c.get("aliases") else "")
                                                for c in cs)) if cs else "No contacts saved yet. Add them in Secretary app > Contacts."
    m = CONTACT_DEL.match(text)
    if m:
        c = find_contact(m.group("a") or m.group("b"))
        if not c:
            return f"I don't have a contact called {m.group('a') or m.group('b')}."
        with lock:
            _save(CONTACTS_FILE, [x for x in _load(CONTACTS_FILE, []) if x["name"] != c["name"]])
        return f"Deleted {c['name']} ({c['number']})."
    m = CONTACT_SAVE_AS.match(text) or CONTACT_SET.match(text)
    if m and clean_number(m.group("num")) and not re.match(r"(?i)^(text|txt|sms|message|msg|send)\b", m.group("name")):
        return save_contact_exact(m.group("name"), m.group("num"))
    m = CONTACT_LAST_AS.match(text)
    if m:
        d = state_get().get("last_draft")
        if not d:
            return "Which number? Say e.g. \"save 408-555-0199 as Max\"."
        return save_contact_exact(m.group("name"), d["number"])
    return None


def plan_text(text, history=""):
    """Works out (save, number, name, body) for a texting request. No side effects: safe to dry-run.
    Number + message and 'text <saved name>: message' are parsed without AI (message kept word for word)."""
    contacts = _load(CONTACTS_FILE, [])
    d = last_draft()
    m = RAW_NUMBER_TEXT.match(text)
    if m and clean_number(m.group("num")):
        number = clean_number(m.group("num"))
        known = next((c for c in contacts if c["number"] == number), None)
        return {"number": number, "name": known["name"] if known else "", "body": unquote(m.group("body")), "how": "exact"}
    m = NAME_AT_NUMBER.match(text)  # "text Alex at 925-555-0142: hello!"
    if m and clean_number(m.group("num")):
        return {"number": clean_number(m.group("num")), "name": m.group("name"), "body": unquote(m.group("body")), "how": "exact"}
    m = NAME_TEXT.match(text)
    if m:
        c = find_contact(m.group("name"))
        if c:
            return {"number": c["number"], "name": c["name"], "body": unquote(m.group("body")), "how": "exact"}
        if m.group("name").lower() in ("her", "him", "them") and d:
            return {"number": d["number"], "name": d["name"], "body": unquote(m.group("body")), "how": "exact"}
    # anything else: the AI reads the request WITH the conversation, contacts and last draft; code then checks the result
    book = "\n".join(f"- {c['name']}" + (f" (also: {', '.join(c['aliases'])})" if c.get("aliases") else "") + f": {c['number']}"
                     for c in contacts) or "(none saved)"
    last = (f"to {d['name'] or ''} {d['number']}: \"{d['body']}\"" + (" (already sent)" if d.get("sent") else " (not sent yet)")) if d else "(none)"
    req = fast_json(f"""You handle text messages (SMS) for the user. Decide what they want from their latest message, using the
recent conversation for context (e.g. "him", "that number", "same text to Alex", an answer to a question you asked).

SAVED CONTACTS (name: number):
{book}
LAST DRAFT: {last}
RECENT CONVERSATION:
{(history or '(none)')[-2500:]}

LATEST MESSAGE: {text}

Reply with JSON only:
{{"intent": "send_text" | "save_contact" | "save_and_send" | "not_texting" | "unclear",
  "to_name": "recipient's name if any, else empty",
  "to_number": "recipient's phone number exactly as written in the message, conversation or contacts, else empty",
  "body": "the text message to send. Use the user's own words; if they describe it (\\"tell him I'm late\\"), write it the way
           they'd text it, first person. Never judge, soften or censor. Empty if unknown.",
  "save": {{"name": "", "number": ""}} or null (only if the user gives a name AND a number to remember),
  "question": "if unclear: one short question to ask the user, else empty"}}
Never invent a phone number. If the recipient or the message is unknown, use intent "unclear" and ask.""", max_tokens=350)
    plan = {"how": "ai", "intent": str(req.get("intent") or "")}
    lead = re.match(r"^\s*" + VERB + r"\s+(?P<name>[A-Za-z][\w'-]*)\s*[-:,]?\s*(?P<body>.*)$", text, re.I | re.S)
    if plan["intent"] == "not_texting" and lead:  # "text Bob hi there" IS a text, whatever the AI thought
        plan["intent"] = "unclear"
        if not req.get("to_name") and lead.group("name").lower() not in ("her", "him", "them", "me"):
            req["to_name"] = lead.group("name")
        if not req.get("body"):
            req["body"] = lead.group("body")
    if plan["intent"] == "not_texting":
        return plan
    text_digits = re.sub(r"\D", "", text + " " + (history or ""))
    sv = req.get("save") if isinstance(req.get("save"), dict) else None
    if sv and clean_number(sv.get("number")) and re.sub(r"\D", "", str(sv["number"]))[-7:] in re.sub(r"\D", "", text) \
            and str(sv.get("name") or "").strip() and norm_name(str(sv["name"]).split("/")[0]) in norm_name(text):
        plan["save"] = {"name": str(sv["name"]).strip()[:60], "number": clean_number(sv["number"])}
        contacts = contacts + [plan["save"]]
    body = unquote(str(req.get("body") or ""))
    name = str(req.get("to_name") or "").strip()
    raw = str(req.get("to_number") or "").strip()
    number = clean_number(raw)
    # the number must come from you (this message or the conversation) or your contacts, never from the AI's imagination
    if number and not (re.sub(r"\D", "", number)[-7:] in text_digits or any(c["number"] == number for c in contacts)
                       or (d and d["number"] == number)):
        number = ""
    if not number and name:
        c = next((c for c in contacts if c["name"].lower() == name.lower()), None) or find_contact(name)
        if c:
            number, name = c["number"], c["name"]
    if not number and ANY_NUMBER.search(text) and clean_number(ANY_NUMBER.search(text).group(0)):
        number = clean_number(ANY_NUMBER.search(text).group(0))
    typed = ANY_NUMBER.search(text)
    if typed and clean_number(typed.group(0)):  # you typed a number: that's the recipient, whatever the chat said before
        if number != clean_number(typed.group(0)):
            number, name = clean_number(typed.group(0)), ""
        if name and norm_name(name.split("/")[0]) not in norm_name(text):
            name = ""
    if number and not name:
        known = next((c for c in contacts if c["number"] == number), None)
        name = known["name"] if known else ""
    # a recipient must be MENTIONED: its number/name in your message or the chat, or "him/her/same" after a draft.
    # (stops "text my mom" turning into whichever contact the AI guesses)
    said = (text + " " + (history or "")).lower()
    digits_ok = number and re.sub(r"\D", "", number)[-7:] in text_digits
    name_ok = name and any(re.search(r"(?<![\w])" + re.escape(n.lower()) + r"(?![\w])", said)
                           for n in (contact_names(find_contact(name) or {"name": name})))
    pron_ok = d and number == d["number"] and re.search(r"\b(him|her|them|same|again|that number|back)\b", text, re.I)
    if number and not (digits_ok or name_ok or pron_ok):
        plan["error"] = f"Who is that? I don't have a saved contact for it. Send the number, e.g. \"text 925-555-1234: ...\"" \
            if not name else f"Did you mean {name} ({number})? Say \"text {name}: ...\", or add the name you used under Other names on the Contacts page."
        number = ""
    # the body must be the message, not your instruction ("let Sam know I'm late" -> "I'm late")
    body = re.sub(r"^\s*(?:please\s+)?(?:let\s+\S+\s+know|tell\s+\S+|text\s+\S+|message\s+\S+|say)\s+(?:that\s+)?", "", body,
                  flags=re.I) if re.search(r"^\s*(?:please\s+)?(?:let\s+\S+\s+know|tell|text|message|say)\b", body, re.I) else body
    plan.update(number=number, name=name, body=body.strip())
    if plan.get("error"):
        return plan
    if plan["intent"] == "save_contact" and plan.get("save"):
        plan["body"] = ""
        return plan
    if not number:
        plan["error"] = (req.get("question") or "").strip() or (
            f"I don't have a number for {name}. Send it, e.g. \"text {name} at 925-555-1234: ...\"" if name else
            "Who should I send it to? A saved name or a number.")
    elif not body:
        plan["error"] = (req.get("question") or "").strip() or f"What should the text to {name or number} say?"
    return plan


def fast_text(text, history=""):
    """Texts skip the n8n agent. Saves contacts only when you give a name + number, never overwrites one unless you say
    'new number', and never guesses a recipient."""
    plan = plan_text(text, history)
    out = []
    if plan.get("intent") == "not_texting":
        return None
    if plan.get("save"):
        r = text_action({"action": "save_contact", "name": plan["save"]["name"], "number": plan["save"]["number"],
                         "overwrite": bool(OVERWRITE_RE.search(text))})
        out.append(r.get("error") or f"Saved {r['saved_contact']['name']}: {r['saved_contact']['number']} (only on this PC).")
        if r.get("error"):
            return "\n".join(out)
    if plan.get("error"):
        # remember the open question, so your next message is taken as the answer
        if plan.get("number") and not plan.get("body"):
            set_pending({"kind": "text_body", "number": plan["number"], "name": plan.get("name", "")})
        elif plan.get("body") and not plan.get("number"):
            set_pending({"kind": "text_to", "body": plan["body"]})
        return "\n".join(out + [plan["error"]])
    if plan.get("body") and not plan.get("number"):
        set_pending({"kind": "text_to", "body": plan["body"]})
        return "\n".join(out + [f"Who should I send \"{plan['body']}\" to? A saved name or a number."])
    if plan.get("number") and not plan.get("body"):
        set_pending({"kind": "text_body", "number": plan["number"], "name": plan.get("name", "")})
        return "\n".join(out + [f"What should the text to {plan.get('name') or plan['number']} say?"])
    if not plan.get("number") or not plan.get("body"):
        return "\n".join(out) or "Who should I text, and what should it say? (e.g. \"text 925-555-1234 hey, on my way\")"
    out.append(offer_send(plan["number"], plan.get("name", ""), plan["body"]))
    return "\n\n".join(out)


def text_action(q):
    action = (q.get("action") or "draft").lower()
    if action in ("save_contact", "add_contact", "contact"):
        name, number = (q.get("name") or q.get("to") or "").strip(), clean_number(q.get("number"))
        if not name or not number:
            return {"error": "need a name and a phone number"}
        old = next((c for c in _load(CONTACTS_FILE, []) if c["name"].lower() == name.lower()), None)
        if old and old["number"] != number and str(q.get("overwrite")).lower() not in ("true", "1", "yes"):
            return {"error": f"{old['name']} is already saved as {old['number']}. I didn't change it. "
                             f"Say \"{old['name']}'s new number is ...\" to replace it."}
        with lock:
            contacts = [c for c in _load(CONTACTS_FILE, []) if c["name"].lower() != name.lower()]
            contacts.append({"name": name[:60], "number": number,
                             "aliases": [a.strip() for a in (q.get("aliases") or "").split(",") if a.strip()][:5]})
            _save(CONTACTS_FILE, contacts)
        return {"saved_contact": {"name": name, "number": number}}
    if action in ("contacts", "list"):
        return {"contacts": _load(CONTACTS_FILE, [])}
    if action in ("delete_contact", "remove_contact"):
        with lock:
            contacts = [c for c in _load(CONTACTS_FILE, []) if c["name"].lower() != (q.get("name") or "").strip().lower()]
            _save(CONTACTS_FILE, contacts)
        return {"deleted": q.get("name")}
    # draft
    body = (q.get("body") or q.get("text") or "").strip()
    to = (q.get("to") or q.get("name") or "").strip()
    if not body:
        return {"error": "what should the text say?"}
    number = clean_number(q.get("number")) or clean_number(to)
    contact = None if number else find_contact(to)
    if contact:
        number, to = contact["number"], contact["name"]
    elif number:  # a bare number: show the contact's name if we know it
        known = next((c for c in _load(CONTACTS_FILE, []) if c["number"] == number), None)
        to = known["name"] if known else ""
    if to and not number:
        return {"error": f"I don't have a number for {to}. Say e.g. \"save {to}'s number as 555-123-4567\" (it stays on this PC), "
                         "or give the number in the request."}
    # Telegram doesn't open sms: links, so: a header with the (tappable) number, then the text alone in a code block,
    # which Telegram copies with one tap. The user pastes it into Messages and presses Send.
    who = f"{to}: {number}" if to and number else (number or "anyone (pick the contact in Messages)")
    sent = False
    if TG_TOKEN and TG_CHAT and q.get("copy", True):
        try:
            tg_api("sendMessage", chat_id=TG_CHAT, parse_mode="HTML", disable_web_page_preview=True,
                   text=f"📱 <b>Text for {html.escape(who)}</b>\nTap the text below to copy it, open Messages, paste, press Send.")
            r = tg_api("sendMessage", chat_id=TG_CHAT, parse_mode="HTML", text=f"<code>{html.escape(body)}</code>")
            sent = bool((r or {}).get("ok"))
        except Exception as e:
            log("text draft: Telegram failed", e)
    if q.get("via_agent") and number and phonelink_ready():
        return {"drafted_for": who, "body": body, "question_for_user": offer_send(number, to, body),
                "note": "Show the user the question_for_user text exactly. It is sent only after they reply YES."}
    return {"drafted_for": who, "body": body, "telegram_link_sent": sent, "number": number, "name": to,
            "note": "Sent the text to the user on Telegram, ready to copy (one tap) and paste into Messages. You did NOT send the text; the user does." if sent else
                    "Telegram isn't set up, so tell the user the text to copy."}


import base64

# ---------------------------------------------------------------- Pending "reply YES" actions
# Some things need your OK first (sending a text, adding a calendar event from a photo, adding to-dos from a voice note).
# The secretary asks, remembers the question for 1 hour, and acts only on a clear yes. Anything else cancels it.
YES_RE = re.compile(r"^\s*(yes|yep|yeah|ya|y|sure|ok(ay)?|send( it)?|do it|go ahead|add (it|them)|please( do)?|confirm(ed)?)\s*[.!]*\s*$", re.I)
NO_RE = re.compile(r"^\s*(no|nope|nah|n|cancel|stop|don'?t( send)?|never ?mind)\s*[.!]*\s*$", re.I)


def set_pending(p):
    with lock:
        st = state_get()
        st["pending"] = dict(p, t=time.time())
        _save(STATE_FILE, st)


def pop_pending():
    with lock:
        st = state_get()
        p = st.pop("pending", None)
        _save(STATE_FILE, st)
    return p if p and time.time() - p.get("t", 0) < 3600 else None


def handle_pending(text):
    """Returns a reply if the message answered a pending question, else None."""
    p = state_get().get("pending")
    if not p or time.time() - p.get("t", 0) > 3600:
        return None
    if NO_RE.match(text):
        pop_pending()
        return "OK, I won't."
    if p["kind"] == "text_body":  # "What should the text say?" -> this message IS the text (word for word)
        pop_pending()
        return offer_send(p["number"], p.get("name", ""), unquote(text))
    if p["kind"] == "text_to":    # "Who should I send it to?" -> this message is the number or a saved name
        pop_pending()
        number = clean_number(text) if re.sub(r"\D", "", text) else ""
        contact = None if number else find_contact(text.strip())
        if contact:
            number = contact["number"]
        if not number:
            return f"I couldn't find \"{text.strip()}\" in your contacts. Send the number, e.g. 925-555-1234."
        known = next((c for c in _load(CONTACTS_FILE, []) if c["number"] == number), None)
        return offer_send(number, contact["name"] if contact else (known["name"] if known else ""), p["body"])
    if not YES_RE.match(text):
        pop_pending()  # moved on to something else: forget the question
        return None
    p = pop_pending()
    if p["kind"] == "sms":
        remember_draft(p["number"], p.get("name", ""), p["body"])
        dup = recent_duplicate(p["number"], p["body"])
        if dup:
            return (f"That exact text went to {p.get('name') or p['number']} {int(time.time() - dup.get('ts', 0))} s ago, "
                    "so I didn't send it again. Say \"send it again\" if you meant to.")
        item = outbox_add(p["number"], p.get("name", ""), p["body"])
        mark_draft_sent()
        return f"📤 Sending to {p.get('name') or p['number']} with Phone Link... (#{item['id']})"
    if p["kind"] == "calendar":
        e = p["event"]
        when = f"on {e['date']}" + (f" from {e['start']}" if e.get("start") else "") + (f" to {e['end']}" if e.get("end") else "")
        return post_n8n({"chatId": current_session(), "history": "", "profile": profile_text(),
                         "text": f"Add a calendar event titled \"{e['title']}\" {when}" + (f" at {e['location']}" if e.get("location") else "")
                                 + ". Use exactly these details and call calendar_add_event."})
    if p["kind"] == "todos":
        for it in p["items"]:
            notes_action({"action": "add", "kind": "todo", "text": it})
        return f"Added {len(p['items'])} to-do(s)."
    return None


# ---------------------------------------------------------------- Phone Link outbox (texts you approved)
# Only approved texts go in here. The Secretary app on the PC picks them up and sends them with tools\phonelink_send.ps1.
OUTBOX_FILE = os.path.join(DATA_DIR, "outbox.json")


def phonelink_ready():
    return time.time() - state_get().get("app_seen", 0) < 90


def recent_duplicate(number, body, seconds=120):
    """The same text to the same number queued or sent in the last 2 minutes (stops accidental repeats)."""
    now = time.time()
    for x in reversed(_load(OUTBOX_FILE, [])):
        if x["number"] == number and x["body"] == body and x["status"] in ("approved", "sending", "sent") \
                and now - x.get("ts", 0) < seconds:
            return x
    return None


def outbox_add(number, name, body):
    with lock:
        box = _load(OUTBOX_FILE, [])
        item = {"id": max([x["id"] for x in box], default=0) + 1, "number": number, "name": name, "body": body,
                "status": "approved", "created": datetime.now(TZ).strftime("%Y-%m-%d %H:%M"), "ts": time.time()}
        box.append(item)
        _save(OUTBOX_FILE, box[-200:])
    return item


def outbox_poll():
    with lock:
        st = state_get()
        st["app_seen"] = time.time()
        _save(STATE_FILE, st)
        box = _load(OUTBOX_FILE, [])
        ready = [x for x in box if x["status"] == "approved"]
        for x in ready:
            x["status"] = "sending"
        if ready:
            _save(OUTBOX_FILE, box)
    return {"send": ready}


def outbox_result(q):
    with lock:
        box = _load(OUTBOX_FILE, [])
        item = next((x for x in box if str(x["id"]) == str(q.get("id"))), None)
        if not item:
            return {"error": "not found"}
        ok = str(q.get("ok")).lower() in ("true", "1", "yes")
        item.update(status="sent" if ok else "failed", error=q.get("error"), done=datetime.now(TZ).strftime("%H:%M"))
        _save(OUTBOX_FILE, box)
    who = item["name"] or item["number"]
    if ok:
        msg = f"✅ Sent to {who}: \"{item['body']}\""
    else:
        msg = f"⚠️ Couldn't send to {who} with Phone Link ({q.get('error')}). Here it is to send yourself:"
        text_action({"action": "draft", "to": item["number"], "body": item["body"]})  # copy version on Telegram
    conv_add(current_session(), "assistant", msg, "phonelink")
    deliver(msg, urgent=True)
    return {"ok": True}


# ---------------------------------------------------------------- Voice: Telegram voice messages, app microphone, voice notes
# Whisper "small" runs on the CPU (int8) so it never competes with the AI models for GPU memory.
WHISPER = {"model": None, "last": 0}
WHISPER_IDLE_S = 600  # unload after 10 idle minutes to give the RAM back (reloads in ~7 s on the next voice message)
WHISPER_LOCK = threading.Lock()
NOTES_DIR = "/notes"  # = Documents\Secretary Notes
VOICE_NOTE_RE = re.compile(r"^\s*(take a |make a |save a )?(voice )?note( to self)?\s*[:,.-]\s*|^\s*note to self\b\s*[:,.-]?\s*", re.I)


def decode_audio16k(path):
    """Any audio (Telegram .oga, browser .webm, .wav, .m4a) -> 16 kHz mono float32, which is what Whisper wants.
    Done here because faster-whisper 1.2.1's own decoder passes an option that PyAV 19 removed."""
    import av
    import numpy as np
    parts = []
    with av.open(path) as container:
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for frame in container.decode(stream):
            for f in resampler.resample(frame):
                parts.append(f.to_ndarray().reshape(-1))
        for f in resampler.resample(None):
            parts.append(f.to_ndarray().reshape(-1))
    return (np.concatenate(parts) if parts else np.zeros(0, dtype=np.int16)).astype(np.float32) / 32768.0


def whisper_idle_unload():
    if WHISPER["model"] is not None and time.time() - WHISPER["last"] > WHISPER_IDLE_S:
        with WHISPER_LOCK:
            WHISPER["model"] = None
        import gc
        gc.collect()
        log("voice: Whisper unloaded after 10 idle minutes")


def transcribe(audio, suffix=".ogg"):
    from faster_whisper import WhisperModel
    path = f"/tmp/voice-{threading.get_ident()}{suffix}"
    with open(path, "wb") as f:
        f.write(audio)
    with WHISPER_LOCK:
        if WHISPER["model"] is None:
            WHISPER["model"] = WhisperModel("small", device="cpu", compute_type="int8", download_root="/models/whisper", cpu_threads=8)
        segs, info = WHISPER["model"].transcribe(decode_audio16k(path), vad_filter=True, beam_size=1)
        text = " ".join(s.text.strip() for s in segs).strip()
        WHISPER["last"] = time.time()
    try:
        os.remove(path)
    except OSError:
        pass
    return text, info.language, round(info.duration, 1)


def fast_json(prompt, images=None, max_tokens=700):
    msg = {"role": "user", "content": prompt}
    if images:
        msg["images"] = images
    data, _ = http_json(f"{os.environ.get('OLLAMA_URL', 'http://host.docker.internal:11434')}/api/chat", "POST", {
        "model": FAST_MODEL, "stream": False, "think": False, "format": "json", "keep_alive": "30m",
        "options": {"num_ctx": FAST_CTX, "temperature": 0, "num_predict": max_tokens}, "messages": [msg]}, timeout=300)
    try:
        return json.loads(((data or {}).get("message") or {}).get("content", "{}"))
    except json.JSONDecodeError:
        return {}


def fast_text_reply(prompt, images=None, max_tokens=1200):
    msg = {"role": "user", "content": prompt}
    if images:
        msg["images"] = images
    data, _ = http_json(f"{os.environ.get('OLLAMA_URL', 'http://host.docker.internal:11434')}/api/chat", "POST", {
        "model": FAST_MODEL, "stream": False, "think": False, "keep_alive": "30m",
        "options": {"num_ctx": FAST_CTX, "temperature": 0.2, "num_predict": max_tokens}, "messages": [msg]}, timeout=300)
    return clean_text(((data or {}).get("message") or {}).get("content", ""))


def write_note_file(title, kind, sections, source_text=""):
    now = datetime.now(TZ)
    slug = re.sub(r"[^A-Za-z0-9]+", " ", title).strip()[:60].strip() or kind
    fname = f"{now.strftime('%Y-%m-%d %H%M')} {slug}.md"
    os.makedirs(NOTES_DIR, exist_ok=True)
    lines = [f"# {title}", "", f"*{kind} · {now.strftime('%B %d, %Y, %I:%M %p').replace(' 0', ' ')}*", ""]
    for head, body in sections:
        if body:
            lines += [f"## {head}", "", body, ""]
    if source_text:
        lines += ["## Transcript" if kind == "Voice note" else "## Text", "", source_text, ""]
    with open(os.path.join(NOTES_DIR, fname), "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines))
    return fname


def save_voice_note(transcript):
    today = datetime.now(TZ).date()
    dates = "; ".join((today + timedelta(days=i)).strftime("%a %b %d").replace(" 0", " ") for i in range(14))
    out = fast_json(f"""{ACADEMIC_NOTE}
Organize this voice note. Today is {today.strftime('%A %B %d, %Y')}. Next 14 days: {dates}.
Days already worked out from the note (use exactly these): {resolve_day_phrases(transcript, today) or '(none)'}.
Reply with JSON only: {{"title": "short title", "summary": "2-3 sentences", "key_points": ["..."], "action_items": ["short to-do, with day if said"]}}

VOICE NOTE:
{transcript[:20000]}""")
    title = (out.get("title") or "Voice note").strip()[:80]
    points = "\n".join(f"- {p}" for p in out.get("key_points") or [] if isinstance(p, str))
    actions = [a.strip() for a in out.get("action_items") or [] if isinstance(a, str) and a.strip()][:8]
    fname = write_note_file(title, "Voice note", [("Summary", out.get("summary", "")), ("Key points", points),
                                                   ("Action items", "\n".join(f"- [ ] {a}" for a in actions))], transcript)
    notes_action({"action": "add", "kind": "note", "text": f"Voice note: {title} (Documents\\Secretary Notes\\{fname})"})
    reply = f"📝 Saved voice note \"{title}\".\n{out.get('summary', '')}".strip()
    if actions:
        set_pending({"kind": "todos", "items": actions})
        reply += "\n\nAction items:\n" + "\n".join(f"- {a}" for a in actions) + "\n\nAdd them as to-dos? Reply YES."
    return reply


def voice_api(q):
    raw = base64.b64decode(q.get("audio") or "")
    if len(raw) < 500:
        return {"error": "no audio recorded"}
    mime = q.get("mime") or ""
    suffix = ".webm" if "webm" in mime else (".ogg" if "ogg" in mime else (".mp4" if "mp4" in mime else ".wav"))
    t = time.time()
    text, lang, dur = transcribe(raw, suffix)
    res = {"text": text, "language": lang, "seconds": round(time.time() - t, 1), "audio_seconds": dur}
    if q.get("mode") == "note" and text:
        res["note"] = save_voice_note(text)
    return res


# ---------------------------------------------------------------- Vision: photos (Telegram) and screenshots (Ctrl+Alt+V)
# The fast model (qwen3.5) can see images. Photos are sorted into flyer / receipt / homework / whiteboard / other.
EXPENSES_FILE = os.path.join(DATA_DIR, "expenses.json")
EXPENSE_CATS = ["food", "groceries", "transport", "school", "shopping", "bills", "health", "fun", "other"]


def expense_add(merchant, total, date, category, source="receipt photo"):
    with lock:
        ex = _load(EXPENSES_FILE, [])
        item = {"id": max([e["id"] for e in ex], default=0) + 1, "merchant": (merchant or "?")[:80], "total": round(float(total), 2),
                "date": date or datetime.now(TZ).strftime("%Y-%m-%d"), "category": category if category in EXPENSE_CATS else "other",
                "source": source}
        ex.append(item)
        _save(EXPENSES_FILE, ex)
    month = item["date"][:7]
    spent = sum(e["total"] for e in ex if e["date"][:7] == month)
    return item, spent


def handle_image(raw, caption="", source="telegram"):
    b64 = base64.b64encode(raw).decode()
    today = datetime.now(TZ).date()
    dates = "; ".join((today + timedelta(days=i)).strftime("%a %b %d = %Y-%m-%d").replace(" 0", " ") for i in range(21))
    info = fast_json(f"""Look at this image.{(' The user wrote: "' + caption + '".') if caption else ''}
What is it, and what data does it hold? Today is {today.isoformat()}. Upcoming dates: {dates}.
Reply with JSON only: {{"kind": "flyer|receipt|homework|whiteboard|other", "summary": "one sentence",
"event": {{"title": "", "date": "YYYY-MM-DD", "start": "HH:MM", "end": "HH:MM", "location": ""}} (only for an event flyer/poster/invite, else null),
"receipt": {{"merchant": "", "date": "YYYY-MM-DD", "total": 0.0, "category": "{'|'.join(EXPENSE_CATS)}"}} (only for a receipt, else null)}}""",
                     images=[b64], max_tokens=400)
    kind = (info.get("kind") or "other").lower()
    ask = caption.strip()
    if ask and not re.search(r"\b(add|calendar|log|expense|explain|solve|notes?)\b", ask, re.I):
        kind = "question"  # the user asked something specific about the photo
    if kind == "flyer" and isinstance(info.get("event"), dict) and info["event"].get("date"):
        e = info["event"]
        set_pending({"kind": "calendar", "event": e})
        when = e["date"] + (f", {e['start']}" if e.get("start") else "") + (f"-{e['end']}" if e.get("end") else "")
        return f"📅 Looks like an event: {e.get('title') or 'Event'}\n{when}" + (f" at {e['location']}" if e.get("location") else "") + \
               "\n\nAdd it to your calendar? Reply YES."
    if kind == "receipt" and isinstance(info.get("receipt"), dict) and info["receipt"].get("total"):
        r = info["receipt"]
        try:
            item, spent = expense_add(r.get("merchant"), r["total"], r.get("date"), r.get("category"))
        except (TypeError, ValueError):
            return "I couldn't read the total on that receipt clearly. Can you send a sharper photo?"
        return (f"🧾 Logged ${item['total']:,.2f} at {item['merchant']} ({item['category']}, {item['date']}).\n"
                f"Spent this month so far: ${spent:,.2f}. (Say \"delete expense #{item['id']}\" if that's wrong.)")
    if kind == "homework":
        return fast_text_reply(f"""{ACADEMIC_NOTE}
This is a homework or study problem. Teach it: explain the idea, then solve it step by step, showing each step and why,
then give the final answer clearly at the end. Plain text, no markdown headings.{(' The student asks: ' + ask) if ask else ''}""", [b64])
    if kind == "whiteboard":
        out = fast_json("""Turn this whiteboard / handwritten page / slide into clean study notes.
Reply with JSON only: {"title": "short title", "notes": "the content as clear bullet points (use '- ')", "summary": "one sentence"}""",
                        [b64], max_tokens=1500)
        title = (out.get("title") or "Whiteboard notes")[:80]
        fname = write_note_file(title, "Photo notes", [("Summary", out.get("summary", "")), ("Notes", out.get("notes", ""))])
        notes_action({"action": "add", "kind": "note", "text": f"Photo notes: {title} (Documents\\Secretary Notes\\{fname})"})
        return f"📝 Saved notes: \"{title}\" in Documents\\Secretary Notes.\n\n{(out.get('notes') or '')[:1500]}"
    return fast_text_reply(f"""{ACADEMIC_NOTE}
{('The user asks about this image: ' + ask) if ask else 'Describe what this image shows and anything useful about it, briefly.'}
Plain text, no markdown headings.""", [b64])


def vision_api(q):
    b64 = (q.get("image") or "").split(",")[-1]
    if len(b64) < 200:
        return {"error": "no image"}
    t = time.time()
    if q.get("mode") == "screen":
        ask = (q.get("question") or "").strip()
        answer = fast_text_reply(f"""{ACADEMIC_NOTE}
This is a screenshot of the user's screen. {('They ask: ' + ask) if ask else 'Explain what they are looking at and what matters: if it is an error message, say what it means and how to fix it; if it is a chart, say what it shows; if it is a slide or article, summarize it.'}
Be concise and practical. Plain text, no markdown headings.""", [b64])
        return {"title": "On your screen", "answer": answer, "seconds": round(time.time() - t, 1)}
    return {"title": "Photo", "answer": handle_image(base64.b64decode(b64), q.get("question") or "", "app"),
            "seconds": round(time.time() - t, 1)}


def tg_download(file_id):
    info = tg_api("getFile", file_id=file_id)
    path = ((info or {}).get("result") or {}).get("file_path")
    if not path:
        raise RuntimeError("Telegram didn't give me the file (it may be over 20 MB)")
    with urllib.request.urlopen(f"https://api.telegram.org/file/bot{TG_TOKEN}/{path}", timeout=120) as r:
        return r.read(), os.path.splitext(path)[1] or ".ogg"


def tg_media(chat_id, msg, caption):
    try:
        voice = msg.get("voice") or msg.get("audio") or msg.get("video_note")
        if voice:
            tg_api("sendChatAction", chat_id=chat_id, action="typing")
            raw, ext = tg_download(voice["file_id"])
            text, lang, dur = transcribe(raw, ext)
            if not text:
                tg_send(chat_id, "🎤 I couldn't hear any words in that voice message.")
                return
            tg_send(chat_id, f"🎤 \"{text}\"")
            if VOICE_NOTE_RE.match(text):
                note = save_voice_note(VOICE_NOTE_RE.sub("", text, count=1))
                conv_add(current_session(), "user", f"🎤 {text}", "telegram")
                conv_add(current_session(), "assistant", note, "telegram")
                tg_send(chat_id, note)
            else:
                tg_status_runner(chat_id, text)
            return
        photo = (msg.get("photo") or [None])[-1]
        doc = msg.get("document") or {}
        if not photo and str(doc.get("mime_type", "")).startswith("image/"):
            photo = doc
        if photo:
            tg_api("sendChatAction", chat_id=chat_id, action="typing")
            raw, _ = tg_download(photo["file_id"])
            reply = handle_image(raw, caption)
            conv_add(current_session(), "user", "📷 (photo)" + (f" {caption}" if caption else ""), "telegram")
            conv_add(current_session(), "assistant", reply, "telegram")
            tg_send(chat_id, reply)
    except Exception as e:
        log("Telegram media failed:", e)
        traceback.print_exc()
        tg_send(chat_id, f"Sorry, I couldn't process that ({type(e).__name__}).")


# ---------------------------------------------------------------- Privacy dashboard (/privacy)
PRIVACY = [  # key, label, file or folder, where on the PC, what it is
    ("memories", "Memories about you", NOTES_FILE, r"LocalSecretary\data\notes.json", "facts it saved from your chats (kind: profile)"),
    ("todos", "To-dos, reminders, notes", NOTES_FILE, r"LocalSecretary\data\notes.json", "what you asked it to keep"),
    ("conversations", "Chat history", CONV_FILE, r"LocalSecretary\data\conversations.json", "last 60 messages of the last 5 conversations"),
    ("contacts", "Phone contacts", CONTACTS_FILE, r"LocalSecretary\data\contacts.json", "names + numbers you saved for texts"),
    ("outbox", "Texts sent with Phone Link", OUTBOX_FILE, r"LocalSecretary\data\outbox.json", "texts you approved, and whether they went out"),
    ("applications", "Applications", APPS_FILE, r"LocalSecretary\data\applications.json", "job/program tracker"),
    ("expenses", "Expenses", EXPENSES_FILE, r"LocalSecretary\data\expenses.json", "from receipt photos (the photos are not kept)"),
    ("briefs", "Research briefs", RESEARCH_DIR, r"Documents\Secretary Research", "briefs (Markdown + PDF) and their data"),
    ("notes_files", "Voice and photo notes", NOTES_DIR, r"Documents\Secretary Notes", "organized notes and transcripts"),
    ("library", "Your library files", LIBRARY_DIR, r"Documents\Secretary Library", "files YOU put there (read-only for the secretary)"),
]


def privacy_items(key):
    if key == "about":
        return [l for l in about_text().splitlines() if l.strip()]
    if key == "memories":
        return [n["text"] + (f" (until {n['until']})" if n.get("until") else "") for n in _load(NOTES_FILE, []) if n.get("kind") == "profile"]
    if key == "todos":
        return [f"[{n['kind']}] {n['text']}" for n in _load(NOTES_FILE, []) if n.get("kind") != "profile"]
    if key == "conversations":
        return [f"{m['ts']} {m['role']}: {m['text'][:120]}" for msgs in _load(CONV_FILE, {}).values() for m in msgs]
    if key == "contacts":
        return [f"{c['name']}: {c['number']}" for c in _load(CONTACTS_FILE, [])]
    if key == "outbox":
        return [f"{x['created']} to {x['name'] or x['number']}: {x['body'][:80]} [{x['status']}]" for x in _load(OUTBOX_FILE, [])]
    if key == "applications":
        return [f"{a['org']} {a.get('role', '')} [{a['status']}]" for a in _load(APPS_FILE, [])]
    if key == "expenses":
        return [f"{e['date']} ${e['total']:,.2f} {e['merchant']} ({e['category']})" for e in _load(EXPENSES_FILE, [])]
    folder = {"briefs": RESEARCH_DIR, "notes_files": NOTES_DIR, "library": LIBRARY_DIR}.get(key)
    if folder and os.path.isdir(folder):
        return sorted(f for f in os.listdir(folder) if not f.startswith("."))
    return []


def privacy_delete(key):
    with lock:
        if key == "about":
            about_save("")
        elif key in ("memories", "todos"):
            keep = [n for n in _load(NOTES_FILE, []) if (n.get("kind") == "profile") != (key == "memories")]
            _save(NOTES_FILE, keep)
        elif key == "conversations":
            _save(CONV_FILE, {})
        elif key in ("contacts", "outbox", "applications", "expenses"):
            _save({"contacts": CONTACTS_FILE, "outbox": OUTBOX_FILE, "applications": APPS_FILE, "expenses": EXPENSES_FILE}[key], [])
        elif key == "briefs":
            for f in os.listdir(RESEARCH_DIR) if os.path.isdir(RESEARCH_DIR) else []:
                os.remove(os.path.join(RESEARCH_DIR, f))
            for f in os.listdir(RESEARCH_DATA) if os.path.isdir(RESEARCH_DATA) else []:
                os.remove(os.path.join(RESEARCH_DATA, f))
            _save(DESK_FILE, [])
        elif key == "notes_files":
            for f in os.listdir(NOTES_DIR) if os.path.isdir(NOTES_DIR) else []:
                os.remove(os.path.join(NOTES_DIR, f))
        elif key == "library":
            return {"error": "Your library files are yours: delete them in Documents\\Secretary Library yourself."}
        else:
            return {"error": "unknown"}
        if key in ("briefs", "notes_files"):
            for f in os.listdir(LIB_CACHE) if os.path.isdir(LIB_CACHE) else []:
                os.remove(os.path.join(LIB_CACHE, f))
            LIB["sig"] = None
    log("privacy: deleted", key)
    return {"deleted": key}


def privacy_summary():
    rows = [{"key": k, "label": label, "where": where, "what": what, "count": len(privacy_items(k)), "items": privacy_items(k)[-200:]}
            for k, label, _, where, what in PRIVACY]
    try:
        db = sqlite3.connect(f"file:{N8N_DB}?mode=ro", uri=True, timeout=2)
        runs = db.execute("select count(*) from execution_entity").fetchone()[0]
        db.close()
    except Exception:
        runs = "?"
    env_keys = ["TELEGRAM_BOT_TOKEN", "TELEGRAM_ALLOWED_CHAT_ID", "CANVAS_BASE_URL", "CANVAS_TOKEN", "CANVAS_ICS_URL"]
    return {"rows": rows, "n8n_runs": runs,
            "secrets": [{"name": k, "set": bool(os.environ.get(k, "").strip())} for k in env_keys]}


def privacy_export():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in os.listdir(DATA_DIR):
            p = os.path.join(DATA_DIR, name)
            if os.path.isfile(p) and name.endswith((".json", ".txt")):
                z.write(p, f"data/{name}")
        for folder, arc in ((RESEARCH_DATA, "data/research"), (RESEARCH_DIR, "Secretary Research"), (NOTES_DIR, "Secretary Notes")):
            if os.path.isdir(folder):
                for name in os.listdir(folder):
                    p = os.path.join(folder, name)
                    if os.path.isfile(p):
                        z.write(p, f"{arc}/{name}")
    return buf.getvalue()


PRIVACY_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Secretary: your data</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><style>
:root{--ink:#1d1d1b;--muted:#6b6a66;--line:#e4e2dc;--accent:#2f6f5e;--bg:#f6f5f2;--panel:#fff;--danger:#b3261e}
@media (prefers-color-scheme: dark){:root{--ink:#ecebe7;--muted:#9b9a94;--line:#2f2f2c;--accent:#6fbfa6;--bg:#161615;--panel:#1f1f1d;--danger:#f2b8b5}}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,'Segoe UI',sans-serif;background:var(--bg);color:var(--ink)}
main{max-width:900px;margin:0 auto;padding:24px}h1{font-size:22px;margin:0 0 4px}p.m{color:var(--muted);margin:0 0 18px}
.top{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:18px}button,a.b{font:inherit;padding:6px 12px;border-radius:8px;border:1px solid var(--line);
background:var(--panel);color:var(--ink);cursor:pointer;text-decoration:none}.pri{background:var(--accent);color:#fff;border:0}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line);border-radius:10px;overflow:hidden}
td,th{padding:9px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}th{font-size:12px;color:var(--muted);font-weight:600}
td.n{font-variant-numeric:tabular-nums;text-align:right;width:60px}.w{color:var(--muted);font-size:12px}
details{margin-top:4px}summary{cursor:pointer;color:var(--accent);font-size:13px}ul{margin:4px 0 0 18px;padding:0;font-size:13px;max-height:220px;overflow:auto}
.del{color:var(--danger);border-color:var(--danger)}.box{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-top:18px}
.danger{border-color:var(--danger)}input{font:inherit;padding:6px 8px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink)}
.ok{color:var(--accent)}.err{color:var(--danger)}
</style></head><body><main>
<h1>Your data</h1><p class="m">Everything the secretary keeps, all on this PC. Nothing here is sent anywhere unless a feature needs it (Telegram messages, Google, Canvas, web searches).</p>
<div class="top"><a class="b pri" href="/api/privacy/export">Export everything (.zip)</a><a class="b" href="/">Back to chat</a></div>
<table><thead><tr><th>What</th><th class="n">Items</th><th>Where on this PC</th><th></th></tr></thead><tbody id="rows"></tbody></table>
<div class="box"><b>Elsewhere</b><ul id="else"></ul></div>
<div class="box danger"><b>Delete everything</b><p class="m">Deletes memories, to-dos, notes, chat history, contacts, sent-text log, applications, expenses,
research briefs and voice/photo notes. Keeps your settings (.env), your Google sign-in, the models and your own library files.
Type <b>DELETE</b> to confirm.</p><input id="confirm" placeholder="DELETE"> <button class="del" id="all">Delete everything</button> <span id="msg"></span></div>
</main><script>
const $=s=>document.querySelector(s);
async function load(){const d=await (await fetch('/api/privacy')).json();
 $('#rows').innerHTML=d.rows.map(r=>`<tr><td><b>${r.label}</b><div class="w">${r.what}</div>${r.count?`<details><summary>View</summary><ul>${r.items.map(i=>`<li>${i.replace(/</g,'&lt;')}</li>`).join('')}</ul></details>`:''}</td>
 <td class="n">${r.count}</td><td class="w">${r.where}</td><td>${r.count&&r.key!=='library'?`<button class="del" data-k="${r.key}">Delete</button>`:''}</td></tr>`).join('');
 $('#else').innerHTML=`<li>n8n run history: ${d.n8n_runs} runs (inside Docker; deleted automatically after 7 days)</li>
 <li>Google sign-in: stored encrypted inside n8n (Docker). Disconnect at http://localhost:5679 → Credentials, or at myaccount.google.com → Security → Third-party access.</li>
 <li>Secrets in .env: ${d.secrets.map(s=>s.name+(s.set?' (set)':' (empty)')).join(', ')}</li>
 <li>Telegram keeps its own copy of your bot chat; delete it in the Telegram app.</li>
 <li>Encrypted backups: Documents\\Secretary Backups (made by the Secretary app).</li>`;
 document.querySelectorAll('[data-k]').forEach(b=>b.onclick=async()=>{if(!confirm('Delete all '+b.closest('tr').querySelector('b').textContent+'? This cannot be undone.'))return;
  const r=await (await fetch('/api/privacy/delete',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({what:b.dataset.k,confirm:'DELETE'})})).json();
  $('#msg').innerHTML=r.error?`<span class="err">${r.error}</span>`:'<span class="ok">Deleted.</span>';load();});}
$('#all').onclick=async()=>{if($('#confirm').value!=='DELETE'){$('#msg').innerHTML='<span class="err">Type DELETE first.</span>';return}
 const r=await (await fetch('/api/privacy/delete',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({what:'everything',confirm:'DELETE'})})).json();
 $('#msg').innerHTML=r.error?`<span class="err">${r.error}</span>`:'<span class="ok">Everything deleted.</span>';$('#confirm').value='';load();};
load();
</script></body></html>"""


def privacy_delete_api(q):
    if q.get("confirm") != "DELETE":
        return {"error": "not confirmed"}
    what = q.get("what")
    if what == "everything":
        for k, *_ in PRIVACY:
            if k != "library":
                privacy_delete(k)
        with lock:
            st = state_get()
            for k in ("pending", "last_text_to"):
                st.pop(k, None)
            _save(STATE_FILE, st)
        return {"deleted": "everything"}
    return privacy_delete(what)


# ---------------------------------------------------------------- About me (permanent facts YOU write)
# Sent with every request, before the learned memories. The secretary never edits or deletes it.
# Edit at /about, or say "always remember: ..." to add a line.
ABOUT_FILE = os.path.join(DATA_DIR, "about_me.txt")
ABOUT_MAX = 6000
ABOUT_CMD = re.compile(r"^\s*(always remember|permanently remember|remember permanently|add to about me|about me)\s*[:,-]\s*(.+)$", re.I | re.S)


def about_text():
    try:
        return open(ABOUT_FILE, encoding="utf-8").read().strip()[:ABOUT_MAX]
    except OSError:
        return ""


def about_save(text):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(ABOUT_FILE, "w", encoding="utf-8") as f:
        f.write((text or "").strip()[:ABOUT_MAX] + "\n")


def about_add(line):
    cur = about_text()
    about_save((cur + "\n" if cur else "") + "- " + line.strip())
    return f"Added to About me (used in every answer, never changed by me):\n- {line.strip()}"


ABOUT_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Secretary: About me</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><style>
:root{--ink:#1d1d1b;--muted:#6b6a66;--line:#e4e2dc;--accent:#2f6f5e;--bg:#f6f5f2;--panel:#fff}
@media (prefers-color-scheme: dark){:root{--ink:#ecebe7;--muted:#9b9a94;--line:#2f2f2c;--accent:#6fbfa6;--bg:#161615;--panel:#1f1f1d}}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,'Segoe UI',sans-serif;background:var(--bg);color:var(--ink)}
main{max-width:820px;margin:0 auto;padding:24px}h1{font-size:22px;margin:0 0 4px}p.m{color:var(--muted);margin:0 0 14px}
textarea{width:100%;min-height:420px;font:14px/1.55 ui-monospace,Consolas,monospace;padding:12px;border:1px solid var(--line);border-radius:10px;background:var(--panel);color:var(--ink)}
.row{display:flex;gap:8px;align-items:center;margin-top:10px}button,a.b{font:inherit;padding:7px 14px;border-radius:8px;border:1px solid var(--line);background:var(--panel);color:var(--ink);cursor:pointer;text-decoration:none}
.pri{background:var(--accent);color:#fff;border:0}.ok{color:var(--accent)}.m2{color:var(--muted);font-size:13px}
</style></head><body><main>
<h1>About me</h1>
<p class="m">Facts about you that stay true for the foreseeable future. The secretary reads this <b>with every request</b> (before the
memories it learns on its own) and <b>never changes or deletes it</b>. Keep it short and factual. No passwords or ID numbers.</p>
<textarea id="t" spellcheck="true"></textarea>
<div class="row"><button class="pri" id="save">Save</button><a class="b" href="/">Back to chat</a><span id="msg"></span>
<span class="m2" style="margin-left:auto"><span id="n">0</span> / 6000 characters</span></div>
<p class="m2">Tip: in chat or Telegram, "always remember: I'm vegetarian" adds a line here.</p>
</main><script>
const t=document.getElementById('t'), n=document.getElementById('n');
const EXAMPLE=`Name I go by:
Pronouns:
School / major / year:
Where I live (and usual commute):
Usual week (classes, work, gym):
Food (diet, allergies, favorites):
How I like answers (e.g. short, bullet points, no emojis):
Important people (name, relation):
Goals for this year:
Things to never suggest:`;
fetch('/api/about').then(r=>r.json()).then(d=>{t.value=d.text||'';if(!t.value)t.placeholder=EXAMPLE;n.textContent=t.value.length;});
t.oninput=()=>n.textContent=t.value.length;
document.getElementById('save').onclick=async()=>{const r=await (await fetch('/api/about',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:t.value})})).json();
 document.getElementById('msg').innerHTML=r.error?r.error:'<span class="ok">Saved. Used from the next message on.</span>';};
</script></body></html>"""


# ---------------------------------------------------------------- Contacts (/contacts)
CONTACTS_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Secretary: Contacts</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><style>
:root{--ink:#1d1d1b;--muted:#6b6a66;--line:#e4e2dc;--accent:#2f6f5e;--bg:#f6f5f2;--panel:#fff;--bad:#b3261e}
@media (prefers-color-scheme: dark){:root{--ink:#ecebe7;--muted:#9b9a94;--line:#2f2f2c;--accent:#6fbfa6;--bg:#161615;--panel:#1f1f1d;--bad:#f2b8b5}}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,'Segoe UI',sans-serif;background:var(--bg);color:var(--ink)}
main{max-width:860px;margin:0 auto;padding:24px}h1{font-size:22px;margin:0 0 4px}p.m{color:var(--muted);margin:0 0 14px}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th{text-align:left;font-size:13px;color:var(--muted);font-weight:600;padding:8px 10px;border-bottom:1px solid var(--line)}
td{padding:6px 8px;border-bottom:1px solid var(--line)}tr:last-child td{border-bottom:0}
input{width:100%;font:inherit;padding:6px 8px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--ink)}
input.bad{border-color:var(--bad)}.num{font-variant-numeric:tabular-nums}
.row{display:flex;gap:8px;align-items:center;margin-top:12px}button,a.b{font:inherit;padding:7px 14px;border-radius:8px;border:1px solid var(--line);background:var(--panel);color:var(--ink);cursor:pointer;text-decoration:none}
.pri{background:var(--accent);color:#fff;border:0}.x{padding:4px 10px;color:var(--muted)}.ok{color:var(--accent)}.err{color:var(--bad)}.m2{color:var(--muted);font-size:13px}
</style></head><body><main>
<h1>Contacts</h1>
<p class="m">Numbers you text a lot. "Text Dad: on my way" uses the number here, word for word. <b>Other names</b> are extra
names the same person answers to (Mom, Ma). Stored only on this PC, in <code>data\\contacts.json</code>.</p>
<table><thead><tr><th style="width:30%">Name</th><th style="width:28%">Number</th><th>Other names (comma separated)</th><th></th></tr></thead>
<tbody id="rows"></tbody></table>
<div class="row"><button id="add">+ Add contact</button><button class="pri" id="save">Save</button><a class="b" href="/">Back to chat</a><span id="msg"></span></div>
<p class="m2">In chat or Telegram you can also say: "Dad's number is 408-555-0199", "save 408-555-0199 as Max",
"save that last number as Sam", "delete contact Max", "show my contacts".</p>
</main><script>
const rows=document.getElementById('rows');
function esc(s){return (s||'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
function add(c){c=c||{name:'',number:'',aliases:[]};const tr=document.createElement('tr');
 tr.innerHTML=`<td><input class="n" value="${esc(c.name)}" placeholder="Dad"></td><td><input class="p num" value="${esc(c.number)}" placeholder="408-555-0199"></td>`+
 `<td><input class="a" value="${esc((c.aliases||[]).join(', '))}" placeholder="Pops, Alex"></td><td><button class="x" title="Remove">✕</button></td>`;
 tr.querySelector('.x').onclick=()=>tr.remove();rows.appendChild(tr);return tr;}
fetch('/api/contacts').then(r=>r.json()).then(d=>{(d.contacts||[]).forEach(add);if(!(d.contacts||[]).length)add();});
document.getElementById('add').onclick=()=>add().querySelector('.n').focus();
document.getElementById('save').onclick=async()=>{
 const list=[...rows.querySelectorAll('tr')].map(tr=>({name:tr.querySelector('.n').value.trim(),number:tr.querySelector('.p').value.trim(),
   aliases:tr.querySelector('.a').value.split(',').map(s=>s.trim()).filter(Boolean)})).filter(c=>c.name||c.number);
 const r=await (await fetch('/api/contacts',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({contacts:list})})).json();
 const msg=document.getElementById('msg');rows.querySelectorAll('input').forEach(i=>i.classList.remove('bad'));
 if(r.error){msg.innerHTML='<span class="err">'+esc(r.error)+'</span>';if(r.row!=null){const tr=rows.querySelectorAll('tr')[r.row];if(tr)tr.querySelector(r.field==='name'?'.n':'.p').classList.add('bad');}return;}
 rows.innerHTML='';r.contacts.forEach(add);msg.innerHTML='<span class="ok">Saved '+r.contacts.length+' contacts.</span>';};
</script></body></html>"""


def contacts_api(q):
    if "contacts" not in q:
        return {"contacts": _load(CONTACTS_FILE, [])}
    out, seen = [], set()
    rows = [r for r in (q.get("contacts") or []) if (r.get("name") or "").strip() or (r.get("number") or "").strip()]
    for i, r in enumerate(rows):
        name, number = re.sub(r"\s+", " ", str(r.get("name") or "")).strip()[:60], clean_number(str(r.get("number") or ""))
        if not name:
            return {"error": f"Row {i + 1} needs a name.", "row": i, "field": "name"}
        if not number:
            return {"error": f"{name}: that doesn't look like a phone number (need at least 7 digits).", "row": i, "field": "number"}
        if name.lower() in seen:
            return {"error": f"{name} is listed twice.", "row": i, "field": "name"}
        seen.add(name.lower())
        out.append({"name": name, "number": number,
                    "aliases": [str(a).strip()[:40] for a in (r.get("aliases") or []) if str(a).strip()][:8]})
    with lock:
        _save(CONTACTS_FILE, out)
    return {"ok": True, "contacts": out}


# ---------------------------------------------------------------- Features guide (/features)
FEATURES_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Secretary: everything it can do</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><style>
:root{--ink:#1d1d1b;--muted:#6b6a66;--line:#e4e2dc;--accent:#2f6f5e;--soft:#e3efea;--bg:#f6f5f2;--panel:#fff}
@media (prefers-color-scheme: dark){:root{--ink:#ecebe7;--muted:#9b9a94;--line:#2f2f2c;--accent:#6fbfa6;--soft:#23332d;--bg:#161615;--panel:#1f1f1d}}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,'Segoe UI',sans-serif;background:var(--bg);color:var(--ink)}
main{max-width:1000px;margin:0 auto;padding:22px}h1{font-size:23px;margin:0}p.m{color:var(--muted);margin:2px 0 14px}
input#f{width:100%;font:inherit;padding:9px 12px;border:1px solid var(--line);border-radius:10px;background:var(--panel);color:var(--ink);margin-bottom:14px}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin:22px 0 8px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:10px}
.c{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px 14px}.c b{font-size:15px}
.c p{margin:4px 0 8px;color:var(--muted);font-size:13.5px}.ex{display:flex;flex-wrap:wrap;gap:6px}
.ex button{font:12.5px system-ui;border:0;background:var(--soft);color:var(--accent);border-radius:99px;padding:3px 10px;cursor:pointer;text-align:left}
.k{font:12px ui-monospace,Consolas,monospace;background:var(--soft);color:var(--accent);padding:1px 6px;border-radius:5px}
.top{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0 4px}.top a{font:inherit;padding:6px 12px;border-radius:8px;border:1px solid var(--line);background:var(--panel);color:var(--ink);text-decoration:none}
#toast{position:fixed;bottom:18px;left:50%;transform:translateX(-50%);background:var(--accent);color:#fff;padding:8px 14px;border-radius:9px;display:none}
</style></head><body><main>
<h1>Everything your secretary can do</h1><p class="m">Examples that only look things up are sent to the chat when you click them. Examples with &lt;...&gt; change something, so clicking only copies them: fill in the parts and send.</p>
<div class="top"><a href="/">Open chat</a><a href="/about">About me</a><a href="/privacy">Your data</a></div>
<input id="f" placeholder="Search features (e.g. text, voice, research, backup)">
<div id="all"></div><div id="toast"></div>
</main><script>
const F = [
 ["Everyday", [
  ["Chat", "Ask anything in the chat window or on Telegram (same conversation). Fast model, 5-15 s.", ["What's on my calendar tomorrow?", "What's due this week?", "Any important unread email?"]],
  ["Calendar", "Reads and adds events (never edits or deletes).", ["Add <lunch with Sam> to my calendar <Friday at 1 PM>"]],
  ["Gmail", "Reads, searches and writes DRAFTS. It can never send email; you press Send.", ["Draft a reply to my latest email from <person> saying <what>"]],
  ["Canvas", "Due dates, announcements, grades, syllabus summaries (read-only).", ["What's my grade in each class?", "Summarize the syllabus for <class>"]],
  ["Web search", "Quick lookups with sources.", ["Search the web: when does Moffitt Library close tonight?"]],
  ["Research mode", "Start with research: for the slower, smarter model (trips, plans, compare).", ["research: cheap weekend trip ideas near me"]],
 ]],
 ["Reminders and memory", [
  ["To-dos and timed reminders", "Telegram ping at the time + a calendar event. Reply 'done #N' to tick one off.", ["Remind me at <8 PM> to <call home>", "What's on my to-do list?"]],
  ["About me (permanent)", "Facts YOU write, used in every answer and never changed. Edit on the About me page.", ["always remember: <a fact about you>"]],
  ["Memories (learned)", "It saves lasting facts and short-term ones (with an 'until' date) from what you say.", ["What do you remember about me?", "forget #<number>"]],
  ["Check-ins", "9 AM briefing, 2 PM nudge, 9 PM wrap-up, Sunday 6 PM week preview, on Telegram. Quiet 11 PM-8 AM. One catch-up if the PC was off.", []],
 ]],
 ["Research and writing", [
  ["Research desk", "Highlight text anywhere, press <span class='k'>Ctrl+Alt+R</span>: about 4 minutes later, a brief with an APA 7 bibliography and checked quotes. 'Watch progress' shows a bar.", []],
  ["Brief documents", "Each brief opens like a paper with Dig deeper / Newer sources / Counter-evidence buttons, an 'Ask the research desk' box (makes version 2, 3...), and a PDF.", []],
  ["Ask your sources", "Answers only from your briefs, voice notes and files in Documents\\\\Secretary Library, with citations.", ["sources: what did my sources say about sleep and grades?"]],
  ["Quick hotkeys", "Highlight text, then <span class='k'>Ctrl+Alt+S</span> summarize, <span class='k'>Ctrl+Alt+E</span> explain, <span class='k'>Ctrl+Alt+D</span> define terms.", []],
  ["What's on my screen", "<span class='k'>Ctrl+Alt+V</span>: explains the screen (an error, a chart, a slide). Type a follow-up question in the window.", []],
 ]],
 ["Voice and photos", [
  ["Talk instead of typing", "Telegram voice messages are transcribed on this PC and answered. In the chat window, the 🎤 button dictates into the box.", []],
  ["Voice notes", "Start a voice message with 'note to self' or use the 🎙 Note button: organized notes with action items in Documents\\\\Secretary Notes.", []],
  ["Photos on Telegram", "Flyer → asks to add it to your calendar. Receipt → logged as an expense. Homework → explained step by step. Whiteboard/slide → notes. Add a caption to ask something specific.", ["delete expense #<number>"]],
 ]],
 ["People and money", [
  ["Texts with Phone Link", "'Text Mom I'm running late' → it shows the draft and asks; reply YES and it sends through Phone Link on this PC. Save numbers first.", ["save <name>'s number as <555-123-4567>", "text <name> I'm running 10 minutes late"]],
  ["Applications", "Job/internship/program tracker with deadline reminders (7, 2, 1 days).", ["I'm applying to <company> for <role>, deadline <date>", "What applications do I have?"]],
 ]],
 ["Your PC and your data", [
  ["Start / Turn off", "Secretary icon (desktop, Start menu, DesktopHub, taskbar). Turn off frees both GPUs; it backs up first.", []],
  ["Encrypted backups", "On Turn off and on start (if older than 24 h), to Documents\\\\Secretary Backups, keeping 14. Back up now in the Secretary window. Restore: tools\\\\restore_backup.ps1.", []],
  ["Your data", "Everything it stores, with view, export (.zip) and delete buttons.", []],
  ["Sensitive academic topics", "Answered factually (slurs' history, anatomy, drugs, crime...). Phrase it as a question.", []],
 ]],
];
const all=document.getElementById('all');
function render(q){q=(q||'').toLowerCase();all.innerHTML=F.map(([sec,items])=>{const shown=items.filter(i=>!q||(i[0]+i[1]+i[2].join(' ')).toLowerCase().includes(q));
 if(!shown.length)return'';return `<h2>${sec}</h2><div class="grid">`+shown.map(([n,d,ex])=>`<div class="c"><b>${n}</b><p>${d}</p><div class="ex">${ex.map(e=>`<button data-e="${e.replace(/"/g,'&quot;')}">${e.replace(/</g,'&lt;')}</button>`).join('')}</div></div>`).join('')+'</div>';}).join('');
 document.querySelectorAll('[data-e]').forEach(b=>b.onclick=async()=>{const e=b.dataset.e;
  if(e.includes('<')){await navigator.clipboard.writeText(e).catch(()=>{});toast('Copied: fill in the <...> parts and send it');return}
  await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:e})});toast('Sent to the chat window');});}
function toast(t){const el=document.getElementById('toast');el.textContent=t;el.style.display='block';setTimeout(()=>el.style.display='none',2200)}
document.getElementById('f').oninput=e=>render(e.target.value);render('');
</script></body></html>"""


PRIVACY.insert(0, ("about", "About me (you wrote it)", ABOUT_FILE, r"LocalSecretary\data\about_me.txt", "permanent facts sent with every request"))


# ---------------------------------------------------------------- Quick actions (Ctrl+Alt+S / E / D in the Secretary app)
# Summarize, explain or define highlighted text with the fast model. Uses the same num_ctx as everywhere else, so the
# loaded model is reused (Ollama runs 2 requests at once, so this doesn't wait behind a chat reply).
QUICK_PROMPTS = {
    "summarize": ("Summary", "Summarize the text below for a college student: 3 to 6 short bullet points, then one line starting "
                             "'Takeaway:'. Keep the author's meaning, add no outside facts, no markdown headings."),
    "explain": ("Explanation", "Explain the text below in plain language, as if to a smart first-year college student: what it "
                               "means, why it matters, and one concrete example. Define any jargon you use. At most 220 words."),
    "define": ("Key terms", "List the key terms and concepts in the text below (up to 8). For each, give a one or two sentence "
                            "plain-language definition as the term is used in this text. Format: '- Term: definition'."),
}
QUICK_MAX_CHARS = 150000  # ~40K tokens: fits the 64K context with room for the answer


def quick_action(action, text):
    action = action if action in QUICK_PROMPTS else "summarize"
    text = (text or "").strip()
    if len(text) < 2:
        return {"error": "Highlight some text first, then press the hotkey."}
    clipped = len(text) > QUICK_MAX_CHARS
    title, instruction = QUICK_PROMPTS[action]
    started = time.time()
    data, _ = http_json(f"{os.environ.get('OLLAMA_URL', 'http://host.docker.internal:11434')}/api/chat", "POST", {
        "model": FAST_MODEL, "stream": False, "think": False, "keep_alive": "30m",
        "options": {"num_ctx": FAST_CTX, "temperature": 0.2, "num_predict": 900},
        "messages": [{"role": "user", "content": f"{ACADEMIC_NOTE}\n\n{instruction}\n\nTEXT:\n{text[:QUICK_MAX_CHARS]}"}],
    }, timeout=600)
    answer = clean_text(((data or {}).get("message") or {}).get("content", ""))
    if clipped:
        answer += "\n\n(Only the first ~150,000 characters were used.)"
    return {"title": title, "answer": answer or "(no answer)", "seconds": round(time.time() - started, 1)}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _reply(self, obj, code=200):
        raw = json.dumps(obj, ensure_ascii=False, indent=1).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _query(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}
        return u.path.rstrip("/") or "/", q

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n))
        except json.JSONDecodeError:
            return {}

    def do_GET(self):
        path, q = self._query()
        self.route(path, q)

    def do_POST(self):
        path, q = self._query()
        b = self._body()
        if isinstance(b, dict):
            q.update({k: v for k, v in b.items()})
        self.route(path, q)

    def route(self, path, q):
        try:
            if path in ("/", "/app"):
                raw = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard.html"), "rb").read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/api/state":
                jobs = []
                for j in sorted((x for x in JOBS.values() if x["source"] != "selftest"), key=lambda x: x["id"])[-6:]:
                    view = {k: j.get(k) for k in ("id", "source", "text", "done", "steps", "route", "pct", "now")}
                    view["elapsed"] = int((j.get("finished") or time.time()) - j["started"])
                    jobs.append(view)
                notes = _load(NOTES_FILE, [])
                return self._reply({
                    "jobs": jobs,
                    "conversation": conv_get(current_session(), 40),
                    "todos": [n for n in notes if n["kind"] == "todo" and not n["done"]],
                    "notes": [n for n in notes if n["kind"] == "note" and not n["done"]],
                    "memories": profile_facts(),
                    "applications": applications_action({"action": "list"})["applications"],
                    "briefs": recent_briefs(),
                    "library_docs": LIB["docs"],
                    "about": about_text()[:400],
                    "connected": {"telegram": bool(TG_TOKEN and TG_CHAT), "canvas": bool(CANVAS_TOKEN or CANVAS_ICS)},
                })
            if path == "/api/chat":
                text = (q.get("text") or "").strip()
                if not text:
                    return self._reply({"error": "empty"}, 400)
                if text == "/new":
                    new_session()
                    return self._reply({"ok": True})
                threading.Thread(target=run_chat, args=("desktop", text), daemon=True).start()
                return self._reply({"ok": True})
            if path == "/health":
                return self._reply({"ok": True, "telegram": bool(TG_TOKEN), "telegram_chat_set": bool(TG_CHAT),
                                    "canvas_token": bool(CANVAS_TOKEN), "canvas_feed": bool(CANVAS_ICS)})
            if path == "/api/research":
                if self.command == "POST":
                    return self._reply(desk_submit(q.get("topic"), q.get("selection"), q.get("mode")))
                jobs = list(reversed(desk_jobs()))
                if str(q.get("rid", "")).isdigit():
                    rid = int(q["rid"])
                    jobs = [j for j in jobs if j.get("rid") == rid or j["id"] == rid]
                return self._reply({"jobs": jobs[:20], "modes": {k: v[0] for k, v in DESK_MODES.items()}})
            if path == "/api/quick":
                return self._reply(quick_action(q.get("action"), q.get("text")))
            if path == "/api/research/followup":
                src = q.get("source")
                src = int(src) if str(src).isdigit() else None
                return self._reply(desk_submit("", followup={"kind": q.get("kind"), "text": q.get("text"), "source": src},
                                               rid=q.get("id")))
            if path == "/api/research/pdf-needed":
                return self._reply({"pdfs": pdf_needed()})
            if path == "/research/progress":
                raw = render_progress(q.get("job", "0") if str(q.get("job", "")).isdigit() else 0).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if path in ("/research/doc", "/research/file", "/research/pdf"):
                rec = brief_load(q["id"]) if str(q.get("id", "")).isdigit() else None
                if not rec or not rec.get("versions"):
                    return self._reply({"error": "brief not found"}, 404)
                v = int(q["v"]) if str(q.get("v", "")).isdigit() else rec["versions"][-1]["v"]
                if path == "/research/doc":
                    raw, ctype = render_doc(rec, v, q.get("print") == "1").encode(), "text/html; charset=utf-8"
                else:
                    ver = next((x for x in rec["versions"] if x["v"] == v), rec["versions"][-1])
                    fpath = os.path.join(RESEARCH_DIR, ver["md"] if path == "/research/file" else ver["pdf"])
                    if not os.path.exists(fpath):
                        return self._reply({"error": "The PDF is made by the Secretary app a few seconds after the brief "
                                                     "finishes. Try again shortly."}, 404)
                    raw = open(fpath, "rb").read()
                    ctype = "text/plain; charset=utf-8" if path == "/research/file" else "application/pdf"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/send":
                urgent = str(q.get("urgent", "")).lower() in ("1", "true", "yes")
                return self._reply(deliver(q.get("text", ""), urgent=urgent, expires=q.get("expires")))
            if path == "/checkin-data":
                return self._reply(checkin_data(q.get("kind", "morning")))
            if path == "/weather":
                return self._reply({"weather": weather_lines(int(q.get("day", 0)))})
            if path == "/search":
                return self._reply(web_search(q))
            if path == "/library":
                return self._reply({"results": library_search(q.get("q") or q.get("query") or ""), "documents": LIB["docs"]})
            if path == "/api/outbox":
                return self._reply(outbox_poll())
            if path == "/api/outbox/result":
                return self._reply(outbox_result(q))
            if path == "/api/voice":
                return self._reply(voice_api(q))
            if path == "/api/vision":
                return self._reply(vision_api(q))
            if path == "/api/selftest/chat":
                t0 = time.time()
                reply = run_chat("selftest", q.get("text") or "", session="selftest", record=False)
                job = max((j for j in JOBS.values() if j["source"] == "selftest"), key=lambda j: j["id"])
                return self._reply({"reply": reply, "route": job.get("route"), "steps": job.get("steps", []),
                                    "seconds": round(time.time() - t0, 1)})
            if path == "/api/about":
                if self.command == "POST":
                    about_save(q.get("text") or "")
                    return self._reply({"ok": True})
                return self._reply({"text": about_text()})
            if path == "/api/contacts":
                return self._reply(contacts_api(q if self.command == "POST" else {}))
            if path in ("/about", "/features", "/contacts"):
                raw = {"/about": ABOUT_PAGE, "/features": FEATURES_PAGE, "/contacts": CONTACTS_PAGE}[path].encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/api/privacy":
                return self._reply(privacy_summary())
            if path == "/api/privacy/delete":
                return self._reply(privacy_delete_api(q))
            if path in ("/privacy", "/api/privacy/export"):
                if path == "/privacy":
                    raw, ctype, extra = PRIVACY_PAGE.encode(), "text/html; charset=utf-8", {}
                else:
                    raw, ctype = privacy_export(), "application/zip"
                    extra = {"Content-Disposition": f"attachment; filename=secretary-data-{datetime.now(TZ).strftime('%Y-%m-%d')}.zip"}
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                for k, v in extra.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/text":
                return self._reply(text_action(dict(q, via_agent=True, copy=not phonelink_ready())))
            if path == "/applications":
                return self._reply(applications_action(q))
            if path == "/notes":
                return self._reply(notes_action(q))
            if path == "/canvas":
                return self._reply(canvas_action(q))
            if path == "/canvas/alerts":
                return self._reply({"messages": canvas_alerts()})
            if path == "/briefing-data":
                return self._reply(briefing_data())
            if path == "/dedupe":
                keys = q.get("keys") or []
                if isinstance(keys, str):
                    keys = [k for k in keys.split(",") if k]
                return self._reply({"new": mark_new([str(k) for k in keys])})
            return self._reply({"error": "not found"}, 404)
        except Exception as e:
            traceback.print_exc()
            return self._reply({"error": str(e)}, 500)


if __name__ == "__main__":
    os.makedirs(DATA_DIR, exist_ok=True)
    threading.Thread(target=telegram_worker, daemon=True).start()
    threading.Thread(target=first_run_seed, daemon=True).start()
    threading.Thread(target=memory_worker, daemon=True).start()
    threading.Thread(target=scheduler_worker, daemon=True).start()
    threading.Thread(target=desk_worker, daemon=True).start()
    threading.Thread(target=library_worker, daemon=True).start()
    threading.Thread(target=catch_up_worker, daemon=True).start()
    log("Helper listening on :8090")
    ThreadingHTTPServer(("0.0.0.0", 8090), Handler).serve_forever()
