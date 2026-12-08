"""Server-made pages: the research list, a research brief (a white paper on black), and quick-answer popups."""
import html
import json
import re

from . import research

E = lambda s: html.escape(str(s or ""), quote=True)
_js = lambda v: json.dumps(v).replace("</", "<\\/")      # safe inside <script>

BASE_CSS = """
:root{--ink:#f2f2f2;--mid:#9a9a9a;--dim:#5a5a5a;--line:#2a2a2a;--mono:"Cascadia Code",Consolas,monospace;
 --sans:"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif}
*{box-sizing:border-box}body{margin:0;background:#000;color:var(--ink);font:15px/1.6 var(--sans)}
a{color:var(--ink)}button,select{font:11px var(--mono);letter-spacing:.14em;text-transform:uppercase;color:var(--ink);
 background:#000;border:1px solid #3a3a3a;padding:6px 10px;cursor:pointer}button:hover,select:hover{border-color:var(--ink)}
.bar{position:sticky;top:0;z-index:3;display:flex;gap:8px;align-items:center;padding:12px 20px;background:#000;border-bottom:1px solid var(--line)}
.logo{font:600 13px var(--mono);letter-spacing:.45em;margin-right:14px}.sp{flex:1}
.k{font:10px var(--mono);letter-spacing:.26em;color:var(--mid);text-transform:uppercase}
"""

BASE_CSS += """
.prog{margin:14px 0 4px}.prog .ph{display:flex;justify-content:space-between;align-items:baseline;font:11px var(--mono);
 letter-spacing:.14em;color:var(--mid)}.prog .pct{font:600 22px var(--mono);letter-spacing:.04em;color:var(--ink)}
.prog .pt{position:relative;height:10px;margin:8px 0 8px;border:1px solid #3a3a3a;padding:2px;overflow:hidden}
.prog .pf{height:100%;width:0;transition:width 1.4s linear;background:repeating-linear-gradient(90deg,var(--ink) 0 6px,transparent 6px 8px)}
.prog .pt::after{content:"";position:absolute;top:0;bottom:0;width:60px;left:-60px;
 background:linear-gradient(90deg,transparent,rgba(255,255,255,.35),transparent);animation:sweep 2.2s linear infinite}
.prog.idle .pt::after{display:none}@keyframes sweep{to{left:100%}}
.prog .ps{font:11px var(--mono);letter-spacing:.08em;color:var(--mid);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
"""

PROG_JS = """
const fmt = s => { s = Math.max(0, Math.round(s)); return s >= 60 ? Math.floor(s/60) + ":" + String(s%60).padStart(2,"0") : s + "s"; };
function progHTML() { return '<div class="ph"><span class="pct">0%</span><span class="pe"></span></div><div class="pt"><div class="pf"></div></div><div class="ps"></div>'; }
function progSet(el, r) {           // r = {status, step, progress, elapsed}
  if (!el.firstChild) el.innerHTML = progHTML();
  const p = Math.max(0, Math.min(100, +r.progress || 0)), busy = ["queued","running","saving"].includes(r.status);
  el.classList.toggle("idle", !busy || r.status === "queued");
  el.querySelector(".pct").textContent = Math.floor(p) + "%";
  el.querySelector(".pf").style.width = p + "%";
  el.querySelector(".ps").textContent = r.step || "";
  let e = "";
  if (r.status === "queued") e = "waiting in line";
  else if (r.elapsed !== undefined) { e = fmt(r.elapsed) + " elapsed";
    if (p >= 8 && p < 99) e += " · about " + fmt(r.elapsed * (100 - p) / p) + " left"; }
  el.querySelector(".pe").textContent = e;
}
"""

