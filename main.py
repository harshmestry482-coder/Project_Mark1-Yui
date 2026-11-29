"""Run this file to start Yui."""
import queue
import re
import threading
import time

import config
from brain import Reply, detect_mood
from memory import Memory
from voice import Voice

BACKCHANNELS = {"yeah", "yes", "yep", "hmm", "hm", "mm", "mhm", "mm hmm", "uh huh",
                "ok", "okay", "right", "i see", "oh", "cool", "nice"}
STOP_WORDS = {"wait", "stop", "hold on", "pause", "wait wait", "one second", "quiet"}
EXIT_WORDS = {"bye", "exit", "quit", "goodbye", "bye bye"}


def simplify(text):
    return " ".join(re.sub(r"[^a-z' ]", " ", text.lower()).split())


class Yui:
    def __init__(self, memory, voice):
        self.memory, self.voice = memory, voice
        self.reply = None

    def speaking(self):
        thinking = self.reply is not None and not self.reply.done.is_set()
        return thinking or self.voice.busy()

    def finish_turn(self):
        """Stop the current answer and remember only what you actually heard."""
        if self.reply is None:
            return ""
        interrupted = self.speaking()
        self.reply.cancel()
        self.voice.stop()
        heard = " ".join(self.voice.spoken) if interrupted else self.reply.full.strip()
        self.reply = None
        if heard:
            self.memory.add("assistant", heard)
        if interrupted:
            return "The user interrupted your last answer. Respond to the new message first."
        return ""

    def say_now(self, text):
        self.voice.new_turn()
        print(f"\n{config.AI_NAME}: ", end="", flush=True)
        self.voice.say(text)

    def handle(self, text):
        """Process what you said or typed. Returns False when it's time to exit."""
        words = simplify(text)
        busy = self.speaking()

        if busy and words in BACKCHANNELS:
            self.voice.paused.clear()  # you're just following along, so she continues
            return True
        if busy and words in STOP_WORDS:
            self.finish_turn()
            self.say_now("Okay, I'm listening.")
            return True

        note = self.finish_turn()
        if words in EXIT_WORDS:
            self.say_now(f"Bye bye, {config.USER_TITLE}!")
            while self.voice.busy():
                time.sleep(0.1)
            print()
            return False
        if words == "forget everything":
            self.memory.clear()
            self.say_now("Okay, I cleared my saved memory.")
            return True

        self.memory.learn(text)
        self.memory.add("user", text)
        self.voice.new_turn()
        print(f"\n{config.AI_NAME}: ", end="", flush=True)
        self.reply = Reply(self.memory, detect_mood(text), note, self.voice)
        return True


def keyboard(events):
    while True:
        try:
            events.put(("typed", input().strip()))
        except (EOFError, KeyboardInterrupt):
            events.put(("typed", "bye"))
            return


def main():
    events = queue.Queue()
    voice = Voice()
    yui = Yui(Memory(), voice)

    ears = None
    if config.USE_MIC:
        try:
            from ears import Ears
            ears = Ears(events, voice)
        except Exception as error:
            print(f"(Microphone is off: {error})")

    threading.Thread(target=keyboard, args=(events,), daemon=True).start()
    print(f"\n{config.AI_NAME} is ready. Type, or just talk. Say or type 'bye' to exit.")

    running = True
    while running:
        try:
            kind, data = events.get(timeout=0.2)
        except queue.Empty:
            continue
        if kind == "speech_start":
            if yui.speaking():
                voice.paused.set()  # pause while you talk
        elif kind == "noise":
            voice.paused.clear()
        elif kind == "speech":
            try:
                text = ears.transcribe(data)
            except Exception as error:
                print(f"\n(Couldn't understand audio: {error})")
                text = ""
            if text:
                print(f"\nYou (voice): {text}")
                running = yui.handle(text)
            else:
                voice.paused.clear()
        elif data:
            running = yui.handle(data)
        else:  # plain Enter stops her
            yui.finish_turn()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nBye!")
