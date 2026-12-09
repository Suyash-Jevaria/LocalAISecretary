# Secretary

A private AI secretary for Windows. The AI (Qwen4) runs on your own PC. Your chats, notes and files stay on your PC.

## Features

- **Chat**: a desktop window and a Telegram bot, sharing one conversation. It remembers what you tell it.
- **Calendar and Gmail**: it reads them freely. Any change, including sending an email, waits for your **Approve** click.
- **Canvas**: due dates, grades and announcements. Read-only.
- **Reminders**: sent to Telegram. Check-ins at 9 AM and 9 PM. Quiet from 11 PM to 8 AM.
- **Web**: searches and reads pages. It never gets around CAPTCHAs.
- **Screen Solve** (**Ctrl+Alt+A**): drag a box around a question and get the answer first, then the steps. See below.
- **Hotkeys on highlighted text**: **Ctrl+Alt+S** summarize, **E** explain, **D** define, **R** research brief (sources and APA references, saved as Markdown and PDF).
- **Texts**: sent through Windows Phone Link, only after you say YES.
- **My sources**: answers from your research briefs and from `Documents\Secretary Library`.
- **Image maker** (optional): make and edit pictures on your PC, also from Telegram. See below.
- **Delete history**: one button for chat, one for image prompts. The history goes to your Recycle Bin as a text file.

## Screen Solve

1. Press **Ctrl+Alt+A**. The screen dims.
2. Drag a box around the question, or press **Enter** for the whole screen. **Esc** cancels.
3. The Screen Solve window shows your screenshot and the answer.

- Press Ctrl+Alt+A again to add another screenshot to the same window and conversation. **New conversation** starts fresh.
- Every answer is tagged with how it was read:
  - **TEXT ONLY (OCR)**: Windows reads the words. Fast. Can't see pictures.
  - **IMAGE MODEL**: Qwen4 looks at the screenshot. Handles graphs, diagrams and math. Slower (up to about a minute for a big screenshot).
- **Read with** redoes the last screenshot the other way.
- To pick which mode new screenshots use, change the **Screen:** dropdown in the main window. Switching restarts Qwen4, which takes about 1–2 minutes. With Text only, Qwen4 runs at full speed.
- Screenshots stay in memory and are never saved to disk.

## Image maker

Press **Images** in the main window, then **Turn on**.

- Qwen4 pauses while it's on (the graphics cards can't hold both). **Turn off** brings Qwen4 back in about 1–2 minutes.
- Describe a picture and press **Make it**: about 30 s each.
- **Edit a photo…**, paste one (Ctrl+V) or press **Edit this**, then describe the change: about 1.5–2 minutes.
- Pictures are saved to `Documents\Secretary Images`. **Delete** sends one to the Recycle Bin. **Move to Non P** hides it from the gallery; **Show Non P** shows those.
- Telegram: send a photo with a caption ("make it night time") to edit it. `/images on` and `/images off` switch it.
- Don't make sexual or harmful pictures of real people. It hurts them and is illegal in many places.

## Requirements

- Windows 10/11, Python 3.12+, Google Chrome.
- NVIDIA GPU(s). Built on an RTX 2060 6 GB + GTX 1660 6 GB with 16 GB RAM.
- A llama.cpp CUDA build and a GGUF model. These are too big for the repo, so download them separately.

## Install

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
5. Run `py -m pip install pypdf`.
6. Double-click `Secretary.pyw`.

## Connect your accounts

Keys are kept in an encrypted vault (`data\vault.bin`) that only your Windows account can open.

- **Google**: press **Connect Google** in the app. You need your own OAuth client.
- **Canvas**: press **Canvas**. Enter your school's Canvas address and an access token (Canvas → Account → Settings → New Access Token), then press **Save & test**.
- **Telegram**: run this once in PowerShell, in this folder:
  ```powershell
  py -I -c "import sys; sys.path.insert(0,'.'); from app import vault; vault.put('telegram', {'token': 'BOT_TOKEN', 'chat': 'YOUR_CHAT_ID'})"
  ```

## Safety

These rules are built into the code, not just the AI's instructions:

- Calendar changes, emails and texts happen only after you press Approve. `tests\safety.py` checks this.
- Canvas is read-only.
- Phone numbers must come from you or your contacts, never from the AI.
## Files

```
Secretary.pyw   start here
app\            the app
tests\          safety.py, smoke.py
TESTING.md      checklist for testing by hand
```
