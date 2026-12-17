"""Small reusable widgets with EFFE's look."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from app.theme import ThemeManager


def label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if role:
        lbl.setProperty("role", role)
    lbl.setWordWrap(wrap)
    lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lbl


def set_role(widget: QWidget, role: str) -> None:
    widget.setProperty("role", role)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def button(text: str, kind: str | None = None, slot=None, tooltip: str = "") -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    if tooltip:
        b.setToolTip(tooltip)
    return b


class Card(QFrame):
    """Rounded surface grouping related controls, with an optional title."""

    def __init__(self, title: str = "", parent: QWidget | None = None, spacing: int = 8) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(12, 10, 12, 12)
        self.lay.setSpacing(spacing)
        if title:
            self.lay.addWidget(label(title.upper(), "section"))

    def add(self, w) -> None:
        if isinstance(w, QWidget):
            self.lay.addWidget(w)
        else:
            self.lay.addLayout(w)


def row(*widgets, spacing: int = 6, stretch_last: bool = False) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(spacing)
    h.setContentsMargins(0, 0, 0, 0)
    for w in widgets:
        if w is None:
            h.addStretch(1)
        elif isinstance(w, QWidget):
            h.addWidget(w)
        else:
            h.addLayout(w)
    if stretch_last:
        h.addStretch(1)
    return h


class ScrollPage(QScrollArea):
    """Vertical scrolling page with standard margins."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("Page")
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(12, 8, 12, 12)
        self.body.setSpacing(10)
        self.setWidget(inner)

    def add(self, w) -> None:
        if isinstance(w, QWidget):
            self.body.addWidget(w)
        else:
            self.body.addLayout(w)

    def finish(self) -> None:
        self.body.addStretch(1)


class Segmented(QWidget):
    """iOS-like segmented control."""

    changed = Signal(int)

    def __init__(self, options: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Segmented")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for i, text in enumerate(options):
            b = QPushButton(text)
            b.setProperty("kind", "seg")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.group.addButton(b, i)
            lay.addWidget(b)
        self.group.button(0).setChecked(True)
        self.group.idClicked.connect(self.changed)

    def index(self) -> int:
        return self.group.checkedId()

    def set_index(self, i: int) -> None:
        self.group.button(i).setChecked(True)


class StatTile(QFrame):
    """Caption + value tile used in result summaries."""

    def __init__(self, caption: str, value: str = "—") -> None:
        super().__init__()
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(2)
        cap = label(caption, "muted")
        cap.setMinimumWidth(10)
        lay.addWidget(cap)
        self.value = label(value, "value")
        lay.addWidget(self.value)

    def set(self, text: str, role: str = "value") -> None:
        self.value.setText(text)
        set_role(self.value, role)


class OutcomeBar(QWidget):
    """Horizontal stacked bar: win / tie / lose."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(10)
        self.setMaximumHeight(10)
        self.parts = (0.0, 0.0, 0.0)

    def set_values(self, win: float, tie: float, lose: float) -> None:
        self.parts = (win, tie, lose)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = ThemeManager.current()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(r, 5, 5)
        qp.setClipPath(clip)
        qp.fillRect(r, QColor(p.surface2))
        x = 0.0
        for frac, color in zip(self.parts, (p.success, p.warning, p.danger)):
            w = r.width() * frac
            qp.fillRect(QRectF(x, 0, w, r.height()), QColor(color))
            x += w
        qp.end()


def pct(x: float | None, digits: int = 2) -> str:
    if x is None:
        return "—"
    return f"{x * 100:.{digits}f}%".replace(".", ",")


def num(x: float | None, digits: int = 2) -> str:
    if x is None:
        return "—"
    if x == float("inf"):
        return "∞"
    s = f"{x:,.{digits}f}"
    return s.replace(",", " ").replace(".", ",")


def vbox(*widgets, spacing: int = 6, margins=(0, 0, 0, 0)) -> QVBoxLayout:
    v = QVBoxLayout()
    v.setSpacing(spacing)
    v.setContentsMargins(*margins)
    for w in widgets:
        if isinstance(w, QWidget):
            v.addWidget(w)
        elif w is None:
            v.addStretch(1)
        else:
            v.addLayout(w)
    return v
