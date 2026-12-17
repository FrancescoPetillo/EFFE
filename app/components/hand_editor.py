"""Hero hand + board editor bound to the shared :class:`HandState`."""

from __future__ import annotations

from typing import Callable, Iterable

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QLineEdit, QVBoxLayout, QWidget

from app.components.cards import CardRow
from app.components.common import button, label, row
from app.state import HandState
from core.cards import CardError, cards_str, parse_cards


class HandEditor(QWidget):
    def __init__(self, state: HandState, extra_used: Callable[[], Iterable[int]] | None = None,
                 quick_entry: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.extra_used = extra_used or (lambda: ())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        used = lambda: set(self.state.used()) | set(self.extra_used())  # noqa: E731
        self.hole = CardRow(2, used, QSize(44, 62), ["", ""])
        self.board = CardRow(5, used, QSize(44, 62), ["F", "F", "F", "T", "R"])
        lay.addLayout(row(label("MANO", "section"), None))
        lay.addWidget(self.hole)
        lay.addLayout(row(label("BOARD", "section"), None))
        lay.addWidget(self.board)

        self.error = label("", "danger", wrap=True)
        self.error.hide()
        if quick_entry:
            self.entry = QLineEdit()
            self.entry.setPlaceholderText("Inserimento rapido: es. AsKd Qh7c2d")
            self.entry.returnPressed.connect(self._apply_entry)
            lay.addLayout(row(self.entry, button("Applica", slot=self._apply_entry),
                              button("Pulisci", slot=self.state.clear)))
        lay.addWidget(self.error)

        for i, s in enumerate(self.hole.slots):
            s.card_changed.connect(lambda c, i=i: self.state.set_hole(i, c))
        for i, s in enumerate(self.board.slots):
            s.card_changed.connect(lambda c, i=i: self.state.set_board(i, c))
        self.state.changed.connect(self.sync)
        self.sync()

    def sync(self) -> None:
        self.hole.set_cards(self.state.hole)
        self.board.set_cards(self.state.board)

    def _apply_entry(self) -> None:
        text = self.entry.text().strip()
        try:
            cards = parse_cards(text) if text else []
            if len(cards) not in (0, 2, 5, 6, 7):
                raise CardError("Inserire 2 carte (mano) + 3, 4 o 5 carte (board)")
            extra = set(self.extra_used()) & set(cards)
            if extra:
                raise CardError("Carte già usate altrove: " + cards_str(extra))
        except (CardError, ValueError) as exc:
            self.show_error(str(exc))
            return
        self.show_error("")
        self.state.set_all(cards[:2] or [None, None], cards[2:])
        self.entry.clear()

    def show_error(self, text: str) -> None:
        self.error.setText(text)
        self.error.setVisible(bool(text))
