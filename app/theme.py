"""EFFE visual theme: palettes, Qt style sheet and icon tinting."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication


def resource_root() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


ICON_DIR = resource_root() / "assets" / "icons"


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    surface: str
    surface2: str
    border: str
    text: str
    text2: str
    accent: str
    accent_text: str
    success: str
    danger: str
    warning: str
    card_face: str
    card_red: str
    card_black: str
    grid_empty: str
    grid_pair: str
    grid_suited: str
    grid_off: str


DARK = Palette(
    name="dark", bg="#1c1c1e", surface="#2c2c2e", surface2="#3a3a3c", border="#3d3d41",
    text="#f5f5f7", text2="#98989f", accent="#0a84ff", accent_text="#ffffff",
    success="#30d158", danger="#ff453a", warning="#ffd60a",
    card_face="#f5f5f7", card_red="#e0302a", card_black="#1c1c1e",
    grid_empty="#2c2c2e", grid_pair="#34343a", grid_suited="#303036", grid_off="#2a2a2f",
)

LIGHT = Palette(
    name="light", bg="#f2f2f7", surface="#ffffff", surface2="#e5e5ea", border="#d8d8de",
    text="#1c1c1e", text2="#6e6e73", accent="#007aff", accent_text="#ffffff",
    success="#28a745", danger="#ff3b30", warning="#c69200",
    card_face="#ffffff", card_red="#d70015", card_black="#1c1c1e",
    grid_empty="#ffffff", grid_pair="#ececf1", grid_suited="#f4f4f8", grid_off="#fafafc",
)


def font_family() -> str:
    if sys.platform == "win32":
        return "Segoe UI Variable Text"
    if sys.platform == "darwin":
        return ".AppleSystemUIFont"
    return "Inter"


def build_qss(p: Palette) -> str:
    return f"""
* {{ color: {p.text}; font-size: 10pt; }}
QWidget#Root {{ background: {p.bg}; border: 1px solid {p.border}; }}
QWidget#Page, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {p.bg}; }}
QScrollArea {{ border: none; }}
QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-size: 15pt; font-weight: 600; }}
QLabel[role="section"] {{ color: {p.text2}; font-size: 8.5pt; font-weight: 600; letter-spacing: 0.6px; }}
QLabel[role="muted"] {{ color: {p.text2}; font-size: 9pt; }}
QLabel[role="big"] {{ font-size: 24pt; font-weight: 600; }}
QLabel[role="value"] {{ font-size: 12pt; font-weight: 600; }}
QLabel[role="danger"] {{ color: {p.danger}; }}
QLabel[role="success"] {{ color: {p.success}; }}
QFrame#Card {{ background: {p.surface}; border-radius: 12px; border: 1px solid {p.border}; }}
QWidget#TitleBar {{ background: {p.bg}; }}
QLabel#AppName {{ font-size: 12pt; font-weight: 700; letter-spacing: 3px; }}
QWidget#NavBar {{ background: {p.surface}; border-top: 1px solid {p.border}; }}
QToolButton#NavButton {{ background: transparent; border: none; color: {p.text2}; font-size: 7.5pt;
    padding: 4px 0px; border-radius: 8px; }}
QToolButton#NavButton:checked {{ color: {p.accent}; }}
QToolButton#NavButton:hover {{ background: {p.surface2}; }}
QToolButton#TitleButton {{ background: transparent; border: none; border-radius: 6px; padding: 3px; }}
QToolButton#TitleButton:hover {{ background: {p.surface2}; }}
QToolButton#TitleButton:checked {{ background: {p.surface2}; }}
QPushButton {{ background: {p.surface2}; border: none; border-radius: 8px; padding: 6px 12px; }}
QPushButton:hover {{ background: {p.border}; }}
QPushButton:disabled {{ color: {p.text2}; }}
QPushButton[kind="primary"] {{ background: {p.accent}; color: {p.accent_text}; font-weight: 600; }}
QPushButton[kind="primary"]:disabled {{ background: {p.surface2}; color: {p.text2}; }}
QPushButton[kind="danger"] {{ color: {p.danger}; }}
QPushButton[kind="seg"] {{ background: transparent; border-radius: 6px; padding: 4px 8px; color: {p.text2}; }}
QPushButton[kind="seg"]:checked {{ background: {p.surface}; color: {p.text}; font-weight: 600; }}
QWidget#Segmented {{ background: {p.surface2}; border-radius: 8px; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QDateEdit {{
    background: {p.surface}; border: 1px solid {p.border}; border-radius: 7px; padding: 4px 6px;
    selection-background-color: {p.accent}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{
    border: 1px solid {p.accent}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {p.surface}; border: 1px solid {p.border};
    selection-background-color: {p.accent}; selection-color: {p.accent_text}; outline: none; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0px; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 30px; height: 18px; border-radius: 9px; background: {p.surface2}; }}
