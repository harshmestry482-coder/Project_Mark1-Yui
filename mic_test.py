"""Checks your mic and her hearing. Close her first, then run: python mic_test.py"""
import time
import wave

import numpy as np
import sounddevice as sd

import config
import settings
from memory import data_folder


def main():
    settings.load()
    mic = sd.query_devices(config.MIC_DEVICE, kind="input")["name"]
    print("Mic:     ", mic)
    print("Speakers:", sd.query_devices(kind="output")["name"])
    input("\nPress Enter, stay quiet for 2 seconds...")
    quiet = sd.rec(32000, samplerate=16000, channels=1, dtype="float32", device=config.MIC_DEVICE)
    sd.wait()
    input("Press Enter, then talk normally for 6 seconds...")
    audio = sd.rec(96000, samplerate=16000, channels=1, dtype="float32", device=config.MIC_DEVICE)
    sd.wait()
    quiet, audio = quiet[:, 0], audio[:, 0]
    level = lambda a: float(np.sqrt(np.mean(a ** 2)))
    loudest = max(level(audio[i:i + 1600]) for i in range(0, len(audio), 1600))
    print(f"\nRoom noise {level(quiet):.4f} | your voice {loudest:.4f} | "
          f"ignores below {config.MIN_MIC_LEVEL}")
    if loudest < config.MIN_MIC_LEVEL * 1.5:
        print("Your voice is very quiet: raise the mic volume in Windows sound settings.")
    elif loudest < level(quiet) * 4:
        print("The room is almost as loud as you: move closer or use push-to-talk.")
    path = data_folder() / "mic_test.wav"
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(16000)
        file.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    print(f"Playing it back (saved as {path}, delete it afterwards)...")
    sd.play(audio, 16000)
    sd.wait()
    print(f"\nLoading the {config.WHISPER_MODEL} speech model...")
    from ears import Ears
    from faster_whisper import WhisperModel
    ears = Ears.__new__(Ears)  # only the part that turns sound into text
    ears.model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")
    began = time.time()
    text = " ".join(s.text.strip() for s in ears._transcribe(Ears.louder(audio)))
    print(f"Heard ({ears.language}, took {time.time() - began:.1f} s): {text}")


if __name__ == "__main__":
    main()
