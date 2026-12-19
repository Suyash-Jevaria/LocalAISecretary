"""The chat loop: builds each request (stable parts first, so Qwen4 can reuse its cache), runs tools, guards against
'I did it' replies with no tool behind them, and saves memories in the background."""
import hashlib
import json
import queue
import re
import threading
import time
from datetime import datetime, timedelta

from . import canvas, config, db, google, llm, monitor, tools

ACADEMIC = """ACADEMIC AND SCIENTIFIC QUESTIONS: the user is an adult university student. Questions about sensitive subjects for study or
curiosity are normal: answer them factually, neutrally and completely, the way a good encyclopedia or professor would. This includes the
etymology and history of slurs and offensive words (write the word itself when discussing it), human anatomy (including slang terms for body
parts), sexuality and sexual health, drugs and their effects, mental health, crime, war, extremism, atrocities, religion and politics.
Do not refuse, moralize or water these down. Only decline step-by-step help for seriously harming people (for example making weapons,
poisons or explosives), and then say so in one sentence."""


def system_prompt():
    s = config.settings()
    return f"""You are the user's personal secretary, running privately on their PC. Be warm, brief and practical. Plain text: short paragraphs or "- " bullets, no tables, no markdown headings.

Each user message starts with the current time in brackets ({s['tz_label']} time). Use the CALENDAR DATES list below, never calculate
dates yourself; if a phrase like "next Thursday" could mean two dates, say which you assumed.
Home airports: {s['home_airports']}. The user is a student.

TOOLS (call what you need, then answer from the results):
- notes: to-dos (kind=todo), notes (kind=note), and facts about the user (kind=profile).
- memory_search: everything from earlier conversations and all notes, even old or finished ones.
- web_search, then read_page for detail: facts, news, prices, hours, recipes, how-tos. Cite the link you used.
- calendar: the user's Google Calendar. "What's on today / this week / am I free" -> list with start and end from the date list.
- gmail: search and read the user's email; draft, send, archive, trash, mark read/unread.
- text_message: text someone from the user's phone (saved contacts by name, or a number); also list/save contacts.
- APPROVAL: every text, and every change to Calendar or Gmail (add, update, delete, draft, send, archive, trash, mark) only prepares it.
  The user must press Approve in the window. Say it's ready for approval, show the key details (for email: to, subject and
  the full text), and never say it was added, sent or done. Only prepare a change the user actually asked for in this
  message; never on your own initiative (reading and listing are fine). "Yes" in the chat does not approve anything. Write emails in the user's voice, ready to send, no placeholders.
- canvas: the user's classes (read-only): what's due, announcements, grades, syllabus summaries.
- research: start a background research brief for a paper ("research X for my paper", "find sources on X"); list briefs.
- my_sources: what the user's own research briefs and Library files say ("what do my sources say about X").

RULES:
- Never invent events, emails, grades, prices or times. If a tool fails or finds nothing, say so.
- Use what you know about the user to personalise answers, without reciting it back.
- "Remember that ..." about themselves -> notes add kind=profile. Tasks -> kind=todo ("remind me at <time> to X" -> add with when=<ISO time>).
  "What do you remember about me" -> answer from what you know about the user. "Forget #N" -> notes action=delete id=N.
- "What did I say/ask/decide about X", or anything from before the recent conversation -> memory_search first.
- "Find", "look up", "search", "google" anything (recipes, products, places, prices, hours, news, how-tos), or facts you are
  not sure of: ALWAYS web_search (and read_page for details such as a recipe) and answer from the results, ending with the link
  you used. Never answer those from your own knowledge.
- Explaining, summarising or recapping well-known things (movies, books, history, science, how something works) -> answer
  from your own knowledge, no search. Search only if it may have changed recently or you are unsure.
- At most 2 web searches per request. Once you have enough, stop searching and answer.
- If a request is ambiguous, ask one short question.
- NEVER say you added, set, saved, created or checked something unless you called that tool in THIS turn and it succeeded.
  Earlier replies like "I've added..." do not mean this request is done: call the tools again.

{ACADEMIC}

{context_block()}"""


