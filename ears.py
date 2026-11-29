"""Yui's ears: always listens, cuts your speech into sentences, faster-whisper reads them."""
import collections
import queue
import threading
import time

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

import bus
import config

RATE = 16000
BLOCK = 480  # 30 ms


class Ears:
    def __init__(self, events, voice):
        self.events, self.voice = events, voice
        self.enabled = True  # the mic button in the app changes this
        print("Loading ears (downloads once the first time)...")
        self.model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")
        self.blocks = queue.Queue()
        self.stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                                     blocksize=BLOCK, callback=self._capture)
        self.stream.start()
        print("Stay quiet for one second while I check the room noise...")
        levels = [self._level(self.blocks.get(timeout=5)) for _ in range(33)]
        self.threshold = max(config.MIN_MIC_LEVEL, float(np.median(levels)) * 3)
        threading.Thread(target=self._detect, daemon=True).start()

    def _capture(self, data, frames, time_info, status):
        self.blocks.put(data[:, 0].copy())

    @staticmethod
    def _level(block):
        return float(np.sqrt(np.mean(block ** 2)))

    def _muted(self):
        """Without headphones, ignore the mic while Yui talks so she doesn't hear herself."""
        if config.HEADPHONES:
            return False
        return self.voice.busy() or time.time() - self.voice.quiet_since < 0.4

    def _detect(self):
        before = collections.deque(maxlen=17)  # keeps the start of your first word
        recent = collections.deque(maxlen=8)
        speech, quiet = [], 0
        while True:
            block = self.blocks.get()
            if not self.enabled:
                if speech:
                    self.events.put(("noise", None))
                before.clear(), recent.clear()
                speech, quiet = [], 0
                continue
            # Never drop a sentence you've already started (she is paused then)
            if not speech and self._muted():
                before.clear(), recent.clear()
                continue
            loud = self._level(block) > self.threshold
            if not speech:
                before.append(block)
                recent.append(loud)
                if sum(recent) >= 5:
                    speech, quiet = list(before), 0
                    self.events.put(("speech_start", None))
                continue
            speech.append(block)
            bus.emit("level", value=self._level(block))
            quiet = 0 if loud else quiet + 1
            seconds = len(speech) * BLOCK / RATE
            if quiet * BLOCK / RATE >= config.END_SILENCE or seconds >= 15:
                self.events.put(("speech", np.concatenate(speech)))
                before.clear(), recent.clear()
                speech, quiet = [], 0

    def transcribe(self, audio):
        segments, _ = self.model.transcribe(
            audio, language="en", beam_size=1, vad_filter=True, condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()
