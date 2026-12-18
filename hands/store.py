"""SQLite archive of complete hand records (``hand_records`` table).

The row keeps a few indexed columns for filtering; the hand itself is the JSON
of :class:`table.record.HandRecord`, so every number shown in a hand page is
recomputed by the engine from the recorded inputs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime

from core.cards import card_str
from core.ranges import Range, RangeError, hand_to_class
from database.db import Database
from table.actions import ActionType, Street
from table.engine import HandEngine, IllegalAction
from table.record import HandRecord


def _now() -> str:
    return datetime.now().isoformat(sep=" ", timespec="seconds")


def settle(record: HandRecord) -> HandEngine:
    """Replay a hand and, when possible, distribute the pots."""
    eng = record.engine()
    if eng.complete and eng.payouts is None:
        try:
            eng.showdown(record.winners)
        except IllegalAction:
            pass                                   # result unknown: never guessed
    return eng


def hero_result(record: HandRecord, seat: int | None = None) -> float | None:
    """Net chips of the hero, or ``None`` when the record does not determine it."""
    seat = record.config.hero_seat if seat is None else seat
    eng = settle(record)
    p = eng.players[seat]
    if p.folded:
        return -p.invested
    net = eng.net_results()
    return None if net is None else net[seat]


def hero_action_types(record: HandRecord, seat: int | None = None) -> list[str]:
    """Distinct voluntary actions of the hero, with preflop raise levels named."""
    seat = record.config.hero_seat if seat is None else seat
    out: list[str] = []
    for a in record.engine().actions:
        if a.seat != seat or a.type.is_post:
            continue
        name = a.label if a.type.is_aggressive else a.type.value
        if a.all_in:
            name = "all-in"
        if name not in out:
            out.append(name)
    return out


def record_to_text(record: HandRecord) -> str:
    """Write a hand in EFFE's text notation (read back by ``table.record.parse_text``)."""
    cfg = record.config
    pos = cfg.positions

    def f(x: float) -> str:
        return f"{x:.4f}".rstrip("0").rstrip(".")

    hero = cfg.seats[cfg.hero_seat]
    lines = [f"players: {cfg.n_players}", f"blinds: {f(cfg.small_blind)}/{f(cfg.big_blind)}"]
    if cfg.ante:
        lines.append(f"ante: {f(cfg.ante)}")
    if cfg.bb_ante:
        lines.append(f"bb ante: {f(cfg.bb_ante)}")
    stacks = [s.stack for s in cfg.seats]
    common = max(set(stacks), key=stacks.count)
    lines.append(f"stacks: {f(common)}")
    lines.append(f"hero: {pos[cfg.hero_seat]}" + (" " + card_str(hero.hole[0]) + card_str(hero.hole[1])
                                                   if hero.hole else ""))
    for i, s in enumerate(cfg.seats):
        if abs(s.stack - common) > 1e-9:
            lines.append(f"stack {pos[i]}: {f(s.stack)}")
        if i != cfg.hero_seat and s.name and s.name != pos[i]:
            lines.append(f"name {pos[i]}: {s.name}")
        if i != cfg.hero_seat and s.hole:
            lines.append(f"cards {pos[i]}: {card_str(s.hole[0])}{card_str(s.hole[1])}")
    eng = record.engine()
    street = None
    for a in eng.actions:
        if a.type.is_post:
            continue
        if a.street != street:
            street = a.street
            head = street.label.upper()
            if street != Street.PREFLOP:
                lo = {Street.FLOP: 0, Street.TURN: 3, Street.RIVER: 4}[street]
                cards = record.board[lo: street.board_cards]
                head += " " + " ".join(card_str(c) for c in cards)
            lines.append(head)
        if a.type == ActionType.FOLD:
            t = "fold"
        elif a.type == ActionType.CHECK:
            t = "check"
        elif a.type == ActionType.CALL:
            t = "call"
        else:
            t = f"{'bet' if a.type == ActionType.BET else 'raise'} {f(a.to_amount)}"
        lines.append(f"{pos[a.seat]}: {t}")
    # streets dealt after the betting stopped (all-in run-outs)
    last = street or Street.PREFLOP
    for st in (Street.FLOP, Street.TURN, Street.RIVER):
        if st > last and len(record.board) >= st.board_cards:
            lo = {Street.FLOP: 0, Street.TURN: 3, Street.RIVER: 4}[st]
            lines.append(st.label.upper() + " " + " ".join(card_str(c) for c in record.board[lo: st.board_cards]))
    if record.winners:
        lines.append("winner: " + " ".join(pos[w] for w in record.winners))
    if record.notes:
        lines.append(f"note: {record.notes}")
    return "\n".join(lines) + "\n"


