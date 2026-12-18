
import sounddevice as sd
import numpy as np

print("JARVIS MICROPHONE TEST")
print("Speak something for 5 seconds...")

audio = sd.rec(
    int(5 * 16000),
    samplerate=16000,
    channels=1,
    dtype="float32",
    device=1
)

sd.wait()

volume = np.max(np.abs(audio))

print("Recording completed!")
print("Maximum audio level:", volume)

if volume > 0.01:
    print("SUCCESS: Microphone is capturing your voice!")
else:
    print("WARNING: No significant audio detected.")
