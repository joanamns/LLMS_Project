"""Local journals: user identity is injected by the UI, never chosen by an LLM."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path


class Journals:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS entries (
                id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, kind TEXT NOT NULL,
                entry_date TEXT NOT NULL, text TEXT NOT NULL, mood TEXT NOT NULL,
                tags TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
            db.execute("CREATE INDEX IF NOT EXISTS user_kind ON entries(user_id,kind,entry_date)")

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def add(self, user_id, kind, text, mood="", tags=None, entry_date=None):
        with self.connect() as db:
            return self._insert(db, user_id, kind, text, mood, tags, entry_date)

    def save_exploration(self, state):
        """Commit the opted-in dream and its waking context together."""
        with self.connect() as db:
            self._insert(db, state.user_id, "dream", state.dream_text, state.dream_emotions)
            if state.daily_life_context.strip():
                self._insert(db, state.user_id, "daily", state.daily_life_context, state.reported_mood)

    @staticmethod
    def _insert(db, user_id, kind, text, mood, tags=None, entry_date=None):
        if kind not in ("dream", "daily") or not text.strip() or len(text) > 8000:
            raise ValueError("Choose dream/daily and enter 1-8000 characters")
        day = date.fromisoformat(entry_date or date.today().isoformat()).isoformat()
        return db.execute("INSERT INTO entries(user_id,kind,entry_date,text,mood,tags) VALUES(?,?,?,?,?,?)",
                          (user_id, kind, day, text, mood[:300], json.dumps(tags or []))).lastrowid

    def list(self, user_id, kind, limit=50):
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM entries WHERE user_id=? AND kind=? ORDER BY entry_date DESC,id DESC LIMIT ?",
                              (user_id, kind, min(max(limit, 1), 100))).fetchall()
        return [{**dict(r), "tags": json.loads(r["tags"])} for r in rows]

    def search(self, user_id, kind, query, limit=5):
        # A bounded journal keyword search, separate from semantic research RAG.
        import re
        words = set(re.findall(r"\w+", query.casefold()))
        rows = self.list(user_id, kind, 100)
        ranked = sorted(rows, key=lambda r: len(words & set(re.findall(r"\w+", r["text"].casefold()))), reverse=True)
        return [{k: r[k] for k in ("id", "entry_date", "text", "mood", "tags")} for r in ranked[:limit]
                if words & set(re.findall(r"\w+", r["text"].casefold()))]

    def delete(self, user_id, entry_id):
        with self.connect() as db:
            db.execute("DELETE FROM entries WHERE user_id=? AND id=?", (user_id, entry_id))

    def counts(self, user_id):
        with self.connect() as db:
            rows = db.execute("SELECT kind,COUNT(*) FROM entries WHERE user_id=? GROUP BY kind", (user_id,)).fetchall()
        return {"dream": 0, "daily": 0, **dict(rows)}
