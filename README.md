<p align="center"><img src="docs/img/logo.png" alt="Orbitary logo: a black hole with a ring of gold light" width="128"></p>

<h1 align="center">Never lose a plan in your messages</h1>

<p align="center">Orbitary is a free AI assistant for Windows. It notices plans on your screen and offers to handle them.<br>It runs on your own PC, and <b>nothing happens until you click</b>.</p>

<p align="center"><b><a href="../../archive/refs/heads/main.zip">Download</a></b> · <a href="#install">Install</a> · <a href="#try-it-first">Try it first</a> · <a href="docs/FEATURES.md">All features</a> · <a href="docs/GUIDE.md">Guide</a></p>

https://github.com/user-attachments/assets/143c8c6d-5216-4552-afe0-044ca41709a1

1. **It notices.** A friend asks if you're free Thursday.
2. **It offers.** Three times you're free, and a reply to copy.
3. **You decide.** One click puts it on your calendar.

**Beta 5.0** · Windows 10/11 · one NVIDIA card with 6 GB or more · no AI account or subscription

## What it does

<img src="docs/img/autopilot.png" alt="Orbitary finds three free times for a friend who asked to meet. Made-up data." width="100%">

| | |
|---|---|
| **Autopilot** | Spots meeting requests, events, deadlines, promises and new people |
| **Chat** | Answers from your calendar, email, files, notes and the web |
| **Email** | Sorts Gmail, flags what's urgent, drafts replies. Nothing is sent until you press Approve |
| **People** | Remembers who you met, follow-ups and birthdays |
| **Research** | Writes briefs with sources and APA references |
| **Study tools** | Canvas due dates, and step-by-step explanations of what's on your screen |
| **Phone** | Chat and approve through Telegram |

[See everything, with pictures](docs/FEATURES.md)

## Try it first

The first time you open it, you try the main idea right away with made-up messages: a friend asks to meet, and you pick a time. Then it checks your PC and offers the AI download. While that runs, or if you skip it for now, you can try email, people and chat.

To look around the whole app with made-up data, run `py Orbitary.pyw --demo`.

## Install

**You need:** Windows 10 or 11, one NVIDIA card with 6 GB or more, a driver from 2024 or later, and [Python 3.12+](https://www.python.org/downloads/).

### Will it run on my PC?

- **One NVIDIA card with 6 GB or more:** it should. With 16 GB of RAM, pick **Full**. With 8 GB, pick **Light**, which makes more mistakes.
- **Two NVIDIA cards:** it should, but it uses only the one with more memory.
- **RTX 50 series:** probably, but it's not tested yet.
- **Not supported:** NVIDIA cards with 4 GB, AMD or Intel graphics, Mac and Linux.

"Should" means it's built for that PC but still needs testing. Setup checks your PC before you download anything big.

### Steps

1. Download this project (**Code → Download ZIP**) and unzip it.
2. Double-click **`Install.bat`**. It adds two small Python packages and opens Orbitary.
3. Follow the screens. Pick a model and it downloads while you try things. You can pause and carry on later.

| Model | Download | RAM | Best for |
|---|---|---|---|
| **Full:** Qwen4 35B, 2.6-bit | 24 GB | 16 GB | Best answers. What the app was built with |
| **Light:** Qwen3.5 4B | 3.5 GB | 8 GB | Smaller PCs. Makes more mistakes |

Google, Telegram and Canvas are optional. Setup walks you through each one, or you can skip them. After that, open Orbitary with `Orbitary.pyw`, or turn on **Settings → Start with my PC**.

> **This is a beta.** The app was built on a PC with two 6 GB cards. The one-card settings are worked out from those measurements and haven't been tested with a real model yet. If yours struggles, please [open an issue](../../issues) with your card and RAM.

## How it works

```mermaid
flowchart LR
  S[Your screen] -->|text only| A[Autopilot]
  G[Calendar and Gmail] -->|read| Q
  A --> Q[Qwen on your PC]
  C[Chat or Telegram] --> Q
  Q -->|can only prepare a change| P{You press Approve}
  P -->|yes| D[Calendar, Gmail, texts]
  P -->|no| X[Nothing happens]
```

- **A 35B model on a 6 GB card:** Qwen4 is a mixture-of-experts model, so only a few parts work on each word. The parts live in normal RAM, and the graphics card keeps a cache of the busiest ones.
- **The Approve lock is in the code, not the AI's instructions.** Every request that would change Google is refused unless it runs right after your click. See `app/google.py` and `tests/safety.py`.
- **Few moving parts:** Python's standard library, SQLite, plain HTML, and llama.cpp. Two Python packages.

## Privacy

- Your chats, notes, people and email summaries stay in `data\` on your PC. Keys are encrypted for your Windows account.
- Nothing is sent to an AI service. Google and Telegram see only what you connect, and web research visits the sites it reads.
- Autopilot skips password, banking, sign-in and private windows. Pause it or turn it off any time.

## Good to know

- Windows and NVIDIA only for now.
- Google asks you to make your own free key, which takes about 10 minutes. While that key is in "Testing", Google signs you out every 7 days.
- AI makes mistakes. Read a card before you approve it.
- One person maintains this in their spare time, so replies can take a few days. See [CONTRIBUTING](CONTRIBUTING.md).

## License and credits

Orbitary is open source under [GPL-3.0](LICENSE). Copyright 2026 Suyash-Jevaria. You can use it, change it and share it. If you share a copy or your own version, it must stay under GPL-3.0, include the source code and keep the copyright notice.

Uses [llama.cpp](https://github.com/ggml-org/llama.cpp), [Qwen](https://github.com/QwenLM) models ([Ora](https://huggingface.co/oracomputing/Qwen4-35B-A3B-Ora-GGUF) and [Unsloth](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) versions, Apache 2.0), [pywebview](https://github.com/r0x0r/pywebview) and [pypdf](https://github.com/py-pdf/pypdf).
