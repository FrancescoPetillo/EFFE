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
    # "game" look: window gradient, glows, frosted glass layers
    bg_top: str = "#2a3a8f"
    bg_bottom: str = "#120e33"
    glow1: str = "#3ad1ff"
    glow2: str = "#c04dff"
    glass_top: str = "rgba(255,255,255,0.15)"
    glass_bottom: str = "rgba(255,255,255,0.06)"
    glass_edge: str = "rgba(255,255,255,0.20)"
    glass_shade: str = "rgba(0,0,0,0.35)"
    input_bg: str = "rgba(6,8,40,0.45)"
    nav_bg: str = "rgba(20,24,80,0.72)"
    section: str = "#ffd76a"
    on_bg: str = "#ffffff"
    title_top: str = "#fff6b0"
    title_bottom: str = "#ffb700"
    title_stroke: str = "#2a1660"
    outline: str = "#0b1238"
    nav_top: str = "#3b4fc4"
    nav_bottom: str = "#1d2774"
    panel_top: str = "#3a52c9"
    panel_bottom: str = "#25348f"


DARK = Palette(
    name="dark", bg="#1c2a7a", surface="#26328a", surface2="#3243a8", border="#4a5cc8",
    text="#ffffff", text2="#aab4ee", accent="#2fb4ff", accent_text="#ffffff",
    success="#5ee04a", danger="#ff4d5e", warning="#ffc93c",
    card_face="#fffdf7", card_red="#e5243b", card_black="#1d1f3a",
    grid_empty="#2a3278", grid_pair="#3a43a0", grid_suited="#313a8c", grid_off="#29316f",
    bg_top="#2f6bff", bg_bottom="#140f4a", glow1="#46e0ff", glow2="#d05bff",
    glass_top="rgba(70,96,230,0.92)", glass_bottom="rgba(36,52,150,0.92)",
    glass_edge="rgba(150,180,255,0.55)", glass_shade="rgba(5,10,45,0.85)",
    input_bg="rgba(8,12,50,0.55)",
)

LIGHT = Palette(
    name="light", bg="#3aa0f0", surface="#ffffff", surface2="#e4eeff", border="#c5d6f5",
    text="#14204a", text2="#5a6690", accent="#1e8fff", accent_text="#ffffff",
    success="#2fb51f", danger="#f03a4b", warning="#f5a300",
    card_face="#ffffff", card_red="#d70f2b", card_black="#14204a",
    grid_empty="#ffffff", grid_pair="#dfe9ff", grid_suited="#eef4ff", grid_off="#f7faff",
    bg_top="#72dcff", bg_bottom="#3150d8", glow1="#ffffff", glow2="#ff8ae2",
    glass_top="rgba(255,255,255,0.94)", glass_bottom="rgba(240,246,255,0.84)",
    glass_edge="rgba(255,255,255,0.95)", glass_shade="rgba(20,40,120,0.30)",
    input_bg="rgba(255,255,255,0.96)", nav_bg="rgba(255,255,255,0.86)", section="#2a5bd7",
    title_stroke="#1b2f86", nav_top="#ffffff", nav_bottom="#cfe0ff", panel_top="#ffffff", panel_bottom="#e3eeff",
)


def font_family() -> str:
    if sys.platform == "win32":
        return "Segoe UI Variable Text"
    if sys.platform == "darwin":
        return ".AppleSystemUIFont"
    return "Inter"


def display_family() -> str:
    """Heavier display face for titles and numbers."""
    if sys.platform == "win32":
        return "Segoe UI Variable Display"
    return font_family()


# 3D "candy" buttons: (top, bottom, lip, text)
CANDY = {
    "default": ("#5cc8ff", "#2a86f0", "#1a56a8", "#ffffff"),
    "primary": ("#93f25e", "#3fb52a", "#27801a", "#ffffff"),
    "danger": ("#ff8a8a", "#e8323f", "#9e1d29", "#ffffff"),
    "gold": ("#ffe680", "#ffb300", "#b87000", "#4a2600"),
}


