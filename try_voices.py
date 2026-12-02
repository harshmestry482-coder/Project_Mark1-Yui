"""Plays sample voices so you can pick one. Run: python try_voices.py"""
import time

import config
import settings
from voice import Voice

CHOICES = ["en-IN-NeerjaExpressiveNeural", "en-IN-NeerjaNeural",
           "en-US-AvaMultilingualNeural", "en-US-EmmaMultilingualNeural", "en-GB-SoniaNeural"]
LINE = "Oh, nice! You finally got it working. So, what are we building next?"


def main():
    settings.load()
    voice = Voice()
    for number, name in enumerate(CHOICES, 1):
        config.NATURAL_VOICE, voice.offline_until = name, 0.0
        input(f"\n{number}/{len(CHOICES)}  Press Enter to hear {name}")
        voice.say(LINE)
        while voice.busy():
            time.sleep(0.1)
    print('\n\nPut the name you like in config.py: NATURAL_VOICE = "..."')


if __name__ == "__main__":
    main()
