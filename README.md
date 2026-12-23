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
