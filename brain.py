"""Conversation engine: builds the prompt and streams the reply sentence by sentence."""
import re
import threading

import ollama

import bus
import config


def detect_mood(text):
    lowered = text.lower()
    for mood, (words, *_) in config.MOODS.items():
        if any(re.search(rf"\b{re.escape(word)}(?![\w'’])", lowered) for word in words):
            return mood
    return "neutral"


class Reply:
    """One answer, generated in the background. Call cancel() to cut it off."""

    def __init__(self, memory, mood, note, voice):
        self.full = ""
        self.failed = False
        self.cancelled = threading.Event()
        self.done = threading.Event()
        self.voice = voice
        self.ticket = voice.ticket
        self.mood = mood

        system = config.PERSONALITY
        if memory.facts:
            system += "\nThings the user asked you to remember (their words):\n- " + "\n- ".join(memory.facts)
        system += "\n" + config.MOODS[mood][3] + "\n" + note
        self.messages = [{"role": "system", "content": system}] + memory.history
        threading.Thread(target=self._run, daemon=True).start()

    def _say(self, sentence):
        self.voice.say(sentence, self.mood, self.ticket)

    def _run(self):
        waiting = ""
        try:
            stream = ollama.chat(model=config.MODEL, messages=self.messages,
                                 stream=True, keep_alive="30m")
            for chunk in stream:
                if self.cancelled.is_set():
                    return
                piece = chunk["message"]["content"]
                self.full += piece
                waiting += piece
                *finished, waiting = re.split(r"(?<=[.!?])\s+", waiting)
                for sentence in finished:
                    self._say(sentence)
            self._say(waiting)
        except Exception as error:
            self.failed = True
            bus.notice(f"Couldn't reach the model: {error}")
        finally:
            self.done.set()

    def cancel(self):
        self.cancelled.set()
