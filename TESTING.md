# Orbitary: test checklist

Tick each box as you go. Voice is not built yet, so it isn't here.

## 1. Start and stop
- [ ] Double-click **Orbitary** on the Desktop. The window opens and the model shows "ready" within about a minute.
- [ ] Start it from the Start menu (type *Orbitary*) while it's already running. The same window comes back (no second copy).
- [ ] **Turn off** in the window, then start it again. Your chat history is still there.

## 2. Chat and memory
- [ ] "hi". The reply comes in about 3 s.
- [ ] Ask something, then a follow-up that only makes sense with context ("and what about the second one?"). It remembers.
- [ ] "always remember I like short answers". It shows up in the sidebar memories. Click ✕ on it, and it's gone.
- [ ] Fill in the **About me** page, then ask "what do you know about me?". It uses what you wrote.
- [ ] "What is the date next Tuesday?". The date is correct.
- [ ] "what did we talk about yesterday?". It searches past conversations.

## 3. To-dos and reminders
- [ ] "add buy shampoo to my to-dos". It appears in the sidebar. Tick ✓ and it's done.
- [ ] "remind me in 5 minutes to stretch". A 🔔 arrives on Telegram on time.

## 4. Calendar and Gmail (hard lock: nothing changes without your OK)
- [ ] "what's on my calendar tomorrow?". It lists your real events.
- [ ] "what's the address in my next event?". It opens the event details (read-only).
- [ ] "add lunch with Sam Friday at noon". It shows an approval card. Press **No**, then check Google Calendar: no new event.
- [ ] Same again, press **Yes**. The event appears in Google Calendar.
- [ ] "do I have unread emails from today?". It counts or lists them.
- [ ] "draft a reply to the last email from X". You get an approval card. After Yes it's only a **draft** in Gmail.
- [ ] "email <your own address>: orbitary test". The card shows the To, Subject and full text. **No** sends nothing; **Yes** sends it and it arrives.

## 5. Canvas
- [ ] The **Canvas** button shows "Canvas ●". Click it: the panel says "Connected · N active courses". **Check now** refreshes it.
- [ ] In the panel, paste a wrong token and press **Save & test**. It's refused, and Canvas still works afterwards.
- [ ] "what's due this week?". It lists real assignments.
- [ ] "what's my grade in <class>?" and "any new announcements?".

## 6. Web
- [ ] "news today about <topic>". It answers with links.
- [ ] "how late is the main library open?". It reads a real page.

## 7. Research desk
- [ ] Highlight a sentence anywhere and press **Ctrl+Alt+R**. The research window opens with your text. Pick a mode (Sources, Evidence, Counter, Stats, Overview) and start.
- [ ] The progress bar moves with the step, the %, the elapsed time and the ETA. The chat window's research strip shows it too.
- [ ] When it's done: the brief opens, the sources have APA references, and the .md and .pdf are in `Documents\Orbitary Research`.
- [ ] Under a finding, click **Dig deeper** (or type a follow-up). You get "Making version 2" with a bar, then v2.
- [ ] **Remove this source** on one source. The new version drops it.
- [ ] "sources: <something from the brief>". The answer cites your brief.

## 8. Quick hotkeys (on highlighted text)
- [ ] **Ctrl+Alt+A** (Screen Solve): the screen dims and says which mode it will use. Drag a box around a multiple-choice question. The Screen Solve window shows the screenshot, a TEXT ONLY (OCR) or IMAGE MODEL tag, then "Answer: ..." and why. Esc cancels; Enter takes the whole screen.
- [ ] Press Ctrl+Alt+A again with the window open: the new screenshot is added to the same window (no new window), and a follow-up like "compare the two" knows about both.
- [ ] In the window, open "What it read", change a number, press **Solve again**: the answer follows the new text.
- [ ] **Read with**: press the other mode. Text only redoes it at once; Image model (if off) asks to restart Qwen4, shows a loading bar, then redoes it.
- [ ] Main window **Screen:** dropdown: switch to Image model and back to Text only. A loading bar shows the restart; afterwards normal replies are full speed again.
- [ ] **New conversation** clears the window; the next screenshot starts fresh.
- [ ] **Images** → **Turn on**: the loading bar runs, the top bar says QWEN4 · PAUSED, and chat waits. **Make it** draws a picture in about 30 s with a live preview.
- [ ] **Edit this** on a picture, describe a change: the edit keeps the picture's shape and only changes what you asked (about 1.5–2 min).
- [ ] **Move to Non P** hides a picture; **Show Non P** shows it; **Move back** returns it. **Delete** puts it in the Recycle Bin.
- [ ] **Turn off (back to chat)**: Qwen4 is back and answers in about 1–2 minutes.
- [ ] **Delete history** (main window and Images window): a text file with the history appears in the Recycle Bin; the chat / prompt list is empty; notes, to-dos and pictures are still there.
- [ ] **Ctrl+Alt+S** summary, **Ctrl+Alt+E** explanation, **Ctrl+Alt+D** definitions. Each one opens its popup.
- [ ] In the popup, type a follow-up question and press Enter. It answers about the same text.
- [ ] **Copy** copies the answer. **Research this** opens the research window. **Esc** closes the popup.
- [ ] Your clipboard still holds what you copied before pressing the hotkey.

## 9. Telegram
- [ ] Send "what's on my calendar tomorrow?". You get the same answer as in the window, and it's in the same conversation.
- [ ] Ask it to add an event. Yes/No buttons appear on Telegram; press **No** and nothing changes.
- [ ] `/new` starts a fresh conversation and `/memory` lists memories.

## 10. Texts (Phone Link, your YES every time)
- [ ] "text <your own number>: orbitary test". It shows the exact text and asks for approval.
- [ ] **No** sends nothing. **Yes** sends it through Phone Link and you get "Sent".
- [ ] "Mom's number is 555-...", then "text Mom hi". It uses the saved contact.

## 11. Scheduled check-ins
- [ ] At 9 AM you get the morning briefing on Telegram (schedule, due dates, email, to-dos, weather).
- [ ] At 9 PM you get the evening wrap-up.
- [ ] A calendar event 1 hour away gets a reminder before it starts.
- [ ] Between 11 PM and 8 AM, messages wait until 8 AM (except your own reminders).

## 12. Install and update
- [ ] `Orbitary-Setup.exe` on a PC without Orbitary: opens by itself, maximized, and no web browser appears.
- [ ] Close Orbitary in the middle of the AI download and open it again: the download carries on, with its bar.
- [ ] `Orbitary-Setup.exe` on a PC with an older version: chats, settings and the AI are still there.
- [ ] Settings > Setup shows the folder, and Open folder opens it.

## 13. Automatic checks (run in PowerShell in the Orbitary folder)
- [ ] `py -X utf8 tests\setup_test.py`: all good. Setup, downloads, graphics cards and updates.
- [ ] `py tests\safety.py`: 11/11 pass. These check that the calendar and email lock holds.
- [ ] `py tests\smoke.py`: everything passes, and your real conversation is untouched afterwards.
