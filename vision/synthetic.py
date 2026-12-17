"""Deterministic card renderer.

Used to build EFFE's *default* template set and synthetic test tables.  Real
poker clients draw cards differently: for them, create a template set from
your own screenshots ("Impara template" in the Vision tab).
"""

from __future__ import annotations

import cv2
import numpy as np

from core.cards import RANKS, SUITS

CARD_W, CARD_H = 60, 84
RED = (40, 40, 210)     # BGR
BLACK = (25, 25, 25)
WHITE = (250, 250, 250)


def _heart(img, cx, cy, s, color):
    r = int(s * 0.28)
    cv2.circle(img, (int(cx - s * 0.25), int(cy - s * 0.12)), r, color, -1, cv2.LINE_AA)
    cv2.circle(img, (int(cx + s * 0.25), int(cy - s * 0.12)), r, color, -1, cv2.LINE_AA)
    pts = np.array([[cx - s * 0.52, cy - s * 0.02], [cx + s * 0.52, cy - s * 0.02], [cx, cy + s * 0.55]], np.int32)
    cv2.fillPoly(img, [pts], color, cv2.LINE_AA)


def _spade(img, cx, cy, s, color):
    r = int(s * 0.28)
    cv2.circle(img, (int(cx - s * 0.25), int(cy + s * 0.12)), r, color, -1, cv2.LINE_AA)
    cv2.circle(img, (int(cx + s * 0.25), int(cy + s * 0.12)), r, color, -1, cv2.LINE_AA)
    pts = np.array([[cx - s * 0.52, cy + s * 0.04], [cx + s * 0.52, cy + s * 0.04], [cx, cy - s * 0.55]], np.int32)
    cv2.fillPoly(img, [pts], color, cv2.LINE_AA)
    stem = np.array([[cx, cy + s * 0.1], [cx - s * 0.2, cy + s * 0.55], [cx + s * 0.2, cy + s * 0.55]], np.int32)
    cv2.fillPoly(img, [stem], color, cv2.LINE_AA)


def _diamond(img, cx, cy, s, color):
    pts = np.array([[cx, cy - s * 0.55], [cx + s * 0.4, cy], [cx, cy + s * 0.55], [cx - s * 0.4, cy]], np.int32)
    cv2.fillPoly(img, [pts], color, cv2.LINE_AA)


def _club(img, cx, cy, s, color):
    r = int(s * 0.22)
    cv2.circle(img, (int(cx), int(cy - s * 0.25)), r, color, -1, cv2.LINE_AA)
    cv2.circle(img, (int(cx - s * 0.26), int(cy + s * 0.08)), r, color, -1, cv2.LINE_AA)
    cv2.circle(img, (int(cx + s * 0.26), int(cy + s * 0.08)), r, color, -1, cv2.LINE_AA)
    stem = np.array([[cx, cy], [cx - s * 0.18, cy + s * 0.55], [cx + s * 0.18, cy + s * 0.55]], np.int32)
    cv2.fillPoly(img, [stem], color, cv2.LINE_AA)


_DRAW = {"h": _heart, "s": _spade, "d": _diamond, "c": _club}


def render_card(card: int, width: int = CARD_W, height: int = CARD_H) -> np.ndarray:
    """Render a card (BGR uint8) at the given size."""
    scale = 4  # supersample for clean anti-aliasing
    W, H = CARD_W * scale, CARD_H * scale
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (60, 110, 40)  # will be masked by the rounded rectangle
    rank, suit = RANKS[card >> 2], SUITS[card & 3]
    color = RED if suit in "hd" else BLACK
    rad = 7 * scale
    cv2.rectangle(img, (rad, 0), (W - rad - 1, H - 1), WHITE, -1)
    cv2.rectangle(img, (0, rad), (W - 1, H - rad - 1), WHITE, -1)
    for cx, cy in ((rad, rad), (W - rad - 1, rad), (rad, H - rad - 1), (W - rad - 1, H - rad - 1)):
        cv2.circle(img, (cx, cy), rad, WHITE, -1, cv2.LINE_AA)
    label = "10" if rank == "T" else rank
    font = cv2.FONT_HERSHEY_DUPLEX
    fs = 0.95 * scale if len(label) == 1 else 0.78 * scale
    th = 2 * scale
    cv2.putText(img, label, (4 * scale, 24 * scale), font, fs, color, th, cv2.LINE_AA)
    _DRAW[suit](img, 13 * scale, 38 * scale, 15 * scale, color)
    _DRAW[suit](img, 37 * scale, 60 * scale, 30 * scale, color)
    small = cv2.resize(img, (CARD_W, CARD_H), interpolation=cv2.INTER_AREA)
    if (width, height) != (CARD_W, CARD_H):
        small = cv2.resize(small, (width, height), interpolation=cv2.INTER_AREA)
    return small


def render_table(cards_at: list[tuple[int, int, int]], size=(900, 560), card_size=(CARD_W, CARD_H),
                 noise: float = 0.0, seed: int = 0) -> np.ndarray:
    """Render a felt background with cards at ``(card, x, y)`` positions."""
    w, h = size
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = (45, 100, 30)
    for card, x, y in cards_at:
        cw, ch = card_size
        img[y:y + ch, x:x + cw] = render_card(card, cw, ch)
    if noise:
        rng = np.random.default_rng(seed)
        img = np.clip(img.astype(np.float32) + rng.normal(0, noise, img.shape), 0, 255).astype(np.uint8)
    return img
