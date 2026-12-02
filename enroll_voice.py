"""Teaches her your voice. Close her first. Run once with each mic: python enroll_voice.py
To start again: python enroll_voice.py reset"""
import sys

import numpy as np
import sounddevice as sd

import config
import settings
from speaker import VoiceID, profile_file

SENTENCES = [
    f"Hey {config.AI_NAME}, can you help me with my game today?",
    "Open the calculator and then check the latest news.",
    "I am working on a new mechanic and it is almost finished.",
    f"What do you think we should do next, {config.AI_NAME}?",
    "Please remember this, because I will ask you about it later.",
]


def main():
    settings.load()
    if "reset" in sys.argv:
        profile_file().unlink(missing_ok=True)
        print("Old voice profile removed.")
    voice_id = VoiceID(required=True)
    print("Mic:", sd.query_devices(config.MIC_DEVICE, kind="input")["name"])
    print("Sit as you normally do, in a quiet room. Only you should speak.\n")
    prints = []
    for number, sentence in enumerate(SENTENCES, 1):
        input(f"{number}/{len(SENTENCES)}  Press Enter, then say: \"{sentence}\"")
        audio = sd.rec(16000 * 5, samplerate=16000, channels=1, dtype="float32", device=config.MIC_DEVICE)
        sd.wait()
        audio = audio[:, 0]
        if np.sqrt(np.mean(audio ** 2)) < 0.003:
            sys.exit("I heard almost nothing. Check your microphone and run this again.")
        prints.append(voice_id.fingerprint(audio))
    average = np.mean(prints, axis=0)
    average /= np.linalg.norm(average)
    lowest = min(float(average @ p) for p in prints)
    old = np.load(profile_file(), allow_pickle=False) if profile_file().exists() else np.empty((0, len(average)))
    np.save(profile_file(), np.vstack([old, average]).astype(np.float32)[-6:])
    print(f"\nDone. Your lowest sample match was {lowest:.2f} (VOICE_MATCH is {config.VOICE_MATCH}).")
    print("If Yui ignores you, lower VOICE_MATCH in config.py. If others get through, raise it.")


if __name__ == "__main__":
    main()
