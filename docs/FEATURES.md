# Everything Orbitary does

New here? Start with the [README](../README.md) or the [friendly guide](GUIDE.md). Pictures use made-up data and sample answers.

## Autopilot

Autopilot is the part that works **without being asked**, and the main reason to run Orbitary. Most assistants wait for you to type; Autopilot notices things in the chats, emails and pages you're already reading and turns them into one-tap cards. Turn it on in **Settings → Autopilot**.

**What it reads**
- The text in the window you're using, every few seconds, with Windows' built-in text reader on your PC. **No screenshots are kept**, only short notes of new text and which apps you used.
- It **skips**: password managers, banking and payment sites, private/incognito windows, sign-in pages, code and docs pages (GitHub, READMEs, Stack Overflow), its own windows, and anything on your own skip lists. It also stops while the PC is locked or you're away.
- **Pause** for 15 minutes, 1 hour, 4 hours or until tomorrow, or **turn it off**, at any time.
- **Ctrl+Alt+W** reads the window in front right now, even if nothing caught its eye.

**What it spots**

| It sees… | It does… |
|---|---|
| "Are you free Thursday after 3?" | **Find a time:** three free times from your calendar that fit your habits, plus a ready-to-send reply. One click puts the time on your calendar |
| "Demo night is Friday at 6" | 🔵 **Add to calendar?** |
| "Essay due Monday" | 🟠 **Add the deadline?** with a reminder |
| "Can you send me the notes?" / "I'll send it tonight" | 🟢 **Add to-do?** |
| "Nice meeting you, I'm Jordan" | 🟣 **Save to People?** |

**How it tells you**
- A popup in the corner of your screen (it fades after 30 seconds unless you hover over it, or set it to stay), the same card on **Telegram**, and in the **Inbox**.
- Finds it isn't sure about wait quietly in the Inbox. Nothing pings you unless Qwen4 is confident it's real and for you.
- It never raises the same thing twice, and checks your calendar first so it doesn't suggest what's already there.

**Settings** (Settings → Autopilot): pause, popups that stay, meeting-time preferences (earliest and latest times, usual length, a buffer between events, how many days ahead, days to avoid), skip lists for apps and words, and **What it saw**, a list of its notes that you can delete one by one.

## Inbox

<img src="img/inbox.png" alt="Inbox page" width="100%">

- Every Autopilot find in one list, newest first, with its buttons: **Add to calendar**, **Add to-do**, a free time to hold, **Copy reply**, or **No**.
- It shows where each one came from ("Seen in Slack: can you send me the robot arm video?").
- Autopilot's status is at the top (watching, paused or off), with **Pause 1 hour**, **Turn off**, **Settings** and **Habits**.
- New habits it noticed show up here too, with **Keep** or **Skip**.
- The number next to **Inbox** in the menu counts what's waiting for you.

## Habits

<img src="img/habits.png" alt="Habits page" width="100%">

- It learns from the last 3 months of your calendar (read-only), when you're usually on your PC, and your taps (which times you hold, what you skip, 👍 / 👎).
- Each habit it notices is **only a suggestion** until you press **Keep**. Only kept habits are used when it suggests times.
- **Wrong**, **Edit** or **Remove** any habit, or type your own: "I don't do anything before 10 AM on weekends".
- **Learn now** relearns from your calendar right away.

## Home (Today)

<img src="img/home.png" alt="Home page with demo data" width="100%">

Everything that needs you on one page. The black hole galaxy at the top shows your tools and pages (click a planet to open it). Below it: the one thing that matters most right now with its own buttons, then colored tiles for what needs you, what's left today, deadlines, to-dos and habits. Click a tile to filter. Ask anything from the box at the bottom.
The status at the top right shows Qwen4's state: **Ready**, **Starting**. Press **Turn on** to restart it from any page.

## Chat

<img src="img/chat.png" alt="Chat page" width="100%">

- One conversation in the app and on Telegram. It remembers what you tell it.
- It can use: your **Calendar**, **Gmail** and **Canvas** (reading), **web search** and reading web pages (recipes come back as ingredients and steps), your **to-dos and notes**, your **People**, your **research briefs** and **Library** files, and a search of **all your old chats**.
- Asking for a change (add an event, send an email, text someone) makes an **Approve** card. Nothing happens until you press it.
- **Think** level: Off (where it starts), Low, High or Extra high. Higher is better at hard questions and slower.
- The line above the message box shows how fast Qwen4 is reading and writing.

## 🟠 Email

<img src="img/email.png" alt="Email page" width="100%">

