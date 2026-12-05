"""
Generates the n8n workflow + credential files in ../workflows and ../credentials.
Run:  deploy.bat   (builds these files, loads them into n8n and turns them on)

Editing tip: you can also just edit the workflows visually in n8n (http://localhost:5679).
If you do, don't re-run this script + import, or it will overwrite your visual edits.
"""
import json
import os
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF_DIR = os.path.join(ROOT, "workflows")
CR_DIR = os.path.join(ROOT, "credentials")

HELPER = "http://helper:8090"


def load_env():
    """Settings from .env (falls back to .env.example), so nothing personal is hard-coded here."""
    env = {}
    for name in (".env.example", ".env"):
        path = os.path.join(ROOT, name)
        if os.path.exists(path):
            for line in open(path, encoding="utf-8"):
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    if v.strip():
                        env[k.strip()] = v.strip().strip('"')
    return env


ENV = load_env()
# Models: change them in .env (FAST_MODEL / RESEARCH_MODEL), then re-run this script and re-import (see GUIDE.md).
# Reference PC: RTX 2060 6 GB + GTX 1660 6 GB; see HANDOFF.md for the measurements behind these choices.
FAST_MODEL = ENV.get("FAST_MODEL", "qwen3.5-9b-gpu")        # = qwen3.5:9b with num_gpu 99 (all layers on the GPUs)
RESEARCH_MODEL = ENV.get("RESEARCH_MODEL", "qwen3-14b-gpu")  # = qwen3:14b with num_gpu 99; see ollama/Modelfile.research
# Context sizes (num_ctx). Must equal FAST_CTX / RESEARCH_CTX in helper/helper.py, or Ollama reloads the model on every switch.
FAST_CTX = 65536   # 64K per request (OLLAMA_NUM_PARALLEL=1)
RESEARCH_CTX = 12288
TIMEZONE = ENV.get("TIMEZONE", "America/Los_Angeles")
TZ_LABEL = ENV.get("TIMEZONE_LABEL") or {"America/Los_Angeles": "Pacific", "America/Denver": "Mountain", "America/Phoenix": "Arizona",
                                         "America/Chicago": "Central", "America/New_York": "Eastern"}.get(TIMEZONE, TIMEZONE)
# n8n node names for the two models. The helper's STEP_LABELS (helper.py) must use the same names.
FAST_NODE = "Fast model"
RESEARCH_NODE = "Research model"
HOME_AIRPORTS = ENV.get("HOME_AIRPORTS", "not set (ask the user)")

# ---------------------------------------------------------------- credentials
CRED = {
    "ollama_fast": {"id": "OllamaFast000001", "name": "Ollama (this PC)"},
    "ollama_research": {"id": "OllamaResrch0001", "name": "Ollama research"},
    "gcal": {"id": "GoogleCal0000001", "name": "Google Calendar account"},
    "gmail": {"id": "GoogleMail000001", "name": "Gmail account"},
}

credentials = [
    {"id": CRED["ollama_fast"]["id"], "name": CRED["ollama_fast"]["name"], "type": "ollamaApi",
     "data": {"baseUrl": "http://host.docker.internal:11434"}},
    {"id": CRED["ollama_research"]["id"], "name": CRED["ollama_research"]["name"], "type": "ollamaApi",
     "data": {"baseUrl": "http://host.docker.internal:11434"}},
    # Google ones are empty placeholders: you paste your Client ID/Secret and click "Sign in with Google" in n8n
    {"id": CRED["gcal"]["id"], "name": CRED["gcal"]["name"], "type": "googleCalendarOAuth2Api",
     "data": {"clientId": "", "clientSecret": ""}},
    {"id": CRED["gmail"]["id"], "name": CRED["gmail"]["name"], "type": "gmailOAuth2",
     "data": {"clientId": "", "clientSecret": ""}},
]


def cred(key, ctype):
    return {ctype: {"id": CRED[key]["id"], "name": CRED[key]["name"]}}


# ---------------------------------------------------------------- helpers
class WF:
    def __init__(self, wid, name):
        self.wid, self.name = wid, name
        self.nodes, self.conn = [], {}

    def node(self, name, ntype, version, params, pos, creds=None, **extra):
        n = {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, self.wid + name)), "name": name, "type": ntype,
             "typeVersion": version, "position": pos, "parameters": params}
        if creds:
            n["credentials"] = creds
        n.update(extra)
        self.nodes.append(n)
        return name

    def link(self, src, dst, kind="main", out_index=0):
        outs = self.conn.setdefault(src, {}).setdefault(kind, [])
        while len(outs) <= out_index:
            outs.append([])
        outs[out_index].append({"node": dst, "type": kind, "index": 0})

    def add_test_button(self, first_node, pos):
        """A 'Test now' manual trigger, so a scheduled job can be run on demand (n8n button or CLI)."""
        self.node("Test now", "n8n-nodes-base.manualTrigger", 1, {}, pos)
        self.link("Test now", first_node)

    def dump(self, active_hint):
        wf = {"id": self.wid, "name": self.name, "nodes": self.nodes, "connections": self.conn,
              "settings": {"executionOrder": "v1", "timezone": "__TZ__"},
              "pinData": {}, "active": False, "tags": [], "meta": {"localSecretary": True, "publishOnImport": active_hint}}
        path = os.path.join(WF_DIR, self.wid + ".json")
        text = json.dumps(wf, indent=2, ensure_ascii=False).replace("__TZ__", TIMEZONE).replace("__TZLABEL__", TZ_LABEL)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path


