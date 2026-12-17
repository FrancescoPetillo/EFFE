"""CRUD for study / play sessions."""

from __future__ import annotations

from database.db import Database
from database.models import Session, now_iso


def _row(r) -> Session:
    return Session(name=r["name"], big_blind=r["big_blind"], source=r["source"],
                   started_at=r["started_at"], ended_at=r["ended_at"], notes=r["notes"], id=r["id"])


class SessionRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def create(self, session: Session) -> Session:
        session.validate()
        with self.db.conn:
            cur = self.db.execute(
                "INSERT INTO sessions(name, big_blind, source, started_at, ended_at, notes) VALUES (?,?,?,?,?,?)",
                (session.name.strip(), session.big_blind, session.source, session.started_at,
                 session.ended_at, session.notes))
        session.id = cur.lastrowid
        return session

    def get(self, session_id: int) -> Session | None:
        r = self.db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return _row(r) if r else None

    def list(self) -> list[Session]:
        return [_row(r) for r in self.db.execute("SELECT * FROM sessions ORDER BY started_at DESC, id DESC")]

    def update(self, session: Session) -> None:
        if session.id is None:
            raise ValueError("Sessione senza id")
        session.validate()
        with self.db.conn:
            self.db.execute(
                "UPDATE sessions SET name=?, big_blind=?, source=?, started_at=?, ended_at=?, notes=? WHERE id=?",
                (session.name.strip(), session.big_blind, session.source, session.started_at,
                 session.ended_at, session.notes, session.id))

    def end(self, session_id: int) -> None:
        with self.db.conn:
            self.db.execute("UPDATE sessions SET ended_at = ? WHERE id = ?", (now_iso(), session_id))

    def delete(self, session_id: int) -> None:
        """Delete a session and (cascade) its hands."""
        with self.db.conn:
            self.db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
