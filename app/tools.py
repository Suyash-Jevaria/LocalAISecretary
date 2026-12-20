"""Tools the model can call. Each has a schema (what the model sees), a runner, and a step label for the window.
Notes / to-dos / memories, long-term memory search, web search, reading a page, Google Calendar, Gmail.
Anything that changes Calendar or Gmail is only queued here; it runs when the user presses Approve (see execute)."""
import json
import os
import re
import subprocess
import threading
from datetime import datetime, timedelta

from . import canvas, config, db, google, web


def fn(name, desc, props, required=()):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": list(required)}}}


SCHEMAS = [
    fn("notes", "The user's to-dos, notes and the facts you remember about them (kind=profile). "
                "list = open items; add; done = finish a to-do; delete = remove any item by id (also 'forget #N'); search.",
       {"action": {"type": "string", "enum": ["list", "add", "done", "delete", "search"]},
        "kind": {"type": "string", "enum": ["todo", "note", "profile"], "description": "default todo"},
        "text": {"type": "string", "description": "item text (add/search), or words to find the item (done)"},
        "id": {"type": "integer", "description": "item id (done/delete)"},
        "when": {"type": "string", "description": "reminder time as ISO datetime, e.g. 2026-12-09T15:00 (to-dos only)"},
        "until": {"type": "string", "description": "profile facts only: YYYY-MM-DD after which it no longer matters"}},
       ["action"]),
    fn("memory_search", "Search EVERYTHING from the past: all earlier conversations (not just the recent ones you see), "
                        "and all notes, to-dos and memories, including finished or deleted-from-view ones. Use it when the "
                        "user asks what they said/decided/asked before, or refers to something you don't see.",
       {"query": {"type": "string", "description": "a few key words"}}, ["query"]),
    fn("web_search", "Search the web (results: title, link, snippet). For facts, news, prices, hours, recipes, how-tos.",
       {"query": {"type": "string"}}, ["query"]),
    fn("read_page", "Open a web page and read its main text (recipes come back as ingredients + steps). "
                    "Use after web_search when snippets are not enough.",
       {"url": {"type": "string"}}, ["url"]),
    fn("calendar", "The user's Google Calendar (all their calendars). list = events between start and end (optionally "
                   "matching query); get = one event in full by id. add / update / delete wait for the user's approval in the window. Times are local "
                   "ISO, e.g. 2026-12-09T15:00. For update/delete, list first to get the event id.",
       {"action": {"type": "string", "enum": ["list", "get", "add", "update", "delete"]},
        "start": {"type": "string", "description": "list: from; add/update: event start"},
        "end": {"type": "string", "description": "list: until; add/update: event end (default 1 hour after start)"},
        "query": {"type": "string", "description": "list: words to match (optional)"},
        "title": {"type": "string"}, "location": {"type": "string"}, "description": {"type": "string"},
        "all_day": {"type": "boolean"}, "id": {"type": "string", "description": "event id (get/update/delete)"}},
       ["action"]),
    fn("gmail", "The user's Gmail. search (Gmail search syntax, e.g. 'is:unread', 'from:amy newer_than:7d'; empty = "
                "inbox) and read (full text by id) run right away. draft, send, archive, trash, mark_read, mark_unread "
                "wait for the user's approval in the window. For a reply, give reply_to = the message id.",
       {"action": {"type": "string", "enum": ["search", "read", "draft", "send", "archive", "trash", "mark_read",
                                               "mark_unread"]},
        "query": {"type": "string"}, "id": {"type": "string", "description": "message id (read/archive/trash/mark)"},
        "to": {"type": "string"}, "cc": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"},
        "reply_to": {"type": "string", "description": "id of the message being answered (optional)"}},
       ["action"]),
    fn("canvas", "The user's Canvas classes (read-only). upcoming = assignments/quizzes due in the next `days` days "
                 "(optionally one course); announcements; grades; syllabus = summary of a course's syllabus; courses.",
       {"action": {"type": "string", "enum": ["upcoming", "announcements", "grades", "syllabus", "courses"]},
        "course": {"type": "string", "description": "course name or code (optional, required for syllabus)"},
        "days": {"type": "integer", "description": "upcoming: how many days ahead (default 7)"},
        "refresh": {"type": "boolean", "description": "syllabus: re-read it instead of the saved summary"}},
       ["action"]),
    fn("research", "The research desk: start = begin a background research brief for the user's paper (web sources, "
                   "verified quotes, APA references; takes a few minutes; the user gets a message when it's ready). "
                   "list = recent briefs and their status.",
       {"action": {"type": "string", "enum": ["start", "list"]},
        "topic": {"type": "string", "description": "start: what to research, in the user's words"}},
       ["action"]),
    fn("my_sources", "Search the user's own sources: their research briefs and the files in their Library folder "
                     "(PDFs, Word, notes). Use when they ask what their sources/readings/briefs say. Cite file names.",
       {"query": {"type": "string", "description": "key words"}}, ["query"]),
    fn("text_message", "Text someone from the user's phone (through Phone Link on this PC). send waits for the user's "
                       "approval. to = a saved contact's name, or a phone number. contacts = list saved contacts; "
                       "save_contact = save name + number (no approval needed).",
       {"action": {"type": "string", "enum": ["send", "contacts", "save_contact"]},
        "to": {"type": "string", "description": "contact name or phone number"},
        "body": {"type": "string", "description": "the text, written as the user, ready to send"},
        "name": {"type": "string", "description": "save_contact: the name"},
        "number": {"type": "string", "description": "save_contact: the phone number"}},
       ["action"]),
]

