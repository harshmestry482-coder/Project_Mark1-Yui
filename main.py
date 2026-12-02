"""Yui's controller. Run app.py for the window, or this file for the terminal."""
import queue
import re
import threading
import time
import urllib.parse
import webbrowser

import ollama

import anatomy
import bus
import commands
import config
import pc
import settings
from approval import NO, YES, Approval
from brain import Reply, detect_mood
from gate import Gate
from learning import Learner
from memory import Memory
from tools import step_aside
from voice import Voice

BACKCHANNELS = {"yeah", "yes", "yep", "hmm", "hm", "mm", "mhm", "mm hmm", "uh huh",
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
        self.erase_asked = False  # waiting for yes before deleting
        self.on_yes = None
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

    def finish(self, text, reply):
        """Remembers a direct order and says how it went."""
        self.memory.add("user", text)
        self.memory.add("assistant", reply)
        self.say_now(reply)

    def confirm(self, question, action, done):
        self.erase_asked, self.on_yes = True, (action, done)
        self.say_now(question + " Say yes to confirm.")

    def clear_memory(self, what):
        """The buttons in the settings panel (they already asked twice)."""
        self.finish_turn()
        self.erase_asked = False
        if what == "all":
            self.memory.clear()
        else:
            self.memory.clear_history()
        bus.emit("clear")

    def do_now(self, text):
        """Carries out clear orders at once. Returns what is left for the AI model ("" if nothing)."""
        first, rest = commands.split_open(text)
        wanted = commands.app_to_open(first)
        if wanted and not commands.action(first):
            return self.open_now(text, first, wanted, rest)
        order = commands.action(text)
        if not order:
            return text
        kind, detail = order
        if kind == "clear_history":
            def clear():
                self.memory.clear_history()
                bus.emit("clear")
            self.confirm("This deletes our chat history, but keeps what I know about you.", clear,
                         "Done, the chat history is gone.")
        elif kind == "clear_memory":
            def clear_all():
                self.memory.clear()
                bus.emit("clear")
            self.confirm("This erases all my memories.", clear_all, "Okay, I erased my memory.")
        elif kind == "forget":
            notes, chat = self.memory.matching(detail)
            if notes or chat:
                self.confirm(f"I found {len(notes) + len(chat)} saved items about {detail}.",
                             lambda: self.memory.delete(notes, chat), "Okay, I forgot them.")
            else:
                self.say_now(f"I have nothing saved about {detail}.")
        elif kind == "speed":
            changed = settings.change("SPEED", detail)
            bus.emit("settings", fields=settings.public())
            self.say_now("Okay, how's this?" if changed else "That's as far as I can go.")
        else:
            self.finish(text, self.work(kind, detail))
        return ""

    def did(self, what):
        anatomy.note("hands", what)
        self.memory.grow("task")

    def work(self, kind, detail):
        """Types, presses a key or searches. Returns what to say."""
        try:
            if kind == "search":
                site, query = detail
                webbrowser.open(commands.SEARCH_PAGES[site] + urllib.parse.quote_plus(query))
                bus.emit("window", mode="mini")
                self.did(f"Searched {site.title()} for {query}")
                return f"Here's {query} on {site.title()}."
            if kind == "key" and detail not in pc.KEYS:
                return "I can't press that key."
            window, title, program = step_aside()
            media = kind == "key" and detail in ("play pause", "next track", "previous track",
                                                 "volume up", "volume down", "mute")
            if not media and not pc.safe_to_type(title, program):
                return "I can't type into that window. Click the app you want, then ask again."
            if kind == "key" and detail == "alt+f4" and program == "explorer":
                return "Click the app you want to close first."
            if kind == "type":
                pc.type_text(" ".join(detail.split())[:2000])
            else:
                pc.press(detail)
            self.did("Typed your words" if kind == "type" else f"Pressed {detail}")
            return "Done."
        except Exception as error:
            bus.notice(f"Couldn't do that: {error}")
            return "Sorry, that didn't work."

    def open_now(self, text, first, wanted, rest):
        try:
            name, app_id = pc.find_app(wanted)
            if not name:
                pc.refresh_apps()
                name, app_id = pc.find_app(wanted)
            site = next((s for s in commands.SITES if s == wanted), None)
            order = commands.action(rest, site) if rest else None
            if order and order[0] == "search" and site:
                self.finish(text, self.work(*order))
                return ""
            if not name and site:
                bus.emit("window", mode="mini")
                webbrowser.open(commands.SITES[site])
                name = site.title()
            elif not name:
                if not commands.surely_an_app(first):
                    return text
                similar = f" The closest are {', '.join(app_id)}." if app_id else ""
                self.finish(text, f"I couldn't find an app called {wanted}.{similar}")
                return ""
            else:
                if config.MINIMIZE_AFTER_OPEN:
                    bus.emit("window", mode="mini")
                pc.launch(app_id)
                pc.last_app = name
            self.did(f"Opened {name}")
        except Exception as error:
            bus.notice(f"Couldn't open the app: {error}")
            self.finish(text, "Sorry, I couldn't open that.")
            return ""
        if not rest:
            self.finish(text, f"Opening {name}.")
            return ""
        try:
            front = pc.focus(name)
            time.sleep(0.8)  # let it get ready for typing
        except Exception as error:
            bus.notice(f"Couldn't switch to {name}: {error}")
            front = False
        if not front:
            self.finish(text, f"I opened {name}, but couldn't bring it to the front. Click it, then ask again.")
            return ""
        if order:
            self.finish(text, self.work(*order))
            return ""
        return f"{rest} (in {name}, which you have just opened for me)"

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
            action, done = self.on_yes
            if words in YES:
                action()
            self.say_now(done if words in YES else "Okay, I kept everything.")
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
        text = self.do_now(text)
        if not text:
            return True

        previous = self.memory.history
        self.memory.learn(text)
        self.memory.add("user", text)
        self.voice.new_turn()
        bus.emit("reply_start")
        print(f"\n{config.AI_NAME}: ", end="", flush=True)
        self.reply = Reply(self.memory, text, detect_mood(text), note, self.voice, self.approval,
                           look=commands.wants_screen(text))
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
    settings.load()
    bus.emit("settings", fields=settings.public())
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
    checked, shown = 0.0, None
    while running:
        if time.time() - checked > 1.5:  # fresh numbers for the parts of her body
            checked = time.time()
            try:
                apps = len(pc._apps) if pc._apps else "not listed yet"
                news = anatomy.report(yui.memory, ears, voice, apps, yui.learner.jobs.qsize())
                if news != shown:
                    shown = news
                    bus.emit("stats", **news)
            except Exception as error:
                print(f"(Couldn't read body stats: {error})")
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
                    if config.WAKE_REPLY:
                        yui.say_now(config.WAKE_REPLY)
                else:
                    print(f"\nYou (voice): {meant}")
                    running = yui.handle(meant)
            if not text:
                voice.paused.clear()
        elif kind == "clear":
            yui.clear_memory(data)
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
