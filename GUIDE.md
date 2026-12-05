# Local Secretary: user guide

Your AI secretary runs on your own PC: two Qwen models in Ollama on your graphics card(s), plus three small apps in Docker.
It chats with you in its own window and on Telegram, reads your Google Calendar, Gmail and Canvas, keeps notes, to-dos,
reminders and memories, researches for your papers in the background, sends texts through Phone Link, and tracks applications.
New here? Install it first with the steps in [README.md](README.md#install).

| What | Where |
|---|---|
| **Start** | **Secretary** on the desktop, in the Start menu (type *Secretary*), or in DesktopHub. Ready in about 25 s. |
| **Stop** | **Turn off** in the small *Secretary (running)* window |
| Chat window | **Open chat** in that window, or http://localhost:8090 |
| Research briefs (Markdown + PDF) | `Documents\Secretary Research` |
| Your own readings for "ask your sources" | `Documents\Secretary Library` (drop PDFs, Word, .txt, .md) |
| Workflows (edit, history, errors) | http://localhost:5679 |
| Your settings and keys | `.env` in this folder (never share it) |

**Needs you first:** Telegram (step 2), Google (step 3), Canvas (step 4). Everything else works without them. Until Telegram is set
up, messages that would go to Telegram are only written to the helper log.

---

## 1. Start and stop

- **Start:** double-click **Secretary**. It starts Ollama and Docker Desktop if needed, starts the secretary, loads the fast model
  onto both GPUs, opens the chat window and turns on the hotkeys. A small **Secretary (running)** window shows:
  a green dot when ready, what's in GPU memory, and what the Research desk is doing.
- **Turn off:** click **Turn off**. It closes the chat window, stops the secretary, unloads the models from both GPUs and
  (if the box is ticked) quits Docker Desktop to free RAM. If a research brief is still running it asks first; unfinished
  briefs continue the next time you start it.
- **Keep it running in the background:** close the small window with **X** and choose **No**: it minimizes.
- Starting it again while it runs just brings the window back. The Ollama icon stays in the tray; with no model loaded it uses almost nothing.
- **App launchers** (e.g. DesktopHub): add the Start menu entry *Secretary*. Its app ID is `LocalSecretary.App`.
- **Taskbar:** Win → type *Secretary* → right-click → **Pin to taskbar** (Windows doesn't let apps pin themselves). The pinned icon and
  the running window share one button.
- Old way still works: `start.bat` / `stop.bat` (stop.bat also unloads the models).

## 2. Telegram (talk to it from your phone)

1. In Telegram, message **@BotFather**, send `/newbot`, pick a name and a username ending in `bot`. Copy the token.
2. Open `.env` in Notepad and paste it after `TELEGRAM_BOT_TOKEN=`. Save.
3. **Turn off**, then start **Secretary** again.
4. Send your bot any message. It replies with **your chat ID**. Paste it after `TELEGRAM_ALLOWED_CHAT_ID=`, save, Turn off and start again.

Only your chat ID can use the bot. `/new` starts a fresh conversation, `/memory` shows what it remembers.
Only one computer may run the bot at a time: Telegram gives each message to one poller.
**While the PC is off:** Telegram keeps your messages for 24 hours. When you start the Secretary it answers each one,
saying when you sent it.

## 3. Google Calendar and Gmail

You need a Google app key (OAuth Client ID and secret). How to make one: [README.md](README.md#google-calendar-and-gmail-optional).

1. Open http://localhost:5679 and sign in to n8n (the owner account you made during install).
2. **Overview → Credentials → Google Calendar account**: paste the Client ID and secret, click **Sign in with Google**, allow access.
   Do the same for **Gmail account**.
   The key's redirect address must be `http://localhost:5679/rest/oauth2-credential/callback`.
3. Double-click **enable-google-jobs.bat** (turns on event reminders and important-email alerts).

The Google app is in **Testing** mode, so Google signs you out every 7 days (sign in again in n8n), unless you publish the app
(Audience → Publish app; you'll see an "unverified app" warning you can click through).

What it may do: **read and add** calendar events (no editing or deleting), **read, search and write drafts** in Gmail. It has
**no send-email tool**, so you always press Send yourself.

**Never re-import `credentials/credentials.json`**: it would replace your Google sign-in with empty placeholders.

## 4. Canvas

In `.env`: `CANVAS_BASE_URL=https://yourschool.instructure.com`, then either
`CANVAS_TOKEN=` (Account → Settings → + New Access Token; full features) or `CANVAS_ICS_URL=` (Calendar → Calendar Feed;
due dates only). Turn off and start again. Existing announcements and grades are marked "already seen" the first time.

Try: *"what's due this week?"*, *"what's CS 61B about?"* (reads and summarizes the syllabus, a few minutes the first time),
*"what's my grade in Chem?"*

---

## Chatting

Type in the chat window or on Telegram (they share one conversation). The progress card shows each real step
("📅 Checked your calendar", "📚 Searched your sources") and a timer.

- **Everyday requests** go to the fast model (`qwen3.5:9b`): usually **5–15 s**.
- **Trips, flights, plans, "compare…"** go to the research model (`qwen3:14b`): about **40–90 s**, plus ~12 s to swap models.
- Start with **`research:`** to force the research model, **`quick:`** to force the fast one,
  **`sources:`** to answer only from your own sources.
- Dates like "next Thursday", "this Friday", "tomorrow" are worked out by the computer, not guessed by the model.
- **No fake confirmations:** after each reply the helper checks that the tools it claims to have used really ran. If not, it retries
  once, and otherwise tells you it didn't happen. Calendar events are only added when you ask for one (or "remind me at ...").
- **New conversation** (top right) clears the recent chat; memories, notes and to-dos stay.
- **Sensitive academic topics** (etymology of slurs, anatomy, sexuality, drugs, crime, extremism, history...) are answered factually:
  every model is told you're an adult university student doing research. Phrase it as a question ("where does the word X come
  from?") for best results. Only step-by-step help for seriously hurting people is declined.

**Sidebar:** to-dos (✓ done), what it remembers about you (✕ forget), research briefs (click to open),
applications, notes.

## Memory

- **About me (permanent):** facts YOU write on the **About me** page (button in the chat header and the Secretary window), or add a
  line with *"always remember: ..."*. Sent with every request before anything else; the secretary never changes or deletes it.
- **Recent conversation:** the last 60–80 messages (older ones drop off 20 at a time, which keeps replies fast).
- **Lasting facts** (school, major, preferences, people, goals): saved automatically after you mention them. Kept until you remove them.
- **Short-term facts** (this week's exam, an appointment, what you're busy with): saved with an "until" date and deleted about a
  week after it. Shown as "(until 2026-12-10)".
- Never saved: passwords, card/account/ID numbers, medical details. See or delete memories in the sidebar, `/memory`, or "forget #3".

## Research desk (research while you write)

1. Highlight text anywhere (Google Docs, Notepad, a PDF...) and press **Ctrl+Alt+R**. Or click **Research...** in the Secretary window.
2. Add a focus if you want, pick **Sources and evidence / Evidence for a claim / Counter-arguments / Statistics and data /
   Background overview**, press **Enter**.
3. Keep working. About **4 minutes** later a **"Research brief ready"** popup appears: **Open document**, **Open PDF**, **Open folder**.

It searches five scholarly databases (Crossref, OpenAlex, PubMed, Europe PMC, Semantic Scholar) plus the web, reads up to 8 sources
(full text when it's free, otherwise the abstract), and writes: summary, key findings by theme, conflicting evidence, gaps and next
searches, and an **APA 7 annotated bibliography** with in-text citations like (Smith et al., 2023).
Quotes are **matched word for word** against the source; anything it couldn't match is marked *(paraphrase)*. Always open the source before citing.

**The brief document** (its own window, laid out like a paper):
- Under each key finding: **Dig deeper**, **Newer sources** (2022+), **Counter-evidence**.
- Under each source: **Read the full paper** (re-reads it for more findings), **Remove this source**.
- At the bottom: **Ask the research desk**, e.g. "focus on high school students", "3 more peer-reviewed sources", "US data only".
- Each of these makes a **new version** (v2, v3...) of the same brief with a "What's new" box; old versions stay in the version menu.
  A follow-up takes about 4 minutes and the document switches to the new version by itself.
- Every version is saved as Markdown and as a **PDF** in `Documents\Secretary Research` (the PDF is printed by the Secretary app,
  so it needs the app running).

Briefs run one at a time; extra requests wait in line. Chat messages go first.

**Progress:** after Ctrl+Alt+R a small corner notice offers **Watch progress** (a page with a bar, the current step, the stages and a timer;
it turns into the document when done). The Secretary window shows a bar too (**Watch** opens the page). Follow-ups show a bar under the
document's top bar ("Version 2: Reading source 3 of 4 · 52% · 1:40").

## Texts (Phone Link, with your YES every time)

- **Any number works, saved or not:** *"text 925-555-1234 hey, are you coming tonight?"* or *"Text - 9255550142 - what's up"*.
  Number + message (and *"text Mom: ..."*, *"message Mom that ..."*) are read without AI, so the message is sent **word for word**.
- Save a number to use a name: *"Mom's number is 555-123-4567"* (stored only on this PC, in `data\contacts.json`). A saved number is
  never replaced unless you say *"Mom's new number is ..."*. "Text her/him/them ..." means the person of your last draft.
- **Contacts page** (Secretary app > Contacts, or the Contacts button in chat): type in numbers you text a lot, plus other
  names the same person answers to (Dad, Pops). In chat: *"Dad's number is ..."*, *"save 408-555-0199 as Max"*, *"save that
  last number as Sam"*, *"delete contact Max"*, *"show my contacts"*. These are handled exactly, without the AI.
- **Anything else is read by the general AI with your recent chat as context** (slower, a few seconds): *"shoot a text to
  925 555 0142 and tell him the game starts at 7"*, *"let Sam know I'm running late"*, *"tell him I'm outside"*, *"same
  thing to that number"*. Code then checks the result: the number has to come from your message, the chat or a saved contact
  that you named. It never guesses (*"text my mom"* with no "Mom" saved gets a question back). You always see the exact text and
  reply YES before anything is sent. If the AI decides the message wasn't about texting, the normal assistant answers it.
- *"Text Mom I'm running 10 minutes late"* → it shows the draft: "📱 To Mom: ... Send it with Phone Link? Reply YES (or NO)".
  *"send it"* / *"use Phone Link"* right after a draft also sends that exact draft.
  Reply **YES** (chat or Telegram) and the Secretary app sends it through **Phone Link** on this PC (your paired phone, your number).
  You get "✅ Sent to Mom". Anything other than yes cancels it; the question expires after an hour.
- Phone Link sending needs the **Secretary app running** (it drives Phone Link). If it isn't, or sending fails, you get the text on
  Telegram in a grey box instead: tap to copy, paste in Messages, Send.
- Safety: the sender types only when Phone Link's own To box has focus, checks the recipient and the exact text before pressing Send,
  and confirms the message left. *"what contacts do you have?"*, *"delete Mom's number"*.

## Voice

- **Telegram voice messages** are transcribed on this PC (Whisper, about real-time: a 10 s message takes ~8 s) and answered like typed text.
- **Chat window:** 🎤 dictates into the message box (click, talk, click again); **🎙 Note** records a voice note.
- **Voice notes:** start a voice message with *"note to self ..."* or use 🎙 Note: you get organized notes (title, summary, key points,
  action items) in `Documents\Secretary Notes`, searchable with *ask your sources*. It offers to add the action items as to-dos (reply YES).

## Photos (Telegram) and your screen (Ctrl+Alt+V)

- **Flyer / poster / invite** → "Add it to your calendar? Reply YES".
- **Receipt** → logged as an expense with this month's total ("delete expense #N" to undo).
- **Homework problem** → explained and solved step by step. **Whiteboard / slide / handwritten page** → notes in `Documents\Secretary Notes`.
- Add a **caption** to ask something specific ("what's this plant?").
- **Ctrl+Alt+V** anywhere: a window explains what's on your screen (an error, a chart, a slide). Type a follow-up question and press Ask.
  The screenshot goes only to the AI on this PC and isn't saved.

## Quick hotkeys (any highlighted text)

| Keys | Does |
|---|---|
| **Ctrl+Alt+S** | Summarize: 3–6 bullets and a takeaway |
| **Ctrl+Alt+E** | Explain simply, with an example |
| **Ctrl+Alt+D** | Define the key terms |
| **Ctrl+Alt+R** | Research desk (above) |

A small window shows the answer (about 5–20 s) with **Copy** and **Research this**. If another program already uses one of these
shortcuts, the Secretary window says so.

## Ask your own sources

The secretary keeps a searchable library of (1) every source from your research briefs and (2) files you put in
`Documents\Secretary Library` (PDF, Word .docx, .txt, .md; it re-scans every 2 minutes). Ask naturally:
*"what did my sources say about gender differences?"*, or start with **`sources:`**. Answers cite your sources with links.
It's keyword search: use the words your sources would use ("melatonin", not "sleep hormone").

## Applications

Tell it in chat: *"I'm applying to Acme Robotics for the data analyst internship, deadline Dec 20"*,
*"I submitted the Acme application"*, *"I have an interview with Acme on the 15th"*, *"what applications do I have?"*.
Statuses: interested, applying, applied, interview, offer, accepted, rejected, withdrawn.
You get reminders **7, 2 and 1 day(s) before a deadline** (and on the day) while you haven't applied, and deadlines appear in check-ins.

## Your data, Features and backups

- **Features** (chat header, Secretary window): every feature with examples. Look-up examples send to chat; examples with <...> copy.
- **Your data**: everything stored, with View, Delete per item type, **Export everything (.zip)** and **Delete everything** (type DELETE).
  Settings (.env), your Google sign-in, the models and your library files are kept.
- **Encrypted backups** of data, .env, research briefs, notes and library: on **Turn off**, and at start if the last one is over 24 h old
  (or **Back up now**). Saved in `Documents\Secretary Backups`, newest 14 kept. AES-256 with your backup password (set once; Windows locks
  it to your account). **Write the password down**: without it backups can't be opened.
  Restore: `powershell -ExecutionPolicy Bypass -File tools\restore_backup.ps1` (unpacks into a folder; nothing live is overwritten).
  Backups are on the same drive as your data: they protect against mistakes, not a dead drive.

## What runs when (your time zone)

| Job | When |
|---|---|
| **Morning briefing**: weather (the places in `WEATHER_PLACES`), schedule, free time, Canvas, email, to-dos, applications, top 3 | 9:00 AM |
| **Afternoon nudge** | 2:00 PM |
| **Evening wrap-up** | 9:00 PM |
| **Week preview** | Sunday 6:00 PM |
| **Event reminders** | 1 hour and 30 min before each calendar event |
| **Timed reminders** ("remind me at 5 PM to call mom") | at that time, as a Telegram 🔔, plus a "🔔" event in Google Calendar |
| Canvas alerts / important email alerts | every 30 min / every 10 min |
| Application deadline reminders | 7, 2, 1 day(s) before and on the day |

**Quiet hours, 11 PM – 8 AM:** messages are held until 8 AM, except reminders you set yourself and reminders for events during quiet hours.
Change with `QUIET_START=23` / `QUIET_END=8` in `.env`. Weather cities: `WEATHER_PLACES=`.

**When the PC was off:** jobs only run while the Secretary runs. When you start it:
- **one catch-up briefing** for the most recent missed check-in (if it was less than 12 hours ago),
- reminders that came due are sent, marked "while I was off" (and the 🔔 Google Calendar events reach your phone even with the PC off),
- Telegram messages you sent are answered,
- Canvas and email alerts check right away, unfinished research briefs continue.

**Test a check-in now:**
```powershell
Invoke-RestMethod -Method Post http://localhost:5679/webhook/secretary-checkin -Body '{"kind":"morning"}' -ContentType 'application/json'
```
(`kind`: `morning`, `afternoon`, `evening` or `week`.)

## Models and speed (reference PC: RTX 2060 6 GB + GTX 1660 6 GB)

| Model | Used for | Where it runs | Speed |
|---|---|---|---|
| `qwen3.5-9b-gpu` (qwen3.5:9b, all layers on GPU) | chat, tools, check-ins, email judge, memory, quick hotkeys, ask-your-sources | 100% on both GPUs, 64K context | ~31 tokens/s; replies 5–15 s |
| `qwen3-14b-gpu` (qwen3:14b, all layers on GPU) | research route, Research desk | 100% on both GPUs, 12K context | ~22 tokens/s; research reply ~40–90 s, brief ~4 min |
| `qwen3:14b` | syllabus summaries (needs a bigger context) | GPUs + some CPU | a few minutes, once per class |

Only one model fits in GPU memory at a time; switching between the fast and research model takes about 12–15 s.

## Testing checklist

**Automatic (1 click):** **Self-test** in the Secretary window (or `py tools\selftest.py`; `--full` adds the research model and a Phone
Link dry run). About 2 minutes. It checks models and GPUs, Docker, n8n workflows, security (local-only ports), Telegram (no message),
search, every page, the date/claim/catch-up/text-parser logic, chat lookups (to-dos, calendar, Gmail, Canvas), ask-your-sources, quick
hotkeys, vision, voice, the research queue, your-data export, backups (decrypts the newest one) and the app's hotkeys.
**It sends nothing and changes nothing.** Report: `selftest-report.md`.

**By hand (needs you, the phone or a real send):**

| ✓ | Test | Expected |
|---|---|---|
| ☐ | Message the bot on Telegram: "what's on my calendar tomorrow?" | Progress message, then the answer (about 10-20 s) |
| ☐ | Telegram **voice message**: "what's due this week" | "🎤 ..." transcript, then the answer |
| ☐ | Telegram voice: "note to self, buy shampoo and call the bank Friday" | Organized note + "Add them as to-dos? Reply YES" |
| ☐ | Telegram **photo** of a flyer / a receipt / a homework problem | Calendar question / expense logged / step-by-step explanation |
| ☐ | Highlight text, press **Ctrl+Alt+S**, **E**, **D**, **R**; anywhere press **Ctrl+Alt+V** | Each opens its window; R gives the corner notice with Watch progress |
| ☐ | "text <your own number>: secretary test", reply YES | Phone Link sends it, "✅ Sent" |
| ☐ | "remind me in 5 minutes to stretch" (give the clock time) | Telegram 🔔 on time + calendar event |
| ☐ | Research desk: highlight a sentence, Ctrl+Alt+R → open the brief → **Dig deeper** | v2 with "What's new"; PDF opens |
| ☐ | Drop a PDF in `Documents\Secretary Library`, wait 2 min, ask "sources: ..." | Answer cites that PDF |
| ☐ | Set the backup password, click **Back up now**, run `tools\restore_backup.ps1` | A `.ssbak` file; restore unpacks it |
| ☐ | **Turn off**, wait past a check-in time, start again | One "⏰ I was off ..." catch-up |
| ☐ | Taskbar pin and Start menu search "Secretary" both start it | Opens the same app (one copy) |
| ☐ | Calendar event 1 h away | Telegram reminder 1 h and 30 min before |

## Troubleshooting

- **Red dot / "The secretary isn't answering":** click **Turn off**, then start **Secretary** again.
- **A reply never comes (progress card runs for many minutes):** Ollama is stuck. Turn off and start again
  (or right-click the Ollama tray icon → Quit, then start Secretary).
- **"fetch failed" in n8n:** Ollama isn't running. Starting **Secretary** starts it.
- **After changing `.env`:** Turn off, start again. **After changing models, `tools/build_workflows.py` or `helper/` code:**
  run `deploy.bat` (rebuilds and reloads everything).
- **See exactly what the AI did:** n8n (http://localhost:5679) → a workflow → **Executions**.
- **Helper log** (Telegram, Canvas, research desk, library): `docker compose logs helper --tail 50`
- **Test chat without the app:** `powershell -File tools\test_chat.ps1 "what's on my to-do list?"`
- **No PDF for a brief:** the Secretary app prints PDFs; start it from the shortcut (not start.bat). The document and Markdown always work.

## Files

```
tools\secretary_app.pyw     the Secretary Windows app (start/stop, hotkeys, popups, PDF printing)
tools\build_workflows.py    generates the n8n workflows (models, contexts, prompts, chat tools)
helper\helper.py            Telegram, desktop chat, notes, memory, Canvas, Research desk, library, applications
helper\dashboard.html       the chat window
ollama\Modelfile.*          the two "all on GPU" model variants
docker-compose.yml          n8n, SearXNG (search), helper
.env                        your private settings
data\                       notes, memories, conversations, contacts, briefs, applications
```

If you edit workflows visually in n8n, don't re-run `build_workflows.py` and re-import, because that overwrites your edits.