SCHEMAS.append(fn(
    "people", "The user's People memory: people they met and what to remember about them. add = save the people in a "
              "note the user wrote about meeting someone (pass the user's words as text; it extracts names, where met, org, "
              "interests, dates, promises). find = look someone up, or 'who do I know at X / in Y' (query). note = add one "
              "new fact to a saved person (query = their name, text = the fact). intro = facts about two people (a, b) so "
              "you can draft an intro message for the user to copy. Never look people up on the web.",
    {"action": {"type": "string", "enum": ["add", "find", "note", "intro"]},
     "text": {"type": "string"}, "query": {"type": "string"},
     "a": {"type": "string", "description": "intro: first person's name"}, "b": {"type": "string", "description": "intro: second"}},
    ["action"]))

LABELS = {"people": "👤 People", "notes": "📝 Notes / to-dos", "memory_search": "🗂️ Searched past conversations", "web_search": "🔎 Searched the web",
          "read_page": "📄 Read a web page", "calendar": "📅 Calendar", "gmail": "✉️ Gmail", "text_message": "💬 Texts",
          "canvas": "📚 Canvas", "research": "🔬 Research desk", "my_sources": "📖 Your sources"}
PHONELINK = os.path.join(config.ROOT, "tools", "phonelink_send.ps1")

WAITING = {"status": "waiting for approval",
           "tell_user": "Say it's ready and they can press Approve (or Cancel) in the window. It is NOT done yet."}


