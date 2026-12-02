"""Clear orders she carries out straight away, without waiting for the AI model."""
import re

import config

ASK = r"(?:(?:can|could|will|would) you |please |now |ok |okay |so |i want you to )*"
OPEN = [
    rf"^{ASK}(open|launch|start|run)(?: up)? (?:the |my )?(.+?)(?: app| application| software)?(?: for me| please| now)*$",
    r"^(.+?) (kholo|khol do|chalu karo|ughad|ughda)$",
    r"^(.+?) (खोलो|खोल दो|खोलिए|चालू करो|उघड|उघडा|चालू कर|चालू करा)$",
]
NOT_APPS = {"it", "this", "that", "them", "one", "file", "the", "app", "something", "anything"}
# websites she can open by name when there is no app for them
SITES = {"youtube": "https://www.youtube.com", "google": "https://www.google.com",
         "gmail": "https://mail.google.com", "github": "https://github.com",
         "whatsapp": "https://web.whatsapp.com", "instagram": "https://www.instagram.com"}
SEARCH_PAGES = {"youtube": "https://www.youtube.com/results?search_query=",
                "google": "https://www.google.com/search?q="}
HINDI_NAMES = {"क्रोम": "chrome", "नोटपैड": "notepad", "नोटपॅड": "notepad", "कैलकुलेटर": "calculator",
               "कॅल्क्युलेटर": "calculator", "यूट्यूब": "youtube", "युट्युब": "youtube", "गूगल": "google",
               "सेटिंग्स": "settings", "सेटिंग": "settings", "व्हाट्सएप": "whatsapp", "व्हॉट्सॲप": "whatsapp"}
KEY_ORDERS = {
    "save": "ctrl+s", "save it": "ctrl+s", "save the file": "ctrl+s", "save this": "ctrl+s",
    "select all": "ctrl+a", "copy": "ctrl+c", "copy that": "ctrl+c", "copy it": "ctrl+c",
    "paste": "ctrl+v", "paste it": "ctrl+v", "undo": "ctrl+z", "undo that": "ctrl+z",
    "new tab": "ctrl+t", "open a new tab": "ctrl+t", "open new tab": "ctrl+t", "new file": "ctrl+n",
    "close tab": "ctrl+w", "close the tab": "ctrl+w", "close this tab": "ctrl+w",
    "close this window": "alt+f4", "close this app": "alt+f4", "close the window": "alt+f4",
    "scroll down": "page down", "scroll up": "page up", "play music": "play pause",
    "pause music": "play pause", "pause the music": "play pause", "pause the video": "play pause",
    "play the video": "play pause", "next song": "next track", "previous song": "previous track",
    "volume up": "volume up", "volume down": "volume down", "mute": "mute", "unmute": "mute",
}
SCREEN = re.compile(
    r"\b(?:my|the|this) (?:screen|window)\b|\bscreen (?:pe|par|var)\b|स्क्रीन (?:पर|पे|वर)|"
    r"स्क्रीनवर|what am i looking at|what(?:'s| is) on screen", re.I)
LOOKING = re.compile(r"\b(look|see|what|what's|read|check|tell|describe|help|explain|watch|dekh|bagh|kya|kay)\b|"
                     r"क्या|काय|देख|बघ|पढ़|वाच", re.I)


def clean(text):
    """Without her name at the start, and without punctuation at the end."""
    names = "|".join(re.escape(n) for n in sorted(config.WAKE_NAMES, key=len, reverse=True))
    text = re.sub(rf"^\W*(?:(?:hey|hi|ok|okay|अरे|हे)\W+)?(?:{names})(?![\wऀ-ॿ])[,.!:]?\s*", "", text.strip(), flags=re.I)
    return re.sub(r"[.!?।\s]+$", "", text)


def plain(text):
    return " ".join(re.sub(r"[,!?।]|\.(?=\s|$)", " ", clean(text).lower()).split())


def app_to_open(text):
    """The app name in "open ..." orders, or None."""
    words = plain(text)
    for number, pattern in enumerate(OPEN):
        found = re.match(pattern, words)
        if found:
            name = found.group(2 if number == 0 else 1).strip()
            name = HINDI_NAMES.get(name, name)
            return name if len(name) >= 3 and name not in NOT_APPS else None
    return None


def surely_an_app(text):
    """True for short "open X" orders, where it's worth saying that X wasn't found."""
    found = re.match(OPEN[0], plain(text))
    return bool(found and found.group(1) in ("open", "launch") and len(found.group(2).split()) <= 3
                and not found.group(2).startswith(("a ", "an ", "this ", "that ")))


def split_open(text):
    """ "open notepad and type hi" becomes ("open notepad", "type hi")."""
    parts = re.split(r"[,]?\s+(?:and then|and|then|aur|और|आणि)\s+(?=(?:type|write|search|press|play|find|go|make|टाइप)\b)",
                     clean(text), maxsplit=1, flags=re.I)
    return (parts[0], parts[1]) if len(parts) == 2 else (parts[0], "")


def action(text, site=None):
    """A direct order as (kind, detail), or None if the AI model should handle it."""
    words, original = plain(text), clean(text)
    polite = re.sub(rf"^{ASK}", "", words)
    polite = re.sub(r"(?: please| for me| now)+$", "", polite)

    if re.fullmatch(r"(?:clear|delete|erase|wipe|remove) (?:all )?(?:the |our |my |your )?(?:chat |conversation )?"
                    r"(?:history|chats?|conversations?)", polite):
        return "clear_history", None
    if re.fullmatch(r"forget everything|(?:clear|delete|erase|wipe|reset) (?:all )?(?:of )?(?:your |the )?"
                    r"(?:memory|memories)", polite):
        return "clear_memory", None
    found = re.fullmatch(r"forget (?:about |everything about )(.+)", polite)
    if found and found.group(1) not in NOT_APPS:
        return "forget", found.group(1)
    found = re.fullmatch(r"(?:speak|talk) (?:a (?:bit|little) )?(faster|slower)", polite)
    if found:
        return "speed", 0.1 if found.group(1) == "faster" else -0.1

    key = KEY_ORDERS.get(polite)
    if not key:
        found = re.fullmatch(r"(?:press|hit) (?:the )?(.+?)(?: key| button)?", polite)
        key = found.group(1).replace("control ", "ctrl+").replace("ctrl ", "ctrl+") if found else None
    if key:
        return "key", key

    found = re.match(rf"^{ASK}type(?: out)?[,:]? +(.+)$", original, re.I) or \
        re.match(r"^(.+?) (?:type karo|type kar|टाइप करो|टाइप कर|टाइप करा)$", original, re.I)
    if found:
        return "type", found.group(1).strip().strip("\"'“”")

    found = re.fullmatch(r"(?:search|find|play)(?: for)? (.+?) (?:on|in) (youtube|google|chrome|the browser)", polite)
    if found:
        return "search", ("youtube" if found.group(2) == "youtube" else "google", found.group(1))
    found = re.fullmatch(r"(?:search|find|play)(?: for)? (.+)", polite)
    if found and site in SEARCH_PAGES:  # "open youtube and search for ..."
        return "search", (site, found.group(1))
    return None


def wants_screen(text):
    return bool(SCREEN.search(text) and LOOKING.search(text))
