# JARVIS AI Assistant

A Windows desktop assistant prototype with an Iron Man-inspired HUD.

## Experience goals
- Female assistant voice with Tamil, Malayalam and English support.
- Wake phrase: "Jarvis".
- Addresses the owner as "Boss".
- Enters sleep mode after 5 minutes without recognized speech.

## Current implementation
- Iron Man-inspired desktop HUD.
- Continuous microphone capture using SpeechRecognition/PyAudio.
- Faster-Whisper `base` model on CPU with INT8 compute.
- Automatic language detection during transcription.
- Wake phrase detection for "Jarvis".
- Five-minute inactivity sleep state; the microphone listener remains active to detect the wake phrase.

The current voice listener displays recognized text. It does not yet generate AI answers or speak responses. Sleep mode currently uses Whisper transcription to check for the wake phrase, so it is functional but not yet a low-power dedicated wake-word detector.

## Windows 10 setup

Use Python 3.12 (recommended for this project).

1. Open PowerShell in the repository folder.
2. Create and activate the virtual environment:
   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
3. Upgrade pip and install dependencies:
   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```
4. Start JARVIS:
   ```powershell
   python main.py
   ```
5. Click **START LISTENING** and say "Jarvis". Use **STOP / SLEEP** to stop microphone capture.

The first launch downloads the Faster-Whisper base model and may take some time. Keep an internet connection available for the initial model download.

## Microphone
The current default is microphone device index `1` (Realtek Microphone Array), sampled at 16 kHz. Change `device_index` in `main.py` if your Windows audio device index differs.

## Configuration
Copy `.env.example` to `.env` before configuring future integrations. Do not commit API keys, passwords or other secrets.