# ---------------------------------------------------------------- calendar + gmail
def calendar(a):
    act = (a.get("action") or "list").lower()
    if act == "list":
        start = parse_when(a.get("start")) or config.now().replace(hour=0, minute=0, second=0, microsecond=0)
        end = parse_when(a.get("end")) or start + timedelta(days=7)
        if end <= start:
            end = start + timedelta(days=1)
        missed = []
        ev = google.list_events(start, end, a.get("query") or None, missed)
        slim = []                                   # less for Qwen4 to read (faster replies); full notes via action=get
        for e in ev:
            e = {k: v for k, v in e.items() if v not in (None, "", False, [])}
            if len(e.get("notes") or "") > 160:
                e["notes"] = e["notes"][:160].rstrip() + "… (more: action=get)"
            slim.append(e)
        ev = slim
        note = None if ev else "no events in that range"
        if missed:
            note = f"INCOMPLETE: Google couldn't open {', '.join(missed)} just now. Tell the user what's missing."
        return {"today": config.now().strftime("%a %b %d"), "from": google._fmt(start), "until": google._fmt(end), "events": ev,
                "note": note}
    if act == "get":                                 # read-only: one event with its full notes
        if not a.get("id"):
            return {"error": "id is required (list events first)"}
        _, e = google.get_event(a["id"])
        st, en = e.get("start") or {}, e.get("end") or {}
        return {"id": e.get("id"), "title": e.get("summary") or "(no title)", "start": st.get("dateTime") or st.get("date"),
                "end": en.get("dateTime") or en.get("date"), "location": e.get("location") or "",
                "notes": (e.get("description") or "")[:4000], "link": e.get("htmlLink") or ""}
    if act == "add":
        start = parse_when(a.get("start"))
        if not a.get("title") or not start:
            return {"error": "title and start are required"}
        end = parse_when(a.get("end"))
        all_day = bool(a.get("all_day"))
        when = start.strftime("%a %b %d") if all_day else google._fmt(start) + (
            "–" + end.strftime("%I:%M %p").lstrip("0") if end else " (1 hour)")
        args = {"title": a["title"], "start": start.isoformat(), "end": end.isoformat() if end else None,
                "all_day": all_day, "location": a.get("location") or "", "description": a.get("description") or ""}
        details = "\n".join(x for x in (when, a.get("location"), a.get("description")) if x)
        act_row = db.add_action("calendar_add", args, f"Add event: {a['title']}", details)
        return {**WAITING, "approval_id": act_row["id"], "would_add": a["title"], "when": when}
    if act in ("update", "delete"):
        eid = a.get("id")
        if not eid:
            return {"error": "id is required: list the events first"}
        _, ev = google.get_event(eid)
        title = ev.get("summary", "(no title)")
        s = ev.get("start", {})
        when = s.get("date") or google._fmt(google._local(s["dateTime"]))
        if act == "delete":
            row = db.add_action("calendar_delete", {"id": eid}, f"Delete event: {title}", when)
            return {**WAITING, "approval_id": row["id"], "would_delete": title, "when": when}
        changes, shown = {}, []
        for k, name in (("title", "summary"), ("location", "location"), ("description", "description")):
            if a.get(k):
                changes[name] = a[k]
                shown.append(f"{k}: {a[k]}")
        for k in ("start", "end"):
            d = parse_when(a.get(k))
            if d:
                changes[k] = d.isoformat()
                shown.append(f"{k}: {google._fmt(d)}")
        if not changes:
            return {"error": "nothing to change"}
        row = db.add_action("calendar_update", {"id": eid, "changes": changes}, f"Change event: {title}",
                            f"Now: {when}\n" + "\n".join(shown))
        return {**WAITING, "approval_id": row["id"], "would_change": title, "changes": shown}
    return {"error": f"unknown action {act}"}


