"""Yui's controller. Run app.py for the window, or this file for the terminal."""
import queue
import re
import threading
import time

import ollama

import bus
import commands
import config
import pc
from approval import NO, YES, Approval
from brain import Reply, detect_mood
from gate import Gate
from learning import Learner
from memory import Memory
from voice import Voice

BACKCHANNELS = {"yeah", "yes", "yep", "hmm", "hm", "mm", "mhm", "hm hmm", "uh huh",
                "ok", "okay", "right", "i see", "oh", "cool", "nice"}
STOP_WORDS = {"wait", "stop", "hold on", "pause", "wait wait", "one second", "quiet"}
SMALL_WORDS = {"minimize", "minimise", "go small", "float", "get small"}
FULL_WORDS = {"come back", "maximize", "maximise", "full screen", "get big", "show yourself"}
EXIT_WORDS = {"bye", "exit", "quit", "goodbye", "bye bye"}


def simplify(text):
    return " ".join(re.sub(r"[^a-z'ऀ-ॣ ]", " ", text.lower()).split())


class Yui:
    def __init__(self, memory, voice):
        self.memory, self.voice = memory, voice
        self.reply = None
        self.approval = Approval()
        self.erase_asked = False
        self.learner = Learner(memory, self.speaking)

    def speaking(self):
        thinking = self.reply is not None and not self.reply.done.is_set()
        return thinking or self.voice.busy()

    def finish_turn(self):
        """Stop the current answer and remember only what you actually heard."""
        if self.reply is None:
            return ""
        interrupted = self.speaking()
        self.reply.cancel()
        self.approval.answer(False)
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
        bus.emit("reply_start")
        print(f"\n{config.AI_NAME}: ", end="", flush=True)
        self.voice.say(text)

    def open_now(self, text):
        """Opens an app you asked for right away. False means the AI model should handle it."""
        wanted = commands.app_to_open(text)
        if not wanted:
            return False
        try:
            name, app_id = pc.find_app(wanted)
            if not name:
                return False
            if config.MINIMIZE_AFTER_OPEN:
                bus.emit("window", mode="mini")
            pc.launch(app_id)
            reply = f"Opening {name}."
        except Exception as error:
            bus.notice(f"Couldn't open the app: {error}")
            reply = "Sorry, I couldn't open that."
        self.memory.add("user", text)
        self.memory.add("assistant", reply)
        self.say_now(reply)
        return True

    def handle(self, text):
        """Process what you said or typed. Returns False when it's time to exit."""
        bus.emit("user", text=text)
        words = simplify(text)
        busy = self.speaking()

        if self.approval.pending:
            if words in YES or words in NO:
                self.voice.stop_speaking()
                self.approval.answer(words in YES)
                return True
            if words in BACKCHANNELS:
                self.voice.paused.clear()
                return True
        erase_asked, self.erase_asked = self.erase_asked, False

        if erase_asked and words in YES | NO:
            self.finish_turn()
            if words in YES:
                self.memory.clear()
            self.say_now("Okay, I erased my memory." if words in YES else "Okay, I kept everything.")
            return True

        if busy and words in BACKCHANNELS:
            self.voice.paused.clear()  # you're just following along, so she continues
            return True
        if busy and words in STOP_WORDS:
            self.finish_turn()
            self.say_now("Okay, I'm listening.")
            return True

        note = self.finish_turn()
        if words in SMALL_WORDS | FULL_WORDS:
            bus.emit("window", mode="mini" if words in SMALL_WORDS else "full")
            self.say_now("Okay.")
            return True
        if words in EXIT_WORDS:
            self.say_now(f"Bye bye, {config.USER_TITLE}!")
            while self.voice.busy():
                time.sleep(0.1)
            print()
            return False
        if words == "forget everything":
            self.erase_asked = True
            self.say_now("This erases all my memories. Say yes to confirm.")
            return True

        if self.open_now(text):
            return True

        previous = self.memory.history
        self.memory.learn(text)
        self.memory.add("user", text)
        self.voice.new_turn()
        bus.emit("reply_start")
        print(f"\n{config.AI_NAME}: ", end="", flush=True)
        self.reply = Reply(self.memory, text, detect_mood(text), note, self.voice, self.approval)
        self.learner.notice_correction(text, previous)
        return True


def keyboard(events):
    while True:
        try:
            events.put(("typed", input().strip()))
        except (EOFError, KeyboardInterrupt):
            events.put(("typed", "bye"))
            return


def warm_up():
    """Loads the model and your app list early, so the first answer isn't slow."""
    try:
        ollama.chat(model=config.MODEL, messages=[], keep_alive="30m", options={"num_ctx": config.CONTEXT})
    except Exception as error:
        print(f"(Model warm-up failed: {error})")
    try:
        print(f"({len(pc.installed_apps())} apps found on this PC)")
    except Exception as error:
        print(f"(Couldn't list your apps: {error})")


def run(events, use_keyboard=True):
    """Start Yui and handle events until you say bye."""
    bus.state("loading")
    voice = Voice()
    yui = Yui(Memory(), voice)
    gate, started = Gate(), 0.0

    threading.Thread(target=warm_up, daemon=True).start()

    ears = None
    if config.USE_MIC:
        try:
            from ears import Ears
            ears = Ears(events, voice)
        except Exception as error:
            bus.notice(f"Microphone is off: {error}")
    bus.emit("mic", available=ears is not None, on=ears is not None)

    if use_keyboard:
        threading.Thread(target=keyboard, args=(events,), daemon=True).start()
    print(f"\n{config.AI_NAME} is ready. Type, or just talk. Say or type 'bye' to exit.")

    hearing = False
    running = True
    while running:
        if yui.speaking():
            gate.touch()
        if hearing:
            bus.state("listening")
        elif voice.playing:
            bus.state("speaking")
        else:
            bus.state("thinking" if yui.speaking() else "idle")
        try:
            kind, data = events.get(timeout=0.1)
        except queue.Empty:
            continue
        if kind == "speech_start":
            hearing, started = True, data
            if yui.speaking():
                voice.paused.set()  # pause while you talk
        elif kind == "noise":
            hearing = False
            voice.paused.clear()
        elif kind == "speech":
            hearing = False
            bus.state("thinking")
            began = time.time()
            try:
                text = ears.understand(data)
            except Exception as error:
                bus.notice(f"Couldn't understand audio: {error}")
                text = ""
            print(f"\n(Understood your voice in {time.time() - began:.1f}s)")
            if text:
                urgent = yui.approval.pending or yui.erase_asked or (
                    yui.speaking() and simplify(text) in STOP_WORDS)
                meant = gate.accept(text, started, urgent)
                if meant is None:
                    print(f"\n(Not for me: {text})")
                    text = ""
                elif not meant:  # you only called her
                    gate.touch()
                    yui.finish_turn()
                    yui.say_now("Mm-hm?")
                else:
                    print(f"\nYou (voice): {meant}")
                    running = yui.handle(meant)
            if not text:
                voice.paused.clear()
        elif kind == "mic" and ears:
            ears.enabled = not ears.enabled
            bus.emit("mic", available=True, on=ears.enabled)
        elif kind == "answer":  # the Allow and Deny buttons
            if yui.approval.pending:
                voice.stop_speaking()
                yui.approval.answer(data)
        elif kind == "typed" and data:
            running = yui.handle(data)
        elif kind == "typed":  # plain Enter or the stop button
            yui.finish_turn()


if __name__ == "__main__":
    try:
        run(queue.Queue())
    except KeyboardInterrupt:
        print("\nBye!")
