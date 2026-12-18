"""Step-by-step replay of a recorded hand (no Qt)."""

from __future__ import annotations

from table.actions import Action, Street
from table.engine import HandEngine
from table.record import HandRecord


class Replayer:
    """Cursor over the voluntary actions of a hand: ``pos`` actions have been applied."""

    def __init__(self, record: HandRecord) -> None:
        self.record = record
        full = record.engine()
        self.actions: list[Action] = [a for a in full.actions if not a.type.is_post]
        self.posts: list[Action] = [a for a in full.actions if a.type.is_post]
        self.n = len(record.inputs)
        self.pos = 0

    # ------------------------------------------------------------ cursor
    def goto(self, pos: int) -> int:
        self.pos = max(0, min(self.n, pos))
        return self.pos

    def forward(self) -> bool:
        return self.step(1)

    def back(self) -> bool:
        return self.step(-1)

    def step(self, delta: int) -> bool:
        before = self.pos
        self.goto(self.pos + delta)
        return self.pos != before

    def street_starts(self) -> dict[Street, int]:
        """Cursor position at which each street begins (before its first action)."""
        out: dict[Street, int] = {}
        for i, a in enumerate(self.actions):
            out.setdefault(a.street, i)
        return out

    def next_street(self) -> bool:
        cur = self.street
        for st, i in sorted(self.street_starts().items()):
            if st > cur and i >= self.pos:
                self.pos = i
                return True
        if self.pos != self.n:
            self.pos = self.n
            return True
        return False

    def prev_street(self) -> bool:
        starts = [i for _st, i in sorted(self.street_starts().items()) if i < self.pos]
        if not starts:
            return False
        self.pos = starts[-1]
        return True

    # ------------------------------------------------------------ state
    def engine(self) -> HandEngine:
        return self.record.engine(self.pos)

    @property
    def street(self) -> Street:
        """Street of the next action to show (or of the last one at the end)."""
        if self.pos < len(self.actions):
            return self.actions[self.pos].street
        if self.actions:
            eng = self.engine()
            return Street(min(int(eng.street), int(Street.RIVER))) if not eng.complete else self.actions[-1].street
        return Street.PREFLOP

    def visible_board(self) -> list[int]:
        """Board cards revealed at the cursor (all dealt cards once the hand is over)."""
        eng = self.engine()
        if self.pos >= self.n and eng.complete:
            return list(self.record.board)
        st = self.street if self.pos < len(self.actions) else Street(min(int(eng.street), 3))
        return list(self.record.board[: st.board_cards])

    @property
    def last_action(self) -> Action | None:
        return self.actions[self.pos - 1] if self.pos > 0 else None

    @property
    def at_end(self) -> bool:
        return self.pos >= self.n
