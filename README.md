# JARVIS AI Assistant

A Windows desktop voice companion built with PySide6, Faster-Whisper, Windows SAPI and the OpenAI API.

## Experience

- Small transparent, always-on-top floating arc-reactor companion; no full-screen dashboard.
- Drag the reactor with the left mouse button; double-click to start/stop listening; right-click for options.
- First launch: blue energy particles converge and assemble the reactor. The first-launch state is stored in Windows settings.
- Thinking: the reactor rotates. Speaking: animated cyan/ice-blue light rings pulse around it. Listening: a subtle cyan halo.
- Uses the supplied original artwork at `assets/arc_reactor.png`. Keep that exact image there; do not redraw or replace it.
- Wake phrase: **Jarvis** or **Hey Jarvis**.
- English, Tamil and Malayalam transcription using Faster-Whisper automatic language detection.
- OpenAI-powered conversational responses, with short in-session conversation history.
- Windows SAPI speech output; it prefers an installed female voice when available.
- Five-minute inactivity sleep; the listener continues waiting for the wake phrase.

## Windows setup

Use Python 3.12.

1. Pull the `feature/natural-conversation` branch and activate your existing virtual environment:

   ```powershell
   git pull origin feature/natural-conversation
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies:

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

3. Put the approved high-resolution reactor image at `assets\arc_reactor.png` (create the `assets` folder if needed).
4. Create or update `.env`:

   ```powershell
   Copy-Item .env.example .env -ErrorAction SilentlyContinue
   notepad .env
   ```

   Set `OPENAI_API_KEY` to your OpenAI API key. API usage is billed separately from a ChatGPT subscription. Never commit `.env`.

5. Run:

   ```powershell
   python main.py
   ```

JARVIS starts the voice listener automatically. Say **Hey Jarvis**. Double-click the floating reactor to stop or restart listening. Right-click it to exit.

## Configuration

- `OPENAI_MODEL`: OpenAI model ID. Default: `gpt-4.1-mini`.
- `JARVIS_MIC_DEVICE`: Windows microphone device index. Default: `1`.
- `WHISPER_MODEL`: Whisper model size. Default: `base`.
- `WHISPER_DEVICE`: `cpu` by default; `cuda` only with a compatible CUDA setup.
- `JARVIS_IDLE_SLEEP_SECONDS`: inactivity timeout. Default: `300`.

## Current limitations

- The original artwork is loaded from `assets/arc_reactor.png`; it must be copied there on your PC. The source branch does not contain that binary asset yet.
- Thinking rotation currently rotates the complete reactor artwork. Independently rotating mechanical rings requires layered artwork (separate ring layers) while preserving the approved design.
- Gmail, WhatsApp and general Windows screen control are not connected yet. They should be added as permission-aware tools; sending messages or performing consequential actions should require confirmation.
- The listener pauses capture during SAPI speech. Full-duplex interruption/barge-in needs separate audio capture and echo handling.
- Sleep mode still uses Whisper to detect the wake phrase, so it is not a low-power wake-word implementation.

## Permission-gated desktop control and self-repair

The \`screen_control.py\`, \`git_access.py\`, and \`self_improvement.py\` modules are a
safety-first foundation for future JARVIS tools. They are intentionally separate
from the real-time audio engine and are **not yet connected to voice commands or
the desktop UI**.

- Screen capture, clicks, typing, and key presses require a visible dialog showing
  the exact action or text. Closing or denying the dialog cancels the operation.
- Screenshots and source files are shared with Gemini only after a separate dialog
  explicitly approves that data transfer.
- Git status, branch, diff, and recent commit inspection are read-only. Fetch,
  pull, commit, and push each require a separate approval callback.
- Git authentication uses the user's existing Git Credential Manager setup.
  Never put a GitHub password or personal access token in \`.env\` or source code.
- Self-repair accepts unified patches only, rejects protected paths, checks the
  patch before applying it, and creates local backups under \`.jarvis_backups/\`.
  Applying a patch, rolling it back, and running project checks require approval.
- JARVIS does not run arbitrary shell commands or push code automatically.

Run the dependency-light safety checks with `python -m unittest discover -s tests`.

The voice assistant can now request these tools through Gemini Live. Gmail/WhatsApp
provider integrations, window/app discovery, and richer multi-window navigation
remain future work; the current screen tools use screenshots and approved mouse/
keyboard actions.