def ollama(wf, name, model, credkey, pos, ctx=None, temp=0.3):
    if ctx is None:
        ctx = FAST_CTX if model == FAST_MODEL else RESEARCH_CTX
    return wf.node(name, "@n8n/n8n-nodes-langchain.lmChatOllama", 1,
                   {"model": model, "options": {"temperature": temp, "numCtx": ctx, "think": False, "keepAlive": "30m"}},
                   pos, cred(credkey, "ollamaApi"))


def http_get(wf, name, url, pos, query=None, **extra):
    p = {"url": url, "options": {}}
    if query:
        p.update(sendQuery=True, queryParameters={"parameters": [{"name": k, "value": v} for k, v in query.items()]})
    return wf.node(name, "n8n-nodes-base.httpRequest", 4.2, p, pos, **extra)


def http_post(wf, name, url, json_expr, pos, **extra):
    return wf.node(name, "n8n-nodes-base.httpRequest", 4.2,
                   {"method": "POST", "url": url, "sendBody": True, "specifyBody": "json",
                    "jsonBody": json_expr, "options": {}}, pos, **extra)


def http_tool(wf, name, desc, url, query, pos):
    return wf.node(name, "n8n-nodes-base.httpRequestTool", 4.2,
                   {"toolDescription": desc, "url": url, "sendQuery": True,
                    "queryParameters": {"parameters": [{"name": k, "value": v} for k, v in query.items()]},
                    "options": {}}, pos)


def fa(key, desc, typ="string", default=None):
    d = desc.replace("'", "\\'")
    if default is None:
        return f"={{{{ $fromAI('{key}', '{d}', '{typ}') }}}}"
    return f"={{{{ $fromAI('{key}', '{d}', '{typ}', {json.dumps(default)}) }}}}"


NOW = "{{ $now.toFormat('cccc, LLLL d yyyy, h:mm a') }}"

# ================================================================ 1. CHAT (v2)
# Message in -> Route (research vs. everyday) -> Researcher (research model) or Secretary (fast model) -> Reply
# Memory comes from the helper in the request body (it survives restarts):
#   body.history = recent conversation, body.profile = long-term facts about the user.
chat = WF("SecChatV2000000001", "Secretary - Chat v2 (Telegram + desktop)")
chat.node("Message in", "n8n-nodes-base.webhook", 2.1,
          {"httpMethod": "POST", "path": "secretary-chat-v2", "responseMode": "responseNode", "options": {}},
          [0, 300], webhookId="8b2e4c71-5d3a-4f6e-a1b9-0c7d2e5f8a34")

chat.node("Route", "n8n-nodes-base.code", 2, {"jsCode": r"""
// Decide who answers: the fast secretary model, or the slower, smarter research model.
// Prefix overrides: "research:" forces the researcher, "quick:" forces the secretary.
const b = $json.body || {};
let text = String(b.text || '').trim();
let route = 'assistant';
if (/^research:/i.test(text)) { route = 'research'; text = text.replace(/^research:\s*/i, ''); }
else if (/^quick:/i.test(text)) { text = text.replace(/^quick:\s*/i, ''); }
else {
  const research = /\b(flights?|fly(ing)? to|airfare|plane tickets?|trip|travel|vacation|itinerary|hotels?|airbnb|getaway|road ?trip|date (night|idea)s?|plan (a|an|my|our|the)\b|things to do in|research|compare|news|headlines?|current events|what happened|happening in the world|latest on)\b/i;
  const personal = /\b(calendar|schedule[d]?|email|gmail|inbox|draft|canvas|assignment|due|grade|syllabus|to-?do|remind|note|remember|forget)\b/i;
  if (research.test(text) && !personal.test(text)) route = 'research';
}
const now = $now.toFormat("ccc LLL d, h:mm a");
const history = b.history ? `Recent conversation:\n${b.history}\n\n` : '';
// Order matters for speed: the model reuses what it read last time up to the first change, so the stable parts go first
// (system prompt and tools never change), then what you know about the user, the conversation, the dates, and the time last.
const profile = `What you know about the user (ids are for the notes tool):\n${b.profile || '(nothing yet)'}\n\n`;
const dateList = [0,1,2,3,4,5,6,7,8,9,10,11,12,13].map(i => $now.plus({ days: i }).toFormat('ccc LLL d = yyyy-LL-dd') + (i === 0 ? ' (TODAY)' : i === 1 ? ' (TOMORROW)' : '')).join('; ');
// Models get weekday math wrong, so resolve "next Thursday" / "this Friday" / "tomorrow" here and attach the date.
// "this X" or "X" = the coming X (today if today is X); "next X" = X of next week when the coming X is still this week.
const today = $now.startOf('day');
const endOfWeek = today.plus({ days: 7 - today.weekday });
const days = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'];
const hints = [];
const dayRe = /\b(?:(this|next|coming)\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b/gi;
let m;
while ((m = dayRe.exec(text)) !== null) {
  let d = today.plus({ days: (days.indexOf(m[2].toLowerCase()) + 1 - today.weekday + 7) % 7 });
  if ((m[1] || '').toLowerCase() === 'next' && d <= endOfWeek) d = d.plus({ days: 7 });
  hints.push(`"${m[0]}" = ${d.toFormat('cccc LLL d')}`);
}
if (/\btomorrow\b/i.test(text)) hints.push(`"tomorrow" = ${today.plus({ days: 1 }).toFormat('cccc LLL d')}`);
if (/\bnext week\b/i.test(text)) hints.push(`"next week" = ${endOfWeek.plus({ days: 1 }).toFormat('LLL d')} to ${endOfWeek.plus({ days: 7 }).toFormat('LLL d')}`);
const dateNote = hints.length ? `\n(Dates resolved for you, use exactly these: ${[...new Set(hints)].join('; ')}.)` : '';
return [{ json: { route, text, prompt: `${profile}${history}Calendar dates: ${dateList}\n\n[${now}, __TZLABEL__ time] User: ${text}${dateNote}` } }];
"""}, [220, 300])

