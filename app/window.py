"""EFFE main window: compact, frameless, draggable, resizable, always-on-top."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QApplication, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QSizeGrip, QStackedWidget, QToolButton,
    QVBoxLayout, QWidget,
)

from app.components.common import GameTitle
from app.components.game import Toast
from app.navigation import TABS, NavBar
from app.pages.analyzer import AnalyzerPage
from app.pages.equity import EquityPage
from app.pages.odds import OddsPage
from app.pages.ranges import RangesPage
from app.pages.sessions import SessionsPage
from app.pages.settings import SettingsPage
from app.pages.table import TablePage
from app.pages.vision import VisionPage
from app.state import AppContext
from app.theme import ThemeManager, clear_icon_cache, icon

DEFAULT_SIZE = QSize(400, 760)
EDGE = 6
RADIUS = 22.0


class TitleBar(QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__(window)
        self.win = window
        self.setObjectName("TitleBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(46)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 6, 8, 2)
        lay.setSpacing(2)
        self.back = self._btn("back", "Indietro", window.go_back)
        self.back.hide()
        lay.addWidget(self.back)
        name = GameTitle("EFFE", 16)
        name.setObjectName("AppName")
        lay.addWidget(name)
        lay.addStretch(1)
        self.pin = self._btn("pin", "Sempre in primo piano", None)
        self.pin.setCheckable(True)
        self.pin.toggled.connect(window.set_on_top)
        self.theme = self._btn("sun", "Tema chiaro/scuro", window.toggle_theme)
        self.settings = self._btn("settings", "Impostazioni", window.open_settings)
        self.minimize = self._btn("minimize", "Riduci a icona", window.showMinimized)
        self.close = self._btn("close", "Chiudi", window.close)
        for b in (self.pin, self.theme, self.settings, self.minimize, self.close):
            lay.addWidget(b)

    def _btn(self, ic: str, tip: str, slot) -> QToolButton:
        b = QToolButton()
        b.setObjectName("TitleButton")
        b.setProperty("icon_name", ic)
        b.setIcon(icon(ic, ThemeManager.current().on_bg, size=16))
        b.setIconSize(QSize(16, 16))
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        if slot:
            b.clicked.connect(slot)
        return b

    def refresh_icons(self) -> None:
        dark = ThemeManager.current().name == "dark"
        self.theme.setProperty("icon_name", "sun" if dark else "moon")
        for b in (self.back, self.pin, self.theme, self.settings, self.minimize, self.close):
            b.setIcon(icon(b.property("icon_name"), ThemeManager.current().on_bg, size=16))

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            handle = self.win.windowHandle()
            if handle is not None and handle.startSystemMove():
                return
            self._drag = e.globalPosition().toPoint() - self.win.frameGeometry().topLeft()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        drag = getattr(self, "_drag", None)
        if drag is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.win.move(e.globalPosition().toPoint() - drag)

    def mouseReleaseEvent(self, _e) -> None:  # noqa: N802
        self._drag = None

    def mouseDoubleClickEvent(self, _e) -> None:  # noqa: N802
        self.win.resize(DEFAULT_SIZE)


class MainWindow(QWidget):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.ctx = ctx
        self.setWindowTitle("EFFE")
        self.setObjectName("Root")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(360, 520)
        self.setMouseTracking(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(2, 2, 2, 2)
        root.setSpacing(0)
        self.title = TitleBar(self)
        root.addWidget(self.title)

        self.stack = QStackedWidget()
        self.table_page = TablePage(ctx)
        self.pages = [self.table_page, AnalyzerPage(ctx), EquityPage(ctx), OddsPage(ctx), RangesPage(ctx),
                      SessionsPage(ctx), VisionPage(ctx)]
        for p in self.pages:
            self.stack.addWidget(p)
        self.settings_page = SettingsPage(ctx)
        self.stack.addWidget(self.settings_page)
        root.addWidget(self.stack, 1)

        self.nav = NavBar()
        nav_row = QHBoxLayout()
        nav_row.setContentsMargins(10, 6, 10, 0)
        nav_row.addWidget(self.nav)
        root.addLayout(nav_row)
        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 0, 0, 0)
        grip_row.addStretch(1)
        self.grip = QSizeGrip(self)
        self.grip.setFixedSize(12, 12)
        grip_row.addWidget(self.grip, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        root.addLayout(grip_row)
        root.setStretch(root.count() - 1, 0)

        self.nav.selected.connect(self.show_page)
        self.settings_page.theme_selected.connect(self.apply_theme)
        self.settings_page.on_top_toggled.connect(self.set_on_top)
        ctx.send_range_to_equity.connect(lambda _t: self.show_page(2))

        self.toast = Toast(self)
        self._restore()

    # ------------------------------------------------------------ pages
    def show_page(self, index: int) -> None:
        if index < 0 or index >= self.stack.count():
            return
        target = self.stack.widget(index)
        self.stack.setCurrentWidget(target)
        self.nav.set_current(index if index < len(TABS) else -1)
        self.title.back.setVisible(target is self.settings_page)
        if index < len(TABS):
            self.ctx.set("last_page", index)
        self._fade(target)

    def _fade(self, w: QWidget) -> None:
        start = w.pos()
        slide = QPropertyAnimation(w, b"pos", w)
        slide.setDuration(260)
        slide.setStartValue(start + QPoint(0, 26))
        slide.setEndValue(start)
        slide.setEasingCurve(QEasingCurve.Type.OutBack)
        slide.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        eff = QGraphicsOpacityEffect(w)
        w.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", w)
        anim.setDuration(200)
        anim.setStartValue(0.35)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda: w.setGraphicsEffect(None))
        anim.start()

    def open_settings(self) -> None:
        if self.stack.currentWidget() is self.settings_page:
            self.go_back()
        else:
            self.show_page(self.stack.indexOf(self.settings_page))

    def go_back(self) -> None:
        self.show_page(self.ctx.get("last_page", 0))

    # ------------------------------------------------------------ theme
    def apply_theme(self, mode: str) -> None:
        self.ctx.set("theme", mode)
        clear_icon_cache()
        ThemeManager.apply(QApplication.instance(), mode)
        self.title.refresh_icons()
        self.nav.refresh_icons()
        self.update()
        for w in self.findChildren(QWidget):
            w.update()
        sessions = self.pages[5]
        if sessions.plot is not None:
            sessions.refresh_stats()
        self.ctx.theme_changed.emit(mode)

    def toggle_theme(self) -> None:
        mode = "light" if ThemeManager.current().name == "dark" else "dark"
        self.settings_page.theme.set_index(1 if mode == "light" else 2)
        self.apply_theme(mode)

    # ------------------------------------------------------------ window
    def set_on_top(self, on: bool) -> None:
        self.ctx.set("always_on_top", on)
        for w in (self.title.pin, self.settings_page.on_top):
            w.blockSignals(True)
            w.setChecked(on)
            w.blockSignals(False)
        if bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) != on:
            visible = self.isVisible()
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
            if visible:
                self.show()

    def _restore(self) -> None:
        geo = self.ctx.settings.value("geometry")
        if isinstance(geo, QByteArray) and not geo.isEmpty():
            self.restoreGeometry(geo)
            if self.width() < DEFAULT_SIZE.width() or self.height() < 640:
                self.resize(max(self.width(), DEFAULT_SIZE.width()), max(self.height(), DEFAULT_SIZE.height()))
        else:
            self.resize(DEFAULT_SIZE)
            scr = QApplication.primaryScreen()
            if scr:
                g = scr.availableGeometry()
                self.move(g.right() - DEFAULT_SIZE.width() - 40, g.top() + 60)
        self.set_on_top(self.ctx.get("always_on_top", True))
        self.title.refresh_icons()
        self.show_page(self.ctx.get("last_page", 0))

    def closeEvent(self, e) -> None:  # noqa: N802
        self.ctx.settings.setValue("geometry", self.saveGeometry())
        self.table_page.shutdown()
        for p in self.pages:
            for runner in (getattr(p, "runner", None), getattr(p, "outs_runner", None), getattr(p, "scan_runner", None)):
                if runner is not None and runner.running:
                    runner.cancel()
                    runner.wait(3000)
        self.ctx.settings.sync()
        super().closeEvent(e)

    # ------------------------------------------------------------ background
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = ThemeManager.current()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        shape = QPainterPath()
        shape.addRoundedRect(r, RADIUS, RADIUS)
        qp.setClipPath(shape)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0.0, QColor(p.bg_top))
        g.setColorAt(0.55, QColor(p.bg))
        g.setColorAt(1.0, QColor(p.bg_bottom))
        qp.fillRect(r, g)
        for cx, cy, rad, col, alpha in ((0.05, 0.02, 0.75, p.glow1, 70), (1.0, 0.55, 0.7, p.glow2, 60),
                                        (0.2, 1.0, 0.6, p.glow1, 40)):
            c = QPointF(r.width() * cx, r.height() * cy)
            radius = max(r.width(), r.height()) * rad * 0.6
            rg = QRadialGradient(c, radius)
            col1 = QColor(col)
            col1.setAlpha(alpha)
            col2 = QColor(col)
            col2.setAlpha(0)
            rg.setColorAt(0.0, col1)
            rg.setColorAt(1.0, col2)
            qp.fillRect(r, rg)
        # diagonal light stripes (game-menu texture)
        qp.save()
        qp.setPen(QPen(QColor(255, 255, 255, 13), 18))
        x = r.x() - r.height()
        while x < r.right():
            qp.drawLine(QPointF(x, r.bottom()), QPointF(x + r.height(), r.y()))
            x += 56
        qp.restore()
        for sx, sy, sr in ((0.12, 0.08, 2.2), (0.86, 0.14, 1.6), (0.7, 0.42, 1.4), (0.08, 0.6, 1.8),
                           (0.92, 0.78, 2.0), (0.35, 0.9, 1.5)):
            pt = QPointF(r.width() * sx, r.height() * sy)
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(QColor(255, 255, 255, 90))
            qp.drawEllipse(pt, sr, sr)
        # glossy top sheen
        sheen = QLinearGradient(r.topLeft(), QPointF(r.x(), r.y() + 90))
        sheen.setColorAt(0.0, QColor(255, 255, 255, 45))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        qp.fillRect(QRectF(r.x(), r.y(), r.width(), 90), sheen)
        qp.setClipping(False)
        qp.setBrush(Qt.BrushStyle.NoBrush)
        qp.setPen(QPen(QColor(255, 255, 255, 70), 1))
        qp.drawPath(shape)
        qp.end()

    # frameless edge resizing
    def _edges(self, pos: QPoint) -> Qt.Edge:
        edges = Qt.Edge(0)
        if pos.x() <= EDGE:
            edges |= Qt.Edge.LeftEdge
        if pos.x() >= self.width() - EDGE:
            edges |= Qt.Edge.RightEdge
        if pos.y() >= self.height() - EDGE:
            edges |= Qt.Edge.BottomEdge
        if pos.y() <= 3:
            edges |= Qt.Edge.TopEdge
        return edges

    def mousePressEvent(self, e) -> None:  # noqa: N802
        edges = self._edges(e.position().toPoint())
        if edges and e.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            self.windowHandle().startSystemResize(edges)
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        edges = self._edges(e.position().toPoint())
        L, R, B, T = Qt.Edge.LeftEdge, Qt.Edge.RightEdge, Qt.Edge.BottomEdge, Qt.Edge.TopEdge
        if edges in (L | B, R | T):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif edges in (R | B, L | T):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif edges & (L | R):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif edges & (B | T):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(e)
