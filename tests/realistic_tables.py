"""Synthetic screenshots that look like a poker client (test helper).

Unlike ``vision.synthetic.render_table`` (isolated, upright cards), these
tables have the difficulties of real clients: hero cards larger, fanned and
overlapping, partly covered by a name plate with a light frame, card backs of
the opponents, a white chat box and light action buttons with text.  Cards
are drawn with Qt fonts (needs a ``QGuiApplication``).
"""

from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen

from core.cards import RANKS, SUITS

SYM = {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}
FALLBACK_FAMILIES = ("DejaVu Sans", "Arial", "Segoe UI", "Liberation Sans", "Noto Sans", "Helvetica")
_WIN_FONT_FILES = ("arial.ttf", "arialbd.ttf", "segoeui.ttf", "segoeuib.ttf", "seguisym.ttf", "times.ttf",
                   "timesbd.ttf", "georgia.ttf", "verdana.ttf", "tahoma.ttf", "calibri.ttf")


def ensure_fonts() -> None:
    """The ``offscreen`` Qt platform on Windows starts with no fonts at all: load the system ones,
    otherwise cards would be drawn with empty boxes instead of ranks and suits."""
    import os
    from pathlib import Path

    from PySide6.QtGui import QFontDatabase

    if QFontDatabase.families():
        return
    for d in (Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", Path("/usr/share/fonts"),
              Path("/System/Library/Fonts")):
        if not d.exists():
            continue
        files = [d / f for f in _WIN_FONT_FILES if (d / f).exists()] or list(d.rglob("*.ttf"))[:40]
        for f in files:
            QFontDatabase.addApplicationFont(str(f))


def _family(name: str) -> str:
    from PySide6.QtGui import QFontDatabase

    fams = set(QFontDatabase.families())
    if name in fams:
        return name
    return next((f for f in FALLBACK_FAMILIES if f in fams), name)

def card_img(card, w, h, font="DejaVu Sans", style="classic", face=(250, 250, 248), four=False):
    ensure_fonts()
    img = QImage(w, h, QImage.Format.Format_ARGB32); img.fill(QColor(0, 0, 0, 0))
    qp = QPainter(img); qp.setRenderHint(QPainter.RenderHint.Antialiasing)
    qp.setBrush(QColor(*face)); qp.setPen(QPen(QColor(90, 90, 90), 1.2))
    qp.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), w * 0.08, w * 0.08)
    r, s = RANKS[card >> 2], SUITS[card & 3]
    red = QColor(205, 25, 35); blk = QColor(15, 15, 20)
    col = red if s in "hd" else blk
    if four: col = {"h": red, "d": QColor(25, 80, 215), "s": blk, "c": QColor(25, 140, 45)}[s]
    qp.setPen(col); txt = "10" if r == "T" else r
    f = QFont(_family(font)); f.setBold(True)
    if style == "classic":
        f.setPixelSize(int(h * 0.24)); qp.setFont(f)
        qp.drawText(QRectF(2, 1, w * 0.42, h * 0.27), Qt.AlignmentFlag.AlignCenter, txt)
        f.setPixelSize(int(h * 0.2)); qp.setFont(f)
        qp.drawText(QRectF(2, h * 0.26, w * 0.42, h * 0.24), Qt.AlignmentFlag.AlignCenter, SYM[s])
        f.setPixelSize(int(h * 0.42)); qp.setFont(f)
        qp.drawText(QRectF(w * 0.3, h * 0.42, w * 0.65, h * 0.55), Qt.AlignmentFlag.AlignCenter, SYM[s])
    elif style == "big":  # big index: large rank top-left, suit right under it (upper half)
        f.setPixelSize(int(h * 0.34)); qp.setFont(f)
        qp.drawText(QRectF(3, 0, w * 0.6, h * 0.34), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, txt)
        f.setPixelSize(int(h * 0.24)); qp.setFont(f)
        qp.drawText(QRectF(3, h * 0.33, w * 0.6, h * 0.26), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, SYM[s])
        f.setPixelSize(int(h * 0.36)); qp.setFont(f)
        qp.drawText(QRectF(w * 0.35, h * 0.55, w * 0.62, h * 0.42), Qt.AlignmentFlag.AlignCenter, SYM[s])
    else:  # "lowsuit": suit only in the lower half (gets hidden by a seat box)
        f.setPixelSize(int(h * 0.40)); qp.setFont(f)
        qp.drawText(QRectF(3, -2, w * 0.7, h * 0.45), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, txt)
        f.setPixelSize(int(h * 0.42)); qp.setFont(f)
        qp.drawText(QRectF(w * 0.1, h * 0.45, w * 0.8, h * 0.5), Qt.AlignmentFlag.AlignCenter, SYM[s])
    qp.end()
    ptr = img.constBits()
    a = np.frombuffer(ptr, np.uint8, count=img.bytesPerLine() * h).reshape(h, img.bytesPerLine())[:, :w * 4].reshape(h, w, 4).copy()
    return a  # BGRA