@dataclass
class StoredHand:
    id: int
    record: HandRecord
    origin: str
    hero_position: str
    hero_class: str
    street_reached: int
    result: float | None
    session_tag: str
    notes: str
    analysis: dict | None
    imported_at: str

    @property
    def result_bb(self) -> float | None:
        return None if self.result is None else self.result / self.record.config.big_blind

    @property
    def title(self) -> str:
        return f"#{self.id} · {self.hero_position or '?'} · {self.hero_class or '??'}"


@dataclass
class HandQuery:
    position: str | None = None
    hand: str | None = None            # hand class ("AKs") or range notation ("TT+, AQs+")
    street: int | None = None          # hands that reached at least this street
    result: str | None = None          # "won" | "lost" | "even" | "unknown"
    action: str | None = None          # hero action type ("3-bet", "call", "all-in", ...)
    opponent: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    source: str | None = None
    origin: str | None = None
    session_tag: str | None = None
    ids: list[int] | None = None
    limit: int | None = None
    _classes: set[str] | None = field(default=None, repr=False)


class HandStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------ write
    def _columns(self, record: HandRecord, origin: str, session_tag: str) -> tuple:
        cfg = record.config
        eng = settle(record)
        hero = cfg.seats[cfg.hero_seat]
        hole = card_str(hero.hole[0]) + card_str(hero.hole[1]) if hero.hole else ""
        hc = hand_to_class(*hero.hole) if hero.hole else ""
        reached = max((int(a.street) for a in eng.actions), default=0)
        if eng.complete and eng.reached_showdown:
            reached = max(reached, min(3, {0: 0, 3: 1, 4: 2, 5: 3}.get(len(record.board), reached)))
        opponents = ",".join(s.name for i, s in enumerate(cfg.seats) if i != cfg.hero_seat)
        return (record.played_at, record.source, origin, cfg.hero_position, hc, hole,
                " ".join(card_str(c) for c in record.board), reached, hero_result(record), cfg.big_blind,
                cfg.n_players, "," + ",".join(hero_action_types(record)) + ",", "," + opponents + ",",
                session_tag, record.notes, json.dumps(record.to_dict(), ensure_ascii=False))

    def add(self, record: HandRecord, origin: str = "manual", session_tag: str = "",
            analysis: dict | None = None) -> int:
        record.validate()
        cols = self._columns(record, origin, session_tag)
        with self.db.conn:
            cur = self.db.execute(
                "INSERT INTO hand_records(played_at, source, origin, hero_position, hero_class, hole, board, "
                "street_reached, result, big_blind, n_players, action_types, opponents, session_tag, notes, data, "
                "imported_at, analysis) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (*cols, _now(), json.dumps(analysis, ensure_ascii=False) if analysis is not None else None))
        record.id = cur.lastrowid
        return cur.lastrowid

    def update(self, hand_id: int, record: HandRecord, session_tag: str | None = None) -> None:
        """Replace the hand (after an edit); the saved analysis is dropped because it may no longer apply."""
        record.validate()
        row = self.db.execute("SELECT origin, session_tag FROM hand_records WHERE id = ?", (hand_id,)).fetchone()
        if row is None:
            raise KeyError(hand_id)
        cols = self._columns(record, row["origin"], row["session_tag"] if session_tag is None else session_tag)
        with self.db.conn:
            self.db.execute(
                "UPDATE hand_records SET played_at=?, source=?, origin=?, hero_position=?, hero_class=?, hole=?, "
                "board=?, street_reached=?, result=?, big_blind=?, n_players=?, action_types=?, opponents=?, "
                "session_tag=?, notes=?, data=?, analysis=NULL WHERE id=?", (*cols, hand_id))

    def set_notes(self, hand_id: int, notes: str) -> None:
        sh = self.get(hand_id)
        if sh is None:
            raise KeyError(hand_id)
        sh.record.notes = notes
        with self.db.conn:
            self.db.execute("UPDATE hand_records SET notes = ?, data = ? WHERE id = ?",
                            (notes, json.dumps(sh.record.to_dict(), ensure_ascii=False), hand_id))

    def set_analysis(self, hand_id: int, analysis: dict | None) -> None:
        with self.db.conn:
            self.db.execute("UPDATE hand_records SET analysis = ? WHERE id = ?",
                            (json.dumps(analysis, ensure_ascii=False) if analysis is not None else None, hand_id))

    def delete(self, hand_id: int) -> None:
        with self.db.conn:
            self.db.execute("DELETE FROM hand_records WHERE id = ?", (hand_id,))
            self.db.execute("DELETE FROM decisions WHERE origin = 'review' AND ref_id = ?", (hand_id,))

    # ------------------------------------------------------------ read
    @staticmethod
    def _row(r) -> StoredHand:
        rec = HandRecord.from_dict(json.loads(r["data"]))
        rec.id = r["id"]
        return StoredHand(r["id"], rec, r["origin"], r["hero_position"], r["hero_class"], r["street_reached"],
                          r["result"], r["session_tag"], r["notes"],
                          json.loads(r["analysis"]) if r["analysis"] else None, r["imported_at"])

    def get(self, hand_id: int) -> StoredHand | None:
        r = self.db.execute("SELECT * FROM hand_records WHERE id = ?", (hand_id,)).fetchone()
        return self._row(r) if r else None

    def query(self, q: HandQuery | None = None) -> list[StoredHand]:
        q = q or HandQuery()
        sql, params = "SELECT * FROM hand_records WHERE 1=1", []

        def add(clause: str, *values) -> None:
            nonlocal sql
            sql += " AND " + clause
            params.extend(values)

        if q.position:
            add("hero_position = ?", q.position)
        if q.street is not None:
            add("street_reached >= ?", int(q.street))
        if q.result == "won":
            add("result > 0")
        elif q.result == "lost":
            add("result < 0")
        elif q.result == "even":
            add("result = 0")
        elif q.result == "unknown":
            add("result IS NULL")
        if q.action:
            add("action_types LIKE ?", f"%,{q.action},%")
        if q.opponent:
            add("opponents LIKE ?", f"%{q.opponent}%")
        if q.date_from:
            add("played_at >= ?", q.date_from)
        if q.date_to:
            add("played_at <= ?", q.date_to + "T23:59:59" if len(q.date_to) == 10 else q.date_to)
        if q.source:
            add("source = ?", q.source)
        if q.origin:
            add("origin = ?", q.origin)
        if q.session_tag:
            add("session_tag = ?", q.session_tag)
        if q.ids is not None:
            if not q.ids:
                return []
            add(f"id IN ({','.join('?' * len(q.ids))})", *q.ids)
        classes: set[str] | None = None
        if q.hand and q.hand.strip():
            try:
                classes = {hc for hc, _w in Range.parse(q.hand).items()}
            except (RangeError, ValueError):
                classes = set()
        sql += " ORDER BY played_at DESC, id DESC"
        out = []
        for r in self.db.execute(sql, tuple(params)):
            if classes is not None and r["hero_class"] not in classes:
                continue
            out.append(self._row(r))
            if q.limit and len(out) >= q.limit:
                break
        return out

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM hand_records").fetchone()[0]

    def session_tags(self) -> list[str]:
        return [r[0] for r in self.db.execute(
            "SELECT DISTINCT session_tag FROM hand_records WHERE session_tag != '' ORDER BY session_tag DESC")]

    def opponents(self) -> list[str]:
        names: set[str] = set()
        for r in self.db.execute("SELECT opponents FROM hand_records"):
            names.update(n for n in r[0].split(",") if n)
        return sorted(names)
