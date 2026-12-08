"""Research desk: background research for papers, from the web (DuckDuckGo).

A job: plan searches -> search -> pick the best sources -> read each one -> pull out findings with EXACT quotes
(checked word for word against the source; unmatched quotes are dropped and the point is marked as a paraphrase) ->
write a brief -> APA 7 references built in code from the page's own metadata (never by the model).
Each brief has versions: follow-up questions and "remove this source" make version 2, 3, ...
Every version is saved as Markdown + PDF in Documents\\Secretary Research and shown at /research/<id>."""
import json
import os
import queue
import re
import subprocess
import threading
import time
import urllib.parse
from datetime import datetime

from . import config, db, library, llm, web

DIR = library.RESEARCH
db.run("CREATE TABLE IF NOT EXISTS research (id INTEGER PRIMARY KEY, topic TEXT NOT NULL, selection TEXT DEFAULT '', "
       "status TEXT NOT NULL, step TEXT DEFAULT '', progress INTEGER DEFAULT 0, created TEXT NOT NULL, versions TEXT DEFAULT '[]', "
       "pending TEXT DEFAULT NULL)")
_q = queue.Queue()
SKIP_SITES = re.compile(r"(pinterest\.|facebook\.com|instagram\.com|tiktok\.com|x\.com|twitter\.com|youtube\.com|amazon\.|"
                        r"ebay\.|quizlet\.com|coursehero\.com|chegg\.com|scribd\.com|studocu\.com)", re.I)


# ---------------------------------------------------------------- records
def _row(rid):
    r = db.q("SELECT * FROM research WHERE id=?", (rid,), one=True)
    if r:
        r["versions"] = json.loads(r["versions"] or "[]")
        r["pending"] = json.loads(r["pending"]) if r["pending"] else None
    return r


def _set(rid, **cols):
    for k in ("versions", "pending"):
        if k in cols and not isinstance(cols[k], str) and cols[k] is not None:
            cols[k] = json.dumps(cols[k], ensure_ascii=False)
    db.run(f"UPDATE research SET {', '.join(k + '=?' for k in cols)} WHERE id=?", [*cols.values(), rid])


def jobs(limit=30):
    out = []
    for r in db.q("SELECT id, topic, status, step, progress, created, versions FROM research ORDER BY id DESC LIMIT ?", (limit,)):
        vs = json.loads(r["versions"] or "[]")
        out.append({"id": r["id"], "title": vs[-1]["title"] if vs else r["topic"][:90], "status": r["status"],
                    "step": r["step"], "progress": r["progress"], "created": r["created"], "versions": len(vs),
                    **live_info(r["id"], r["status"])})
    return out


def submit(topic, selection="", rid=None, followup=None, remove=None):
    """New brief (topic [+ highlighted text]) or, with rid, a new version: followup = a question, remove = source index."""
    topic = (topic or "").strip()
    if rid:
        r = _row(rid)
        if not r:
            raise ValueError("no such brief")
        if r["status"] in ("queued", "running"):
            raise ValueError("that brief is still being worked on")
        _set(rid, status="queued", step="Waiting in line", progress=0,
             pending={"followup": followup, "remove": remove})
    else:
        if not topic and not selection:
            raise ValueError("what should I research?")
        rid = db.run("INSERT INTO research(topic, selection, status, step, created) VALUES(?,?,?,?,?)",
                     (topic or selection[:200], selection or "", "queued", "Waiting in line",
                      config.now().strftime("%Y-%m-%d %H:%M")))
    _q.put(rid)
    return rid


# ---------------------------------------------------------------- the model (background: waits for chats, retries)
def _llm(prompt, as_json=False, max_tokens=1500, level="off"):
    for _ in range(60):
        try:
            r = llm.chat([{"role": "user", "content": prompt}], level=level, max_tokens=max_tokens, json_mode=as_json,
                         temperature=0.2, purpose="research")
            break
        except llm.Preempted:
            time.sleep(2)                          # a chat took Qwen4; carry on when it's done
        except OSError:
            time.sleep(10)                         # Qwen4 restarting or busy loading; try again
    else:
        raise RuntimeError("Qwen4 stayed busy")
    if not as_json:
        return r["content"]
    try:
        return json.loads(r["content"] or "{}")
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", r["content"] or "", re.S)
        return json.loads(m.group(0)) if m else {}