DOC_CSS = BASE_CSS + """
.page{max-width:8.5in;margin:26px auto;background:#fff;color:#111;padding:.85in .9in;font:16px/1.6 Georgia,"Times New Roman",serif}
.page a{color:#111}.page h1{font-size:25px;line-height:1.25;margin:0 0 6px}
.page h2{font-size:18px;margin:26px 0 8px;border-bottom:1px solid #ddd;padding-bottom:3px}
.meta{color:#666;font-size:14px;font-style:italic}.page blockquote{margin:6px 0;padding:2px 14px;border-left:3px solid #ccc;color:#333}
.note{font:13px var(--sans);border:1px solid #ddd;padding:8px 12px;margin:14px 0;color:#444}
.new{border:1px solid #111;padding:8px 14px;font:14px var(--sans)}
.ref{margin:0 0 4px;padding-left:.5in;text-indent:-.5in}.src{margin-bottom:22px}
.sub{font:13px var(--sans);color:#666;margin:2px 0 6px .5in}.src ul{margin:4px 0 0 .5in}
.rm{font:10px var(--mono);margin:6px 0 0 .5in;color:#111;background:#fff;border-color:#bbb}
.ask{max-width:8.5in;margin:0 auto 40px;border:1px solid #3a3a3a;padding:16px 20px}
.ask textarea{width:100%;min-height:70px;background:#000;color:var(--ink);border:1px solid #3a3a3a;padding:10px;font:14px var(--sans);outline:none}
.ask textarea:focus{border-color:var(--ink)}.ask .row{display:flex;gap:8px;margin-top:10px;align-items:center;flex-wrap:wrap}
.go{background:var(--ink)!important;color:#000!important;font-weight:600}
.wait{max-width:620px;margin:80px auto;border:1px solid #3a3a3a;padding:28px 32px}
.busy{max-width:8.5in;margin:22px auto 0;border:1px solid #3a3a3a;padding:14px 20px}
.track{height:2px;background:#222;margin:18px 0 10px}.track div{height:100%;background:var(--ink);transition:width .8s}
.print .bar,.print .ask,.print .rm{display:none}.print{background:#fff}.print .page{margin:0;max-width:none;padding:0}
@page{size:letter;margin:.8in}@media print{.bar,.ask,.rm{display:none}body{background:#fff}.page{margin:0;padding:0;max-width:none}}
"""