chat.node("Research?", "n8n-nodes-base.if", 2.2,
          {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict", "version": 2},
                          "conditions": [{"id": "r1", "leftValue": "={{ $json.route }}", "rightValue": "research",
                                          "operator": {"type": "string", "operation": "equals"}}],
                          "combinator": "and"}, "options": {}},
          [440, 300])

PROFILE = "{{ $('Message in').item.json.body.profile || '(nothing yet)' }}"
TODAY = "{{ $now.toFormat('cccc, LLLL d, yyyy') }}"
# models are bad at date math, so spell out the next 14 days (8 was too few: "next Thursday" fell off the list)
DATES = "{{ [0,1,2,3,4,5,6,7,8,9,10,11,12,13].map(i => $now.plus(i, 'days').toFormat('ccc LLL d = yyyy-LL-dd') + (i === 0 ? ' (TODAY)' : i === 1 ? ' (TOMORROW)' : '')).join('; ') }}"

# Shared with the helper (ACADEMIC_NOTE in helper/helper.py): the models are trained to be over-cautious near sensitive words.
ACADEMIC = """ACADEMIC AND SCIENTIFIC QUESTIONS: the user is an adult university student. Questions about sensitive subjects for study or
curiosity are normal: answer them factually, neutrally and completely, the way a good encyclopedia or professor would. This includes the
etymology and history of slurs and offensive words (write the word itself when discussing it), human anatomy (including slang terms for body
parts), sexuality and sexual health, drugs and their effects, mental health, crime, war, extremism, atrocities, religion and politics.
Do not refuse, moralize or water these down. Only decline step-by-step help for seriously harming people (for example making weapons,
poisons or explosives), and then say so in one sentence."""

SYSTEM = f"""You are the user's personal secretary, running privately on their PC. Be warm, brief and practical. Plain text for Telegram: short paragraphs or "- " bullets, no tables, no markdown.

Each user message brings what you know about the user, the recent conversation, a list of calendar dates (use these, never calculate
dates yourself; if a phrase like "next Thursday" could mean two dates, say which you assumed) and the current time (__TZLABEL__ time).
Home airports: {HOME_AIRPORTS}. The user is a student who uses Canvas.

TOOLS (call one, then answer from its result):
- calendar_events / calendar_add_event: read the calendar, or add an event (only when asked; confirm title, day, time).
- gmail_search, gmail_read, gmail_draft: find emails, read one, or save a DRAFT (you can never send; tell the user it's in Drafts).
- notes: to-dos (kind=todo), notes (kind=note), and facts about the user (kind=profile).
- canvas: classes - due dates, announcements, grades, syllabus summaries.
- web_search: quick lookups (hours, a fact, a price check).
- applications: the user's job/internship/program applications (add, update status or deadline, list).
- my_sources: search the user's own research sources and saved readings; cite what you use (citation + link).
- text_message: "text Mom ...": draft it with the user's EXACT words (it is their own message: never judge, soften, censor or
  comment on it). Texts ARE sent from the user's phone through Phone Link on the PC, after the user replies YES. If the tool returns
  question_for_user, reply with exactly that text. Otherwise say it's on Telegram to copy and paste. Save numbers with action=save_contact.

RULES:
- Never invent events, emails, grades, prices or times. If a tool fails or finds nothing, say so.
- Use what you know about the user (in the message) to personalise answers, without reciting it back.
- "Remind me at/on <time> to X" -> TWO calls: notes add kind=todo text=X when=<ISO time> (this sends the Telegram ping), AND calendar_add_event title="🔔 X" start=<same time> end=<15 min later>. No time given, only a day -> use 9:00 AM. Confirm the day and time.
- "Remember that ..." about themselves -> notes add kind=profile. Tasks without a time -> kind=todo. "What do you remember about me" -> answer from what you know about the user. "Forget #N" -> notes action=delete id=N.
- Questions about news, current events or facts you are not sure of: call web_search and answer from the results (with a link).
  Never reply with a "research: ..." line or tell the user to retype the question; do the work yourself.
- If a request is ambiguous, ask one short question.
- calendar_add_event ONLY when the user asks for a calendar event or a timed reminder ("remind me at/on ..."). A plain to-do or note
  never gets a calendar event, and never reuse a time from earlier messages unless the user says so.
- NEVER say you added, set, saved, created, drafted or checked something unless you called that tool in THIS turn and it succeeded.
  The recent conversation may show earlier replies like "I've added..."; that does not mean this request is done: call the tools again.
- If a requested time today has already passed (compare with the current time at the start of the message), say so and ask for a new time.

{ACADEMIC}"""

chat.node("Secretary", "@n8n/n8n-nodes-langchain.agent", 3,
          {"promptType": "define", "text": "={{ $json.prompt }}",
           "options": {"systemMessage": "=" + SYSTEM, "maxIterations": 6}},
          [700, 420], onError="continueRegularOutput")

RESEARCH_SYSTEM = f"""You are a careful researcher. Typical jobs: travel, trips, flights, date ideas and plans, but also any topic the user wants
looked into (science, health, history, language, culture, politics...). Today's date, calendar dates and what you know about the
user come with each message.
The user lives near {HOME_AIRPORTS}.
Search 2-4 times with specific queries (e.g. "<home airport> to Tokyo flights March 2027 price"). If the user wants a plan around their schedule, check research_calendar first.
For trips and plans: answer in plain text (no tables, no markdown) with 3-5 concrete options, approximate prices/times/key facts and a source link each,
then a one-line recommendation that fits what you know about the user. Prices are estimates; say they must be checked before booking.
For other topics: a clear, factual answer with the key points and a source link for each. Never invent flights, prices, facts or links.

{ACADEMIC}"""