# ---------------------------------------------------------------- APA 7 (web sources), built in code
def _year_date(s):
    m = re.search(r"(\d{4})-(\d{2})(?:-(\d{2}))?", s or "")
    if not m:
        m2 = re.search(r"\b(19|20)\d{2}\b", s or "")
        return (m2.group(0), "") if m2 else ("n.d.", "")
    y, mo, d = m.group(1), int(m.group(2)), m.group(3)
    month = datetime(2000, mo, 1).strftime("%B")
    return y, f"{month} {int(d)}" if d else month


def _apa_author(name):
    name = re.sub(r"\s+", " ", name or "").strip()
    if not name or re.search(r"\b(staff|team|editor|contributors|inc|llc|university|institute|association|organization|"
                             r"foundation|department|news|times|post|press|centre|center)\b", name, re.I) or len(name.split()) > 4:
        return name                                   # a group author stays as written
    if "," in name:
        last, first = [x.strip() for x in name.split(",", 1)]
    else:
        parts = name.split()
        last, first = parts[-1], " ".join(parts[:-1])
    initials = " ".join(p[0].upper() + "." for p in re.split(r"[\s-]+", first) if p and p[0].isalpha())
    return f"{last}, {initials}" if initials else last


def _apa_authors(names):
    a = [_apa_author(n) for n in names if n][:20]
    if not a:
        return ""
    if len(a) == 1:
        return a[0]
    return ", ".join(a[:-1]) + ", & " + a[-1]


def apa(s):
    y, md = _year_date(s.get("date"))
    when = f"({y}{', ' + md if md and y != 'n.d.' else ''})"
    title = (s.get("title") or "Untitled").strip().rstrip(".")
    site = s.get("site") or ""
    authors = _apa_authors(s.get("authors") or [])
    site_part = f" {site}." if site and site.lower() not in authors.lower() else ""
    url = clean_url(s["url"])
    if authors:
        return f"{authors.rstrip('.')}. {when}. *{title}*.{site_part} {url}"
    return f"*{title}*. {when}.{site_part} {url}"


JUNK_PARAMS = re.compile(r"^(utm_\w+|error|code|fbclid|gclid|msclkid|mc_cid|mc_eid|ref|ref_src|cookieSet|via)$", re.I)


def clean_url(u):
    """Drop tracking and cookie-wall leftovers (utm_*, ?error=cookies_not_supported&code=...) from a cited link."""
    p = urllib.parse.urlsplit(u)
    keep = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not JUNK_PARAMS.match(k)]
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, urllib.parse.urlencode(keep), ""))


def in_text(s):
    y, _ = _year_date(s.get("date"))
    a = s.get("authors") or []
    if not a:
        who = (s.get("site") or s.get("title") or "Source").split(" - ")[0]
    else:
        last = lambda n: _apa_author(n).split(",")[0]
        who = last(a[0]) if len(a) == 1 else f"{last(a[0])} & {last(a[1])}" if len(a) == 2 else f"{last(a[0])} et al."
    return f"{who}, {y}"


# ---------------------------------------------------------------- the steps
def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[“”\"'‘’]", "'", s or "")).strip().lower()


def _plan(topic, selection, followup, prev_brief):
    ask = followup or topic
    p = ("You plan web searches for a student's research brief. Give 4 different search queries that will find solid "
         "sources (studies, reports, reputable articles, data), each 3-9 words. Answer as JSON {\"queries\": [...]} only.\n"
         f"Request: {ask}\n" + (f"Passage from their paper: {selection[:1500]}\n" if selection else "")
         + (f"Brief so far (find what it's missing): {prev_brief[:1500]}\n" if prev_brief else ""))
    q = [str(x) for x in (_llm(p, as_json=True, max_tokens=300).get("queries") or []) if str(x).strip()][:4]
    return q or [ask[:120]]


