"""Studio design system: one dark palette, type scale and Qt style sheet.

The style sheet is set on the Studio window (not on the application), so the
legacy compact window keeps its own look.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont

from app.theme import font_family

BG = "#0b0b0d"
SURFACE = "#17171a"
SURFACE2 = "#202024"
SURFACE3 = "#2a2a2f"
BORDER = "#2c2c31"
BORDER2 = "#3a3a40"
TEXT = "#f5f5f7"
TEXT2 = "#a1a1a8"
TEXT3 = "#6e6e76"
ACCENT = "#0a84ff"
GREEN = "#30d158"
RED = "#ff453a"
ORANGE = "#ff9f0a"
YELLOW = "#ffd60a"
PURPLE = "#bf5af2"
TEAL = "#64d2ff"
PINK = "#ff375f"
INDIGO = "#5e5ce6"
FELT = "#143a2c"
FELT_EDGE = "#0c241b"

TONES = {"neutral": TEXT2, "info": ACCENT, "good": GREEN, "bad": RED, "warn": ORANGE, "accent": ACCENT,
         "verified": GREEN, "estimate": ORANGE, "missing": RED, "purple": PURPLE, "teal": TEAL}
GRADE_TONES = {"correct": "good", "acceptable": "teal", "mistake": "warn", "blunder": "bad", "ungraded": "neutral"}
# colours of actions in strategy matrices and bars
ACTION_COLORS = {"fold": "#4b6cb7", "check": "#34c759", "call": "#34c759", "bet": "#ff6b5e", "raise": "#ff453a",
                 "allin": "#bf5af2"}
BET_SHADES = ("#ffb199", "#ff7a66", "#ff453a", "#c81e1e")
MODULE_COLORS = {"study": ACCENT, "solutions": PURPLE, "reports": TEAL, "trainer": GREEN, "ranges": ORANGE,
                 "drills": PINK, "uploads": INDIGO, "hands": YELLOW, "coaching": "#ac8e68"}


def color(name: str, alpha: int | None = None) -> QColor:
    c = QColor(TONES.get(name, name))
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def font(size: float = 10.0, weight: int = 400, mono: bool = False) -> QFont:
    f = QFont("Menlo, Consolas, DejaVu Sans Mono" if mono else font_family())
    if mono:
        f.setStyleHint(QFont.StyleHint.Monospace)
        f.setFamilies(["SF Mono", "Menlo", "Consolas", "DejaVu Sans Mono"])
    f.setPointSizeF(size)
    f.setWeight(QFont.Weight(weight))
    return f


def build_qss() -> str:
    return f"""
* {{ color: {TEXT}; font-size: 10pt; outline: none; }}
QWidget#StudioRoot {{ background: {BG}; }}
QWidget#TopBar {{ background: {SURFACE}; border-bottom: 1px solid {BORDER}; }}
QWidget#PageBody, QStackedWidget, QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {{
    background: transparent; border: none; }}
QLabel {{ background: transparent; }}
QLabel[role="h1"] {{ font-size: 17pt; font-weight: 700; }}
QLabel[role="h2"] {{ font-size: 12pt; font-weight: 650; }}
QLabel[role="h3"] {{ font-size: 8.5pt; font-weight: 700; color: {TEXT2}; letter-spacing: 0.8px; }}
QLabel[role="muted"] {{ color: {TEXT2}; font-size: 9pt; }}
QLabel[role="tiny"] {{ color: {TEXT3}; font-size: 8pt; }}
QLabel[role="value"] {{ font-size: 15pt; font-weight: 700; }}
QLabel[role="big"] {{ font-size: 22pt; font-weight: 700; }}
QLabel[role="mono"] {{ font-family: "SF Mono", "Menlo", "Consolas", "DejaVu Sans Mono"; font-size: 9.5pt; }}
QLabel[tone="good"] {{ color: {GREEN}; }} QLabel[tone="bad"] {{ color: {RED}; }}
QLabel[tone="warn"] {{ color: {ORANGE}; }} QLabel[tone="info"] {{ color: {ACCENT}; }}
QLabel[tone="teal"] {{ color: {TEAL}; }} QLabel[tone="neutral"] {{ color: {TEXT2}; }}
QFrame#Panel {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#Tile {{ background: {SURFACE2}; border: 1px solid {BORDER}; border-radius: 9px; }}
QFrame#ModuleCard {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#ModuleCard:hover {{ background: {SURFACE2}; border: 1px solid {BORDER2}; }}
QFrame#Line {{ background: {BORDER}; max-height: 1px; min-height: 1px; border: none; }}
QPushButton {{ background: {SURFACE3}; border: 1px solid {BORDER2}; border-radius: 8px; padding: 6px 12px;
    font-weight: 600; }}
