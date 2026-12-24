# What changed

## 5.1

- **One-click install.** Open `Orbitary-Setup.exe` and that's it: no unzipping, no black window. It installs to Documents, adds the shortcuts and opens Orbitary. There's a proper uninstaller too.
- **Updates in the app.** Orbitary tells you when there's a new version. Press Update, and it's back in about a minute with your AI, chats and settings. If a new version doesn't start, the old one comes back by itself.
- **Downloads that work and finish.** Windows now checks the websites' certificates, which fixes downloads that failed on new PCs. Big files use several connections, slow ones are opened again, and a lost connection is retried for an hour.
- **A download survives a restart.** Close Orbitary in the middle and it carries on next time, with its progress bar. If it can't, it says why.
- **NVIDIA cards with 4 GB.** Full now uses the free part of a small card as a cache, so it writes faster. `Speed test.bat` finds the best setting for yours.
- **PCs without an NVIDIA card.** Orbitary gets an engine for Intel and AMD graphics, and falls back to the processor.
- **You see what it runs on.** Settings > AI shows the graphics card in use. Setup says when a card's driver isn't answering, and warns before a big download that won't run well.
- **The first start shows its progress,** with the time left.
- **Thinking starts off,** so replies come sooner. Turn it on beside the message box for tricky questions.
- **The window opens maximized,** and starting Orbitary twice no longer opens a web browser.
- **Settings shows where Orbitary is,** with an Open folder button.
- **PDFs work without Chrome.** Edge is used instead.

## 5.0

- **Runs on one NVIDIA card with 6 GB or more.** It picks its settings for your card. If the AI runs out of graphics memory, it asks for less and tries again.
- **Two graphics cards.** With two NVIDIA cards of 6 GB or more, Full uses both. If they can't load it together, it falls back to one.
- **One-step install.** `Install.bat` gets everything, Python included, and keeps it inside Orbitary's folder. It also puts Orbitary on your desktop. You only pick the AI model.
- **Works on new PCs.** The AI engine needs a few Microsoft files that some PCs don't have. Orbitary adds them by itself.
- **Setup, one question at a time.** Checks your PC, downloads the AI with pause and resume, and connects Google and Telegram without PowerShell.
- **Smaller download:** about 24 GB instead of 34 GB, or 3.5 GB with the Light model.
- **A new name.** Orbitary was called Secretary before. Notes for older versions below keep the old name.
- **One window.** You see what it does, then download the AI, and try more while it downloads.
- **Start with your PC.** Optional, in Setup and Settings.
- **An opening.** Until the AI is installed, each start flies you through space into the black hole. Click to skip.
- **A new logo.** A black hole, in the taskbar, notifications and Setup.
- **Demo mode.** `Install.bat --demo` opens the whole app with made-up data.
- **The image maker is no longer part of the install.** Its model was for non-commercial use only and needed two cards.

## 4.1.1

- **A startup animation.** While Qwen4 loads, Home shows a living star. When it's ready, the star goes supernova and collapses into the black hole. It plays once when the app opens, and starting a chat skips ahead.

## 4.1

- **Past chats.** See every earlier chat, search all of them, click one to carry on, and rename it.
- **Better chat.** Much longer replies, **Continue**, **Stop**, **Regenerate** with versions, **Edit** and resend, copy buttons, and editable email drafts.
- **Replies no longer just stop.** If Qwen4 crashes or freezes it restarts by itself, and the window reconnects.
- **Fewer made-up answers.** Questions about grades, deadlines, your calendar and inbox are looked up first, and the answer is checked against what was found. It also no longer says Gmail or the calendar is failing without trying.
- **People are looked up in People.** Questions about someone you know use your People tab.
- **Settings > Instructions.** Read and edit what Qwen4 is told. Your edits stay on your PC, and Approve can't be switched off there.
- **The black hole** looks the same everywhere, the side panel can be dragged wider, and it shows chats, web lookups, email work and pictures as they happen, with the tool in use clearly marked.

## 4.0.2

- **Approve cards show up much sooner.** In Chat the card appears as soon as it's made, and in the Approve tab within about 2 seconds. Asking to "add dinner on Saturday" goes straight to making the card.
- **Autopilot is back sooner.** It goes back to reading about 2 seconds after you chat instead of 20.
- **Telegram is in the black hole.** A message from you lights it up and dots fall in; a reply from the Secretary sends dots out. Only counts are kept, never the message text.
- **Smooth while you work in another window.** The animation now slows down only when other windows completely cover the Secretary. While it's visible it uses more processor time than 4.0.1.

## 4.0.1

- **A sharper black hole.** It's drawn at your screen's full resolution, so it no longer looks pixelated on big monitors. The gas is thin, sharp strands, the planets are crisp, and Home is zoomed out a little.
- **A starry sky.** Stars, star clusters and small galaxies turn with the black hole, and the picture fades smoothly into the page. It's all drawn in code.
- **Clearer Approve wording.** The button now says "4 waiting for approval" (or "4 for approval" in a narrow window). Approving works as before.
- **Fixed:** a notch in the bright ring while Qwen4 was thinking, and dust lagging while you drag the view.
- The sharper picture uses a bit more memory than 4.0.

## 4

Version 4 gives the whole app a new look. It's the same Secretary with the same features, and every change still waits for your Approve click.

