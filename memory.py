"""Saves facts and recent chat in memory.json so Yui remembers you."""
import json
import re

import config

FILE = config.FOLDER / "memory.json"


class Memory:
    def __init__(self):
        self.facts, self.history = [], []
        if FILE.exists():
            try:
                data = json.loads(FILE.read_text(encoding="utf-8"))
                self.facts = data.get("facts", [])
                self.history = data.get("history", [])
            except (ValueError, AttributeError):
                FILE.replace(FILE.with_suffix(".broken.json"))
                print("(memory.json was damaged, so I kept a copy and started fresh.)")

    def save(self):
        data = {"facts": self.facts, "history": self.history[-config.MAX_HISTORY:]}
        FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def add(self, role, content):
        self.history = (self.history + [{"role": role, "content": content}])[-config.MAX_HISTORY:]
        self.save()

    def learn(self, text):
        """Keep facts from 'remember that ...' and 'my name is ...'."""
        # Only a request counts, not sentences like "I can't remember that song"
        match = re.match(r"\s*(?:(?:hey |ok |okay )?yui[,.!]? +)?(?:(?:can|could) you +)?"
                         r"(?:please +)?remember (?:that )?(.+)", text, re.I)
        fact = match.group(1) if match and not text.strip().endswith("?") else None
        name = re.search(r"\bmy name is (\w+)", text, re.I)
        if not fact and name:
            fact = f"my name is {name.group(1)}"
        if fact and fact not in self.facts:
            self.facts.append(fact)
            self.save()

    def clear(self):
        self.facts, self.history = [], []
        self.save()
