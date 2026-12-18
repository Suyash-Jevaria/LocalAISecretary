"""Server-made pages: the research list, a research brief (a white paper on black), and quick-answer popups."""
import html
import json
import os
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

# The shared look (design B): soft dark, one color per kind of thing. "html body x" outranks each page's own "x" rules.
THEME_CSS = """
:root{--bg:#08090b;--panel:#0c0d10;--panel2:#111215;--edge:#1f1e1e;--ink:#f3ede4;--mid:#b9b2a8;--dim:#8f887e;--gold:#ffd9a8;
 --cal:#8fb9ec;--due:#f0b878;--todo:#92cfa8;--ppl:#c0abea;--ask:#ffd9a8;--line:#1f1e1e;--line2:#3a3631;--mono:"Segoe UI Variable Display","Segoe UI",system-ui,sans-serif}
html body{background:var(--bg);color:var(--ink)}
html body button,html body select{font:400 14px var(--sans);letter-spacing:0;text-transform:none;color:var(--mid);
 background:none;border:1px solid var(--line2);border-radius:8px;padding:7px 14px}
html body button:hover,html body select:hover{border-color:#6a635a;color:var(--ink)}html body select option{background:#131316}
html body textarea,html body input{background:none!important;color:var(--ink);border:1px solid var(--line2);border-radius:8px}
html body .bar{background:var(--bg)}html body :focus-visible{outline:1px solid var(--gold);outline-offset:2px}
::-webkit-scrollbar{width:10px}::-webkit-scrollbar-thumb{background:#2a2826;border-radius:5px;border:3px solid var(--bg)}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
"""

# The main app's look for the pages that open inside it (Research, Screen Solve, Explain / Define answers):
# rounded cards, colored pills, the app's fonts. --acc is each page's color (the same as its sidebar logo).
APP_CSS = THEME_CSS + """
:root{--sans:"Segoe UI Variable Display","Segoe UI",system-ui,sans-serif}
html body{font:15px/1.6 var(--sans)}html body textarea{font:14px/1.55 var(--sans)}
html body .k{font:400 13px var(--sans);letter-spacing:.03em;text-transform:none;color:var(--mid)}
html body .bar{border-bottom:1px solid var(--line);padding:14px 22px}
html body .logo{font:400 17px var(--sans);letter-spacing:0;color:var(--ink);display:flex;align-items:center;gap:10px}
html body .logo::before{content:"";width:8px;height:8px;border-radius:50%;background:var(--acc)}
.embed .bar .logo,.embed button[onclick="window.close()"],.embed .bar a[href="/"],.embed .bar:has(a[href="/"]):not(:has(select)){display:none}
html body textarea,html body input{border-radius:10px;padding:10px 12px;font:14px var(--sans)}
html body textarea:focus,html body input:focus{border-color:var(--acc);outline:none}
html body .go{background:var(--acc)!important;color:#0a0c10!important;border-color:var(--acc)!important;font-weight:400}
html body .modes label{font:400 13px var(--sans);letter-spacing:0;border:1px solid var(--line2);border-radius:999px;padding:6px 14px;
 color:var(--mid);background:var(--panel)}
html body .modes label:has(input:checked){border-color:var(--acc);color:var(--acc);background:none}
html body .sel{border-left:2px solid var(--acc);color:var(--mid);background:none;border-radius:0;padding:4px 12px}
html body main table{border-collapse:collapse;border-spacing:0}
html body main td{background:none;border:0;border-bottom:1px solid var(--line);padding:12px 14px}
html body main td:first-child{border-radius:10px 0 0 10px}html body main td:last-child{border-radius:0 10px 10px 0}
html body main td a{color:var(--ink);text-decoration:none;font-weight:400}html body main td a:hover{color:var(--acc)}
html body .prog .pt,html body #lb .pt{border:0;border-radius:999px;background:var(--line);padding:0;height:3px}
html body .prog .pf,html body #lb .pf{background:var(--acc);border-radius:999px}
html body .prog .pct{font:300 24px var(--sans)}html body .prog .ph,html body .prog .ps{font:12px var(--sans);letter-spacing:0}
html body .q{color:var(--acc)}html body .foot{border-top:1px solid var(--line)}
html body .mode button.sel{background:var(--acc);border-color:var(--acc);color:#0a0c10}
html body .tag{color:var(--acc);font:400 13px var(--sans);letter-spacing:0}html body .tag.ocr{color:var(--mid)}
"""

