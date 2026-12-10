<p align="center"><img src="docs/img/banner.svg" alt="Secretary: a private AI secretary for Windows" width="100%"></p>

<p align="center">
  🔵 <b>Calendar</b> &nbsp;·&nbsp; 🟠 <b>Deadlines &amp; email</b> &nbsp;·&nbsp; 🟢 <b>To-dos &amp; tracking</b> &nbsp;·&nbsp; 🟣 <b>People</b> &nbsp;·&nbsp; 🩷 <b>Needs you</b>
</p>

A private AI secretary for Windows. The AI (Qwen4) runs on your own PC, and your chats, email, notes and people stay there too.
It watches for plans, deadlines and promises, keeps your calendar and inbox under control, and remembers the people you meet.
**It never changes your calendar or sends anything without your Approve click.**

**Version 3.1** · [What's new](#whats-new-in-31) · [Install](#install) · [Safety](#safety)

> Screenshots use made-up demo data.

---

## ▌What's new in 3.1

- **One app, one window.** The Secretary has its own window and icon now (no more separate Chrome windows), and one taskbar icon.
- **🔬 Research** and **🧩 Screen Solve** have their own pages, and every section in the sidebar has a logo.
- **Explain, Define and Research** (Ctrl+Alt+E / D / R) open inside the app, in the same style as everything else.
- **Starts about 3× faster.** Qwen4 saves what it has already read, so it's fully ready about 25 seconds after starting instead of 75.
- **Honest status.** Today shows whether Qwen4 is loading, warming up or ready, and it no longer says "ready" while the first reply is still slow.
- **Telegram photos:** send a photo with "add this to my calendar" (or any question): it reads the photo and makes an Approve card.
- **Quit closes everything** the Secretary started, even after a crash.
- **Fewer false pings:** Autopilot skips code and docs pages and stays quiet when it isn't sure.

## ▌Today

<img src="docs/img/today.png" alt="Today page" width="100%">

Everything that needs you on one page, color-coded: 🩷 approvals, 🔵 what's next on your calendar, 🟠 deadlines from your calendar, Canvas and email, and 🟢 to-dos. Ask anything from the box at the bottom.
The chip at the top right shows Qwen4's status: **Loading**, **Warming up** (the first reply is slower), **Ready**, or **Paused** while the Image maker is on.

## ▌Chat

<img src="docs/img/chat.png" alt="Chat page" width="100%">

- One conversation in the app and on Telegram. It remembers what you tell it.
- Reads your **Calendar**, **Gmail** and **Canvas** (read-only), searches the web, and answers from your research briefs and `Documents\Secretary Library`.
- **Think** level: Off, Low, High or Extra high.
- **Telegram photos:** add a caption to say what to do. "Add this to my calendar", "remind me" or a question reads the photo's text (on your PC), then answers or makes an Approve card. "Make it night time" edits the photo. No caption saves a business card to People.

## ▌🩷 Autopilot

Reads the window you're using (on your PC) and spots plans, deadlines, promises and new people. Each find shows up as a popup and on Telegram with **Approve** or **Hold a time**. It suggests free times from your calendar and learns your habits (when you like to study, meet, work out). Press **Ctrl+Alt+W** to check the current window right away.
It skips banking and password pages, code and docs pages (GitHub, READMEs, Stack Overflow) and its own windows. Finds it isn't sure about wait quietly in the Inbox instead of pinging you.

## ▌🟠 Email

<img src="docs/img/email.png" alt="Email page" width="100%">

- Checks Gmail every 15 minutes and sorts new mail: school, jobs, money, people, newsletters, promos.
- **Urgent** emails (professors, interviews, security alerts, replies you're waiting on) ping you right away by popup and Telegram. 👍 / 👎 teaches it.
- **Reply drafts** in your writing style (learned on your PC from your Sent mail), saved to **Gmail Drafts** with a note each time. Drafts leave `[yes/no]` blanks; they never accept or decline for you. You send them yourself.
- Deadlines and events become 🔵 calendar cards, promises become 🟢 to-dos, new people become 🟣 "Save to People?" cards, bills go to Subscriptions.
- Evening summary, and a Sunday **tidy-up** card: archive promos you never open (after you approve) and links to unsubscribe.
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
- **Meeting prep** 15 minutes before: who's coming, recent emails with them, related to-dos, and a **Join** button. **Leave-by** reminders for in-person events. **Join now** 2 minutes before online ones.
- **Where was I?** after a break of 15+ minutes. Weekly to-do cleanup ("still need this?").

## ▌🔬 Research

<img src="docs/img/research.png" alt="Research page" width="100%">

- Highlight text anywhere and press **Ctrl+Alt+R**, or type a topic on the Research page.
- Pick a mode: sources and evidence, evidence for a claim, counter-arguments, statistics, or a background overview.
- It runs in the background with a progress bar, then writes a brief with sources and APA references (Markdown and PDF), saved to `Documents\Secretary Research`.
- Ask follow-ups on a brief ("find newer sources", "dig deeper") to make a new version. Chat can answer from your briefs too.

## ▌🧩 Screen Solve

<img src="docs/img/solve.png" alt="Screen Solve page" width="100%">

1. Press **Ctrl+Alt+A**. The screen dims.
2. Drag a box around the question, or press **Enter** for the whole screen. **Esc** cancels.
3. The **Solve** page opens with the answer first, then the steps.

- Press Ctrl+Alt+A again to add another screenshot to the same conversation. **New conversation** starts fresh. Ask follow-ups at the bottom.
- **Text only (OCR)**: Windows reads the words. Fast. **Image model**: Qwen4 looks at the screenshot (graphs, diagrams, math). Slower.
- Switching to Image model restarts Qwen4 (about 1–2 minutes).
- Screenshots stay in memory and are never saved to disk.

## ▌Hotkeys

Press **?** or **Keys** in the app to see these any time.

| Keys | What it does |
|---|---|
| **Ctrl+Alt+W** | 🩷 Autopilot: read this window now |
| **Ctrl+Alt+P** | 🟣 Who is this? (highlighted name) |
| **Ctrl+Alt+A** | 🧩 Screen Solve: drag a box around a question |
| **Ctrl+Alt+S / E / D** | 🟢 Summarize / explain / define highlighted text (opens as a panel in the app; **Esc** closes it) |
| **Ctrl+Alt+R** | 🔬 Research brief on highlighted text |

## ▌The app window

- The Secretary runs in **one window** with its own icon. Every hotkey and popup button opens inside it.
- **✕ hides the window**; the Secretary keeps working in the background (hotkeys, Autopilot, email checks, Telegram). Click its icon or the desktop shortcut to bring it back.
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
- `tests\safety.py` checks this.
- **Delete history** (chat, image prompts, Autopilot notes and habits) sends a text copy to your Recycle Bin, then removes it from the app, including Qwen4's saved warm-up copy.

## ▌Your data

| What | Where |
|---|---|
| Chats, to-dos, People, email summaries, Autopilot notes | `data\secretary.db` on your PC |
| Google, Canvas and Telegram keys | `data\vault.bin`, encrypted so only your Windows account can open it |
| Card photos | `data\people` |
| Qwen4's saved warm-up (for fast starts, about 400 MB) | `data\kvcache` |
| The app window's settings | `data\webview` |

Nothing is sent to an AI service. Google (Gmail, Calendar) and Telegram only see what they already handle; Telegram alerts show the subject and a one-line summary, or the sender only if you choose.
`data\` and `logs\` are never part of this repo.

## ▌Requirements

- Windows 10/11, Python 3.12+, Google Chrome (for PDFs) and the Microsoft Edge WebView2 Runtime (built into Windows 11).
- NVIDIA GPU(s). Built on an RTX 2060 6 GB + GTX 1660 6 GB with 16 GB RAM.
- A llama.cpp CUDA build and a GGUF model. These are too big for the repo, so download them separately.

## ▌Install

1. Put llama.cpp in `ai\llama\`. Rename `llama-server.exe` to `Secretary AI.exe`.
2. Put the model in `ai\model\`. If your file names or GPUs differ, edit `LLAMA_ARGS` in `app\config.py`.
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

Uses [llama.cpp](https://github.com/ggml-org/llama.cpp), [Qwen](https://github.com/QwenLM) models, [pywebview](https://github.com/r0x0r/pywebview) and [pypdf](https://github.com/py-pdf/pypdf). The old version also used [n8n](https://n8n.io), [Ollama](https://ollama.com) and [SearXNG](https://github.com/searxng/searxng).
