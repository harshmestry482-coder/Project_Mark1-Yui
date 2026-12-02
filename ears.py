"""Yui's ears: captures speech, rejects noise and other people, then turns it into text."""
import collections
import os
import queue
import threading
import time

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel
from faster_whisper.vad import VadOptions, get_speech_timestamps

import anatomy
import bus
import config
from speaker import VoiceID

RATE = 16000
BLOCK = 480  # 30 ms
HEADSET_WORDS = ("headset", "headphone", "earphone", "earbud", "airpod", "buds", "hands-free")


def using_headphones():
    """HEADPHONES = "auto" guesses from the name of your sound output."""
    if config.HEADPHONES != "auto":
        return bool(config.HEADPHONES)
    try:
        name = sd.query_devices(kind="output")["name"].lower()
    except Exception:
        return False
    return any(word in name for word in HEADSET_WORDS)


def key_held():
    if os.name != "nt":
        return False
    import ctypes
    return bool(ctypes.windll.user32.GetAsyncKeyState(config.TALK_KEY) & 0x8000)


class Ears:
    def __init__(self, events, voice):
        self.events, self.voice = events, voice
        self.enabled = True  # the mic button in the app changes this
        self.headphones = using_headphones()
        bus.notice("Headphones found: you can interrupt by voice." if self.headphones else
                   "Speaker mode: the mic waits while I talk.")
        print("Loading ears (downloads once the first time)...")
        self.model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")
        self.voice_id = VoiceID()
        self.blocks = queue.Queue()
        self.stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", device=config.MIC_DEVICE,
                                     blocksize=BLOCK, callback=self._capture)
        self.stream.start()
        self.model_name = config.WHISPER_MODEL
        try:
            self.mic_name = sd.query_devices(config.MIC_DEVICE, kind="input")["name"]
            bus.notice("Mic in use: " + self.mic_name)
        except Exception:
            self.mic_name = "unknown"
        print("Stay quiet for one second while I check the room noise...")
        levels = [self._level(self.blocks.get(timeout=5)) for _ in range(33)]
        self.floor = float(np.median(levels))
        threading.Thread(target=self._detect, daemon=True).start()

    def _capture(self, data, frames, time_info, status):
        self.blocks.put(data[:, 0].copy())

    @staticmethod
    def _level(block):
        return float(np.sqrt(np.mean(block ** 2)))

    def _muted(self):
        """Without headphones, ignore the mic while Yui talks so she doesn't hear herself."""
        if self.headphones:
            return False
        return self.voice.busy() or time.time() - self.voice.quiet_since < 0.4

    def _detect(self):
        before = collections.deque(maxlen=17)  # keeps the start of your first word
        recent = collections.deque(maxlen=8)
        speech, quiet = [], 0
        while True:
            block = self.blocks.get()
            held = config.LISTEN_MODE == "push" and key_held()
            if not self.enabled:
                if speech:
                    self.events.put(("noise", None))
                before.clear(), recent.clear()
                speech, quiet = [], 0
                continue
            # Never drop a sentence you've already started (she is paused then)
            if not speech and not held and self._muted():
                before.clear(), recent.clear()
                continue
            level = self._level(block)
            loud = level > max(config.MIN_MIC_LEVEL, self.floor * 3)
            if not speech:
                before.append(block)
                recent.append(loud)
                if not loud:
                    self.floor = 0.98 * self.floor + 0.02 * level  # follows the room's noise
                start = held if config.LISTEN_MODE == "push" else sum(recent) >= 5
                if start:
                    speech, quiet = list(before), 0
                    self.events.put(("speech_start", time.time()))
                continue
            speech.append(block)
            bus.emit("level", value=level)
            quiet = 0 if loud else quiet + 1
            seconds = len(speech) * BLOCK / RATE
            if config.LISTEN_MODE == "push":
                finished = not held or seconds >= 30
            else:
                finished = quiet * BLOCK / RATE >= config.END_SILENCE or seconds >= 15
            if finished:
                self.events.put(("speech", np.concatenate(speech)))
                before.clear(), recent.clear()
                speech, quiet = [], 0

    def _only_mine(self, clips):
        """Cuts out the pieces spoken by other people. Returns None if nothing is yours."""
        judged = {i: self.voice_id.matches(c) for i, c in enumerate(clips) if len(c) >= RATE}
        if not judged:  # only short pieces, so judge them together
            joined = np.concatenate(clips)
            mine, score = self.voice_id.matches(joined)
            keep = [joined] if mine else []
        else:  # a short piece counts only if the longer pieces closest to it are yours
            keep = []
            for i, clip in enumerate(clips):
                near = min(abs(i - j) for j in judged)
                if all(ok for j, (ok, _) in judged.items() if abs(i - j) == near):
                    keep.append(clip)
            score = max(s for _, s in judged.values())
        if not keep:
            print(f"(Ignored another voice, match {score:.2f})")
            anatomy.note("hearing", f"Ignored another voice (match {score:.2f})")
            return None
        return np.concatenate(keep)

    def _transcribe(self, audio):
        """Detects which of your languages you spoke, then writes it down."""
        allowed = config.LANGUAGES

        def run(language):
            return self.model.transcribe(
                audio, language=language, beam_size=config.BEAM_SIZE, vad_filter=True,
                condition_on_previous_text=False, hotwords=config.AI_NAME)
        segments, info = run(allowed[0] if len(allowed) == 1 else None)
        self.language = info.language
        if info.language not in allowed:  # e.g. Hindi mistaken for Urdu
            chances = dict(info.all_language_probs or [])
            self.language = max(allowed, key=lambda name: chances.get(name, 0))
            segments, _ = run(self.language)
        elif info.language != "en" and "en" in allowed and \
                getattr(info, "language_probability", 1.0) < config.LANGUAGE_SURE:
            self.language = "en"  # a short or unclear sentence is most likely English
            segments, _ = run("en")
        return segments

    def understand(self, audio):
        """Returns your words, or "" for noise and other people's voices."""
        parts = get_speech_timestamps(audio, VadOptions(
            threshold=0.6, min_speech_duration_ms=200, min_silence_duration_ms=300, speech_pad_ms=150))
        if not parts:
            anatomy.note("hearing", "Heard a noise that wasn't speech")
            return ""
        audio = self._only_mine([audio[p["start"]:p["end"]] for p in parts])
        if audio is None:
            return ""
        began = time.time()
        segments = self._transcribe(self.louder(audio))
        text = " ".join(s.text.strip() for s in segments
                        if s.no_speech_prob < 0.6 and s.avg_logprob > -1.1).strip()
        anatomy.note("hearing", f'Heard ({self.language}, {time.time() - began:.1f} s): "{text}"' if text
                     else "Heard speech, but couldn't make out the words")
        return text

    @staticmethod
    def louder(audio):
        """Quiet recordings are turned up, which helps Whisper understand them."""
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        return audio * min(0.8 / peak, 12.0) if 0 < peak < 0.8 else audio