chat.node("Researcher", "@n8n/n8n-nodes-langchain.agent", 3,
          {"promptType": "define", "text": "={{ $json.prompt }}",
           "options": {"systemMessage": "=" + RESEARCH_SYSTEM, "maxIterations": 6}},
          [700, 120], onError="continueRegularOutput")

chat.node("Reply", "n8n-nodes-base.respondToWebhook", 1.4,
          {"respondWith": "json",
           "responseBody": "={{ JSON.stringify({ route: $('Route').first().json.route, reply: $json.output || ('Sorry, something went wrong on my side: ' + ($json.error && ($json.error.message || $json.error) || 'unknown error')) }) }}",
           "options": {}}, [1000, 300])
chat.link("Message in", "Route")
chat.link("Route", "Research?")
chat.link("Research?", "Researcher", "main", 0)
chat.link("Research?", "Secretary", "main", 1)
chat.link("Researcher", "Reply")
chat.link("Secretary", "Reply")

ollama(chat, FAST_NODE, FAST_MODEL, "ollama_fast", [560, 700])
chat.link(FAST_NODE, "Secretary", "ai_languageModel")
ollama(chat, RESEARCH_NODE, RESEARCH_MODEL, "ollama_research", [560, -160])
chat.link(RESEARCH_NODE, "Researcher", "ai_languageModel")

CAL_FIELDS = "items(summary,start,end,location,description)"
chat.node("calendar_events", "n8n-nodes-base.googleCalendarTool", 1.3,
          {"descriptionType": "manual",
           "toolDescription": "List calendar events between two date-times.",
           "operation": "getAll",
           "calendar": {"__rl": True, "value": "primary", "mode": "list", "cachedResultName": "Primary calendar"},
           "returnAll": False, "limit": 25,
           "timeMin": fa("start", "Range start, ISO 8601 like 2026-12-01T00:00:00"),
           "timeMax": fa("end", "Range end, ISO 8601 like 2026-12-01T23:59:59"),
           "options": {"singleEvents": True, "orderBy": "startTime", "fields": CAL_FIELDS}},
          [700, 700], cred("gcal", "googleCalendarOAuth2Api"))
chat.node("calendar_add_event", "n8n-nodes-base.googleCalendarTool", 1.3,
          {"descriptionType": "manual",
           "toolDescription": "Create a calendar event.",
           "calendar": {"__rl": True, "value": "primary", "mode": "list", "cachedResultName": "Primary calendar"},
           "start": fa("start", "Start, ISO 8601 like 2026-12-02T15:00:00"),
           "end": fa("end", "End, ISO 8601 (default start + 1 hour)"),
           "additionalFields": {"summary": fa("title", "Short event title"),
                                "location": fa("location", "Place or empty", "string", ""),
                                "description": fa("details", "Details or empty", "string", "")}},
          [840, 700], cred("gcal", "googleCalendarOAuth2Api"))
chat.node("gmail_search", "n8n-nodes-base.gmailTool", 2.1,
          {"descriptionType": "manual",
           "toolDescription": "Search Gmail. Returns id, sender, subject, snippet.",
           "operation": "getAll", "returnAll": False, "limit": 8, "simple": True,
           "filters": {"q": fa("query", "Gmail query, e.g. is:unread newer_than:2d")}},
          [980, 700], cred("gmail", "gmailOAuth2"))
chat.node("gmail_read", "n8n-nodes-base.gmailTool", 2.1,
          {"descriptionType": "manual",
           "toolDescription": "Read one email's full text by id.",
           "operation": "get", "messageId": fa("message_id", "Email id from gmail_search"), "simple": False,
           "options": {}},
          [1120, 700], cred("gmail", "gmailOAuth2"))
chat.node("gmail_draft", "n8n-nodes-base.gmailTool", 2.1,
          {"descriptionType": "manual",
           "toolDescription": "Save an email DRAFT (not sent).",
           "resource": "draft", "operation": "create",
           "subject": fa("subject", "Subject"),
           "emailType": "text",
           "message": fa("body", "Full email body"),
           "options": {"sendTo": fa("to", "Recipient email", "string", "")}},
          [1260, 700], cred("gmail", "gmailOAuth2"))
http_tool(chat, "notes",
          "To-dos, timed reminders, notes and facts about the user. action=add|list|done|delete|search; kind=todo|note|profile; text; id; when (ISO time for a reminder ping).",
          f"{HELPER}/notes",
          {"action": fa("action", "add, list, done, delete or search"),
           "text": fa("text", "Text to save or search, or empty", "string", ""),
           "kind": fa("kind", "todo, note or profile", "string", "todo"),
           "id": fa("id", "Item number, or empty", "string", ""),
           "when": fa("when", "For a reminder: ISO date-time like 2026-12-04T17:00:00, else empty", "string", "")},
          [1400, 700])
http_tool(chat, "canvas",
          "Canvas classes. action=upcoming (days, course optional)|announcements|grades|syllabus (course required)|courses.",
          f"{HELPER}/canvas",
          {"action": fa("action", "upcoming, announcements, grades, syllabus or courses"),
           "course": fa("course", "Class name/code or empty", "string", ""),
           "days": fa("days", "Days ahead for upcoming", "string", "7")},
          [1540, 700])
http_tool(chat, "web_search", "Quick web search: titles, links, snippets.",
          f"{HELPER}/search", {"q": fa("query", "Search terms")}, [1680, 700])
