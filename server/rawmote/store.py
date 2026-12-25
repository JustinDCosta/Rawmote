"""SQLite storage. One household, a handful of rows: plain SQL is enough."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS passkeys (
    id TEXT PRIMARY KEY, public_key BLOB NOT NULL, sign_count INTEGER NOT NULL,
    label TEXT NOT NULL, created_at REAL NOT NULL, used_at REAL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    passkey_id TEXT NOT NULL REFERENCES passkeys(id) ON DELETE CASCADE,
    seen_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS codes (
    code_hash TEXT PRIMARY KEY, purpose TEXT NOT NULL, expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS keys (
    id TEXT PRIMARY KEY, key_hash TEXT NOT NULL UNIQUE, kind TEXT NOT NULL, label TEXT NOT NULL,
    created_at REAL NOT NULL, used_at REAL, expires_at REAL
);
CREATE TABLE IF NOT EXISTS plugs (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, device_id TEXT NOT NULL UNIQUE,
    local_key TEXT NOT NULL, address TEXT, version TEXT, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS computers (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE,
    macs TEXT NOT NULL DEFAULT '[]', info TEXT NOT NULL DEFAULT '{}',
    plug_id TEXT REFERENCES plugs(id) ON DELETE SET NULL,
    down_reason TEXT, changed_at REAL NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS watches (
    id TEXT PRIMARY KEY, computer_id TEXT NOT NULL REFERENCES computers(id) ON DELETE CASCADE,
    goal TEXT NOT NULL, every_minutes INTEGER NOT NULL, then_do TEXT NOT NULL,
    cut_plug INTEGER NOT NULL, status TEXT NOT NULL, next_check_at REAL, down_at REAL,
    started_at REAL NOT NULL, ended_at REAL, outcome TEXT
);
CREATE TABLE IF NOT EXISTS checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    watch_id TEXT NOT NULL REFERENCES watches(id) ON DELETE CASCADE,
    at REAL NOT NULL, verdict TEXT NOT NULL, seen TEXT NOT NULL, method TEXT, shots TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL,
    kind TEXT NOT NULL, computer_id TEXT, text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS subscriptions (
    endpoint TEXT PRIMARY KEY, data TEXT NOT NULL,
    passkey_id TEXT NOT NULL REFERENCES passkeys(id) ON DELETE CASCADE
);
"""

# Columns that came later. Databases of any age get the ones they lack.
ADDED = {
    "computers": {
        "cut_plug": "INTEGER NOT NULL DEFAULT 1",
        "follow_plug": "INTEGER NOT NULL DEFAULT 0",
        "force_locked": "INTEGER NOT NULL DEFAULT 0",
    },
}

EVENTS_KEPT = 500


class Store:
    def __init__(self, path: Path | str):
        if path != ":memory:":
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            # The file holds the keys of the plugs and of the model services: owner only.
            os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA)
        for table, columns in ADDED.items():
            present = {column["name"] for column in self.all(f"PRAGMA table_info({table})")}
            for name, kind in columns.items():
                if name not in present:
                    self.run(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")

    def run(self, sql: str, *args: Any) -> int:
        """Execute a statement and return how many rows it touched."""
        with self._lock:
            return self._db.execute(sql, args).rowcount

    def one(self, sql: str, *args: Any) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute(sql, args).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(row) for row in self._db.execute(sql, args).fetchall()]

    def insert(self, table: str, **values: Any) -> int:
        columns = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        with self._lock:
            return self._db.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values())).lastrowid

    def update(self, table: str, row_id: Any, **values: Any) -> None:
        columns = ", ".join(f"{name} = ?" for name in values)
        self.run(f"UPDATE {table} SET {columns} WHERE id = ?", *values.values(), row_id)

    def get(self, key: str, default: Any = None) -> Any:
        row = self.one("SELECT value FROM settings WHERE key = ?", key)
        return json.loads(row["value"]) if row else default

    def put(self, key: str, value: Any) -> None:
        self.run(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            key,
            json.dumps(value),
        )

    def log(self, kind: str, text: str, computer_id: str | None = None) -> None:
        """Add a line to the activity list."""
        last = self.insert("events", at=time.time(), kind=kind, computer_id=computer_id, text=text)
        self.run("DELETE FROM events WHERE id <= ?", last - EVENTS_KEPT)

    def close(self) -> None:
        with self._lock:
            self._db.close()
