"""Shared Studio widgets: panels, stats, badges, cards, range matrix, charts, poker table, review card."""

from __future__ import annotations

import math
import time
from typing import Callable, Sequence

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QProgressBar, QPushButton, QScrollArea, QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.workers import TaskRunner
from core.cards import RANKS, card_str, parse_cards
from core.ranges import Range, class_size, hand_class_at

from . import icons, theme as T

SUITS = "♣♦♥♠"
SUIT_COLORS = ("#2fa84f", "#2f7fe0", "#e0453a", "#1c1c1e")      # four-colour deck: c d h s


# --------------------------------------------------------------------------- basics
def restyle(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)


def lbl(text: str = "", role: str | None = None, tone: str | None = None, wrap: bool = False,
        selectable: bool = False) -> QLabel:
    lab = QLabel(text)
    if role:
        lab.setProperty("role", role)
    if tone:
        lab.setProperty("tone", tone)
    lab.setWordWrap(wrap)
    if selectable:
        lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lab


def set_tone(lab: QLabel, tone: str | None) -> None:
    lab.setProperty("tone", tone or "")
    restyle(lab)


def btn(text: str, slot: Callable | None = None, kind: str | None = None, tip: str = "",
        icon_name: str | None = None) -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if slot:
        b.clicked.connect(lambda _=False: slot())
    if tip:
        b.setToolTip(tip)
    if icon_name:
        b.setIcon(icons.icon(icon_name, "#ffffff" if kind == "primary" else T.TEXT, 16))
    return b


def _fill(layout, items) -> None:
    for it in items:
        if it is None:
            layout.addStretch(1)
        elif isinstance(it, int):
            layout.addSpacing(it)
        elif isinstance(it, QWidget):
            layout.addWidget(it)
        elif isinstance(it, tuple):
            w, stretch = it
            if isinstance(w, QWidget):
                layout.addWidget(w, stretch)
            else:
                layout.addLayout(w, stretch)
        else:
            layout.addLayout(it)


def hbox(*items, spacing: int = 8, margins: int | tuple = 0) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(spacing)
    h.setContentsMargins(*((margins,) * 4 if isinstance(margins, int) else margins))
    _fill(h, items)
    return h


def vbox(*items, spacing: int = 8, margins: int | tuple = 0) -> QVBoxLayout:
    v = QVBoxLayout()
    v.setSpacing(spacing)
    v.setContentsMargins(*((margins,) * 4 if isinstance(margins, int) else margins))
    _fill(v, items)
    return v


def line() -> QFrame:
    f = QFrame()
    f.setObjectName("Line")
    return f


def field(caption: str, widget: QWidget) -> QVBoxLayout:
    """Small caption above an input."""
    return vbox(lbl(caption, "tiny"), widget, spacing=3)


def pct(x: float | None, digits: int = 0) -> str:
    return "—" if x is None else f"{x * 100:.{digits}f}%"


def num(x: float | None, digits: int = 2, suffix: str = "") -> str:
    if x is None:
        return "—"
    return f"{x:.{digits}f}".rstrip("0").rstrip(".") + suffix if digits else f"{x:.0f}{suffix}"


def bb(x: float | None, big_blind: float = 1.0, signed: bool = False) -> str:
    if x is None:
        return "—"
    v = x / big_blind
    s = f"{v:+.2f}" if signed else f"{v:.2f}"
    return s.rstrip("0").rstrip(".") + " BB" if "." in s else s + " BB"