# Inside the app window these pages are frames: Close / Esc go to the app, "Research this" opens the Research page.
EMBED_JS = """<script>if (window.top !== window) { document.documentElement.classList.add("embed");
  window.close = () => parent.postMessage({close: 1}, location.origin);
  window.appGo = (p, src) => parent.postMessage({go: p, src: src}, location.origin); }</script>"""


def app_page(doc, acc, title=None):
    """Give a server-made page the app's look in its color, and make it work inside the app window.
    title: a full page (Habits, Images, Suggestions) gets the Inbox layout: centered column, big title, card rows."""
    css = APP_CSS + ":root{--acc:" + acc + "}"
    if title:
        css += LAYOUT_CSS
        doc = re.sub(r'<span class="k">[^<]*</span>', '<span class="k pt">' + title + '</span>', doc, count=1)
    return doc.replace("</style>", css + "</style>", 1).replace("</head>", EMBED_JS + "</head>", 1)


LAYOUT_CSS = """
html body{max-width:964px;margin:0 auto;padding:40px 32px 28px}
html body .top .k.pt{font:300 34px/1.2 var(--sans);letter-spacing:-.015em;color:var(--ink);margin-right:6px}
html body .top{align-items:center}.embed body .top .k.pt{display:none}
html body .h{background:none;border:0;border-bottom:1px solid var(--line);border-left:2px solid var(--acc);border-radius:0;
 padding:14px 16px;margin:0;align-items:center}
html body h3{margin:26px 0 8px;font:400 15px var(--sans);letter-spacing:0;text-transform:none;color:var(--mid)}
"""


ACC = {"research": "#a9b5ee", "solve": "#e6d48a", "quick": "#8fb9ec",
       "habits": "#8fd0c8", "autopilot": "#ffd9a8", "suggest": "#ffd9a8", "images": "#8fd0c8"}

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
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Researching…</title><style>{DOC_CSS}{THEME_CSS}</style></head>
<body><div class="bar"><span class="logo">RESEARCH</span><span class="sp"></span><a href="/research"><button>All briefs</button></a></div>
<div class="wait"><div class="k">{'Failed' if failed else 'Researching'}</div><h2 style="margin:6px 0">{E(rec['topic'])}</h2>
<div class="prog" id="prog"></div>
<p style="color:var(--mid);font-size:13px">Runs in the background: you can use other pages. You'll get a message when it's ready.</p></div>
<script>{PROG_JS}const REC = {_js({k: rec.get(k) for k in ('status', 'step', 'progress', 'elapsed')})};
progSet(document.getElementById("prog"), REC);{'' if failed else _POLL}</script></body></html>"""
    ver = next((x for x in rec["versions"] if str(x["v"]) == str(v)), rec["versions"][-1])
    opts = "".join(f'<option value="{x["v"]}"{" selected" if x is ver else ""}>Version {x["v"]} · {E(x["created"][5:])}</option>'
                   for x in rec["versions"])
    parts = [f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{E(ver['title'])}</title><style>{DOC_CSS}{THEME_CSS}</style></head>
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
.foot input:focus{border-color:var(--ink)}.row{display:flex;gap:8px;margin-top:8px;align-items:center}
details.read{flex:none;margin:6px 0 12px;color:var(--mid);font-size:13px}details.read summary{cursor:pointer}
details.read textarea{width:100%;height:110px;margin-top:6px;background:#000;color:var(--ink);border:1px solid #3a3a3a;
padding:8px;font:13px var(--sans);resize:vertical;box-sizing:border-box}
.mode{flex:none;display:flex;gap:8px;align-items:center;margin:8px 0 4px}.mode .k{margin-right:4px}
.mode button.sel{border-color:#4da3ff;color:#000;background:#4da3ff}.mh{flex:none;color:var(--mid);font-size:12px;margin:0 0 8px}
.tag{font-size:11px;letter-spacing:.08em;color:#4da3ff;margin:10px 0 2px}.tag.ocr{color:#c8c8c8}
#lb{flex:none;margin:2px 0 12px;display:none}#lb.on{display:block}#lb .lt{display:flex;justify-content:space-between;color:var(--mid);font-size:12px;margin-bottom:4px}
#lb .pt{height:6px;border:1px solid #3a3a3a;padding:1px}#lb .pf{height:100%;width:0;transition:width .5s linear;
background:repeating-linear-gradient(90deg,var(--ink) 0 5px,transparent 5px 7px)}"""


