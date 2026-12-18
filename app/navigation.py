"""Bottom tab bar in mobile-game style: the selected tab is raised, larger and
glowing; the highlight slides between tabs with an animation."""

from __future__ import annotations

from PySide6.QtCore import Property, QByteArray, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.components.game import OUTLINE, draw_outlined_text, glossy_rect, heavy_font
from app.theme import ICON_DIR, ThemeManager

TABS = [
    ("table", "Tavolo"),
    ("hand", "Mano"),
    ("equity", "Equity"),
    ("odds", "Odds"),
    ("range", "Range"),
    ("sessions", "Storico"),
    ("vision", "Vision"),
]

_pix_cache: dict[tuple[str, int, bool], QPixmap] = {}


def game_icon(name: str, size: int, dim: bool = False) -> QPixmap:
    key = (name, size, dim)
    if key in _pix_cache:
        return _pix_cache[key]
    path = ICON_DIR / "game" / f"{name}.svg"
    pm = QPixmap(QSize(size * 2, size * 2))
    pm.fill(Qt.GlobalColor.transparent)
    if path.exists():
        r = QSvgRenderer(QByteArray(path.read_bytes()))
        qp = QPainter(pm)
        r.render(qp)
        if dim:
            qp.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
            qp.fillRect(pm.rect(), QColor(40, 50, 110, 120))
        qp.end()
    pm.setDevicePixelRatio(2)
    _pix_cache[key] = pm
    return pm


class NavBar(QWidget):
    selected = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("NavBar")
        self.setFixedHeight(70)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.current = 0
        self._pos = 0.0          # animated highlight position (tab index, float)
        self._hover = -1
        self._anim = QPropertyAnimation(self, b"hpos", self)
        self._anim.setDuration(320)
        self._anim.setEasingCurve(QEasingCurve.Type.OutBack)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _gp(self) -> float:
        return self._pos

    def _spos(self, v: float) -> None:
        self._pos = v
        self.update()

    hpos = Property(float, _gp, _spos)

    def refresh_icons(self) -> None:
        _pix_cache.clear()
        self.update()

    def set_current(self, i: int) -> None:
        self.current = i
        if i < 0:
            self.update()
            return
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(float(i))
        self._anim.start()

    def _tab_at(self, x: float) -> int:
        w = self.width() / len(TABS)
        return max(0, min(len(TABS) - 1, int(x // w)))

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        h = self._tab_at(e.position().x())
        if h != self._hover:
            self._hover = h
            self.update()

    def leaveEvent(self, _e) -> None:  # noqa: N802
        self._hover = -1
        self.update()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            i = self._tab_at(e.position().x())
            self.set_current(i)
            self.selected.emit(i)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = ThemeManager.current()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        full = QRectF(self.rect())
        bar = full.adjusted(2, 12, -2, -2)
        # bar body
        qp.setPen(Qt.PenStyle.NoPen)
        qp.setBrush(OUTLINE)
        qp.drawRoundedRect(bar, 20, 20)
        body = bar.adjusted(2, 2, -2, -2)
        g = QLinearGradient(body.topLeft(), body.bottomLeft())
        g.setColorAt(0, QColor(p.nav_top))
        g.setColorAt(1, QColor(p.nav_bottom))
        qp.setBrush(g)
        qp.drawRoundedRect(body, 18, 18)
        qp.setBrush(QColor(255, 255, 255, 40))
        qp.drawRoundedRect(QRectF(body.x() + 6, body.y() + 2, body.width() - 12, 6), 3, 3)
        n = len(TABS)
        w = full.width() / n
        # separators
        qp.setPen(QPen(QColor(0, 0, 0, 60), 1))
        for i in range(1, n):
            x = i * w
            qp.drawLine(int(x), int(body.y() + 10), int(x), int(body.bottom() - 10))
        # sliding raised tab
        if self.current >= 0:
            hx = self._pos * w
            tab = QRectF(hx + 1, full.y() + 1, w - 2, full.height() - 4)
            glossy_rect(qp, tab, 14, "#7fe0ff", "#2a86f0", "#174f9e", lip_h=4)
        for i, (name, text) in enumerate(TABS):
            cx = i * w + w / 2
            active = i == self.current
            closeness = max(0.0, 1.0 - abs(self._pos - i)) if self.current >= 0 else 0.0
            size = int(26 + 8 * closeness)
            lift = 10 * closeness + (2 if i == self._hover and not active else 0)
            iy = bar.y() + 8 - lift
            pm = game_icon(name, size, dim=not active and i != self._hover)
            qp.drawPixmap(int(cx - size / 2), int(iy), pm)
            if active or closeness > 0.5:
                draw_outlined_text(qp, QRectF(i * w, full.bottom() - 22, w, 16), text, heavy_font(10.5),
                                   stroke=1.8, shadow=False)
            else:
                qp.setFont(heavy_font(9.5))
                qp.setPen(QColor(p.text2))
                qp.drawText(QRectF(i * w, full.bottom() - 21, w, 15), Qt.AlignmentFlag.AlignCenter, text)
        qp.end()
