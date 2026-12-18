"""Game-style widgets: chunky 3D buttons, animated playing cards, equity ring,
action banner, street tracker, stat chips and toasts.

Everything is painted with QPainter (no image assets), so it scales with the
window and follows the active palette.
"""

from __future__ import annotations

import math

from PySide6.QtCore import (
    Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSequentialAnimationGroup, QSize, Qt,
    QTimer, QVariantAnimation, Signal,
)
from PySide6.QtGui import (
    QColor, QConicalGradient, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QDialog, QSizePolicy, QWidget

from app.theme import ThemeManager, display_family, icon
from core.cards import RANKS, SUIT_SYMBOLS, SUITS

# action tone -> (top, bottom, lip)
TONES = {
    "raise": ("#ffb347", "#ff6a1a", "#a8380a"),
    "bet": ("#9cf25c", "#38b52a", "#1f7016"),
    "call": ("#6fd6ff", "#2a86f0", "#174f9e"),
    "check": ("#c9a4ff", "#8a5cf0", "#4f2c9e"),
    "fold": ("#d3d8e6", "#8790a8", "#4a5168"),
    "idle": ("#5a6fd6", "#34419c", "#1b2260"),
}
BUTTON_COLORS = {
    "green": ("#a4f065", "#3fb52a", "#1f7016"),
    "blue": ("#76d8ff", "#2a86f0", "#174f9e"),
    "gold": ("#fff08a", "#ffb300", "#a86400"),
    "purple": ("#d2adff", "#8a5cf0", "#4f2c9e"),
    "red": ("#ff9a8a", "#e8323f", "#8e1622"),
    "gray": ("#e3e7f0", "#9aa3b8", "#555d75"),
}
OUTLINE = QColor("#0b1238")


def heavy_font(px: float, weight=QFont.Weight.Black) -> QFont:
    f = QFont(display_family())
    f.setPixelSize(max(6, int(px)))
    f.setWeight(weight)
    return f


def draw_outlined_text(qp: QPainter, rect: QRectF, text: str, font: QFont, fill="#ffffff",
                       outline: QColor | str = OUTLINE, stroke: float = 3.0,
                       align=Qt.AlignmentFlag.AlignCenter, shadow: bool = True, fill_bottom: str | None = None) -> None:
    """Supercell-like text: dark outline, drop shadow and optional vertical gradient."""
    if not text:
        return
    fm = QFontMetricsF(font)
    w = fm.horizontalAdvance(text)
    if align & Qt.AlignmentFlag.AlignHCenter:
        x = rect.x() + (rect.width() - w) / 2
    elif align & Qt.AlignmentFlag.AlignRight:
        x = rect.right() - w - stroke
    else:
        x = rect.x() + stroke
    if align & Qt.AlignmentFlag.AlignTop:
        base = rect.y() + fm.ascent() + stroke / 2
    elif align & Qt.AlignmentFlag.AlignBottom:
        base = rect.bottom() - fm.descent() - stroke / 2
    else:
        base = rect.y() + (rect.height() + fm.ascent() - fm.descent()) / 2
    path = QPainterPath()
    path.addText(QPointF(x, base), font, text)
    qp.save()
    if shadow:
        qp.translate(0, stroke * 0.9)
        qp.setPen(QPen(QColor(0, 0, 0, 120), stroke * 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                       Qt.PenJoinStyle.RoundJoin))
        qp.setBrush(QColor(0, 0, 0, 120))
        qp.drawPath(path)
        qp.translate(0, -stroke * 0.9)
    qp.setPen(QPen(QColor(outline), stroke * 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                   Qt.PenJoinStyle.RoundJoin))
    qp.setBrush(Qt.BrushStyle.NoBrush)
    qp.drawPath(path)
    qp.setPen(Qt.PenStyle.NoPen)
    if fill_bottom:
        r = path.boundingRect()
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0.0, QColor(fill))
        g.setColorAt(1.0, QColor(fill_bottom))
        qp.setBrush(g)
    else:
        qp.setBrush(QColor(fill))
    qp.drawPath(path)
    qp.restore()


def glossy_rect(qp: QPainter, r: QRectF, radius: float, top: str, bottom: str, lip: str,
                lip_h: float = 4.0, pressed: bool = False, outline: bool = True) -> QRectF:
    """Chunky 3D slab: outline, coloured lip, gradient face and gloss. Returns the face rect."""
    lip_now = 1.0 if pressed else lip_h
    body = QRectF(r.x(), r.y() + (lip_h - lip_now), r.width(), r.height() - (lip_h - lip_now))
    qp.setPen(Qt.PenStyle.NoPen)
    if outline:
        qp.setBrush(OUTLINE)
        qp.drawRoundedRect(body, radius + 1.5, radius + 1.5)
        body = body.adjusted(2, 2, -2, -2)
    qp.setBrush(QColor(lip))
    qp.drawRoundedRect(body, radius, radius)
    face = QRectF(body.x(), body.y(), body.width(), body.height() - lip_now)
    g = QLinearGradient(face.topLeft(), face.bottomLeft())
    g.setColorAt(0.0, QColor(top))
    g.setColorAt(0.55, QColor(bottom))
    g.setColorAt(1.0, QColor(bottom).darker(108))
    qp.setBrush(g)
    qp.drawRoundedRect(face, radius, radius)
    gloss = QRectF(face.x() + 4, face.y() + 2.5, face.width() - 8, face.height() * 0.42)
    gg = QLinearGradient(gloss.topLeft(), gloss.bottomLeft())
    gg.setColorAt(0.0, QColor(255, 255, 255, 150))
    gg.setColorAt(1.0, QColor(255, 255, 255, 18))
    qp.setBrush(gg)
    qp.drawRoundedRect(gloss, max(2.0, radius - 3), max(2.0, radius - 3))
    return face