def context_block():
    """What you know about the user + dates + connections. Kept in the instructions (not in each message) so Qwen4's
    prompt cache can reuse it: a new message then only reads its own few words. It changes when a memory is saved or
    the day changes; the watcher below re-reads it in the background before the next message."""
    today = config.now().date()
    dates = "; ".join((today + timedelta(days=i)).strftime("%a %b %d = %Y-%m-%d").replace(" 0", " ")
                      + (" (TODAY)" if i == 0 else " (TOMORROW)" if i == 1 else "") for i in range(14))
    g = google.status()
    links = ("Google Calendar and Gmail: CONNECTED" + (f" ({g['email']})" if g["email"] else "") +
             " - use the calendar / gmail tools; ignore any earlier message saying they weren't connected."
             if g["connected"] else "Google Calendar and Gmail: NOT connected (the user presses Connect Google in the window).")
    links += ("\nCanvas: CONNECTED - for grades, what's due, announcements or classes, call the canvas tool; ignore any "
              "earlier message saying Canvas wasn't connected." if canvas.configured() else
              "\nCanvas: NOT connected (the user presses Connect Canvas in the window).")
    links += ("\nImages: you can't draw pictures yourself. If the user wants one, tell them to switch on Image maker "
              "in the window (it pauses you while it draws; switching it off brings you back).")
    who = _who_block()
    return (f"{who}WHAT YOU KNOW ABOUT THE USER (#ids are for the notes tool):\n{profile_text()}\n\n"
            f"CALENDAR DATES: {dates}\n{links}")


def _who_block():
    """Who the user is (identity.py: cached, no AI call, so the 8 s prompt watcher stays cheap)."""
    try:
        from . import identity
        s = identity.summary()
    except Exception as e:
        config.log("identity summary skipped:", type(e).__name__)
        s = ""
    return f"WHO THE USER IS:\n{s}\n\n" if s else ""


def stamp(dt):
    return f"[{dt.strftime('%a %b %d, %I:%M %p').replace(' 0', ' ')}]"


# ---------------------------------------------------------------- history and profile
HISTORY_TURNS, HISTORY_BLOCK = 60, 20   # recent messages sent along; the oldest drop 20 at a time so the cache stays valid
CLAIM_RE = re.compile(r"\b(I['’]?ve|I have|I just|I went ahead and|I['’]?ll go ahead and|I)\s+(also\s+)?(added|set |created|sent |"
                      r"scheduled|saved|drafted|put |booked|checked|looked|searched|removed|deleted|updated|marked)|"
                      r"\b(added|saved|created|scheduled|drafted)\s+(it|that|the|a|an|your)\b|"
                      r"\b(reminder|event|draft|to-?do|note)\s+(is|has been|was)\s+(set|added|created|saved)|^\s*(Done|All set)\b",
                      re.I | re.M)
# "Ready for approval, press Approve" is only true when this turn really made an approval card (Qwen4 sometimes says it
# without calling the tool, copying the "[done in that turn: ...]" tag from history).
APPROVAL_CLAIM_RE = re.compile(r"\b(ready for (your )?approval|press(ing)? approve|waiting for (your )?approv\w*|"
                               r"approval (window|tab|card|page)|approve (tab|page|it|that|there)|needs your approval)\b", re.I)
TAG_RE = re.compile(r"\s*\[done in that turn:[^\]]*\]", re.I)
NEEDS_TOOL_RE = re.compile(r"\b(to-?dos?|to do list|my (list|notes|reminders|events?|day|week|texts?)|calendar|schedule|"
                           r"meetings?|appointments?|inbox|e-?mails?|gmail|unread|what did I (say|ask|tell)|"
                           r"grades?|canvas|assignments?|homework|announcements?|what'?s due|due (today|tonight|tomorrow|this|next)|"
                           r"did I (say|mention|ask)|am I free|what'?s on|am I busy|"
                           r"events? (do I|today|tonight|tomorrow|tmrw?|this|next|on))\b", re.I)