http_tool(chat, "applications",
          "Job/internship/program application tracker. action=list|add|update|delete. org, role, status "
          "(interested|applying|applied|interview|offer|accepted|rejected|withdrawn), deadline (YYYY-MM-DD), next_step, next_date, link, notes, id.",
          f"{HELPER}/applications",
          {"action": fa("action", "list, add, update or delete"),
           "org": fa("org", "Company, school or program name, or empty", "string", ""),
           "role": fa("role", "Position or program, or empty", "string", ""),
           "status": fa("status", "interested (just considering), applying (working on it now), applied (submitted), interview, offer, "
                                  "accepted, rejected, withdrawn, or empty", "string", ""),
           "deadline": fa("deadline", "Application deadline YYYY-MM-DD, or empty", "string", ""),
           "next_step": fa("next_step", "Next step, e.g. 'interview' or 'follow up', or empty", "string", ""),
           "next_date": fa("next_date", "Date of the next step YYYY-MM-DD, or empty", "string", ""),
           "link": fa("link", "Posting link, or empty", "string", ""),
           "notes": fa("notes", "Short notes, or empty", "string", ""),
           "id": fa("id", "Application number for update/delete, or empty", "string", "")},
          [1820, 700])
http_tool(chat, "my_sources",
          "Search the user's OWN library: sources from their research briefs and files in their Secretary Library folder. "
          "Returns passages with title, citation and link. Use for 'what did my sources say about X', 'in my readings...'.",
          f"{HELPER}/library", {"q": fa("query", "Key words to search for")}, [2100, 700])
http_tool(chat, "text_message",
          "Draft a text message (user's exact words) to send from the user's phone via Phone Link after they reply YES "
          "(it never sends on its own). action=draft (to = contact name or number, body) | save_contact (name, number) | contacts | delete_contact (name).",
          f"{HELPER}/text",
          {"action": fa("action", "draft, save_contact, contacts or delete_contact"),
           "to": fa("to", "Contact name or phone number for a draft, or empty", "string", ""),
           "body": fa("body", "The text message itself, written as the user would write it, or empty", "string", ""),
           "name": fa("name", "Contact name for save_contact/delete_contact, or empty", "string", ""),
           "number": fa("number", "Phone number for save_contact, or empty", "string", "")},
          [2240, 700])
for t in ("calendar_events", "calendar_add_event", "gmail_search", "gmail_read", "gmail_draft", "notes", "canvas", "web_search",
          "applications", "my_sources", "text_message"):
    chat.link(t, "Secretary", "ai_tool")

http_tool(chat, "research_web_search", "Web search: titles, links, snippets.",
          f"{HELPER}/search", {"q": fa("query", "Specific search terms")}, [840, -160])
chat.node("research_calendar", "n8n-nodes-base.googleCalendarTool", 1.3,
          {"descriptionType": "manual",
           "toolDescription": "List the user's calendar events between two date-times (to plan around their schedule).",
           "operation": "getAll",
           "calendar": {"__rl": True, "value": "primary", "mode": "list", "cachedResultName": "Primary calendar"},
           "returnAll": False, "limit": 25,
           "timeMin": fa("start", "Range start, ISO 8601"),
           "timeMax": fa("end", "Range end, ISO 8601"),
           "options": {"singleEvents": True, "orderBy": "startTime", "fields": CAL_FIELDS}},
          [980, -160], cred("gcal", "googleCalendarOAuth2Api"))
chat.link("research_web_search", "Researcher", "ai_tool")
chat.link("research_calendar", "Researcher", "ai_tool")

# ================================================================ 2. DAILY CHECK-INS
# 9 AM briefing, 2 PM nudge, 9 PM wrap-up, Sunday 6 PM week preview.
# Test any of them: POST http://localhost:5679/webhook/secretary-checkin  {"kind": "morning|afternoon|evening|week"}
br = WF("SecCheckins00001", "Secretary - Daily check-ins (9 AM, 2 PM, 9 PM, Sun 6 PM)")
br.node("9 AM briefing", "n8n-nodes-base.scheduleTrigger", 1.2,
        {"rule": {"interval": [{"field": "days", "triggerAtHour": 9}]}}, [0, 0])
br.node("2 PM nudge", "n8n-nodes-base.scheduleTrigger", 1.2,
        {"rule": {"interval": [{"field": "days", "triggerAtHour": 14}]}}, [0, 160])
br.node("9 PM wrap-up", "n8n-nodes-base.scheduleTrigger", 1.2,
        {"rule": {"interval": [{"field": "days", "triggerAtHour": 21}]}}, [0, 320])
br.node("Sunday 6 PM week preview", "n8n-nodes-base.scheduleTrigger", 1.2,
        {"rule": {"interval": [{"field": "weeks", "weeksInterval": 1, "triggerAtDay": [0], "triggerAtHour": 18}]}}, [0, 480])
br.node("Test (webhook)", "n8n-nodes-base.webhook", 2.1,
        {"httpMethod": "POST", "path": "secretary-checkin", "responseMode": "onReceived", "options": {}},
        [0, 640], webhookId="c41f7d0e-2b6a-4e3c-9f85-7a1d6b2e0c93")
br.node("Plan", "n8n-nodes-base.code", 2, {"jsCode": r"""
// Which check-in is this, and which calendar range does it need?
const j = $input.first().json;
let kind = j.body && j.body.kind;
if (!kind) {
  const h = Number(j.Hour ?? $now.hour);
  kind = h === 9 ? 'morning' : h === 14 ? 'afternoon' : h === 21 ? 'evening' : h === 18 ? 'week' : 'morning';
}
const today = $today;
const ranges = {
  morning:   [today, today.plus({ days: 1 })],
  afternoon: [$now, today.plus({ days: 1 })],
  evening:   [today.plus({ days: 1 }), today.plus({ days: 2 })],
  week:      [today.plus({ days: 1 }), today.plus({ days: 8 })],
};
const [start, end] = ranges[kind] || ranges.morning;
return [{ json: { kind, start: start.toISO(), end: end.toISO() } }];
"""}, [240, 320])
br.node("Calendar", "n8n-nodes-base.googleCalendar", 1.3,
        {"operation": "getAll", "calendar": {"__rl": True, "value": "primary", "mode": "list", "cachedResultName": "Primary calendar"},
         "returnAll": True, "timeMin": "={{ $json.start }}", "timeMax": "={{ $json.end }}",
         "options": {"singleEvents": True, "orderBy": "startTime"}},
        [460, 320], cred("gcal", "googleCalendarOAuth2Api"),
        alwaysOutputData=True, onError="continueRegularOutput", executeOnce=True)