# ======================================================================= button
class GameButton(QWidget):
    """Painted 3D button with outlined label, press squash and hover glow."""

    clicked = Signal()

    def __init__(self, text: str, color: str = "blue", icon_name: str | None = None, height: int = 44,
                 font_px: int = 15, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.text = text
        self.color = color
        self.icon_name = icon_name
        self.font_px = font_px
        self._pressed = False
        self._hover = False
        self._scale = 1.0
        self.setFixedHeight(height)
        self.setMinimumWidth(44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._anim = QPropertyAnimation(self, b"scale", self)
        self._anim.setDuration(160)

    def _get_scale(self) -> float:
        return self._scale

    def _set_scale(self, v: float) -> None:
        self._scale = v
        self.update()

    scale = Property(float, _get_scale, _set_scale)

    def set_text(self, text: str) -> None:
        self.text = text
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = QFontMetricsF(heavy_font(self.font_px))
        w = fm.horizontalAdvance(self.text) + (34 if self.icon_name else 0) + 34
        return QSize(int(w), self.height())

    def _bounce(self, target: float, dur: int, curve=QEasingCurve.Type.OutBack) -> None:
        self._anim.stop()
        self._anim.setDuration(dur)
        self._anim.setStartValue(self._scale)
        self._anim.setEndValue(target)
        self._anim.setEasingCurve(curve)
        self._anim.start()

    def enterEvent(self, _e) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, _e) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._pressed = True
            self._bounce(0.95, 90, QEasingCurve.Type.OutQuad)
            self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self._pressed:
            self._pressed = False
            self._bounce(1.0, 260)
            self.update()
            if self.rect().contains(e.position().toPoint()):
                self.clicked.emit()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)

    def click(self) -> None:
        self.clicked.emit()

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 1, -2, -1)
        c = r.center()
        qp.translate(c)
        qp.scale(self._scale, self._scale)
        qp.translate(-c)
        top, bottom, lip = BUTTON_COLORS.get(self.color, BUTTON_COLORS["blue"])
        if not self.isEnabled():
            top, bottom, lip = BUTTON_COLORS["gray"]
        if self._hover and self.isEnabled():
            top = QColor(top).lighter(110).name()
        radius = min(14.0, r.height() * 0.34)
        face = glossy_rect(qp, r, radius, top, bottom, lip, lip_h=5.0, pressed=self._pressed)
        font = heavy_font(self.font_px)
        fm = QFontMetricsF(font)
        tw = fm.horizontalAdvance(self.text)
        isz = min(26.0, face.height() * 0.62) if self.icon_name else 0
        gap = 7 if self.icon_name and self.text else 0
        total = tw + isz + gap
        x = face.x() + (face.width() - total) / 2
        if self.icon_name:
            ir = QRectF(x, face.center().y() - isz / 2, isz, isz)
            ic = icon(self.icon_name, "#ffffff", int(isz))
            # dark halo behind the icon (outline effect)
            qp.save()
            qp.setOpacity(0.55)
            icon(self.icon_name, OUTLINE.name(), int(isz)).paint(qp, ir.translated(0, 1.5).toRect())
            qp.restore()
            ic.paint(qp, ir.toRect())
            x += isz + gap
        draw_outlined_text(qp, QRectF(x, face.y(), tw + 8, face.height()), self.text, font, stroke=2.2,
                           align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        if self.hasFocus():
            qp.setPen(QPen(QColor(255, 255, 255, 160), 1.5, Qt.PenStyle.DashLine))
            qp.setBrush(Qt.BrushStyle.NoBrush)
            qp.drawRoundedRect(face.adjusted(3, 3, -3, -3), radius - 3, radius - 3)
        qp.end()


# ======================================================================= cards
def suit_color(card: int, four_color: bool = False) -> QColor:
    s = SUITS[card & 3]
    if four_color:
        return QColor({"h": "#e0162b", "d": "#1d6fe0", "c": "#18a03a", "s": "#141a33"}[s])
    return QColor("#e0162b" if s in "hd" else "#141a33")


class PlayingCard(QWidget):
    """High-quality card: index, big pip, gloss; animated flip, deal-in and glow.

    Left click opens the card picker, right click clears.  ``used`` returns
    the cards that cannot be picked (already on the table).
    """

    card_changed = Signal(object)

    def __init__(self, used=None, size: QSize = QSize(56, 80), caption: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._card: int | None = None
        self._shown: int | None = None   # what is drawn (changes at mid-flip)
        self._used = used or (lambda: ())
        self.caption = caption
        self._flip = 1.0
        self._lift = 0.0
        self._glow = 0.0
        self.four_color = False
        self.editable = True
        self.setFixedSize(size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Clic: scegli la carta · Clic destro: svuota")
        self._flip_anim = QPropertyAnimation(self, b"flip", self)
        self._flip_anim.setDuration(380)
        self._flip_anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._lift_anim = QPropertyAnimation(self, b"lift", self)
        self._lift_anim.setDuration(150)
        self._glow_anim = QPropertyAnimation(self, b"glow", self)
        self._glow_anim.setDuration(500)

    # animated properties
    def _g_flip(self) -> float:
        return self._flip

    def _s_flip(self, v: float) -> None:
        self._flip = v
        if v >= 0.5:
            self._shown = self._card
        self.update()

    flip = Property(float, _g_flip, _s_flip)

    def _g_lift(self) -> float:
        return self._lift

    def _s_lift(self, v: float) -> None:
        self._lift = v
        self.update()

    lift = Property(float, _g_lift, _s_lift)

    def _g_glow(self) -> float:
        return self._glow

    def _s_glow(self, v: float) -> None:
        self._glow = v
        self.update()

    glow = Property(float, _g_glow, _s_glow)

    @property
    def card(self) -> int | None:
        return self._card

    def set_card(self, card: int | None, emit: bool = True, animate: bool = True) -> None:
        if card == self._card:
            return
        self._card = card
        if animate and self.isVisible():
            self._flip_anim.stop()
            self._flip_anim.setStartValue(0.0)
            self._flip_anim.setEndValue(1.0)
            self._flip_anim.start()
        else:
            self._flip = 1.0
            self._shown = card
            self.update()
        if emit:
            self.card_changed.emit(card)

    def set_highlight(self, on: bool) -> None:
        self._glow_anim.stop()
        self._glow_anim.setStartValue(self._glow)
        self._glow_anim.setEndValue(1.0 if on else 0.0)
        self._glow_anim.start()

    def enterEvent(self, _e) -> None:  # noqa: N802
        if self.editable:
            self._animate_lift(1.0)

    def leaveEvent(self, _e) -> None:  # noqa: N802
        self._animate_lift(0.0)

    def _animate_lift(self, v: float) -> None:
        self._lift_anim.stop()
        self._lift_anim.setStartValue(self._lift)
        self._lift_anim.setEndValue(v)
        self._lift_anim.start()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if not self.editable:
            return
        if e.button() == Qt.MouseButton.RightButton:
            self.set_card(None)
        elif e.button() == Qt.MouseButton.LeftButton:
            from app.components.cards import CardPicker

            used = set(self._used()) - ({self._card} if self._card is not None else set())
            dlg = CardPicker(used, self._card, self.window())
            dlg.adjustSize()
            geo = self.window().frameGeometry()
            pos = self.mapToGlobal(self.rect().bottomLeft())
            x = geo.x() + max(0, (geo.width() - dlg.width()) // 2)
            y = pos.y() + 4
            if y + dlg.height() > geo.bottom():
                y = max(geo.y(), self.mapToGlobal(self.rect().topLeft()).y() - dlg.height() - 4)
            dlg.move(x, y)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self.set_card(dlg.selected)

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        qp.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        full = QRectF(self.rect())
        lift = 4.0 * self._lift
        r = full.adjusted(3, 3 + 4 - lift, -3, -5 - lift)
        sx = abs(math.cos(math.pi * self._flip)) if self._flip < 1.0 else 1.0
        sx = max(sx, 0.02)
        c = r.center()
        qp.translate(c)
        qp.scale(sx, 1.0 + 0.06 * (1 - sx))
        qp.translate(-c)
        radius = r.width() * 0.13
        showing_back = self._flip < 0.5
        card = None if showing_back else self._shown
        if card is None and not showing_back:
            self._paint_empty(qp, r, radius)
        else:
            # shadow
            qp.setPen(Qt.PenStyle.NoPen)
            for i, a in ((6, 25), (4, 40), (2, 60)):
                qp.setBrush(QColor(0, 0, 20, a))
                qp.drawRoundedRect(r.translated(0, 2 + lift * 0.5).adjusted(-i / 2, 0, i / 2, i / 2), radius + i,
                                   radius + i)
            if self._glow > 0.01:
                for i in range(4, 0, -1):
                    col = QColor("#ffd21a")
                    col.setAlpha(int(55 * self._glow))
                    qp.setBrush(col)
                    qp.drawRoundedRect(r.adjusted(-i * 1.6, -i * 1.6, i * 1.6, i * 1.6), radius + i * 2, radius + i * 2)
            if showing_back:
                self._paint_back(qp, r, radius)
            else:
                self._paint_face(qp, r, radius, card)
        qp.end()

    def _paint_empty(self, qp: QPainter, r: QRectF, radius: float) -> None:
        qp.setPen(Qt.PenStyle.NoPen)
        qp.setBrush(QColor(0, 0, 0, 55))
        qp.drawRoundedRect(r, radius, radius)
        pen = QPen(QColor(255, 255, 255, 150), 2.0, Qt.PenStyle.DashLine)
        pen.setDashPattern([3, 3])
        qp.setPen(pen)
        qp.setBrush(Qt.BrushStyle.NoBrush)
        qp.drawRoundedRect(r.adjusted(2, 2, -2, -2), radius - 1, radius - 1)
        draw_outlined_text(qp, r, self.caption or "+", heavy_font(r.height() * (0.2 if self.caption else 0.34)),
                           fill="#ffffff", stroke=2.0, shadow=False)

    def _paint_back(self, qp: QPainter, r: QRectF, radius: float) -> None:
        qp.setPen(QPen(OUTLINE, 1.6))
        qp.setBrush(QColor("#ffffff"))
        qp.drawRoundedRect(r, radius, radius)
        inner = r.adjusted(3.5, 3.5, -3.5, -3.5)
        g = QLinearGradient(inner.topLeft(), inner.bottomRight())
        g.setColorAt(0.0, QColor("#ff5a6e"))
        g.setColorAt(1.0, QColor("#b3123a"))
        qp.setPen(Qt.PenStyle.NoPen)
        qp.setBrush(g)
        qp.drawRoundedRect(inner, radius * 0.7, radius * 0.7)
        qp.save()
        clip = QPainterPath()
        clip.addRoundedRect(inner, radius * 0.7, radius * 0.7)
        qp.setClipPath(clip)
        qp.setPen(QPen(QColor(255, 255, 255, 50), 2))
        step = 8.0
        x = inner.x() - inner.height()
        while x < inner.right():
            qp.drawLine(QPointF(x, inner.bottom()), QPointF(x + inner.height(), inner.y()))
            x += step
        qp.restore()
        d = min(inner.width(), inner.height()) * 0.42
        c = inner.center()
        diamond = QPainterPath()
        diamond.moveTo(c.x(), c.y() - d / 2)
        diamond.lineTo(c.x() + d / 2.6, c.y())
        diamond.lineTo(c.x(), c.y() + d / 2)
        diamond.lineTo(c.x() - d / 2.6, c.y())
        diamond.closeSubpath()
        qp.setPen(QPen(OUTLINE, 1.5))
        qp.setBrush(QColor("#ffd21a"))
        qp.drawPath(diamond)

    def _paint_face(self, qp: QPainter, r: QRectF, radius: float, card: int) -> None:
        face = QLinearGradient(r.topLeft(), r.bottomLeft())
        face.setColorAt(0.0, QColor("#ffffff"))
        face.setColorAt(1.0, QColor("#e9ecf5"))
        qp.setPen(QPen(OUTLINE, 1.6))
        qp.setBrush(face)
        qp.drawRoundedRect(r, radius, radius)
        col = suit_color(card, self.four_color)
        rank = RANKS[card >> 2]
        rank = "10" if rank == "T" else rank
        sym = SUIT_SYMBOLS[SUITS[card & 3]]
        h, w = r.height(), r.width()
        # index
        f = heavy_font(h * (0.30 if len(rank) == 1 else 0.25))
        qp.setFont(f)
        qp.setPen(col)
        idx = QRectF(r.x() + w * 0.06, r.y() + h * 0.02, w * 0.5, h * 0.34)
        qp.drawText(idx, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, rank)
        fs = QFont(display_family())
        fs.setPixelSize(max(6, int(h * 0.22)))
        qp.setFont(fs)
        qp.drawText(QRectF(idx.x(), r.y() + h * 0.31, idx.width(), h * 0.24),
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, sym)
        # big pip
        fb = QFont(display_family())
        fb.setPixelSize(max(8, int(h * 0.52)))
        qp.setFont(fb)
        big = QRectF(r.x() + w * 0.30, r.y() + h * 0.40, w * 0.68, h * 0.58)
        c2 = QColor(col)
        c2.setAlpha(235)
        qp.setPen(c2)
        qp.drawText(big, Qt.AlignmentFlag.AlignCenter, sym)
        # gloss
        gloss = QRectF(r.x() + 2, r.y() + 2, w - 4, h * 0.34)
        gg = QLinearGradient(gloss.topLeft(), gloss.bottomLeft())
        gg.setColorAt(0.0, QColor(255, 255, 255, 120))
        gg.setColorAt(1.0, QColor(255, 255, 255, 0))
        qp.setPen(Qt.PenStyle.NoPen)
        qp.setBrush(gg)
        qp.drawRoundedRect(gloss, radius * 0.8, radius * 0.8)


# ======================================================================= ring
class EquityRing(QWidget):
    """Circular equity gauge with animated sweep and outlined percentage."""

    def __init__(self, size: int = 132, caption: str = "EQUITY", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.caption = caption
        self._value = 0.0
        self.target = None
        self.fair = 0.5
        self.busy = False
        self._spin = 0.0
        self._anim = QPropertyAnimation(self, b"value", self)
        self._anim.setDuration(700)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._spinner = QVariantAnimation(self)
        self._spinner.setStartValue(0.0)
        self._spinner.setEndValue(360.0)
        self._spinner.setDuration(900)
        self._spinner.setLoopCount(-1)
        self._spinner.valueChanged.connect(self._on_spin)

    def _on_spin(self, v) -> None:
        self._spin = float(v)
        self.update()

    def _g(self) -> float:
        return self._value

    def _s(self, v: float) -> None:
        self._value = v
        self.update()

    value = Property(float, _g, _s)

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        if busy:
            self._spinner.start()
        else:
            self._spinner.stop()
        self.update()

    def set_value(self, v: float | None, fair: float = 0.5) -> None:
        self.fair = fair
        self.target = v
        self._anim.stop()
        self._anim.setStartValue(self._value)
        self._anim.setEndValue(v or 0.0)
        self._anim.start()

    def _color(self, v: float) -> QColor:
        ratio = v / max(self.fair, 1e-6)
        if ratio >= 1.35:
            return QColor("#4be04a")
        if ratio >= 1.0:
            return QColor("#b6e83a")
        if ratio >= 0.7:
            return QColor("#ffc21a")
        return QColor("#ff4d5e")

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = min(self.width(), self.height())
        r = QRectF(0, 0, s, s).adjusted(4, 4, -4, -4)
        # outer bevel
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, QColor("#3c56c8"))
        g.setColorAt(1, QColor("#16205e"))
        qp.setPen(QPen(OUTLINE, 2.5))
        qp.setBrush(g)
        qp.drawEllipse(r)
        thick = s * 0.12
        ring = r.adjusted(thick * 0.75, thick * 0.75, -thick * 0.75, -thick * 0.75)
        qp.setPen(QPen(QColor(0, 0, 30, 140), thick, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        qp.setBrush(Qt.BrushStyle.NoBrush)
        qp.drawEllipse(ring)
        v = max(0.0, min(1.0, self._value))
        if self.busy:
            pen = QPen(QColor(255, 255, 255, 150), thick * 0.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            qp.setPen(pen)
            qp.drawArc(ring, int((90 - self._spin) * 16), int(-80 * 16))
        if v > 0.001:
            col = self._color(v)
            cg = QConicalGradient(ring.center(), 90)
            cg.setColorAt(0.0, col.lighter(130))
            cg.setColorAt(1.0, col.darker(115))
            qp.setPen(QPen(OUTLINE, thick + 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            qp.drawArc(ring, 90 * 16, int(-v * 360 * 16))
            qp.setPen(QPen(cg, thick, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            qp.drawArc(ring, 90 * 16, int(-v * 360 * 16))
            qp.setPen(QPen(QColor(255, 255, 255, 110), thick * 0.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            qp.drawArc(ring.adjusted(-thick * 0.22, -thick * 0.22, thick * 0.22, thick * 0.22),
                       90 * 16, int(-v * 360 * 16))
        # fair-share tick
        a = math.radians(90 - self.fair * 360)
        c = ring.center()
        rad = ring.width() / 2
        p1 = QPointF(c.x() + math.cos(a) * (rad - thick * 0.7), c.y() - math.sin(a) * (rad - thick * 0.7))
        p2 = QPointF(c.x() + math.cos(a) * (rad + thick * 0.7), c.y() - math.sin(a) * (rad + thick * 0.7))
        qp.setPen(QPen(QColor("#ffffff"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        qp.drawLine(p1, p2)
        # centre
        inner = ring.adjusted(thick * 0.8, thick * 0.8, -thick * 0.8, -thick * 0.8)
        rg = QRadialGradient(inner.center() - QPointF(0, inner.height() * 0.25), inner.width() * 0.7)
        rg.setColorAt(0, QColor("#4a63e0"))
        rg.setColorAt(1, QColor("#1a2470"))
        qp.setPen(Qt.PenStyle.NoPen)
        qp.setBrush(rg)
        qp.drawEllipse(inner)
        txt = "—" if self.target is None and not self.busy else f"{v * 100:.0f}%"
        if self.target is None and self.busy:
            txt = "…"
        draw_outlined_text(qp, QRectF(inner.x(), inner.y() + inner.height() * 0.12, inner.width(),
                                      inner.height() * 0.55), txt, heavy_font(s * 0.20), stroke=2.6,
                           fill="#ffffff", fill_bottom="#d9e6ff")
        draw_outlined_text(qp, QRectF(inner.x(), inner.y() + inner.height() * 0.62, inner.width(),
                                      inner.height() * 0.22), self.caption, heavy_font(s * 0.075),
                           fill="#ffd76a", stroke=1.6, shadow=False)
        qp.end()


# ======================================================================= banner
class ActionBanner(QWidget):
    """Big coloured banner with the suggested action; pops and shines on change."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(104)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.tone = "idle"
        self.title = "PRONTO"
        self.detail = "Scansiona il tavolo o scegli le carte"
        self.badge = ""
        self.clarity: float | None = None
        self._pop = 1.0
        self._shine = -1.0
        self._pop_anim = QPropertyAnimation(self, b"pop", self)
        self._pop_anim.setDuration(520)
        self._pop_anim.setEasingCurve(QEasingCurve.Type.OutElastic)
        self._shine_anim = QPropertyAnimation(self, b"shine", self)
        self._shine_anim.setDuration(900)
        self._shine_anim.setEasingCurve(QEasingCurve.Type.InOutQuad)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(300, 104)

    def _gp(self) -> float:
        return self._pop

    def _sp(self, v: float) -> None:
        self._pop = v
        self.update()

    pop = Property(float, _gp, _sp)

    def _gs(self) -> float:
        return self._shine

    def _ss(self, v: float) -> None:
        self._shine = v
        self.update()

    shine = Property(float, _gs, _ss)

    def set_action(self, tone: str, title: str, detail: str, badge: str = "", clarity: float | None = None,
                   animate: bool = True) -> None:
        changed = (tone, title) != (self.tone, self.title)
        self.tone, self.title, self.detail, self.badge, self.clarity = tone, title, detail, badge, clarity
        if animate and changed:
            self._pop_anim.stop()
            self._pop_anim.setStartValue(0.82)
            self._pop_anim.setEndValue(1.0)
            self._pop_anim.start()
            self._shine_anim.stop()
            self._shine_anim.setStartValue(-0.3)
            self._shine_anim.setEndValue(1.3)
            self._shine_anim.start()
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        c = r.center()
        qp.translate(c)
        qp.scale(self._pop, self._pop)
        qp.translate(-c)
        top, bottom, lip = TONES.get(self.tone, TONES["idle"])
        face = glossy_rect(qp, r, 20, top, bottom, lip, lip_h=6)
        # diagonal stripes texture
        qp.save()
        clip = QPainterPath()
        clip.addRoundedRect(face, 20, 20)
        qp.setClipPath(clip)
        qp.setPen(QPen(QColor(255, 255, 255, 22), 10))
        x = face.x() - face.height()
        while x < face.right():
            qp.drawLine(QPointF(x, face.bottom()), QPointF(x + face.height(), face.y()))
            x += 26
        if -0.3 < self._shine < 1.3:
            sx = face.x() + face.width() * self._shine
            sg = QLinearGradient(QPointF(sx - 40, 0), QPointF(sx + 40, 0))
            sg.setColorAt(0.0, QColor(255, 255, 255, 0))
            sg.setColorAt(0.5, QColor(255, 255, 255, 130))
            sg.setColorAt(1.0, QColor(255, 255, 255, 0))
            path = QPainterPath()
            path.moveTo(sx - 30, face.bottom())
            path.lineTo(sx + 10, face.y())
            path.lineTo(sx + 50, face.y())
            path.lineTo(sx + 10, face.bottom())
            qp.fillPath(path, sg)
        qp.restore()
        title_h = face.height() * 0.50
        title_rect = QRectF(face.x() + 10, face.y() + 6, face.width() - 20, title_h)
        size = face.height() * 0.40
        font = heavy_font(size)
        while QFontMetricsF(font).horizontalAdvance(self.title) > title_rect.width() - 10 and size > 12:
            size -= 1
            font = heavy_font(size)
        draw_outlined_text(qp, title_rect, self.title, font, stroke=3.2, fill="#ffffff", fill_bottom="#fff3c4")
        # detail (wrapped, max 2 lines)
        df = heavy_font(max(10.0, face.height() * 0.13), QFont.Weight.Bold)
        qp.setFont(df)
        dr = QRectF(face.x() + 14, face.y() + title_h + 4, face.width() - 28, face.height() - title_h - 8)
        qp.setPen(QColor(0, 0, 30, 110))
        qp.drawText(dr.translated(0, 1.2), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
                    | Qt.TextFlag.TextWordWrap, self.detail)
        qp.setPen(QColor("#ffffff"))
        qp.drawText(dr, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                    self.detail)
        # clarity pips (top-right)
        if self.clarity is not None:
            n = 1 + int(self.clarity >= 0.45) + int(self.clarity >= 0.75)
            for i in range(3):
                pr = QRectF(face.right() - 16 - (2 - i) * 13, face.y() + 9, 10, 10)
                qp.setPen(QPen(OUTLINE, 1.5))
                qp.setBrush(QColor("#ffd21a") if i < n else QColor(0, 0, 0, 70))
                qp.drawEllipse(pr)
        if self.badge:
            bf = heavy_font(10)
            bw = QFontMetricsF(bf).horizontalAdvance(self.badge) + 16
            br = QRectF(face.x() + 10, face.y() + 7, bw, 18)
            qp.setPen(QPen(OUTLINE, 1.5))
            qp.setBrush(QColor(0, 0, 30, 90))
            qp.drawRoundedRect(br, 9, 9)
            draw_outlined_text(qp, br, self.badge, bf, stroke=1.4, shadow=False, fill="#ffd76a")
        qp.end()


# ======================================================================= streets
class StreetTrack(QWidget):
    """Preflop → Flop → Turn → River progress with equity per street."""

    NAMES = ("PRE", "FLOP", "TURN", "RIVER")

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.current = -1
        self.equities: list[float | None] = [None] * 4
        self._pulse = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1400)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._tick)

    def _tick(self, v) -> None:
        self._pulse = float(v)
        self.update()

    def set_state(self, current: int, equities: list[float | None]) -> None:
        self.current = current
        self.equities = (list(equities) + [None] * 4)[:4]
        if current >= 0 and self.isVisible():
            self._anim.start()
        else:
            self._anim.stop()
        self.update()

    def showEvent(self, e) -> None:  # noqa: N802
        if self.current >= 0:
            self._anim.start()
        super().showEvent(e)

    def hideEvent(self, e) -> None:  # noqa: N802
        self._anim.stop()
        super().hideEvent(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        y = 30.0
        xs = [w * (0.12 + 0.253 * i) for i in range(4)]
        # track
        qp.setPen(Qt.PenStyle.NoPen)
        qp.setBrush(OUTLINE)
        qp.drawRoundedRect(QRectF(xs[0], y - 5, xs[3] - xs[0], 10), 5, 5)
        qp.setBrush(QColor(0, 0, 0, 80))
        qp.drawRoundedRect(QRectF(xs[0], y - 3, xs[3] - xs[0], 6), 3, 3)
        if self.current > 0:
            g = QLinearGradient(QPointF(0, y - 3), QPointF(0, y + 3))
            g.setColorAt(0, QColor("#fff08a"))
            g.setColorAt(1, QColor("#ffb300"))
            qp.setBrush(g)
            qp.drawRoundedRect(QRectF(xs[0], y - 3, xs[self.current] - xs[0], 6), 3, 3)
        for i, x in enumerate(xs):
            done = i <= self.current
            rad = 11.0
            if i == self.current:
                pr = rad + 3 + 5 * self._pulse
                col = QColor("#ffd21a")
                col.setAlpha(int(140 * (1 - self._pulse)))
                qp.setBrush(col)
                qp.drawEllipse(QPointF(x, y), pr, pr)
            qp.setPen(QPen(OUTLINE, 2.2))
            if done:
                rg = QRadialGradient(QPointF(x - 3, y - 4), rad * 1.6)
                rg.setColorAt(0, QColor("#fff6b0"))
                rg.setColorAt(1, QColor("#ffae00"))
                qp.setBrush(rg)
            else:
                qp.setBrush(QColor("#2a3278"))
            qp.drawEllipse(QPointF(x, y), rad, rad)
            eq = self.equities[i]
            if eq is not None:
                draw_outlined_text(qp, QRectF(x - 30, y - 30, 60, 16), f"{eq * 100:.0f}%", heavy_font(11),
                                   stroke=1.6, shadow=False,
                                   fill="#ffffff" if done else "#aab4ee")
            draw_outlined_text(qp, QRectF(x - 34, y + 13, 68, 18), self.NAMES[i], heavy_font(10),
                               stroke=1.6, shadow=False, fill="#ffd76a" if done else "#aab4ee")
        qp.end()


# ======================================================================= chips
class StatChip(QWidget):
    """Coin-style icon + caption + value."""

    def __init__(self, caption: str, symbol: str, color: str = "#2fb4ff", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.caption = caption
        self.symbol = symbol
        self.color = color
        self.value = "—"
        self.setFixedHeight(44)
        self.setMinimumWidth(80)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, v: str) -> None:
        self.value = v
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        body = r.adjusted(12, 4, 0, -4)
        qp.setPen(QPen(OUTLINE, 2))
        qp.setBrush(QColor(0, 0, 40, 120))
        qp.drawRoundedRect(body, body.height() / 2, body.height() / 2)
        d = r.height() - 4
        coin = QRectF(r.x(), r.y() + 2, d, d)
        rg = QRadialGradient(coin.center() - QPointF(d * 0.15, d * 0.2), d * 0.7)
        rg.setColorAt(0, QColor(self.color).lighter(160))
        rg.setColorAt(1, QColor(self.color).darker(120))
        qp.setBrush(rg)
        qp.drawEllipse(coin)
        draw_outlined_text(qp, coin, self.symbol, heavy_font(d * 0.42), stroke=1.6, shadow=False)
        tx = coin.right() + 6
        tr = QRectF(tx, body.y() + 1, body.right() - tx - 8, body.height() * 0.42)
        qp.setFont(heavy_font(9, QFont.Weight.Bold))
        qp.setPen(QColor("#aab4ee"))
        qp.drawText(tr, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.caption.upper())
        vr = QRectF(tx - 3, body.y() + body.height() * 0.38, body.right() - tx - 6, body.height() * 0.6)
        draw_outlined_text(qp, vr, self.value, heavy_font(14), stroke=1.8, shadow=False,
                           align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        qp.end()


# ======================================================================= bars
class ProbabilityBar(QWidget):
    """Animated glossy win / tie / lose bar with outlined labels."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(26)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._t = 1.0
        self.parts = (0.0, 0.0, 0.0)
        self._from = (0.0, 0.0, 0.0)
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(600)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._step)

    def _step(self, v) -> None:
        self._t = float(v)
        self.update()

    def set_values(self, win: float, tie: float, lose: float) -> None:
        self._from = self._current()
        self.parts = (win, tie, lose)
        self._anim.stop()
        self._anim.start()

    def _current(self) -> tuple[float, float, float]:
        return tuple(a + (b - a) * self._t for a, b in zip(self._from, self.parts))

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        qp.setPen(Qt.PenStyle.NoPen)
        qp.setBrush(OUTLINE)
        qp.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        inner = r.adjusted(2, 2, -2, -2)
        clip = QPainterPath()
        clip.addRoundedRect(inner, inner.height() / 2, inner.height() / 2)
        qp.setClipPath(clip)
        qp.fillRect(inner, QColor(0, 0, 40, 150))
        x = inner.x()
        cols = (("#9cf25c", "#2fa82a"), ("#ffe680", "#f0a400"), ("#ff8a8a", "#d92a3a"))
        parts = self._current()
        for frac, (c1, c2) in zip(parts, cols):
            w = inner.width() * frac
            if w <= 0.3:
                continue
            seg = QRectF(x, inner.y(), w, inner.height())
            g = QLinearGradient(seg.topLeft(), seg.bottomLeft())
            g.setColorAt(0, QColor(c1))
            g.setColorAt(1, QColor(c2))
            qp.fillRect(seg, g)
            if w > 36:
                draw_outlined_text(qp, seg, f"{frac * 100:.0f}%", heavy_font(11), stroke=1.6, shadow=False)
            x += w
        gloss = QRectF(inner.x() + 6, inner.y() + 2, inner.width() - 12, inner.height() * 0.32)
        qp.setBrush(QColor(255, 255, 255, 80))
        qp.drawRoundedRect(gloss, gloss.height() / 2, gloss.height() / 2)
        qp.end()


# ======================================================================= toast
class Toast(QWidget):
    """Floating message that drops in from the top of its parent and fades out."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.text = ""
        self.tone = "blue"
        self._y = 0.0
        self.hide()
        self._seq: QSequentialAnimationGroup | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._leave)

    def _gy(self) -> float:
        return self._y

    def _sy(self, v: float) -> None:
        self._y = v
        self.move(self.x(), int(v))

    ypos = Property(float, _gy, _sy)

    def show_message(self, text: str, tone: str = "blue", ms: int = 1800) -> None:
        self.text, self.tone = text, tone
        font = heavy_font(14)
        w = int(QFontMetricsF(font).horizontalAdvance(text) + 48)
        pw = self.parentWidget().width()
        w = min(w, pw - 24)
        self.resize(w, 40)
        self.move((pw - w) // 2, -44)
        self.show()
        self.raise_()
        anim = QPropertyAnimation(self, b"ypos", self)
        anim.setStartValue(-44.0)
        anim.setEndValue(118.0)
        anim.setDuration(380)
        anim.setEasingCurve(QEasingCurve.Type.OutBack)
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        self._timer.start(ms)
        self.update()

    def _leave(self) -> None:
        anim = QPropertyAnimation(self, b"ypos", self)
        anim.setStartValue(float(self.y()))
        anim.setEndValue(-48.0)
        anim.setDuration(260)
        anim.setEasingCurve(QEasingCurve.Type.InCubic)
        anim.finished.connect(self.hide)
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        top, bottom, lip = BUTTON_COLORS.get(self.tone, BUTTON_COLORS["blue"])
        face = glossy_rect(qp, QRectF(self.rect()).adjusted(1, 1, -1, -1), 16, top, bottom, lip, lip_h=4)
        draw_outlined_text(qp, face, self.text, heavy_font(14), stroke=2.0)
        qp.end()


# ======================================================================= stepper
class Stepper(QWidget):
    """Big − value + control (e.g. number of opponents)."""

    changed = Signal(int)

    def __init__(self, value: int = 1, lo: int = 1, hi: int = 9, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value, self.lo, self.hi = value, lo, hi
        self.setFixedHeight(40)
        self.setMinimumWidth(116)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def value(self) -> int:
        return self._value

    def setValue(self, v: int) -> None:  # noqa: N802
        v = max(self.lo, min(self.hi, int(v)))
        if v != self._value:
            self._value = v
            self.update()
            self.changed.emit(v)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        x = e.position().x()
        if x < self.height():
            self.setValue(self._value - 1)
        elif x > self.width() - self.height():
            self.setValue(self._value + 1)

    def wheelEvent(self, e) -> None:  # noqa: N802
        self.setValue(self._value + (1 if e.angleDelta().y() > 0 else -1))

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        h = r.height()
        mid = r.adjusted(h * 0.7, 4, -h * 0.7, -4)
        qp.setPen(QPen(OUTLINE, 2))
        qp.setBrush(QColor(0, 0, 40, 130))
        qp.drawRoundedRect(mid, 10, 10)
        draw_outlined_text(qp, mid, str(self._value), heavy_font(18), stroke=2, shadow=False)
        for i, (txt, enabled) in enumerate((("−", self._value > self.lo), ("+", self._value < self.hi))):
            br = QRectF(r.x() if i == 0 else r.right() - h, r.y(), h, h)
            col = BUTTON_COLORS["blue" if enabled else "gray"]
            face = glossy_rect(qp, br, 10, *col, lip_h=4)
            draw_outlined_text(qp, face, txt, heavy_font(20), stroke=2, shadow=False)
        qp.end()
