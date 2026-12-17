"""Image preview with rectangle drawing for calibration."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.theme import ThemeManager


def bgr_to_qimage(img: np.ndarray) -> QImage:
    rgb = np.ascontiguousarray(img[:, :, ::-1])
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


class ImageCanvas(QWidget):
    """Shows an image scaled to fit; in draw mode a drag defines a rectangle.

    ``rect_drawn`` carries the rectangle in *image pixel* coordinates.
    """

    rect_drawn = Signal(int, int, int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.image: QImage | None = None
        self.overlays: list[tuple[str, QRectF, str]] = []  # name, rect (image px), color
        self.draw_mode = False
        self._start: QPointF | None = None
        self._current: QRectF | None = None
        self.setMinimumHeight(160)
        sp = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)
        self.setMouseTracking(True)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        if self.image is None or self.image.width() == 0:
            return 160
        return max(120, int(w * self.image.height() / self.image.width()))

    def set_image(self, img: np.ndarray | None) -> None:
        self.image = bgr_to_qimage(img) if img is not None else None
        self.updateGeometry()
        self.update()

    def set_overlays(self, overlays: list[tuple[str, QRectF, str]]) -> None:
        self.overlays = overlays
        self.update()

    def _scale(self) -> tuple[float, QRectF]:
        if self.image is None:
            return 1.0, QRectF(self.rect())
        s = min(self.width() / self.image.width(), self.height() / self.image.height())
        w, h = self.image.width() * s, self.image.height() * s
        return s, QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def _to_image(self, pt: QPointF) -> QPointF:
        s, area = self._scale()
        x = min(max(pt.x() - area.x(), 0), area.width()) / s
        y = min(max(pt.y() - area.y(), 0), area.height()) / s
        return QPointF(x, y)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if self.draw_mode and self.image is not None and e.button() == Qt.MouseButton.LeftButton:
            self._start = self._to_image(e.position())
            self._current = QRectF(self._start, self._start)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._start is not None:
            self._current = QRectF(self._start, self._to_image(e.position())).normalized()
            self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self._start is not None and self._current is not None:
            r = self._current.normalized()
            self._start = self._current = None
            self.update()
            if r.width() >= 4 and r.height() >= 4:
                self.rect_drawn.emit(int(r.x()), int(r.y()), int(r.width()), int(r.height()))

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = ThemeManager.current()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.image is None:
            qp.setPen(QColor(p.text2))
            pen = QPen(QColor(p.border))
            pen.setStyle(Qt.PenStyle.DashLine)
            qp.setPen(pen)
            qp.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)
            qp.setPen(QColor(p.text2))
            qp.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Cattura lo schermo o apri un'immagine")
            qp.end()
            return
        s, area = self._scale()
        qp.drawImage(area, self.image)
        f = QFont(self.font())
        f.setPointSizeF(7)
        qp.setFont(f)
        for name, r, color in self.overlays:
            rr = QRectF(area.x() + r.x() * s, area.y() + r.y() * s, r.width() * s, r.height() * s)
            qp.setPen(QPen(QColor(color), 1.5))
            qp.setBrush(Qt.BrushStyle.NoBrush)
            qp.drawRect(rr)
            qp.fillRect(QRectF(rr.x(), rr.y() - 11, max(rr.width(), 34), 11), QColor(color))
            qp.setPen(QColor("#ffffff"))
            qp.drawText(QRectF(rr.x() + 2, rr.y() - 11, 60, 11), Qt.AlignmentFlag.AlignVCenter, name)
        if self._current is not None:
            r = self._current
            rr = QRectF(area.x() + r.x() * s, area.y() + r.y() * s, r.width() * s, r.height() * s)
            pen = QPen(QColor(p.accent), 1.5)
            pen.setStyle(Qt.PenStyle.DashLine)
            qp.setPen(pen)
            qp.drawRect(rr)
        qp.end()
