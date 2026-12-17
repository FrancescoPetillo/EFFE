"""SQLite persistence for EFFE.

The database lives in the user's data directory (``%APPDATA%\\EFFE`` on
Windows, ``~/.local/share/EFFE`` elsewhere) unless a path is given.  The
schema is versioned with ``PRAGMA user_version`` and migrated on open.
"""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

SCHEMA_VERSION = 1

_SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,
    big_blind   REAL    NOT NULL CHECK (big_blind > 0),
    source      TEXT    NOT NULL CHECK (source IN ('real', 'simulated', 'study')),
    started_at  TEXT    NOT NULL,
    ended_at    TEXT,
    notes       TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS hands (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER REFERENCES sessions(id) ON DELETE CASCADE,
    played_at   TEXT    NOT NULL,
    hole        TEXT    NOT NULL,
    board       TEXT    NOT NULL DEFAULT '',
    hand_class  TEXT    NOT NULL,
    position    TEXT    NOT NULL DEFAULT '',
    stack       REAL,
    big_blind   REAL    NOT NULL CHECK (big_blind > 0),
    result      REAL,
    category    TEXT    NOT NULL DEFAULT '',
    source      TEXT    NOT NULL CHECK (source IN ('real', 'simulated', 'study')),
    notes       TEXT    NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_hands_session  ON hands(session_id);
CREATE INDEX IF NOT EXISTS idx_hands_position ON hands(position);
CREATE INDEX IF NOT EXISTS idx_hands_class    ON hands(hand_class);
CREATE INDEX IF NOT EXISTS idx_hands_played   ON hands(played_at);
"""


def user_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    path = base / "EFFE"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_db_path() -> Path:
    return user_data_dir() / "effe.db"


class Database:
    """Thin wrapper around a SQLite connection (one per thread)."""

    def __init__(self, path: str | os.PathLike | None = None) -> None:
        self.path = str(path) if path is not None else str(default_db_path())
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")
        self._migrate()

    def _migrate(self) -> None:
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError(f"Database creato da una versione più recente di EFFE (schema {version})")
        if version < 1:
            with self.conn:
                self.conn.executescript(_SCHEMA_V1)
                self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @property
    def schema_version(self) -> int:
        return self.conn.execute("PRAGMA user_version").fetchone()[0]

    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        return self.conn.execute(sql, params)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