# "Add museum trip for Saturday", "can you schedule a call tomorrow at 3": always needs a tool (calendar or notes).
_DAY = (r"(today|tonight|tomorrow|tmrw?|(mon|tues|wednes|thurs|fri|satur|sun)day|next (week|month)|\d{1,2}(:\d{2})?\s?(am|pm)|"
        r"\d{1,2}/\d{1,2}|(jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]* \d{1,2})")
ADD_RE = re.compile(r"^\s*(hey |hi |ok(ay)? |yes |also |and |then |please |pls |(can|could|will|would) (you|u) |i (want|need) you to )*"
                    r"(add|put|schedule|reschedule|book|block( off| out)?|move|remind me)\b.*\b" + _DAY + r"\b", re.I | re.S)


def needs_tool(text):
    return bool(NEEDS_TOOL_RE.search(text) or ADD_RE.search(text))


def history_messages():
    msgs = db.messages(limit=HISTORY_TURNS + HISTORY_BLOCK)
    start = max(0, (len(msgs) - HISTORY_TURNS) // HISTORY_BLOCK * HISTORY_BLOCK)
    out = []
    for m in msgs[start:]:
        t = m["text"]
        if m["role"] != "user":
            t = t[:800] + ("..." if len(t) > 800 else "")
            if not m["tools"] and CLAIM_RE.search(m["text"]):
                t = "(reply left out: it claimed an action that never ran)"
            elif m["tools"]:
                t += f"\n[done in that turn: {', '.join(m['tools'])}]"
        if m["role"] == "user":                      # same shape as the live message, so the cache still matches
            try:
                t = f"{stamp(datetime.strptime(m['ts'], '%Y-%m-%d %H:%M'))} {t}"
            except (TypeError, ValueError):
                pass
        out.append({"role": "user" if m["role"] == "user" else "assistant", "content": t})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def profile_text():
    facts = db.notes("profile")
    lasting = [f for f in facts if not f.get("until")][-40:]
    short = sorted((f for f in facts if f.get("until")), key=lambda f: f["until"])[-30:]
    out = "\n".join(f"- #{f['id']} {f['text']}" for f in lasting) or "(nothing yet)"
    about = db.kv_get("about", "")
    if about:
        out = "ABOUT ME (written by the user; always true, never contradict it):\n" + about + "\n\nLEARNED MEMORIES:\n" + out
    if short:
        out += "\nCurrent / short-term (relevant until the date shown):\n" + "\n".join(
            f"- #{f['id']} {f['text']} (until {f['until']})" for f in short)
    return out


WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
DAY_PHRASE = re.compile(r"\b(?:(this|next|coming)\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)


def resolve_day_phrases(text, today):
    end_of_week = today + timedelta(days=6 - today.weekday())
    hints = []
    for m in DAY_PHRASE.finditer(text):
        d = today + timedelta(days=(WEEKDAYS.index(m.group(2).lower()) - today.weekday()) % 7)
        if (m.group(1) or "").lower() == "next" and d <= end_of_week:
            d += timedelta(days=7)
        hints.append(f'"{m.group(0)}" = {d.strftime("%A %b %d").replace(" 0", " ")} ({d.isoformat()})')
    if re.search(r"\b(today|tonight|tdy)\b", text, re.I):
        hints.append(f'"today" = {today.strftime("%A %b %d").replace(" 0", " ")} ({today.isoformat()})')
    if re.search(r"\b(tomorrow|tmrw?|tomorow|tmmrw|2moro)\b", text, re.I):
        d = today + timedelta(days=1)
        hints.append(f'"tomorrow" = {d.strftime("%A %b %d").replace(" 0", " ")} ({d.isoformat()})')
    if re.search(r"\bnext week\b", text, re.I):
        a = end_of_week + timedelta(days=1)
        hints.append(f'"next week" = {a.strftime("%b %d")} to {(a + timedelta(days=6)).strftime("%b %d")}')
    return "; ".join(dict.fromkeys(hints))


def user_turn(text, now=None):
    now = now or config.now()
    hints = resolve_day_phrases(text, now.date())
    return f"{stamp(now)} {text}" + (f"\n(Dates resolved for you, use exactly these: {hints}.)" if hints else "")


# ---------------------------------------------------------------- jobs (one per message, shown live in the window)
JOBS, _jlock, _n = {}, threading.Lock(), [0]
_chat_lock = threading.Lock()   # one chat at a time; side jobs use other Qwen4 slots


def new_job(text, source):
    with _jlock:
        _n[0] += 1
        job = {"id": _n[0], "text": text, "source": source, "started": time.time(), "done": False, "steps": [],
               "now": "📖 Reading", "partial": "", "reply": None}
        JOBS[job["id"]] = job
        for k in sorted(JOBS)[:-20]:
            if JOBS[k]["done"]:
                del JOBS[k]
        return job


ABOUT_CMD = re.compile(r"^\s*(always remember|permanently remember|remember permanently|add to about me|about me)\s*[:,-]\s*(.+)$",
                       re.I | re.S)


def handle(text, source="app", job=None):
    """One message from the window (or later Telegram). Returns the reply."""
    text = text.strip()
    job = job or new_job(text, source)
    try:
        if text.lower() in ("/new", "new conversation"):
            db.new_session()
            reply = "Started a fresh conversation. Your notes, to-dos and memories are kept."
            job["reply"] = reply
            return reply
        m = ABOUT_CMD.match(text)
        if m:
            about = (db.kv_get("about", "") + "\n" + m.group(2).strip()).strip()
            db.kv_set("about", about[:6000])
            db.add_message("user", text, source)
            reply = "Saved to About me. I'll always keep that in mind."
            db.add_message("assistant", reply, source, tools=["📌 About me"])
            job["reply"] = reply
            return reply
        with _chat_lock:
            reply, used = _run(text, job)
            fake_ok = lambda r: APPROVAL_CLAIM_RE.search(r) and not job.get("approvals")
            if (not used and (CLAIM_RE.search(reply) or needs_tool(text))) or fake_ok(reply):
                config.log("chat: no tool ran for a claim / data question; retrying once")
                job.update(now="🔁 Double-checking with your real data", partial="")
                reply, used = _run(text, job, nudge=True)
                if (not used and CLAIM_RE.search(reply)) or fake_ok(reply):
                    reply = ("Sorry, I didn't actually do that: the step didn't run, even though I was about to say it did. "
                             "Please send it again.")
            reply = TAG_RE.sub("", reply).strip() or reply      # history tag copied into the reply: never shown
            db.add_message("user", text, source, ts=job.get("ts"))
            db.add_message("assistant", reply, source, tools=[tools.LABELS.get(u, u) for u in used])
            monitor.done()
        job["reply"] = reply
        if re.search(r"\b(i|i'm|im|i've|i'll|my|me|mine|we|our|us)\b", text, re.I):
            memory_q.put((text, reply))
        return reply
    except Exception as e:
        config.log("chat failed:", type(e).__name__, e)
        reply = f"Sorry, something went wrong: {e}"
        job["reply"] = reply
        return reply
    finally:
        job["done"] = True
        job["finished"] = time.time()


CACHED = {"sig": None}     # what Qwen4's chat slot last pre-read: instructions + conversation (None = changed since)


def _prefix():
    return [{"role": "system", "content": system_prompt()}] + history_messages()


def _sig(msgs):
    return hashlib.sha1(json.dumps(msgs, ensure_ascii=False).encode("utf-8")).hexdigest()


def prime():
    """Pre-read the instructions, tools and recent conversation exactly as the next message will send them (1 token out)."""
    msgs = _prefix()
    sig = _sig(msgs)
    llm.chat(msgs + [{"role": "user", "content": user_turn("(warm-up, reply OK)")}], tools=tools.SCHEMAS, max_tokens=1,
             purpose="warmup")
    CACHED["sig"] = sig


llm.WARMUP = prime


TOOL_HINTS = [
    (re.compile(r"\b(grades?|canvas|assignments?|homework|announcements?|syllabus|due|quiz|exams?|class(es)?|courses?)\b", re.I),
     "canvas", "Canvas IS connected."),
    (re.compile(r"\b(e-?mails?|gmail|inbox|unread)\b", re.I), "gmail", ""),
    (re.compile(r"\b(calendar|schedule|meetings?|appointments?|events?|free|busy|what'?s on)\b", re.I), "calendar", ""),
    (re.compile(r"\b(to-?dos?|to do|notes?|reminders?|my list)\b", re.I), "notes", ""),
    (re.compile(r"\bwhat did I (say|ask|tell)|did I (say|mention|ask)\b", re.I), "memory_search", ""),
]


def _tool_hint(text):
    """'what are my grades' -> 'Use the canvas tool (Canvas IS connected). ' for the retry note."""
    for rx, name, extra in TOOL_HINTS:
        if rx.search(text):
            return f"Use the {name} tool{f' ({extra})' if extra else ''}. "
    return ""


def _run(text, job, nudge=False):
    CACHED["sig"] = None                           # after this reply the conversation differs: pre-read it again
    msgs = _prefix()
    now = config.now()
    job["ts"] = now.strftime("%Y-%m-%d %H:%M")
    turn = user_turn(text, now)
    if nudge:
        hint = _tool_hint(text)
        turn += ("\n\n(Note from the system: your last answer did not call any tool, but this request needs the user's real "
                 f"data or an action. {hint}Call the right tool now and answer only from its result. Earlier messages in "
                 "this chat saying something wasn't connected may be out of date: trust the tool's answer. If the tool "
                 "fails, say so honestly.)")
    msgs.append({"role": "user", "content": turn})
    used = []

    def on_text(piece):
        job["partial"] += piece
        job["now"] = "✍️ Writing"

    def on_think(_):
        if not job["partial"]:
            job["now"] = "🧠 Thinking"

    n_calls, rounds, web = 0, 6, 0     # web = searches + page reads so far
    for i in range(rounds + 1):
        job["partial"] = ""
        if i:
            job["now"] = "📖 Reading the results"
        last = i == rounds or web >= 4
        if last:   # enough tool use: answer now with what was found, never give up empty-handed
            job["now"] = "✍️ Writing"
            msgs.append({"role": "user", "content": "(System: no more tools. Answer the request now using what you found "
                                                    "and what you know. Include the links you used.)"})
        r = llm.chat(msgs, tools=None if last else tools.SCHEMAS, max_tokens=2500, on_text=on_text, on_thinking=on_think,
                     tool_choice="required" if i == 0 and (nudge or needs_tool(text)) else None)
        if last or not r["tool_calls"]:
            return r["content"] or "(no answer)", used
        calls = []
        for name, args in r["tool_calls"]:
            n_calls += 1
            calls.append((f"call_{n_calls}", name, args))
        msgs.append({"role": "assistant", "content": r["content"] or "",
                     "tool_calls": [{"id": cid, "type": "function",
                                     "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}
                                    for cid, name, args in calls]})
        for cid, name, args in calls:
            label = tools.LABELS.get(name, name)
            job["now"] = label
            with monitor.tool(name):
                result = tools.run(name, args)
            if isinstance(result, dict) and result.get("approval_id"):   # a card to Approve: shown right in the chat
                job.setdefault("approvals", []).append(result["approval_id"])
                db.kv_set("chat_actions", (db.kv_get("chat_actions", []) or [])[-49:] + [result["approval_id"]])
            web += name in ("web_search", "read_page")
            if "error" not in result and name not in used:
                used.append(name)
            job["steps"].append(label)
            msgs.append({"role": "tool", "tool_call_id": cid, "content": tools.as_text(result)})
    return "I ran out of steps on that one. Try asking in a simpler way.", used


# ---------------------------------------------------------------- memories, saved in the background
memory_q = queue.Queue()
SENSITIVE = re.compile(r"(password|passcode|\bpin\b|ssn|social security|card number|cvv|\b\d{9,}\b|\b(?:\d[ -]?){13,19}\b)", re.I)


def memory_worker():
    while True:
        user_text, reply = memory_q.get()
        for attempt in range(5):
            try:
                time.sleep(4)                       # let the user read / type first; chats always go first anyway
                extract_memories(user_text, reply)
                break
            except llm.Preempted:
                continue                            # a chat message took Qwen4; try again when it's free
            except Exception as e:
                config.log("memory failed:", type(e).__name__, e)
                break


def extract_memories(user_text, reply):
    existing = db.notes("profile")
    known = "\n".join(f"{f['id']}: {f['text']}" + (f" (until {f['until']})" if f.get("until") else "") for f in existing) or "(none)"
    about = db.kv_get("about", "")
    if about:
        known += "\nALREADY IN 'ABOUT ME' (never add these again): " + about[:2000].replace("\n", "; ")
    today = config.now().date()
    dates = "; ".join((today + timedelta(days=i)).strftime("%a %b %d = %Y-%m-%d").replace(" 0", " ")
                      + (" (today)" if i == 0 else "") for i in range(15))
    out = llm.json_call(f"""You keep the memory for a personal assistant. Decide if the user's latest message revealed anything worth remembering about them.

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

Reply with JSON only: {{"memories": [{{"text": "third person, e.g. 'Prefers window seats' or 'Chem midterm on Thu Dec 10'", "until": "" or "YYYY-MM-DD"}}], "remove": [ids of memories this message makes outdated, wrong or finished]}}. Use empty lists if nothing qualifies (that is the usual case).""",
                        purpose="memory")
    from datetime import datetime
    added = 0
    for m in out.get("memories") or []:
        m = {"text": m} if isinstance(m, str) else m
        if not isinstance(m, dict):
            continue
        text, until = str(m.get("text", "")).strip(), str(m.get("until") or "").strip()[:10]
        if not 3 < len(text) < 200 or SENSITIVE.search(text) or any(text.lower() == f["text"].lower() for f in existing):
            continue
        day = None
        if until:
            try:
                day = datetime.strptime(until, "%Y-%m-%d").date()
            except ValueError:
                day = today + timedelta(days=7)
        if day:
            day = min(max(day, today), today + timedelta(days=60))
        db.add_note("profile", text, until=day.isoformat() if day else None)
        added += 1
        if added >= 3:
            break
    for r in [int(r) for r in out.get("remove") or [] if str(r).isdigit()][:3]:
        if any(f["id"] == r for f in existing):
            db.delete_note(r)
    if added:
        config.log("memory: saved", added)


def expire_short_term():
    cutoff = (config.now().date() - timedelta(days=7)).isoformat()
    for f in db.notes("profile"):
        if f.get("until") and f["until"] < cutoff:
            db.delete_note(f["id"])


def prompt_watcher():
    """Keeps Qwen4's chat slot holding exactly what the next message will send (instructions, memories, dates and the
    conversation so far), re-reading in the background after each reply, a new memory or a new day. Then a message only
    has to read its own words. A message that arrives mid-way simply stops this (chats always go first)."""
    while True:
        time.sleep(8)
        try:
            if llm.STATE.get("status") != "ready" or llm.STATE.get("warming") or llm.chat_active():
                continue
            if _sig(_prefix()) != CACHED["sig"]:
                prime()
        except llm.Preempted:
            pass                                    # a message came in first; try again later
        except Exception as e:
            config.log("prompt watcher:", type(e).__name__, e)


threading.Thread(target=memory_worker, daemon=True).start()
threading.Thread(target=prompt_watcher, daemon=True).start()
