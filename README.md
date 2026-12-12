<p align="center"><img src="https://raw.githubusercontent.com/Suyash-Jevaria/LocalAISecretary/v3/docs/img/banner.svg" alt="Secretary: a private AI secretary for Windows" width="100%"></p>

<p align="center">
  🔵 <b>Calendar</b> &nbsp;·&nbsp; 🟠 <b>Deadlines &amp; email</b> &nbsp;·&nbsp; 🟢 <b>To-dos &amp; tracking</b> &nbsp;·&nbsp; 🟣 <b>People</b> &nbsp;·&nbsp; 🩷 <b>Needs you</b>
</p>

# Local Secretary

A private AI secretary for Windows. The AI runs on your own PC, so your chats, email, notes and people are never sent to an AI company.
Its headline feature is **🩷 Autopilot**: it notices the plans, deadlines and promises in what you're already reading, and offers to handle them with one tap.
**It never changes your calendar or sends anything without your Approve click.**

> ### ▌Get the current version (v3.3)
> **New in 3.3:** smarter, fewer pings, better meeting times (coffee chats and time zones included), a **Shortcut wheel** on Ctrl+Alt+Space, and new hotkeys to make a calendar event (Ctrl+Alt+C) or draft a reply (Ctrl+Alt+G). Everything still waits for your Approve click.
> Version 3.2 made it about 30% faster with a smaller model file (11.9 GB instead of 15.5 GB).
>
> The code, setup steps and full guide (every feature, step by step) are on the **[`v3` branch](https://github.com/Suyash-Jevaria/LocalAISecretary/tree/v3)**.
> The [`v2` branch](https://github.com/Suyash-Jevaria/LocalAISecretary/tree/v2) has the previous version (3.0).
> The [Releases page](https://github.com/Suyash-Jevaria/LocalAISecretary/releases) has the notes for each version.
> This `main` branch holds the first version (Docker, n8n and Ollama). It is no longer updated.

<img src="https://raw.githubusercontent.com/Suyash-Jevaria/LocalAISecretary/v3/docs/img/today.png" alt="Today page (demo data)" width="100%">

<sub>Screenshot with made-up demo data.</sub>

## ▌🩷 Autopilot: it notices, you tap

Most assistants wait for you to type. Autopilot reads the window you're using (on your PC, no screenshots kept) and catches things before you forget them.

| You see… | Autopilot offers… |
|---|---|
| "are you free thursday after 3?" | **Three free times** from your calendar that fit your habits, plus a ready-to-send reply. Tap one and it's booked |
| "Demo night is Friday at 6" | **Add to calendar?** |
| "Essay due Monday" | **Add the deadline?** with a reminder |
| "I'll send it tonight" | **Add to-do?** |
| "Nice meeting you, I'm Jordan" | **Save to People?** |

- Cards pop up in the corner of your screen, on your phone (Telegram) and in the **Inbox**. **Nothing is added until you tap.**
- It learns your **habits** (when you study, meet, work out) and only uses the ones you keep.
- It skips banking, password, private and code pages, and stays quiet when it isn't sure.

<img src="https://raw.githubusercontent.com/Suyash-Jevaria/LocalAISecretary/v3/docs/img/inbox.png" alt="Autopilot finds in the Inbox (demo data)" width="100%">

## ▌What it does

| | |
|---|---|
| **Today** | Everything that needs you on one color-coded page: approvals, what's next, deadlines, to-dos. |
| **Chat** | In the app and on Telegram, one conversation. Reads your Calendar, Gmail and Canvas, searches the web, writes research briefs. |
| 🩷 **Autopilot** | Reads the window you're using (no screenshots kept) and spots meeting requests, events, deadlines, promises and new people. Popups, Telegram and the Inbox, each with an Approve button. Skips private, banking and password windows. |
| 📥 **Inbox** | Every Autopilot find in one list: **Add to calendar**, **Add to-do**, or three free times from your calendar with a ready-to-send reply. |
| ✅ **Habits** | Learns how you like to schedule things from your calendar, PC time and taps. Only habits you keep are used. |
| 🟠 **Email** | Sorts Gmail, pings you about urgent mail, saves reply drafts in your style (you send them), suggests inbox clean-ups. |
| 🟣 **People** | Remembers people you meet: follow-ups, birthdays, who's coming to your events, "who do I know at…?". |
| 🟢 **Track** | Time at the computer, deadline radar, subscriptions, meeting prep, leave-by and join reminders. |
| 🔬 **Research** | **Ctrl+Alt+R** or the Research page: briefs with sources and APA references, as Markdown and PDF. |
| 🧩 **Screen Solve** | **Ctrl+Alt+A**: drag a box around a question and get the answer first, then the steps. |
| ⏰ **Reminders** | To-do and event reminders, a 9 AM briefing and a 9 PM wrap-up, quiet hours 11 PM to 8 AM. |
| ⌨️ **Hotkeys** | Summarize, explain, define, research, solve and "who is this?" on highlighted text, from any app. New in 3.3: **Ctrl+Alt+C** makes a calendar event from highlighted text and **Ctrl+Alt+G** drafts a reply to the open email. |
| 📚 **Library & memory** | Answers from your own files and research briefs, remembers facts about you, searches all old chats. |
| 🎓 **Canvas** | What's due, announcements and grades (read-only), with alerts before work is due. |
| 📱 **Telegram & texts** | Chat and approve from your phone, send photos to add events, text people through Phone Link after you approve. |
| **Image maker** | Optional. Makes and edits pictures on your PC, also from Telegram. |
| 🎡 **Shortcut wheel** | New in 3.3: hold **Ctrl+Alt+Space** for a round menu at your mouse with every action in it. |
| **One app** | New in 3.1: its own window and taskbar icon, hotkey results open inside it, ready about 15 s after starting, and it closes everything it started when you turn it off. |

<p>
<img src="https://raw.githubusercontent.com/Suyash-Jevaria/LocalAISecretary/v3/docs/img/email.png" alt="Email page (demo data)" width="49%">
<img src="https://raw.githubusercontent.com/Suyash-Jevaria/LocalAISecretary/v3/docs/img/people.png" alt="People page (demo data)" width="49%">
<img src="https://raw.githubusercontent.com/Suyash-Jevaria/LocalAISecretary/v3/docs/img/habits.png" alt="Habits page (demo data)" width="49%">
</p>

## ▌Needs

- Windows 10/11, Python 3.12+, Google Chrome, Microsoft Edge WebView2 (built into Windows 11).
- An NVIDIA GPU. Built on an RTX 2060 6 GB + GTX 1660 6 GB with 16 GB RAM.

Setup steps are in the [README on the `v3` branch](https://github.com/Suyash-Jevaria/LocalAISecretary/tree/v3#install).

## ▌Safety

- 🔒 Every change to Calendar or Gmail is blocked in the code unless you just pressed **Approve**. Email can only create drafts on its own, never send.
- Canvas is read-only. Keys are stored encrypted, and only your Windows account can open them.
- Everything (chats, email summaries, people) stays in a database on your PC.

## ▌License

[GPL-3.0](LICENSE). You can use, change and share this project. If you share a changed version, it must also be GPL-3.0, with its source code available.

## ▌Credits

Uses [llama.cpp](https://github.com/ggml-org/llama.cpp), [Qwen](https://github.com/QwenLM) models, [pywebview](https://github.com/r0x0r/pywebview) and [pypdf](https://github.com/py-pdf/pypdf). The old version also used [n8n](https://n8n.io), [Ollama](https://ollama.com) and [SearXNG](https://github.com/searxng/searxng).
