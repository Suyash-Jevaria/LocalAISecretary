"""People memory: the people the user meets, what to remember about them, and when to follow up.
Everything stays in the local database. Nothing is ever looked up on the web, and nothing is ever sent: follow-ups and
intros are drafts the user copies. Same-name matches always ask ("Is this the same Priya?").

Ways in: Telegram / chat (the `people` tool), business-card photos (read on this PC), iPhone contact exports (.vcf),
the People page, and Autopilot (which only asks). Out: follow-ups ~1 h after meeting someone, date reminders (1 week +
1 day before, with gift ideas for birthdays), keep-in-touch nudges for starred people, event briefs (morning + 1 h
before), after-event check-ins, a Sunday recap, and Ctrl+Alt+P "who is this?"."""
import hashlib
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta

from . import config, db, prompts

for _sql in (
    """CREATE TABLE IF NOT EXISTS people (id INTEGER PRIMARY KEY, name TEXT NOT NULL, info TEXT DEFAULT '{}',
       tags TEXT DEFAULT '[]', important INTEGER DEFAULT 0, archived INTEGER DEFAULT 0, photo TEXT DEFAULT '',
       created TEXT NOT NULL, updated TEXT NOT NULL, last_contact TEXT DEFAULT NULL, followup_at TEXT DEFAULT NULL,
       followup_state TEXT DEFAULT '', nudge_weeks INTEGER DEFAULT 6, source TEXT DEFAULT '')""",
    """CREATE TABLE IF NOT EXISTS person_facts (id INTEGER PRIMARY KEY, person INTEGER NOT NULL, text TEXT NOT NULL,
       source TEXT DEFAULT '', ts TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS person_facts_p ON person_facts(person)",
    """CREATE TABLE IF NOT EXISTS people_pending (id INTEGER PRIMARY KEY, data TEXT NOT NULL, candidates TEXT NOT NULL,
       source TEXT DEFAULT '', ts TEXT NOT NULL, status TEXT DEFAULT 'open')"""):
    db.run(_sql)

PHOTOS = os.path.join(config.DATA, "people") if hasattr(config, "DATA") else os.path.join(config.ROOT, "data", "people")
LIST_KEYS = ("interests", "dates", "promises")
TEXT_KEYS = ("org", "role", "school", "met_where", "met_when", "family", "phone", "email", "instagram", "linkedin",
             "best_contact", "location")
SOCIAL = re.compile(r"\b(coffee|meetup|meet-up|mixer|networking|party|dinner|lunch|brunch|conference|career|fair|social|"
                    r"mentor\w*|info session|chat|reception|gala|hackathon|summit|panel|workshop|happy hour|drinks)\b", re.I)
STOP = set("the a an and or of at in on for with to my me you we our your meeting call event week weekly daily "
           "session group class lecture study chat coffee lunch dinner new".split())


def _now():
    return config.now().replace(tzinfo=None)


def _ts():
    return _now().strftime("%Y-%m-%d %H:%M")


def _row(r):
    if not r:
        return None
    r = dict(r)
    r["info"] = json.loads(r.get("info") or "{}")
    r["tags"] = json.loads(r.get("tags") or "[]")
    return r


def get(pid):
    return _row(db.q("SELECT * FROM people WHERE id=?", (pid,), one=True))


def facts(pid, limit=200):
    return db.q("SELECT id, text, source, ts FROM person_facts WHERE person=? ORDER BY id DESC LIMIT ?", (pid, limit))


def _is_me(name, email=""):
    """The user themself (identity.py): never saved as a Person and never asked about."""
    try:
        from . import identity
    except ImportError:
        return False
    try:
        return identity.is_me(name) or any(identity.is_me(e) for e in re.findall(r"[\w.+'-]+@[\w.-]+", str(email or "")))
    except Exception as e:
        config.log("people: identity check skipped:", type(e).__name__)
        return False


def _me_hint():
    try:
        from . import identity
        names = sorted(identity.my_names(), key=len, reverse=True)[:3]
    except Exception:
        names = []
    return f" The user is {' / '.join(n.title() for n in names)}: never list them." if names else ""


# ---------------------------------------------------------------- understanding a note (Qwen4)
def extract(text):
    from . import llm
    prompt = prompts.fill("people_note", today=_now().strftime('%a %b %d %Y'),
        who_you_are=_me_hint(),
        note=text[:4000])
    r = llm.json_call(prompt, max_tokens=1200, purpose="people")
    out = []
    for p in (r.get("people") or [])[:12]:
        if isinstance(p, dict) and str(p.get("name") or "").strip():
            p["name"] = re.sub(r"\s+", " ", str(p["name"])).strip()[:80]
            out.append(p)
    return out


def _merge_info(info, ext):
    for k in TEXT_KEYS:
        v = str(ext.get(k) or "").strip()
        if v:
            info[k] = v[:200]
    for k in LIST_KEYS:
        new = [x for x in (ext.get(k) or []) if x]
        if not new:
            continue
        have = info.get(k) or []
        for x in new:
            if x not in have:
                have.append(x)
        info[k] = have[:40]
    return info


def _fact_lines(ext):
    lines = []
    if ext.get("role") or ext.get("org"):
        lines.append(" at ".join(x for x in (ext.get("role"), ext.get("org")) if x))
    if ext.get("school"):
        lines.append("School: " + ext["school"])
    if ext.get("met_where"):
        lines.append("Met at " + ext["met_where"] + (f" ({ext['met_when']})" if ext.get("met_when") else ""))
    if ext.get("interests"):
        lines.append("Into " + ", ".join(map(str, ext["interests"])))
    if ext.get("family"):
        lines.append("Family: " + ext["family"])
    for d in ext.get("dates") or []:
        if isinstance(d, dict) and d.get("date"):
            lines.append(f"{d.get('label') or 'Date'}: {d['date']}")
    for pr in ext.get("promises") or []:
        if isinstance(pr, dict) and pr.get("text"):
            lines.append(("You promised: " if pr.get("by") == "me" else "They promised: ") + pr["text"])
    lines += [str(f) for f in ext.get("facts") or [] if f]
    return [ln[:300] for ln in lines]


def _apply(pid, ext, source):
    p = get(pid)
    info = _merge_info(p["info"], ext)
    tags = p["tags"]
    for t in ext.get("tags") or []:
        t = str(t).strip()[:30]
        if t and t.lower() not in (x.lower() for x in tags):
            tags.append(t)
    db.run("UPDATE people SET info=?, tags=?, updated=? WHERE id=?",
           (json.dumps(info, ensure_ascii=False), json.dumps(tags[:12], ensure_ascii=False), _ts(), pid))
    for ln in _fact_lines(ext):
        db.run("INSERT INTO person_facts(person, text, source, ts) VALUES(?,?,?,?)", (pid, ln, source, _ts()))


def _create(ext, source, followup=True, photo=""):
    pid = db.run("INSERT INTO people(name, created, updated, source, photo) VALUES(?,?,?,?,?)",
                 (ext["name"], _ts(), _ts(), source, photo))
    _apply(pid, ext, source)
    if followup:
        when = _now() + timedelta(hours=1)
        if when.hour >= 22 or when.hour < 8:                  # late: suggest it the next morning instead
            when = (when + timedelta(days=1 if when.hour >= 22 else 0)).replace(hour=10, minute=0)
        db.run("UPDATE people SET followup_at=?, followup_state='scheduled' WHERE id=?", (when.strftime("%Y-%m-%d %H:%M"), pid))
    return pid


# ---------------------------------------------------------------- matching names (same name -> always ask)
def _first(n):
    return (n.split() or [""])[0].lower()


def candidates(name):
    n = name.lower().strip()
    rows = [_row(r) for r in db.q("SELECT * FROM people")]
    out = []
    for r in rows:
        m = r["name"].lower()
        if m == n or (_first(m) == _first(n) and (len(n.split()) == 1 or len(m.split()) == 1
                                                   or m.split()[-1][:1] == n.split()[-1][:1])):
            out.append(r)
    return out[:3]


def short(p):
    i = p["info"]
    bits = [x for x in (i.get("role"), i.get("org") or i.get("school")) if x]
    return p["name"] + (f" ({', '.join(bits)})" if bits else "")


# ---------------------------------------------------------------- adding
def add_text(text, source="chat", photo=""):
    """Understand a note and save the people in it. Returns [{"name", "status": saved|asked, "id"?}]."""
    results = []
    for ext in extract(text):
        if _is_me(ext["name"], ext.get("email")):
            continue
        cands = [c for c in candidates(ext["name"])]
        if cands:
            pend = db.run("INSERT INTO people_pending(data, candidates, source, ts) VALUES(?,?,?,?)",
                          (json.dumps({**ext, "_photo": photo}, ensure_ascii=False), json.dumps([c["id"] for c in cands]),
                           source, _ts()))
            _ask_same(pend, ext, cands, tell=source not in ("vcf",))
            results.append({"name": ext["name"], "status": "asked", "same_as": [short(c) for c in cands]})
        else:
            pid = _create(ext, source, followup=source not in ("vcf",), photo=photo)
            _announce_saved(pid, telegram_too=source in ("photo", "autopilot", "page"))
            results.append({"name": ext["name"], "status": "saved", "id": pid, "remembered": _fact_lines(ext)[:6]})
    return results


def _ask_same(pend, ext, cands, tell=True):
    if not tell:
        return
    btns = [{"label": "Same as " + short(c)[:40], "action": f"ppl:same:{pend}:{c['id']}", "main": i == 0}
            for i, c in enumerate(cands)] + [{"label": "New person", "action": f"ppl:new:{pend}"}]
    _say(f"pend{pend}", f"Is this the same {ext['name']}?", ["New info: " + "; ".join(_fact_lines(ext)[:3])], btns,
         label="PEOPLE · SAME PERSON?")


def _announce_saved(pid, telegram_too=False):
    p = get(pid)
    lines = [ln["text"] for ln in facts(pid, 4)][::-1]
    _say(f"p{pid}", f"Saved {p['name']}", ["; ".join(lines)[:250]] if lines else [],
         [{"label": "Open", "action": f"ppl:open:{pid}", "main": True}, {"label": "Undo", "action": f"ppl:undo:{pid}"}],
         label="PEOPLE · SAVED", telegram=telegram_too)


def add_photo(image_bytes, caption="", source="photo"):
    """A business card / name tag / contact screenshot: read on this PC (Windows OCR), then saved like a note."""
    from . import capture
    os.makedirs(PHOTOS, exist_ok=True)
    name = hashlib.sha1(image_bytes).hexdigest()[:16] + ".jpg"
    with open(os.path.join(PHOTOS, name), "wb") as f:
        f.write(image_bytes)
    text = capture.ocr(image_bytes).strip()
    if not text and not caption:
        return [], "I couldn't read any text in that photo."
    return add_text(f"Text read from a business card / photo:\n{text}\n\nThe user's note: {caption or '(none)'}",
                    source, photo=name), text


def import_vcf(data):
    """iPhone Contacts export (.vcf). Same names go to "possible duplicates" on the People page."""
    cards = re.split(r"(?i)BEGIN:VCARD", data.replace("\r\n ", "").replace("\n ", ""))
    saved = asked = 0
    for c in cards:
        if "END:VCARD" not in c.upper():
            continue
        f = {}
        for ln in c.splitlines():
            if ":" not in ln:
                continue
            k, v = ln.split(":", 1)
            k = k.split(";")[0].split(".")[-1].upper()
            v = v.replace("\\n", " ").replace("\\,", ",").replace("\\;", ";").strip()
            if v and k not in f:
                f[k] = v
            elif v and k in ("TEL", "EMAIL", "URL"):
                f[k] += ", " + v
        name = f.get("FN") or " ".join(x for x in reversed((f.get("N") or "").split(";")[:2]) if x).strip()
        if not name or _is_me(name, f.get("EMAIL")):          # the user's own card ("My Card") is not a contact
            continue
        ext = {"name": name[:80], "org": (f.get("ORG") or "").strip(";"), "role": f.get("TITLE", ""),
               "phone": f.get("TEL", ""), "email": f.get("EMAIL", ""), "facts": [f["NOTE"][:300]] if f.get("NOTE") else [],
               "dates": [{"label": "Birthday", "date": f["BDAY"][:10]}] if f.get("BDAY") else [], "tags": ["Contacts"]}
        if "linkedin" in f.get("URL", "").lower():
            ext["linkedin"] = f["URL"]
        cands = candidates(name)
        if cands:
            db.run("INSERT INTO people_pending(data, candidates, source, ts) VALUES(?,?,?,?)",
                   (json.dumps(ext, ensure_ascii=False), json.dumps([x["id"] for x in cands]), "vcf", _ts()))
            asked += 1
        else:
            _create(ext, "vcf", followup=False)
            saved += 1
    return {"saved": saved, "duplicates": asked}


# ---------------------------------------------------------------- finding
def search(query="", flt="all", tag="", limit=200):
    where, args = [], []
    if flt == "archived":
        where.append("archived=1")
    else:
        where.append("archived=0")
    if flt == "important":
        where.append("important=1")
    if flt == "followup":
        where.append("followup_state IN ('scheduled','asked')")
    rows = [_row(r) for r in db.q("SELECT * FROM people WHERE " + " AND ".join(where) + " ORDER BY updated DESC", args)]
    if tag:
        rows = [r for r in rows if tag.lower() in (t.lower() for t in r["tags"])]
    words = [w for w in re.findall(r"[a-z0-9@.+]+", (query or "").lower()) if w and w not in SEARCH_FILLER]
    if not words:
        return rows[:limit]
    scored, loose = [], []
    for r in rows:
        hay = " ".join([r["name"], json.dumps(r["info"], ensure_ascii=False), " ".join(r["tags"])] +
                       [x["text"] for x in facts(r["id"], 50)]).lower()
        s = sum(3 if w in r["name"].lower() else 1 for w in words if w in hay)
        if all(w in hay for w in words):
            scored.append((s, r))
        elif s and len(words) > 1:
            loose.append((s, r))
    if not scored:                                   # nobody matches every word: best partial matches instead
        scored = loose
    scored.sort(key=lambda x: -x[0])
    return [r for _, r in scored][:limit]


SEARCH_FILLER = set("""who whom whose what which do does did i me my we know knows known at in on from for of the a an any
anyone anybody someone people person persons guys folks is are was were works working work with to and or there have has
that this find show list all tell about""".split())


def lookup(query):
    """For the chat: whole words only ("Sam" is not "same"), and never a half match passed off as the person asked about.
    (The People page keeps search(), which matches while you type.)"""
    words = [w for w in re.findall(r"\w+", (query or "").lower()) if w not in SEARCH_FILLER and w != "s"]
    rows = search("")
    if not words:
        return rows
    hits = []
    for r in rows:
        names = set(re.findall(r"\w+", r["name"].lower()))
        hay = set(re.findall(r"\w+", " ".join([json.dumps(r["info"], ensure_ascii=False), " ".join(r["tags"])] +
                                             [f["text"] for f in facts(r["id"], 50)]).lower())) | names
        if all(w in hay or w.rstrip("s") in hay for w in words):
            hits.append((-sum(w in names for w in words), r))
    return [r for _, r in sorted(hits, key=lambda x: x[0])]


# About the people the user knows: always answered from the People tab.
OWN_PEOPLE_RE = re.compile(
    r"\b(who (all )?(do|did|have) i (know|met|meet)|(any(one|body)|some(one|body)|people|person|who) (that )?i('ve| have)? (know|met|meet)|"
    r"do i know (any|some)\w*|my (people|contacts|connections|network)|people (tab|page|list|memory)|"
    r"(who|what) did i meet|i met (at|in|from|through|last|on))\b", re.I)
ABOUT_RE = re.compile(r"\b(?:who(?: is|['\u2019]?s| was)|(?:know|remember|tell me|remind me|info|notes?) (?:about|on|who))\s+"
                      r"([A-Z][\w'\u2019-]*(?: [A-Z][\w'\u2019-]*){0,2})")
MET_NOTE_RE = re.compile(r"\b(i|we) (just )?met [A-Z]|\bnice meeting\b")      # telling, not asking: the people tool saves it
NAME_WORDS = set("will may mark grace hope art bill faith joy summer april june august rose dean chase grant drew".split())


def mentioned(text):
    """Saved people named in a message: the full name, or the first name with a capital (not words like "Will" or "May")."""
    out = []
    for r in search(""):
        first = (r["name"].split() or [""])[0]
        if len(r["name"]) > 2 and re.search(r"(?<!\w)" + re.escape(r["name"]) + r"(?!\w)", text, re.I) or (
                len(first) > 1 and first.lower() not in NAME_WORDS and
                re.search(r"(?<!\w)" + re.escape(first[:1].upper() + first[1:]) + r"(?!\w)", text)):
            out.append(r)
    return out


def for_chat(text):
    """What the People tab says about the people in this message, as a note for Qwen4 ("" = not about people).
    Looked up by code, so no extra Qwen4 step and no guessing from old chats."""
    text = text or ""
    named, asked = mentioned(text), ABOUT_RE.search(text)
    own = bool(OWN_PEOPLE_RE.search(text)) and not MET_NOTE_RE.search(text)
    if not named and not own and not asked:
        return ""
    rule = ("The People tab is the only list of people the user knows. Don't name or describe someone they know from earlier "
            "messages, memories, notes or contacts instead.")
    if named:
        data = [for_tool(p) for p in named[:5]]
        more = " For a wider question (who they know somewhere), call people find." if own else ""
        return f"(From the user's People tab: {json.dumps(data, ensure_ascii=False)}. {rule}{more})"
    if own:
        names = [p["name"] for p in search("")]
        if not names:
            return f"(The user's People tab is empty: nobody is saved yet. {rule} Say so.)"
        return (f"(The user's People tab has {len(names)} people: {', '.join(names[:60])}. {rule} "
                "Call people find for details, with only the key word as the query, e.g. the company or place.)")
    return (f"(Nobody called {asked.group(1)} is saved in the user's People tab. If this is someone they know personally, say "
            f"they aren't in People yet and offer to save them. {rule} If it's a public figure, just answer.)")


def all_tags():
    seen = {}
    for r in db.q("SELECT tags FROM people WHERE archived=0"):
        for t in json.loads(r["tags"] or "[]"):
            seen[t] = seen.get(t, 0) + 1
    return [t for t, _ in sorted(seen.items(), key=lambda x: -x[1])][:30]


def brief(p, n=4):
    """A few lines to bring up: open promises first, then the newest facts."""
    out = [("You promised: " if pr.get("by") == "me" else "They promised: ") + pr["text"]
           for pr in p["info"].get("promises") or [] if isinstance(pr, dict) and not pr.get("done")]
    out += [f["text"] for f in facts(p["id"], 10) if not f["text"].startswith(("You promised", "They promised"))]
    return out[:n]


def for_tool(p):
    return {"id": p["id"], "name": p["name"], **{k: v for k, v in p["info"].items() if v}, "tags": p["tags"],
            "important": bool(p["important"]), "notes": [f["text"] for f in facts(p["id"], 12)],
            "last_contact": p["last_contact"]}


def tool(args):
    """The chat's `people` tool."""
    a = args.get("action") or "find"
    if a == "add":
        r = add_text(args.get("text") or "", source=args.get("_source") or "chat")
        if not r:
            return {"error": "no people found in that text"}
        return {"results": r, "tell_user": "Say what you saved in one or two lines. For 'asked' ones, a card asks if it's "
                                           "the same person (buttons in the app / Telegram). Follow-up suggestion comes in about an hour."}
    if a in ("find", "who_do_i_know"):
        hits = lookup(args.get("query") or "")
        if not hits:
            return {"people": [], "note": "nobody in the People tab matches. Say so; don't use names from anywhere else."}
        out = {"people": [for_tool(p) for p in hits[:8]], "total": len(hits)}
        if len(hits) > 8:
            out["also_matching"] = [p["name"] for p in hits[8:60]]
        return out
    if a == "intro":
        ps = [lookup(n)[:1] if n else [] for n in (args.get("a") or "", args.get("b") or "")]
        if not all(ps):
            return {"error": "couldn't find both people; ask who they mean"}
        return {"a": for_tool(ps[0][0]), "b": for_tool(ps[1][0]),
                "tell_user": "Write a short warm intro message the user can copy (they send it themselves). "
                             "Mention why the two should talk, using the facts."}
    if a == "note":
        hits = lookup(args["query"]) if args.get("query") else []
        if not hits:
            return {"error": "nobody saved matches"}
        db.run("INSERT INTO person_facts(person, text, source, ts) VALUES(?,?,?,?)",
               (hits[0]["id"], (args.get("text") or "")[:300], "chat", _ts()))
        db.run("UPDATE people SET updated=?, last_contact=? WHERE id=?", (_ts(), _ts(), hits[0]["id"]))
        return {"saved_to": hits[0]["name"]}
    return {"error": "unknown action"}


# ---------------------------------------------------------------- buttons (app, popups, Telegram)
def act(action, where="app"):
    m = re.fullmatch(r"ppl:(\w+):?(\d+)?:?(\d+)?", action or "")
    if not m:
        return False, "Unknown button."
    verb, a, b = m.group(1), int(m.group(2) or 0), int(m.group(3) or 0)
    from . import notify
    if verb in ("spot", "nospot"):
        pend = db.q("SELECT * FROM people_pending WHERE id=? AND status='spot'", (a,), one=True)
        if not pend:
            return False, "Already handled."
        db.run("UPDATE people_pending SET status='done' WHERE id=?", (a,))
        notify.close_popup(f"spot{a}")
        if verb == "nospot":
            return True, "Okay, not saved."
        r = add_text(json.loads(pend["data"])["text"], "autopilot")
        return True, ("Saved " + ", ".join(x["name"] for x in r)) if r else "Couldn't find a name in it."
    if verb in ("same", "new"):
        pend = db.q("SELECT * FROM people_pending WHERE id=?", (a,), one=True)
        if not pend or pend["status"] != "open":
            return False, "Already handled."
        ext = json.loads(pend["data"])
        if verb == "same":
            _apply(b, ext, pend["source"])
            text = f"Added to {get(b)['name']}."
        else:
            pid = _create(ext, pend["source"], followup=pend["source"] != "vcf", photo=ext.get("_photo") or "")
            text = f"Saved {ext['name']} as a new person."
        db.run("UPDATE people_pending SET status='done' WHERE id=?", (a,))
        notify.close_popup(f"pend{a}")
        return True, text
    if verb in ("chat", "people"):                  # open the app on Chat / People
        from . import inbox, window
        inbox.OPEN_REQ.update(t=time.time(), page=verb)
        window.open_app(config.APP_URL + "/#" + verb)
        return True, ""
    p = get(a)
    if not p:
        return False, "That person was deleted."
    if verb == "open":
        from . import inbox
        inbox.OPEN_REQ.update(t=time.time(), page="people")
        db.kv_set("people_open", a)
        from . import window
        window.open_app(config.APP_URL + "/#people")
        return True, ""
    if verb == "undo":
        delete(a)
        notify.close_popup(f"p{a}")
        return True, f"Removed {p['name']}."
    if verb == "copy":
        from . import hotkeys
        hotkeys._set_clip(db.kv_get(f"pdraft_{a}", "") or "")
        return True, "Draft copied. Paste it where you message them."
    if verb == "done":
        db.run("UPDATE people SET followup_state='done', last_contact=? WHERE id=?", (_ts(), a))
        notify.close_popup(f"fu{a}")
        return True, "Nice. Marked as followed up."
    if verb == "later":
        t = (_now() + timedelta(days=1)).replace(hour=10, minute=0)
        db.run("UPDATE people SET followup_at=?, followup_state='scheduled' WHERE id=?", (t.strftime("%Y-%m-%d %H:%M"), a))
        notify.close_popup(f"fu{a}")
        return True, "I'll remind you tomorrow morning."
    if verb == "touch":
        db.run("UPDATE people SET last_contact=? WHERE id=?", (_ts(), a))
        notify.close_popup(f"kt{a}")
        return True, "Got it."
    if verb == "draft":
        db.run("UPDATE people SET followup_at=?, followup_state='scheduled' WHERE id=?", (_ts(), a))
        notify.close_popup(f"kt{a}")
        return True, "Writing a draft…"
    return False, "Unknown button."


def spot(it, item):
    """Autopilot saw someone new on screen: ask before saving anything."""
    name = str(it.get("title") or it.get("with") or "").strip()[:80]
    if not name or _is_me(name, it.get("email") or it.get("with")) \
            or candidates(name) and any(c["name"].lower() == name.lower() for c in candidates(name)):
        return
    text = (f"{name}. Seen in {item.get('app', '').replace('.exe', '')}: {it.get('quote') or ''}\n"
            + item.get("snippet", "")[-1500:])
    pend = db.run("INSERT INTO people_pending(data, candidates, source, ts, status) VALUES(?,?,?,?,'spot')",
                  (json.dumps({"name": name, "text": text}, ensure_ascii=False), "[]", "autopilot", _ts()))
    _say(f"spot{pend}", f"Save {name} to People?", [f"“{(it.get('quote') or '')[:140]}”"],
         [{"label": "Save", "action": f"ppl:spot:{pend}", "main": True}, {"label": "Not now", "action": f"ppl:nospot:{pend}"}],
         label="PEOPLE · AUTOPILOT")


def update(pid, changes):
    p = get(pid)
    if not p:
        return False
    if "name" in changes and str(changes["name"]).strip():
        db.run("UPDATE people SET name=? WHERE id=?", (str(changes["name"]).strip()[:80], pid))
    for k in ("important", "archived"):
        if k in changes:
            db.run(f"UPDATE people SET {k}=? WHERE id=?", (1 if changes[k] else 0, pid))
    if "nudge_weeks" in changes:
        db.run("UPDATE people SET nudge_weeks=? WHERE id=?", (max(1, min(52, int(changes["nudge_weeks"] or 6))), pid))
    if "info" in changes and isinstance(changes["info"], dict):
        info = p["info"]
        for k in TEXT_KEYS:
            if k in changes["info"]:
                info[k] = str(changes["info"][k] or "").strip()[:200]
        if "interests" in changes["info"]:
            info["interests"] = [x.strip() for x in str(changes["info"]["interests"]).split(",") if x.strip()]
        db.run("UPDATE people SET info=? WHERE id=?", (json.dumps(info, ensure_ascii=False), pid))
    if "tags" in changes:
        tags = [t.strip()[:30] for t in str(changes["tags"]).split(",") if t.strip()]
        db.run("UPDATE people SET tags=? WHERE id=?", (json.dumps(tags[:12], ensure_ascii=False), pid))
    if changes.get("note"):
        db.run("INSERT INTO person_facts(person, text, source, ts) VALUES(?,?,?,?)", (pid, str(changes["note"])[:300], "page", _ts()))
    if changes.get("delete_fact"):
        db.run("DELETE FROM person_facts WHERE id=? AND person=?", (int(changes["delete_fact"]), pid))
    db.run("UPDATE people SET updated=? WHERE id=?", (_ts(), pid))
    return True


def delete(pid):
    p = get(pid)
    if p and p.get("photo"):
        try:
            os.remove(os.path.join(PHOTOS, p["photo"]))
        except OSError:
            pass
    db.run("DELETE FROM person_facts WHERE person=?", (pid,))
    db.run("DELETE FROM people WHERE id=?", (pid,))


def pending():
    out = []
    for r in db.q("SELECT * FROM people_pending WHERE status='open' ORDER BY id"):
        ext = json.loads(r["data"])
        cands = [c for c in (get(i) for i in json.loads(r["candidates"])) if c]
        out.append({"id": r["id"], "name": ext["name"], "new": _fact_lines(ext)[:3], "source": r["source"],
                    "buttons": [{"label": "Same as " + short(c)[:40], "action": f"ppl:same:{r['id']}:{c['id']}"} for c in cands]
                    + [{"label": "New person", "action": f"ppl:new:{r['id']}"}]})
    return out


def needs():
    """What the People side needs from the user (for Today / the badge)."""
    out = [{"kind": "person_same", "title": f"Is this the same {x['name']}?", "text": "; ".join(x["new"]),
            "buttons": x["buttons"]} for x in pending()]
    for r in db.q("SELECT id FROM people WHERE followup_state='asked' AND archived=0"):
        p = get(r["id"])
        out.append({"kind": "person_followup", "title": f"Follow up with {p['name']}", "text": db.kv_get(f"pdraft_{p['id']}", ""),
                    "buttons": [{"label": "Copy draft", "action": f"ppl:copy:{p['id']}", "main": True},
                                {"label": "Done", "action": f"ppl:done:{p['id']}"},
                                {"label": "Tomorrow", "action": f"ppl:later:{p['id']}"}]})
    return out


# ---------------------------------------------------------------- telling the user (popup + Telegram)
def _say(key, title, lines, buttons, label="PEOPLE", telegram=True):
    from . import notify
    notify.popup(key, title, lines, buttons, color="purple", label=label)
    if telegram:
        from . import telegram as tg
        if tg.configured():
            tg.send("👤 " + title + ("\n" + "\n".join(lines) if lines else ""),
                    buttons=[(b["label"][:30], "ibx:" + b["action"]) for b in buttons
                             if not b["action"].startswith(("ppl:copy", "ppl:open"))][:4] or None)


def _qwen_text(prompt, key, max_tokens=200):
    from . import llm
    try:
        return str(llm.json_call(prompt, max_tokens=max_tokens, purpose="people").get(key) or "").strip()
    except Exception as e:
        config.log("people: qwen skipped:", type(e).__name__)
        return ""


def _draft_followup(p):
    i = p["info"]
    how = i.get("best_contact") or ("text" if i.get("phone") else "email" if i.get("email") else "message")
    d = _qwen_text(prompts.fill("people_followup", how=how,
        name=p['name'],
        facts=json.dumps(for_tool(p), ensure_ascii=False)[:1500]), "draft")
    return d or f"Hey {p['name'].split()[0]}, great meeting you! Would love to stay in touch."


# ---------------------------------------------------------------- calendar (read-only) with who's coming
_ev = {"t": 0.0, "items": []}


def _events_today():
    """Today's timed events with attendee names/emails (read-only), refreshed every 10 minutes."""
    from . import google
    if time.time() - _ev["t"] < 600:
        return _ev["items"]
    if not google.status()["connected"]:
        return []
    day0 = config.now().replace(hour=0, minute=0, second=0, microsecond=0)
    items = []
    for cal in google.calendars():
        try:
            import urllib.parse
            r = google.api("GET", f"{google.CAL}/calendars/{urllib.parse.quote(cal['id'])}/events",
                           {"timeMin": day0.isoformat(), "timeMax": (day0 + timedelta(days=1)).isoformat(),
                            "singleEvents": "true", "orderBy": "startTime", "maxResults": 50})
        except Exception:
            continue
        for e in r.get("items", []):
            s = (e.get("start") or {}).get("dateTime")
            if not s or e.get("status") == "cancelled":
                continue
            items.append({"id": e["id"], "title": e.get("summary") or "", "start": google._local(s).replace(tzinfo=None),
                          "end": google._local((e.get("end") or {}).get("dateTime") or s).replace(tzinfo=None),
                          "who": [(a.get("displayName") or "", (a.get("email") or "").lower())
                                  for a in e.get("attendees") or [] if not a.get("self")],
                          "where": e.get("location") or "", "desc": (e.get("description") or "")[:3000],
                          "link": e.get("hangoutLink") or next((p.get("uri") for p in (e.get("conferenceData") or {})
                                                                .get("entryPoints", []) if p.get("entryPointType") == "video"), "")})
    seen, out = set(), []
    for x in sorted(items, key=lambda x: x["start"]):
        if (x["start"], x["title"]) not in seen:
            seen.add((x["start"], x["title"]))
            out.append(x)
    _ev.update(t=time.time(), items=out)
    return out


def _who_at(ev):
    """(coming, likely): people from the invite, and guesses from tags / where they were met."""
    rows = [_row(r) for r in db.q("SELECT * FROM people WHERE archived=0")]
    coming, likely = [], []
    for p in rows:
        mail = (p["info"].get("email") or "").lower()
        if any((em and mail and em in mail) or (nm and nm.lower() == p["name"].lower()) for nm, em in ev["who"]):
            coming.append(p)
    words = {w for w in re.findall(r"[a-z]+", ev["title"].lower()) if len(w) > 3 and w not in STOP}
    if words:
        for p in rows:
            if p in coming:
                continue
            hay = set(re.findall(r"[a-z]+", " ".join(p["tags"] + [p["info"].get("met_where") or "",
                                                                     p["info"].get("org") or ""]).lower()))
            if len(words & hay) >= 1:
                likely.append(p)
    return coming[:6], likely[:4]


def _brief_event(ev, when):
    coming, likely = _who_at(ev)
    if not coming and not likely:
        return
    lines = []
    for p in coming:
        lines.append(short(p) + ": " + "; ".join(brief(p, 2)))
    for p in likely:
        lines.append(short(p) + " (guess): " + "; ".join(brief(p, 2)))
    _say(f"brief{ev['id']}{when}", f"{'Today' if when == 'am' else 'In 1 hour'}: {ev['title']} at "
         + ev["start"].strftime("%I:%M %p").lstrip("0"), lines, [], label="PEOPLE · EVENT BRIEF")


# ---------------------------------------------------------------- the background worker
def _once(key):
    if db.kv_get(key):
        return False
    db.kv_set(key, _ts())
    return True


def _ping(fn, title, kind, when):
    """pings.claim / pings.should_ping; if the ping center is missing or fails, ping as before."""
    try:
        from . import pings
        return bool(getattr(pings, fn)(title, kind, when))
    except Exception as e:
        config.log("people: ping center skipped:", type(e).__name__)
        return True


def tick():
    now = _now()
    today = now.strftime("%Y-%m-%d")
    # 1) follow-ups that are due
    for r in db.q("SELECT id FROM people WHERE followup_state='scheduled' AND followup_at<=? AND archived=0",
                  (now.strftime("%Y-%m-%d %H:%M"),)):
        p = get(r["id"])
        d = _draft_followup(p)
        db.kv_set(f"pdraft_{p['id']}", d)
        db.run("UPDATE people SET followup_state='asked' WHERE id=?", (p["id"],))
        _say(f"fu{p['id']}", f"Follow up with {p['name']}?", [d],
             [{"label": "Copy draft", "action": f"ppl:copy:{p['id']}", "main": True},
              {"label": "Done", "action": f"ppl:done:{p['id']}"}, {"label": "Tomorrow", "action": f"ppl:later:{p['id']}"}],
             label="PEOPLE · FOLLOW UP")
    # 2) birthdays and other dates: 1 week and 1 day before (gift ideas for birthdays)
    for r in db.q("SELECT id FROM people WHERE archived=0 AND info LIKE '%\"dates\"%'"):
        p = get(r["id"])
        for d in p["info"].get("dates") or []:
            if not isinstance(d, dict) or not re.search(r"\d{2}-\d{2}$", str(d.get("date") or "")):
                continue
            mm, dd = map(int, d["date"][-5:].split("-"))
            try:
                occ = datetime(now.year, mm, dd)
                if occ.date() < now.date():
                    occ = datetime(now.year + 1, mm, dd)
            except ValueError:
                continue
            left = (occ.date() - now.date()).days
            if left in (7, 1) and _once(f"pdate_{p['id']}_{d.get('label')}_{occ:%Y%m%d}_{left}"):
                label = d.get("label") or "Date"
                lines = [f"{label}: {occ:%a %b} {occ.day} ({'in a week' if left == 7 else 'tomorrow'})"]
                if "birth" in label.lower():
                    ideas = _qwen_text(prompts.fill("people_gift", name=p['name'],
        facts=json.dumps(for_tool(p), ensure_ascii=False)[:1200]), "ideas")
                    if ideas:
                        lines.append("Ideas: " + ideas)
                _say(f"date{p['id']}", f"{p['name']}'s {label.lower()}", lines,
                     [{"label": "Open", "action": f"ppl:open:{p['id']}", "main": True}], label="PEOPLE · DATE")
    # 3) keep in touch (starred people only)
    for r in db.q("SELECT id, nudge_weeks, COALESCE(last_contact, created) lc FROM people WHERE important=1 AND archived=0"):
        if r["lc"] and r["lc"] < (now - timedelta(weeks=r["nudge_weeks"] or 6)).strftime("%Y-%m-%d %H:%M") \
                and _once(f"pnudge_{r['id']}_{r['lc']}"):
            p = get(r["id"])
            _say(f"kt{p['id']}", f"Catch up with {p['name']}?", [f"It's been {r['nudge_weeks']}+ weeks."] + brief(p, 2),
                 [{"label": "Draft a message", "action": f"ppl:draft:{p['id']}", "main": True},
                  {"label": "Talked recently", "action": f"ppl:touch:{p['id']}"}], label="PEOPLE · KEEP IN TOUCH")
    # 4) event briefs (morning + 1 h before) and after-event check-ins
    try:
        evs = _events_today()
    except Exception as e:
        config.log("people: events read failed:", type(e).__name__)
        evs = []
    # One event = one reminder: the ping center (pings.py) decides; meetings.py's card already says who's coming.
    for ev in evs:
        if now.hour >= 7 and ev["start"] > now and _once(f"pbrief_am_{ev['id']}_{today}") \
                and _ping("claim", ev["title"], "brief_am", ev["start"]):
            _brief_event(ev, "am")
        if timedelta(minutes=0) < ev["start"] - now <= timedelta(minutes=65) and _once(f"pbrief_1h_{ev['id']}_{today}") \
                and _ping("should_ping", ev["title"], "brief_1h", ev["start"]):
            _brief_event(ev, "1h")
        ended = now - ev["end"]
        if timedelta(minutes=10) <= ended <= timedelta(minutes=90) and (SOCIAL.search(ev["title"]) or len(ev["who"]) >= 2) \
                and _once(f"pcheck_{ev['id']}_{today}") and _ping("claim", ev["title"], "after", ev["start"]):
            _say(f"chk{ev['id']}", f"How did {ev['title']} go?",
                 ["Meet anyone? Tell me who and what you talked about (reply here or in Chat), and I'll remember them."],
                 [{"label": "Tell me in Chat", "action": "ppl:chat:0", "main": True}], label="PEOPLE · CHECK-IN")
    # 5) Sunday recap (after 6 PM)
    if now.weekday() == 6 and now.hour >= 18 and _once(f"precap_{today}"):
        week = (now - timedelta(days=7)).strftime("%Y-%m-%d %H:%M")
        new = db.q("SELECT name FROM people WHERE created>=? AND source!='vcf'", (week,))
        open_fu = db.q("SELECT name FROM people WHERE followup_state='asked' AND archived=0")
        if new or open_fu:
            _say("recap", f"Your week in people: {len(new)} new", [
                ("Met: " + ", ".join(x["name"] for x in new[:8])) if new else "",
                ("Follow-ups still open: " + ", ".join(x["name"] for x in open_fu[:8])) if open_fu else "All follow-ups done."],
                [{"label": "Open People", "action": "ppl:people:0", "main": True}], label="PEOPLE · WEEKLY RECAP")


def worker():
    time.sleep(30)
    while True:
        try:
            tick()
        except Exception as e:
            config.log("people: worker error:", type(e).__name__, e)
        time.sleep(60)


def who_is(name):
    """Ctrl+Alt+P on a highlighted name."""
    name = (name or "").strip()[:80]
    hits = lookup(name) if name else []
    if not hits:
        _say("whois", f"I don't know “{name or 'that'}” yet", ["Tell me about them in Chat or on Telegram, or add them on the People page."],
             [{"label": "Open People", "action": "ppl:people:0", "main": True}], label="PEOPLE · WHO IS THIS?", telegram=False)
        return
    p = hits[0]
    _say("whois", short(p), brief(p, 3) or ["No notes yet."],
         [{"label": "Open", "action": f"ppl:open:{p['id']}", "main": True}], label="PEOPLE · WHO IS THIS?", telegram=False)
