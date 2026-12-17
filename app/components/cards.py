"""Card widgets: a clickable card slot and the 52-card picker."""

from __future__ import annotations

from typing import Callable, Iterable

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from app.theme import ThemeManager
from core.cards import RANKS, SUIT_SYMBOLS, SUITS, card_str

UsedFn = Callable[[], Iterable[int]]


def _suit_color(card: int) -> str:
    p = ThemeManager.current()
    return p.card_red if SUITS[card & 3] in "dh" else p.card_black


class CardSlot(QWidget):
    """A card placeholder: click to pick, right-click (or picker) to clear."""

    card_changed = Signal(object)  # int | None

    def __init__(self, used: UsedFn | None = None, size: QSize = QSize(40, 56), caption: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._card: int | None = None
        self._used = used or (lambda: ())
        self.caption = caption
        self.setFixedSize(size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Clic: scegli carta · Clic destro: svuota")
        self.highlight: str | None = None

    @property
    def card(self) -> int | None:
        return self._card

    def set_card(self, card: int | None, emit: bool = True) -> None:
        if card == self._card:
            return
        self._card = card
        self.update()
        if emit:
            self.card_changed.emit(card)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self.set_card(None)
            return
        if event.button() == Qt.MouseButton.LeftButton:
            used = set(self._used()) - ({self._card} if self._card is not None else set())
            dlg = CardPicker(used, self._card, self.window())
            dlg.move(self._popup_pos(dlg))
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self.set_card(dlg.selected)

    def _popup_pos(self, dlg: QDialog) -> QPoint:
        win = self.window()
        geo = win.frameGeometry()
        dlg.adjustSize()
        x = geo.x() + max(0, (geo.width() - dlg.width()) // 2)
        y = self.mapToGlobal(QPoint(0, self.height() + 4)).y()
        if y + dlg.height() > geo.bottom():
            y = max(geo.y(), self.mapToGlobal(QPoint(0, 0)).y() - dlg.height() - 4)
        return QPoint(x, y)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = ThemeManager.current()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        radius = min(r.width(), r.height()) * 0.14
        if self._card is None:
            pen = QPen(QColor(p.text2))
            pen.setStyle(Qt.PenStyle.DashLine)
            pen.setWidthF(1.2)
            qp.setPen(pen)
            qp.setBrush(Qt.BrushStyle.NoBrush)
            qp.drawRoundedRect(r, radius, radius)
            f = QFont(self.font())
            f.setPointSizeF(max(7.0, r.height() * 0.13))
            qp.setFont(f)
            qp.drawText(r, Qt.AlignmentFlag.AlignCenter, self.caption or "+")
        else:
            border = QColor(self.highlight) if self.highlight else QColor(p.border)
            qp.setPen(QPen(border, 2.0 if self.highlight else 1.0))
            qp.setBrush(QColor(p.card_face))
            qp.drawRoundedRect(r, radius, radius)
            color = QColor(_suit_color(self._card))
            qp.setPen(color)
            rank = RANKS[self._card >> 2]
            rank = "10" if rank == "T" else rank
            f = QFont(self.font())
            f.setBold(True)
            f.setPointSizeF(r.height() * 0.26)
            qp.setFont(f)
            top = QRectF(r.x(), r.y() + r.height() * 0.06, r.width(), r.height() * 0.48)
            qp.drawText(top, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, rank)
            f.setBold(False)
            f.setPointSizeF(r.height() * 0.30)
            qp.setFont(f)
            bottom = QRectF(r.x(), r.y() + r.height() * 0.50, r.width(), r.height() * 0.46)
            qp.drawText(bottom, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                        SUIT_SYMBOLS[SUITS[self._card & 3]])
        qp.end()


class CardPicker(QDialog):
    """Popup grid of the 52 cards; cards already in use are disabled."""

    def __init__(self, used: set[int], current: int | None, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.selected: int | None = current
        p = ThemeManager.current()
        self.setObjectName("Picker")
        self.setStyleSheet(
            f"QDialog#Picker {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 10px; }}"
            f"QPushButton[kind='pick'] {{ background: {p.card_face}; border: 1px solid {p.border};"
            f" border-radius: 5px; padding: 0px; font-weight: 600; font-size: 9pt; }}"
            f"QPushButton[kind='pick']:hover {{ border: 2px solid {p.accent}; }}"
            f"QPushButton[kind='pick']:disabled {{ background: {p.surface2}; color: {p.text2}; border: none; }}"
            f"QPushButton[kind='pick'][current='true'] {{ border: 2px solid {p.accent}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        grid = QGridLayout()
        grid.setSpacing(3)
        for si, suit in enumerate(reversed(SUITS)):  # s, h, d, c
            for ri, rank in enumerate(reversed(RANKS)):  # A .. 2
                card = RANKS.index(rank) * 4 + SUITS.index(suit)
                b = QPushButton(f"{rank if rank != 'T' else '10'}\n{SUIT_SYMBOLS[suit]}")
                b.setProperty("kind", "pick")
                b.setFixedSize(24, 34)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setToolTip(card_str(card))
                if card in used:
                    b.setEnabled(False)
                else:
                    b.setStyleSheet(f"color: {_suit_color(card)};")
                if card == current:
                    b.setProperty("current", "true")
                b.clicked.connect(lambda _=False, c=card: self._pick(c))
                grid.addWidget(b, si, ri)
        lay.addLayout(grid)
        bottom = QHBoxLayout()
        hint = QLabel("Le carte già usate sono disattivate")
        hint.setProperty("role", "muted")
        bottom.addWidget(hint)
        bottom.addStretch(1)
        clear = QPushButton("Svuota")
        clear.setCursor(Qt.CursorShape.PointingHandCursor)
        clear.clicked.connect(lambda: self._pick(None))
        bottom.addWidget(clear)
        lay.addLayout(bottom)

    def _pick(self, card: int | None) -> None:
        self.selected = card
        self.accept()


class CardRow(QWidget):
    """A horizontal group of :class:`CardSlot` widgets."""

    changed = Signal()

    def __init__(self, count: int, used: UsedFn, size: QSize = QSize(40, 56),
                 captions: list[str] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.slots: list[CardSlot] = []
        for i in range(count):
            s = CardSlot(used, size, captions[i] if captions else "")
            s.card_changed.connect(lambda _c: self.changed.emit())
            lay.addWidget(s)
            self.slots.append(s)
        lay.addStretch(1)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def cards(self) -> list[int | None]:
        return [s.card for s in self.slots]

    def set_cards(self, cards: list[int | None], emit: bool = False) -> None:
        for s, c in zip(self.slots, list(cards) + [None] * len(self.slots)):
            s.set_card(c, emit=emit)
        if emit:
            self.changed.emit()
