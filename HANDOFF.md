# Local Secretary: handoff (desktop PC build)

Originally built on a laptop (Ryzen 5 8645HS, Radeon 760M iGPU, ~14 GB RAM, qwen3.5:4b + qwen3.5:9b). Rebuilt and extended on
this desktop on 2026-12-01. Everything below describes the desktop.

## This PC
| | |
|---|---|
| CPU / RAM | Ryzen 5 1600X (6C/12T) / 16 GB |
| GPUs | RTX 2060 6 GB (display attached; ~0.5–1.6 GB used by Windows) + GTX 1660 6 GB, both CUDA 7.5 (Turing) |
| Board | Gigabyte AX370-Gaming K5. **RTX 2060 in the top slot links at PCIe x1** (should be x8): reseat/clean it. GTX 1660 at x8. |
| OS / tools | Windows 11 Pro, Docker Desktop 4.101 (WSL 2), Ollama 0.40.19, Python 3.14 (`py`), Chrome (no Edge) |
| Time zone | America/Los_Angeles |

## What it does
Everything from the laptop (Telegram + desktop chat sharing one conversation; Google Calendar read/add, Gmail read/search/draft only;
Canvas read-only; SearXNG web search; notes, to-dos, timed reminders; two-model routing with `research:` / `quick:`; memory; live
progress; 9 AM / 2 PM / 9 PM / Sunday check-ins; event reminders; Canvas and email alerts; quiet hours 11 PM–8 AM), plus:

- **Secretary Windows app** (`tools/secretary_app.pyw`, stdlib tkinter + ctypes): one-click start (Ollama, Docker, compose, model
  warm-up, chat window), status window, **Turn off** (stop containers, unload models, optional quit Docker), global hotkeys,
  research popups, PDF printing via headless Chrome. Desktop shortcut + Start-menu entry "Secretary" (pythonw -I).
- **Research desk** (helper): background research for papers → versioned briefs with APA 7 bibliography, verified quotes,
  document page `/research/doc?id=N`, follow-ups (dig deeper / newer sources / counter-evidence / read full paper / remove source /
  free-text ask) that create v2, v3..., Markdown + PDF per version in `Documents\Secretary Research`.
- **Quick hotkeys**: Ctrl+Alt+S summarize, E explain, D define (helper `/api/quick`, fast model).
- **Library ("ask your sources")**: BM25 over research-brief sources + files in `Documents\Secretary Library`; chat tool `my_sources`
  and `sources:` prefix.
- **Application tracker**: chat tool `applications`, deadline reminders 7/2/1/0 days, in check-ins, sidebar.
- **Not-24/7 handling**: `last_alive` stamp; on start one catch-up check-in for the latest missed slot (< 12 h); Telegram messages sent
  while off are answered with a "you sent this at…" note; late reminders marked; research jobs resume.
- **Memory**: last 60–80 messages (`HISTORY_TURNS` 60, dropped in blocks of `HISTORY_BLOCK` 20 so the prompt prefix stays cacheable; `CONV_KEEP` 200 on disk, trimmed 100 at a time); lasting facts + **short-term facts with an `until` date** (deleted 7 days after); dates in facts force
  short-term. **Dates** ("next Thursday", "tomorrow") are resolved in code (n8n Route node + helper) and attached to the prompt.

### Added later (Dec 1, evening)
- **Fake-confirmation guard**: after each chat reply the helper compares claims ("I've added...", `CLAIM_RE`) with the n8n tools that
  ran; retries once, else an honest "I didn't do that". History stores each reply's tools and hides unbacked claims from the model.
