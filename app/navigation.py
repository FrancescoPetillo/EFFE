"""Bottom tab navigation (icon + caption, iOS-style)."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QSizePolicy, QToolButton, QWidget

from app.theme import nav_icon

TABS = [
    ("hand", "Mano"),
    ("equity", "Equity"),
    ("odds", "Odds"),
    ("range", "Range"),
    ("sessions", "Sessioni"),
    ("vision", "Vision"),
]


class NavBar(QWidget):
    selected = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("NavBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 5, 6, 6)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[QToolButton] = []
        for i, (ic, text) in enumerate(TABS):
            b = QToolButton()
            b.setObjectName("NavButton")
            b.setText(text)
            b.setCheckable(True)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setIconSize(QSize(22, 22))
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setProperty("icon_name", ic)
            self.group.addButton(b, i)
            lay.addWidget(b)
            self.buttons.append(b)
        self.group.idClicked.connect(self.selected)
        self.refresh_icons()

    def refresh_icons(self) -> None:
        for b in self.buttons:
            b.setIcon(nav_icon(b.property("icon_name")))

    def set_current(self, i: int) -> None:
        if 0 <= i < len(self.buttons):
            self.buttons[i].setChecked(True)
        else:
            checked = self.group.checkedButton()
            if checked:
                self.group.setExclusive(False)
                checked.setChecked(False)
                self.group.setExclusive(True)
