# JARVIS AI Assistant

A Windows desktop voice assistant built with PySide6, Faster-Whisper, Windows SAPI and the OpenAI API.

## Current features

- Futuristic dark-purple animated reactor interface.
- Continuous microphone listening after you start the listener.
- Wake phrase: **Jarvis** or **Hey Jarvis**.
- English, Tamil and Malayalam speech transcription using Whisper's automatic language detection.
- OpenAI GPT conversational responses through the Responses API, with short conversation history.
- Screenshot understanding through OpenAI vision when you explicitly ask JARVIS to inspect the screen.
- Guarded desktop actions (open app, click, type, hotkey and scroll) with spoken confirmation before execution.
- Replies instructed to use the same language as the spoken request.
- Windows SAPI text-to-speech, preferring an installed female voice when available.
- Five-minute inactivity sleep state; the listener remains active to hear the wake phrase.

## Windows setup

Use Python 3.12.

1. Create and activate a virtual environment:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies:

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

3. Create your local environment file:

   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```

4. Create an API key in the OpenAI API platform and add it to `.env`:

   ```text
   OPENAI_API_KEY=your_real_api_key
   OPENAI_MODEL=gpt-6-luna
   ```

   API usage is billed separately from a ChatGPT subscription. Keep this key private. Never commit `.env` to GitHub.

5. Run JARVIS:

   ```powershell
   python main.py
   ```

6. Click **START LISTENING**, wait for the speech model to load, then say **Jarvis**.

## Configuration

- `OPENAI_MODEL`: OpenAI API model ID. Default: `gpt-6-luna`. The model must be enabled for your API project.
- `JARVIS_MIC_DEVICE`: Windows microphone device index. Default: `1`.
- `WHISPER_MODEL`: Whisper model size. Default: `base`.
- `WHISPER_DEVICE`: `cpu` by default; `cuda` only when a compatible CUDA setup is installed.
- `JARVIS_IDLE_SLEEP_SECONDS`: inactivity timeout. Default: `300`.

The first run downloads the Whisper model and needs an internet connection. Tamil and Malayalam recognition quality depends on microphone quality and the selected Whisper model.

## Safety and current limitations

- Screen capture is initiated only for requests recognized as screen-related.
- Desktop actions are restricted by the allow-list in `screen_control.py`; JARVIS asks for spoken confirmation before an action is executed.
- Destructive actions, purchases, payments, sending messages, form submissions and security-setting changes are not supported by the screen-action prompt.
- The listener currently pauses microphone capture while Windows SAPI speaks. True barge-in/interruption needs a separate audio playback/capture design with echo handling.
- Gmail reading and WhatsApp integration are not implemented yet.
- A dedicated low-power wake-word engine is not implemented yet; sleep mode continues using Whisper, so it is not a low-power mode.

## Troubleshooting

- If the microphone fails to open, list devices with:

  ```powershell
  python -c "import speech_recognition as sr; print(list(enumerate(sr.Microphone.list_microphone_names())))"
  ```

  Set `JARVIS_MIC_DEVICE` in `.env` to the correct index.

- If OpenAI reports a missing key, check that `.env` is in the same folder as `main.py` and contains `OPENAI_API_KEY`.
- If Windows has no suitable female SAPI voice installed, JARVIS uses the first available system voice.