def scroll(widget: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    sa.setFrameShape(QFrame.Shape.NoFrame)
    widget.setObjectName("PageBody")
    sa.setWidget(widget)
    return sa


def clear_layout(layout) -> None:
    while layout.count():
        it = layout.takeAt(0)
        w = it.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif it.layout() is not None:
            clear_layout(it.layout())


class Panel(QFrame):
    """Card surface with an optional title row; add content to ``body``."""

    def __init__(self, title: str = "", subtitle: str = "", spacing: int = 8, padding: int = 14) -> None:
        super().__init__()
        self.setObjectName("Panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(padding, padding - 2, padding, padding)
        outer.setSpacing(spacing)
        self.header = QHBoxLayout()
        self.header.setSpacing(8)
        self.title = lbl(title.upper(), "h3")
        self.header.addWidget(self.title)
        self.header.addStretch(1)
        if title:
            outer.addLayout(self.header)
        if subtitle:
            outer.addWidget(lbl(subtitle, "muted", wrap=True))
        self.body = outer

    def add(self, item, stretch: int = 0) -> None:
        if isinstance(item, QWidget):
            self.body.addWidget(item, stretch)
        else:
            self.body.addLayout(item, stretch)

    def add_header(self, w: QWidget) -> None:
        self.header.addWidget(w)


class Stat(QFrame):
    """Caption, value and an optional hint line."""

    def __init__(self, caption: str, value: str = "—", hint: str = "") -> None:
        super().__init__()
        self.setObjectName("Tile")
        self.cap = lbl(caption, "tiny")
        self.val = lbl(value, "value")
        self.hint = lbl(hint, "tiny", wrap=True)
        self.hint.setVisible(bool(hint))
        lay = vbox(self.cap, self.val, self.hint, spacing=1, margins=(10, 7, 10, 8))
        self.setLayout(lay)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.setMinimumWidth(96)

    def set(self, value: str, tone: str | None = None, hint: str | None = None) -> None:
        self.val.setText(value)
        set_tone(self.val, tone)
        if hint is not None:
            self.hint.setText(hint)
            self.hint.setVisible(bool(hint))


class Badge(QLabel):
    """Small coloured pill."""

    def __init__(self, text: str = "", tone: str = "neutral") -> None:
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.set(text, tone)

    def set(self, text: str, tone: str = "neutral") -> None:
        c = T.TONES.get(tone, tone)
        q = QColor(c)
        self.setText(text)
        self.setStyleSheet(f"QLabel {{ color: {c}; background: rgba({q.red()},{q.green()},{q.blue()},0.14); "
                           f"border: 1px solid rgba({q.red()},{q.green()},{q.blue()},0.35); border-radius: 8px; "
                           f"padding: 2px 8px; font-size: 8.5pt; font-weight: 700; }}")
        self.setVisible(bool(text))


def table(headers: Sequence[str], stretch: int = -1, min_rows_height: int | None = None) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(list(headers))
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(27)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setAlternatingRowColors(True)
    t.setShowGrid(False)
    t.setWordWrap(False)
    h = t.horizontalHeader()
    h.setHighlightSections(False)
    h.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    if headers:
        h.setSectionResizeMode(stretch if stretch >= 0 else len(headers) - 1, QHeaderView.ResizeMode.Stretch)
    if min_rows_height:
        t.setMinimumHeight(min_rows_height)
    return t


def fill_table(t: QTableWidget, rows: Sequence[Sequence], right: Sequence[int] = (), tones: dict | None = None,
               data: Sequence | None = None) -> None:
    """Replace the rows.  ``tones`` maps ``(row, col)`` to a tone; ``data`` attaches a value to each row."""
    t.setRowCount(0)
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            it = QTableWidgetItem("" if value is None else str(value))
            if c in right:
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            tone = (tones or {}).get((r, c))
            if tone:
                it.setForeground(T.color(tone))
            if data is not None and c == 0:
                it.setData(Qt.ItemDataRole.UserRole, data[r])
            it.setToolTip(it.text() if len(it.text()) > 28 else "")
            t.setItem(r, c, it)


def fit_table(t: QTableWidget, max_rows: int = 12) -> None:
    """Fix the table height to its content (up to ``max_rows`` rows)."""
    rows = max(1, min(t.rowCount(), max_rows))
    row_h = t.rowHeight(0) if t.rowCount() else t.verticalHeader().defaultSectionSize()
    t.setFixedHeight(max(t.horizontalHeader().height(), t.horizontalHeader().sizeHint().height()) + row_h * rows + 8)


def row_data(t: QTableWidget, row: int | None = None):
    row = t.currentRow() if row is None else row
    it = t.item(row, 0) if row >= 0 else None
    return it.data(Qt.ItemDataRole.UserRole) if it is not None else None


# --------------------------------------------------------------------------- playing cards
def paint_card(qp: QPainter, r: QRectF, card: int | None, hidden: bool = False, dim: bool = False) -> None:
    qp.save()
    qp.setRenderHint(QPainter.RenderHint.Antialiasing)
    rad = max(3.0, r.width() * 0.12)
    if card is None and not hidden:
        qp.setPen(QPen(QColor(T.BORDER2), 1, Qt.PenStyle.DashLine))
        qp.setBrush(QColor(255, 255, 255, 8))
        qp.drawRoundedRect(r, rad, rad)
        qp.restore()
        return
    if hidden:
        qp.setPen(QPen(QColor("#4a4a55"), 1))
        qp.setBrush(QColor("#2b3a67"))
        qp.drawRoundedRect(r, rad, rad)
        qp.setPen(QPen(QColor(255, 255, 255, 40), 1))
        inner = r.adjusted(3, 3, -3, -3)
        qp.setBrush(Qt.BrushStyle.NoBrush)
        qp.drawRoundedRect(inner, rad * 0.6, rad * 0.6)
        qp.restore()
        return
    qp.setPen(QPen(QColor(0, 0, 0, 60), 1))
    qp.setBrush(QColor("#f7f7f5") if not dim else QColor("#9d9d9d"))
    qp.drawRoundedRect(r, rad, rad)
    col = QColor(SUIT_COLORS[card & 3])
    qp.setPen(col)
    f = T.font(max(7.0, r.height() * 0.30), 800)
    qp.setFont(f)
    qp.drawText(QRectF(r.x(), r.y() + r.height() * 0.04, r.width(), r.height() * 0.5),
                Qt.AlignmentFlag.AlignCenter, RANKS[card >> 2])
    f2 = T.font(max(7.0, r.height() * 0.28), 500)
    qp.setFont(f2)
    qp.drawText(QRectF(r.x(), r.y() + r.height() * 0.46, r.width(), r.height() * 0.5),
                Qt.AlignmentFlag.AlignCenter, SUITS[card & 3])
    qp.restore()


class CardsView(QWidget):
    """A row of cards (``None`` = empty slot)."""

    def __init__(self, n: int = 2, card_w: int = 34) -> None:
        super().__init__()
        self.n, self.card_w = n, card_w
        self.cards: list[int | None] = [None] * n
        self.hidden = False
        self.setFixedSize(n * (card_w + 4) + 2, int(card_w * 1.4) + 2)

    def set_cards(self, cards: Sequence[int | None], hidden: bool = False) -> None:
        self.cards = (list(cards) + [None] * self.n)[: self.n]
        self.hidden = hidden
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        h = self.card_w * 1.4
        for i, c in enumerate(self.cards):
            paint_card(qp, QRectF(1 + i * (self.card_w + 4), 1, self.card_w, h), c, self.hidden and c is not None)
        qp.end()


class CardPickerDialog(QDialog):
    """Pick up to ``n`` cards from the deck (cards in ``blocked`` are disabled)."""

    def __init__(self, n: int, current: Sequence[int], blocked: set[int], title: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.n = n
        self.picked: list[int] = [c for c in current if c is not None]
        self.buttons: dict[int, QPushButton] = {}
        grid = QGridLayout()
        grid.setSpacing(4)
        for s_i, suit in enumerate((3, 2, 1, 0)):
            for r_i, rank in enumerate(range(12, -1, -1)):
                card = rank * 4 + suit
                b = QPushButton(RANKS[rank] + SUITS[suit])
                b.setCheckable(True)
                b.setFixedSize(40, 34)
                b.setEnabled(card not in blocked or card in self.picked)
                b.setChecked(card in self.picked)
                b.clicked.connect(lambda _=False, c=card: self._toggle(c))
                b.setStyleSheet(f"QPushButton {{ color: {SUIT_COLORS[suit] if suit != 3 else '#e8e8ea'}; "
                                f"font-weight: 800; padding: 0; }} QPushButton:checked {{ background: {T.ACCENT}; "
                                f"color: white; border: 1px solid {T.ACCENT}; }}")
                self.buttons[card] = b
                grid.addWidget(b, s_i, r_i)
        self.info = lbl("", "muted")
        lay = vbox(lbl(f"Seleziona fino a {n} carte", "h2"), grid, self.info,
                   hbox(btn("Svuota", self._clear, "ghost"), None, btn("Annulla", self.reject, "ghost"),
                        btn("Conferma", self.accept, "primary")), spacing=12, margins=16)
        self.setLayout(lay)
        self._refresh()

    def _toggle(self, card: int) -> None:
        if card in self.picked:
            self.picked.remove(card)
        elif len(self.picked) < self.n:
            self.picked.append(card)
        self._refresh()

    def _clear(self) -> None:
        self.picked = []
        self._refresh()

    def _refresh(self) -> None:
        for c, b in self.buttons.items():
            b.setChecked(c in self.picked)
        self.info.setText("Selezionate: " + (" ".join(card_str(c) for c in self.picked) or "nessuna"))


class CardField(QWidget):
    """Clickable card slots opening the picker; ``changed`` fires after a selection."""

    changed = Signal()

    def __init__(self, n: int, title: str, blocked: Callable[[], set[int]] | None = None, card_w: int = 34) -> None:
        super().__init__()
        self.n, self.title, self.blocked = n, title, blocked or (lambda: set())
        self.view = CardsView(n, card_w)
        self.view.setCursor(Qt.CursorShape.PointingHandCursor)
        self.view.mousePressEvent = lambda _e: self.pick()
        self.view.setToolTip("Clic per scegliere le carte")
        self.setLayout(hbox(self.view, None))

    def cards(self) -> list[int]:
        return [c for c in self.view.cards if c is not None]

    def set_cards(self, cards: Sequence[int], emit: bool = False) -> None:
        self.view.set_cards(list(cards))
        if emit:
            self.changed.emit()

    def set_text(self, text: str) -> None:
        self.set_cards(parse_cards(text) if text.strip() else [])

    def text(self) -> str:
        return " ".join(card_str(c) for c in self.cards())

    def pick(self) -> None:
        mine = set(self.cards())
        dlg = CardPickerDialog(self.n, self.cards(), self.blocked() - mine, self.title, self.window())
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.set_cards(dlg.picked, emit=True)


# --------------------------------------------------------------------------- 13×13 range matrix
class RangeMatrix(QWidget):
    """Starting-hand matrix.

    Modes: ``range`` (paint weights with the mouse when ``editable``), ``compare`` (A only / B only / both),
    ``strategy`` (stacked action colours per class) and ``heat`` (one value per class).
    """

    changed = Signal()
    hovered = Signal(str)

    def __init__(self, editable: bool = True) -> None:
        super().__init__()
        self.editable = editable
        self.range = Range()
        self.compare: Range | None = None
        self.strategy: dict[str, list[float]] | None = None
        self.strategy_colors: list[str] = []
        self.heat: dict[str, float] | None = None
        self.heat_range = (0.0, 1.0)
        self.paint_weight = 1.0
        self._erase = False
        self._last = None
        self.setMouseTracking(True)
        self.setMinimumSize(260, 260)
        sp = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        return w

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(420, 420)

    # ---- data
    def set_range(self, r: Range) -> None:
        self.range, self.strategy, self.heat = r, None, None
        self.update()

    def set_compare(self, r: Range | None) -> None:
        self.compare = r
        self.update()

    def set_strategy(self, per_class: dict[str, list[float]], colors: list[str]) -> None:
        self.strategy, self.strategy_colors, self.heat = per_class, colors, None
        self.update()

    def set_heat(self, values: dict[str, float], lo: float = 0.0, hi: float = 1.0) -> None:
        self.heat, self.heat_range, self.strategy = values, (lo, hi), None
        self.update()

    # ---- mouse
    def _geom(self) -> tuple[float, float, float]:
        side = min(self.width(), self.height())
        return side / 13, (self.width() - side) / 2, (self.height() - side) / 2

    def _cell_at(self, pos) -> tuple[int, int] | None:
        cell, ox, oy = self._geom()
        c, r = int((pos.x() - ox) // cell), int((pos.y() - oy) // cell)
        return (r, c) if 0 <= r < 13 and 0 <= c < 13 else None

    def _painting(self) -> bool:
        return self.editable and self.compare is None and self.strategy is None and self.heat is None

    def mousePressEvent(self, e) -> None:  # noqa: N802
        rc = self._cell_at(e.position())
        if rc is None or not self._painting():
            return
        hc = hand_class_at(*rc)
        self._erase = e.button() == Qt.MouseButton.RightButton or abs(self.range.weight(hc) - self.paint_weight) < 1e-9
        self._last = None
        self._apply(rc)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        rc = self._cell_at(e.position())
        if rc is not None:
            hc = hand_class_at(*rc)
            info = f"{hc} · {class_size(hc)} combo"
            if self.strategy is not None:
                fr = self.strategy.get(hc)
                info += " · fuori dal range" if fr is None else " · " + " / ".join(f"{f:.0%}" for f in fr)
            elif self.heat is not None:
                v = self.heat.get(hc)
                info += "" if v is None else f" · {v:.1%}"
            else:
                info += f" · peso {self.range.weight(hc):.0%}"
                if self.compare is not None:
                    info += f" · B {self.compare.weight(hc):.0%}"
            self.hovered.emit(info)
            if e.buttons() and self._painting():
                self._apply(rc)

    def mouseReleaseEvent(self, _e) -> None:  # noqa: N802
        self._last = None

    def _apply(self, rc) -> None:
        if rc == self._last:
            return
        self._last = rc
        self.range.set(hand_class_at(*rc), 0.0 if self._erase else self.paint_weight)
        self.update()
        self.changed.emit()

    # ---- paint
    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        cell, ox, oy = self._geom()
        qp.setFont(T.font(max(5.5, cell * 0.26), 600))
        base = {"pair": QColor("#2b2b31"), "suited": QColor("#232328"), "off": QColor("#1c1c20")}
        for r in range(13):
            for c in range(13):
                hc = hand_class_at(r, c)
                rect = QRectF(ox + c * cell + 0.7, oy + r * cell + 0.7, cell - 1.4, cell - 1.4)
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(base["pair" if r == c else "suited" if r < c else "off"])
                qp.drawRoundedRect(rect, 3, 3)
                text = QColor(T.TEXT3)
                if self.strategy is not None:
                    fr = self.strategy.get(hc)
                    if fr is not None:
                        x = rect.x()
                        clip = QPainterPath()
                        clip.addRoundedRect(rect, 3, 3)
                        qp.setClipPath(clip)
                        for f, col in zip(fr, self.strategy_colors):
                            w = rect.width() * f
                            if w > 0:
                                qp.fillRect(QRectF(x, rect.y(), w + 0.5, rect.height()), QColor(col))
                                x += w
                        qp.setClipping(False)
                        text = QColor("#ffffff")
                elif self.heat is not None:
                    v = self.heat.get(hc)
                    if v is not None:
                        lo, hi = self.heat_range
                        t = max(0.0, min(1.0, (v - lo) / (hi - lo) if hi > lo else 0.0))
                        col = QColor.fromHsvF(0.0 + 0.36 * t, 0.62, 0.72)
                        qp.setBrush(col)
                        qp.drawRoundedRect(rect, 3, 3)
                        text = QColor("#ffffff")
                elif self.compare is not None:
                    wa, wb = self.range.weight(hc), self.compare.weight(hc)
                    col = T.GREEN if wa and wb else T.ACCENT if wa else T.ORANGE if wb else None
                    if col:
                        q = QColor(col)
                        q.setAlphaF(0.35 + 0.65 * max(wa, wb))
                        qp.setBrush(q)
                        qp.drawRoundedRect(rect, 3, 3)
                        text = QColor("#ffffff")
                else:
                    w = self.range.weight(hc)
                    if w > 0:
                        fill = QRectF(rect.x(), rect.y() + rect.height() * (1 - w), rect.width(), rect.height() * w)
                        clip = QPainterPath()
                        clip.addRoundedRect(rect, 3, 3)
                        qp.setClipPath(clip)
                        qp.fillRect(fill, QColor(T.ACCENT))
                        qp.setClipping(False)
                        text = QColor("#ffffff")
                qp.setPen(text)
                qp.drawText(rect, Qt.AlignmentFlag.AlignCenter, hc)
        qp.end()


class Legend(QWidget):
    """Colour swatches with labels."""

    def __init__(self) -> None:
        super().__init__()
        self.lay = hbox(spacing=12)
        self.setLayout(self.lay)

    def set(self, items: Sequence[tuple[str, str]]) -> None:
        clear_layout(self.lay)
        for text, col in items:
            sw = QLabel()
            sw.setFixedSize(10, 10)
            sw.setStyleSheet(f"background: {col}; border-radius: 3px;")
            self.lay.addLayout(hbox(sw, lbl(text, "muted"), spacing=5))
        self.lay.addStretch(1)


# --------------------------------------------------------------------------- charts
class BarChart(QWidget):
    """Horizontal bars with labels and values."""

    def __init__(self, bar_h: int = 18) -> None:
        super().__init__()
        self.bar_h = bar_h
        self.rows: list[tuple[str, float, str, str]] = []      # label, value, text, colour
        self.max_value: float | None = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_rows(self, rows: Sequence[tuple], max_value: float | None = None) -> None:
        """``rows``: ``(label, value, text[, colour])``."""
        self.rows = [(r[0], float(r[1]), r[2], r[3] if len(r) > 3 else T.ACCENT) for r in rows]
        self.max_value = max_value
        self.setFixedHeight(max(1, len(self.rows)) * (self.bar_h + 8) + 2)
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = T.font(9, 500)
        qp.setFont(f)
        fm = QFontMetrics(f)
        if not self.rows:
            qp.setPen(QColor(T.TEXT3))
            qp.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Nessun dato")
            qp.end()
            return
        lw = min(self.width() * 0.42, max(fm.horizontalAdvance(r[0]) for r in self.rows) + 10)
        vw = max(fm.horizontalAdvance(r[2]) for r in self.rows) + 8
        top = self.max_value or max(max(abs(r[1]) for r in self.rows), 1e-9)
        y = 1.0
        for label, value, text, col in self.rows:
            qp.setPen(QColor(T.TEXT2))
            qp.drawText(QRectF(0, y, lw, self.bar_h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                        fm.elidedText(label, Qt.TextElideMode.ElideRight, int(lw - 4)))
            track = QRectF(lw, y + 3, max(10.0, self.width() - lw - vw), self.bar_h - 6)
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(QColor(T.SURFACE3))
            qp.drawRoundedRect(track, 4, 4)
            w = track.width() * min(1.0, abs(value) / top)
            if w > 0.5:
                qp.setBrush(QColor(col))
                qp.drawRoundedRect(QRectF(track.x(), track.y(), max(w, 4), track.height()), 4, 4)
            qp.setPen(QColor(T.TEXT))
            qp.drawText(QRectF(self.width() - vw, y, vw, self.bar_h),
                        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, text)
            y += self.bar_h + 8
        qp.end()


class StackBar(QWidget):
    """One horizontal bar split into coloured parts."""

    def __init__(self, height: int = 14) -> None:
        super().__init__()
        self.parts: list[tuple[float, str]] = []
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_parts(self, parts: Sequence[tuple[float, str]]) -> None:
        self.parts = list(parts)
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(r, r.height() / 2, r.height() / 2)
        qp.setClipPath(clip)
        qp.fillRect(r, QColor(T.SURFACE3))
        tot = sum(p[0] for p in self.parts)
        x = r.x()
        for v, col in self.parts:
            w = r.width() * v / tot if tot > 0 else 0
            qp.fillRect(QRectF(x, r.y(), w + 0.5, r.height()), QColor(col))
            x += w
        qp.end()


class LineChart(QWidget):
    """Simple line chart with a zero line, min/max labels and an optional 0–1 scale."""

    def __init__(self, height: int = 130, percent: bool = False, color: str = T.ACCENT) -> None:
        super().__init__()
        self.values: list[float] = []
        self.percent, self.color = percent, color
        self.caption = ""
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_values(self, values: Sequence[float], caption: str = "") -> None:
        self.values, self.caption = list(values), caption
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        qp.setFont(T.font(8, 500))
        area = QRectF(self.rect()).adjusted(40, 8, -8, -18)
        if len(self.values) < 2:
            qp.setPen(QColor(T.TEXT3))
            qp.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Servono almeno due punti")
            qp.end()
            return
        lo, hi = (0.0, 1.0) if self.percent else (min(self.values + [0.0]), max(self.values + [0.0]))
        if hi - lo < 1e-9:
            hi = lo + 1.0

        def pt(i: int, v: float) -> QPointF:
            return QPointF(area.x() + area.width() * i / (len(self.values) - 1),
                           area.bottom() - area.height() * (v - lo) / (hi - lo))

        qp.setPen(QPen(QColor(T.BORDER), 1))
        for frac in (0.0, 0.5, 1.0):
            y = area.bottom() - area.height() * frac
            qp.drawLine(QPointF(area.x(), y), QPointF(area.right(), y))
        if not self.percent and lo < 0 < hi:
            y0 = pt(0, 0.0).y()
            qp.setPen(QPen(QColor(T.TEXT3), 1, Qt.PenStyle.DashLine))
            qp.drawLine(QPointF(area.x(), y0), QPointF(area.right(), y0))
        qp.setPen(QColor(T.TEXT3))
        fmt = (lambda v: f"{v:.0%}") if self.percent else (lambda v: f"{v:.0f}")
        qp.drawText(QRectF(0, area.y() - 6, 36, 12), Qt.AlignmentFlag.AlignRight, fmt(hi))
        qp.drawText(QRectF(0, area.bottom() - 6, 36, 12), Qt.AlignmentFlag.AlignRight, fmt(lo))
        qp.drawText(QRectF(area.x(), area.bottom() + 3, area.width(), 14), Qt.AlignmentFlag.AlignCenter, self.caption)
        path = QPainterPath(pt(0, self.values[0]))
        for i, v in enumerate(self.values[1:], 1):
            path.lineTo(pt(i, v))
        fill = QPainterPath(path)
        fill.lineTo(QPointF(area.right(), area.bottom()))
        fill.lineTo(QPointF(area.x(), area.bottom()))
        c = QColor(self.color)
        c.setAlpha(36)
        qp.fillPath(fill, c)
        qp.setPen(QPen(QColor(self.color), 2))
        qp.drawPath(path)
        if len(self.values) <= 40:
            qp.setBrush(QColor(self.color))
            for i, v in enumerate(self.values):
                qp.drawEllipse(pt(i, v), 2.5, 2.5)
        qp.end()


class Ring(QWidget):
    """Progress ring with a centred text."""

    def __init__(self, size: int = 64, color: str = T.ACCENT) -> None:
        super().__init__()
        self.value, self.text, self.color = 0.0, "—", color
        self.setFixedSize(size, size)

    def set(self, value: float | None, text: str | None = None, color: str | None = None) -> None:
        self.value = 0.0 if value is None else max(0.0, min(1.0, value))
        self.text = "—" if value is None and text is None else (text if text is not None else f"{self.value:.0%}")
        if color:
            self.color = color
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(5, 5, -5, -5)
        qp.setPen(QPen(QColor(T.SURFACE3), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        qp.drawEllipse(r)
        if self.value > 0:
            qp.setPen(QPen(QColor(self.color), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            qp.drawArc(r, 90 * 16, int(-360 * 16 * self.value))
        qp.setPen(QColor(T.TEXT))
        qp.setFont(T.font(max(8.0, self.width() * 0.17), 700))
        qp.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text)
        qp.end()


# --------------------------------------------------------------------------- poker table
class PokerTable(QWidget):
    """Top view of the table for a :class:`table.engine.HandEngine` state."""

    def __init__(self, min_h: int = 300) -> None:
        super().__init__()
        self.engine = None
        self.board: list[int] = []
        self.reveal: set[int] = set()
        self.hero = 0
        self.last = None
        self.setMinimumSize(380, min_h)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_state(self, engine, board: Sequence[int] | None = None, reveal: set[int] | bool = False,
                  hero: int | None = None, last=None) -> None:
        self.engine = engine
        self.board = list(engine.board_for() if board is None else board) if engine is not None else []
        if engine is not None:
            self.hero = engine.config.hero_seat if hero is None else hero
            self.reveal = set(range(len(engine.players))) if reveal is True else set(reveal or ()) | {self.hero}
        self.last = last
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        felt = QRectF(w * 0.13, h * 0.13, w * 0.74, h * 0.70)
        qp.setPen(QPen(QColor(T.FELT_EDGE), 8))
        qp.setBrush(QColor(T.FELT))
        qp.drawRoundedRect(felt, felt.height() / 2, felt.height() / 2)
        eng = self.engine
        if eng is None:
            qp.setPen(QColor(T.TEXT3))
            qp.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Nessuna mano")
            qp.end()
            return
        unit = eng.config.big_blind
        cw = max(26.0, min(44.0, w * 0.052))
        ch = cw * 1.4
        # board + pot
        total = 5 * cw + 4 * 5
        x0 = w / 2 - total / 2
        y0 = felt.center().y() - ch / 2 - 4
        for i in range(5):
            paint_card(qp, QRectF(x0 + i * (cw + 5), y0, cw, ch), self.board[i] if i < len(self.board) else None)
        qp.setPen(QColor("#e8f5ee"))
        qp.setFont(T.font(10.5, 700))
        qp.drawText(QRectF(0, y0 + ch + 6, w, 18), Qt.AlignmentFlag.AlignCenter, f"Piatto {bb(eng.pot, unit)}")
        n = len(eng.players)
        cx, cy = w / 2, felt.center().y()
        bw, bh = max(88.0, min(124.0, w * 0.16)), 40.0
        rx, ry = felt.width() / 2 - bw * 0.12, felt.height() / 2 + 2
        scw = cw * 0.66
        for p in eng.players:
            k = (p.seat - self.hero) % n
            ang = math.pi / 2 + 2 * math.pi * k / n
            sx, sy = cx + rx * math.cos(ang), cy + ry * math.sin(ang)
            box = QRectF(sx - bw / 2, sy - bh / 2, bw, bh)
            box.moveTop(max(2.0, min(h - bh - 2.0, box.y())))
            to_act = eng.to_act == p.seat and not eng.complete
            qp.setPen(QPen(QColor(T.ACCENT if to_act else T.BORDER2), 2 if to_act else 1))
            fill = QColor(T.SURFACE2)
            if p.folded:
                fill = QColor("#141416")
            qp.setBrush(fill)
            qp.drawRoundedRect(box, 9, 9)
            qp.setPen(QColor(T.TEXT3 if p.folded else T.TEXT))
            qp.setFont(T.font(8.5, 700))
            name = "Hero" if p.seat == self.hero else \
                ("" if p.name.startswith("Giocatore ") or p.name == p.position else p.name)
            fm = QFontMetrics(qp.font())
            qp.drawText(box.adjusted(8, 3, -8, -bh / 2), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                        fm.elidedText(f"{p.position} · {name}" if name else p.position,
                                      Qt.TextElideMode.ElideRight, int(bw - 16)))
            qp.setFont(T.font(8.5, 500))
            qp.setPen(QColor(T.TEXT3 if p.folded else T.TEXT2))
            state = "fold" if p.folded else ("all-in" if p.all_in else bb(p.stack, unit))
            qp.drawText(box.adjusted(8, bh / 2 - 2, -8, -3), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                        state)
            # hole cards next to the box
            if not p.folded or p.seat == self.hero:
                # hole cards beside the box, on the side of the table centre
                shown = p.seat in self.reveal and p.hole is not None
                k_w = scw * (1.25 if p.seat == self.hero else 1.0)
                k_h = k_w * 1.4
                right = sx <= cx + 1
                x_c = box.right() + 5 if right else box.left() - 5 - 2 * k_w - 3
                for i in range(2):
                    r = QRectF(x_c + i * (k_w + 3), box.center().y() - k_h / 2, k_w, k_h)
                    paint_card(qp, r, p.hole[i] if shown else None, hidden=not shown, dim=p.folded)
            # live bet towards the centre
            if p.street_bet > 1e-9 and not eng.complete:
                txt = bb(p.street_bet, unit)
                qp.setFont(T.font(8.5, 700))
                tw = QFontMetrics(qp.font()).horizontalAdvance(txt) + 22
                if abs(sx - cx) < bw:                            # top / bottom seat: just inside the felt
                    bx, by = sx - bw * 0.25, (box.top() - 13 if sy > cy else box.bottom() + 13)
                else:
                    side = 1 if sx > cx else -1
                    bx, by = cx + (sx - cx) * 0.42, cy + (sy - cy) * 0.62
                    if abs(by - cy) < ch * 0.9:                  # keep clear of the board row
                        bx = cx + side * max(abs(sx - cx) * 0.42, total / 2 + tw / 2 + 10)
                chip = QRectF(bx - tw / 2, by - 9, tw, 18)
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(QColor(0, 0, 0, 120))
                qp.drawRoundedRect(chip, 9, 9)
                qp.setBrush(QColor(T.YELLOW))
                qp.drawEllipse(QPointF(chip.x() + 9, chip.center().y()), 4.5, 4.5)
                qp.setPen(QColor("#ffffff"))
                qp.drawText(chip.adjusted(16, 0, -4, 0), Qt.AlignmentFlag.AlignCenter, txt)
            if p.seat == eng.config.dealer_seat:
                dx, dy = box.left() + 2, box.top() + 2
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(QColor("#f5f5f7"))
                qp.drawEllipse(QPointF(dx, dy), 8, 8)
                qp.setPen(QColor("#111"))
                qp.setFont(T.font(7.5, 800))
                qp.drawText(QRectF(dx - 8, dy - 8, 16, 16), Qt.AlignmentFlag.AlignCenter, "D")
        if self.last is not None:
            qp.setPen(QColor("#cfe9da"))
            qp.setFont(T.font(9, 600))
            qp.setPen(QColor("#9fc7b2"))
            qp.drawText(QRectF(0, y0 + ch + 26, w, 16), Qt.AlignmentFlag.AlignCenter,
                        self.last.describe(unit, " BB"))
        qp.end()


# --------------------------------------------------------------------------- action choice
class ActionBar(QWidget):
    """Buttons for the choices of :func:`study.options.action_choices`, plus a custom size."""

    chosen = Signal(str, object)        # kind, to_amount

    def __init__(self, custom: bool = True) -> None:
        super().__init__()
        self.custom = custom
        self.row = QGridLayout()
        self.row.setSpacing(6)
        self.amount = QDoubleSpinBox()
        self.amount.setDecimals(2)
        self.amount.setSuffix(" BB")
        self.amount.setFixedWidth(96)
        self.amount.setToolTip("Importo totale della puntata o del rilancio su questa street")
        self.custom_btn = btn("Punta", self._custom, "aggressive")
        self.custom_row = hbox(lbl("Importo libero", "tiny"), self.amount, self.custom_btn, None, spacing=6)
        self.custom_holder = QWidget()
        self.custom_holder.setLayout(self.custom_row)
        self.setLayout(vbox(self.row, self.custom_holder, spacing=6))
        self._bb = 1.0
        self._kind = "bet"
        self.set_choices([], None)

    def set_choices(self, choices, engine) -> None:
        clear_layout(self.row)
        per_row = 3 if len(choices) in (5, 6) else 4
        for i, c in enumerate(choices):
            kind = {"fold": "fold", "check": "passive", "call": "passive", "allin": "allin"}.get(c.kind, "aggressive")
            b = btn(c.label, None, kind)
            b.clicked.connect(lambda _=False, c=c: self.chosen.emit(c.kind, c.to_amount))
            b.setMinimumHeight(34)
            self.row.addWidget(b, i // per_row, i % per_row)
        lg = engine.legal() if engine is not None else None
        show = self.custom and lg is not None and (lg.can_bet or lg.can_raise) and lg.max_to > lg.min_to + 1e-9 \
            and any(c.kind in ("bet", "raise") for c in choices)
        self.custom_holder.setVisible(bool(show))
        if show:
            self._bb = engine.config.big_blind
            self._kind = "bet" if lg.can_bet else "raise"
            self.custom_btn.setText("Punta" if lg.can_bet else "Rilancia a")
            self.amount.setRange(lg.min_to / self._bb, lg.max_to / self._bb)
            self.amount.setValue(lg.min_to / self._bb)
        self.setEnabled(bool(choices))

    def _custom(self) -> None:
        self.chosen.emit(self._kind, self.amount.value() * self._bb)


# --------------------------------------------------------------------------- decision review
KIND_SHORT = {"equity": "Simulazione di equity", "chart": "Euristica · range indicativi",
              "model": "Euristica · modello a una street", "solver": "Equilibrio approssimato",
              "none": "Nessun riferimento"}


def kind_tone(kind: str) -> str:
    return "info" if kind in ("solver", "equity") else "missing" if kind == "none" else "estimate"


def error_advice(tag: str) -> str:
    """Improvement tip for an error type (same rule table used by the coach)."""
    from coaching.coach import ERROR_ADVICE

    entry = ERROR_ADVICE.get(tag)
    return entry[1] if entry else ""


def option_rows(options, unit: float, chosen_key: str = "", best_key: str = ""):
    rows, tones = [], {}
    for i, o in enumerate(options):
        mark = ("●" if o.key == chosen_key else "") + ("★" if o.key == best_key else "")
        rows.append([o.label, "—" if o.frequency is None else f"{o.frequency:.0%}",
                     "—" if o.ev is None else f"{o.ev / unit:+.2f} BB", mark])
        if o.key == best_key:
            tones[(i, 0)] = "good"
    return rows, tones


class ReviewCard(Panel):
    """One graded decision: what was chosen, the reference, EVs, the explanation and its provenance."""

    def __init__(self, review=None, title: str = "") -> None:
        super().__init__(title)
        self.badge = Badge()
        self.kind = Badge()
        self.head = lbl("", "h2", wrap=True)
        self.sub = lbl("", "muted", wrap=True)
        self.table = table(["Azione", "Frequenza", "EV (fold = 0)", ""], stretch=0)
        self.text = lbl("", wrap=True, selectable=True)
        self.prov = lbl("", "tiny", wrap=True, selectable=True)
        self.tip = lbl("", wrap=True, selectable=True)
        self.tip.setStyleSheet(f"color: {T.TEAL};")
        self.add(hbox(self.badge, None))
        self.add(hbox(self.kind, None))
        self.add(self.head)
        self.add(self.sub)
        self.add(self.table)
        self.add(self.text)
        self.add(self.tip)
        self.add(self.prov)
        if review is not None:
            self.set_review(review)

    def set_review(self, rv) -> None:
        self.badge.set(rv.grade_label, T.GRADE_TONES[rv.grade])
        self.kind.set(KIND_SHORT.get(rv.kind, rv.kind_label), kind_tone(rv.kind))
        self.kind.setToolTip(rv.kind_label)
        advice = error_advice(rv.error_tag) if rv.is_error else ""
        self.tip.setText(f"Per migliorare: {advice}" if advice else "")
        self.tip.setVisible(bool(advice))
        score = "" if rv.score is None else f" · punteggio {rv.score:.0f}/100"
        loss = "" if rv.ev_loss_bb is None else f" · EV perso {rv.ev_loss_bb:.2f} BB"
        self.head.setText(f"{rv.hand_class} — hai scelto {rv.chosen_label}"
                          + (f"; riferimento: {rv.best_label}" if rv.best_label else ""))
        self.sub.setText(f"{rv.spot}{score}{loss}")
        rows, tones = option_rows(rv.options, rv.big_blind, rv.chosen, rv.best)
        fill_table(self.table, rows, right=(1, 2), tones=tones)
        fit_table(self.table, 7)
        self.text.setText("\n".join("• " + e for e in rv.explanation) or "Nessuna spiegazione disponibile.")
        self.prov.setText(" · ".join(rv.provenance_lines) + "\n● scelta   ★ azione di riferimento")


# --------------------------------------------------------------------------- page base
class BasePage(QWidget):
    """Common page frame: title row, status text, background task runner and study-time tracking."""

    module = ""
    title = ""
    subtitle = ""

    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self.runner = TaskRunner(self)
        self._on_done: Callable | None = None
        self._on_fail: Callable | None = None
        self._shown_at: float | None = None
        self.status_lbl = lbl("", "muted")
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setFixedWidth(160)
        self.progress.hide()
        self.cancel_btn = btn("Annulla", self.runner.cancel, "ghost")
        self.cancel_btn.hide()
        self.header = hbox(lbl(self.title, "h1"), lbl(self.subtitle, "muted"), None, self.status_lbl, self.progress,
                           self.cancel_btn, spacing=12)
        self.root = vbox(self.header, spacing=12, margins=(20, 14, 20, 16))
        self.setLayout(self.root)
        self.runner.progress.connect(lambda f: self.progress.setValue(int(f * 1000)))
        self._pending: Callable | None = None
        self.runner.done.connect(lambda r: self._when_idle(lambda: self._done(r)))
        self.runner.failed.connect(lambda m: self._when_idle(lambda: self._failed(m)))
        self.runner.cancelled.connect(lambda: self._when_idle(self._cancelled))
        self.runner.running_changed.connect(self._idle)

    # ---- status
    def status(self, text: str, tone: str | None = None) -> None:
        self.status_lbl.setText(text)
        set_tone(self.status_lbl, tone)

    # ---- background work
    @property
    def busy(self) -> bool:
        return self.runner.running

    def run(self, fn: Callable, done: Callable, message: str = "Calcolo in corso…", fail: Callable | None = None,
            hooks: bool = True, **kwargs) -> bool:
        """Run ``fn`` in a worker thread; ``done(result)`` is called in the GUI thread."""
        if self.runner.running:
            self.status("Un calcolo è già in corso", "warn")
            return False
        self._on_done, self._on_fail = done, fail
        self.status(message)
        self.progress.setValue(0)
        self.progress.show()
        self.cancel_btn.show()
        self.set_busy(True)
        self.runner.start(fn, pass_hooks=hooks, **kwargs)
        return True

    def set_busy(self, busy: bool) -> None:
        """Hook for pages: disable controls while a task runs."""

    def _when_idle(self, fn: Callable) -> None:
        """Run ``fn`` once the worker thread is gone, so that a callback may start the next task."""
        if self.runner.running:
            self._pending = fn
        else:
            fn()

    def _idle(self, running: bool) -> None:
        if not running and self._pending is not None:
            fn, self._pending = self._pending, None
            fn()

    def _cancelled(self) -> None:
        cb = self._on_fail
        self._finish("Operazione annullata", "warn")
        if cb:
            cb("Operazione annullata")

    def _finish(self, text: str = "", tone: str | None = None) -> None:
        self.progress.hide()
        self.cancel_btn.hide()
        self.set_busy(False)
        self.status(text, tone)

    def _done(self, result) -> None:
        cb = self._on_done
        self._finish()
        if cb:
            cb(result)

    def _failed(self, message: str) -> None:
        cb = self._on_fail
        self._finish(message, "bad")
        if cb:
            cb(message)

    # ---- lifecycle
    def refresh(self) -> None:
        """Reload data when the page becomes visible."""

    def open_payload(self, payload) -> None:
        """Receive data from another page (see ``StudioContext.navigate``)."""

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self._shown_at = time.monotonic()
        self.refresh()

    def hideEvent(self, e) -> None:  # noqa: N802
        super().hideEvent(e)
        self.flush_time()

    def flush_time(self) -> None:
        if self._shown_at is not None and self.module:
            spent = time.monotonic() - self._shown_at
            if spent >= 2:
                self.ctx.log.log_activity(self.module, "time", seconds=min(spent, 4 * 3600))
        self._shown_at = None

    def shutdown(self) -> None:
        self.flush_time()
        if self.runner.running:
            self.runner.cancel()
            self.runner.wait(3000)
