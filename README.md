# JARVIS AI Assistant

A Windows desktop assistant prototype with an Iron Man-inspired HUD.

## Planned experience
- Female assistant voice with Tamil, Malayalam and English support.
- Wake phrase: "Jarvis".
- Addresses the owner as "Boss".
- Enters sleep mode after 5 minutes without speech; a lightweight wake-word listener will remain active.

## Current status
This first version is a visual desktop prototype. It includes the HUD, session controls and a 5-minute inactivity sleep timer. Wake-word detection, microphone capture and speech responses are not implemented yet.

## Run on Windows 10
1. Install Python 3.11 or newer.
2. Open PowerShell in this folder.
3. Create and activate a virtual environment:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
4. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
5. Start JARVIS:
   ```powershell
   python main.py
   ```

## Configuration
Copy `.env.example` to `.env` before configuring future integrations. Do not commit API keys, passwords or other secrets.
