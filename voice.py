"""Yui's voice: a natural online voice, with Kokoro as offline backup. Can pause or stop anytime."""
import io
import queue
import re
import threading
import time
import urllib.request

import numpy as np
import sounddevice as sd
from kokoro_onnx import Kokoro

import anatomy
import bus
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


DEVANAGARI = re.compile("[\u0900-\u097f]")
MARATHI = re.compile("ळ|(?<![\u0900-\u097f])(?:आहे|आहेस|आहेत|आहात|आहोत|नाही|काय|मला|तुला|तुम्हाला|आणि|पण|मी|कसा|कशी|कसे|झाले|झालं)"
                     "(?![\u0900-\u097f])")


def pick_voice(text):
    """An Indian voice that matches the language of the sentence."""
    if not DEVANAGARI.search(text):
        return config.NATURAL_VOICE
    return config.MARATHI_VOICE if MARATHI.search(text) else config.HINDI_VOICE


class Voice:
    def __init__(self):
        self.kokoro = Kokoro(download("kokoro-v1.0.onnx"), download("voices-v1.0.bin"))
        self.ticket = 0              # changes on stop(), so old sentences are thrown away
        self.paused = threading.Event()
        self.spoken = []             # sentences she has started saying
        self.pending = 0
        self.number = 0              # counts sentences
        self.skip_before = 0
        self.quiet_since = 0.0
        self.playing = False         # True while sound is coming out
        self.offline_until = 0.0     # when the natural voice may be tried again
        self.lock = threading.Lock()
        self.stream, self.stream_rate, self.last_sound = None, 0, 0.0
        self.texts, self.audio = queue.Queue(), queue.Queue()
        threading.Thread(target=self._prepare, daemon=True).start()
        threading.Thread(target=self._play, daemon=True).start()

    def say(self, text, mood="neutral", ticket=None):
        ticket = self.ticket if ticket is None else ticket
        if ticket != self.ticket or not any(c.isalnum() for c in text):
            return
        with self.lock:
            self.pending += 1
            self.number += 1
            number = self.number
        self.texts.put((ticket, text.strip(), mood, number))

    def busy(self):
        return self.pending > 0

    def stop(self):
        self.ticket += 1
        self.paused.clear()

    def stop_speaking(self):
        """Hush, but let the current answer continue (used after you allow or deny)."""
        with self.lock:
            self.skip_before = self.number
        self.paused.clear()

    def new_turn(self):
        self.stop()
        self.spoken = []

    def _finished_one(self):
        with self.lock:
            self.pending -= 1
        self.quiet_since = time.time()

    def _natural(self, text, speed):
        """Microsoft's neural voice (needs internet; the reply text is sent to Microsoft)."""
        import av
        import edge_tts
        speech = edge_tts.Communicate(text, pick_voice(text), rate=f"{round((speed - 1) * 100):+d}%",
                                      connect_timeout=5, receive_timeout=15)
        mp3 = b"".join(c["data"] for c in speech.stream_sync() if c["type"] == "audio")
        resampler = av.AudioResampler(format="flt", layout="mono", rate=24000)
        parts = []
        with av.open(io.BytesIO(mp3)) as audio:
            for frame in audio.decode(audio=0):
                parts += [f.to_ndarray().reshape(-1) for f in resampler.resample(frame)]
        parts += [f.to_ndarray().reshape(-1) for f in resampler.resample(None)]
        samples = np.concatenate(parts).astype(np.float32)
        loud = np.flatnonzero(np.abs(samples) > 0.005)
        return (samples[:loud[-1] + 1] if len(loud) else samples), 24000  # trim the silent tail

    def _synthesize(self, text, speed):
        if config.VOICE_ENGINE == "natural" and time.time() > self.offline_until:
            try:
                return self._natural(text, speed)
            except Exception as error:
                self.offline_until = time.time() + 120
                bus.notice(f"Natural voice unavailable, using the offline voice: {error}")
        if DEVANAGARI.search(text):
            return self.kokoro.create(text, voice="hf_alpha", speed=speed, lang="hi")
        return self.kokoro.create(text, voice=config.VOICE, speed=speed, lang="en-us")

    def _prepare(self):
        while True:
            ticket, text, mood, number = self.texts.get()
            if ticket != self.ticket or number <= self.skip_before:
                self._finished_one()
                continue
            _, speed_change, pause, _ = config.MOODS[mood]
            try:
                samples, rate = self._synthesize(text, config.SPEED + speed_change)
                silence = np.zeros(int(rate * pause), dtype=np.float32)
                samples = np.concatenate([samples.astype(np.float32), silence])
            except Exception as error:
                bus.notice(f"Voice failed: {error}")
                samples, rate = None, 0
            self.audio.put((ticket, text, samples, rate, number))

    def _play(self):
        while True:
            ticket, text, samples, rate, number = self.audio.get()
            try:
                self._wait_while_paused(ticket)
                if ticket != self.ticket or number <= self.skip_before:
                    continue
                self.spoken.append(text)
                print(text, end=" ", flush=True)
                bus.emit("sentence", text=text)
                anatomy.note("speech", f'Saying: "{text}"')
                if samples is not None:
                    self._output(ticket, samples, rate, number)
            except Exception as error:
                bus.notice(f"Couldn't play audio: {error}")
            finally:
                self.playing = False
                bus.emit("level", value=0)
                self._finished_one()

    def _wait_while_paused(self, ticket):
        while self.paused.is_set() and ticket == self.ticket:
            self.playing = False
            time.sleep(0.05)

    def _open(self, rate):
        """Keeps the speakers open between sentences, so first words aren't cut off."""
        if self.stream is not None and rate == self.stream_rate and time.time() - self.last_sound < 20:
            return self.stream
        self._close()  # a fresh one also picks up newly plugged headphones
        self.stream = sd.OutputStream(samplerate=rate, channels=1, dtype="float32")
        self.stream.start()
        self.stream_rate = rate
        self.stream.write(np.zeros((rate // 4, 1), dtype=np.float32))  # lets headphones wake up
        return self.stream

    def _close(self):
        if self.stream is not None:
            try:
                self.stream.close()
            except Exception:
                pass
            self.stream = None

    def _output(self, ticket, samples, rate, number):
        block = rate // 20  # 50 ms pieces, so she can stop quickly
        try:
            stream = self._open(rate)
            for start in range(0, len(samples), block):
                self._wait_while_paused(ticket)
                if ticket != self.ticket or number <= self.skip_before:
                    return
                piece = samples[start:start + block]
                self.playing = True
                bus.emit("level", value=float(np.sqrt(np.mean(piece ** 2))))  # moves her body
                stream.write(piece.reshape(-1, 1))
                self.last_sound = time.time()
        except Exception:
            self._close()
            raise
