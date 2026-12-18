
import speech_recognition as sr

recognizer = sr.Recognizer()

print("JARVIS Speech Recognition Test")
print("Speak something in English...")

with sr.Microphone(device_index=1) as source:
    recognizer.adjust_for_ambient_noise(source, duration=1)
    audio = recognizer.listen(source, timeout=10, phrase_time_limit=8)

try:
    text = recognizer.recognize_google(audio, language="en-US")
    print("You said:", text)

except sr.UnknownValueError:
    print("Sorry Boss, I couldn't understand.")

except sr.RequestError as e:
    print("Speech recognition service error:", e)
