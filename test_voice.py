
import speech_recognition as sr

# Initialize speech recognition
recognizer = sr.Recognizer()
recognizer.operation_timeout = 30

# Realtek microphone (device index 1)
microphone = sr.Microphone(device_index=1)

print("=" * 45)
print("          JARVIS VOICE TEST")
print("=" * 45)
print("JARVIS: Hello Boss! I am listening.")
print("Please say: Jarvis")
print()

try:
    # Capture microphone input
    with microphone as source:
        print("JARVIS: Adjusting microphone...")
        recognizer.adjust_for_ambient_noise(source, duration=1)

        print("JARVIS: Listening now. Speak...")
        audio = recognizer.listen(
            source,
            timeout=10,
            phrase_time_limit=5
        )

    # Recognize speech using Google
    print()
    print("JARVIS: Processing your voice...")

    recognized_text = recognizer.recognize_google(
        audio,
        language="en-IN"
    )

    print()
    print("=" * 45)
    print("Recognised:", recognized_text)
    print("=" * 45)

    # Check wake word
    if "jarvis" in recognized_text.lower():
        print()
        print("JARVIS: Yes Boss! I am here.")
    else:
        print()
        print("JARVIS: I heard you, Boss, but that wasn't my wake word.")

except sr.WaitTimeoutError:
    print("JARVIS: Boss, I couldn't hear anything.")

except sr.UnknownValueError:
    print("JARVIS: Sorry Boss, I couldn't understand.")

except sr.RequestError as error:
    print("JARVIS: Speech recognition service unavailable.")
    print("Details:", error)

except OSError as error:
    print("JARVIS: Microphone error.")
    print("Details:", error)

except Exception as error:
    print("JARVIS: Unexpected error.")
    print("Details:", error)

print()
print("JARVIS: Voice test completed, Boss.")
