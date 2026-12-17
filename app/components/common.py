"""Small reusable widgets with EFFE's look."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)

from app.theme import ThemeManager, display_family


class GameTitle(QLabel):
    """Chunky game-style title: gold gradient fill, dark outline and a drop shadow."""

    def __init__(self, text: str = "", point_size: float = 17.0, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setProperty("role", "title")
        f = QFont(display_family())
        f.setPointSizeF(point_size)
        f.setWeight(QFont.Weight.Black)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.5)
        self.setFont(f)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = self.fontMetrics()
        return QSize(fm.horizontalAdvance(self.text()) + 14, fm.height() + 10)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(20, self.sizeHint().height())

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = ThemeManager.current()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        fm = self.fontMetrics()
        x = 5.0
        if self.alignment() & Qt.AlignmentFlag.AlignHCenter:
            x = (self.width() - fm.horizontalAdvance(self.text())) / 2
        base = (self.height() + fm.ascent() - fm.descent()) / 2
        path = QPainterPath()
        path.addText(QPointF(x, base), self.font(), self.text())
        # drop shadow
        qp.save()
        qp.translate(0, 2.5)
        qp.setPen(QPen(QColor(0, 0, 0, 110), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                       Qt.PenJoinStyle.RoundJoin))
        qp.setBrush(QColor(0, 0, 0, 110))
        qp.drawPath(path)
        qp.restore()
        # outline + gradient fill
        qp.setPen(QPen(QColor(p.title_stroke), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                       Qt.PenJoinStyle.RoundJoin))
        qp.drawPath(path)
        r = path.boundingRect()
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0.0, QColor(p.title_top))
        g.setColorAt(0.55, QColor(p.title_bottom))
        g.setColorAt(1.0, QColor(p.title_bottom).darker(115))
        qp.setPen(Qt.PenStyle.NoPen)
        qp.setBrush(g)
        qp.drawPath(path)
        qp.end()


def soft_shadow(widget: QWidget, blur: float = 22, dy: float = 6, alpha: int = 95) -> None:
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, dy)
    eff.setColor(QColor(0, 0, 40, alpha))
    widget.setGraphicsEffect(eff)


def label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    if role == "title":
        return GameTitle(text)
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
        soft_shadow(self)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 12, 14, 14)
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
        self.body.setContentsMargins(12, 4, 12, 14)
        self.body.setSpacing(12)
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
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(3)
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
        self.setObjectName("Tile")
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
    """Glossy horizontal stacked bar: win / tie / lose."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(16)
        self.setMaximumHeight(16)
        self.parts = (0.0, 0.0, 0.0)

    def set_values(self, win: float, tie: float, lose: float) -> None:
        self.parts = (win, tie, lose)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = ThemeManager.current()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(r, r.height() / 2, r.height() / 2)
        qp.setClipPath(clip)
        qp.fillRect(r, QColor(0, 0, 0, 70))
        x = r.x()
        for frac, color in zip(self.parts, (p.success, p.warning, p.danger)):
            w = r.width() * frac
            if w <= 0:
                continue
            seg = QRectF(x, r.y(), w, r.height())
            g = QLinearGradient(seg.topLeft(), seg.bottomLeft())
            c = QColor(color)
            g.setColorAt(0.0, c.lighter(135))
            g.setColorAt(0.5, c)
            g.setColorAt(1.0, c.darker(125))
            qp.fillRect(seg, g)
            x += w
        gloss = QRectF(r.x() + 4, r.y() + 2, r.width() - 8, r.height() * 0.32)
        qp.setPen(Qt.PenStyle.NoPen)
        qp.setBrush(QColor(255, 255, 255, 80))
        qp.drawRoundedRect(gloss, gloss.height() / 2, gloss.height() / 2)
        qp.setClipping(False)
        qp.setBrush(Qt.BrushStyle.NoBrush)
        qp.setPen(QPen(QColor(0, 0, 0, 90), 1))
        qp.drawRoundedRect(r, r.height() / 2, r.height() / 2)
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