def _inline(s):
    s = E(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    return re.sub(r"(https?://[^\s<)]+)", r'<a href="\1" target="_blank" rel="noopener">\1</a>', s)


def md_html(text):
    out, in_list = [], False
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        bullet = line.lstrip().startswith(("- ", "* "))
        if in_list and not bullet:
            out.append("</ul>")
            in_list = False
        if line.startswith("### "):
            out.append(f"<h3>{_inline(line[4:])}</h3>")
        elif line.startswith("## ") or line.startswith("# "):
            out.append(f"<h2>{_inline(line.lstrip('#').strip())}</h2>")
        elif bullet:
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(line.lstrip()[2:])}</li>")
        elif line.startswith("> "):
            out.append(f"<blockquote>{_inline(line[2:])}</blockquote>")
        elif line.strip():
            out.append(f"<p>{_inline(line)}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


MODES = [("sources", "Sources and evidence", "Find sources and evidence for"),
         ("evidence", "Evidence for a claim", "Find evidence that supports or tests this claim:"),
         ("counter", "Counter-arguments", "Find counter-arguments and evidence against"),
         ("stats", "Statistics and data", "Find statistics and data about"),
         ("overview", "Background overview", "Give a background overview of")]

FORM_CSS = """textarea{width:100%;min-height:70px;background:#000;color:var(--ink);border:1px solid #3a3a3a;padding:10px;
font:14px var(--sans);outline:none}textarea:focus{border-color:var(--ink)}.go{background:var(--ink);color:#000;font-weight:600}
.modes{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}.modes label{font:11px var(--mono);letter-spacing:.1em;border:1px solid #3a3a3a;
padding:6px 10px;cursor:pointer;color:var(--mid)}.modes input{display:none}.modes label:has(input:checked){border-color:var(--ink);color:var(--ink)}
.sel{color:var(--mid);font-size:13px;border-left:1px solid #3a3a3a;padding-left:10px;max-height:110px;overflow:auto;margin:6px 0 14px;white-space:pre-wrap}"""

_MODES_HTML = "".join(f'<label><input type="radio" name="mode" value="{k}"{" checked" if i == 0 else ""}>{E(l)}</label>'
                      for i, (k, l, _) in enumerate(MODES))
_MODES_JS = "const MODES = " + str({k: p for k, _, p in MODES}).replace("'", '"') + ";\n" + """
function topicFor(text, selection) {       // the request the research desk gets, from the mode + what was typed
  const m = document.querySelector('input[name=mode]:checked').value, lead = MODES[m];
  if (selection) return lead + (lead.endsWith(":") ? " " : " this passage: ") + selection.slice(0, 300) + (text ? "\\nFocus: " + text : "");
  return m === "sources" ? text : lead + (lead.endsWith(":") ? " " : " ") + text;
}
async function startResearch(text, selection) {
  const r = await (await fetch("/api/research", {method:"POST", headers:{"Content-Type":"application/json"},
                   body: JSON.stringify({topic: topicFor(text, selection), selection: selection || ""})})).json();
  if (r.id) location = "/research/" + r.id; else alert(r.error || "failed");
}
"""


def research_list():
    rows = research.jobs(50)
    busy = any(r["status"] in ("queued", "running", "saving") for r in rows)
    items = "".join(
        f"<tr data-id='{r['id']}'><td class='k'>#{r['id']}</td><td><a href='/research/{r['id']}'>{E(r['title'])}</a>"
        + (f"<div class='prog' id='p{r['id']}'></div>" if r["status"] in ("queued", "running", "saving") else "")
        + f"</td><td class='k'>{E(r['status'] if r['status'] != 'done' else 'v' + str(r['versions']))}</td><td class='k'>{E(r['created'])}</td></tr>"
        for r in rows) or "<tr><td colspan=4 class='k'>No briefs yet</td></tr>"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Secretary: Research</title><style>{BASE_CSS}{FORM_CSS}
main{{max-width:860px;margin:0 auto;padding:24px 20px}}table{{width:100%;border-collapse:collapse}}td{{padding:9px 6px;border-bottom:1px solid var(--line);vertical-align:top}}
</style></head><body>
<div class="bar"><span class="logo">RESEARCH</span><span class="sp"></span><a href="/" style="text-decoration:none"><button>Chat</button></a></div>
<main><div class="k">New brief</div><textarea id="t" placeholder="What should I research? (Or highlight text anywhere and press Ctrl+Alt+R)"></textarea>
<div class="modes">{_MODES_HTML}</div><button class="go" id="go">Start research</button>
<p class="k" style="margin-top:28px">Briefs (saved in Documents\\Secretary Research)</p>
<table>{items}</table></main><script>{PROG_JS}{_MODES_JS}
document.getElementById("go").onclick = () => {{ const t = document.getElementById("t").value.trim(); if (t) startResearch(t, ""); }};
const BUSY = {str(busy).lower()};
(async function poll() {{
  if (!BUSY) return;
  try {{ const jobs = (await (await fetch("/api/research")).json()).briefs; let changed = false;
    for (const j of jobs) {{ const el = document.getElementById("p" + j.id);
      if (el) {{ if (!["queued","running","saving"].includes(j.status)) changed = true; else progSet(el, j); }} }}
    if (changed) {{ location.reload(); return; }}
  }} catch (e) {{}}
  setTimeout(poll, 2000); }})();
</script></body></html>"""


def research_new(selection):
    """The Ctrl+Alt+R window: your highlighted text, an optional focus, a mode, then Start."""
    words = len(selection.split())
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Research desk</title><style>{BASE_CSS}{FORM_CSS}
body{{padding:18px 22px}}textarea{{min-height:56px}}</style></head><body>
<div class="k">{'Research your highlighted text · ' + str(words) + ' words' if selection else 'What should I research?'}</div>
{'<div class="sel">' + E(selection[:1200]) + '</div>' if selection else ''}
<textarea id="t" autofocus placeholder="{'Add a question or focus (optional)' if selection else 'Type a topic or question'}"></textarea>
<div class="modes">{_MODES_HTML}</div>
<div style="display:flex;gap:8px"><button class="go" id="go">Start research</button><button onclick="window.close()">Cancel</button>
<span class="sp" style="flex:1"></span><span class="k" style="align-self:center">Enter starts · Esc closes</span></div>
<script>{_MODES_JS}
const SEL = {_js(selection)};
const go = () => {{ const t = document.getElementById("t").value.trim(); if (!t && !SEL) return; startResearch(t, SEL); }};
document.getElementById("go").onclick = go;
document.getElementById("t").addEventListener("keydown", e => {{ if (e.key === "Enter" && !e.shiftKey) {{ e.preventDefault(); go(); }} }});
document.addEventListener("keydown", e => {{ if (e.key === "Escape") window.close(); }});
</script></body></html>"""


def research_doc(rid, v=None, printing=False):
    rec = research.get(rid)
    if not rec:
        return None
    busy = rec["status"] in ("queued", "running", "saving")
    if not rec["versions"]:
        failed = rec["status"] == "failed"
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Researching…</title><style>{DOC_CSS}</style></head>
<body><div class="bar"><span class="logo">RESEARCH</span><span class="sp"></span><a href="/research"><button>All briefs</button></a></div>
<div class="wait"><div class="k">{'Failed' if failed else 'Researching'}</div><h2 style="margin:6px 0">{E(rec['topic'])}</h2>
<div class="prog" id="prog"></div>
<p style="color:var(--mid);font-size:13px">Runs in the background: you can close this window. You'll get a message when it's ready.</p></div>
<script>{PROG_JS}const REC = {_js({k: rec.get(k) for k in ('status', 'step', 'progress', 'elapsed')})};
progSet(document.getElementById("prog"), REC);{'' if failed else _POLL}</script></body></html>"""
    ver = next((x for x in rec["versions"] if str(x["v"]) == str(v)), rec["versions"][-1])
    opts = "".join(f'<option value="{x["v"]}"{" selected" if x is ver else ""}>Version {x["v"]} · {E(x["created"][5:])}</option>'
                   for x in rec["versions"])
    parts = [f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{E(ver['title'])}</title><style>{DOC_CSS}</style></head>
<body class="{'print' if printing else ''}"><div class="bar"><span class="logo">RESEARCH</span><select id="ver">{opts}</select>
<a href="/research/{rid}/file?v={ver['v']}&kind=pdf" target="_blank"><button>PDF</button></a>
<a href="/research/{rid}/file?v={ver['v']}&kind=md" target="_blank"><button>Markdown</button></a>
<span class="sp"></span><a href="/research"><button>All briefs</button></a></div>
{('<div class="busy"><div class="k">Making version ' + str(len(rec['versions']) + 1) + '</div><div class="prog" id="prog"></div></div>') if busy and not printing else ''}
<div class="page"><h1>{E(ver['title'])}</h1>
<div class="meta">{E(ver['created_long'])} · research brief · {len(ver['sources'])} sources · version {ver['v']} · Secretary (Qwen4)</div>
<p><strong>Request:</strong> {E(rec['topic'])}</p>"""]
    if rec.get("selection"):
        parts.append(f"<p><strong>From your paper:</strong></p><blockquote>{E(rec['selection'])}</blockquote>")
    if ver.get("changes"):
        parts.append(f"<div class='new'><strong>What's new in version {ver['v']}</strong><ul>"
                     + "".join(f"<li>{E(c)}</li>" for c in ver["changes"]) + "</ul></div>")
    parts.append("<div class='note'>Machine-made notes. Open each source and check the quote before you cite it. Quotes "
                 "were matched word for word against the source; points marked <em>(paraphrase)</em> had no matching quote.</div>")
    parts.append(md_html(ver["brief"]))
    parts.append("<h2>References (APA 7)</h2><p class='meta'>Built from each page's own metadata. Check capitalization "
                 "and details before submitting.</p>")
    order = sorted(range(len(ver["sources"])), key=lambda i: research.apa(ver["sources"][i]).lower())
    for i in order:
        s = ver["sources"][i]
        ref = _inline(research.apa(s))
        parts.append(f"<div class='src'><p class='ref'>{ref}</p><div class='sub'>In text: ({E(research.in_text(s))}) · "
                     f"{E(s['kind'])} · read {E(s['read'])}{' · new in this version' if s.get('new_in') == ver['v'] and ver['v'] > 1 else ''}</div>")
        if s.get("summary"):
            parts.append(f"<p style='margin:0 0 0 .5in'>{E(s['summary'])}</p>")
        parts.append("<ul>" + "".join(f"<li>{E(f['point'])}" + (f"<blockquote>“{E(f['quote'])}”</blockquote>" if f["quote"]
                                                              else " <em>(paraphrase)</em>") + "</li>" for f in s["findings"]) + "</ul>")
        if not printing and ver is rec["versions"][-1]:
            parts.append(f"<button class='rm' data-s='{i}'>Remove this source</button>")
        parts.append("</div>")
    if ver.get("skipped"):
        parts.append("<h2>Looked at but not used</h2><ul>" + "".join(
            f"<li>{E(s['title'])} ({E(s['why'])}): <a href='{E(s['url'])}' target='_blank'>{E(s['url'])}</a></li>"
            for s in ver["skipped"]) + "</ul>")
    parts.append("</div>")
    if not printing:
        parts.append(f"""<div class="ask"><div class="k">Follow up (makes a new version)</div>
<textarea id="q" placeholder="e.g. find more recent studies, or: what's the evidence against this?"></textarea>
<div class="row"><button class="go" id="go" {'disabled' if busy else ''}>Ask</button>
<button class="chip">Find newer sources</button><button class="chip">Find counter-evidence</button><button class="chip">Dig deeper on the key findings</button></div></div>
<script>
const post = b => fetch("/api/research/{rid}", {{method:"POST", headers:{{"Content-Type":"application/json"}}, body: JSON.stringify(b)}}).then(r => r.json());
document.getElementById("ver").onchange = e => location = "/research/{rid}?v=" + e.target.value;
document.getElementById("go").onclick = async () => {{ const t = document.getElementById("q").value.trim(); if (!t) return;
  const r = await post({{followup: t}}); r.ok ? location.reload() : alert(r.error); }};
document.querySelectorAll(".chip").forEach(b => b.onclick = () => {{ document.getElementById("q").value = b.textContent; }});
document.querySelectorAll(".rm").forEach(b => b.onclick = async () => {{ if (!confirm("Make a new version without this source?")) return;
  const r = await post({{remove: +b.dataset.s}}); r.ok ? location.reload() : alert(r.error); }});
{(PROG_JS + 'const REC = ' + _js({k: rec.get(k) for k in ('status', 'step', 'progress', 'elapsed')}) + ';progSet(document.getElementById("prog"), REC);' + _POLL) if busy else ''}
</script>""")
    parts.append("</body></html>")
    return "".join(parts)


