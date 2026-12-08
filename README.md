# Local Secretary

A private AI secretary for Windows. The AI runs on your own PC, so your chats, notes and files are never sent to an AI company.

**Get the current version (v2.1)** from the [Releases page](https://github.com/Suyash-Jevaria/LocalAISecretary/releases/latest). Its code is on the [`v2` branch](https://github.com/Suyash-Jevaria/LocalAISecretary/tree/v2).
This `main` branch holds the old version (Docker, n8n and Ollama). It is no longer updated.

## What it does

- **Chat**: a desktop window and a Telegram bot, sharing one conversation. It remembers what you tell it.
- **Calendar and Gmail**: it reads them freely. Any change, including sending an email, waits for your **Approve** click.
- **Canvas**: due dates, grades and announcements. Read-only.
- **Reminders**: sent to Telegram. Check-ins at 9 AM and 9 PM. Quiet from 11 PM to 8 AM.
- **Screen Solve** (**Ctrl+Alt+A**): drag a box around a question and get the answer first, then the steps. It can read just the text (fast) or look at the picture with the image model (graphs, diagrams, math).
- **Research** (**Ctrl+Alt+R** on highlighted text): a brief with sources and APA references, saved as Markdown and PDF.
- **Quick hotkeys** on highlighted text: **Ctrl+Alt+S** summarize, **E** explain, **D** define.
- **Texts**: sent through Windows Phone Link, only after you say YES.
- **Your sources**: answers from your briefs and your library folder.

## Needs

- Windows 10/11, Python 3.12+, Google Chrome.
- An NVIDIA GPU. Built on an RTX 2060 6 GB + GTX 1660 6 GB with 16 GB RAM.

To set it up, see the README in the [latest release](https://github.com/Suyash-Jevaria/LocalAISecretary/releases/latest).

## Safety

- Calendar changes, emails and texts happen only after you press Approve. This is enforced in the code and tested.
- Canvas is read-only.
- Keys are stored encrypted, and only your Windows account can open them.

## License

[GPL-3.0](LICENSE). You can use, change and share this project. If you share a changed version, it must also be GPL-3.0, with its source code available.

## Credits

Built with help from Claude (Anthropic). Uses [llama.cpp](https://github.com/ggml-org/llama.cpp), [Qwen](https://github.com/QwenLM) models and [pypdf](https://github.com/py-pdf/pypdf). The old version also used [n8n](https://n8n.io), [Ollama](https://ollama.com) and [SearXNG](https://github.com/searxng/searxng).