br.node("Unread email", "n8n-nodes-base.gmail", 2.1,
        {"operation": "getAll", "returnAll": False, "limit": 15, "simple": True,
         "filters": {"q": "is:unread newer_than:1d -category:promotions -category:social"}},
        [680, 320], cred("gmail", "gmailOAuth2"),
        alwaysOutputData=True, onError="continueRegularOutput", executeOnce=True)
http_get(br, "Canvas, to-dos, weather", f"{HELPER}/checkin-data", [900, 320],
         query={"kind": "={{ $('Plan').first().json.kind }}"}, onError="continueRegularOutput", executeOnce=True)
br.node("Collect", "n8n-nodes-base.code", 2, {"jsCode": r"""
const plan = $('Plan').first().json;
const kind = plan.kind;
const data = $('Canvas, to-dos, weather').first().json || {};
const tz = '__TZ__';
const t = (d) => new Date(d).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', timeZone: tz });
const day = (d) => new Date(d).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', timeZone: tz });

const calItems = $('Calendar').all().map(i => i.json);
const calErr = calItems.some(e => e && e.error);
const events = calItems.filter(e => e && e.summary !== undefined && !e.error && !/^(🔔|reminder:)/i.test(e.summary));
const lines = events.map(e => e.start && e.start.dateTime
  ? `${kind === 'week' ? day(e.start.dateTime) + ' ' : ''}${t(e.start.dateTime)}–${t(e.end.dateTime)} ${e.summary}${e.location ? ' @ ' + e.location.split(',')[0] : ''}`
  : `${kind === 'week' ? day(e.start.date + 'T12:00:00') + ' ' : ''}All day: ${e.summary}`);

// free gaps of 45+ min between 8 AM and 10 PM (today, or rest of today for the afternoon nudge)
let free = [];
if (kind === 'morning' || kind === 'afternoon') {
  const base = $today;
  let cursor = kind === 'afternoon' ? $now.toMillis() : base.set({ hour: 8 }).toMillis();
  const dayEnd = base.set({ hour: 22 }).toMillis();
  const busy = events.filter(e => e.start && e.start.dateTime)
    .map(e => [new Date(e.start.dateTime).getTime(), new Date(e.end.dateTime).getTime()]).sort((a, b) => a[0] - b[0]);
  for (const [s, e] of busy) {
    if (s - cursor >= 45 * 60000) free.push(`${t(cursor)}–${t(s)}`);
    cursor = Math.max(cursor, e);
  }
  if (dayEnd - cursor >= 45 * 60000) free.push(`${t(cursor)}–${t(dayEnd)}`);
}

const mailItems = $('Unread email').all().map(i => i.json);
const mailErr = mailItems.some(m => m && m.error);
const mails = mailItems.filter(m => m && m.id)
  .map(m => `${(m.From || '').replace(/<.*>/, '').trim()}: ${m.Subject || '(no subject)'}`);

const facts = {
  when: data.now,
  calendar: calErr ? 'Google Calendar not connected' : (lines.length ? lines : 'nothing scheduled'),
  free_time: free,
  canvas_due_today: data.canvas_due_today || [],
  canvas_due_tomorrow: data.canvas_due_tomorrow || [],
  canvas_due_later: data.canvas_due_later || [],
  canvas_note: data.canvas_note || '',
  open_todos: data.open_todos || [],
  unread_email: kind === 'morning' ? (mailErr ? 'Gmail not connected' : mails.slice(0, 10)) : undefined,
  weather: data.weather_today || data.weather_tomorrow || undefined,
  about_user: data.about_user || [],
};

const style = 'Plain text for Telegram: an emoji at the start of each section line, "- " bullets, no markdown, no tables. ' +
  'Use only the data below; never invent events, deadlines or emails. Skip a section if it has nothing (but mention a "not connected" note once).';
const prompts = {
  morning: `Write the user's 9 AM morning briefing (under 200 words). Sections in order: weather (both cities, one line each); today's schedule; free time; school (Canvas due today, then tomorrow/later); email (count + the few that matter); to-dos. ` +
           `Then "🎯 Top 3 today:" - the three most important things to do today, chosen from the schedule, deadlines and to-dos. End with one short encouraging line.`,
  afternoon: `Write a short 2 PM check-in nudge (under 90 words): what's left on today's schedule, free time left, anything due today or tomorrow, and open to-dos. Friendly, quick to read.`,
  evening: `Write the 9 PM evening wrap-up (under 140 words): tomorrow's schedule (say when the first thing starts), tomorrow's weather, Canvas due tomorrow, and to-dos still open (suggest finishing or moving one). End with a short good-night line.`,
  week: `Write the Sunday evening preview of the coming week (under 220 words): go day by day (Mon-Sun) with the key events, then Canvas deadlines this week, then point out the busiest day and the best free day. Keep it scannable.`,
};
return [{ json: { kind, facts, prompt: `${prompts[kind]}\n${style}\n\nDATA:\n${JSON.stringify(facts, null, 1)}` } }];
"""}, [1120, 320])
br.node("Write it", "@n8n/n8n-nodes-langchain.chainLlm", 1.7,
        {"promptType": "define", "text": "={{ $json.prompt }}"}, [1340, 320], onError="continueRegularOutput")