_POLL = """(async function poll(){ try { const r = await (await fetch(location.pathname.replace('/research/','/api/research/') + '?light=1')).json();
  const el = document.getElementById("prog"); if (el) progSet(el, r);
  if (r.status === "done" || r.status === "failed") { location.reload(); return; } } catch (e) {} setTimeout(poll, 2000); })();"""


QUICK_CSS = BASE_CSS + """body{padding:18px 22px;display:flex;flex-direction:column;height:100vh;margin:0}
.sel{color:var(--mid);font-size:13px;border-left:1px solid #3a3a3a;padding-left:10px;max-height:90px;overflow:hidden;margin:6px 0 14px;flex:none}
#log{flex:1;overflow-y:auto}.a{white-space:pre-wrap;margin-bottom:10px}.a.c::after{content:"▍"}.q{color:var(--mid);margin:14px 0 4px}
.q::before{content:"› "}.foot{flex:none;border-top:1px solid #2a2a2a;padding-top:10px;margin-top:6px}
.foot input{width:100%;background:#000;color:var(--ink);border:1px solid #3a3a3a;padding:8px 10px;font:14px var(--sans);outline:none}
.foot input:focus{border-color:var(--ink)}.row{display:flex;gap:8px;margin-top:8px;align-items:center}"""


def quick(qid, title, selection):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{E(title)}</title><style>{QUICK_CSS}</style></head><body>
<div class="k">{E(title)}</div><div class="sel">{E(selection[:600])}</div>
<div id="log"></div>
<div class="foot"><input id="ask" placeholder="Ask a follow-up about this text, then Enter">
<div class="row"><button id="copy">Copy</button><button id="res">Research this</button><span class="sp" style="flex:1"></span>
<span id="m" class="k"></span><button onclick="window.close()">Close</button></div></div>
<script>
const log = document.getElementById("log"), ask = document.getElementById("ask"), m = document.getElementById("m");
let cur = {qid}, last = null, busy = false;
function listen(id) {{
  busy = true; const a = document.createElement("div"); a.className = "a c"; log.append(a); last = a; m.textContent = "";
  const es = new EventSource("/api/quick/stream?id=" + id);
  es.onmessage = ev => {{ const d = JSON.parse(ev.data); if (d.t) {{ a.append(d.t); log.scrollTop = log.scrollHeight; }}
    if (d.done) {{ es.close(); a.className = "a"; if (d.error) a.textContent = d.error; m.textContent = d.meta || ""; busy = false; ask.focus(); }} }};
  es.onerror = () => {{ es.close(); a.className = "a"; busy = false; }};
}}
ask.addEventListener("keydown", async e => {{
  if (e.key !== "Enter" || busy || !ask.value.trim()) return;
  const question = ask.value.trim(); ask.value = "";
  const q = document.createElement("div"); q.className = "q"; q.textContent = question; log.append(q);
  const r = await (await fetch("/api/quick/" + cur + "/ask", {{method:"POST", headers:{{"Content-Type":"application/json"}},
                   body: JSON.stringify({{question}})}})).json();
  cur = r.id; listen(cur);
}});
document.getElementById("copy").onclick = async () => {{ if (last) {{ await navigator.clipboard.writeText(last.textContent);
  m.textContent = "copied"; }} }};
document.getElementById("res").onclick = () => {{ location = "/research/new?id={qid}"; }};
document.addEventListener("keydown", e => {{ if (e.key === "Escape") window.close(); }});
listen(cur);
</script></body></html>"""
