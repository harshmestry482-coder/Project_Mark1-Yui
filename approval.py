"""Asks your permission before Yui changes anything. No answer means no."""
import threading

import bus

YES = {"yes", "yes please", "yep", "sure", "allow", "do it", "go ahead", "yes do it",
       "haan", "haan ji", "हाँ", "हां", "हो", "होय"}
NO = {"no", "nope", "no thanks", "don't", "deny", "cancel", "don't do it",
      "nahi", "नहीं", "नही", "नाही", "नको", "मत करो"}


class Approval:
    def __init__(self):
        self.pending = False
        self.allowed = False
        self.answered = threading.Event()

    def ask(self, question, detail, say, cancelled, seconds=45):
        self.answered.clear()
        self.allowed = False
        self.pending = True
        bus.emit("confirm", question=question, detail=detail)
        say(question + " Say yes or no.")
        waited = 0.0
        while not self.answered.wait(0.2) and not cancelled.is_set() and waited < seconds:
            waited += 0.2
        self.pending = False
        bus.emit("confirm_done")
        return self.allowed and not cancelled.is_set()

    def answer(self, allowed):
        if self.pending:
            self.allowed = allowed
            self.pending = False
            self.answered.set()