QPushButton:hover {{ background: #34343a; }}
QPushButton:pressed {{ background: #3d3d44; }}
QPushButton:disabled {{ color: {TEXT3}; background: {SURFACE2}; border: 1px solid {BORDER}; }}
QPushButton[kind="primary"] {{ background: {ACCENT}; border: 1px solid {ACCENT}; color: white; }}
QPushButton[kind="primary"]:hover {{ background: #2b95ff; }}
QPushButton[kind="primary"]:disabled {{ background: #1d3b5c; border: 1px solid #1d3b5c; color: #7f95ad; }}
QPushButton[kind="danger"] {{ background: transparent; border: 1px solid #5a2622; color: {RED}; }}
QPushButton[kind="danger"]:hover {{ background: #2a1513; }}
QPushButton[kind="ghost"] {{ background: transparent; border: 1px solid {BORDER2}; }}
QPushButton[kind="ghost"]:hover {{ background: {SURFACE2}; }}
QPushButton[kind="link"] {{ background: transparent; border: none; color: {ACCENT}; padding: 2px 4px; }}
QPushButton[kind="link"]:hover {{ color: #5aa9ff; }}
QPushButton[kind="nav"] {{ background: transparent; border: none; border-radius: 7px; padding: 6px 10px;
    color: {TEXT2}; font-weight: 600; }}
QPushButton[kind="nav"]:hover {{ background: {SURFACE2}; color: {TEXT}; }}
QPushButton[kind="nav"]:checked {{ background: {SURFACE3}; color: {TEXT}; }}
QPushButton[kind="fold"] {{ background: #1d2b4d; border: 1px solid #2f4680; }}
QPushButton[kind="fold"]:hover {{ background: #25376280; }}
QPushButton[kind="passive"] {{ background: #173d27; border: 1px solid #23613c; }}
QPushButton[kind="passive"]:hover {{ background: #1d4d31; }}
QPushButton[kind="aggressive"] {{ background: #4a1c18; border: 1px solid #7a2a23; }}
QPushButton[kind="aggressive"]:hover {{ background: #5c231e; }}
QPushButton[kind="allin"] {{ background: #3a1f4d; border: 1px solid #5f3080; }}
QPushButton[kind="allin"]:hover {{ background: #482660; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit, QDateEdit {{
    background: {SURFACE2}; border: 1px solid {BORDER2}; border-radius: 7px; padding: 5px 8px;
    selection-background-color: {ACCENT}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border: 1px solid {ACCENT}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{ color: {TEXT3}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{ background: {SURFACE2}; border: 1px solid {BORDER2}; border-radius: 8px;
    selection-background-color: {ACCENT}; selection-color: white; padding: 3px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; }}
QCheckBox {{ spacing: 7px; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border-radius: 4px; border: 1px solid {BORDER2};
    background: {SURFACE2}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border: 1px solid {ACCENT}; }}
QProgressBar {{ background: {SURFACE2}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px;
    color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::groove:horizontal {{ height: 4px; background: {SURFACE3}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: #ffffff; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
QTableWidget, QListWidget, QTreeWidget {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 9px;
    gridline-color: {BORDER}; alternate-background-color: #1b1b1f; }}
QTableWidget::item, QListWidget::item {{ padding: 4px 6px; }}
QTableWidget::item:selected, QListWidget::item:selected {{ background: #12365e; color: {TEXT}; }}
QListWidget::item:hover {{ background: {SURFACE2}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {SURFACE2}; border: none; border-bottom: 1px solid {BORDER}; padding: 5px 6px;
    font-size: 8.5pt; font-weight: 700; color: {TEXT2}; }}
QTableCornerButton::section {{ background: {SURFACE2}; border: none; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {TEXT2}; padding: 6px 12px; border-bottom: 2px solid transparent;
    font-weight: 600; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar QToolButton {{ background: {SURFACE2}; border: 1px solid {BORDER2}; border-radius: 5px; }}
QTabBar::scroller {{ width: 22px; }}
QDateEdit::drop-down {{ border: none; width: 18px; }}
QCalendarWidget QWidget {{ background: {SURFACE2}; alternate-background-color: {SURFACE3}; }}
QCalendarWidget QAbstractItemView {{ selection-background-color: {ACCENT}; selection-color: white; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER2}; border-radius: 3px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {BORDER2}; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolTip {{ background: {SURFACE3}; color: {TEXT}; border: 1px solid {BORDER2}; border-radius: 6px; padding: 5px; }}
QMenu {{ background: {SURFACE2}; border: 1px solid {BORDER2}; border-radius: 9px; padding: 5px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT}; color: white; }}
QDialog {{ background: {BG}; }}
QSplitter::handle {{ background: transparent; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 9px; margin-top: 10px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; color: {TEXT2}; font-size: 8.5pt; font-weight: 700; }}
"""
