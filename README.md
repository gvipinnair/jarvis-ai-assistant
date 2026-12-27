# JARVIS — Personal AI Assistant

A Windows desktop personal assistant built around Gemini Live speech-to-speech, a floating 3D Arc Reactor, local memory, reminders, and guarded desktop automation.

## Experience

- Floating, draggable, always-on-top 3D Arc Reactor. It is not a full-screen dashboard.
- Local "Hey Jarvis" wake-word detection. Standby microphone audio is processed locally; microphone audio is sent to Gemini only after wake activation.
- Natural, continuous English, Malayalam, and Tamil conversations with the Gemini Live voice engine.
- Female-sounding Gemini voice (Aoede by default).
- Local SQLite memory for user-approved facts and recent conversation context.
- Local reminders with timezone-aware due times and proactive spoken alerts while JARVIS is awake and idle.
- Google Search grounding for current news, weather, sports, prices, and other time-sensitive research. Read-only search does not require desktop permission.
- Installed-app lookup with official-website fallback for common services (including Instagram), and Google Search fallback for unknown app names.
- Windows sign-in startup registration (disable with `JARVIS_AUTO_START=0`).
- Five minutes of inactivity returns the voice session to local wake-word standby; the listener stays running. Saying “Jarvis, sleep” hides the reactor without stopping the listener.
- General coding workflow through the desktop editor: create/edit supported language and configuration files in the requested location, then verify the saved result.
- Screenshots, clicking, typing and navigation run without prompts; each action is followed by a screenshot so JARVIS can check the result.
- Spoken confirmation (English, Malayalam or Tamil) is required for consequential clicks, Enter where it may send or execute, typing into a terminal, forgetting a memory, Git writes, code patches and rollback.
- Retry and action limits stop runaway loops; dropped Gemini sessions reconnect.
- Unknown tools and unsupported high-impact actions are blocked by default.

## Full-autonomy architecture

See docs/CORE_ARCHITECTURE.md for the complete design.

- Conversation layer: Gemini Live voice and wake-word gating.
- Memory layer: local SQLite facts and recent conversation history.
- Planner/policy layer: read-only, routine, confirmation-required, and blocked action levels.
- Action layer: Windows desktop, browser, Git, and self-repair adapters.
- Task layer: local reminders and proactive delivery.
- Gmail read-only OAuth: list important inbox messages and read a selected message when requested. JARVIS cannot send, delete, archive, or modify email.
- WhatsApp reading/navigation remains a planned integration. Sending emails or messages will require confirmation of the exact recipient and content.

## Windows setup

Use Python 3.12 and PowerShell.

First time (clone the project and switch to this branch):

   git clone https://github.com/gvipinnair/jarvis-ai-assistant.git
   cd jarvis-ai-assistant
   git checkout feature/jarvis-openultron-hybrid-upgrade

Already cloned? Update the branch instead:

   git fetch origin
   git checkout feature/jarvis-openultron-hybrid-upgrade
   git pull --ff-only

Then set up and start JARVIS:

1. Create the virtual environment (once):

   py -3.12 -m venv .venv

2. Install dependencies (again whenever requirements.txt changes):

   .\.venv\Scripts\python.exe -m pip install -r requirements.txt

3. Create your private settings file (once), then open .env and set GEMINI_API_KEY. Never commit .env.

   Copy-Item .env.example .env
   notepad .env

4. Run the tests, then start JARVIS:

   .\.venv\Scripts\python.exe -m unittest discover -s tests -v
   .\.venv\Scripts\python.exe main.py

The first start downloads the local wake-word model (a few MB, needs internet). To fetch it yourself:

   .\.venv\Scripts\python.exe -c "import openwakeword.utils as u; u.download_models()"

If PowerShell refuses to run scripts, you do not need to activate the environment: the commands above call the environment's Python directly.

## Configuration

- GEMINI_API_KEY: required Google AI Studio key.
- GEMINI_LIVE_MODEL: Gemini Live model available to your API project.
- JARVIS_LIVE_VOICE: defaults to Aoede.
- JARVIS_MIC_DEVICE: tested microphone device index, default 1.
- JARVIS_SPEAKER_DEVICE: tested speaker device index, default 3.
- JARVIS_WAKE_THRESHOLD: local wake-word threshold, default 0.25. Lower values improve wake sensitivity but may increase false activations.
- JARVIS_IDLE_SLEEP_SECONDS: inactivity timeout before returning to local wake-word standby, default 300 seconds. It does not stop the wake-word listener.

## Local data and privacy

- JARVIS stores saved memories, conversation transcripts, and reminders in
  %LOCALAPPDATA%/JARVIS/memory.sqlite3.
- Saved facts and a short recent-conversation window are added to the Gemini Live
  session context to support continuity. Credential-like phrases are redacted from
  conversation history, and explicit memory saves reject passwords, keys, and tokens.
- Standby audio is not sent to Gemini; the local wake-word detector runs on-device.
- While JARVIS works on a desktop task, screenshots are sent to Gemini without asking. Close private windows first.
- To clear local memory, close JARVIS and remove the local memory.sqlite3 file.

## Optional Gmail setup

1. In Google Cloud Console, enable the Gmail API and create an OAuth client ID for a Desktop app.
2. Download the client JSON and save it as credentials.json in the project root (or set JARVIS_GMAIL_CREDENTIALS to its path).
3. Keep that file private; Git ignores it. On the first request to check Gmail, JARVIS opens Google's consent page for the Gmail read-only scope.
4. The refresh token is stored locally under %LOCALAPPDATA%/JARVIS/auth. JARVIS only lists important inbox messages and reads a selected message when asked; it cannot send or modify mail.

## Development and tests

Run the standard-library core tests:

   .\.venv\Scripts\python.exe -m unittest discover -s tests -v

GitHub Actions runs Python 3.12 syntax checks and the core tests on every push and pull request.

## Current limitations

- The Gmail API reads only the one connected account; other accounts are read through the browser.
- WhatsApp conversation reading and navigation are not yet implemented.
- Proactive reminders are delivered while JARVIS is awake and idle; a Windows background notification service is planned.
- Website fallback, coding workflows, and visual control still depend on the model correctly interpreting the current screenshot; always verify consequential actions.
- Windows microphone, speaker, screen capture, and app launching must be validated on the target PC.
