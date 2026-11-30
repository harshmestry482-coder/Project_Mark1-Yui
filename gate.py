"""Decides whether something you said out loud was meant for Yui."""
import re
import time

import config


class Gate:
    def __init__(self):
        self.last_talk = 0.0  # when Yui was last speaking or thinking

    def touch(self):
        self.last_talk = time.time()

    def accept(self, text, started, urgent):
        """Returns the words to act on, "" if you only called her name, or None to ignore.
        urgent: she is waiting for yes/no, or you said stop while she talks."""
        if config.LISTEN_MODE != "wake":
            return text
        names = "|".join(re.escape(n) for n in sorted(config.WAKE_NAMES, key=len, reverse=True))
        at_start = re.match(rf"\W*(?:(?:hey|hi|hello|okay|ok|अरे|हे)\W+)?(?:{names})(?![\wऀ-ॿ])\W*", text, re.I)
        if at_start:
            return text[at_start.end():].strip()
        if re.search(rf",\W*(?:{names})\W*$", text, re.I):
            return text
        if urgent or started - self.last_talk <= config.FOLLOW_UP_SECONDS:
            return text
        return None