def _candy(selector: str, colors: tuple[str, str, str, str]) -> str:
    top, bottom, lip, txt = colors
    grad = f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {top}, stop:0.5 {bottom}, stop:1 {bottom})"
    hover = f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffffff, stop:0.12 {top}, stop:1 {bottom})"
    return f"""
{selector} {{ background: {grad}; color: {txt}; border: 2px solid #0b1238; border-bottom: 5px solid {lip};
    border-radius: 12px; padding: 6px 14px 5px 14px; font-weight: 800; }}
{selector}:hover {{ background: {hover}; }}
{selector}:pressed {{ border-bottom: 1px solid {lip}; padding-top: 9px; }}
"""


def build_qss(p: Palette) -> str:
    glass = (f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p.glass_top}, stop:1 {p.glass_bottom})")
    disp = display_family()
    candy = "".join([
        _candy("QPushButton", CANDY["default"]),
        _candy('QPushButton[kind="primary"]', CANDY["primary"]),
        _candy('QPushButton[kind="danger"]', CANDY["danger"]),
        _candy('QPushButton[kind="gold"]', CANDY["gold"]),
    ])
    return f"""
* {{ color: {p.text}; font-size: 10pt; }}
QWidget#Root {{ background: transparent; }}
QWidget#Page, QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget,
QStackedWidget {{ background: transparent; }}
QScrollArea {{ border: none; }}
QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-family: "{disp}"; font-size: 19pt; font-weight: 900; }}
QLabel#AppName {{ font-size: 17pt; }}
QLabel[role="section"] {{ color: {p.section}; font-size: 8.5pt; font-weight: 900; letter-spacing: 1.4px; }}
QLabel[role="muted"] {{ color: {p.text2}; font-size: 9pt; }}
QLabel[role="big"] {{ font-family: "{disp}"; font-size: 26pt; font-weight: 900; }}
QLabel[role="value"] {{ font-family: "{disp}"; font-size: 13pt; font-weight: 800; }}
QLabel[role="danger"] {{ color: {p.danger}; font-weight: 700; }}
QLabel[role="success"] {{ color: {p.success}; font-weight: 800; }}
QLabel[role="warning"] {{ color: {p.warning}; font-weight: 800; }}
QFrame#Card {{ background: {glass}; border-radius: 18px; border: 2px solid {p.outline};
    border-bottom: 5px solid {p.outline}; }}
QFrame#Panel {{ background: transparent; border: none; }}
QFrame#Tile {{ background: {p.input_bg}; border-radius: 14px; border: 1px solid {p.glass_edge};
    border-top: 2px solid {p.glass_shade}; }}
QWidget#TitleBar {{ background: transparent; }}
QWidget#NavBar {{ background: {p.nav_bg}; border-radius: 24px; border: 1px solid {p.glass_edge};
    border-bottom: 3px solid {p.glass_shade}; }}
QToolButton#NavButton {{ background: transparent; border: none; color: {p.text2}; font-size: 7.5pt;
    font-weight: 700; padding: 4px 0px 3px 0px; border-radius: 16px; }}
QToolButton#NavButton:hover {{ background: {p.glass_bottom}; }}
QToolButton#NavButton:checked {{ color: #ffffff; border: 1px solid #1a56a8; border-bottom: 3px solid #1a56a8;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #6fd3ff, stop:0.55 #2a86f0, stop:1 #2a86f0); }}
QToolButton#TitleButton {{ background: transparent; border: none; border-radius: 12px; padding: 4px; }}
QToolButton#TitleButton:hover {{ background: rgba(255,255,255,0.22); }}
QToolButton#TitleButton:checked {{ background: rgba(255,255,255,0.28); }}
{candy}
QPushButton:disabled, QPushButton[kind="primary"]:disabled, QPushButton[kind="danger"]:disabled {{
    background: rgba(140,150,190,0.45); color: rgba(255,255,255,0.65); border: 1px solid rgba(60,70,120,0.5);
    border-bottom: 4px solid rgba(60,70,120,0.5); }}
QPushButton[kind="seg"] {{ background: transparent; border: none; border-radius: 10px; padding: 5px 8px;
    color: {p.text2}; font-weight: 700; }}
QPushButton[kind="seg"]:hover {{ background: {p.glass_bottom}; }}
QPushButton[kind="seg"]:pressed {{ padding-top: 5px; border: none; }}
QPushButton[kind="seg"]:checked {{ color: #4a2600; font-weight: 800; border: 1px solid #b87000;
    border-bottom: 3px solid #b87000;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fff1a6, stop:0.5 #ffc21a, stop:1 #ffb300); }}
QWidget#Segmented {{ background: {p.input_bg}; border-radius: 13px; border: 1px solid {p.glass_edge}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QDateEdit {{
    background: {p.input_bg}; border: 1px solid {p.glass_edge}; border-top: 2px solid {p.glass_shade};
    border-radius: 10px; padding: 5px 8px; selection-background-color: {p.accent}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{
    border: 2px solid {p.accent}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 8px;
    selection-background-color: {p.accent}; selection-color: {p.accent_text}; outline: none; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0px; }}
QCheckBox {{ spacing: 10px; font-weight: 600; }}
QCheckBox::indicator {{ width: 46px; height: 28px; image: url("{ICON_DIR.as_posix()}/toggle_off.svg"); }}
QCheckBox::indicator:checked {{ image: url("{ICON_DIR.as_posix()}/toggle_on.svg"); }}
QProgressBar {{ background: {p.input_bg}; border: 1px solid {p.glass_edge}; border-radius: 5px;
    height: 10px; max-height: 10px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ border-radius: 4px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fff1a6, stop:0.5 #ffc21a, stop:1 #ff9500); }}
QSlider::groove:horizontal {{ height: 8px; background: {p.input_bg}; border-radius: 4px; }}
QSlider::sub-page:horizontal {{ border-radius: 4px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #6fd3ff, stop:1 #2a86f0); }}
QSlider::handle:horizontal {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffffff, stop:1 #dfe6f7);
    border: 1px solid rgba(0,0,0,0.25); border-bottom: 3px solid rgba(0,0,0,0.30);
    width: 20px; height: 20px; margin: -8px 0; border-radius: 11px; }}
QTableWidget {{ background: {p.input_bg}; border: 1px solid {p.glass_edge}; border-radius: 12px;
    gridline-color: {p.glass_edge}; alternate-background-color: {p.glass_bottom}; }}
QTableWidget::item:selected {{ background: {p.accent}; color: {p.accent_text}; }}
QTableCornerButton::section {{ background: transparent; border: none; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {p.glass_top}; border: none; padding: 5px; font-size: 8pt;
    font-weight: 800; color: {p.section}; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: {p.glass_edge}; border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px 4px; }}
QScrollBar::handle:horizontal {{ background: {p.glass_edge}; border-radius: 3px; min-width: 30px; }}
QToolTip {{ background: {p.surface}; color: {p.text}; border: 1px solid {p.border}; border-radius: 8px;
    padding: 5px; }}
QDialog {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p.bg_top}, stop:1 {p.bg_bottom}); }}
QMenu {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 10px; padding: 5px; }}
QMenu::item {{ padding: 6px 16px; border-radius: 7px; }}
QMenu::item:selected {{ background: {p.accent}; color: {p.accent_text}; }}
"""


class ThemeManager:
    """Holds the active palette and applies it to the application."""

    _current: Palette = DARK
    _scope = None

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
    def apply(cls, app: QApplication, mode: str, scope=None) -> Palette:
        """Apply the palette.  With ``scope`` (a widget) the style sheet and palette are limited to that
        window and stay limited on later calls, so other windows keep their own look."""
        p = cls.resolve(mode)
        cls._current = p
        if scope is not None:
            cls._scope = scope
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
        if cls._scope is not None:
            cls._scope.setPalette(pal)
            cls._scope.setStyleSheet(build_qss(p))
        else:
            app.setPalette(pal)
            app.setStyleSheet(build_qss(p))
        return p

    @classmethod
    def release_scope(cls) -> None:
        cls._scope = None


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
    for mode_color, state in ((p.text2, QIcon.State.Off), ("#ffffff", QIcon.State.On)):
        src = icon(name, mode_color, size)
        for s in (size, size * 2):
            ic.addPixmap(src.pixmap(QSize(s, s)), QIcon.Mode.Normal, state)
    return ic


def clear_icon_cache() -> None:
    _icon_cache.clear()
