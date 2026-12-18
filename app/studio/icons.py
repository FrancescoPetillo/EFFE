"""Line icons (24×24, 1.7 px stroke) drawn for EFFE and rendered from inline SVG."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_HEAD = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="1.7" '
         'stroke-linecap="round" stroke-linejoin="round">')
PATHS = {
    "home": '<path d="M4 11l8-7 8 7"/><path d="M6 10v9h12v-9"/><path d="M10 19v-5h4v5"/>',
    "study": '<path d="M3 8l9-4 9 4-9 4-9-4z"/><path d="M7 10v5c0 1.5 2.2 3 5 3s5-1.5 5-3v-5"/><path d="M21 8v6"/>',
    "solutions": '<circle cx="12" cy="5" r="2"/><circle cx="6" cy="13" r="2"/><circle cx="18" cy="13" r="2"/>'
                 '<circle cx="4" cy="20" r="1.4"/><circle cx="9" cy="20" r="1.4"/><path d="M11 6.6L7 11.4"/>'
                 '<path d="M13 6.6l4 4.8"/><path d="M5.4 14.9L4.3 18.6"/><path d="M6.8 14.9l1.7 3.8"/>',
    "reports": '<path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4"/><path d="M9 17v-3"/><path d="M12 17v-6"/>'
               '<path d="M15 17v-4"/>',
    "trainer": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.2"/>',
    "ranges": '<rect x="3" y="3" width="18" height="18" rx="2.5"/><path d="M3 9h18M3 15h18M9 3v18M15 3v18"/>',
    "drills": '<path d="M13 2L5 13h6l-1 9 8-11h-6z"/>',
    "uploads": '<path d="M12 15V4"/><path d="M8 8l4-4 4 4"/><path d="M4 15v4h16v-4"/>',
    "hands": '<rect x="4" y="6" width="10" height="14" rx="2" transform="rotate(-8 9 13)"/>'
             '<rect x="10" y="5" width="10" height="14" rx="2" transform="rotate(8 15 12)"/>',
    "coaching": '<path d="M9 18h6"/><path d="M10 21h4"/><path d="M12 3a6 6 0 0 0-4 10.5c.7.7 1 1.5 1 2.5h6c0-1 .3-1.8 1-2.5A6 6 0 0 0 12 3z"/>',
    "tools": '<path d="M14 6a4 4 0 0 0-5 5l-6 6 2 2 6-6a4 4 0 0 0 5-5l-2.5 2.5-2-2z"/>',
    "play": '<path d="M7 5l12 7-12 7z"/>',
    "prev": '<path d="M15 6l-6 6 6 6"/>', "next": '<path d="M9 6l6 6-6 6"/>',
    "first": '<path d="M17 6l-6 6 6 6"/><path d="M8 6v12"/>', "last": '<path d="M7 6l6 6-6 6"/><path d="M16 6v12"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>', "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "chart": '<path d="M4 19h16"/><path d="M5 15l4-5 4 3 6-8"/>',
}
_cache: dict[tuple[str, str, int], QPixmap] = {}


def pixmap(name: str, color: str = "#f5f5f7", size: int = 20) -> QPixmap:
    key = (name, color, size)
    if key not in _cache:
        svg = _HEAD.format(c=color) + PATHS.get(name, PATHS["home"]) + "</svg>"
        pm = QPixmap(QSize(size * 2, size * 2))
        pm.fill(Qt.GlobalColor.transparent)
        qp = QPainter(pm)
        QSvgRenderer(QByteArray(svg.encode())).render(qp)
        qp.end()
        pm.setDevicePixelRatio(2)
        _cache[key] = pm
    return _cache[key]


def icon(name: str, color: str = "#f5f5f7", size: int = 18) -> QIcon:
    return QIcon(pixmap(name, color, size))