def _pick(topic, cands, n, have):
    listing = "\n".join(f"{i}. {c['title']} | {urllib.parse.urlparse(c['url']).hostname} | {c['snippet'][:200]}"
                        for i, c in enumerate(cands))
    p = (f"Pick the {n} most credible and useful sources for this research request. Prefer research studies, "
         "government/university/organization reports, and reputable journalism; avoid forums, shops, SEO content farms "
         f"and duplicates. Answer as JSON {{\"picks\": [numbers]}} only.\nRequest: {topic}\n"
         + (f"Already used (don't repeat): {', '.join(have)[:600]}\n" if have else "") + f"\nCandidates:\n{listing}")
    picks = []
    for i in _llm(p, as_json=True, max_tokens=200).get("picks") or []:
        try:
            i = int(i)
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(cands) and i not in picks:
            picks.append(i)
    return [cands[i] for i in picks[:n]] or cands[:n]


def _extract(topic, doc):
    p = ("You read a source for a student's research brief. Return JSON only: {\"summary\": \"2 sentences on what this "
         "source is and argues\", \"findings\": [{\"point\": \"one finding in your words\", \"quote\": \"an exact sentence "
         "copied character for character from the text that supports it\"}], \"relevant\": true|false}. 2-5 findings, "
         "only ones relevant to the request. Quotes MUST be copied exactly from the text below.\n"
         f"Request: {topic}\nSource: {doc['title']} ({doc['site']})\n\nTEXT:\n{doc['text']}")
    r = _llm(p, as_json=True, max_tokens=1400)
    norm_text = _norm(doc["text"])
    findings = []
    for f in (r.get("findings") or [])[:6]:
        if not isinstance(f, dict) or not f.get("point"):
            continue
        q = str(f.get("quote") or "").strip().strip('"“”')
        findings.append({"point": str(f["point"]).strip(),
                         "quote": q if q and len(q) > 15 and _norm(q) in norm_text else ""})
    return {"summary": str(r.get("summary") or "").strip(), "findings": findings,
            "relevant": r.get("relevant", True) is not False and bool(findings)}


def _write(topic, selection, sources, followup=None, prev_brief=None):
    blocks = []
    for s in sources:
        blocks.append(f"[{in_text(s)}] {s['title']} ({s['site']})\nSummary: {s['summary']}\n" + "\n".join(
            f"- {f['point']}" + (f' Quote: "{f["quote"]}"' if f["quote"] else " (paraphrase)") for f in s["findings"]))
    p = ("Write a research brief for a student's paper, in Markdown, using ONLY the sources below. Cite in APA style in "
         "the text using exactly the tags in brackets, e.g. (Smith, 2021). Sections:\n## Summary\n(one paragraph)\n"
         "## Key findings\n(bullets, each ending with its citation; quote a few words where useful)\n"
         "## Where sources disagree or are weak\n## Gaps and next steps\n## How this could support the paper\n"
         "Be accurate and concise (350-600 words). Don't invent facts or sources. No title line.\n\n"
         f"Request: {topic}\n" + (f"Passage from their paper: {selection[:1500]}\n" if selection else "")
         + (f"This version answers the follow-up: {followup}\n" if followup else "")
         + "\nSOURCES:\n" + "\n\n".join(blocks))
    brief = _llm(p, max_tokens=2600, level="low")
    title = _llm("Give a short title (max 10 words) for a research brief on this request. Title only, no quotes.\n"
                 f"Request: {topic}", max_tokens=40).strip().strip('"#* ').splitlines()[0][:100]
    return title or topic[:80], brief.strip()


LIVE = {}           # rid -> {"started", "pct", "ceil"}: drives a bar that keeps moving while the model reads a source
_tick_lock = threading.Lock()


def _progress(rid, step, pct, ceil=None):
    """Jump to pct now, then creep toward ceil (the start of the next step) so the bar never looks frozen."""
    with _tick_lock:
        live = LIVE.setdefault(rid, {"started": time.time()})
        live.update(pct=float(pct), ceil=float(ceil if ceil is not None else pct))
    _set(rid, step=step, progress=round(pct, 1))


