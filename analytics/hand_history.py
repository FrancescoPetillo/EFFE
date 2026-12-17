"""Hand history storage with filtering."""

from __future__ import annotations

from dataclasses import dataclass

from core.cards import cards_str, parse_cards
from core.evaluator import analyze
from database.db import Database
from database.models import HandRecord


@dataclass
class HandFilter:
    session_id: int | None = None
    position: str | None = None
    source: str | None = None
    hand_class: str | None = None
    date_from: str | None = None   # ISO date/time, inclusive
    date_to: str | None = None     # ISO date/time, inclusive (date-only = whole day)
    outcome: str | None = None     # "won" | "lost" | "even" | "unrecorded"
    text: str | None = None        # search in notes / cards
    limit: int | None = None


def _row(r) -> HandRecord:
    return HandRecord(
        hole=parse_cards(r["hole"]), board=parse_cards(r["board"]) if r["board"] else [],
        position=r["position"], stack=r["stack"], big_blind=r["big_blind"], result=r["result"],
        source=r["source"], session_id=r["session_id"], played_at=r["played_at"], notes=r["notes"],
        category=r["category"], id=r["id"])


class HandHistory:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _category(rec: HandRecord) -> str:
        if len(rec.board) >= 3:
            return analyze(rec.hole, rec.board).description
        return ""

    def add(self, rec: HandRecord) -> HandRecord:
        rec.validate()
        rec.category = rec.category or self._category(rec)
        with self.db.conn:
            cur = self.db.execute(
                """INSERT INTO hands(session_id, played_at, hole, board, hand_class, position, stack,
                   big_blind, result, category, source, notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (rec.session_id, rec.played_at, cards_str(rec.hole), cards_str(rec.board), rec.hand_class,
                 rec.position, rec.stack, rec.big_blind, rec.result, rec.category, rec.source, rec.notes))
        rec.id = cur.lastrowid
        return rec

    def update(self, rec: HandRecord) -> None:
        if rec.id is None:
            raise ValueError("Mano senza id")
        rec.validate()
        rec.category = self._category(rec)
        with self.db.conn:
            self.db.execute(
                """UPDATE hands SET session_id=?, played_at=?, hole=?, board=?, hand_class=?, position=?,
                   stack=?, big_blind=?, result=?, category=?, source=?, notes=? WHERE id=?""",
                (rec.session_id, rec.played_at, cards_str(rec.hole), cards_str(rec.board), rec.hand_class,
                 rec.position, rec.stack, rec.big_blind, rec.result, rec.category, rec.source, rec.notes,
                 rec.id))

    def delete(self, hand_id: int) -> None:
        with self.db.conn:
            self.db.execute("DELETE FROM hands WHERE id = ?", (hand_id,))

    def get(self, hand_id: int) -> HandRecord | None:
        r = self.db.execute("SELECT * FROM hands WHERE id = ?", (hand_id,)).fetchone()
        return _row(r) if r else None

    def query(self, f: HandFilter | None = None) -> list[HandRecord]:
        f = f or HandFilter()
        where, params = [], []
        if f.session_id is not None:
            where.append("session_id = ?")
            params.append(f.session_id)
        if f.position:
            where.append("position = ?")
            params.append(f.position)
        if f.source:
            where.append("source = ?")
            params.append(f.source)
        if f.hand_class:
            where.append("hand_class = ?")
            params.append(f.hand_class)
        if f.date_from:
            where.append("played_at >= ?")
            params.append(f.date_from)
        if f.date_to:
            where.append("played_at <= ?")
            params.append(f.date_to + (" 23:59:59" if len(f.date_to) == 10 else ""))
        if f.outcome == "won":
            where.append("result > 0")
        elif f.outcome == "lost":
            where.append("result < 0")
        elif f.outcome == "even":
            where.append("result = 0")
        elif f.outcome == "unrecorded":
            where.append("result IS NULL")
        if f.text:
            where.append("(notes LIKE ? OR hole LIKE ? OR board LIKE ? OR category LIKE ?)")
            like = f"%{f.text}%"
            params += [like, like, like, like]
        sql = "SELECT * FROM hands"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY played_at ASC, id ASC"
        if f.limit:
            sql += " LIMIT ?"
            params.append(int(f.limit))
        return [_row(r) for r in self.db.execute(sql, tuple(params))]

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM hands").fetchone()[0]
