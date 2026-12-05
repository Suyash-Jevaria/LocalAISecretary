# Local Secretary

A private AI secretary that runs entirely on your own Windows PC. It chats with you in a desktop window and on Telegram,
reads your Google Calendar, Gmail and Canvas, keeps your notes, to-dos and reminders, researches topics for your papers in
the background, and sends texts from your phone through Phone Link, always after you say YES.

The AI models run locally in [Ollama](https://ollama.com) on your graphics card(s). Your messages, notes and documents
stay on your PC and are not sent to an AI company.

**Built by Suyash Jevaria.**

---

## What it does

| | |
|---|---|
| **Chat** | Desktop chat window + Telegram bot. It remembers the last 60–80 messages, facts you tell it, and an "About me" page you write. |
| **Calendar and email** | Reads and adds Google Calendar events, searches and reads Gmail, writes Gmail **drafts** (it can't send email). |
| **Canvas** | Due dates, announcements, grades and syllabus summaries (read-only). |
| **Check-ins** | Morning briefing (weather, schedule, due dates, email, to-dos), afternoon nudge, evening wrap-up, weekly preview. Quiet hours 11 PM–8 AM. |
| **Reminders** | "Remind me at 5 PM to call mom" goes to Telegram and adds a 🔔 calendar event. Event reminders 1 h and 30 min before. |
| **Research desk** | Highlight text anywhere and press **Ctrl+Alt+R**. It searches academic databases and the web, reads the sources, and writes a brief with exact quotes and APA references (Markdown + PDF). Follow-ups: dig deeper, newer sources, counter-evidence. |
| **Quick hotkeys** | On highlighted text: **Ctrl+Alt+S** summarize, **E** explain, **D** define. **Ctrl+Alt+V** explains what's on your screen. |
| **Ask your sources** | `sources: ...` answers only from your briefs and the files in your library folder, with citations. |
| **Texts** | "Text Mom: on my way" drafts the text, shows it to you exactly, and sends it through Windows **Phone Link** after you reply YES. Includes a Contacts page. |
| **Voice and photos** | Telegram voice messages are transcribed on your PC (Whisper). "Note to self..." makes an organized voice note. Photos of flyers, receipts or homework get the right action. |
| **Applications** | Job/program tracker with deadline reminders. |
| **Your data** | One page to view, export or delete everything it stores. Encrypted backups (AES-256) when you turn it off. |
| **Self-test** | One click checks about 30 things (models, GPUs, workflows, security, every feature) without sending or changing anything. |

The full list, with examples, is on the app's **Features** page and in [GUIDE.md](GUIDE.md).

## How it works

```
 Telegram / desktop chat / hotkeys
               │
               ▼
   helper (Python, port 8090)  ── fast paths: texts, contacts, YES/NO approvals, voice, photos, research desk
               │
               ▼
   n8n workflows (port 5679)   ── AI agent with 11 tools: calendar, Gmail, notes, Canvas, web search, ...
               │                   + scheduled jobs: check-ins, Canvas alerts, email alerts, event reminders
               ▼
   Ollama on the GPU(s)        ── qwen3.5 9B (everyday, 64K context) · qwen3 14B (research, 12K context)
   SearXNG (port 8888)         ── private web + academic search
```

- **Windows app** (`tools/secretary_app.pyw`, Python standard library only): starts and stops everything, global hotkeys,
  popups, PDF printing, Phone Link sending, encrypted backups.
- **Docker** runs n8n, SearXNG and the helper. All ports listen on `127.0.0.1` only, so nothing is reachable from your network.
- **Workflows are generated** by `tools/build_workflows.py` from your `.env`, so models and prompts are changed in code, not by
  hand-editing workflow JSON.

**Safety rules built into the code:** Gmail is drafts only. The calendar can be read and added to, but not edited or deleted. Canvas is
read-only. Every text needs your YES. A phone number must come from you or your contacts, never from the AI. Replies that claim an action
no tool performed are caught and retried.

## Requirements

- **Windows 11** (Windows 10 should work but isn't tested)
- **NVIDIA GPU(s) with about 12 GB of VRAM in total** for the default models (tested on an RTX 2060 6 GB + GTX 1660 6 GB).
  With less VRAM, use smaller models (see [Changing models](#changing-models)).
- 16 GB RAM, about 25 GB of free disk space
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (WSL 2; turn on virtualization, SVM or VT-x, in the BIOS)
- [Ollama](https://ollama.com/download) for Windows
- [Python 3](https://www.python.org/downloads/) (for the Windows app and setup scripts; no extra packages)
- Optional: a Telegram account, a Google account, Canvas, and Phone Link paired with your phone

## Install

1. **Get the code.** Clone or download this repo, for example into `Documents\LocalSecretary`. The app creates the folders
   `Secretary Library`, `Secretary Research` and `Secretary Notes` next to it.

2. **Set up Ollama** (PowerShell). These settings let both models fit on the GPU(s):
   ```powershell
   setx OLLAMA_FLASH_ATTENTION 1
   setx OLLAMA_KV_CACHE_TYPE q8_0
   setx OLLAMA_NUM_PARALLEL 1
   ```
   Quit Ollama from the tray and start it again. Then download the models and build the "all on GPU" versions (from the repo folder):
   ```powershell
   ollama pull qwen3.5:9b
   ollama pull qwen3:14b
   ollama create qwen3.5-9b-gpu -f ollama\Modelfile.fast
   ollama create qwen3-14b-gpu -f ollama\Modelfile.research
   ```

3. **Settings.** Copy `.env.example` to `.env` and set at least `TIMEZONE`. Optional: `WEATHER_PLACES`, `HOME_AIRPORTS`.
   Telegram, Canvas and Google come later. **Never commit or share `.env`.** It's already in `.gitignore`.

4. **First start.** Double-click `start.bat`. It starts Docker Desktop and the containers, and creates a random search key in `.env`.

5. **n8n account.** Open http://localhost:5679 and create the owner account (it stays on your PC).

6. **Load the workflows.** Import the credential placeholders **once**, then build and load the workflows:
   ```powershell
   py -3 tools\build_workflows.py
   docker compose exec -T n8n n8n import:credentials --input=/import/credentials/credentials.json
   ```
   Then double-click `deploy.bat`.
   > Import the credentials only on a fresh install. Running it again replaces your Google sign-in with empty placeholders.

7. **Shortcuts.** Creates **Secretary** on the desktop and in the Start menu:
   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\install_shortcuts.ps1
   ```
   Start the app from there from now on. **Turn off** in its window stops everything and frees the GPUs.

8. **Check it.** Click **Self-test** in the Secretary window, or run `py tools\selftest.py`.

### Telegram (optional)
Message **@BotFather** → `/newbot` → copy the token into `TELEGRAM_BOT_TOKEN` in `.env`. Restart, message your bot, and it replies
with your chat ID. Put that in `TELEGRAM_ALLOWED_CHAT_ID` and restart. Only that chat can use the bot.

### Google Calendar and Gmail (optional)
1. In [Google Cloud Console](https://console.cloud.google.com/), create a project and enable the **Gmail API** and **Google Calendar API**.
2. **OAuth consent screen**: External, add yourself as a test user.
3. **Credentials → Create OAuth client ID → Web application**, with the redirect URI
   `http://localhost:5679/rest/oauth2-credential/callback`.
4. In n8n → **Credentials**, open *Google Calendar account* and *Gmail account*, paste the Client ID and secret, and click **Sign in with Google**.

### Canvas (optional)
Set `CANVAS_BASE_URL` (e.g. `https://yourschool.instructure.com`) and either `CANVAS_TOKEN` (Account → Settings → New Access
Token) or `CANVAS_ICS_URL` (Calendar → Calendar Feed, due dates only).

### Texts through Phone Link (optional)
Pair your phone in the Windows **Phone Link** app. The Secretary app does the sending, so keep it running.

## Changing models

Set `FAST_MODEL` / `RESEARCH_MODEL` in `.env`, then run `deploy.bat`. For a smaller GPU, try `qwen3.5:4b` or `qwen3:8b`.
If you change the context sizes, `FAST_CTX` and `RESEARCH_CTX` must match in `tools/build_workflows.py` and `helper/helper.py`.
Speed measurements and the reasons behind the defaults are in [HANDOFF.md](HANDOFF.md).

## Project layout

```
start.bat / stop.bat        start or stop everything without the app
deploy.bat                  rebuild workflows + helper and load them (after changing models, settings or code)
docker-compose.yml          n8n, SearXNG, helper
.env.example                settings template (copy to .env)
helper/helper.py            Telegram, chat, memory, texts, voice, photos, research desk, pages and API
helper/dashboard.html       the chat window
tools/build_workflows.py    generates the n8n workflows (models, prompts, tools, schedules)
tools/secretary_app.pyw     the Windows app (start/stop, hotkeys, popups, PDFs, Phone Link, backups)
tools/selftest.py           automated read-only checks
tools/phonelink_send.ps1    sends one approved text through Phone Link (UI Automation)
tools/backup_crypto.ps1     encrypted backups; restore_backup.ps1 unpacks one
tools/install_shortcuts.ps1 desktop + Start menu shortcuts
ollama/Modelfile.*          the "all layers on GPU" model variants
searxng/settings.yml        private search engine settings
GUIDE.md                    user guide: every feature, schedules, testing checklist, troubleshooting
HANDOFF.md                  developer notes: design decisions, measurements, gotchas
```

Private and generated files (`.env`, `data/`, `credentials/`, `workflows/`, `models/`) are kept out of git by `.gitignore`.

## Privacy and security

- AI runs locally. The only outside connections are the services you turn on (Telegram, Google, Canvas), web search through your own
  SearXNG, and weather from Open-Meteo.
- Ports are bound to `127.0.0.1`. The self-test checks this.
- Keys live only in `.env`. Contacts, notes and conversations live in `data/` on your PC.
- Backups are encrypted with a password that Windows locks to your account (DPAPI).

## License

[GNU General Public License v3.0](LICENSE). You may use, change and share this project. If you share a modified version, it must
also be under GPL-3.0, with its source code available.

## Credits

**Built by Suyash Jevaria.**

Developed partly with Claude (Anthropic) as an AI coding partner. Uses [n8n](https://n8n.io), [Ollama](https://ollama.com),
[Qwen](https://github.com/QwenLM) models, [SearXNG](https://github.com/searxng/searxng),
[faster-whisper](https://github.com/SYSTRAN/faster-whisper) and [pypdf](https://github.com/py-pdf/pypdf).
