"""Application-wide state shared between pages."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Signal

from analytics.hand_history import HandHistory
from analytics.session import SessionRepository
from database.db import Database, user_data_dir


class HandState(QObject):
    """The hand being studied: hero hole cards and board (``None`` = empty)."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.hole: list[int | None] = [None, None]
        self.board: list[int | None] = [None] * 5

    def set_hole(self, idx: int, card: int | None) -> None:
        self.hole[idx] = card
        self.changed.emit()

    def set_board(self, idx: int, card: int | None) -> None:
        self.board[idx] = card
        self.changed.emit()

    def set_all(self, hole: list[int | None], board: list[int | None]) -> None:
        self.hole = (list(hole) + [None, None])[:2]
        self.board = (list(board) + [None] * 5)[:5]
        self.changed.emit()

    def clear(self) -> None:
        self.set_all([None, None], [None] * 5)

    def hole_cards(self) -> list[int]:
        return [c for c in self.hole if c is not None]

    def board_cards(self) -> list[int]:
        """Board cards in order, stopping at the first gap."""
        out = []
        for c in self.board:
            if c is None:
                break
            out.append(c)
        return out

    def board_has_gaps(self) -> bool:
        filled = [c is not None for c in self.board]
        return any(filled[i + 1] and not filled[i] for i in range(4))

    def used(self) -> set[int]:
        return {c for c in self.hole + self.board if c is not None}


class AppContext(QObject):
    """Settings, database and shared state, created once by ``main``."""

    theme_changed = Signal(str)
    send_range_to_equity = Signal(str)
    equity_computed = Signal(float)

    def __init__(self, db_path: str | None = None, settings: QSettings | None = None) -> None:
        super().__init__()
        self.settings = settings or QSettings("EFFE", "EFFE")
        self.data_dir: Path = user_data_dir()
        self.db = Database(db_path)
        self.sessions = SessionRepository(self.db)
        self.hands = HandHistory(self.db)
        self.hand = HandState()
        self.last_equity: float | None = None

    # typed settings helpers
    def get(self, key: str, default):
        v = self.settings.value(key, default)
        if isinstance(default, bool):
            return v in (True, "true", "1", 1)
        if isinstance(default, int):
            try:
                return int(v)
            except (TypeError, ValueError):
                return default
        return v

    def set(self, key: str, value) -> None:
        self.settings.setValue(key, value)
