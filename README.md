<p align="center"><img src="docs/img/banner.svg" alt="Secretary: a private AI secretary for Windows" width="100%"></p>

<p align="center">
  🔵 <b>Calendar</b> &nbsp;·&nbsp; 🟠 <b>Deadlines &amp; email</b> &nbsp;·&nbsp; 🟢 <b>To-dos &amp; tracking</b> &nbsp;·&nbsp; 🟣 <b>People</b> &nbsp;·&nbsp; 🔴 <b>Needs you</b>
</p>

A private AI secretary for Windows. The AI (Qwen4) runs on your own PC, and your chats, email, notes and people stay there too.
Its headline feature is **Autopilot**: it reads what's on your screen as you work and notices the plans, deadlines and promises hidden in your chats and pages, then offers to handle them with one click.
It also keeps your calendar and inbox under control, remembers the people you meet, and reminds you before things happen.
**It never changes your calendar or sends anything without your Approve click.**

**Version 4.1.1** · [Autopilot](#autopilot) · [Everything it does](#everything-it-does) · [What's new](#whats-new-in-411) · [Install](#install) · [Safety](#safety)

<img src="docs/img/home.jpg" alt="The Secretary's new Home: a black hole with your pages orbiting it" width="100%">

> Screenshots use made-up demo data. Some older pictures further down still show the look from version 3.

---

## ▌Autopilot in 20 seconds

You're chatting on Discord and a friend writes **"are you free thursday after 3 to go over the lab report?"**

1. Autopilot reads the message (on your PC, no screenshots kept).
2. It checks your calendar and your habits and finds **three free times**.
3. A card pops up in the corner of your screen and on your phone (Telegram): **Thu 3:30 PM · Thu 5:00 PM · Fri 4:00 PM**, plus a ready-to-send reply.
4. You tap a time. It's on your calendar. **Copy reply** pastes your answer.

It does the same for events ("demo night Friday at 6"), deadlines ("essay due Monday"), promises ("I'll send it tonight") and new people ("nice meeting you, I'm Jordan"). **Nothing is added until you tap.**

<img src="docs/img/inbox.png" alt="Autopilot finds in the Inbox" width="100%">

[How Autopilot works →](#autopilot)

---

## ▌Everything it does

| | Feature | In short |
|---|---|---|
| 🔴 | [**Autopilot**](#autopilot) ⭐ | The headline feature. Reads the window you're using and spots meeting requests, events, deadlines, promises and new people |
| 📥 | [**Inbox**](#inbox) | Every Autopilot find, with **Add to calendar**, **Add to-do** or three free times to pick from |
| ✅ | [**Habits**](#habits) | Learns how you like to schedule things, and only uses the habits you keep |
| 📅 | [**Today**](#today) | One page with everything that needs you, what's next, deadlines and to-dos |
| 💬 | [**Chat**](#chat) | Ask anything, in the app or on Telegram. Reads Calendar, Gmail, Canvas, the web and your files |
| 🟠 | [**Email**](#-email) | Sorts Gmail, pings you about urgent mail, drafts replies in your style, tidies promos |
| 🟣 | [**People**](#-people) | Remembers people you meet: follow-ups, birthdays, event briefs, "who do I know at…?" |
| 🟢 | [**Track**](#-track) | Time at the computer, deadline radar, subscriptions, meeting prep, leave-by and join reminders |
| ⏰ | [**Reminders**](#reminders-and-check-ins) | To-do and event reminders, a 9 AM briefing and a 9 PM wrap-up |
| 🔬 | [**Research**](#-research) | Background research briefs with sources and APA references |
| 🧩 | [**Screen Solve**](#-screen-solve) | Drag a box around a question: the answer, then the steps |
| ⌨️ | [**Hotkeys**](#hotkeys) | Summarize, explain, define, research, solve and "who is this?" from any app |
| 📚 | [**Library & memory**](#library-and-memory) | Answers from your own files, remembers facts about you, searches old chats |
| 🎓 | [**Canvas**](#canvas) | What's due, announcements, grades and syllabus summaries (read-only) |
| 📱 | [**Telegram & texts**](#telegram-and-texts) | Chat and approve from your phone; texts through Phone Link after you say yes |
| 🖼️ | [**Image maker**](#image-maker) | Makes and edits pictures on your PC (optional) |
| 🔒 | [**Safety**](#safety) | Calendar and Gmail changes are locked in the code until you press Approve |

## ▌What's new in 4.1.1

- **A startup animation.** While Qwen4 loads, Home shows a living star. When it's ready, the star goes supernova and collapses into the black hole. It plays once when the app opens, and starting a chat skips ahead.

## ▌What's new in 4.1

- **Past chats.** See every earlier chat, search all of them, click one to carry on, and rename it.
- **Better chat.** Much longer replies, **Continue**, **Stop**, **Regenerate** with versions, **Edit** and resend, copy buttons, and editable email drafts.
- **Replies no longer just stop.** If Qwen4 crashes or freezes it restarts by itself, and the window reconnects.
- **Fewer made-up answers.** Questions about grades, deadlines, your calendar and inbox are looked up first, and the answer is checked against what was found. It also no longer says Gmail or the calendar is failing without trying.
- **People are looked up in People.** Questions about someone you know use your People tab.
- **Settings > Instructions.** Read and edit what Qwen4 is told. Your edits stay on your PC, and Approve can't be switched off there.
- **The black hole** looks the same everywhere, the side panel can be dragged wider, and it shows chats, web lookups, email work and pictures as they happen, with the tool in use clearly marked.

## ▌What's new in 4.0.2

- **Approve cards show up much sooner.** In Chat the card appears as soon as it's made, and in the Approve tab within about 2 seconds. Asking to "add dinner on Saturday" goes straight to making the card.
- **Autopilot is back sooner.** It goes back to reading about 2 seconds after you chat instead of 20.
- **Telegram is in the black hole.** A message from you lights it up and dots fall in; a reply from the Secretary sends dots out. Only counts are kept, never the message text.
- **Smooth while you work in another window.** The animation now slows down only when other windows completely cover the Secretary. While it's visible it uses more processor time than 4.0.1.

## ▌What's new in 4.0.1

- **A sharper black hole.** It's drawn at your screen's full resolution, so it no longer looks pixelated on big monitors. The gas is thin, sharp strands, the planets are crisp, and Home is zoomed out a little.
- **A starry sky.** Stars, star clusters and small galaxies turn with the black hole, and the picture fades smoothly into the page. It's all drawn in code.
- **Clearer Approve wording.** The button now says "4 waiting for approval" (or "4 for approval" in a narrow window). Approving works as before.
- **Fixed:** a notch in the bright ring while Qwen4 was thinking, and dust lagging while you drag the view.
- The sharper picture uses a bit more memory than 4.0.

## ▌What's new in 4

Version 4 gives the whole app a new look. It's the same Secretary with the same features, and every change still waits for your Approve click.

- **A calm, dark new look.** Near-black background, thin type and thin lines instead of boxes. Soft gold is the one accent, and every page has its own pastel color.
- **No left menu.** A thin bar runs across the top of every page: a small **black hole** (click it for Home, hover it for a menu of every page with counts), the page name with its tabs, a gold **Approve** button with a count, the Qwen4 status, **Details** and Settings.
- **A new Home.** Today is now a galaxy. Your tools sit in the glowing disk around the black hole, and your pages orbit it as little planets. Each planet has one moon for every item waiting. Click a planet to open its page. Under it: the one thing that matters most right now (with its own buttons), colored number tiles, your lists, and an **Ask your Secretary** box at the bottom. **Esc** goes Home and **/** jumps to the ask box.
- **Fewer pages.** **Track** is now a tab in **People**, and **Habits** is a tab in **Inbox**.
- **Qwen4 from any page.** The Qwen4 button shows Ready, Starting or Paused, and **Turn on** restarts it from anywhere.
- **The black hole on other pages.** A small copy sits in a side panel (small on narrow windows). In **Settings → Black hole** pick Side panel, Small or Off, and Full or Lighter detail. It draws smoothly while you use the window, drops to 2 frames a second when the window isn't in front, and stops when it's minimized. It uses no graphics card, and Qwen4 runs just as fast with it open (about 40 tokens/s).
- **The shortcut wheel looks new** (black disc, thin lines, a gold arc on the choice you're on). Same 11 actions, same **Alt+`** key.
- **Faster Qwen4 on the build PC.** The engine settings were retuned (the first graphics card takes more of the model, a smaller expert cache, and it guesses two words ahead). The Secretary's own jobs took about 28% less time in tests. This needs **llama.cpp b13146 or newer**.

## ▌What's new in 3.3.3

- **Approve right in the chat.** When you ask the Secretary to add an event or draft an email in Chat, the **Approve** card now shows up right under its reply, and also on the **Approve** page. Before, it could be easy to miss.
- **No fake "ready for approval".** The Secretary can no longer say "ready for your approval, press Approve" unless it really made an approval card in that turn. It also no longer shows its own internal "[done in that turn ...]" note in replies.
- Includes 3.3.2 (the Shortcut wheel opens on **Alt+`** only).

## ▌What's new in 3.3.2

- **One key for the Shortcut wheel: Alt+`.** Hold it, move toward a choice, let go. The old Ctrl+Alt+Space and its backup keys are gone, and the wheel setting is gone with them. All the other hotkeys (Ctrl+Alt+S, E, D, R, A, W, P, C and G) work as before.

## ▌What's new in 3.3

- **Smarter, fewer pings.** The same thing never pings you twice from different places (a deadline, a reminder and an email about one event now give you one ping), and each event gets one reminder instead of three. Press **Why?** on a card to see a short reason.
- **Better meeting times.** When someone asks to meet, the Secretary lists your free times, then the AI picks the three that fit your habits and what they asked for. The card shows quick picks right away and updates a few seconds later.
- **Coffee chats and intro calls.** It catches LinkedIn-style asks like "quick intro call", "Tue 2-4pm works best for me" or "sometime next week?". It only offers times inside their ranges, skips days you're out of office or on vacation (every day of a multi-day trip), and starts the reply with "Those times don't work for me, but I'm free ..." when nothing fits.
- **Time zones.** It reads "3pm London time" or "2 to 4 Eastern", shows both clocks on the card, and handles daylight saving correctly.
- **It knows who you are.** In **Settings → About me**, add your names, email addresses and time zone. It then never books a meeting "with you" and never saves you to People. Only what you type there is used.
- **An Approve page.** Calendar adds, email drafts and other changes now wait on their own **Approve** page in the sidebar, with a count, instead of sitting at the bottom of the chat. Nothing happens until you press Approve.
- **New hotkeys.** **Ctrl+Alt+C** turns highlighted text into a calendar event, and **Ctrl+Alt+G** drafts a reply to the email you have open. Both end in an **Approve** card. Nothing is added or sent on its own.
- **Shortcut wheel.** Hold **Alt+`** for a round menu at your mouse with 11 actions (Summarize, Explain, Define, Research, Chat, Who is this?, Calendar event, Reply draft, Remember, Watch, Solve). Move toward a choice and let go. It uses no memory or GPU while closed.
- **A friendly step-by-step guide:** [docs/GUIDE.md](docs/GUIDE.md).

## ▌What's new in 3.2

- **About 30% faster at everything.** The Secretary now runs the [Ora 2.6-bit](https://huggingface.co/oracomputing/Qwen4-35B-A3B-Ora-GGUF) version of Qwen4 on a newer llama.cpp. Same answers, less waiting:

| Job | 3.1 | 3.2 |
|---|---|---|
| Chat: reply starts / finishes | 1.1 s / 10 s | **0.5 s / 5 s** |
| Writing speed | 31 tokens/s | **40 tokens/s** |
| Autopilot, per screen | 7.3 s | **6.4 s** |
| Email sorting, per email | 6.7 s | **5.5 s** |
| Hotkeys (Summarize, Explain, Define) | 9.2 s | **6.8 s** |
| Screen Solve with a picture | 22–45 s | **20–34 s** |
| Accuracy (Autopilot, email, Screen Solve) | same | same |

- **Lighter on your PC.** The model file is 11.9 GB instead of 15.5 GB, so the PC keeps more memory free while it works, and the saved warm-up is smaller (about 250 MB).
- Measured on the build PC below with made-up data, using the Secretary's own jobs.

## ▌What's new in 3.1

- **Autopilot pings you less, and only when it matters.** It skips code and docs pages (GitHub, READMEs, Stack Overflow), checks your calendar so it doesn't suggest what's already there, and finds it isn't sure about wait quietly in the Inbox instead of popping up.
- **Autopilot cards open in the app.** Popup buttons now open inside the Secretary's own window instead of a separate browser window.
- **One app, one window.** The Secretary has its own window and icon (no more separate Chrome windows), and one taskbar icon.
- **🔬 Research** and **🧩 Screen Solve** have their own pages, and every sidebar section has a logo.
- **Explain, Define and Research** (Ctrl+Alt+E / D / R) open inside the app, in the same style as everything else.
- **Starts about 3× faster.** Qwen4 saves what it has already read, so it's fully ready about 25 seconds after starting instead of 75.
- **Honest status.** Today shows whether Qwen4 is loading, warming up or ready, and it no longer says "ready" while the first reply is still slow.
- **Telegram photos:** send a photo with "add this to my calendar" (or any question): it reads the photo and makes an Approve card.
- **Turn off closes everything** the Secretary started, even after a crash.

---

## ▌Autopilot

Autopilot is the part that works **without being asked**, and the main reason to run the Secretary. Most assistants wait for you to type; Autopilot notices things in the chats, emails and pages you're already reading and turns them into one-tap cards. Turn it on in **Settings → Autopilot**.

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

## ▌Inbox

(Picture: see [Autopilot in 20 seconds](#autopilot-in-20-seconds).)

- Every Autopilot find in one list, newest first, with its buttons: **Add to calendar**, **Add to-do**, a free time to hold, **Copy reply**, or **No**.
- It shows where each one came from ("Seen in Slack: can you send me the robot arm video?").
- Autopilot's status is at the top (watching, paused or off), with **Pause 1 hour**, **Turn off**, **Settings** and **Habits**.
- New habits it noticed show up here too, with **Keep** or **Skip**.
- The number next to **Inbox** in the menu counts what's waiting for you.

## ▌Habits

<img src="docs/img/habits.png" alt="Habits page" width="100%">

- It learns from the last 3 months of your calendar (read-only), when you're usually on your PC, and your taps (which times you hold, what you skip, 👍 / 👎).
- Each habit it notices is **only a suggestion** until you press **Keep**. Only kept habits are used when it suggests times.
- **Wrong**, **Edit** or **Remove** any habit, or type your own: "I don't do anything before 10 AM on weekends".
- **Learn now** relearns from your calendar right away.

## ▌Home (Today)

<img src="docs/img/home.jpg" alt="Home page with demo data" width="100%">

Everything that needs you on one page. The black hole galaxy at the top shows your tools and pages (click a planet to open it). Below it: the one thing that matters most right now with its own buttons, then colored tiles for what needs you, what's left today, deadlines, to-dos and habits. Click a tile to filter. Ask anything from the box at the bottom.
The status at the top right shows Qwen4's state: **Ready**, **Starting**, or **Paused** while the Image maker is on. Press **Turn on** to restart it from any page.

## ▌Chat

<img src="docs/img/chat.png" alt="Chat page" width="100%">

- One conversation in the app and on Telegram. It remembers what you tell it.
- It can use: your **Calendar**, **Gmail** and **Canvas** (reading), **web search** and reading web pages (recipes come back as ingredients and steps), your **to-dos and notes**, your **People**, your **research briefs** and **Library** files, and a search of **all your old chats**.
- Asking for a change (add an event, send an email, text someone) makes an **Approve** card. Nothing happens until you press it.
- **Think** level: Off, Low (recommended), High or Extra high. Higher is better at hard questions and slower.
- The line above the message box shows how fast Qwen4 is reading and writing.

## ▌🟠 Email

<img src="docs/img/email.png" alt="Email page" width="100%">

- Checks Gmail every 15 minutes and sorts new mail: school, jobs, money, people, newsletters, promos.
- **Urgent** emails (professors, interviews, security alerts, replies you're waiting on) ping you right away by popup and Telegram. 👍 / 👎 teaches it.
- **Reply drafts** in your writing style (learned on your PC from your Sent mail), saved to **Gmail Drafts** with a note each time. Drafts leave `[yes/no]` blanks; they never accept or decline for you. You send them yourself.
- Deadlines and events become 🔵 calendar cards, promises become 🟢 to-dos, new people become 🟣 "Save to People?" cards, bills go to Subscriptions.
- **Evening summary** at 8 PM, and a Sunday **tidy-up** card: archive promos you never open (after you approve) and links to unsubscribe.
- Stored per email: sender, subject, date, a one-line summary and category. **Not the email text.** Kept 90 days.

## ▌🟣 People

<img src="docs/img/people.png" alt="People page" width="100%">

- Tell it about someone you met, in Chat or on Telegram, or send a business card photo or your phone's contacts export (`.vcf`). It saves name, company, where you met, interests, birthdays and promises, with automatic tags.
- Search by anything: "Northwind", "climbing", "who do I know at Contoso?".
- **Follow-up** drafts an hour after you meet someone (or the next morning).
- Reminders a week and a day before birthdays, with gift ideas. Keep-in-touch nudges for people you star ⭐.
- **Before events:** who's coming and what you know about them. **After:** "How did it go?".
- **Ctrl+Alt+P** on a highlighted name: who is this?
- Same name as someone saved? It always asks. Edit, archive or delete each person; **Delete history never touches People**.

## ▌🟢 Track

<img src="docs/img/track.png" alt="Track page" width="100%">

- **Today at the computer** and the last 7 days (window names and time only).
- **Deadline radar:** a morning heads-up for anything due in 3 days, and a nudge the day before.
- **Subscriptions** found in your email, with a reminder 3 days before each renewal.
- **Meeting prep** 15 minutes before: who's coming, recent emails with them, related to-dos, and a **Join** button. **Leave-by** reminders for in-person events (with a map link). **Join now** 2 minutes before online ones.
- **Where was I?** after a break of 15+ minutes. Weekly to-do cleanup ("still need this?").

## ▌Reminders and check-ins

- **To-do reminders** at the time you pick ("remind me at 4 to call the dentist").
- **Event reminders** 60 and 30 minutes before anything with a time on your calendar.
- **9 AM briefing:** today's events, deadlines, to-dos and the weather for places you set (from Open-Meteo; only the coordinates are sent). **9 PM wrap-up:** what's left and what's tomorrow. If your PC was off, they come when it starts (up to 3 hours late).
- **Quiet hours** from 11 PM to 8 AM: anything that isn't urgent waits until morning.
- Everything goes to the chat and to Telegram.

## ▌🔬 Research

<img src="docs/img/research.png" alt="Research page" width="100%">

- Highlight text anywhere and press **Ctrl+Alt+R**, type a topic on the Research page, or ask in Chat.
- Pick a mode: sources and evidence, evidence for a claim, counter-arguments, statistics, or a background overview.
- It runs in the background with a progress bar (you can keep working), then writes a brief with sources and APA references, as Markdown and PDF, saved to `Documents\Secretary Research`.
- Ask follow-ups on a brief ("find newer sources", "dig deeper") to make a new version, or remove a source you don't trust. Chat can answer from your briefs too.

## ▌🧩 Screen Solve

<img src="docs/img/solve.png" alt="Screen Solve page" width="100%">

1. Press **Ctrl+Alt+A**. The screen dims.
2. Drag a box around the question, or press **Enter** for the whole screen. **Esc** cancels.
3. The **Solve** page opens with the answer first, then the steps.

- Press Ctrl+Alt+A again to add another screenshot to the same conversation. **New conversation** starts fresh. Ask follow-ups at the bottom.
- **Text only (OCR)**: Windows reads the words. Fast. **Image model**: Qwen4 looks at the screenshot (graphs, diagrams, math). Slower.
- If it misread something, open **What it read from the screen**, fix it, and press **Solve again**.
- Switching to Image model restarts Qwen4 (about 1–2 minutes). Screenshots stay in memory and are never saved to disk.

## ▌Hotkeys

Work in any app. Press **?** or **Keys** in the Secretary to see them any time.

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

## ▌Library and memory

- **Library:** drop PDFs, Word files, text and web pages into `Documents\Secretary Library`. Chat answers from them ("what does my syllabus say about late work?") and names the file. It keeps itself up to date when files change.
- **About me** (Settings → About me): facts the Secretary always knows, like your school, schedule, and how you like messages written. Or say **"always remember …"** in chat.
- **Telegram `/memory`** lists what it remembers; say "forget #3" to remove one.
- It can **search every old conversation**, not just the recent ones ("what did I say about the internship last month?").

## ▌Canvas

Connect it in **Settings → Canvas** (read-only).
- What's due in the next days, announcements, grades and syllabus summaries, in Chat and on Today.
- **Alerts** on Telegram when unsubmitted work is due in about a day or under 3 hours, and for new announcements and grades.

## ▌Telegram and texts

- **Telegram** is the Secretary on your phone: the same chat, every alert, and **Approve** buttons for each change.
- Commands: `/new` (fresh conversation), `/memory` (what it remembers), `/images on` / `/images off`.
- **Photos:** add a caption. "Add this to my calendar", "remind me" or a question reads the photo's text on your PC, then answers or makes an Approve card. "Make it night time" edits the photo. No caption saves a business card to People. A `.vcf` contacts file adds people.
- **Texts:** "text Mom I'm running late" sends through **Phone Link** on this PC, only after you approve. Phone numbers come from you or your contacts, never from the AI.

## ▌The app window

- The Secretary runs in **one window** with its own icon. Every hotkey and popup button opens inside it.
- **✕ turns the Secretary off**, Qwen4 included, the same as **Turn off**. Hotkeys, Autopilot, email checks, reminders and Telegram stop until you open it again. Minimize it instead to keep it working in the background.
- **Turn off** (Settings → Danger zone) stops everything, including Qwen4. Everything the Secretary started closes with it, even if it crashes or you end it in Task Manager.
- **One taskbar icon:** open the Secretary, right-click its taskbar icon and choose **Pin to taskbar**. (If you pinned an older version, unpin that first.)

## ▌Image maker

Press **Images**, then **Turn on**.

- Qwen4 pauses while it's on (the graphics cards can't hold both). **Turn off** brings it back in about 1–2 minutes.
- Describe a picture and press **Make it** (about 30 s), or **Edit a photo…** (about 1.5–2 minutes).
- Pictures are saved to `Documents\Secretary Images`. Telegram: send a photo with a caption like "make it night time" to edit it.
- Don't make sexual or harmful pictures of real people. It hurts them and is illegal in many places.

## ▌Safety

These rules are built into the code, not just the AI's instructions:

- 🔒 **Every change to Calendar or Gmail is blocked** unless it runs right after you press **Approve** (in the app, a popup or Telegram). That includes sending email, adding or deleting events, and texts.
- Two narrow exceptions for Email: it may **only create a draft** (never send one), and **only archive** promos right after you approve a tidy-up.
- Canvas is read-only. It never gets around CAPTCHAs. Phone numbers come from you or your contacts, never from the AI.
- Autopilot skips private, banking and password windows, and keeps no screenshots.
- `tests\safety.py` checks this.
- **Delete history** (chat, image prompts, Autopilot notes and habits) sends a text copy to your Recycle Bin, then removes it from the app, including Qwen4's saved warm-up copy.

## ▌Your data

| What | Where |
|---|---|
| Chats, to-dos, People, email summaries, Autopilot notes, habits | `data\secretary.db` on your PC |
| Google, Canvas and Telegram keys | `data\vault.bin`, encrypted so only your Windows account can open it |
| Card photos | `data\people` |
| Qwen4's saved warm-up (for fast starts, about 250 MB) | `data\kvcache` |
| The app window's settings | `data\webview` |
| Research briefs, pictures, your files | `Documents\Secretary Research`, `Secretary Images`, `Secretary Library` |

Nothing is sent to an AI service. Google (Gmail, Calendar) and Telegram only see what they already handle; Telegram alerts show the subject and a one-line summary, or the sender only if you choose.
`data\` and `logs\` are never part of this repo.

## ▌Requirements

- Windows 10/11, Python 3.12+, Google Chrome (for PDFs) and the Microsoft Edge WebView2 Runtime (built into Windows 11).
- NVIDIA GPU(s). Built on an RTX 2060 6 GB + GTX 1660 6 GB with 16 GB RAM.
- llama.cpp **b13146 or newer** (CUDA build) and the model files below. They're too big for the repo, so download them separately (about 34 GB in all).

## ▌Install

1. Put llama.cpp in `ai\llama\` (Windows CUDA 12.4 build, b13146 or newer, from the [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases)). Copy `llama-server.exe` and name the copy `Secretary AI.exe`.
2. Put the model in `ai\model\`: `Qwen4-35B-A3B-Ora-2.6bpw-00001-of-00002.gguf` (11.9 GB) from [`oracomputing/Qwen4-35B-A3B-Ora-GGUF`](https://huggingface.co/oracomputing/Qwen4-35B-A3B-Ora-GGUF). Only the first file is needed.
   Put `Qwen4-35B-A3B-ngram-Q8_0.gguf` (21.8 GB, from the `ngram\` folder of [`ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF`](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF)) in `ai\model\ngram\`.
   If your file names or GPUs differ, edit `MODEL` and `LLAMA_ARGS` in `app\config.py`.
3. Optional, for Image model: put `mmproj-Qwen4-35B-A3B-BF16.gguf` (0.9 GB, from the model's Hugging Face repo) in `ai\model\vision\`.
4. Optional, for Image maker (about 12.5 GB):
   - Unzip the stable-diffusion.cpp Windows CUDA 12 release into `ai\image\sdcpp\`. Copy `cudart64_12.dll`, `cublas64_12.dll` and `cublasLt64_12.dll` from `ai\llama\` if they're missing.
   - Into `ai\image\models\`:
     - `qwen-image-2.1-omni-Q4_K_M.gguf` (4.5 GB): `qwen-image-2.1-step90000-Q4_K_M.gguf` from `chatrlabs/Qwen-Image-2.1-Uncensored-Omni-Quantized`, renamed
     - `Qwen3VL-8B-Instruct-Q4_K_M.gguf` (5.0 GB) and `mmproj-Qwen3VL-8B-Instruct-F16.gguf` (1.2 GB, for editing) from `Qwen/Qwen3-VL-8B-Instruct-GGUF`
     - `qwen_image_2.1_vae_bf16.safetensors` (0.7 GB) from `Comfy-Org/Qwen-Image-2.1` (`vae\` folder)
   - Into `ai\image\models\loras\`: `chatrlabs-omni-turbo-4step-fp32.safetensors` (0.7 GB) from the chatrlabs repo.
   - The image model's license allows non-commercial use only. Check each model's license before using it.
5. Run `py -m pip install pypdf pywebview` (pywebview gives the Secretary its own window; without it, it falls back to a Chrome window).
6. Double-click `Secretary.pyw`.

## ▌Connect your accounts

- **Google**: press **Connect Google** in Settings. You need your own OAuth client. It asks for Calendar and Gmail access (read, drafts and labels); the lock above still applies.
- **Canvas**: press **Canvas**. Enter your school's Canvas address and an access token (Canvas → Account → Settings → New Access Token), then press **Save & test**.
- **Telegram**: run this once in PowerShell, in this folder:
  ```powershell
  py -I -c "import sys; sys.path.insert(0,'.'); from app import vault; vault.put('telegram', {'token': 'BOT_TOKEN', 'chat': 'YOUR_CHAT_ID'})"
  ```

## ▌Files

```
Secretary.pyw     start here
app\              the app (app\ui has the pages)
docs\img\         README pictures (demo data)
tests\            safety.py, smoke.py
testing\          fake pages for testing Autopilot by hand
TESTING.md        checklist for testing by hand
```

## ▌License

[GPL-3.0](LICENSE). You can use, change and share this project. If you share a changed version, it must also be GPL-3.0, with its source code available.

## ▌Credits

Uses [llama.cpp](https://github.com/ggml-org/llama.cpp), [Qwen](https://github.com/QwenLM) models (the [Ora](https://huggingface.co/oracomputing/Qwen4-35B-A3B-Ora-GGUF) 2.6-bit version, Apache 2.0), [pywebview](https://github.com/r0x0r/pywebview) and [pypdf](https://github.com/py-pdf/pypdf). The old version also used [n8n](https://n8n.io), [Ollama](https://ollama.com) and [SearXNG](https://github.com/searxng/searxng).