def gmail(a):
    act = (a.get("action") or "search").lower()
    if act == "search":
        r = google.search_mail(a.get("query") or "", 10)
        return {"emails": r, "note": None if r else "no emails match"}
    if act == "read":
        if not a.get("id"):
            return {"error": "id is required: search first"}
        m = google.read_mail(a["id"])
        return {k: v for k, v in m.items() if not k.startswith("_")}
    if act in ("draft", "send"):
        raw, thread, shown = google.build_mail(a.get("to") or "", a.get("subject") or "", a.get("body") or "",
                                               a.get("cc") or "", a.get("reply_to") or None)
        subject = shown.split("Subject: ", 1)[1].split("\n", 1)[0]
        row = db.add_action("gmail_" + act, {"raw": raw, "thread": thread},
                            ("Send email: " if act == "send" else "Save draft: ") + subject, shown)
        return {**WAITING, "approval_id": row["id"], "email": shown}
    if act in ("archive", "trash", "mark_read", "mark_unread"):
        if not a.get("id"):
            return {"error": "id is required: search first"}
        meta = google.api("GET", f"{google.GMAIL}/messages/{a['id']}", {"format": "metadata",
                                                                         "metadataHeaders": ["From", "Subject"]})
        h = google._headers(meta)
        what = f"{h.get('subject', '(no subject)')} — from {google._short_from(h.get('from'))}"
        verb = {"archive": "Archive", "trash": "Move to trash", "mark_read": "Mark read", "mark_unread": "Mark unread"}[act]
        row = db.add_action("gmail_" + act, {"id": a["id"]}, f"{verb}: {h.get('subject', '(no subject)')}", what)
        return {**WAITING, "approval_id": row["id"], "would": verb.lower(), "email": what}
    return {"error": f"unknown action {act}"}


def _digits(s):
    return re.sub(r"\D", "", s or "")


def find_contact(name):
    """Contact by name, first name or alias (case-insensitive). Returns (contact, matches)."""
    n = (name or "").strip().lower()
    hits = []
    for c in db.contacts():
        names = [c["name"].lower(), *[a.lower() for a in c["aliases"]], *[p.strip().lower() for p in c["name"].split("/")]]
        if n in names or any(x.split()[0] == n for x in names if x.split()):
            hits.append(c)
    return (hits[0] if len(hits) == 1 else None), hits


def text_message(a):
    act = (a.get("action") or "send").lower()
    if act == "contacts":
        return {"contacts": [{"name": c["name"], "number": c["number"], "also_called": c["aliases"]} for c in db.contacts()]}
    if act == "save_contact":
        if not a.get("name") or len(_digits(a.get("number"))) < 7:
            return {"error": "name and a phone number are required"}
        db.save_contact(a["name"].strip(), a["number"].strip())
        return {"saved": {"name": a["name"].strip(), "number": a["number"].strip()}}
    to, body = (a.get("to") or "").strip(), (a.get("body") or "").strip()
    if not to or not body:
        return {"error": "who to text (to) and the text (body) are required"}
    if len(_digits(to)) >= 7 and not re.search(r"[A-Za-z]", to):
        name, number = "", to
    else:
        c, hits = find_contact(to)
        if not c:
            return {"error": f"several contacts match '{to}': ask which one", "matches": [h["name"] for h in hits]} if hits \
                else {"error": f"no saved contact called '{to}'. Ask the user for the number (then save_contact)."}
        name, number = c["name"], c["number"]
    who = f"{name} ({number})" if name else number
    row = db.add_action("text_send", {"number": number, "name": name, "body": body}, f"Text {name or number}",
                        f"To: {who}\n\n{body}")
    return {**WAITING, "approval_id": row["id"], "to": who, "text": body}


