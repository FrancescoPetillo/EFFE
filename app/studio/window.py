"""Studio main window: top navigation bar and one page per module."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import QGraphicsOpacityEffect, QLabel, QMenu, QPushButton, QStackedWidget, QWidget

from app import __version__

from . import icons, theme as T
from .context import StudioContext
from .widgets import btn, hbox, lbl, vbox

NAV = [("home", "Home"), ("study", "Study"), ("solutions", "Solutions"), ("reports", "Reports"),
       ("trainer", "Trainer"), ("ranges", "Ranges"), ("drills", "Drills"), ("uploads", "Uploads"),
       ("hands", "Hands"), ("coaching", "Coaching")]
CLASSIC_TOOLS = [("Tavolo e lettura dello schermo", 0), ("Calcolatore di equity", 2), ("Odds e outs", 3),
                 ("Sessioni e bankroll", 5), ("Vision: calibrazione", 6), ("Impostazioni strumenti", 7)]


def _page_classes() -> dict:
    from .coaching_page import CoachingPage
    from .drills_page import DrillsPage
    from .hands_page import HandsPage
    from .home import HomePage
    from .ranges_page import RangesPage
    from .reports_page import ReportsPage
    from .solutions_page import SolutionsPage
    from .study_page import StudyPage
    from .trainer_page import TrainerPage
    from .uploads_page import UploadsPage

    return {"home": HomePage, "study": StudyPage, "solutions": SolutionsPage, "reports": ReportsPage,
            "trainer": TrainerPage, "ranges": RangesPage, "drills": DrillsPage, "uploads": UploadsPage,
            "hands": HandsPage, "coaching": CoachingPage}


class StudioWindow(QWidget):
    def __init__(self, ctx: StudioContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.setObjectName("StudioRoot")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowTitle("EFFE — Poker Study")
        self.setStyleSheet(T.build_qss())
        self.setMinimumSize(1120, 680)
        self.resize(1320, 800)
        self.classic = None

        bar = QWidget()
        bar.setObjectName("TopBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar.setFixedHeight(50)
        logo = QLabel("EFFE")
        logo.setStyleSheet(f"font-size: 14pt; font-weight: 800; letter-spacing: 2px; color: {T.TEXT};")
        self.nav_buttons: dict[str, QPushButton] = {}
        row = hbox(logo, 14, spacing=2, margins=(18, 0, 14, 0))
        for i, (key, title) in enumerate(NAV):
            b = btn(title, lambda k=key: self.show_module(k), "nav", tip=f"Ctrl+{(i + 1) % 10}")
            b.setCheckable(True)
            b.setIcon(icons.icon(key, T.MODULE_COLORS.get(key, T.TEXT), 16))
            self.nav_buttons[key] = b
            row.addWidget(b)
            QShortcut(QKeySequence(f"Ctrl+{(i + 1) % 10}"), self, activated=lambda k=key: self.show_module(k))
        row.addStretch(1)
        tools = btn("Strumenti", None, "nav", tip="Strumenti classici di EFFE (finestra compatta)")
        tools.setIcon(icons.icon("tools", T.TEXT2, 16))
        menu = QMenu(tools)
        for title, index in CLASSIC_TOOLS:
            act = QAction(title, menu)
            act.triggered.connect(lambda _=False, i=index: self.open_classic(i))
            menu.addAction(act)
        tools.setMenu(menu)
        row.addWidget(tools)
        row.addWidget(lbl(f"v{__version__}", "tiny"))
        bar.setLayout(row)

        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        for key, cls in _page_classes().items():
            page = cls(ctx)
            self.pages[key] = page
            self.stack.addWidget(page)
        self.setLayout(vbox(bar, (self.stack, 1), spacing=0))
        ctx.navigate.connect(self.show_module)
        self.show_module("home")

    def show_module(self, key: str, payload=None) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        for k, b in self.nav_buttons.items():
            b.setChecked(k == key)
        if self.stack.currentWidget() is not page:
            self.stack.setCurrentWidget(page)
            self._fade(page)
        if payload is not None:
            page.open_payload(payload)

    @property
    def current(self) -> str:
        w = self.stack.currentWidget()
        return next(k for k, p in self.pages.items() if p is w)

    def _fade(self, w: QWidget) -> None:
        eff = QGraphicsOpacityEffect(w)
        w.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", w)
        anim.setDuration(140)
        anim.setStartValue(0.55)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda: w.setGraphicsEffect(None))
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def open_classic(self, index: int = 0) -> None:
        """Open the classic compact window (kept as it was) on one of its tools."""
        from PySide6.QtWidgets import QApplication

        from app.theme import ThemeManager
        from app.window import MainWindow

        if self.classic is None:
            self.classic = MainWindow(self.ctx.app)
            ThemeManager.apply(QApplication.instance(), self.ctx.app.get("theme", "dark"), scope=self.classic)
        self.classic.show_page(index)
        self.classic.show()
        self.classic.raise_()
        self.classic.activateWindow()

    def closeEvent(self, e) -> None:  # noqa: N802
        from app.theme import ThemeManager

        for page in self.pages.values():
            page.shutdown()
        if self.classic is not None:
            self.classic.close()
            ThemeManager.release_scope()
        super().closeEvent(e)
