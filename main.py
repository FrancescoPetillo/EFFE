"""EFFE — Poker Analysis & Study Software.  Entry point."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    from PySide6.QtCore import QLocale, Qt
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtWidgets import QApplication

    from app import __version__
    from app.studio.context import StudioContext
    from app.studio.theme import font as studio_font
    from app.studio.window import StudioWindow
    from app.theme import resource_root

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QLocale.setDefault(QLocale(QLocale.Language.Italian, QLocale.Country.Italy))
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("EFFE")
    app.setOrganizationName("EFFE")
    app.setApplicationVersion(__version__)
    ico = resource_root() / "assets" / "icons" / "effe.ico"
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("EFFE.PokerStudy")
        except Exception:
            pass

    app.setStyle("Fusion")
    app.setFont(studio_font(10))
    ctx = StudioContext()
    win = StudioWindow(ctx)          # the classic compact tools stay available from its "Strumenti" menu
    win.show()
    code = app.exec()
    ctx.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