def paste(dst, src_bgra, x, y, angle=0.0):
    h, w = src_bgra.shape[:2]
    if angle:
        d = int(np.hypot(w, h)) + 4
        M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        M[0, 2] += (d - w) / 2; M[1, 2] += (d - h) / 2
        src_bgra = cv2.warpAffine(src_bgra, M, (d, d), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))
        x -= (d - w) // 2; y -= (d - h) // 2
        h, w = d, d
    roi = dst[y:y + h, x:x + w]
    a = src_bgra[:roi.shape[0], :roi.shape[1], 3:4].astype(np.float32) / 255
    roi[:] = (roi * (1 - a) + src_bgra[:roi.shape[0], :roi.shape[1], :3] * a).astype(np.uint8)

def client_table(hole, board, W=1600, H=1000, scale=1.0, style="classic", font="DejaVu Sans", fan=7.0,
                 cover=0.38, hero_scale=1.25, face=(250, 250, 248), four=False, ui=True, opp_backs=True):
    img = np.zeros((H, W, 3), np.uint8); img[:] = (28, 24, 22)
    cx, cy = W // 2, int(H * 0.46)
    cv2.ellipse(img, (cx, cy), (int(W * 0.42), int(H * 0.33)), 0, 0, 360, (40, 70, 110), -1)
    cv2.ellipse(img, (cx, cy), (int(W * 0.40), int(H * 0.31)), 0, 0, 360, (45, 110, 35), -1)
    cw, ch = int(64 * scale), int(90 * scale)
    gap = int(6 * scale)
    x0 = cx - (5 * cw + 4 * gap) // 2
    for i, c in enumerate(board):
        paste(img, card_img(c, cw, ch, font, style, face, four), x0 + i * (cw + gap), cy - ch // 2)
    hw, hh = int(cw * hero_scale), int(ch * hero_scale)
    hy = int(H * 0.70)
    if hole:
        paste(img, card_img(hole[0], hw, hh, font, style, face, four), cx - int(hw * 0.85), hy, -fan)
        paste(img, card_img(hole[1], hw, hh, font, style, face, four), cx - int(hw * 0.25), hy, fan)
    # hero nameplate covering the lower part of the hole cards
    py = hy + int(hh * (1 - cover))
    cv2.rectangle(img, (cx - int(hw * 1.4), py), (cx + int(hw * 1.4), py + int(60 * scale)), (35, 30, 30), -1)
    cv2.rectangle(img, (cx - int(hw * 1.4), py), (cx + int(hw * 1.4), py + int(60 * scale)), (180, 180, 180), 2)
    cv2.putText(img, "Hero  1,250", (cx - int(hw * 1.1), py + int(38 * scale)), cv2.FONT_HERSHEY_SIMPLEX, 0.9 * scale, (255, 255, 255), 2)
    if opp_backs:
        for ox, oy in ((int(W * 0.15), int(H * 0.25)), (int(W * 0.8), int(H * 0.25))):
            for k in range(2):
                cv2.rectangle(img, (ox + k * 22, oy), (ox + k * 22 + 40, oy + 56), (40, 40, 170), -1)
                cv2.rectangle(img, (ox + k * 22, oy), (ox + k * 22 + 40, oy + 56), (230, 230, 230), 2)
    if ui:
        cv2.rectangle(img, (20, H - 160), (420, H - 20), (238, 238, 238), -1)  # white chat box
        for k in range(4):
            cv2.putText(img, "Player%d: nh gl" % k, (34, H - 130 + 30 * k), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 1)
        for k, t in enumerate(("FOLD", "CALL 40", "RAISE TO 120")):
            cv2.rectangle(img, (W - 620 + k * 200, H - 90), (W - 440 + k * 200, H - 30), (230, 230, 230), -1)
            cv2.putText(img, t, (W - 605 + k * 200, H - 52), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (30, 30, 30), 2)
    return img
