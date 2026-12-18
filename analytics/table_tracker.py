"""Live table tracking: table session → hands → streets.

Every scan (or manual edit) gives the hero's cards and the board.  The
tracker decides what happened:

* new hole cards            → the previous hand is closed, a **new hand** starts;
* same hole, board extended → **next street** of the same hand;
* same hole and board       → nothing new;
* anything else             → a **correction** of the current street.

Each hand is stored in the hand history (``hands`` table) as soon as it
starts and updated at every street, with the street-by-street advice log in
its notes.  A *table* is a :class:`~database.models.Session`; starting a new
table closes the previous one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from analytics.hand_history import HandHistory
from analytics.session import SessionRepository
from core.cards import cards_str
from database.models import HandRecord, Session

STREET_OF = {0: "Preflop", 3: "Flop", 4: "Turn", 5: "River"}


@dataclass
class StreetLog:
    street: str
    board: list[int]
    equity: float | None = None
    action: str = ""
    detail: str = ""

    def line(self) -> str:
        b = f" {cards_str(self.board, '')}" if self.board else ""
        eq = f" eq {self.equity * 100:.0f}%" if self.equity is not None else ""
        act = f" → {self.action}" if self.action else ""
        return f"{self.street}{b}:{eq}{act}"


@dataclass
class TrackedHand:
    number: int
    hole: list[int]
    board: list[int] = field(default_factory=list)
    streets: list[StreetLog] = field(default_factory=list)
    record_id: int | None = None
    result: float | None = None

    @property
    def street(self) -> str:
        return STREET_OF.get(len(self.board), "Preflop")

    def notes(self) -> str:
        return " | ".join(s.line() for s in self.streets)


class TableTracker:
    def __init__(self, sessions: SessionRepository, hands: HandHistory) -> None:
        self.sessions = sessions
        self.hands = hands
        self.table: Session | None = None
        self.hand: TrackedHand | None = None
        self.hand_count = 0
        self.history: list[TrackedHand] = []

    # ------------------------------------------------------------ tables
    def new_table(self, name: str | None = None, big_blind: float = 1.0, source: str = "real") -> Session:
        self.close_table()
        existing = len(self.sessions.list())
        name = name or f"Tavolo {existing + 1} · {datetime.now():%d/%m %H:%M}"
        self.table = self.sessions.create(Session(name, big_blind=big_blind, source=source))
        self.hand = None
        self.hand_count = 0
        self.history = []
        return self.table

    def resume(self, session_id: int) -> bool:
        s = self.sessions.get(session_id)
        if s is None or s.ended_at:
            return False
        self.table = s
        from analytics.hand_history import HandFilter

        self.hand_count = len(self.hands.query(HandFilter(session_id=s.id)))
        self.hand = None
        self.history = []
        return True

    def close_table(self) -> None:
        if self.table is not None and self.table.id is not None:
            self.sessions.end(self.table.id)
        self.table = None
        self.hand = None

    def ensure_table(self, big_blind: float = 1.0) -> Session:
        return self.table or self.new_table(big_blind=big_blind)

    def set_big_blind(self, bb: float) -> None:
        if self.table is not None and bb > 0 and bb != self.table.big_blind:
            self.table.big_blind = bb
            self.sessions.update(self.table)

    # ------------------------------------------------------------ hands
    def update_cards(self, hole: list[int], board: list[int]) -> str:
        """Feed the cards currently visible; returns the event name."""
        if len(hole) != 2 or len(board) not in STREET_OF:
            return "incomplete"
        self.ensure_table()
        h = self.hand
        if h is None or set(h.hole) != set(hole):
            self._start_hand(hole, board)
            return "new_hand"
        if board == h.board:
            return "same"
        if len(board) > len(h.board) and board[:len(h.board)] == h.board:
            h.board = list(board)
            h.streets.append(StreetLog(h.street, list(board)))
            self._save()
            return "street"
        h.board = list(board)
        # correction: rewrite the log from the corrected street on
        h.streets = [s for s in h.streets if len(s.board) < len(board)] + [StreetLog(h.street, list(board))]
        self._save()
        return "edit"

    def new_hand(self) -> None:
        """Close the current hand explicitly (the next cards start a new one)."""
        self.hand = None

    def _start_hand(self, hole: list[int], board: list[int]) -> None:
        self.hand_count += 1
        h = TrackedHand(self.hand_count, list(hole), list(board))
        # streets already dealt when the first scan happens are logged too
        for n in (0, 3, 4, 5):
            if n <= len(board):
                h.streets.append(StreetLog(STREET_OF[n], list(board[:n])))
        self.hand = h
        self.history.insert(0, h)
        del self.history[30:]
        self._save()

    def record_advice(self, equity: float | None, action: str, detail: str = "") -> None:
        if self.hand is None or not self.hand.streets:
            return
        s = self.hand.streets[-1]
        s.equity, s.action, s.detail = equity, action, detail
        self._save()

    def set_result(self, result: float | None) -> None:
        if self.hand is not None:
            self.hand.result = result
            self._save()

    def _save(self) -> None:
        h = self.hand
        if h is None or self.table is None:
            return
        rec = HandRecord(hole=list(h.hole), board=list(h.board), big_blind=self.table.big_blind,
                         result=h.result, source=self.table.source, session_id=self.table.id,
                         notes=h.notes())
        try:
            if h.record_id is None:
                h.record_id = self.hands.add(rec).id
            else:
                rec.id = h.record_id
                existing = self.hands.get(h.record_id)
                if existing is not None:
                    rec.played_at = existing.played_at
                self.hands.update(rec)
        except ValueError:
            pass  # invalid partial data is simply not persisted
