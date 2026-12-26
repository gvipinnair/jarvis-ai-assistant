# JARVIS — Personal AI Assistant

A Windows desktop personal assistant built around Gemini Live speech-to-speech, a floating 3D Arc Reactor, local memory, reminders, and guarded desktop automation.

## Experience

- Floating, draggable, always-on-top 3D Arc Reactor. It is not a full-screen dashboard.
- Greets you at start-up, then wakes on "Jarvis" or "Hey Jarvis", detected locally. Once active, conversation continues without repeating the wake word. Say "Jarvis, sleep" to hide the reactor.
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

1. Clone the repository or fetch the feature/full-autonomy-core branch.
2. Create or activate the existing virtual environment.
3. Install dependencies:

   .\.venv\Scripts\python.exe -m pip install -r requirements.txt

4. Create a .env file in the project root using .env.example.
5. Add your Google AI Studio key to GEMINI_API_KEY. Never commit .env.
6. Run:

   .\.venv\Scripts\python.exe main.py

## Configuration

- GEMINI_API_KEY: required Google AI Studio key.
- GEMINI_LIVE_MODEL: Gemini Live model available to your API project.
- JARVIS_LIVE_VOICE: defaults to Aoede.
- JARVIS_MIC_DEVICE: tested microphone device index, default 1.
- JARVIS_SPEAKER_DEVICE: tested speaker device index, default 3.
- JARVIS_WAKE_THRESHOLD: local wake-word threshold, default 0.25. Lower values improve wake sensitivity but may increase false activations.
- JARVIS_IDLE_SLEEP_SECONDS: inactivity timeout before returning to local wake-word standby. Default 0 disables automatic sleep; set a positive number of seconds to enable it.
- JARVIS_SCREEN_MODEL: vision models for multi-step screen jobs.
- JARVIS_LIVE_VIEW: 1 streams screen changes to the voice model during screen jobs (uses more quota), default 0.
- JARVIS_AUTO_START: 1 starts JARVIS at Windows sign-in (default), 0 turns that off for new installs.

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

GitHub Actions runs Python 3.12 syntax checks and core tests on the full-autonomy branch.

## Current limitations

- The Gmail API reads only the one connected account; other accounts are read through the browser.
- WhatsApp conversation reading and navigation are not yet implemented.
- Proactive reminders are delivered while JARVIS is awake and idle; a Windows background notification service is planned.
- Website fallback, coding workflows, and visual control still depend on the model correctly interpreting the current screenshot; always verify consequential actions.
- Windows microphone, speaker, screen capture, and app launching must be validated on the target PC.