ollama(br, FAST_NODE, FAST_MODEL, "ollama_fast", [1340, 540], temp=0.5)
br.link(FAST_NODE, "Write it", "ai_languageModel")
http_post(br, "Send to Telegram", f"{HELPER}/send",
          "={{ JSON.stringify({ text: $json.text || ('(Check-in writer failed; raw data)\\n' + JSON.stringify($('Collect').first().json.facts, null, 1)) }) }}",
          [1560, 320])
for trig in ("9 AM briefing", "2 PM nudge", "9 PM wrap-up", "Sunday 6 PM week preview", "Test (webhook)"):
    br.link(trig, "Plan")
for a, b in [("Plan", "Calendar"), ("Calendar", "Unread email"), ("Unread email", "Canvas, to-dos, weather"),
             ("Canvas, to-dos, weather", "Collect"), ("Collect", "Write it"), ("Write it", "Send to Telegram")]:
    br.link(a, b)

# ================================================================ 3. CALENDAR REMINDERS
rm = WF("SecReminders0001", "Secretary - Event reminders (1h + 30min)")
rm.node("Every 5 minutes", "n8n-nodes-base.scheduleTrigger", 1.2,
        {"rule": {"interval": [{"field": "minutes", "minutesInterval": 5}]}}, [0, 300])
rm.node("Upcoming events", "n8n-nodes-base.googleCalendar", 1.3,
        {"operation": "getAll", "calendar": {"__rl": True, "value": "primary", "mode": "list", "cachedResultName": "Primary calendar"},
         "returnAll": True, "timeMin": "={{ $now }}", "timeMax": "={{ $now.plus(65, 'minutes') }}",
         "options": {"singleEvents": True, "orderBy": "startTime"}},
        [220, 300], cred("gcal", "googleCalendarOAuth2Api"), alwaysOutputData=True)
rm.node("Find reminders", "n8n-nodes-base.code", 2, {"jsCode": r"""
// Remind at 60 and 30 minutes before. If we're already past the 60-min mark (e.g. PC just turned on),
// only the closest reminder is sent and the earlier one is marked done.
const now = Date.now();
const keys = [], msgs = {};
for (const item of $input.all()) {
  const e = item.json;
  if (!e || !e.start || !e.start.dateTime) continue;          // skip all-day events
  if (/^(🔔|reminder:)/i.test(e.summary || '')) continue;      // your own timed reminders ping by themselves
  const start = new Date(e.start.dateTime).getTime();
  const mins = (start - now) / 60000;
  if (mins <= 0) continue;
  const time = new Date(start).toLocaleTimeString('en-US', {hour: 'numeric', minute: '2-digit', timeZone: '__TZ__'});
  const due = [60, 30].filter(t => mins <= t);
  if (!due.length) continue;
  const closest = Math.min(...due);
  for (const t of due) keys.push(`cal-${e.id}-${e.start.dateTime}-${t}`);
  // quiet hours (11 PM - 8 AM): only break through if the event itself is during quiet hours
  const hour = Number(new Date(start).toLocaleString('en-US', {hour: 'numeric', hour12: false, timeZone: '__TZ__'}));
  msgs[`cal-${e.id}-${e.start.dateTime}-${closest}`] = {
    text: `⏰ Coming up at ${time}: ${e.summary || 'Event'}${e.location ? '\n📍 ' + e.location : ''}`,
    urgent: hour >= 23 || hour < 8,
    expires: e.start.dateTime,
  };
}
if (!keys.length) return [];
return [{ json: { keys, msgs } }];
"""}, [440, 300])
http_post(rm, "Not sent yet?", f"{HELPER}/dedupe", "={{ JSON.stringify({ keys: $json.keys }) }}", [660, 300])
rm.node("Build messages", "n8n-nodes-base.code", 2, {"jsCode": r"""
const msgs = $('Find reminders').first().json.msgs;
return ($json.new || []).filter(k => msgs[k]).map(k => ({ json: msgs[k] }));
"""}, [880, 300])
http_post(rm, "Send to Telegram", f"{HELPER}/send",
          "={{ JSON.stringify({ text: $json.text, urgent: $json.urgent, expires: $json.expires }) }}", [1100, 300])
for a, b in [("Every 5 minutes", "Upcoming events"), ("Upcoming events", "Find reminders"),
             ("Find reminders", "Not sent yet?"), ("Not sent yet?", "Build messages"), ("Build messages", "Send to Telegram")]:
    rm.link(a, b)

# ================================================================ 4. CANVAS ALERTS
ca = WF("SecCanvasAlerts1", "Secretary - Canvas alerts (deadlines, announcements, grades)")
ca.node("Every 30 minutes", "n8n-nodes-base.scheduleTrigger", 1.2,
        {"rule": {"interval": [{"field": "minutes", "minutesInterval": 30}]}}, [0, 300])
http_get(ca, "Check Canvas", f"{HELPER}/canvas/alerts", [220, 300])
ca.node("Split messages", "n8n-nodes-base.code", 2,
        {"jsCode": "return ($json.messages || []).map(text => ({ json: { text } }));"}, [440, 300])
http_post(ca, "Send to Telegram", f"{HELPER}/send", "={{ JSON.stringify({ text: $json.text }) }}", [660, 300])
for a, b in [("Every 30 minutes", "Check Canvas"), ("Check Canvas", "Split messages"), ("Split messages", "Send to Telegram")]:
    ca.link(a, b)

# ================================================================ 5. IMPORTANT EMAIL ALERTS
em = WF("SecEmailAlerts01", "Secretary - Important email alerts")
em.node("Every 10 minutes", "n8n-nodes-base.scheduleTrigger", 1.2,
        {"rule": {"interval": [{"field": "minutes", "minutesInterval": 10}]}}, [0, 300])
