"""Yui's long-term memory, stored in data/memory.db on your PC.

fact     things about you           (kept forever)
lesson   what she learned from you  (kept forever)
summary  old chats made short       (oldest unused ones are dropped after MAX_SUMMARIES)

Old chat text is also kept zipped, up to MAX_ARCHIVE_MB.
"""
import json
import re
import sqlite3
import threading
import time
import zlib

import numpy as np
import ollama

import anatomy
import bus
import config


def data_folder():
    """Private files live here. GitHub is told to ignore everything inside."""
    folder = config.FOLDER / "data"
    folder.mkdir(exist_ok=True)
    (folder / ".gitignore").write_text("*\n")
    return folder


BASE_NERVES = 5000  # she starts with these. New knowledge adds more
GROWTH = {"fact": 10, "lesson": 25, "summary": 15, "message": 2, "task": 3}


def words_of(text):
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2}


class Memory:
    def __init__(self):
        self.lock = threading.RLock()
        self.version = 0             # changes when you erase memory
        self.warned = False
        folder = data_folder()
        self.db = sqlite3.connect(folder / "memory.db", check_same_thread=False)
        self.db.executescript("""
            PRAGMA secure_delete = ON;
            CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, kind TEXT, text TEXT,
                vector BLOB, created REAL, used REAL);
            CREATE TABLE IF NOT EXISTS chat (id INTEGER PRIMARY KEY, role TEXT, content TEXT, created REAL);
            CREATE TABLE IF NOT EXISTS archive (id INTEGER PRIMARY KEY, packed BLOB, created REAL);
            CREATE TABLE IF NOT EXISTS growth (id INTEGER PRIMARY KEY, nerves INTEGER);
        """)
        if not self.db.execute("SELECT 1 FROM growth").fetchone():  # count what she already knows
            known = sum(GROWTH.get(kind, 0) * n for kind, n in
                        self.db.execute("SELECT kind, COUNT(*) FROM notes GROUP BY kind"))
            known += GROWTH["message"] * self.db.execute("SELECT COUNT(*) FROM chat").fetchone()[0]
            with self.db:
                self.db.execute("INSERT INTO growth VALUES (1, ?)", (BASE_NERVES + known,))
        self._import_old()

    def _import_old(self):
        """Move memories from the old memory.json into the database, once."""
        old = config.FOLDER / "memory.json"
        if not old.exists():
            return
        try:
            data = json.loads(old.read_text(encoding="utf-8"))
            for fact in data.get("facts", []):
                self.remember("fact", fact)
            for message in data.get("history", []):
                self.add(message["role"], message["content"])
            old.replace(config.FOLDER / "data" / "memory.imported.json")
        except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
            bus.notice(f"Couldn't import the old memory.json: {error}")

    # ---------- short-term chat ----------
    @property
    def history(self):
        with self.lock:
            rows = self.db.execute("SELECT role, content FROM chat ORDER BY id DESC LIMIT ?",
                                   (config.RECENT_MESSAGES,)).fetchall()
        return [{"role": role, "content": content} for role, content in reversed(rows)]

    def add(self, role, content):
        with self.lock, self.db:
            self.db.execute("INSERT INTO chat (role, content, created) VALUES (?, ?, ?)",
                            (role, content, time.time()))
            self.db.execute("UPDATE growth SET nerves = nerves + ?", (GROWTH["message"],))

    # ---------- long-term notes ----------
    def _embed(self, text, purpose):
        """Turn text into numbers, so notes can be found by meaning."""
        try:
            result = ollama.embed(model=config.EMBED_MODEL, input=f"{purpose}: {text}",
                                  options={"num_gpu": 0}, keep_alive="30m")  # CPU saves GPU memory
            vector = np.array(result["embeddings"][0], dtype=np.float32)
            return vector / (np.linalg.norm(vector) or 1)
        except Exception as error:
            if not self.warned:
                self.warned = True
                bus.notice(f"Memory search is using plain words only: {error}")
            return None

    def remember(self, kind, text):
        text = " ".join(str(text).split())[:600]
        if not text:
            return
        vector = self._embed(text, "search_document")
        blob = None if vector is None else vector.astype(np.float16).tobytes()  # half the space
        now = time.time()
        with self.lock, self.db:
            rows = self.db.execute("SELECT id, text FROM notes WHERE kind = ?", (kind,)).fetchall()
            same = next((i for i, old in rows if old.lower() == text.lower()), None)
            if same:
                self.db.execute("UPDATE notes SET used = ? WHERE id = ?", (now, same))
            else:
                self.db.execute("INSERT INTO notes (kind, text, vector, created, used) VALUES (?,?,?,?,?)",
                                (kind, text, blob, now, now))
                if kind in GROWTH:
                    self.grow(kind)
                anatomy.note("memory", f"Saved a {kind}: {text}")
            extra = self.db.execute("SELECT id FROM notes WHERE kind = 'summary' ORDER BY used DESC "
                                    "LIMIT -1 OFFSET ?", (config.MAX_SUMMARIES,)).fetchall()
            self.db.executemany("DELETE FROM notes WHERE id = ?", extra)

    def recall(self, query, limit=6):
        """The notes that matter most for this message, as (kind, date, text)."""
        with self.lock:
            rows = self.db.execute("SELECT id, kind, text, vector, created FROM notes").fetchall()
        if not rows:
            return []
        vector = self._embed(query, "search_query")
        wanted = words_of(query)
        scored = []
        for number, kind, text, blob, created in rows:
            score = len(wanted & words_of(text)) / (len(wanted) or 1)
            if vector is not None and blob and len(blob) == len(vector) * 2:
                score = 0.8 * float(vector @ np.frombuffer(blob, dtype=np.float16)) + 0.2 * score
                keep = score > config.MIN_MATCH
            else:
                keep = score > 0
            if keep:
                scored.append((score, created, number, kind, text))
        best = sorted(scored, reverse=True)[:limit]
        with self.lock, self.db:
            self.db.executemany("UPDATE notes SET used = ? WHERE id = ?",
                                [(time.time(), item[2]) for item in best])
        return [(kind, time.strftime("%d %b %Y", time.localtime(created)), text)
                for _, created, _, kind, text in best]

    # ---------- growth ----------
    def grow(self, what):
        """New knowledge adds nerves to her body."""
        with self.lock, self.db:
            self.db.execute("UPDATE growth SET nerves = nerves + ?", (GROWTH[what],))

    def stats(self):
        with self.lock:
            counts = dict(self.db.execute("SELECT kind, COUNT(*) FROM notes GROUP BY kind"))
            chat = self.db.execute("SELECT COUNT(*) FROM chat").fetchone()[0]
            packed = self.db.execute("SELECT COALESCE(SUM(LENGTH(packed)), 0) FROM archive").fetchone()[0]
            nerves = self.db.execute("SELECT nerves FROM growth").fetchone()[0]
        file = data_folder() / "memory.db"
        return {"fact": counts.get("fact", 0), "lesson": counts.get("lesson", 0),
                "summary": counts.get("summary", 0), "chat": chat, "nerves": nerves,
                "archive_kb": round(packed / 1000, 1), "file_kb": file.stat().st_size // 1000}

    def newest(self, kind, limit):
        with self.lock:
            rows = self.db.execute("SELECT text FROM notes WHERE kind = ? ORDER BY id DESC LIMIT ?",
                                   (kind, limit)).fetchall()
        return [row[0] for row in rows]

    def learn(self, text):
        """Keep facts from 'remember that ...' and 'my name is ...' exactly as you said them."""
        # Only a request counts, not sentences like "I can't remember that song"
        name = re.escape(config.AI_NAME)
        match = re.match(rf"\s*(?:(?:hey |ok |okay )?{name}[,.!]? +)?(?:(?:can|could) you +)?"
                         r"(?:please +)?remember (?:that )?(.+)", text, re.I)
        fact = match.group(1) if match and not text.strip().endswith("?") else None
        name = re.search(r"\bmy name is (\w+)", text, re.I)
        if not fact and name:
            fact = f"my name is {name.group(1)}"
        if fact:
            self.remember("fact", f'The user said: "{fact}"')

    # ---------- compression ----------
    def old_chat(self):
        """The oldest messages, once the chat has grown long enough to compress."""
        with self.lock:
            count = self.db.execute("SELECT COUNT(*) FROM chat").fetchone()[0]
            if count < config.COMPRESS_AFTER:
                return []
            return self.db.execute("SELECT id, role, content FROM chat ORDER BY id LIMIT ?",
                                   (count - config.RECENT_MESSAGES,)).fetchall()

    def compress(self, rows, summary, facts, version):
        """Replace old messages with a short summary, and zip the original text."""
        if version != self.version:
            return
        self.remember("summary", summary)
        for fact in facts:
            self.remember("fact", fact)
        packed = zlib.compress(json.dumps([row[1:] for row in rows]).encode(), 9)
        with self.lock, self.db:
            self.db.execute("INSERT INTO archive (packed, created) VALUES (?, ?)", (packed, time.time()))
            self.db.executemany("DELETE FROM chat WHERE id = ?", [(row[0],) for row in rows])
            total = 0
            for number, size in self.db.execute(
                    "SELECT id, LENGTH(packed) FROM archive ORDER BY id DESC").fetchall():
                total += size
                if total > config.MAX_ARCHIVE_MB * 1_000_000:
                    self.db.execute("DELETE FROM archive WHERE id = ?", (number,))

    def clear_history(self):
        """Removes past chats and their summaries. Facts and lessons stay."""
        with self.lock:
            self.version += 1
            with self.db:
                self.db.execute("DELETE FROM chat")
                self.db.execute("DELETE FROM archive")
                self.db.execute("DELETE FROM notes WHERE kind = 'summary'")
            self.db.execute("VACUUM")
            (config.FOLDER / "data" / "memory.imported.json").unlink(missing_ok=True)

    def matching(self, topic):
        """Ids of notes and chat lines that mention every word of the topic."""
        wanted = words_of(topic)
        if not wanted:
            return [], []
        with self.lock:
            notes = self.db.execute("SELECT id, text FROM notes").fetchall()
            chat = self.db.execute("SELECT id, content FROM chat").fetchall()
        return ([i for i, text in notes if wanted <= words_of(text)],
                [i for i, text in chat if wanted <= words_of(text)])

    def delete(self, notes, chat):
        with self.lock:
            self.version += 1
            with self.db:
                self.db.executemany("DELETE FROM notes WHERE id = ?", [(i,) for i in notes])
                self.db.executemany("DELETE FROM chat WHERE id = ?", [(i,) for i in chat])

    def clear(self):
        with self.lock:
            self.version += 1
            with self.db:
                self.db.execute("UPDATE growth SET nerves = ?", (BASE_NERVES,))
            with self.db:
                for table in ("notes", "chat", "archive"):
                    self.db.execute(f"DELETE FROM {table}")
            self.db.execute("VACUUM")
            (config.FOLDER / "data" / "memory.imported.json").unlink(missing_ok=True)
