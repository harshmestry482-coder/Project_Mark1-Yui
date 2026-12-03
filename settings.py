"""Settings you change in the app or by asking her. Saved in data/settings.json, on top of config.py."""
import json
import re
import threading

import config
from memory import data_folder

WAKE_DEFAULTS = (config.AI_NAME, list(config.WAKE_NAMES))
lock = threading.Lock()


def text(key, section, label, longest, note=""):
    return {"key": key, "section": section, "type": "text", "label": label, "max": longest, "note": note}


def number(key, section, label, low, high, step, note=""):
    return {"key": key, "section": section, "type": "range", "label": label, "min": low, "max": high,
            "step": step, "note": note}


def switch(key, section, label, note=""):
    return {"key": key, "section": section, "type": "bool", "label": label, "note": note}


def choice(key, section, label, options, note="", restart=False):
    return {"key": key, "section": section, "type": "choice", "label": label, "options": options,
            "note": note, "restart": restart}


def same(*values):
    return [[v, v] for v in values]


FIELDS = [
    text("AI_NAME", "Character", "Her name", 20, "Say this name to wake her."),
    text("USER_TITLE", "Character", "What she calls you", 30),
    choice("STYLE", "Character", "Personality", same(*config.STYLES)),
    choice("REPLY_LENGTH", "Character", "Answer length", same(*config.LENGTHS)),
    choice("NATURAL_VOICE", "Voice", "English voice", [
        ["en-IN-NeerjaExpressiveNeural", "Neerja (India, expressive)"], ["en-IN-NeerjaNeural", "Neerja (India)"],
        ["en-US-AvaMultilingualNeural", "Ava (US)"], ["en-US-EmmaMultilingualNeural", "Emma (US)"],
        ["en-GB-SoniaNeural", "Sonia (UK)"]]),
    number("SPEED", "Voice", "Talking speed", 0.7, 1.6, 0.05),
    choice("VOICE_ENGINE", "Voice", "Voice type", [["natural", "Natural (online)"], ["offline", "Offline"]]),
    choice("WAKE_REPLY", "Listening", "When you only say her name",
           [["Yes?", "Yes?"], ["I'm listening.", "I'm listening."], ["Tell me.", "Tell me."], ["", "Stay quiet"]]),
    choice("LISTEN_MODE", "Listening", "How she listens",
           [["wake", "After her name"], ["push", "While Right Ctrl is held"], ["open", "Always"]]),
    number("FOLLOW_UP_SECONDS", "Listening", "Seconds to reply without her name", 0, 30, 1),
    number("END_SILENCE", "Listening", "Pause that ends your sentence (seconds)", 0.4, 2.0, 0.1),
    choice("LANGUAGES", "Listening", "Languages you speak", [
        [["en"], "English only (most accurate)"], [["en", "hi"], "English and Hindi"],
        [["en", "hi", "mr", "sa"], "English, Hindi, Marathi, Sanskrit"]]),
    choice("WHISPER_MODEL", "Listening", "Hearing accuracy", [
        ["base", "Fastest"], ["small", "Balanced"], ["medium", "Accurate, slower"],
        ["large-v3-turbo", "Most accurate (big download)"]], restart=True),
    number("MIN_MIC_LEVEL", "Listening", "Ignore sounds quieter than", 0.003, 0.05, 0.001,
           "Lower if she misses you, raise if noise wakes her."),
    switch("VOICE_ID", "Listening", "Only listen to my voice", "Needs: python enroll_voice.py"),
    number("VOICE_MATCH", "Listening", "Voice match strictness", 0.2, 0.7, 0.05,
           "Lower if she ignores you, raise if others get through."),
    choice("HEADPHONES", "Listening", "Headphones", [["auto", "Detect"], [True, "Yes"], [False, "No"]], restart=True),
    choice("MODEL", "Brain", "Model", [["qwen3.5:9b", "Smarter (qwen3.5:9b)"], ["qwen3.5:4b", "Faster (qwen3.5:4b)"]],
           "A model must be downloaded first: python setup_yui.py"),
    switch("AUTO_SEARCH", "Brain", "Search the web by herself for current facts"),
    switch("BROWSER_CONTROL", "Brain", "Let her use her own browser window (asks before clicking)"),
    number("BODY_HUE", "Look", "Body colour", 0, 360, 5),
    switch("SHOW_CHAT", "Look", "Show chat text"),
    switch("SHOW_PARTS", "Look", "Show names of her body parts"),
    switch("MINIMIZE_AFTER_OPEN", "Look", "Float after opening an app"),
    number("MINI_SIZE", "Look", "Floating body size", 160, 800, 10, "Or scroll the mouse wheel over her."),
]
BY_KEY = {f["key"]: f for f in FIELDS}


def _file():
    return data_folder() / "settings.json"


def _saved():
    try:
        saved = json.loads(_file().read_text(encoding="utf-8"))
        return saved if isinstance(saved, dict) else {}
    except (OSError, ValueError):
        return {}


def check(key, value):
    """The value made safe to use, or None if it isn't allowed."""
    field = BY_KEY.get(key)
    if not field:
        return None
    if field["type"] == "bool":
        return value if isinstance(value, bool) else None
    if field["type"] == "range":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
            return None
        value = min(max(value, field["min"]), field["max"])
        return int(round(value)) if isinstance(field["step"], int) else round(float(value), 3)
    if field["type"] == "choice":
        return next((v for v, _ in field["options"] if type(v) is type(value) and v == value), None)
    if not isinstance(value, str):
        return None
    value = " ".join(value.split())[:field["max"]]  # names only: letters, spaces and a few marks
    return value if re.fullmatch(r"[^\W\d_](?:[^\W\d_]|[ \u0900-\u0963'.-])*", value) else None


def _use(key, value):
    setattr(config, key, value)
    if key == "AI_NAME":
        name, defaults = WAKE_DEFAULTS
        config.WAKE_NAMES = list(defaults) if value.lower() == name.lower() else [value.lower()]


def load():
    for key, value in _saved().items():
        value = check(key, value)
        if value is not None:
            _use(key, value)


def update(values):
    """Apply and save changes. Returns the names of the settings that changed."""
    with lock:
        good = {k: check(k, v) for k, v in values.items()}
        good = {k: v for k, v in good.items() if v is not None}
        for key, value in good.items():
            _use(key, value)
        if good:
            _file().write_text(json.dumps(dict(_saved(), **good)), encoding="utf-8")
        return list(good)


def change(name, step):
    """Returns False if it is already at the limit."""
    old = getattr(config, name)
    update({name: old + step})
    return getattr(config, name) != old


def public():
    """What the settings panel shows."""
    return [dict(f, value=getattr(config, f["key"])) for f in FIELDS]