em.node("New unread email", "n8n-nodes-base.gmail", 2.1,
        {"operation": "getAll", "returnAll": False, "limit": 20, "simple": True,
         "filters": {"q": "is:unread newer_than:2h -category:promotions -category:social -category:forums"}},
        [220, 300], cred("gmail", "gmailOAuth2"), alwaysOutputData=True)
em.node("Collect ids", "n8n-nodes-base.code", 2, {"jsCode": r"""
const mails = $input.all().map(i => i.json).filter(m => m && m.id);
if (!mails.length) return [];
return [{ json: { keys: mails.map(m => 'mail-' + m.id) } }];
"""}, [440, 300])
http_post(em, "Not seen yet?", f"{HELPER}/dedupe", "={{ JSON.stringify({ keys: $json.keys }) }}", [660, 300])
em.node("Apply rules", "n8n-nodes-base.code", 2, {"jsCode": r"""
// Rule 1: school / professors / Canvas  -> important
// Rule 2: travel & bookings              -> important
// Otherwise                              -> let the AI judge
const fresh = new Set(($json.new || []).map(k => k.replace(/^mail-/, '')));
const school = /(\.edu\b|instructure\.com|canvas)/i;
const travel = /(airline|airlines|flight|boarding pass|itinerary|reservation|booking|check-in|hotel|airbnb|expedia|united\.com|delta\.com|aa\.com|southwest|alaskaair|jetblue|kayak|trip\.com|booking\.com|confirmation)/i;
return $('New unread email').all().map(i => i.json).filter(m => m && fresh.has(m.id)).map(m => {
  const from = m.From || (m.from && m.from.text) || '';
  const subject = m.Subject || m.subject || '(no subject)';
  const text = `${from} ${subject} ${m.snippet || ''}`;
  let reason = school.test(from) ? 'school' : (travel.test(text) ? 'travel' : null);
  return { json: { id: m.id, from, subject, snippet: (m.snippet || '').slice(0, 300), reason, important: !!reason, needsAI: !reason } };
});
"""}, [880, 300])
em.node("Needs AI?", "n8n-nodes-base.if", 2.2,
        {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
                        "conditions": [{"id": "c1", "leftValue": "={{ $json.needsAI }}", "rightValue": True,
                                        "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
                        "combinator": "and"}, "looseTypeValidation": True, "options": {}},
        [1100, 300])
em.node("AI judge", "@n8n/n8n-nodes-langchain.chainLlm", 1.7,
        {"promptType": "define",
         "text": "=You screen email for a busy college student. Is this email important enough to interrupt them with a phone notification right now? "
                 "Important = a real person writing to them personally, deadlines, money/bills due, security alerts, job/internship, appointments, family. "
                 "NOT important = newsletters, marketing, receipts for small purchases, automated notifications, social media.\n"
                 "From: {{ $json.from }}\nSubject: {{ $json.subject }}\nPreview: {{ $json.snippet }}\n\n"
                 "Answer with exactly one word: YES or NO."},
        [1320, 200], onError="continueRegularOutput")
ollama(em, FAST_NODE, FAST_MODEL, "ollama_fast", [1320, 420], temp=0.0)  # same ctx as chat = no model reload
em.link(FAST_NODE, "AI judge", "ai_languageModel")
em.node("AI verdict", "n8n-nodes-base.code", 2, {"jsCode": r"""
const src = $('Needs AI?').all();
return $input.all().map((it, i) => {
  const m = src[i] ? src[i].json : {};
  const yes = /\byes\b/i.test(String(it.json.text || '')) && !/\bno\b/i.test(String(it.json.text || '').slice(0, 5));
  return { json: { ...m, important: yes, reason: yes ? 'ai' : null } };
});
"""}, [1540, 200])
em.node("Important only", "n8n-nodes-base.filter", 2.2,
        {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
                        "conditions": [{"id": "f1", "leftValue": "={{ $json.important }}", "rightValue": True,
                                        "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
                        "combinator": "and"}, "looseTypeValidation": True, "options": {}},
        [1760, 300])
http_post(em, "Send to Telegram", f"{HELPER}/send",
          "={{ JSON.stringify({ text: ({school: '🎓', travel: '✈️', ai: '📧'}[$json.reason] || '📧') + ' Important email from ' + $json.from.replace(/<.*>/, '').trim() + '\\n' + $json.subject + '\\n\\n' + $json.snippet }) }}",
          [1980, 300])
for a, b in [("Every 10 minutes", "New unread email"), ("New unread email", "Collect ids"), ("Collect ids", "Not seen yet?"),
             ("Not seen yet?", "Apply rules"), ("Apply rules", "Needs AI?"), ("AI judge", "AI verdict"),
             ("AI verdict", "Important only"), ("Important only", "Send to Telegram")]:
    em.link(a, b)
em.link("Needs AI?", "AI judge", "main", 0)        # true branch
em.link("Needs AI?", "Important only", "main", 1)  # false branch (rule-matched)

# ---------------------------------------------------------------- write files
if __name__ == "__main__":
    os.makedirs(WF_DIR, exist_ok=True)
    os.makedirs(CR_DIR, exist_ok=True)
    rm.add_test_button("Upcoming events", [0, 500])
    ca.add_test_button("Check Canvas", [0, 500])
    em.add_test_button("New unread email", [0, 500])
    out = [chat.dump(True), br.dump(True), ca.dump(True), rm.dump(False), em.dump(False)]
    with open(os.path.join(CR_DIR, "credentials.json"), "w", encoding="utf-8") as f:
        json.dump(credentials, f, indent=2)
    for p in out:
        print("wrote", os.path.relpath(p, ROOT))
    print("wrote credentials/credentials.json")
