"""The parts of her body: what each one does, and the live news shown when you click it."""
import time

import bus
import config


def part(key, name, does, how, files):
    return {"key": key, "name": name, "does": does, "how": how, "files": files}


PARTS = [
    part("hearing", "Hearing", "Turns your voice into words.",
         "The mic is cut into sentences. A speech detector drops noise, Voice ID drops other people, "
         "and Whisper writes down the rest.", "ears.py, speaker.py, gate.py"),
    part("speech", "Voice", "Says her answers out loud.",
         "Each finished sentence is turned into sound while the next one is still being written.", "voice.py"),
    part("thinking", "Thinking", "Understands you and decides what to do.",
         "Your words, memories and lessons go to the local model, which answers or picks a tool.", "brain.py"),
    part("memory", "Memory", "Keeps what matters for the long term.",
         "Facts, lessons and chat summaries are stored in a database on your PC and found again by meaning.",
         "memory.py"),
    part("learning", "Learning", "Gets better while you're quiet.",
         "Your corrections become lessons, and old chats are compressed into summaries.", "learning.py"),
    part("search", "Web search", "Looks up current information.",
         "Sends a search to Ollama's web service, then reads the results as information only.", "tools.py"),
    part("hands", "Hands", "Opens apps, types and presses keys, and uses her own browser.",
         "Finds the app in your Start menu or shortcuts, brings its window forward and sends the keys.",
         "commands.py, pc.py"),
    part("eyes", "Eyes", "Looks at your screen when you ask.",
         "Takes one picture, keeps it in memory only and shows it to the local model.", "pc.py, brain.py"),
]


def note(key, text):
    """Something a part just did. Its nerves light up in her body."""
    bus.emit("organ", part=key, text=" ".join(str(text).split())[:160], at=time.strftime("%H:%M:%S"))


def report(memory, ears, voice, apps, lessons_waiting):
    """Live numbers for every part."""
    m = memory.stats()
    if ears is None:
        hearing = [["Microphone", "off"]]
    else:
        hearing = [["Microphone", "on" if ears.enabled else "muted"], ["Mic", ears.mic_name],
                   ["Room noise", f"{ears.floor:.4f}"], ["Speech model", ears.model_name],
                   ["Languages", ", ".join(config.LANGUAGES)],
                   ["Voice ID", "on" if ears.voice_id.profiles is not None else "not set up"]]
    online = config.VOICE_ENGINE == "natural" and time.time() > voice.offline_until
    parts = {
        "hearing": hearing,
        "speech": [["Voice in use", config.NATURAL_VOICE if online else "offline (Kokoro)"],
                   ["Speed", f"{config.SPEED:.2f}"], ["Sentences waiting", voice.pending]],
        "thinking": [["Model", config.MODEL], ["Reading space", f"{config.CONTEXT} tokens"],
                     ["Personality", config.STYLE]],
        "memory": [["Facts", m["fact"]], ["Lessons", m["lesson"]], ["Summaries", m["summary"]],
                   ["Recent messages", m["chat"]], ["Zipped old chats", f"{m['archive_kb']} KB"],
                   ["Database size", f"{m['file_kb']} KB"]],
        "learning": [["Lessons learned", m["lesson"]], ["Corrections waiting", lessons_waiting],
                     ["Starts after quiet of", f"{config.IDLE_SECONDS} s"]],
        "search": [["Search key", "set" if _has_key() else "missing"],
                   ["Searches by herself", "yes" if config.AUTO_SEARCH else "no"]],
        "hands": [["Apps found", apps], ["Float after opening", "yes" if config.MINIMIZE_AFTER_OPEN else "no"],
                  ["Browser", "on (asks before clicking)" if config.BROWSER_CONTROL else "off"]],
        "eyes": [["Picture size", "up to 1280 x 800"], ["Saved to disk", "never"]],
    }
    return {"nerves": m["nerves"], "parts": parts}


def _has_key():
    from tools import api_key
    return bool(api_key())
