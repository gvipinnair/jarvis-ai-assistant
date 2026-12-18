
import speech_recognition as sr
from faster_whisper import WhisperModel
import wave
import tempfile
import os
import sys

# ==========================================
# JARVIS - SPEECH RECOGNITION TEST
# ==========================================

print("=" * 45)
print("          JARVIS VOICE TEST")
print("=" * 45)

audio_path = None

try:
    # Load Whisper model
    print("\n[1/5] Loading Whisper model...")

    model = WhisperModel(
        "base",
        device="cpu",
        compute_type="int8"
    )

    print("[OK] Whisper model loaded!")

    # Initialize microphone
    print("\n[2/5] Initializing microphone...")

    recognizer = sr.Recognizer()
    recognizer.dynamic_energy_threshold = True
    recognizer.pause_threshold = 1.0
    recognizer.non_speaking_duration = 0.5

    with sr.Microphone(
        device_index=1,
        sample_rate=16000
    ) as source:

        print("[OK] Microphone connected!")
        print("\n[3/5] Calibrating microphone...")

        recognizer.adjust_for_ambient_noise(
            source,
            duration=2
        )

        print("[OK] Microphone calibrated!")

        print("\n[4/5] Listening for your voice...")
        print("Speak now, Boss!")
        print("You have 60 seconds to start speaking.")

        audio = recognizer.listen(
            source,
            timeout=60,
            phrase_time_limit=12
        )

    print("[OK] Voice recording completed!")

    # Save WAV without using SoundFile
    print("\nSaving audio...")

    with tempfile.NamedTemporaryFile(
        suffix=".wav",
        delete=False
    ) as temp_file:
        audio_path = temp_file.name

    with wave.open(audio_path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)

        wav.writeframes(
            audio.get_raw_data(
                convert_rate=16000,
                convert_width=2
            )
        )

    print("[OK] Audio saved!")

    # Transcribe audio
    print("\n[5/5] Processing your voice...")

    segments, info = model.transcribe(
        audio_path,
        language=None,
        beam_size=5,
        vad_filter=True
    )

    result = " ".join(
        segment.text.strip()
        for segment in segments
    )

    print("\n" + "=" * 45)
    print("          JARVIS RESULT")
    print("=" * 45)

    print("Detected language:", info.language)
    print("Language probability:", round(info.language_probability, 3))
    print("You said:", result)

    print("\nJARVIS: Yes, Boss!")

except sr.WaitTimeoutError:
    print("\n[ERROR] No speech detected.")
    print("Please check your microphone.")

except sr.UnknownValueError:
    print("\n[ERROR] Unable to understand audio.")

except Exception as error:
    print("\n[ERROR] Something went wrong:")
    print(repr(error))

finally:
    if audio_path and os.path.exists(audio_path):
        os.remove(audio_path)

print("\nJARVIS voice test finished.")
