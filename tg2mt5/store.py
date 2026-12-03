"""SQLite record of every signal opened, so replies and edits can be linked to it."""
from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .models import TradeSignal


@dataclass
class StoredSignal:
    sig: int
    chat_id: int
    msg_id: int
    signal: TradeSignal
    text: str
    created: float


class SignalStore:
    def __init__(self, path: Path | str = ":memory:"):
        self.db = sqlite3.connect(str(path))
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS signals (
                   sig INTEGER PRIMARY KEY AUTOINCREMENT,
                   chat_id INTEGER NOT NULL,
                   msg_id INTEGER NOT NULL,
                   levels TEXT NOT NULL,
                   text TEXT NOT NULL DEFAULT '',
                   created REAL NOT NULL,
                   UNIQUE (chat_id, msg_id))"""
        )
        # Start ids from the clock so a deleted/new database never reuses an id the EA has seen.
        if not self.db.execute("SELECT 1 FROM sqlite_sequence WHERE name='signals'").fetchone():
            self.db.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('signals', ?)",
                            (max(0, int(time.time()) - 1_700_000_000),))
        self.db.commit()

    @staticmethod
    def _row(row) -> Optional[StoredSignal]:
        if not row:
            return None
        sig, chat_id, msg_id, levels, text, created = row
        return StoredSignal(sig, chat_id, msg_id, TradeSignal.from_dict(json.loads(levels)), text, created)

    def add(self, chat_id: int, msg_id: int, signal: TradeSignal, text: str = "",
            created: Optional[float] = None) -> StoredSignal:
        cur = self.db.execute(
            "INSERT INTO signals (chat_id, msg_id, levels, text, created) VALUES (?, ?, ?, ?, ?)",
            (chat_id, msg_id, json.dumps(signal.to_dict()), text, created or time.time()),
        )
        self.db.commit()
        return self.get_by_sig(cur.lastrowid)

    def get(self, chat_id: int, msg_id: int) -> Optional[StoredSignal]:
        return self._row(self.db.execute(
            "SELECT sig, chat_id, msg_id, levels, text, created FROM signals WHERE chat_id=? AND msg_id=?",
            (chat_id, msg_id)).fetchone())

    def get_by_sig(self, sig: int) -> Optional[StoredSignal]:
        return self._row(self.db.execute(
            "SELECT sig, chat_id, msg_id, levels, text, created FROM signals WHERE sig=?", (sig,)).fetchone())

    def last_for_chat(self, chat_id: int, max_age_sec: float, now: Optional[float] = None) -> Optional[StoredSignal]:
        since = (now or time.time()) - max_age_sec
        return self._row(self.db.execute(
            "SELECT sig, chat_id, msg_id, levels, text, created FROM signals "
            "WHERE chat_id=? AND created>=? ORDER BY msg_id DESC LIMIT 1", (chat_id, since)).fetchone())

    def update(self, sig: int, signal: TradeSignal, text: str) -> None:
        self.db.execute("UPDATE signals SET levels=?, text=? WHERE sig=?",
                        (json.dumps(signal.to_dict()), text, sig))
        self.db.commit()

    def close(self) -> None:
        self.db.close()