def _ticker():
    while True:
        time.sleep(1.5)
        with _tick_lock:
            moves = []
            for rid, s in LIVE.items():
                gap = s["ceil"] - s["pct"]
                if gap > 0.3:
                    s["pct"] += max(0.15, gap * 0.045)      # eases in: fast at first, slows near the next step
                    moves.append((rid, round(min(s["pct"], s["ceil"] - 0.2), 1)))
        for rid, p in moves:
            try:
                _set(rid, progress=p)
            except Exception:
                pass


def live_info(rid, status):
    s = LIVE.get(rid)
    return {"elapsed": int(time.time() - s["started"])} if s and status in ("running", "saving") else {}


def _gather(rid, topic, selection, followup, prev, have_urls, n):
    _progress(rid, "Planning searches", 3, 8)
    queries = _plan(topic, selection, followup, prev)
    cands, seen = [], set(have_urls)
    for i, q in enumerate(queries):
        _progress(rid, f"Searching the web: {q}", 8 + i * 4, 12 + i * 4)
        found = []
        for attempt in range(8):                   # DuckDuckGo sometimes blocks bursts: wait it out (up to ~1.5 h)
            time.sleep(2 if i or attempt else 0)
            try:
                found = web.search(q, 10)
            except web.Blocked:
                _progress(rid, "Web search is blocked for now (DuckDuckGo's bot check). Waiting to try again", 8 + i * 4)
                time.sleep(660)
                continue
            if found:
                break
            time.sleep(8)
        for c in found:
            if c["url"] not in seen and not SKIP_SITES.search(c["url"]):
                seen.add(c["url"])
                cands.append(c)
    if not cands:
        raise RuntimeError("the web search found nothing (offline?)")
    _progress(rid, f"Choosing the best of {len(cands)} results", 24, 30)
    picks = _pick(followup or topic, cands[:40], n + 2, [])
    sources, skipped = [], []
    for i, c in enumerate(picks):
        if len(sources) >= n:
            break
        span = 52 / max(1, min(n, len(picks)))         # each source we keep gets an equal slice of 30-82%
        at = 30 + span * len(sources)
        _progress(rid, f"Reading source {len(sources) + 1} of {n}: {c['title'][:60]}", at, at + span)
        doc = web.fetch_doc(c["url"])
        if doc.get("error") or len(doc.get("text") or "") < 600:
            skipped.append({"title": c["title"], "url": c["url"], "why": doc.get("error") or "too little readable text"})
            continue
        doc["title"] = doc.get("title") or c["title"]
        ex = _extract(followup or topic, doc)
        if not ex["relevant"]:
            skipped.append({"title": doc["title"], "url": doc["url"], "why": "not relevant enough"})
            continue
        sources.append({"url": doc["url"], "title": doc["title"], "site": doc["site"], "authors": doc["authors"],
                        "date": doc["date"], "kind": doc["kind"], "read": config.now().strftime("%Y-%m-%d"),
                        "summary": ex["summary"], "findings": ex["findings"]})
    return sources, skipped


def _run(rid):
    r = _row(rid)
    LIVE[rid] = {"started": time.time(), "pct": 1.0, "ceil": 3.0}
    _set(rid, status="running", step="Starting", progress=1)
    pend, vs = r.get("pending") or {}, r["versions"]
    prev = vs[-1] if vs else None
    followup, remove = pend.get("followup"), pend.get("remove")
    changes = []
    if prev and remove is not None:
        sources = [s for i, s in enumerate(prev["sources"]) if i != int(remove)]
        gone = prev["sources"][int(remove)]["title"] if 0 <= int(remove) < len(prev["sources"]) else "a source"
        changes.append(f"Removed: {gone}")
        skipped = prev.get("skipped", [])
    elif prev:
        new, skipped = _gather(rid, r["topic"], r["selection"], followup, prev["brief"], [s["url"] for s in prev["sources"]], 4)
        sources = prev["sources"] + new
        changes += [f"Follow-up: {followup}"] + [f"New source: {s['title']}" for s in new]
    else:
        sources, skipped = _gather(rid, r["topic"], r["selection"], None, None, [], 6)
    if not sources:
        raise RuntimeError("no readable, relevant sources were found. Try wording the topic differently")
    v = len(vs) + 1
    for s in sources:
        s.setdefault("new_in", v)
    _progress(rid, f"Writing the brief from {len(sources)} sources", 83, 95)
    title, brief = _write(r["topic"], r["selection"], sources, followup, prev["brief"] if prev else None)
    if prev:
        title = prev["title"]
    now = config.now()
    ver = {"v": v, "title": title, "created": now.strftime("%Y-%m-%d %H:%M"),
           "created_long": now.strftime("%B %d, %Y, %I:%M %p").replace(" 0", " "), "brief": brief, "sources": sources,
           "skipped": skipped[:12], "changes": changes}
    vs.append(ver)
    _set(rid, versions=vs, pending=None, status="saving")
    _progress(rid, "Saving Markdown and PDF", 96, 99)
    md_path = save_files(rid, ver)
    LIVE.pop(rid, None)
    _set(rid, status="done", step="Done", progress=100)
    return title, ver, md_path


