# The Secretary: a friendly guide

The Secretary is an AI helper for Windows. The AI runs on your own PC. It watches for plans and deadlines, helps with email and your calendar, remembers people, and reminds you about things.

**It never changes your calendar or sends anything unless you say yes.**

*This guide is for version 4.0.1. New in 4: there is no left menu. Click the small black hole at the top left for Home, or hover it for a menu of every page. Track is a tab in People and Habits is a tab in Inbox. Items marked **New in 3.3** came with that version.*

**Jump to:** [Getting started](#getting-started) · [Shortcuts](#shortcut-cheat-sheet) · [Safety](#the-safety-promises) · [Autopilot](#autopilot) · [Inbox](#inbox) · [Chat](#chat) · [Email](#email) · [Calendar](#calendar-and-reminders) · [People](#people) · [Habits](#habits) · [Library](#library-and-memory) · [Research](#research) · [Screen Solve](#screen-solve) · [Images](#image-maker) · [Settings](#settings)

---

## Getting started

### 1. Open it

You need a Windows 10 or 11 PC with an NVIDIA graphics card, and a one-time setup with large downloads (about 34 GB). Follow **Install** in the [README](../README.md#install). After that, double-click `Secretary.pyw`.

Give it a moment. The chip at the top right of the **Today** page says **Loading**, **Warming up** or **Ready**.

**Minimize** the window to keep it working. **Closing it (✕) turns everything off.**

### 2. Connect Google (calendar and email)

This is the fiddliest step, and you only do it once. You need your own free Google "sign-in key".

1. In [Google Cloud Console](https://console.cloud.google.com/), make a project and turn on the **Gmail API** and **Google Calendar API**.
2. Set up the consent screen and add yourself as a test user.
3. Create an **OAuth client** of type **Web application**. Add this redirect address exactly: `http://localhost:5679/rest/oauth2-credential/callback`
4. Open PowerShell in the Secretary's folder and run this, with your own two values:

   ```powershell
   py -I -c "import sys; sys.path.insert(0,'.'); from app import vault; vault.put('google_client', {'id': 'CLIENT_ID', 'secret': 'CLIENT_SECRET'})"
   ```
5. In the Secretary, open **Settings**, press **Google**, and sign in.

While your Google project is in "Testing", Google signs you out every 7 days. Press **Google** again when that happens.

### 3. Connect Canvas (students, optional)

In Canvas, go to **Account → Settings → New Access Token** and copy it. In the Secretary, open **Settings → Canvas**, enter your school's Canvas address and the token, and press **Save & test**. The Secretary can only read Canvas.

You get due dates, announcements, grades and syllabus summaries, plus phone alerts when work is nearly due.

### 4. Connect Telegram (your phone, optional)

1. In Telegram, message **@BotFather**, send `/newbot`, and copy the token it gives you.
2. Send your new bot any message. Then open `https://api.telegram.org/botYOUR_TOKEN/getUpdates` in a browser and find the number after `"chat":{"id":`.
3. In PowerShell, in the Secretary's folder:

   ```powershell
   py -I -c "import sys; sys.path.insert(0,'.'); from app import vault; vault.put('telegram', {'token': 'BOT_TOKEN', 'chat': 'YOUR_CHAT_ID'})"
   ```
4. Close the Secretary and open it again.

Now you can chat, get alerts and press **Approve** from your phone. Keep the token private.

---

## Autopilot

**What it does:** It reads the text in the window you are using and spots meeting requests, events, deadlines, promises and new people. Then it offers a card. For "are you free Thursday after 3?", you get three free times and a reply you can copy.

**How to use it:** Turn it on in **Settings → Autopilot**. Cards pop up in the corner, on your phone and in the Inbox. Tap what you want. Press **Ctrl+Alt+W** to read the current window right now.

**Tip:** Need privacy? **Pause** it for 15 minutes up to "until tomorrow". It already skips password, banking, sign-in and private windows, and it keeps no screenshots.

> **New in 3.3:** smarter, fewer pings.
>
> **New in 3.3:** time zones, for plans like "3pm London time".

### How it picks meeting times (New in 3.3)

When someone asks to meet:

1. The Secretary lists times that are free on your calendar, within your Autopilot settings.
2. The AI checks which ones fit your kept habits, the usual hours for that kind of plan, and what the other person asked for.
3. It picks the best three and writes a reply you can copy.

The card shows quick picks right away, then updates a few seconds later with the AI's picks. If you already tapped a time, nothing changes under you. If the AI can't answer, the quick picks stay.

**Why?** Press this button on the popup, in the Inbox or on Telegram to see a very short reason for each time, like "Fits your evening study habit". It only explains. Nothing goes on your calendar until you tap a time.

If the other person's time zone is known, the reply offers times in their zone and says which one. The card shows both.

**Coffee chats and intro calls (New in 3.3).** It now catches LinkedIn-style requests like "coffee chat", "quick intro call", "Tue 2-4pm works best for me" and "sometime next week?".
- **It stays inside their times.** Each range is kept separate: "Tue 2-4pm or Thu 10-12" never offers Wednesday. The whole meeting fits inside the range. "Except Wednesday" and "weekdays" are respected. "This Friday" means that Friday only.
- **It reads their time zone** from things like "2 to 4 Eastern", "UK time" or "I'm in London". The card shows both clocks.
- **It skips days marked out of office or vacation** on your calendar. A multi-day vacation blocks every day of it. Work chats are not offered on weekends. Coffee and intro chats default to 30 minutes.
- **If none of their times are free,** the card says so, and the reply starts "Those times don't work for me, but I'm free …".
- **Fewer cards.** It ignores your own messages offering times, and a follow-up like "just bumping this" doesn't make a second card. If it isn't sure the request is real, it goes to the Inbox quietly. Card titles name the person.
- **Ctrl+Alt+C on a message that only offers choices** ("Tue 2-4 or Thu 10-12, does either work?") says nothing is agreed yet. Use it once a time is agreed.

Nothing goes on your calendar until you tap a time or press **Approve**.

## Inbox

**What it does:** Keeps every Autopilot find in one list, and shows where each came from.

**How to use it:** Press **Add to calendar**, **Add to-do**, pick a free time, **Copy reply**, or **No**.

**Tip:** The number next to Inbox in the menu is what is waiting for you. Quiet, unsure finds land here without popping up. *New in 3.3:* anything that needs your Approve click waits on the **Approve** page, also with a count.

## Chat

**What it does:** Answers questions using your calendar, email, Canvas, to-dos, notes, people, files, old chats and the web.

**How to use it:** Type in the app or on Telegram. It is the same conversation. If you ask for a change ("add dinner Friday at 7"), you get an **Approve** card.

**Tip:** Set **Think** to **Low** for everyday use. Go **High** for hard questions. It is slower.

## Email

**What it does:** Checks Gmail every 15 minutes, sorts new mail, and pings you about urgent ones. It can draft replies in your writing style. It also sends an evening summary and offers a weekly tidy-up of promos.

**How to use it:** Open the **Email** page. Drafts appear in **Gmail Drafts**. Fill in any `[yes/no]` blanks, check the draft, and send it yourself.

**Tip:** Press 👍 or 👎 on urgent pings so it learns what matters to you.

> **New in 3.3:** **Ctrl+Alt+G** drafts a reply to the email you have open.

## Calendar and reminders

**What it does:**
- Reminds you 60 and 30 minutes before events.
- Sends a **9 AM** briefing and a **9 PM** wrap-up.
- Warns you about deadlines coming up.
- Preps you 15 minutes before meetings, tells you when to leave, and shows a **Join** button.
- Spots subscriptions and reminds you before they renew.

**How to use it:** Say "remind me at 4 to call the dentist". The **Today** page shows everything that needs you. The **Track** page shows deadlines, subscriptions and your time at the computer.

**Tip:** Between 11 PM and 8 AM, only urgent things bother you.

> **New in 3.3:** highlight some text and press **Ctrl+Alt+C** to turn it into a calendar event.

## People

**What it does:** Remembers who you meet: company, interests, birthdays and promises. It drafts follow-ups and reminds you about birthdays.

**How to use it:** Tell it in Chat ("I met Jordan at demo night, likes climbing"), or send a business card photo or a contacts file (`.vcf`). Later ask "who do I know at Contoso?"

**Tip:** Highlight a name anywhere and press **Ctrl+Alt+P** to see who it is. Star ⭐ people you want to keep in touch with.

> **New in 3.3:** it knows who *you* are, so it won't treat you as a new contact.

## Habits

**What it does:** Learns how you like to schedule things, from your calendar and your taps.

**How to use it:** Each habit is only a suggestion until you press **Keep**. You can edit or remove any of them.

**Tip:** Type your own, like "nothing before 10 AM on weekends".

## Library and memory

**What it does:** Answers questions from your own files and remembers facts about you.

**How to use it:** Drop PDFs, Word, text or web page files into `Documents\Secretary Library`. Then ask, for example, "what does my syllabus say about late work?"

**Tip:** Say **"always remember …"**, or fill in **Settings → About me**. On Telegram, `/memory` lists what it knows.

## Research

**What it does:** Writes a short research brief with sources and APA references while you keep working.

**How to use it:** Highlight text and press **Ctrl+Alt+R**, or type a topic on the **Research** page. Briefs are saved to `Documents\Secretary Research`.

**Tip:** Ask for follow-ups like "find newer sources". Always check the sources before you cite them.

## Screen Solve

**What it does:** Answers a question that is on your screen, with the steps.

**How to use it:** Press **Ctrl+Alt+A** and drag a box around the question. Press **Enter** for the whole screen, or **Esc** to cancel.

**Tip:** For graphs, diagrams or math, switch to **Image model** in Settings. It is slower, and the switch takes a minute or two. It needs one extra download.

## Hotkeys

**What it does:** Lets you use the Secretary from any app.

**How to use it:** Highlight text (or not, for screen tools) and press the keys in the table below. The Secretary needs to be running.

**Tip:** Press **?** inside the Secretary to see the list.

> **New in 3.3:** a **shortcut wheel**, a round menu that opens at your mouse so you don't have to memorize keys.

## Image maker

**What it does:** Makes and edits pictures on your PC. It is optional and needs an extra download.

**How to use it:** Press **Images**, then **Turn on**. Describe a picture and press **Make it**, or use **Edit a photo…**. Pictures are saved to `Documents\Secretary Images`.

**Tip:** Chat is paused while Images is on. Turn it off when you finish. Never make sexual or harmful pictures of real people.

## Settings

**What it does:** Holds your connections and controls.

**How to use it:**

| Section | What's there |
|---|---|
| Connections | Google and Canvas |
| Qwen4 (the AI) | How Screen Solve reads your screen, and **About me** |
| Autopilot | On/off, pause, popups, meeting time preferences, apps and words to skip, **What it saw** |
| Hotkeys | The list of shortcuts |
| Danger zone | **Delete history** and **Turn off** |

**Tip:** **Delete history** saves a copy to the Recycle Bin first. It does not delete your People.

**Texting (bonus):** "text Mom I'm running late" sends through Windows **Phone Link**, only after you approve.

---

## Shortcut cheat sheet

| Keys | What it does |
|---|---|
| **Ctrl+Alt+W** | Autopilot reads this window now |
| **Ctrl+Alt+A** | Solve a question on your screen |
| **Ctrl+Alt+S** | Summarize highlighted text |
| **Ctrl+Alt+E** | Explain highlighted text simply |
| **Ctrl+Alt+D** | Define highlighted word or phrase |
| **Ctrl+Alt+R** | Research highlighted text |
| **Ctrl+Alt+P** | Who is this highlighted name? |
| **Esc** | Close an answer panel, or cancel Screen Solve |
| **?** (in the app) | Show the shortcuts |
| **Ctrl+Alt+C** | *New in 3.3:* make an event from highlighted text |
| **Ctrl+Alt+G** | *New in 3.3:* draft a reply to the open email |
| **Alt+`** | *New in 3.3:* shortcut wheel, a round menu at your mouse. Hold it, move toward a choice, let go |

## The safety promises

- **Your calendar doesn't change without your yes.** That yes is the **Approve** button or your tap on a card.
- **No email or text is sent without Approve.**
- **Email replies are drafts only.** You read them and send them.
- Promos are archived only after you approve a tidy-up.
- **Canvas is read-only.**
- **The AI runs on your PC.** Nothing is sent to an AI service, and your chats, notes and people are stored on your computer. Google and Telegram see what they handle for you. Web search and research do go online.

These locks are built into the program, not just asked of the AI. The AI can still be wrong, so read before you approve.
