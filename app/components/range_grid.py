"""Interactive 13×13 starting-hand matrix."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.theme import ThemeManager
from core.ranges import Range, class_size, hand_class_at


class RangeGrid(QWidget):
    """Click or drag to paint hands with the current weight.

    Dragging that starts on a selected cell (at the current weight) erases.
    In compare mode a second range is overlaid: blue = only A, orange = only
    B, green = both.
    """

    changed = Signal()
    hovered = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.range = Range()
        self.compare: Range | None = None
        self.paint_weight = 1.0
        self._erase = False
        self._last: tuple[int, int] | None = None
        self.setMouseTracking(True)
        self.setMinimumSize(QSize(220, 220))
        sp = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        return w

    def set_range(self, r: Range) -> None:
        self.range = r
        self.update()

    def set_compare(self, r: Range | None) -> None:
        self.compare = r
        self.update()

    def _cell_at(self, pos) -> tuple[int, int] | None:
        side = min(self.width(), self.height())
        cell = side / 13
        c, r = int(pos.x() // cell), int(pos.y() // cell)
        if 0 <= r < 13 and 0 <= c < 13:
            return r, c
        return None

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if self.compare is not None:
            return
        rc = self._cell_at(e.position())
        if rc is None:
            return
        hc = hand_class_at(*rc)
        right = e.button() == Qt.MouseButton.RightButton
        self._erase = right or abs(self.range.weight(hc) - self.paint_weight) < 1e-9
        self._last = None
        self._apply(rc)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        rc = self._cell_at(e.position())
        if rc is not None:
            hc = hand_class_at(*rc)
            w = self.range.weight(hc)
            info = f"{hc} · {class_size(hc)} combo · peso {w:.0%}"
            if self.compare is not None:
                info += f" · B {self.compare.weight(hc):.0%}"
            self.hovered.emit(info)
        if e.buttons() and self.compare is None and rc is not None:
            self._apply(rc)

    def mouseReleaseEvent(self, _e) -> None:  # noqa: N802
        self._last = None

    def _apply(self, rc: tuple[int, int]) -> None:
        if rc == self._last:
            return
        self._last = rc
        self.range.set(hand_class_at(*rc), 0.0 if self._erase else self.paint_weight)
        self.update()
        self.changed.emit()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = ThemeManager.current()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height())
        cell = side / 13
        font = QFont(self.font())
        font.setPointSizeF(max(5.5, cell * 0.27))
        qp.setFont(font)
        acc = QColor(p.accent)
        both = QColor(p.success)
        only_b = QColor("#ff9f0a")
        for r in range(13):
            for c in range(13):
                hc = hand_class_at(r, c)
                rect = QRectF(c * cell + 0.75, r * cell + 0.75, cell - 1.5, cell - 1.5)
                base = p.grid_pair if r == c else (p.grid_suited if r < c else p.grid_off)
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(QColor(base))
                qp.drawRoundedRect(rect, 3, 3)
                wa = self.range.weight(hc)
                text_col = QColor(p.text2)
                if self.compare is None:
                    if wa > 0:
                        fill = QRectF(rect.x(), rect.y() + rect.height() * (1 - wa), rect.width(),
                                      rect.height() * wa)
                        qp.setBrush(acc)
                        qp.drawRoundedRect(fill, 3, 3)
                        text_col = QColor("#ffffff") if wa >= 0.5 else QColor(p.text)
                else:
                    wb = self.compare.weight(hc)
                    col = both if wa and wb else acc if wa else only_b if wb else None
                    if col is not None:
                        qp.setBrush(col)
                        qp.drawRoundedRect(rect, 3, 3)
                        text_col = QColor("#ffffff")
                qp.setPen(QPen(text_col))
                qp.drawText(rect, Qt.AlignmentFlag.AlignCenter, hc[:2] + (hc[2] if len(hc) == 3 else ""))
        qp.end()