QCheckBox::indicator:checked {{ background: {p.success}; }}
QProgressBar {{ background: {p.surface2}; border: none; border-radius: 3px; height: 6px; max-height: 6px;
    text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {p.accent}; border-radius: 3px; }}
QSlider::groove:horizontal {{ height: 4px; background: {p.surface2}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {p.accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: #ffffff; border: 1px solid {p.border}; width: 16px; height: 16px;
    margin: -7px 0; border-radius: 8px; }}
QTableWidget {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 8px;
    gridline-color: {p.border}; alternate-background-color: {p.bg}; }}
QTableWidget::item:selected {{ background: {p.accent}; color: {p.accent_text}; }}
QHeaderView::section {{ background: {p.surface2}; border: none; padding: 4px; font-size: 8.5pt;
    color: {p.text2}; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.surface2}; border-radius: 3px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p.surface2}; border-radius: 3px; min-width: 24px; }}
QToolTip {{ background: {p.surface}; color: {p.text}; border: 1px solid {p.border}; padding: 4px; }}
QDialog {{ background: {p.bg}; }}
QMenu {{ background: {p.surface}; border: 1px solid {p.border}; padding: 4px; }}
QMenu::item {{ padding: 5px 14px; border-radius: 5px; }}
QMenu::item:selected {{ background: {p.accent}; color: {p.accent_text}; }}
"""


class ThemeManager:
    """Holds the active palette and applies it to the application."""

    _current: Palette = DARK

    @classmethod
    def current(cls) -> Palette:
        return cls._current

    @classmethod
    def resolve(cls, mode: str) -> Palette:
        if mode == "light":
            return LIGHT
        if mode == "dark":
            return DARK
        app = QApplication.instance()
        if app is not None:
            scheme = app.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Light:
                return LIGHT
        return DARK

    @classmethod
    def apply(cls, app: QApplication, mode: str) -> Palette:
        p = cls.resolve(mode)
        cls._current = p
        app.setStyle("Fusion")
        font = QFont(font_family())
        font.setPointSizeF(10)
        app.setFont(font)
        pal = QPalette()
        pal.setColor(QPalette.ColorRole.Window, QColor(p.bg))
        pal.setColor(QPalette.ColorRole.Base, QColor(p.surface))
        pal.setColor(QPalette.ColorRole.Text, QColor(p.text))
        pal.setColor(QPalette.ColorRole.WindowText, QColor(p.text))
        pal.setColor(QPalette.ColorRole.Button, QColor(p.surface2))
        pal.setColor(QPalette.ColorRole.ButtonText, QColor(p.text))
        pal.setColor(QPalette.ColorRole.Highlight, QColor(p.accent))
        pal.setColor(QPalette.ColorRole.HighlightedText, QColor(p.accent_text))
        pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(p.text2))
        app.setPalette(pal)
        app.setStyleSheet(build_qss(p))
        return p


_icon_cache: dict[tuple[str, str, int], QIcon] = {}


def icon(name: str, color: str | None = None, size: int = 22) -> QIcon:
    """Load an SVG icon from ``assets/icons`` tinted with ``color``."""
    color = color or ThemeManager.current().text
    key = (name, color, size)
    if key in _icon_cache:
        return _icon_cache[key]
    path = ICON_DIR / f"{name}.svg"
    data = path.read_text(encoding="utf-8").replace("currentColor", color) if path.exists() else ""
    renderer = QSvgRenderer(QByteArray(data.encode("utf-8")))
    ic = QIcon()
    for scale in (1, 2):
        pm = QPixmap(QSize(size * scale, size * scale))
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        renderer.render(painter)
        painter.end()
        pm.setDevicePixelRatio(scale)
        ic.addPixmap(pm)
    _icon_cache[key] = ic
    return ic


def nav_icon(name: str, size: int = 22) -> QIcon:
    """Icon with normal (secondary) and checked (accent) states."""
    p = ThemeManager.current()
    ic = QIcon()
    for mode_color, state in ((p.text2, QIcon.State.Off), (p.accent, QIcon.State.On)):
        src = icon(name, mode_color, size)
        for s in (size, size * 2):
            ic.addPixmap(src.pixmap(QSize(s, s)), QIcon.Mode.Normal, state)
    return ic


def clear_icon_cache() -> None:
    _icon_cache.clear()
