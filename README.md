<p align="center"><img src="docs/img/logo.png" alt="Orbitary logo: a black hole with a ring of gold light" width="128"></p>

<h1 align="center">Give your local AI a job</h1>

<p align="center"><b>Orbitary is an open source agent harness that turns a local AI model into your personal assistant.</b><br>It handles your calendar, email, classes, people, research, reminders and to-dos, all from your own graphics card.<br>No AI account, no subscription. It notices things for you, and <b>asks before it changes your calendar or sends anything</b>.</p>

<p align="center"><b><a href="../../releases/latest/download/Orbitary-Setup.exe">Download</a></b> · <a href="#install">Install</a> · <a href="#everything-it-does">Everything it does</a> · <a href="docs/FEATURES.md">Features with pictures</a> · <a href="docs/GUIDE.md">Guide</a></p>

https://github.com/user-attachments/assets/7e43dcb5-d4e6-4222-b816-fcc84a9f27d8

**Version 5.1** · Windows 10/11 · best with one NVIDIA card with 6 GB or more, or two · GPL-3.0<br>
**Light:** 8 GB of RAM, 3.5 GB download · **Full:** 16 GB of RAM, 24 GB download

<img src="docs/img/home.png" alt="Home: a black hole with your pages orbiting it, and what needs you today. Made-up data." width="100%">

## What a day with it looks like

- **Morning:** a 9 AM briefing with your events, deadlines, to-dos and the weather.
- **A friend writes "free this week after 3?"** It finds three times that fit your calendar and habits, and writes the reply. One click books it.
- **A professor emails about tomorrow.** It flags the email as urgent and pings you, on your phone too.
- **An assignment is due on Canvas.** It reminds you before it's late, and shows it with your other deadlines.
- **You meet someone at an event.** Tell it once. It remembers who they are and when to follow up.
- **You're stuck on a question.** Drag a box around it and get the answer with the steps.
- **You need sources.** It searches the web and writes a brief with APA references while you keep working.
- **Evening:** a 9 PM wrap-up of what's left and what's tomorrow.

## Everything it does

| | |
|---|---|
| **Autopilot** | Reads the window you're using and spots meeting requests, events, deadlines, promises and new people. Each one becomes a card you can say yes or no to |
| **Home** | Everything that needs you on one page: what's urgent, what's next, deadlines and to-dos |
| **Chat** | Ask anything. It answers from your calendar, email, Canvas, files, notes, people, old chats and the web |
| **Calendar** | Finds free times, understands time zones, and adds events after you approve |
| **Email** | Sorts Gmail, flags what's urgent, drafts replies in your writing style, sums up your day, and finds promos to clear out |
| **Canvas** | Due dates, grades, announcements and syllabus summaries, with alerts before work is late |
| **People** | Who you met, where, what you talked about, birthdays and follow-ups. Reads business cards too |
| **Meeting prep** | Who's coming, your recent emails with them, when to leave, and a Join button |
| **Research** | Briefs with sources and APA references, saved as Markdown and PDF |
| **Screen Solve** | Drag a box around any question on your screen for the answer and the steps |
| **Track** | Time at your computer, a deadline radar, and subscriptions with a reminder before they renew |
| **Habits** | Learns when you study, meet and work out, and only uses the habits you keep |
| **Reminders** | To-dos, events, a morning briefing, an evening wrap-up, and quiet hours at night |
| **Library and memory** | Answers from your PDFs, Word files and notes, and remembers what you tell it |
| **Shortcuts in any app** | Highlight text to summarize, explain, define or research it, make an event, or draft a reply. Hold **Alt+`** for the shortcut wheel |
| **Your phone** | Chat, get alerts and approve things through Telegram. Send texts through Phone Link after you approve |

[See it all with pictures](docs/FEATURES.md)

<img src="docs/img/autopilot.png" alt="One click puts a meeting on the calendar. Made-up data." width="100%">

## An agent harness for your local AI

A local AI model can answer questions. On its own, it doesn't know your calendar, notice a plan in your messages, or remember who you met last week.

An agent harness is the software around the model that lets it get things done. Orbitary runs on your PC and gives your model:

- **Tools:** 11 of them, including your calendar, Gmail, Canvas, web search, research and texting. It picks a tool, reads the result and keeps going until it has an answer.
- **Memory:** your notes, people, files and every past chat.
- **Eyes and ears:** Autopilot spots things on your screen, and Telegram reaches you on your phone.
- **Limits:** a lock in the code stops it changing your calendar or sending anything until you approve.

**The model plugs in.** Choose **Full** or **Light** in Setup and switch whenever you like. Your chats, people and connections stay. If you write code, you can add another GGUF model in `app/engine.py`.

**You bring the PC. Orbitary gives the model a job.**

## Canvas for students

Connect your school's Canvas in **Settings → Canvas** with your school's address and an access token.

- **See it with everything else:** assignments show up on Home and in the deadline radar, next to your calendar.
- **Ask about it:** "What's due this week?", "What's my grade in Biology?", "What does the syllabus say about late work?"
- **Get warned:** Telegram alerts when unsubmitted work is due in about a day, and again under 3 hours. New grades and announcements too.
- **Read-only:** Orbitary can't submit or change anything in Canvas. Your token is encrypted on your PC.

<img src="docs/img/chat.png" alt="Asking what's due this week. The answer comes from Canvas and the calendar. Sample answer with made-up data." width="100%">

## Install

One file. Python and everything else the app needs is inside.

1. **[Download Orbitary-Setup.exe](../../releases/latest/download/Orbitary-Setup.exe)** and open it. It installs to `Documents\Orbitary`, puts **Orbitary** on your desktop and opens it. If Windows shows a blue warning, press **More info**, then **Run anyway**. It appears because the file is new and unsigned.
2. **Pick a model and press Download.** The AI engine comes with it. You can try the app with made-up data while you wait. If you close Orbitary or the internet drops, the download carries on where it stopped.

The first start takes a few minutes, because the AI reads its instructions once. Later starts are much quicker.

**Updating:** Orbitary tells you when there's a new version. Press **Update** in **Settings**. Your AI, chats and settings stay. From version 5.0, open the new `Orbitary-Setup.exe` once: it finds your Orbitary and updates it.

If OneDrive backs up your Documents, Orbitary goes to `Orbitary` in your user folder instead, so OneDrive doesn't try to upload the AI. **Settings > Setup** shows the folder.

| Model | Download, engine included | RAM | Best for |
|---|---|---|---|
| **Full:** Qwen4 35B, 2.6-bit | 24 GB | 16 GB | Best answers. What the app was built with |
| **Light:** Qwen3.5 4B | 3.5 GB | 8 GB | Smaller PCs. Makes more mistakes |

Google, Telegram and Canvas are optional. Setup walks you through Google and Telegram, and Canvas is in Settings.

### Will it run on my PC?

- **One NVIDIA card with 6 GB or more:** yes. It picks its settings for your card, and asks for less memory by itself if something doesn't fit.
- **Two NVIDIA cards with 6 GB or more each:** yes. Full uses both together, which is the setup it was built on. If they can't load it together, it falls back to one. A card with 10 GB or more has enough room alone, so it's used by itself.
- **An NVIDIA card with 4 GB:** yes. Full works with 32 GB of RAM, slower than on a bigger card. With less RAM, pick Light.
- **No NVIDIA card:** it uses Intel or AMD graphics, or the processor alone. Answers are slow, so start with Light.
- **Not supported:** Mac and Linux.

You also need Windows 10 or 11, and for NVIDIA cards a driver from 2024 or later. Setup checks your PC before you download anything big.

**Prefer to see the code run?** [Download the ZIP](../../archive/refs/heads/main.zip), extract it and double-click `Install.bat`.

**Just looking?** Run `Install.bat --demo` in Orbitary's folder to open the whole app with made-up data. It needs no graphics card, accounts or AI download.

## How it works

```mermaid
flowchart LR
  S[Your screen] -->|text only| A[Autopilot]
  G[Calendar, Gmail and Canvas] -->|read| Q
  A --> Q[Qwen on your PC]
  C[Chat or Telegram] --> Q
  Q -->|can only prepare a change| P{You press Approve}
  P -->|yes| D[Calendar, Gmail, texts]
  P -->|no| X[Nothing happens]
