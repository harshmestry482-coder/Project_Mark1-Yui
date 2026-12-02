"""Quiet work Yui does when you're not talking: learning lessons and compressing old chats."""
import json
import queue
import re
import threading
import time

import ollama

import anatomy
import bus
import config

CORRECTION = re.compile(
    r"\b(that'?s (wrong|incorrect|not right|not true|not what)|you('re| are) (wrong|mistaken)|"
    r"you made a mistake|not what i (asked|meant|said)|i (meant|already told you)|next time|"
    r"from now on|stop (doing|saying|calling)|don'?t (do|say|call me) that)\b|^no[,.!]", re.I)


def ask_json(instruction, material, fields):
    """Ask the model for an answer in a fixed shape."""
    schema = {"type": "object", "properties": fields, "required": list(fields)}
    answer = ollama.chat(model=config.MODEL, think=False, format=schema, keep_alive="30m",
                         options={"num_ctx": config.CONTEXT, "temperature": 0.1},
                         messages=[{"role": "system", "content": instruction},
                                   {"role": "user", "content": material}])
    return json.loads(answer["message"]["content"])


class Learner:
    def __init__(self, memory, is_busy):
        self.memory, self.is_busy = memory, is_busy
        self.jobs = queue.Queue()
        self.last_active = time.time()
        threading.Thread(target=self._run, daemon=True).start()

    def notice_correction(self, text, previous):
        """previous is the chat before your correction."""
        self.last_active = time.time()
        if previous and CORRECTION.search(text):
            self.jobs.put((previous[-2:], text, self.memory.version))

    def _idle(self):
        if self.is_busy():
            self.last_active = time.time()
        return time.time() - self.last_active > config.IDLE_SECONDS

    def _run(self):
        while True:
            time.sleep(2)
            if not self._idle():
                continue
            try:
                if not self.jobs.empty():
                    self._lesson(*self.jobs.get())
                elif rows := self.memory.old_chat():
                    self._compress(rows)
            except Exception as error:
                bus.notice(f"Background learning failed: {error}")
                self.last_active = time.time() + 300  # try again later

    def _lesson(self, previous, correction, version):
        chat = "\n".join(f"{m['role']}: {m['content']}" for m in previous)
        result = ask_json(
            "The user may be correcting an AI assistant. Write ONE short lesson the assistant should "
            "follow next time, based only on what the user said. Use an empty string if there is no "
            "clear lesson.", f"{chat}\nuser (correction): {correction}", {"lesson": {"type": "string"}})
        lesson = result.get("lesson", "").strip()
        if lesson and version == self.memory.version:
            self.memory.remember("lesson", lesson)
            anatomy.note("learning", f"Learned: {lesson}")
            bus.notice(f"Lesson saved: {lesson}")

    def _compress(self, rows):
        version = self.memory.version
        chat = "\n".join(f"{role}: {content}" for _, role, content in rows)
        result = ask_json(
            "Compress this chat for long-term memory. 'summary': at most 4 sentences about what was "
            "discussed and decided. 'facts': lasting facts the USER stated about themselves, at most 5, "
            "each a short sentence. Never take facts from the assistant's lines. Never include "
            "passwords, keys or ID numbers.", chat[-12000:],
            {"summary": {"type": "string"}, "facts": {"type": "array", "items": {"type": "string"}}})
        if not result.get("summary", "").strip():
            raise ValueError("the model returned an empty summary")
        self.memory.compress(rows, result["summary"], result.get("facts", [])[:5], version)
        anatomy.note("learning", f"Compressed {len(rows)} old messages into a summary")
