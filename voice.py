"""Yui's voice: Kokoro makes the audio, and playback can pause or stop at any moment."""
import queue
import threading
import time
import urllib.request

import numpy as np
import sounddevice as sd
from kokoro_onnx import Kokoro

import config

URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
MODELS = config.FOLDER / "models"


def download(name):
    path = MODELS / name
    if not path.exists():
        MODELS.mkdir(exist_ok=True)
        (MODELS / ".gitignore").write_text("*\n")  # too big for GitHub
        print(f"Downloading {name} (first time only, please wait)...")
        part = MODELS / (name + ".part")
        urllib.request.urlretrieve(URL + name, part)
        part.replace(path)
    return str(path)


class Voice:
    def __init__(self):
        self.kokoro = Kokoro(download("kokoro-v1.0.onnx"), download("voices-v1.0.bin"))
        self.ticket = 0              # changes on stop(), so old sentences are thrown away
        self.paused = threading.Event()
        self.spoken = []             # sentences she has started saying
        self.pending = 0
        self.quiet_since = 0.0
        self.lock = threading.Lock()
        self.texts, self.audio = queue.Queue(), queue.Queue()
        threading.Thread(target=self._prepare, daemon=True).start()
        threading.Thread(target=self._play, daemon=True).start()

    def say(self, text, mood="neutral", ticket=None):
        ticket = self.ticket if ticket is None else ticket
        if ticket != self.ticket or not any(c.isalnum() for c in text):
            return
        with self.lock:
            self.pending += 1
        self.texts.put((ticket, text.strip(), mood))

    def busy(self):
        return self.pending > 0

    def stop(self):
        self.ticket += 1
        self.paused.clear()

    def new_turn(self):
        self.stop()
        self.spoken = []

    def _finished_one(self):
        with self.lock:
            self.pending -= 1
        self.quiet_since = time.time()

    def _prepare(self):
        while True:
            ticket, text, mood = self.texts.get()
            if ticket != self.ticket:
                self._finished_one()
                continue
            _, speed_change, pause, _ = config.MOODS[mood]
            try:
                samples, rate = self.kokoro.create(
                    text, voice=config.VOICE, speed=config.SPEED + speed_change, lang="en-us")
                silence = np.zeros(int(rate * pause), dtype=np.float32)
                samples = np.concatenate([samples.astype(np.float32), silence])
            except Exception as error:
                print(f"\n(Voice failed: {error})")
                samples, rate = None, 0
            self.audio.put((ticket, text, samples, rate))

    def _play(self):
        while True:
            ticket, text, samples, rate = self.audio.get()
            try:
                self._wait_while_paused(ticket)
                if ticket != self.ticket:
                    continue
                self.spoken.append(text)
                print(text, end=" ", flush=True)
                if samples is not None:
                    self._output(ticket, samples, rate)
            except Exception as error:
                print(f"\n(Couldn't play audio: {error})")
            finally:
                self._finished_one()

    def _wait_while_paused(self, ticket):
        while self.paused.is_set() and ticket == self.ticket:
            time.sleep(0.05)

    def _output(self, ticket, samples, rate):
        block = rate // 20  # 50 ms pieces, so she can stop quickly
        with sd.OutputStream(samplerate=rate, channels=1, dtype="float32") as stream:
            for start in range(0, len(samples), block):
                self._wait_while_paused(ticket)
                if ticket != self.ticket:
                    return
                stream.write(samples[start:start + block].reshape(-1, 1))