```

- **A 35B model on a 6 GB card:** Qwen4 is a mixture-of-experts model, so only a few parts work on each word. The parts live in normal RAM, and the graphics card keeps a cache of the busiest ones.
- **The Approve lock is in the code, not the AI's instructions.** Your calendar can't change and no email or text can go out unless it runs right after your click. The one thing it can do alone is save a reply as a draft. See `app/google.py` and `tests/safety.py`.
- **Few moving parts:** Python, SQLite, plain HTML and llama.cpp.

## Privacy

- Your chats, notes, people and email summaries stay in `data\` on your PC. Keys are encrypted for your Windows account.
- Nothing is sent to an AI service. Google, Canvas and Telegram see only what you connect, and web research visits the sites it reads.
- Once a day it asks GitHub which version is the newest. It sends nothing about you, and installs nothing until you press **Update**.
- Autopilot keeps no screenshots, and skips password, banking, sign-in and private windows. Pause it or turn it off any time.

## Good to know

- Google asks you to make your own free key, which takes about 10 minutes. While that key is in "Testing", Google signs you out every 7 days.
- AI makes mistakes. Read a card before you approve it.
- To remove Orbitary, turn off **Start with my PC** if you use it, then uninstall it in Windows Settings > Apps. It asks before it deletes your AI, chats and settings. Installed with `Install.bat`? Delete its folder and the desktop shortcut.
- One person maintains this in their spare time, so replies can take a few days. Found a problem or have an idea? [Open an issue](../../issues) or see [CONTRIBUTING](CONTRIBUTING.md).

## License and credits

Orbitary is open source under [GPL-3.0](LICENSE). Copyright 2026 Suyash-Jevaria. You can use it, change it and share it. If you share a copy or your own version, it must stay under GPL-3.0, include the source code and keep the copyright notice.

Uses [llama.cpp](https://github.com/ggml-org/llama.cpp), [Qwen](https://github.com/QwenLM) models ([Ora](https://huggingface.co/oracomputing/Qwen4-35B-A3B-Ora-GGUF) and [Unsloth](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) versions, Apache 2.0), [pywebview](https://github.com/r0x0r/pywebview), [pypdf](https://github.com/py-pdf/pypdf), [truststore](https://github.com/sethmlarson/truststore), [Inno Setup](https://jrsoftware.org/isinfo.php) and [python-build-standalone](https://github.com/astral-sh/python-build-standalone).
