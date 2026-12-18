"""Calibration-free card detection on a whole screenshot.

Pipeline (classic computer vision, no machine learning):

1. **Card faces** – bright, low-saturation regions with a rectangular shape
   (overlapping hole cards form one region; that is fine).
2. **Ink** – inside every face, pixels that differ from the face colour are
   split into connected components (rank glyphs, suit symbols, pictures).
3. **Reading** – each component is matched against the :mod:`vision.glyphs`
   bank.  A rank glyph in the upper half of a face is paired with the nearest
   suit symbol below or to its right; the suit is chosen among the shapes
   compatible with its colour (red → ♥♦, black → ♠♣, 4-colour decks:
   blue → ♦, green → ♣).
4. **Roles** – the board is the horizontal row of 3–5 cards nearest to the
   centre; the hero's hand is the remaining pair nearest to bottom-centre.

Everything returned keeps the glyph masks so that a user correction can be
learned (:func:`learn_correction`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from core.cards import RANKS, SUITS, card_str

from .glyphs import RANK_TO_CODE, GlyphBank, default_bank

MIN_CARD_H = 22          # px: smaller faces are ignored
RANK_MIN_SCORE = 0.50
SUIT_MIN_SCORE = 0.45


@dataclass
class Glyph:
    x: int
    y: int
    w: int
    h: int
    mask: np.ndarray
    color: str            # "red" | "black" | "blue" | "green" | "other"
    label: str = ""
    score: float = 0.0
    second: float = 0.0

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2

    @property
    def bottom(self) -> int:
        return self.y + self.h

    @property
    def right(self) -> int:
        return self.x + self.w


@dataclass
class FoundCard:
    card: int
    x: int                # index (rank glyph) position, image px
    y: int
    card_h: int           # height of the face the card was read on
    face: tuple[int, int, int, int]   # x, y, w, h of the face region
    face_id: int
    confidence: float
    rank_glyph: Glyph | None = None
    suit_glyph: Glyph | None = None

    @property
    def text(self) -> str:
        return card_str(self.card)

    @property
    def box(self) -> tuple[int, int, int, int]:
        """Approximate card rectangle (for overlays)."""
        fx, fy, fw, fh = self.face
        cw = int(fh * 0.72)
        x0 = max(fx, self.x - int(fh * 0.1))
        return x0, fy, min(cw, fx + fw - x0), fh


@dataclass
class TableRead:
    hole: list[FoundCard] = field(default_factory=list)
    board: list[FoundCard] = field(default_factory=list)
    others: list[FoundCard] = field(default_factory=list)
    faces: int = 0

    @property
    def hole_cards(self) -> list[int]:
        return [c.card for c in self.hole]

    @property
    def board_cards(self) -> list[int]:
        return [c.card for c in self.board]

    @property
    def all(self) -> list[FoundCard]:
        return self.hole + self.board + self.others

    @property
    def min_confidence(self) -> float:
        cs = [c.confidence for c in self.hole + self.board]
        return min(cs) if cs else 0.0

    def summary(self) -> str:
        if not self.hole and not self.board:
            return "Nessuna carta trovata"
        parts = []
        if self.hole:
            parts.append("Mano " + " ".join(c.text for c in self.hole))
        if self.board:
            parts.append("Board " + " ".join(c.text for c in self.board))
        return " · ".join(parts)


# ---------------------------------------------------------------- step 1: faces
def find_faces(img: np.ndarray) -> list[tuple[int, int, int, int, np.ndarray]]:
    """Bright rectangular regions: ``(x, y, w, h, filled_mask_crop)``."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    white = ((hsv[:, :, 1] < 70) & (hsv[:, :, 2] > 165)).astype(np.uint8)
    # close small gaps (anti-aliased borders) without merging separate cards
    white = cv2.morphologyEx(white, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(white, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    H, W = img.shape[:2]
    out = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if h < MIN_CARD_H or w < MIN_CARD_H * 0.5:
            continue
        if w * h > 0.2 * W * H:
            continue
        aspect = w / h
        if not 0.42 <= aspect <= 2.6:
            continue
        area = cv2.contourArea(c)
        if area < 0.55 * w * h:
            continue
        filled = np.zeros((h, w), np.uint8)
        cv2.drawContours(filled, [c - [x, y]], -1, 1, thickness=cv2.FILLED)
        out.append((x, y, w, h, filled))
    return out


# ---------------------------------------------------------------- step 2: ink
def _color_class(bgr: np.ndarray) -> str:
    px = np.uint8([[bgr]])
    h, s, v = cv2.cvtColor(px, cv2.COLOR_BGR2HSV)[0, 0]
    if s < 70 or v < 60:
        return "black"
    if h <= 12 or h >= 160:
        return "red"
    if 35 <= h <= 88:
        return "green"
    if 90 <= h <= 135:
        return "blue"
    return "other"


def face_glyphs(img: np.ndarray, x: int, y: int, w: int, h: int, filled: np.ndarray) -> list[Glyph]:
    crop = img[y:y + h, x:x + w]
    inner = cv2.erode(filled, np.ones((5, 5), np.uint8))
    face_px = crop[inner.astype(bool)]
    if face_px.size == 0:
        return []
    face = np.median(face_px.reshape(-1, 3), axis=0)
    diff = np.abs(crop.astype(np.int16) - face.astype(np.int16)).max(axis=2)
    ink = ((diff > 70) & inner.astype(bool)).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    glyphs = []
    for i in range(1, n):
        gx, gy, gw, gh, area = stats[i]
        if gh < max(6, 0.06 * h) or gh > 0.45 * h or gw > 0.6 * h or area < 12:
            continue
        m = (lab[gy:gy + gh, gx:gx + gw] == i).astype(np.uint8)
        pix = crop[gy:gy + gh, gx:gx + gw][m.astype(bool)]
        # colour from the most saturated half of the glyph (ignores anti-aliasing)
        col = np.median(pix, axis=0)
        glyphs.append(Glyph(x + gx, y + gy, gw, gh, m, _color_class(col)))
    return glyphs


def _merge(a: Glyph, b: Glyph) -> Glyph:
    x0, y0 = min(a.x, b.x), min(a.y, b.y)
    x1, y1 = max(a.right, b.right), max(a.bottom, b.bottom)
    m = np.zeros((y1 - y0, x1 - x0), np.uint8)
    m[a.y - y0:a.bottom - y0, a.x - x0:a.right - x0] |= a.mask
    m[b.y - y0:b.bottom - y0, b.x - x0:b.right - x0] |= b.mask
    return Glyph(x0, y0, x1 - x0, y1 - y0, m, a.color)


# ---------------------------------------------------------------- step 3: reading
_RANK_LABELS = ["r:" + g for g in ("2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A")]
_SUIT_FOR_COLOR = {"red": ("s:h", "s:d"), "black": ("s:s", "s:c"), "blue": ("s:d",), "green": ("s:c",)}


def read_face(glyphs: list[Glyph], face_y: int, face_h: int, bank: GlyphBank) -> list[tuple[Glyph, Glyph, float]]:
    """Return ``(rank_glyph, suit_glyph, confidence)`` for every index on a face."""
    if not glyphs:
        return []
    for g in glyphs:
        m = bank.match(g.mask)
        if m:
            g.label, g.score, g.second = m.label, m.score, m.second
    # join "1" + "0" (and a lone "1" next to a "0"-like rank) into "10"
    glyphs = sorted(glyphs, key=lambda g: g.x)
    used: set[int] = set()
    joined: list[Glyph] = []
    for i, a in enumerate(glyphs):
        if i in used:
            continue
        if a.label in ("x:1", "r:J", "x:0") or a.w < 0.45 * a.h:
            for j in range(i + 1, len(glyphs)):
                b = glyphs[j]
                if j in used:
                    continue
                gap = b.x - a.right
                if -2 <= gap <= 0.45 * a.h and abs(b.y - a.y) < 0.25 * a.h and 0.75 < b.h / a.h < 1.33 \
                        and b.color == a.color:
                    zero = bank.match(b.mask, allowed=["x:0"])
                    if b.label != "x:0" and (zero is None or zero.score < 0.6):
                        break
                    merged = _merge(a, b)
                    m = bank.match(merged.mask, allowed=["r:10"])
                    if m and m.score > 0.45:
                        merged.label, merged.score, merged.second = "r:10", m.score, 0.0
                        joined.append(merged)
                        used.update((i, j))
                    break
        if i not in used:
            joined.append(a)
    ranks = [g for g in joined if g.label.startswith("r:") and g.cy < face_y + 0.5 * face_h
             and (g.score >= RANK_MIN_SCORE or (g.score >= 0.38 and g.score - g.second >= 0.12))]
    suits = [g for g in joined if g.color in _SUIT_FOR_COLOR or g.label.startswith("s:")]
    out = []
    for r in ranks:
        best: tuple[float, Glyph] | None = None
        for s in suits:
            if s is r:
                continue
            below = s.y >= r.y + 0.5 * r.h and s.y - r.bottom < 1.3 * r.h and \
                (min(s.right, r.right + 0.5 * r.w) - max(s.x, r.x - 0.5 * r.w)) > 0
            beside = abs(s.cy - r.cy) < 0.6 * r.h and 0 <= s.x - r.right < 0.8 * r.h
            if not (below or beside):
                continue
            d = np.hypot(s.cx - r.cx, s.cy - r.cy)
            if best is None or d < best[0]:
                best = (d, s)
        if best is None:
            continue
        s = best[1]
        allowed = _SUIT_FOR_COLOR.get(s.color)
        m = bank.match(s.mask, allowed=allowed)
        if m is None or m.score < SUIT_MIN_SCORE:
            continue
        s.label, s.score = m.label, m.score
        out.append((r, s, min(r.score, m.score)))
    return out


def detect_cards(img: np.ndarray, bank: GlyphBank | None = None) -> list[FoundCard]:
    """Every readable card on the image (unordered, duplicates removed)."""
    bank = bank or default_bank()
    found: list[FoundCard] = []
    for fid, (x, y, w, h, filled) in enumerate(find_faces(img)):
        glyphs = face_glyphs(img, x, y, w, h, filled)
        for r, s, conf in read_face(glyphs, y, h, bank):
            rank = RANK_TO_CODE[r.label[2:]]
            suit = s.label[2:]
            card = RANKS.index(rank) * 4 + SUITS.index(suit)
            found.append(FoundCard(card, r.x, r.y, h, (x, y, w, h), fid, conf, r, s))
    # same card read twice (e.g. two indices of one card): keep the best
    best: dict[int, FoundCard] = {}
    for f in found:
        if f.card not in best or f.confidence > best[f.card].confidence:
            best[f.card] = f
    return list(best.values())


# ---------------------------------------------------------------- step 4: roles
def assign_roles(cards: list[FoundCard], width: int, height: int) -> TableRead:
    read = TableRead()
    if not cards:
        return read
    cx, cy = width / 2, height / 2
    remaining = list(cards)

    # board: biggest row (3..5) of similar-size cards on separate faces, nearest the centre
    best_row: list[FoundCard] = []
    best_key = None
    for seed in cards:
        row = [c for c in cards if abs(c.y - seed.y) < 0.25 * seed.card_h
               and 0.8 < c.card_h / seed.card_h < 1.25]
        faces = {c.face_id for c in row}
        if len(faces) < 3:
            continue
        row.sort(key=lambda c: c.x)
        # keep one card per face (board cards never overlap)
        per_face: dict[int, FoundCard] = {}
        for c in row:
            per_face.setdefault(c.face_id, c)
        row = sorted(per_face.values(), key=lambda c: c.x)
        while len(row) > 5:  # drop the card farthest from the centre
            row.remove(max(row, key=lambda c: abs(c.x - cx)))
        rx = sum(c.x for c in row) / len(row)
        ry = sum(c.y for c in row) / len(row)
        key = (len(row), -np.hypot((rx - cx) / width, (ry - cy) / height))
        if best_key is None or key > best_key:
            best_key, best_row = key, row
    if best_row:
        read.board = best_row
        remaining = [c for c in remaining if c not in best_row]

    # hero: the pair nearest bottom-centre (largest cards win ties)
    best_pair = None
    best_score = None
    for i, a in enumerate(remaining):
        for b in remaining[i + 1:]:
            close = abs(a.y - b.y) < 0.6 * a.card_h and abs(a.x - b.x) < 2.2 * a.card_h
            if not close:
                continue
            px, py = (a.x + b.x) / 2, (a.y + b.y) / 2
            score = py / height - 0.6 * abs(px - cx) / width + 0.3 * (a.card_h + b.card_h) / (2 * height)
            if best_score is None or score > best_score:
                best_score, best_pair = score, (a, b)
    if best_pair:
        read.hole = sorted(best_pair, key=lambda c: c.x)
        remaining = [c for c in remaining if c not in best_pair]
    elif len(remaining) == 1 and not read.board:
        read.hole = remaining
        remaining = []
    read.others = remaining
    return read


def read_table(img: np.ndarray, bank: GlyphBank | None = None) -> TableRead:
    """Detect cards on a screenshot and split them into hero hand / board / others."""
    faces = find_faces(img)
    cards = detect_cards(img, bank)
    read = assign_roles(cards, img.shape[1], img.shape[0])
    read.faces = len(faces)
    return read


def learn_correction(found: FoundCard, correct_card: int, bank: GlyphBank | None = None) -> None:
    """Teach the bank the right rank/suit for glyphs that were misread."""
    bank = bank or default_bank()
    rank = RANKS[correct_card >> 2]
    suit = SUITS[correct_card & 3]
    if found.rank_glyph is not None:
        bank.learn("r:" + ("10" if rank == "T" else rank), found.rank_glyph.mask)
    if found.suit_glyph is not None:
        bank.learn("s:" + suit, found.suit_glyph.mask)


def confirm_read(read: TableRead, bank: GlyphBank | None = None, min_conf: float = 0.8) -> int:
    """Store low-confidence glyphs of a confirmed read, so the next read is surer."""
    n = 0
    for c in read.hole + read.board:
        if c.confidence < min_conf:
            learn_correction(c, c.card, bank)
            n += 1
    return n


def user_glyph_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "glyphs"