def quick(qid, title, selection, solve=False, mode=None):
    if solve:                     # Screen Solve: how it was read (switchable), the editable read text, Solve again
        top = ('<div class="mode"><span class="k">Read with</span>'
               '<button data-m="ocr" title="Only the words Windows reads off the screen. Fast.">Text only (OCR) · fast</button>'
               '<button data-m="image" title="Qwen4 looks at the screenshot itself: pictures, graphs, math. Slower.">'
               'Image model · sees pictures</button></div><div class="mh" id="mh"></div>'
               f'<details class="read"><summary>What it read from the screen (fix mistakes, then Solve again)</summary>'
               f'<textarea id="rt">{E(selection)}</textarea><div class="row"><button id="again">Solve again</button></div>'
               f'</details>')
        extra = ""
    else:
        top, extra = f'<div class="sel">{E(selection[:600])}</div>', '<button id="res">Research this</button>'
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{E(title)}</title><style>{QUICK_CSS}</style></head><body>
<div class="k">{E(title)}</div>{top}
<div id="lb"><div class="lt"><span id="ls"></span><span id="lp"></span></div><div class="pt"><div class="pf" id="lf"></div></div></div>
<div id="log"></div>
<div class="foot"><input id="ask" placeholder="Ask a follow-up, then Enter">
<div class="row"><button id="copy">Copy</button>{extra}<span class="sp" style="flex:1"></span>
<span id="m" class="k"></span><button onclick="window.close()">Close</button></div></div>
<script>
const log = document.getElementById("log"), ask = document.getElementById("ask"), m = document.getElementById("m");
let cur = {qid}, last = null, busy = false;
// Loading bar until the answer starts appearing. The estimates come from times measured on this PC.
const SOLVE = {json.dumps(bool(solve))}; let curMode = {json.dumps(mode or "")};
const EST = {{ocr: {{secs: 6, first: "Reading the question…"}}, image: {{secs: 30, first: "Qwen4 is looking at the screenshot…"}},
              "": {{secs: 4, first: "Reading…"}}}};
const lb = document.getElementById("lb");
let lbTimer = null;
function setBar(p, left, right) {{
  lb.classList.add("on"); document.getElementById("lf").style.width = p + "%";
  document.getElementById("ls").textContent = left; document.getElementById("lp").textContent = right;
}}
function bar(on) {{
  clearInterval(lbTimer); lb.classList.toggle("on", on); if (!on) return;
  const t0 = Date.now(), est = EST[curMode] || EST[""]; setBar(0, est.first, "");
  lbTimer = setInterval(() => {{
    const t = (Date.now() - t0) / 1000, p = Math.min(97, 100 * (1 - Math.exp(-t / est.secs)));
    setBar(p, t < est.secs * 0.5 ? est.first : "Working out the answer…", Math.floor(p) + "% · " + Math.round(t) + "s");
  }}, 250);
}}
const HINT = {{ocr: "This answer used only the text Windows read off the screen. It can't see pictures, graphs or diagrams.",
               image: "This answer came from Qwen4 looking at the screenshot itself (plus the read text)."}};
function showMode() {{
  if (!SOLVE) return;
  document.querySelectorAll(".mode button").forEach(b => b.classList.toggle("sel", b.dataset.m === curMode));
  document.getElementById("mh").textContent = HINT[curMode] || "";
}}
function tag() {{
  if (!SOLVE) return;
  const t = document.createElement("div"); t.className = "tag " + curMode;
  t.textContent = curMode === "image" ? "IMAGE MODEL" : "TEXT ONLY (OCR)"; log.append(t);
}}
function listen(id) {{
  busy = true; tag(); const a = document.createElement("div"); a.className = "a c"; log.append(a); last = a; m.textContent = ""; bar(true);
  const es = new EventSource("/api/quick/stream?id=" + id);
  es.onmessage = ev => {{ const d = JSON.parse(ev.data); if (d.t) {{ bar(false); a.append(d.t); log.scrollTop = log.scrollHeight; }}
    if (d.done) {{ es.close(); bar(false); a.className = "a"; if (d.error) a.textContent = d.error; m.textContent = d.meta || ""; busy = false; ask.focus(); }} }};
  es.onerror = () => {{ es.close(); bar(false); a.className = "a"; busy = false; }};
}}
ask.addEventListener("keydown", async e => {{
  if (e.key !== "Enter" || busy || !ask.value.trim()) return;
  const question = ask.value.trim(); ask.value = "";
  const q = document.createElement("div"); q.className = "q"; q.textContent = question; log.append(q);
  const r = await (await fetch("/api/quick/" + cur + "/ask", {{method:"POST", headers:{{"Content-Type":"application/json"}},
                   body: JSON.stringify({{question}})}})).json();
  cur = r.id; if (r.mode) {{ curMode = r.mode; showMode(); }} listen(cur);
}});
document.getElementById("copy").onclick = async () => {{ if (last) {{ await navigator.clipboard.writeText(last.textContent);
  m.textContent = "copied"; }} }};