- **Fast paths** (skip the n8n agent: faster and the model can't skip the tool): texts (`TEXT_CMD` → `fast_text`), follow-ups
  "always remember:" (`ABOUT_CMD`), "delete expense #N", `sources:`, and YES/NO answers to pending questions.
- **Contacts**: `/contacts` page + `/api/contacts` (GET; POST replaces the list after validation). `contact_cmd` fast path
  (CONTACT_SET/SAVE_AS/LAST_AS/DEL/LIST) runs before texting; explicit edits overwrite. `contact_names` = name, its "/" parts, aliases;
  `find_contact` matches on those. AI planner: a saved name must appear in the latest message, and a typed number beats the chat history.
- **Texting planner** (`plan_text(text, history)`): exact regexes first (number+body, name at number, saved name), else one
  `fast_json` call with contacts, last draft and recent chat. Code checks the result: the number must appear in the message or chat, or
  belong to a contact whose name was said, or be the last draft's number with him/her/same. The instruction is stripped from the body.
  `intent: not_texting` → `fast_text` returns None and `run_chat` falls through to n8n. `looks_like_text` routes any text/sms word,
  number+verb, saved or last-draft name, or pronoun after a draft.
- **Pending questions** (`set_pending`/`handle_pending`, state.json, 1 h): send a text, add a flyer's event, add a voice note's action items.
- **Phone Link texts**: approved texts go to `data/outbox.json`; the Secretary app polls `/api/outbox` (that poll also marks the app alive,
  `phonelink_ready()`), runs `tools/phonelink_send.ps1` (UI Automation: NewMessageButton → To `TextBox` → `InputTextBox` →
  `SendMessageButton`, with focus/recipient/text checks), posts `/api/outbox/result`. Phone Link's `sms:` handler does not prefill on this PC.
- **Voice**: faster-whisper 1.2.1 `small` int8 on CPU in the helper (model in `./models`, ~464 MB). PyAV 19 removed an argument that
  faster-whisper's decoder passes, and no PyAV < 15 wheel exists for Python 3.12, so `decode_audio16k()` decodes with PyAV itself.
  Telegram voice/audio → transcribe → chat (or voice note if it starts with "note to self"). App mic → `/api/voice`.
- **Vision**: qwen3.5-9b-gpu with `images` (`fast_json`/`fast_text_reply`). Telegram photos → `handle_image` (flyer/receipt/homework/
  whiteboard/question). Ctrl+Alt+V → app screenshot (PowerShell, DPI-aware, ≤1600 px) → `/api/vision` mode=screen.
- **About me**: `data/about_me.txt` (≤6000 chars), prepended to `profile_text()` for every request, check-ins and memory de-dup. `/about`.
- **Features guide** `/features`, **privacy dashboard** `/privacy` (+ `/api/privacy`, `/api/privacy/delete`, `/api/privacy/export`).
- **Expenses**: `data/expenses.json` (from receipt photos). **Contacts**: `data/contacts.json`. **Notes**: `Documents\Secretary Notes`
  (mounted `/notes`, also indexed by the library).
- **Backups** (Secretary app): zip of data/ (minus library_cache), .env, Secretary Research/Notes/Library → `tools/backup_crypto.ps1`
  (AES-256-CBC + HMAC-SHA256, PBKDF2-SHA256 200k, format `SSBK1`) → `Documents\Secretary Backups`, keep 14. Password DPAPI-protected at
  `%APPDATA%\LocalSecretary\backup-password.bin`, passed on stdin. Runs on Turn off and at start if > 24 h. Restore: `tools/restore_backup.ps1`.
- **Windows integration**: shortcuts carry AppUserModelID `LocalSecretary.App` (Start menu, desktop; DesktopHub launches
  `shell:AppsFolder\LocalSecretary.App`; DesktopHub's `data/config.json` apps list has "Secretary", backup `config.backup-before-secretary.json`).

## Architecture
| Piece | Where | Notes |
|---|---|---|
| Ollama | Windows host, 127.0.0.1:11434 | Containers reach it at `host.docker.internal` (works with the default 127.0.0.1 binding on Docker Desktop). |
| n8n 2.x | Docker, host 127.0.0.1:5679 → 5678 | Workflows + Google OAuth credentials |
| SearXNG | Docker, 127.0.0.1:8888 | JSON on; **Crossref + OpenAlex enabled** (science category also has PubMed, Europe PMC, Semantic Scholar; Google Scholar and arXiv usually refuse) |
| helper | Docker, 127.0.0.1:8090 | Python stdlib + pypdf. Mounts `./data`, `../Secretary Research`, `../Secretary Library` (ro), n8n volume (ro, progress) |
| Secretary app | Windows host, pythonw | Talks to helper/Ollama over localhost; prints PDFs with `chrome --headless --print-to-pdf` (own profile in %TEMP%) |

Workflow IDs: `SecChatV2000000001` (webhook `secretary-chat-v2`), `SecCheckins00001` (`secretary-checkin`, body `{"kind":...}`),
`SecReminders0001`, `SecCanvasAlerts1`, `SecEmailAlerts01`. Published now: Chat v2, Check-ins, Canvas alerts. Reminders + Email alerts
are published by `enable-google-jobs.bat` after Google sign-in.

New helper endpoints: `/api/research` (GET list, POST new), `/api/research/followup`, `/api/research/pdf-needed`, `/research/doc|file|pdf`,
`/api/quick`, `/library`, `/applications`, `/watch`. Data: `data/research/<id>.json` (versions), `data/research_desk.json` (queue),
`data/applications.json`, `data/watches.json`, `data/library_cache/`.

## Models: what must stay in sync
| Setting | Value | Where |
|---|---|---|
| Fast model | `qwen3.5-9b-gpu` = `qwen3.5:9b` + `PARAMETER num_gpu 99` (`ollama/Modelfile.fast`) | `FAST_MODEL` in `tools/build_workflows.py`, `.env` (helper), helper default |
| Research model | `qwen3-14b-gpu` = `qwen3:14b` + `num_gpu 99` (`ollama/Modelfile.research`) | `RESEARCH_MODEL` in build_workflows.py and `.env` (Research desk) |
| Syllabus model | `qwen3:14b` (plain; ctx 12288 doesn't fit fully on GPU) | `SYLLABUS_MODEL` in `.env` |
| Fast num_ctx | **65536** | `FAST_CTX` in build_workflows.py, helper.py, secretary_app.pyw (warm-up) |
| Research num_ctx | **12288** (16384 tested: spills, 1.3 tok/s) | `RESEARCH_CTX` in build_workflows.py and helper.py |
| Academic policy prompt | adult student; answer sensitive academic topics factually; decline only serious-harm how-tos | `ACADEMIC` in build_workflows.py (chat + research system prompts) = `ACADEMIC_NOTE` in helper.py (quick, desk, library) |
| Node names | "Fast model", "Research model" | build_workflows.py `FAST_NODE`/`RESEARCH_NODE` = helper `STEP_LABELS` keys |
| Ollama env (user vars) | `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_NUM_PARALLEL=1` | Windows user environment |

Rebuild the GPU variants on a new PC: `ollama pull qwen3.5:9b`, `ollama pull qwen3:14b`, then
`ollama create qwen3.5-9b-gpu -f ollama\Modelfile.fast` and `ollama create qwen3-14b-gpu -f ollama\Modelfile.research`.
If num_ctx differs between n8n and the helper, Ollama reloads the model on every switch (big slowdown).

Change models: edit build_workflows.py + `.env`, run `py tools\build_workflows.py`, then for each changed workflow
`docker compose exec -T n8n n8n import:workflow --input=/import/workflows/<ID>.json` and `n8n publish:workflow --id=<ID>`,
then `docker compose restart n8n` (import unpublishes; publish applies after restart), and `docker compose up -d --build helper`.

## GPU measurements and why these settings
| Test | Result |
|---|---|
| qwen3.5:9b auto split | 31/33 layers on GPU (15% CPU), **21 tok/s** |
| qwen3.5:9b `num_gpu 99` | 100% GPU, **31 tok/s** (both GPUs ~35%/55%, layer split alternates) |
| qwen3:14b auto / `num_gpu 99` | 20% CPU **8 tok/s** / 100% GPU **22 tok/s** (2060 ~350 MB free at 8K); full 12K prompt: 14.9 tok/s gen, ~100 tok/s read |
| qwen3.5:27b | 69% CPU, first research step 4m10s, blocked chat ~10 min → **dropped** |
| Fast model context | 64K 7.8 GB, 128K 9.8 GB (both 100% GPU, same speed); 192K/256K out of memory |
| `OLLAMA_NUM_PARALLEL=2` | 2 simultaneous requests 10.3 s vs 17.1 s (+58% throughput), fits at 64K×2 and 14B 8K×2, **but one GPU hang** (2060 stuck at 100%, no progress, needed an Ollama restart) when a check-in and a chat overlapped → **reverted to 1** |
| Prompt reading | only ~100–300 tok/s; the 1660 runs at 100% while the 2060 waits. Likely the x1 link + slower 1660. Re-test after reseating. |
| Model switch fast ↔ research | ~12–15 s (both don't fit together) |

Row/tensor split isn't exposed by Ollama and llama.cpp marks row split deprecated; with a x1 link it would be slower anyway.

## Timings vs the laptop
| | Laptop | This PC |
|---|---|---|
| Everyday reply | 15–40 s | **4–15 s** (first after start ~19 s; while a check-in runs ~29 s) |
| Research route reply | ~2 min (9B) | **42 s** (14B on GPU), +12–15 s model swap |
| Check-in | ~18 s | ~20–60 s (runs async; measured from logs) |
| Research desk brief (8 sources) | n/a | **3.5–4.4 min**; follow-up version ~4 min |
| Quick explain | n/a | 5–25 s (25 s included swapping out the 14B) |
| Ask your sources | n/a | ~26–28 s |
| Cold start (Docker off) → ready | n/a | **25 s** |

## Hard-won gotchas (both machines)
- **Never re-import `credentials/credentials.json` after Google sign-in.** On this PC it was imported once on the fresh n8n, before sign-in.
- Import unpublishes a workflow: always re-publish, then `docker compose restart n8n`.
- **Git Bash rewrites `/import/...` into `C:/Program Files/Git/import/...`** in `docker compose exec` commands: set `MSYS_NO_PATHCONV=1`.
  (It also mangles `\\` in heredocs: write patch scripts to files.)
- **Ollama started from an automation shell can die with the shell**; start it with `explorer.exe "...\ollama app.exe"`.
  GPU discovery takes ~25 s, longer than the tray app's 10 s wait, so the first start can look like it failed.
- PowerShell/Python file writes: UTF-8 without BOM. Windows Python has no tz database (`zoneinfo` fails): test time logic in the container.
- Small models are bad at date math: keep the explicit date list (now 14 days) **and** the code resolver for "next Thursday".
- Telegram: only one machine may poll the bot (HTTP 409).
- Google OAuth redirect: `http://localhost:5679/rest/oauth2-credential/callback` (unchanged).
- Docker Desktop's winget silent install passes `--accept-license`: install it interactively so the user accepts the license.
- Edge isn't installed here: the app and Secretary.bat fall back to Chrome `--app`.
- The helper reads n8n's SQLite read-only for progress; schema changes only break progress steps.
- qwen3.5 is a hybrid (recurrent + attention) model: big contexts are cheap, but prompt-cache reuse across slots is limited
  ("forcing full prompt re-processing" in the log) and parallel slots hung once.

## More gotchas (added later)
- Small models copy earlier fake confirmations from history: keep the claim guard and the tool-tagged history.
- Telegram refuses `sms:` URLs on buttons and doesn't open them from HTML links on the user's phone.
- The computer-use screenshot tool minimizes windows it isn't allowed to show; restoring them via ShowWindow can leave Tk windows tiny.
- Docker Desktop is quit by the app's Turn off; start it before `docker compose build`.
- Windows Python lacks tzdata: run time-zone tests inside the helper container.

## Status / not done
- **Connected and tested:** Telegram, Google Calendar (read + add), Gmail (read + drafts), Canvas (token), all 6 workflows published.
- **Tested end to end on this PC:** chat, dates, memory, About me, research briefs + follow-ups + PDFs + progress pages, quick explain,
  ask your sources, applications, timed reminders (fired on time), check-ins (to log), texts (copy version), follow-ups (Gmail checker run),
  voice (dictation + voice note, synthetic speech), photos (flyer → pending calendar, receipt → expense), Ctrl+Alt+V (screen explain),
  privacy page + export, backup encryption round trip, Phone Link compose (filled To + text, Send enabled, NOT pressed).
- **Not yet tested:** a real Phone Link send (needs the user's OK and a recipient), a backup made by the app (needs the user's password),
  S/E/D/V hotkeys pressed on the keyboard, Telegram voice/photo messages from the phone, follow-up reply detection with a real reply.
- **Not built:** study planner, read-aloud, Google Docs copy of briefs.
- **Hardware:** reseat/clean the RTX 2060 (x1 → x8), then re-measure prompt speed.

## Moving to another PC
Copy the folder; copy `.env` privately. `data/` holds notes, memories, conversations, briefs, applications and watches.
Google credentials live in the n8n Docker volume and don't move: import `credentials/credentials.json` once on the fresh n8n, then sign in.
Recreate the two GPU model variants (above) and set the three Ollama user environment variables.

- **Removed 2026-12-02** (user's request): price watch (`price_watch` tool, `/watch`, watch_worker) and follow-ups
  (`followups` tool, `/followups*`, workflow `SecFollowups0001`, now unpublished in n8n; its JSON is no longer generated). The chat agent now
  has 11 tools. `data/watches.json` / `data/followups.json` were empty and are left in place, unused.

## Public repo (GitHub), 2026-12-04

- License GPL-3.0. `.gitignore` keeps out `.env`, `data/`, `credentials/`, `workflows/` (generated), `models/`, `selftest-report.md`.
- No personal defaults in code: `TIMEZONE`, `TIMEZONE_LABEL`, `HOME_AIRPORTS`, `WEATHER_PLACES`, `SEARXNG_SECRET` come from `.env`
  (`build_workflows.py` reads `.env`, then `.env.example`; `__TZ__`/`__TZLABEL__` placeholders are filled in when writing the workflows).
  SearXNG's key is passed as `SEARXNG_SECRET` (`start.bat` creates a random one if missing).
- `deploy.bat` = build workflows + rebuild helper + import/publish every workflow + restart n8n. It never imports credentials.
- `tools/install_shortcuts.ps1` makes the desktop/Start menu shortcuts with AUMID `LocalSecretary.App` (IPropertyStore).
- Examples and tests use made-up names and 555 numbers only.