- Checks Gmail every 15 minutes and sorts new mail: school, jobs, money, people, newsletters, promos.
- **Urgent** emails (professors, interviews, security alerts, replies you're waiting on) ping you right away by popup and Telegram. 👍 / 👎 teaches it.
- **Reply drafts** in your writing style (learned on your PC from your Sent mail), saved to **Gmail Drafts** with a note each time. Drafts leave `[yes/no]` blanks; they never accept or decline for you. You send them yourself.
- Deadlines and events become 🔵 calendar cards, promises become 🟢 to-dos, new people become 🟣 "Save to People?" cards, bills go to Subscriptions.
- **Evening summary** at 8 PM, and a Sunday **tidy-up** card: archive promos you never open (after you approve) and links to unsubscribe.
- Stored per email: sender, subject, date, a one-line summary and category. **Not the email text.** Kept 90 days.

## 🟣 People

<img src="img/people.png" alt="People page" width="100%">

- Tell it about someone you met, in Chat or on Telegram, or send a business card photo or your phone's contacts export (`.vcf`). It saves name, company, where you met, interests, birthdays and promises, with automatic tags.
- Search by anything: "Northwind", "climbing", "who do I know at Contoso?".
- **Follow-up** drafts an hour after you meet someone (or the next morning).
- Reminders a week and a day before birthdays, with gift ideas. Keep-in-touch nudges for people you star ⭐.
- **Before events:** who's coming and what you know about them. **After:** "How did it go?".
- **Ctrl+Alt+P** on a highlighted name: who is this?
- Same name as someone saved? It always asks. Edit, archive or delete each person; **Delete history never touches People**.

## 🟢 Track

<img src="img/track.png" alt="Track page" width="100%">

- **Today at the computer** and the last 7 days (window names and time only).
- **Deadline radar:** a morning heads-up for anything due in 3 days, and a nudge the day before.
- **Subscriptions** found in your email, with a reminder 3 days before each renewal.
- **Meeting prep** 15 minutes before: who's coming, recent emails with them, related to-dos, and a **Join** button. **Leave-by** reminders for in-person events (with a map link). **Join now** 2 minutes before online ones.
- **Where was I?** after a break of 15+ minutes. Weekly to-do cleanup ("still need this?").

## Reminders and check-ins

- **To-do reminders** at the time you pick ("remind me at 4 to call the dentist").
- **Event reminders** 60 and 30 minutes before anything with a time on your calendar.
- **9 AM briefing:** today's events, deadlines, to-dos and the weather for places you set (from Open-Meteo; only the coordinates are sent). **9 PM wrap-up:** what's left and what's tomorrow. If your PC was off, they come when it starts (up to 3 hours late).
- **Quiet hours** from 11 PM to 8 AM: anything that isn't urgent waits until morning.
- Everything goes to the chat and to Telegram.

## 🔬 Research

<img src="img/research.png" alt="Research page" width="100%">

- Highlight text anywhere and press **Ctrl+Alt+R**, type a topic on the Research page, or ask in Chat.
- Pick a mode: sources and evidence, evidence for a claim, counter-arguments, statistics, or a background overview.
- It runs in the background with a progress bar (you can keep working), then writes a brief with sources and APA references, as Markdown and PDF, saved to `Documents\Orbitary Research`.
- Ask follow-ups on a brief ("find newer sources", "dig deeper") to make a new version, or remove a source you don't trust. Chat can answer from your briefs too.

## 🧩 Screen Solve

<img src="img/solve.png" alt="Screen Solve page" width="100%">

1. Press **Ctrl+Alt+A**. The screen dims.
2. Drag a box around the question, or press **Enter** for the whole screen. **Esc** cancels.
3. The **Solve** page opens with the answer first, then the steps.

- Press Ctrl+Alt+A again to add another screenshot to the same conversation. **New conversation** starts fresh. Ask follow-ups at the bottom.
- **Text only (OCR)**: Windows reads the words. Fast. **Image model**: Qwen4 looks at the screenshot (graphs, diagrams, math). Slower.
- If it misread something, open **What it read from the screen**, fix it, and press **Solve again**.
- Switching to Image model restarts Qwen4 (about 1–2 minutes). Screenshots stay in memory and are never saved to disk.

## Hotkeys

Work in any app. Press **?** or **Keys** in Orbitary to see them any time.

| Keys | What it does |
|---|---|
| **Ctrl+Alt+W** | Autopilot: read this window now |
| **Ctrl+Alt+P** | 🟣 Who is this? (highlighted name) |
| **Ctrl+Alt+A** | 🧩 Screen Solve: drag a box around a question |
| **Ctrl+Alt+S** | Summarize the highlighted text |
| **Ctrl+Alt+E** | Explain the highlighted text simply |
| **Ctrl+Alt+D** | Define the highlighted word or phrase |
| **Ctrl+Alt+R** | 🔬 Research brief on the highlighted text |
| **Ctrl+Alt+C** | 📅 Make a calendar event from the highlighted text (you Approve it) |
| **Ctrl+Alt+G** | ✉️ Draft a reply to the open email (saved as a draft, never sent) |
| **Alt+`** | 🎡 Shortcut wheel: every action in one round menu at your mouse |

Summarize, Explain and Define open as a panel in the app. Ask follow-ups there, **Copy** the answer, or press **Research this**. **Esc** closes it.

## Library and memory

- **Library:** drop PDFs, Word files, text and web pages into `Documents\Orbitary Library`. Chat answers from them ("what does my syllabus say about late work?") and names the file. It keeps itself up to date when files change.
- **About me** (Settings → About me): facts Orbitary always knows, like your school, schedule, and how you like messages written. Or say **"always remember …"** in chat.
- **Telegram `/memory`** lists what it remembers; say "forget #3" to remove one.
- It can **search every old conversation**, not just the recent ones ("what did I say about the internship last month?").

## Canvas

<img src="img/canvas.png" alt="Connecting Canvas in Settings" width="100%">

Connect your school's Canvas in **Settings → Canvas**. Enter your school's address, paste an access token (in Canvas: **Account → Settings → New Access Token**), and press **Save & test**. It's **read-only**: Orbitary can't submit or change anything. The token is encrypted on your PC, and you can disconnect any time.

- **On Home and Track:** unsubmitted assignments for the next 7 days, next to your calendar deadlines.
- **In Chat:** "What's due this week?", "What's my grade in Biology?", "Any new announcements?", "Summarize the syllabus for History".
- **In your 9 AM briefing:** what's due soon.
- What's due in the next days, announcements, grades and syllabus summaries, in Chat and on Today.
- **Alerts** on Telegram when unsubmitted work is due in about a day or under 3 hours, and for new announcements and grades.

## Telegram and texts

- **Telegram** is Orbitary on your phone: the same chat, every alert, and **Approve** buttons for each change.
- Commands: `/new` (fresh conversation), `/memory` (what it remembers).
- **Photos:** add a caption. "Add this to my calendar", "remind me" or a question reads the photo's text on your PC, then answers or makes an Approve card. No caption saves a business card to People. A `.vcf` contacts file adds people.
- **Texts:** "text Mom I'm running late" sends through **Phone Link** on this PC, only after you approve. Phone numbers come from you or your contacts, never from the AI.

## The app window

- Orbitary runs in **one window** with its own icon. Every hotkey and popup button opens inside it.
- **✕ turns Orbitary off**, Qwen4 included, the same as **Turn off**. Hotkeys, Autopilot, email checks, reminders and Telegram stop until you open it again. Minimize it instead to keep it working in the background.
- **Turn off** (Settings → Danger zone) stops everything, including Qwen4. Everything Orbitary started closes with it, even if it crashes or you end it in Task Manager.
- **One taskbar icon:** open Orbitary, right-click its taskbar icon and choose **Pin to taskbar**. (If you pinned an older version, unpin that first.)

## Safety

These rules are built into the code, not just the AI's instructions:

- 🔒 **Every change to Calendar or Gmail is blocked** unless it runs right after you press **Approve** (in the app, a popup or Telegram). That includes sending email, adding or deleting events, and texts.
- Two narrow exceptions for Email: it may **only create a draft** (never send one), and **only archive** promos right after you approve a tidy-up.
- Canvas is read-only. It never gets around CAPTCHAs. Phone numbers come from you or your contacts, never from the AI.
- Autopilot skips private, banking and password windows, and keeps no screenshots.
- `tests\safety.py` checks this.
- **Delete history** (chat, Autopilot notes and habits) sends a text copy to your Recycle Bin, then removes it from the app, including Qwen4's saved warm-up copy.

## Your data

| What | Where |
|---|---|
| Chats, to-dos, People, email summaries, Autopilot notes, habits | `data\secretary.db` on your PC |
| Google, Canvas and Telegram keys | `data\vault.bin`, encrypted so only your Windows account can open it |
| Card photos | `data\people` |
| Qwen4's saved warm-up (for fast starts, about 250 MB) | `data\kvcache` |
| The app window's settings | `data\webview` |
| Research briefs, your files | `Documents\Orbitary Research`, `Orbitary Library` |

Nothing is sent to an AI service. Google (Gmail, Calendar) and Telegram only see what they already handle; Telegram alerts show the subject and a one-line summary, or the sender only if you choose.
`data\` and `logs\` are never part of this repo.