const res = document.getElementById("res"); if (res) res.onclick = () => {{
  if (window.appGo) appGo("research", "/research/new?id={qid}"); else location = "/research/new?id={qid}"; }};
async function resolve(mode, label) {{
  const text = document.getElementById("rt").value;
  const q = document.createElement("div"); q.className = "q"; q.textContent = label; log.append(q);
  const r = await (await fetch("/api/quick/" + cur + "/resolve", {{method:"POST", headers:{{"Content-Type":"application/json"}},
                   body: JSON.stringify({{text, mode}})}})).json();
  cur = r.id; curMode = r.mode || mode; showMode(); listen(cur);
}}
const again = document.getElementById("again");
if (again) again.onclick = () => {{ if (!busy) resolve(curMode, "Solve again"); }};
async function waitForImage() {{          // the image model is loading: show the restart's own progress, then solve
  busy = true;
  while (true) {{
    const st = await (await fetch("/api/image_mode")).json();
    if (st.running && !st.switching) break;
    if (!st.on) {{ lb.classList.remove("on"); busy = false; alert("The image model couldn't start, so it's back to Text only."); return; }}
    const sw = st.switch || {{pct: 5, step: "Starting", elapsed: 0}};
    setBar(sw.pct, "Turning on the image model: " + sw.step, Math.floor(sw.pct) + "% · " + sw.elapsed + "s");
    await new Promise(r => setTimeout(r, 1500));
  }}
  busy = false; resolve("image", "Solve with the image model");
}}
document.querySelectorAll(".mode button").forEach(b => b.onclick = async () => {{
  const want = b.dataset.m; if (busy || want === curMode) return;
  if (want === "ocr") return resolve("ocr", "Solve with text only (OCR)");
  const st = await (await fetch("/api/image_mode")).json();
  if (!st.available) return alert("The image model add-on isn't installed.");
  if (st.running && !st.switching) return resolve("image", "Solve with the image model");
  if (!st.on) {{
    if (!confirm("Turn on the image model? Qwen4 restarts (about 1-2 minutes), then this screenshot is solved again. " +
                 "It stays on until you switch back in the main window.")) return;
    await fetch("/api/image_mode", {{method:"POST", headers:{{"Content-Type":"application/json"}}, body: JSON.stringify({{on: true}})}});
  }}
  waitForImage();
}});
showMode();
document.addEventListener("keydown", e => {{ if (e.key === "Escape") window.close(); }});
listen(cur);
</script></body></html>"""


def solve_window():
    """The one Screen Solve window (app/ui/solve.html) with the popup styles."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "solve.html"), encoding="utf-8") as f:
        return f.read().replace("/*CSS*/", QUICK_CSS, 1).replace("</style>", THEME_CSS + "</style>", 1)


def images_window():
    """The Image maker window (app/ui/images.html) with the popup styles."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "images.html"), encoding="utf-8") as f:
        return f.read().replace("/*CSS*/", QUICK_CSS, 1).replace("</style>", THEME_CSS + "</style>", 1)


def autopilot_window():
    """The Autopilot window (app/ui/autopilot.html) with the popup styles."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "autopilot.html"), encoding="utf-8") as f:
        return f.read().replace("/*CSS*/", QUICK_CSS, 1).replace("</style>", THEME_CSS + "</style>", 1)


def suggest_window():
    """Autopilot suggestions (app/ui/suggest.html) with the popup styles."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "suggest.html"), encoding="utf-8") as f:
        return f.read().replace("/*CSS*/", QUICK_CSS, 1).replace("</style>", THEME_CSS + "</style>", 1)


def habits_window():
    """Learned habits (app/ui/habits.html) with the popup styles."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "habits.html"), encoding="utf-8") as f:
        return f.read().replace("/*CSS*/", QUICK_CSS, 1).replace("</style>", THEME_CSS + "</style>", 1)