def send_text(number, name, body):
    """Runs the Phone Link script (it checks the recipient and text before pressing Send). Only inside execute()."""
    if not getattr(_text_guard, "aid", None):
        config.log("BLOCKED a text without approval")
        raise PermissionError("Blocked: texts only go out after the user presses Approve.")
    p = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", PHONELINK],
                       input=json.dumps({"number": number, "name": name, "body": body}), capture_output=True,
                       text=True, encoding="utf-8", timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        r = json.loads((p.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise RuntimeError("Phone Link script gave no answer") from None
    if not r.get("ok"):
        raise RuntimeError(r.get("error") or "Phone Link failed")
    return r


APPROVAL_TTL = timedelta(hours=24)
_text_guard = threading.local()


class _texts_allowed:
    """Same lock as google.approved(), for texts: send_text refuses to run outside it."""

    def __init__(self, aid):
        self.aid = aid

    def __enter__(self):
        _text_guard.aid = self.aid

    def __exit__(self, *exc):
        _text_guard.aid = None
        return False


def _perform(k, a, row):
    """The actual change. Only reachable through execute(), inside the approval locks."""
    if k == "calendar_add":
        ev = google.create_event(a["title"], parse_when(a["start"]), parse_when(a["end"]), a["all_day"],
                                 a["location"], a["description"])
        return f"Added to your calendar: {ev['title']}, {ev['start']}"
    if k == "calendar_update":
        ch = dict(a["changes"])
        for t in ("start", "end"):
            if t in ch:
                ch[t] = parse_when(ch[t])
        ev = google.update_event(a["id"], ch)
        return f"Updated: {ev['title']}, now {ev['start']}"
    if k == "calendar_delete":
        google.delete_event(a["id"])
        return row["summary"].replace("Delete event: ", "Deleted from your calendar: ")
    if k == "gmail_draft":
        google.save_draft(a["raw"], a["thread"])
        return row["summary"].replace("Save draft: ", "Draft saved in Gmail: ")
    if k == "gmail_send":
        google.send_mail(a["raw"], a["thread"])
        return row["summary"].replace("Send email: ", "Sent: ")
    if k == "gmail_archive":
        google.modify_mail(a["id"], remove=["INBOX"])
        return row["summary"].replace("Archive: ", "Archived: ")
    if k == "gmail_trash":
        google.trash_mail(a["id"])
        return row["summary"].replace("Move to trash: ", "Moved to trash: ")
    if k == "gmail_mark_read":
        google.modify_mail(a["id"], remove=["UNREAD"])
        return row["summary"].replace("Mark read: ", "Marked read: ")
    if k == "gmail_mark_unread":
        google.modify_mail(a["id"], add=["UNREAD"])
        return row["summary"].replace("Mark unread: ", "Marked unread: ")
    if k == "todo_add":                              # Autopilot found a task or promise; the user approved it
        n = db.add_note("todo", a["text"], due=a.get("due") or None, remind_at=a.get("remind_at") or None)
        return f"Added to-do #{n['id']}: {a['text']}" + (f" (due {a['due']})" if a.get("due") else "")
    if k == "text_send":
        send_text(a["number"], a["name"], a["body"])
        return f"Texted {a['name'] or a['number']}: {a['body'][:80]}"
    raise ValueError("unknown action")


def execute(aid):
    """Runs an action the user just approved (only called from telegram.decide, i.e. an Approve click in the window or
    on Telegram). Returns (ok, text for the conversation)."""
    row = db.action(aid)
    if not row or row["status"] != "waiting":
        return False, "That request was already handled."
    if config.now() - datetime.fromisoformat(row["created"]).replace(tzinfo=config.now().tzinfo) > APPROVAL_TTL:
        db.set_action(aid, "expired")
        return False, f"Not done: \"{row['summary']}\" was prepared over 24 hours ago, so it expired. Ask again if you still want it."
    if not db.claim_action(aid):                      # someone else (the other button) got there first
        return False, "That request was already handled."
    k, a = row["kind"], row["args"]
    try:
        with google.approved(aid), _texts_allowed(aid):
            done = _perform(k, a, row)
    except Exception as e:
        config.log("action failed", k, type(e).__name__, e)
        db.set_action(aid, "failed", str(e)[:300])
        return False, f"Couldn't do it: {row['summary']} ({e})"
    db.set_action(aid, "done", done)
    return True, done


def parse_when(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", ""))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=config.now().tzinfo)


def notes(a):
    action = (a.get("action") or "list").lower()
    text = (a.get("text") or "").strip()
    kind = str(a.get("kind") or "todo").lower()
    kind = "note" if kind.startswith("note") else ("profile" if kind.startswith(("prof", "about", "mem", "fact")) else "todo")
    if action == "add":
        if not text:
            return {"error": "text is required"}
        extra = {}
        if a.get("until") and kind == "profile":
            extra["until"] = str(a["until"])[:10]
        when = parse_when(a.get("when"))
        if when:
            kind = "todo"
            extra["remind_at"] = when.isoformat()
            extra["due"] = when.strftime("%a %b %d, %I:%M %p").replace(" 0", " ")
        item = db.add_note(kind, text, **extra)
        return {"saved": item, "reminder": f"Telegram ping at {item['due']}" if when else None}
    if action in ("done", "complete", "check"):
        target = db.note(int(a["id"])) if str(a.get("id", "")).isdigit() else None
        if not target and text:
            cands = [n for n in db.notes() if text.lower() in n["text"].lower()]
            if len(cands) > 1:
                return {"error": "several items match, pick one id", "matches": cands}
            target = cands[0] if cands else None
        if not target:
            return {"error": "item not found"}
        return {"completed": db.update_note(target["id"], done=1, completed=config.now().strftime("%Y-%m-%d %H:%M"))}
    if action == "delete":
        if not str(a.get("id", "")).isdigit() or not db.note(int(a["id"])):
            return {"error": "id required (the number shown next to the item)"}
        db.delete_note(int(a["id"]))
        return {"deleted": int(a["id"])}
    if action == "search":
        return {"results": [h for h in db.search(text) if h["from"] != "chat"]}
    show = db.notes(kind if a.get("kind") else None)
    return {"open_items": show, "count": len(show)}


def run(name, args):
    try:
        if name == "notes":
            return notes(args)
        if name == "memory_search":
            hits = db.search(args.get("query", ""))
            return {"results": hits} if hits else {"results": [], "note": "nothing found for those words"}
        if name == "web_search":
            try:
                r = web.search(args.get("query", ""))
            except web.Blocked:
                return {"error": "web search is temporarily blocked: DuckDuckGo thinks this PC is a bot and wants a "
                                 "human check. It usually clears within an hour. Tell the user, and answer from your own "
                                 "knowledge only if you're sure, saying it's not from a search."}
            return {"results": r} if r else {"error": "the web search returned nothing (offline or blocked); say so"}
        if name == "read_page":
            return web.read_page(args.get("url", ""))
        if name == "calendar":
            return calendar(args)
        if name == "gmail":
            return gmail(args)
        if name == "text_message":
            return text_message(args)
        if name == "canvas":
            return canvas.action(args)
        if name == "research":
            from . import research
            if (args.get("action") or "start") == "list":
                return {"briefs": research.jobs(10)}
            rid = research.submit(args.get("topic") or "")
            return {"started": rid, "tell_user": "Started in the background (a few minutes). They'll get a message when "
                                                 "it's ready, and can watch it under Research in the window."}
        if name == "people":
            from . import people
            return people.tool(args)
        if name == "my_sources":
            from . import library
            hits = library.search(args.get("query") or "")
            return {"passages": hits} if hits else {"passages": [], "note": "nothing in the user's sources matches",
                                                     **library.status()}
        return {"error": f"unknown tool {name}"}
    except google.NotConnected as e:
        return {"error": str(e)}
    except (ValueError, RuntimeError) as e:
        if name in ("gmail", "calendar") and re.match(r"Google said (429|5\d\d)", str(e)):
            return {"error": f"{name}: {e}", "tell_user": "Google itself had a problem, even after several tries. Say that in one or "
                    "two sentences and that they can ask again in a minute. Don't call this tool again now, and don't list "
                    "emails or events from earlier replies: they're out of date."}
        return {"error": f"{name}: {e}"}
    except Exception as e:
        config.log("tool error", name, type(e).__name__, e)
        return {"error": f"{name} failed: {type(e).__name__}"}


def as_text(result):
    t = json.dumps(result, ensure_ascii=False, default=str)
    return t if len(t) <= 12000 else t[:12000] + "… (CUT SHORT: there is more than this. Tell the user the list isn't complete.)"
