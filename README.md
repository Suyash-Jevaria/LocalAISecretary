# Secretary (v2)

A private AI secretary for Windows, in one app. It replaces the old Local Secretary (Docker, n8n and Ollama, on `main`).
The AI model runs on your own PC through llama.cpp. Your messages, notes and documents stay on the PC.

## What it does

| | |
|---|---|
| **Chat** | A desktop chat window plus a Telegram bot, sharing one conversation. It remembers facts you tell it, plus an About me page you write. |
| **Calendar and Gmail** | Reads your calendar and mail. Adding, changing or deleting events, and Gmail send, drafts, archive, trash and mark read, all wait for your Approve click (a hard lock in code). Before you approve an email, you see exactly who it goes to, the subject and the full text. |
| **Canvas** | Due dates, announcements, grades and syllabus summaries (read-only). Connect or check it with the **Canvas** button. |
| **To-dos and reminders** | Reminders go to Telegram. Check-ins at 9 AM and 9 PM. Event reminders before each event. Quiet hours 11 PM–8 AM. |
| **Web** | Searches the web and reads pages. If DuckDuckGo blocks it, it falls back to a headless Firefox. It never gets around CAPTCHAs. |
| **Research desk** | Highlight text and press **Ctrl+Alt+R**. It runs a background brief with sources, quotes and APA references (Markdown + PDF), with a progress bar and follow-up versions. |
| **Quick hotkeys** | On highlighted text: **Ctrl+Alt+S** summarize, **E** explain, **D** define. Each has follow-up questions, Copy and Research this. |
| **Texts** | Drafts a text and sends it through Windows **Phone Link** only after your YES. Includes saved contacts. |
| **My sources** | Answers from your briefs and the files in `Documents\Secretary Library`. |

## Requirements

- Windows 10/11, Python 3.12+ (the code uses the standard library, plus `pypdf` for reading PDFs), and Google Chrome (used for the app window and PDF printing).
- An NVIDIA GPU, or two. It was built on an RTX 2060 6 GB + GTX 1660 6 GB with 16 GB RAM.
- A llama.cpp CUDA build and a GGUF model. Neither is in this repo, because both are too big.

## Install

1. Put a llama.cpp CUDA build in `ai\llama\` and rename `llama-server.exe` to `Secretary AI.exe`.
2. Put the model in `ai\model\`. Check the file names and the `LLAMA_ARGS` settings in `app\config.py` and adjust them to your model and GPUs.
3. `py -m pip install pypdf`
4. Double-click `Secretary.pyw`.

**Keys** are stored in an encrypted vault (`data\vault.bin`, Windows DPAPI: only your Windows account can open it). They never go in a file in this folder.
- **Google:** connect from the app and sign in. You need your own OAuth client.
- **Canvas:** press **Canvas** in the window, enter your school's Canvas address and an access token
  (Canvas → Account → Settings → + New Access Token), then **Save & test**. A token is saved only if Canvas accepts it.
- **Telegram:** add it once from PowerShell in this folder:
  ```powershell
  py -I -c "import sys; sys.path.insert(0,'.'); from app import vault; vault.put('telegram', {'token': 'BOT_TOKEN', 'chat': 'YOUR_CHAT_ID'})"
  ```

## Safety rules (in code, not in the prompt)

- Calendar changes, Gmail changes and texts each need your Approve click, in the app or on Telegram. `tests\safety.py` checks this.
- An email is sent only after you approve that exact email. Anything that tries to send without your approval is refused. Canvas is read-only.
- A phone number must come from you or your contacts, never from the AI.

## Files

```
Secretary.pyw        start here (no console window)
app\                 server, chat agent, tools, research desk, hotkeys, Telegram, Google, Canvas, schedule, UI
tools\               Phone Link sender
tests\               safety.py (approval lock), smoke.py (end-to-end)
TESTING.md           checklist to test every feature by hand
migrate.py           one-time import from the old Local Secretary
```