- **A calm, dark new look.** Near-black background, thin type and thin lines instead of boxes. Soft gold is the one accent, and every page has its own pastel color.
- **No left menu.** A thin bar runs across the top of every page: a small **black hole** (click it for Home, hover it for a menu of every page with counts), the page name with its tabs, a gold **Approve** button with a count, the Qwen4 status, **Details** and Settings.
- **A new Home.** Today is now a galaxy. Your tools sit in the glowing disk around the black hole, and your pages orbit it as little planets. Each planet has one moon for every item waiting. Click a planet to open its page. Under it: the one thing that matters most right now (with its own buttons), colored number tiles, your lists, and an **Ask your Secretary** box at the bottom. **Esc** goes Home and **/** jumps to the ask box.
- **Fewer pages.** **Track** is now a tab in **People**, and **Habits** is a tab in **Inbox**.
- **Qwen4 from any page.** The Qwen4 button shows Ready, Starting or Paused, and **Turn on** restarts it from anywhere.
- **The black hole on other pages.** A small copy sits in a side panel (small on narrow windows). In **Settings → Black hole** pick Side panel, Small or Off, and Full or Lighter detail. It draws smoothly while you use the window, drops to 2 frames a second when the window isn't in front, and stops when it's minimized. It uses no graphics card, and Qwen4 runs just as fast with it open (about 40 tokens/s).
- **The shortcut wheel looks new** (black disc, thin lines, a gold arc on the choice you're on). Same 11 actions, same **Alt+`** key.
- **Faster Qwen4 on the build PC.** The engine settings were retuned (the first graphics card takes more of the model, a smaller expert cache, and it guesses two words ahead). The Secretary's own jobs took about 28% less time in tests. This needs **llama.cpp b13146 or newer**.

## 3.3.3

- **Approve right in the chat.** When you ask the Secretary to add an event or draft an email in Chat, the **Approve** card now shows up right under its reply, and also on the **Approve** page. Before, it could be easy to miss.
- **No fake "ready for approval".** The Secretary can no longer say "ready for your approval, press Approve" unless it really made an approval card in that turn. It also no longer shows its own internal "[done in that turn ...]" note in replies.
- Includes 3.3.2 (the Shortcut wheel opens on **Alt+`** only).

## 3.3.2

- **One key for the Shortcut wheel: Alt+`.** Hold it, move toward a choice, let go. The old Ctrl+Alt+Space and its backup keys are gone, and the wheel setting is gone with them. All the other hotkeys (Ctrl+Alt+S, E, D, R, A, W, P, C and G) work as before.

## 3.3

- **Smarter, fewer pings.** The same thing never pings you twice from different places (a deadline, a reminder and an email about one event now give you one ping), and each event gets one reminder instead of three. Press **Why?** on a card to see a short reason.
- **Better meeting times.** When someone asks to meet, the Secretary lists your free times, then the AI picks the three that fit your habits and what they asked for. The card shows quick picks right away and updates a few seconds later.
- **Coffee chats and intro calls.** It catches LinkedIn-style asks like "quick intro call", "Tue 2-4pm works best for me" or "sometime next week?". It only offers times inside their ranges, skips days you're out of office or on vacation (every day of a multi-day trip), and starts the reply with "Those times don't work for me, but I'm free ..." when nothing fits.
- **Time zones.** It reads "3pm London time" or "2 to 4 Eastern", shows both clocks on the card, and handles daylight saving correctly.
- **It knows who you are.** In **Settings → About me**, add your names, email addresses and time zone. It then never books a meeting "with you" and never saves you to People. Only what you type there is used.
- **An Approve page.** Calendar adds, email drafts and other changes now wait on their own **Approve** page in the sidebar, with a count, instead of sitting at the bottom of the chat. Nothing happens until you press Approve.
- **New hotkeys.** **Ctrl+Alt+C** turns highlighted text into a calendar event, and **Ctrl+Alt+G** drafts a reply to the email you have open. Both end in an **Approve** card. Nothing is added or sent on its own.
- **Shortcut wheel.** Hold **Alt+`** for a round menu at your mouse with 11 actions (Summarize, Explain, Define, Research, Chat, Who is this?, Calendar event, Reply draft, Remember, Watch, Solve). Move toward a choice and let go. It uses no memory or GPU while closed.
- **A friendly step-by-step guide:** [docs/GUIDE.md](docs/GUIDE.md).

## 3.2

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

## 3.1

- **Autopilot pings you less, and only when it matters.** It skips code and docs pages (GitHub, READMEs, Stack Overflow), checks your calendar so it doesn't suggest what's already there, and finds it isn't sure about wait quietly in the Inbox instead of popping up.
- **Autopilot cards open in the app.** Popup buttons now open inside the Secretary's own window instead of a separate browser window.
- **One app, one window.** The Secretary has its own window and icon (no more separate Chrome windows), and one taskbar icon.
- **🔬 Research** and **🧩 Screen Solve** have their own pages, and every sidebar section has a logo.
- **Explain, Define and Research** (Ctrl+Alt+E / D / R) open inside the app, in the same style as everything else.
- **Starts about 3× faster.** Qwen4 saves what it has already read, so it's fully ready about 25 seconds after starting instead of 75.
- **Honest status.** Today shows whether Qwen4 is loading, warming up or ready, and it no longer says "ready" while the first reply is still slow.
- **Telegram photos:** send a photo with "add this to my calendar" (or any question): it reads the photo and makes an Approve card.
- **Turn off closes everything** the Secretary started, even after a crash.