def worker():
    for r in db.q("SELECT id FROM research WHERE status IN ('queued','running','saving')"):     # resume after a restart
        _set(r["id"], status="queued", step="Waiting in line (resumed)")
        _q.put(r["id"])
    threading.Thread(target=_ticker, daemon=True).start()
    while True:
        rid = _q.get()
        try:
            title, ver, md = _run(rid)
            from . import schedule
            schedule.deliver(f"📚 Research brief ready (v{ver['v']}): {title}\n{len(ver['sources'])} sources. "
                             f"Open it in the Secretary window (Research), or the file in Documents\\Secretary Research.")
        except Exception as e:
            LIVE.pop(rid, None)
            config.log("research failed #", rid, type(e).__name__, e)
            _set(rid, status="failed", step=f"Failed: {e}", progress=0, pending=None)


# ---------------------------------------------------------------- files: Markdown + PDF
def _safe(s):
    return re.sub(r'[\\/:*?"<>|\r\n]+', " ", s).strip()[:80]


def markdown(rec, ver):
    lines = [f"# {ver['title']}", "", f"*{ver['created_long']} · research brief · version {ver['v']} · "
             f"{len(ver['sources'])} sources · Secretary (Qwen4)*", "", f"**Request:** {rec['topic']}", ""]
    if rec.get("selection"):
        lines += ["**From your paper:**", "", "> " + rec["selection"].replace("\n", "\n> "), ""]
    if ver.get("changes"):
        lines += [f"**What's new in version {ver['v']}:**"] + [f"- {c}" for c in ver["changes"]] + [""]
    lines += ["> Machine-made notes. Open each source and check the quote before you cite it. Quotes were matched word "
              "for word against the source; points marked *(paraphrase)* had no matching quote.", "", ver["brief"], "",
              "## References (APA 7)", "", "*Built from each page's own metadata. Check capitalization and details before "
              "submitting.*", ""]
    for s in sorted(ver["sources"], key=lambda s: apa(s).lower()):
        lines += [apa(s), "", f"- In text: ({in_text(s)}) · {s['kind']} · read {s['read']}"]
        if s.get("summary"):
            lines.append(f"- {s['summary']}")
        for f in s["findings"]:
            lines.append(f"- {f['point']}" + (f"\n  > “{f['quote']}”" if f["quote"] else " *(paraphrase)*"))
        lines.append("")
    return "\n".join(lines)


def paths(rid, ver):
    base = os.path.join(DIR, f"{ver['created'][:10]} {_safe(ver['title'])} (#{rid}) v{ver['v']}")
    return base + ".md", base + ".pdf"


def save_files(rid, ver):
    rec = _row(rid)
    md, pdf = paths(rid, ver)
    with open(md, "w", encoding="utf-8") as f:
        f.write(markdown(rec, ver))
    try:
        from . import window
        window.print_pdf(f"{config.APP_URL}/research/{rid}?v={ver['v']}&print=1", pdf)
    except Exception as e:
        config.log("research PDF failed:", type(e).__name__, e)
    return md


def get(rid):
    r = _row(rid)
    if r:
        r.update(live_info(rid, r["status"]))
    return r
