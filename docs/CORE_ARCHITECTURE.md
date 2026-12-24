# JARVIS full-autonomy core

JARVIS is a local-first personal assistant with Gemini Live as its multilingual
voice interface and the floating Arc Reactor as its desktop presence.

## Core layers

1. **Conversation** — continuous speech-to-speech, wake-word gating, interruption
   handling, and concise natural dialogue.
2. **Memory** — local SQLite long-term facts plus recent conversation history.
   Memory is private to this Windows profile and is never uploaded by the storage
   layer. Only facts deliberately saved by the user or explicitly requested in
   conversation should become long-term memories.
3. **Planner and policy** — a central risk policy separates read-only, routine,
   confirmation-required, and blocked actions. Unknown tools default to blocked.
4. **Action adapters** — isolated integrations for Windows desktop, browser, Git,
   read-only Gmail, and project maintenance. Adapters report verified outcomes;
   the model must never claim success without a successful result.
5. **Tasks and reminders** — local durable reminders with timezone-aware due times.
6. **Proactive loop** — due reminders and follow-ups are surfaced while JARVIS is
   active; future work will add a Windows notification bridge and background scheduler.

## Independence model

- **Read-only:** search, recall, status and summaries run without confirmation.
- **Routine:** allowlisted app launch/navigation, explicit memory writes, and reminder
  management can run when directly requested.
- **Confirm:** consequential clicks, Enter where it may send or execute, terminal
  input, Git writes, code changes and other consequential operations require spoken
  confirmation. External messages must show the exact recipient and content.
- **Blocked:** unsupported destructive, financial, or security-sensitive actions
  remain unavailable. Unknown tools are blocked by default.

## Data and privacy

- The SQLite database is stored under %LOCALAPPDATA%/JARVIS/memory.sqlite3.
- Microphone audio is locally wake-word gated; standby audio is not sent to Gemini.
- Conversation transcripts and saved facts are stored locally. Users can inspect or
  clear the database by closing JARVIS and removing the database file.
- Never store API keys, passwords, authentication tokens, or other credentials.

## Delivery plan

- Phase 1: local memory, reminder/task storage, and central action policy.
- Phase 2: wire the core services into Gemini Live and expose memory/reminder tools.
- Phase 3: allowlisted Windows app/browser navigation and a proactive due-reminder loop.
- Phase 4: Gmail read-only OAuth integration, followed by explicitly confirmed writes.
- Phase 5: WhatsApp read/navigation integration, with exact-content confirmation before sends.
