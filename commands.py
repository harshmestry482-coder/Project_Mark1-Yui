"""Simple orders Yui carries out straight away, without waiting for the AI model."""
import re

OPEN = [
    r"^(?:(?:can|could|will) you |please |hey |ok |okay )*(?:open|launch|start|run)(?: up)? (?:the |my )?(.+?)"
    r"(?: app| application| software)?(?: for me| please| now)*$",
    r"^(.+?) (?:kholo|khol do|chalu karo|ughad|ughda)$",
    r"^(.+?) (?:खोलो|खोल दो|खोलिए|चालू करो|उघड|उघडा|चालू कर|चालू करा)$",
]
NOT_APPS = {"it", "this", "that", "them", "one", "file", "the", "app", "something", "anything"}


def app_to_open(text):
    """The app name in "open ..." orders, or None."""
    words = " ".join(re.sub(r"[,!?।]|\.(?=\s|$)", " ", text.lower()).split())
    for pattern in OPEN:
        found = re.match(pattern, words)
        if found:
            name = found.group(1).strip()
            return name if len(name) >= 3 and name not in NOT_APPS else None
    return None
