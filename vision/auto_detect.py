"""Calibration-free card reading on a whole screenshot (classic OpenCV, no ML).

Why index-first
---------------
A first version looked for each card *face* as a separate bright region and
measured everything (card height, face colour, "upper half") on that region.
On real tables the hero's cards overlap each other and touch the player's
seat box, light frames or white text, so their bright region merges with
other things: its size and colour become meaningless and the hole cards were
never read, while the isolated board cards were.  That was the cause of
"Non trovo le tue carte (board letto)".

This reader starts from the **index glyphs** instead:

1. **Light mask** – near-white, low-saturation pixels (card faces, but also
   frames, buttons, chat boxes: it does not matter).
2. **Ink holes** – rank and suit symbols are *holes* inside a light region
   (contour hierarchy), whatever that region is merged with.  Holes that sit
   in a line of text (several same-height neighbours) are discarded.
3. **Glyph reading** – every hole is matched against the :mod:`vision.glyphs`
   bank (also at small rotations, for fanned cards).  A rank is paired with
   the nearest suit symbol below or beside it; the suit is chosen among the
   shapes allowed by its colour (red → ♥♦, black → ♠♣, blue → ♦, green → ♣).
   Rank and suit keep separate confidence scores; weak or ambiguous reads
   are reported as **uncertain** and never used as if they were sure.
4. **Roles** – with the rank glyph height as unit: the board is the row of
   3–5 cards nearest the centre, the hero's hand is the remaining pair nearest
   bottom-centre.  A calibration profile (table area and card slots, from the
   Vision tab) overrides these heuristics.

Every scan produces a :class:`ScanReport` with the intermediate numbers and the
reason of any failure.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from core.cards import RANKS, SUITS, card_str

from .glyphs import RANK_TO_CODE, GlyphBank, default_bank

MIN_GLYPH_H = 7               # px
REJECT_SCORE = 0.30           # below this a glyph is not a rank/suit at all
ROTATIONS = (-9.0, 9.0, -16.0, 16.0)
SUIT_ROTATIONS = (-5.0, 5.0, -9.0, 9.0)   # fanned hole cards are usually tilted 4-10 degrees
LIGHT_PASSES = ((75, 150), (90, 118))   # (max saturation, min value) of card faces


def is_certain(score: float, margin: float, min_margin: float = 0.06) -> bool:
    """A read is trusted when it is clearly the best match."""
    return (score >= 0.55 and margin >= min_margin) or (score >= 0.40 and margin >= 0.15)


UNCERTAIN_MIN_SUIT = 0.55   # below this an unsure pair is noise, not a card to ask about
RANK_MIN_MARGIN = 0.10
SMALL_SUIT_CERTAIN_H = 12   # suit symbols under 12 px: spade/club differ by a few pixels
SMALL_SUIT_MARGIN = 0.12
PIP_AGREE_MARGIN = 0.15   # a half-hidden "10" can look like "J" by a smaller gap (measured on test tables)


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
    ink: np.ndarray | None = None   # grey-level darkness patch (0..1), same box as mask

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

    @property
    def margin(self) -> float:
        return self.score - self.second


@dataclass
class FoundCard:
    card: int
    x: int                 # rank glyph position (image px)
    y: int
    glyph_h: int           # rank glyph height: the scale unit
    rank_score: float
    rank_margin: float
    suit_score: float
    suit_margin: float
    rank_glyph: Glyph | None = None
    suit_glyph: Glyph | None = None
    alternatives: list[str] = field(default_factory=list)
    note: str = ""

    @property
    def text(self) -> str:
        return card_str(self.card)

    @property
    def confidence(self) -> float:
        return min(self.rank_score, self.suit_score)

    @property
    def certain(self) -> bool:
        small = self.suit_glyph is not None and self.suit_glyph.h < SMALL_SUIT_CERTAIN_H
        return (not self.note and is_certain(self.rank_score, self.rank_margin, RANK_MIN_MARGIN)
                and is_certain(self.suit_score, self.suit_margin, SMALL_SUIT_MARGIN if small else 0.06))

    @property
    def card_h(self) -> int:
        """Rough card height (index glyphs are ~1/4 of it)."""
        return int(self.glyph_h * 3.8)

    @property
    def index_box(self) -> tuple[int, int, int, int]:
        gs = [g for g in (self.rank_glyph, self.suit_glyph) if g is not None]
        if not gs:
            return self.x, self.y, self.glyph_h, self.glyph_h
        x0, y0 = min(g.x for g in gs), min(g.y for g in gs)
        x1, y1 = max(g.right for g in gs), max(g.bottom for g in gs)
        pad = max(2, self.glyph_h // 5)
        return x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad

    def to_dict(self) -> dict:
        return {"card": self.text, "text": self.text, "x": int(self.x), "y": int(self.y), "glyph_h": int(self.glyph_h),
                "rank_score": round(float(self.rank_score), 3), "rank_margin": round(float(self.rank_margin), 3),
                "suit_score": round(float(self.suit_score), 3), "suit_margin": round(float(self.suit_margin), 3),
                "certain": self.certain, "alternatives": self.alternatives, "note": self.note}


@dataclass
class ScanReport:
    image_size: tuple[int, int] = (0, 0)          # width, height of the original image
    processed_size: tuple[int, int] = (0, 0)      # after cropping to the table area
    roi: tuple[int, int, int, int] | None = None  # table area used (x, y, w, h), original px
    light_pass: int = 0
    light_regions: int = 0
    ink_holes: int = 0
    text_rejected: int = 0
    glyphs_read: int = 0
    pairs: int = 0
    candidates: list[dict] = field(default_factory=list)   # rank glyphs left without a card
    problems: list[str] = field(default_factory=list)
    elapsed: float = 0.0

    def to_dict(self) -> dict:
        return {k: (list(v) if isinstance(v, tuple) else v) for k, v in self.__dict__.items()}


@dataclass
class TableRead:
    hole: list[FoundCard] = field(default_factory=list)
    board: list[FoundCard] = field(default_factory=list)
    others: list[FoundCard] = field(default_factory=list)
    uncertain: list[FoundCard] = field(default_factory=list)
    report: ScanReport = field(default_factory=ScanReport)
    by_profile: bool = False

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
    def faces(self) -> int:  # backwards compatibility
        return self.report.light_regions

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

    def explain(self) -> str:
        """Human readable outcome, for the status line."""
        msgs = []
        if len(self.hole) == 2:
            msgs.append("Mano " + " ".join(c.text for c in self.hole))
        elif self.hole:
            msgs.append(f"Mano: letta solo {self.hole[0].text}")
        else:
            msgs.append("Carte personali non trovate")
        if self.board:
            msgs.append("Board " + " ".join(c.text for c in self.board))
        if self.uncertain:
            msgs.append("Incerte: " + ", ".join(f"{c.text}?" for c in self.uncertain))
        return " · ".join(msgs)

    def to_dict(self) -> dict:
        return {"hole": [c.to_dict() for c in self.hole], "board": [c.to_dict() for c in self.board],
                "others": [c.to_dict() for c in self.others],
                "uncertain": [c.to_dict() for c in self.uncertain], "by_profile": self.by_profile,
                "report": self.report.to_dict()}


# ---------------------------------------------------------------- step 1: light mask
def light_mask(img: np.ndarray, max_sat: int = 75, min_val: int = 150) -> np.ndarray:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    return ((hsv[:, :, 1] <= max_sat) & (hsv[:, :, 2] >= min_val)).astype(np.uint8)


def find_faces(img: np.ndarray) -> list[tuple[int, int, int, int, np.ndarray]]:
    """Separate card-shaped light regions (diagnostics only)."""
    white = cv2.morphologyEx(light_mask(img), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(white, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    H, W = img.shape[:2]
    out = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if h < 22 or w < 11 or w * h > 0.2 * W * H or not 0.42 <= w / h <= 2.6:
            continue
        if cv2.contourArea(c) < 0.55 * w * h:
            continue
        filled = np.zeros((h, w), np.uint8)
        cv2.drawContours(filled, [c - [x, y]], -1, 1, thickness=cv2.FILLED)
        out.append((x, y, w, h, filled))
    return out


# ---------------------------------------------------------------- step 2: ink holes
def _color_class(pix: np.ndarray) -> str:
    """Colour of a glyph from its most saturated pixels (ignores anti-aliasing)."""
    hsv = cv2.cvtColor(pix.reshape(-1, 1, 3).astype(np.uint8), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    if len(hsv) > 6:
        hsv = hsv[hsv[:, 1] >= np.percentile(hsv[:, 1], 50)]
    h = np.median(hsv[:, 0])
    s = np.median(hsv[:, 1])
    v = np.median(hsv[:, 2])
    if s < 70 or v < 60:
        return "black"
    if h <= 12 or h >= 160:
        return "red"
    if 35 <= h <= 88:
        return "green"
    if 90 <= h <= 135:
        return "blue"
    return "other"


def ink_holes(img: np.ndarray, light: np.ndarray, report: ScanReport) -> list[Glyph]:
    """Dark/coloured blobs enclosed by light pixels: candidate index glyphs."""
    H, W = light.shape
    contours, hier = cv2.findContours(light, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hier is None:
        report.light_regions = 0
        report.ink_holes = 0
        return []
    hier = hier[0]
    report.light_regions = int(sum(1 for h in hier if h[3] < 0))
    max_h = max(40, int(0.22 * H))
    out: list[Glyph] = []
    for i, cnt in enumerate(contours):
        if hier[i][3] < 0:          # outer contour of a light region, not a hole
            continue
        x, y, w, h = cv2.boundingRect(cnt)
        if h < MIN_GLYPH_H or h > max_h or w < 2 or w > 1.7 * h + 4:
            continue
        hole = np.zeros((h, w), np.uint8)
        cv2.drawContours(hole, [cnt - [x, y]], -1, 1, thickness=cv2.FILLED)
        mask = hole & (1 - light[y:y + h, x:x + w])
        area = int(mask.sum())
        if area < 12 or area < 0.10 * w * h:
            continue
        patch = img[y:y + h, x:x + w]
        pix = patch[mask.astype(bool)]
        ink = (255.0 - patch.min(axis=2).astype(np.float32)) / 255.0
        ink *= hole   # only inside the hole: neighbours do not leak in
        out.append(Glyph(x, y, w, h, mask, _color_class(pix), ink=ink))
    out = merge_fragments(out)
    report.ink_holes = len(out)
    return out


def merge_fragments(glyphs: list[Glyph]) -> list[Glyph]:
    """Join pieces of one symbol (e.g. the detached bar of a thin "5"): same colour, overlapping boxes."""
    glyphs = list(glyphs)
    changed = True
    while changed:
        changed = False
        glyphs.sort(key=lambda g: (g.x, g.y))
        for i, a in enumerate(glyphs):
            for j in range(i + 1, len(glyphs)):
                b = glyphs[j]
                if b.x > a.right:
                    break
                if b.color != a.color or b.y >= a.bottom or a.y >= b.bottom:
                    continue
                ov_y = min(a.bottom, b.bottom) - max(a.y, b.y)
                ov_x = min(a.right, b.right) - max(a.x, b.x)
                if ov_x > 0 and ov_y >= 0.3 * min(a.h, b.h) and max(a.h, b.h) < 2.2 * min(a.h, b.h) + 6:
                    m = _merge(a, b)
                    ink = np.zeros(m.mask.shape, np.float32)
                    for g in (a, b):
                        if g.ink is not None:
                            sub = ink[g.y - m.y:g.bottom - m.y, g.x - m.x:g.right - m.x]
                            np.maximum(sub, g.ink, out=sub)
                    m.ink = ink
                    glyphs[i] = m
                    del glyphs[j]
                    changed = True
                    break
            if changed:
                break
    return glyphs


def drop_text(glyphs: list[Glyph], report: ScanReport) -> list[Glyph]:
    """Remove glyphs that belong to a line of text (≥ 2 same-height neighbours in a row)."""
    keep = []
    for g in glyphs:
        n = 0
        for o in glyphs:
            if o is g or not 0.6 < o.h / g.h < 1.6 or abs(o.bottom - g.bottom) > 0.3 * g.h:
                continue
            gap = max(o.x - g.right, g.x - o.right)
            if gap < 0.7 * g.h:
                n += 1
        if n >= 2:
            report.text_rejected += 1
        else:
            keep.append(g)
    return keep


# ---------------------------------------------------------------- step 3: reading
_SUIT_FOR_COLOR = {"red": ("s:h", "s:d"), "black": ("s:s", "s:c"), "blue": ("s:d",), "green": ("s:c",)}
_RANK_LABELS = ["r:" + g for g in ("2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A")]


def _rotated(mask: np.ndarray, angle: float) -> np.ndarray:
    h, w = mask.shape
    d = int(np.hypot(w, h)) + 2
    m = np.zeros((d, d), np.uint8)
    m[(d - h) // 2:(d - h) // 2 + h, (d - w) // 2:(d - w) // 2 + w] = mask * 255
    M = cv2.getRotationMatrix2D((d / 2, d / 2), angle, 1.0)
    return (cv2.warpAffine(m, M, (d, d)) > 100).astype(np.uint8)


def _best_match(mask: np.ndarray, bank: GlyphBank, allowed=None):
    """Bank match; retried at small rotations when unsure (fanned / tilted cards)."""
    best = bank.match(mask, allowed=allowed)
    if best is None:
        return None
    if not is_certain(best.score, best.score - best.second):
        for a in ROTATIONS:
            m = bank.match(_rotated(mask, a), allowed=allowed)
            if m is not None and m.score > best.score + 0.03:
                best = m
    return best


def classify(g: Glyph, bank: GlyphBank, allowed=None) -> None:
    m = _best_match(g.mask, bank, allowed)
    if m is not None:
        g.label, g.score, g.second = m.label, m.score, m.second


def _merge(a: Glyph, b: Glyph) -> Glyph:
    x0, y0 = min(a.x, b.x), min(a.y, b.y)
    x1, y1 = max(a.right, b.right), max(a.bottom, b.bottom)
    m = np.zeros((y1 - y0, x1 - x0), np.uint8)
    m[a.y - y0:a.bottom - y0, a.x - x0:a.right - x0] |= a.mask
    m[b.y - y0:b.bottom - y0, b.x - x0:b.right - x0] |= b.mask
    return Glyph(x0, y0, x1 - x0, y1 - y0, m, a.color)


def join_tens(glyphs: list[Glyph], bank: GlyphBank) -> list[Glyph]:
    """Join a "1" and a "0" written as two separate blobs into one "10"."""
    glyphs = sorted(glyphs, key=lambda g: (g.x, g.y))
    used: set[int] = set()
    out = []
    for i, a in enumerate(glyphs):
        if i in used:
            continue
        if a.label in ("x:1", "r:J", "r:7") or a.w < 0.45 * a.h:
            for j, b in enumerate(glyphs):
                if j <= i or j in used or b.color != a.color:
                    continue
                gap = b.x - a.right
                if not (-2 <= gap <= 0.45 * a.h and abs(b.y - a.y) < 0.25 * a.h and 0.75 < b.h / a.h < 1.33):
                    continue
                zero = bank.match(b.mask, allowed=["x:0"])
                if b.label != "x:0" and (zero is None or zero.score < 0.45 or b.label.startswith("s:")):
                    break
                merged = _merge(a, b)
                m = bank.match(merged.mask, allowed=["r:10"])
                if m and m.score > 0.40:
                    other = bank.match(merged.mask, allowed=[lab for lab in _RANK_LABELS if lab != "r:10"])
                    merged.label, merged.score = "r:10", m.score
                    merged.second = other.score if other else 0.0
                    out.append(merged)
                    used.update((i, j))
                break
        if i not in used:
            out.append(a)
    return out


def split_index(g: Glyph, bank: GlyphBank) -> tuple[Glyph, Glyph] | None:
    """Split a blob where rank and suit touch (small tables): rank on top / left, suit below / right."""
    m = g.mask
    h, w = m.shape
    best = None
    for axis, length in ((0, h), (1, w)):
        if length < 10:
            continue
        prof = m.sum(axis=1 - axis).astype(np.float32)
        lo, hi = int(length * 0.38), int(length * 0.80)
        if hi <= lo:
            continue
        cut = lo + int(np.argmin(prof[lo:hi]))
        if prof[cut] > 0.25 * prof.max():
            continue
        if axis == 0:
            a_m, b_m = m[:cut], m[cut:]
            a = Glyph(g.x, g.y, w, cut, a_m, g.color)
            b = Glyph(g.x, g.y + cut, w, h - cut, b_m, g.color)
        else:
            a_m, b_m = m[:, :cut], m[:, cut:]
            a = Glyph(g.x, g.y, cut, h, a_m, g.color)
            b = Glyph(g.x + cut, g.y, w - cut, h, b_m, g.color)
        if a_m.sum() < 8 or b_m.sum() < 8:
            continue
        a = _tight(a)
        b = _tight(b)
        rm = _best_match(a.mask, bank, allowed=_RANK_LABELS)
        sm = _best_match(b.mask, bank, allowed=_SUIT_FOR_COLOR.get(g.color, ("s:c", "s:d", "s:h", "s:s")))
        if rm is None or sm is None or rm.score < 0.45 or sm.score < 0.45:
            continue
        score = min(rm.score, sm.score)
        if best is None or score > best[0]:
            a.label, a.score, a.second = rm.label, rm.score, rm.second
            b.label, b.score, b.second = sm.label, sm.score, sm.second
            best = (score, a, b)
    return (best[1], best[2]) if best else None


def _tight(g: Glyph) -> Glyph:
    ys, xs = np.nonzero(g.mask)
    if len(xs) == 0:
        return g
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    return Glyph(g.x + int(x0), g.y + int(y0), int(x1 - x0), int(y1 - y0), g.mask[y0:y1, x0:x1], g.color)


SMALL_SUIT_H = 16


def _rotated_ink(ink: np.ndarray, angle: float) -> np.ndarray:
    h, w = ink.shape
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(ink, M, (w, h))


LOBE_MIN_H = 13
LOBE_MARGIN = 0.12


def upper_concavities(mask: np.ndarray) -> int:
    """Deep concavities of the outline in the upper 55 % of a symbol."""
    m = np.pad((mask > 0).astype(np.uint8), 2)
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs:
        return 0
    c = max(cs, key=cv2.contourArea)
    hull = cv2.convexHull(c, returnPoints=False)
    if hull is None or len(hull) < 4:
        return 0
    try:
        d = cv2.convexityDefects(c, hull)
    except cv2.error:
        return 0
    if d is None:
        return 0
    _x, y, _w, h = cv2.boundingRect(c)
    n = 0
    for _s, _e, fi, dist in d.reshape(-1, 4):
        if c[fi][0][1] - y < 0.55 * h and dist / 256.0 / h > 0.06:
            n += 1
    return n


def match_suit(s: Glyph, bank: GlyphBank):
    """Suit of glyph ``s`` among the shapes allowed by its colour.

    Shape scores (binary mask, also at small rotations) are averaged with
    grey-level scores at native size for small symbols; the margin is the gap
    between the best and the second suit of the combined score.
    """
    from .glyphs import Match

    allowed = _SUIT_FOR_COLOR.get(s.color)
    shape: dict[str, float] = bank.label_scores(s.mask, allowed)
    for a in SUIT_ROTATIONS:
        for lab, sc in bank.label_scores(_rotated(s.mask, a), allowed).items():
            shape[lab] = max(shape.get(lab, -9.0), sc)
    combined = dict(shape)
    if s.h < SMALL_SUIT_H and s.ink is not None:
        grey = bank.small_suit_scores(s.ink, allowed)
        for a in SUIT_ROTATIONS:
            for lab, sc in bank.small_suit_scores(_rotated_ink(s.ink, a), allowed).items():
                grey[lab] = max(grey.get(lab, -9.0), sc)
        combined = {lab: (shape.get(lab, 0.0) + grey.get(lab, 0.0)) / 2 for lab in set(shape) | set(grey)}
    if not combined:
        return None
    ranked = sorted(combined.items(), key=lambda kv: kv[1], reverse=True)
    if len(ranked) > 1 and s.h >= LOBE_MIN_H and ranked[0][1] - ranked[1][1] < LOBE_MARGIN:
        # spade/club and heart/diamond look alike when tilted or blurred; the number of
        # concavities in the upper part does not change with a small tilt (club 2, spade
        # 0-1; heart 1, diamond 0).  It only confirms the shape match, never overrides it.
        n = upper_concavities(s.mask)
        expect = {"s:c": n >= 2, "s:s": n <= 1, "s:h": n == 1, "s:d": n == 0}
        top, nxt = ranked[0][0], ranked[1][0]
        if expect.get(top) and not expect.get(nxt):
            return Match(top, ranked[0][1], ranked[0][1] - LOBE_MARGIN)
    second = ranked[1][1] if len(ranked) > 1 else -1.0
    if len(ranked) == 1:   # colour leaves a single suit (4-colour deck): margin from the shape itself
        second = min(ranked[0][1] - 0.2, 0.3)
    return Match(ranked[0][0], ranked[0][1], second)


def confirm_with_pip(card: FoundCard, glyphs: list[Glyph], used: set[int], bank: GlyphBank,
                     others: list[FoundCard] = ()) -> None:
    """Cross-check a small index suit with the card's large central pip, when there is one."""
    r, s = card.rank_glyph, card.suit_glyph
    if r is None or s is None:
        return
    best = None
    for g in glyphs:
        if id(g) in used or g.color != s.color or g.h < 1.3 * s.h or g.h > 4.5 * r.h:
            continue
        if abs(np.log((g.w / g.h) / (s.w / s.h))) > 0.5:   # clipped by an overlapping card
            continue
        if not (r.x - 0.2 * r.h <= g.x <= r.x + 4.0 * r.h and r.y <= g.y <= r.y + 4.5 * r.h):
            continue
        # another card's index between this index and the pip: the pip belongs to that card
        if any(o is not card and o.rank_glyph is not None and r.x + 0.5 * r.w < o.x <= g.cx
               and abs(o.y - r.y) < 2.5 * r.h for o in others):
            continue
        d = float(np.hypot(g.cx - s.cx, g.cy - s.cy))
        if best is None or d < best[0]:
            best = (d, g)
    if best is None:
        return
    pm = match_suit(best[1], bank)
    if pm is None or not is_certain(pm.score, pm.score - pm.second):
        return
    if pm.label == s.label:
        # two independent symbols of the card agree: as sure as a clear single read
        card.suit_score = max(card.suit_score, pm.score)
        card.suit_margin = max(card.suit_margin, pm.score - pm.second, PIP_AGREE_MARGIN)
    elif (s.h < SMALL_SUIT_CERTAIN_H and best[1].h >= LOBE_MIN_H
          and is_certain(pm.score, pm.score - pm.second, LOBE_MARGIN)
          and pm.label in _SUIT_FOR_COLOR.get(s.color, ())):
        # an index suit of a few pixels is less reliable than the card's large pip
        card.card = (card.card & ~3) | SUITS.index(pm.label[2:])
        card.suit_score, card.suit_margin = pm.score, pm.score - pm.second
        card.note = ""
    elif card.suit_margin < 0.15 or pm.score - pm.second >= 0.10:
        card.note = f"seme incerto: indice {s.label[2:]}, centro {pm.label[2:]}"


def pair_index(glyphs: list[Glyph], bank: GlyphBank, report: ScanReport) -> list[FoundCard]:
    ranks = []
    for g in glyphs:
        if not g.label.startswith("r:") or g.score < REJECT_SCORE:
            continue
        sm = bank.match(g.mask, allowed=["s:c", "s:d", "s:h", "s:s"])
        if sm is not None and sm.score > g.score + 0.05:
            continue            # looks more like a suit symbol (e.g. a card's central pip)
        ranks.append(g)
    suits = [g for g in glyphs if g.color in _SUIT_FOR_COLOR]
    taken: set[int] = set()       # glyphs already used (as suit or rank)
    found: list[FoundCard] = []
    suit_cache: dict[int, object] = {}

    def suit_match(s: Glyph):
        if id(s) not in suit_cache:
            suit_cache[id(s)] = match_suit(s, bank)
        return suit_cache[id(s)]

    # top-to-bottom: an index's suit is consumed before it could be mistaken for a rank
    for r in sorted(ranks, key=lambda g: (g.y, g.x)):
        if id(r) in taken:
            continue
        best = None
        for s in suits:
            if s is r or id(s) in taken or not 0.35 < s.h / r.h < 3.2:
                continue
            if r.color in _SUIT_FOR_COLOR and s.color != r.color:
                continue          # rank and suit of one index always share their colour
            below = (r.y + 0.5 * r.h <= s.y and s.y - r.bottom < 1.3 * r.h
                     and min(s.right, r.right + 0.6 * r.w) - max(s.x, r.x - 0.6 * r.w) > 0)
            beside = abs(s.cy - r.cy) < 0.6 * r.h and 0 <= s.x - r.right < 0.8 * r.h
            if not (below or beside):
                continue
            sm = suit_match(s)
            if sm is None or sm.score < REJECT_SCORE:
                continue
            d = float(np.hypot(s.cx - r.cx, s.cy - r.cy))
            if best is None or d < best[0]:
                best = (d, s)
        if best is None:
            parts = split_index(r, bank)
            if parts is not None:
                rr, ss = parts
                card = RANKS.index(RANK_TO_CODE[rr.label[2:]]) * 4 + SUITS.index(ss.label[2:])
                found.append(FoundCard(card, rr.x, rr.y, rr.h, rr.score, rr.margin, ss.score, ss.margin, rr, ss,
                                       note=""))
                continue
            report.candidates.append({"x": int(r.x), "y": int(r.y), "h": int(r.h), "rank": r.label[2:],
                                      "score": round(float(r.score), 3), "why": "nessun seme sotto o accanto"})
            continue
        s = best[1]
        sm = suit_match(s)
        s.label, s.score, s.second = sm.label, sm.score, sm.second
        taken.update((id(s), id(r)))
        note = ""
        for o in glyphs:   # an unexplained glyph glued to the rank: maybe a "10" not joined
            if o is r or o is s or o.color != r.color or not 0.7 < o.h / r.h < 1.4:
                continue
            if 0 <= o.x - r.right < 0.35 * r.h and abs(o.y - r.y) < 0.3 * r.h:
                note = "valore ambiguo (forse 10)"
        rank = RANK_TO_CODE[r.label[2:]]
        card = RANKS.index(rank) * 4 + SUITS.index(s.label[2:])
        alts = []
        rm = bank.match(r.mask, allowed=[lab for lab in _RANK_LABELS if lab != r.label])
        if rm is not None and rm.score > REJECT_SCORE:
            alts.append(rm.label[2:])
        found.append(FoundCard(card, r.x, r.y, r.h, r.score, r.margin, s.score, s.score - s.second, r, s, alts,
                               note=note))
    index_ids = {id(f.suit_glyph) for f in found} | {id(f.rank_glyph) for f in found}
    for f in found:
        confirm_with_pip(f, glyphs, index_ids, bank, found)
    report.pairs = len(found)
    return found


def detect_cards(img: np.ndarray, bank: GlyphBank | None = None, report: ScanReport | None = None) -> list[FoundCard]:
    """Every readable card index on the image (duplicates resolved, uncertain ones kept)."""
    bank = bank or default_bank()
    report = report or ScanReport(image_size=(img.shape[1], img.shape[0]))
    found: list[FoundCard] = []
    for i, (sat, val) in enumerate(LIGHT_PASSES):
        report.light_pass = i + 1
        report.text_rejected = 0
        report.candidates = []
        light = light_mask(img, sat, val)
        glyphs = drop_text(ink_holes(img, light, report), report)
        for g in glyphs:
            classify(g, bank)
        glyphs = [g for g in glyphs if (g.label and g.score >= REJECT_SCORE) or g.color in _SUIT_FOR_COLOR]
        report.glyphs_read = sum(1 for g in glyphs if g.label)
        glyphs = join_tens(glyphs, bank)
        found = pair_index(glyphs, bank, report)
        if sum(1 for f in found if f.certain) >= 2:
            break
    # the same card cannot be on the table twice: keep the most confident read
    best: dict[int, FoundCard] = {}
    out = []
    for f in sorted(found, key=lambda f: -f.confidence):
        if f.card in best:
            f.note = f"duplicato di {f.text}"
            report.problems.append(f"{f.text} letto due volte: tenuta la lettura più sicura")
        else:
            best[f.card] = f
        out.append(f)
    return out


# ---------------------------------------------------------------- step 4: roles
def _row_chain(row: list[FoundCard]) -> list[FoundCard]:
    """Longest run of horizontally consecutive cards (regular spacing)."""
    row = sorted(row, key=lambda c: c.x)
    if not row:
        return []
    best, cur = [], [row[0]]
    for a, b in zip(row, row[1:]):
        if b.x - a.x <= 8 * a.glyph_h:
            cur.append(b)
        else:
            if len(cur) > len(best):
                best = cur
            cur = [b]
    return cur if len(cur) > len(best) else best


def assign_roles(cards: list[FoundCard], width: int, height: int) -> TableRead:
    read = TableRead()
    if not cards:
        return read
    cx, cy = width / 2, height / 2
    best_row: list[FoundCard] = []
    best_key = None
    for seed in cards:
        row = [c for c in cards if abs(c.y - seed.y) < 0.6 * seed.glyph_h
               and 0.75 < c.glyph_h / seed.glyph_h < 1.33]
        row = _row_chain(row)
        if len(row) < 3:
            continue
        while len(row) > 5:
            row.remove(max(row, key=lambda c: abs(c.x - cx)))
        rx = sum(c.x for c in row) / len(row)
        ry = sum(c.y for c in row) / len(row)
        key = (len(row), -float(np.hypot((rx - cx) / width, (ry - cy) / height)))
        if best_key is None or key > best_key:
            best_key, best_row = key, row
    remaining = [c for c in cards if c not in best_row]
    read.board = sorted(best_row, key=lambda c: c.x)

    best_pair, best_score = None, None
    for i, a in enumerate(remaining):
        for b in remaining[i + 1:]:
            u = (a.glyph_h + b.glyph_h) / 2
            if abs(a.y - b.y) > 2.5 * u or abs(a.x - b.x) > 9 * u or not 0.7 < a.glyph_h / b.glyph_h < 1.43:
                continue
            px, py = (a.x + b.x) / 2, (a.y + b.y) / 2
            score = py / height - 0.6 * abs(px - cx) / width + 0.5 * u / height
            if read.board and py < max(c.y for c in read.board):
                score -= 0.5   # the hero sits below the board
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


def assign_by_slots(cards: list[FoundCard], slots: dict[str, tuple[int, int, int, int]]) -> TableRead:
    """Roles from calibrated slots: a card belongs to the slot containing its rank glyph."""
    read = TableRead(by_profile=True)
    taken: set[int] = set()
    placed: dict[str, FoundCard] = {}
    for name, (x, y, w, h) in slots.items():
        inside = [c for c in cards if id(c) not in taken
                  and x <= c.x + (c.rank_glyph.w if c.rank_glyph else 0) / 2 <= x + w
                  and y <= c.y + c.glyph_h / 2 <= y + h]
        if inside:
            c = max(inside, key=lambda c: c.confidence)
            placed[name] = c
            taken.add(id(c))
    read.hole = [placed[n] for n in ("hole1", "hole2") if n in placed]
    for n in ("flop1", "flop2", "flop3", "turn", "river"):
        if n not in placed:
            break
        read.board.append(placed[n])
    read.others = [c for c in cards if id(c) not in taken]
    return read


def keep_sure_roles(read: TableRead) -> TableRead:
    """Drop unsure cards from the roles: hole keeps its sure cards, the board its sure prefix."""
    read.hole = [c for c in read.hole if c.certain]
    board = []
    for c in read.board:
        if not c.certain:
            break
        board.append(c)
    read.board = board
    read.others = [c for c in read.others if c.certain]
    return read


# ---------------------------------------------------------------- entry point
def read_table(img: np.ndarray, bank: GlyphBank | None = None, roi: tuple[int, int, int, int] | None = None,
               slots: dict[str, tuple[int, int, int, int]] | None = None) -> TableRead:
    """Read the cards on a screenshot.

    The image is always processed at its original resolution.  ``roi``
    (x, y, w, h in original pixels) restricts the search to the table area;
    ``slots`` (name → rectangle in original pixels) assigns roles from a
    calibration instead of the layout heuristics.  All returned coordinates
    are in the original image.
    """
    t0 = time.perf_counter()
    H, W = img.shape[:2]
    report = ScanReport(image_size=(W, H))
    ox = oy = 0
    work = img
    if roi is not None:
        x, y, w, h = (int(v) for v in roi)
        x, y = max(0, x), max(0, y)
        w, h = min(w, W - x), min(h, H - y)
        if w > 20 and h > 20:
            work = img[y:y + h, x:x + w]
            ox, oy = x, y
            report.roi = (x, y, w, h)
    report.processed_size = (work.shape[1], work.shape[0])
    cards = detect_cards(work, bank, report)
    sure = [c for c in cards if c.certain]
    unsure = []
    for c in cards:
        if c.certain:
            continue
        if c.suit_score < UNCERTAIN_MIN_SUIT:
            # too unlike any suit to be worth showing (UI text such as "40"): diagnostics only
            report.candidates.append({"x": int(c.x), "y": int(c.y), "h": int(c.glyph_h), "rank": c.text[0],
                                      "score": round(float(c.rank_score), 3),
                                      "why": f"seme poco somigliante ({c.suit_score:.2f})"})
            continue
        unsure.append(c)
    # roles come from the layout of every card found (an unsure flop card still marks the
    # board row, so the two sure ones are not taken for the hole cards); only sure cards
    # are then kept in a role
    if slots:
        shifted = {k: (x - ox, y - oy, w, h) for k, (x, y, w, h) in slots.items()}
        read = assign_by_slots(sure + unsure, shifted)
    else:
        read = assign_roles(sure + unsure, work.shape[1], work.shape[0])
    read = keep_sure_roles(read)
    read.uncertain = unsure
    read.report = report
    # back to original-image coordinates
    for c in cards:
        c.x += ox
        c.y += oy
        for g in (c.rank_glyph, c.suit_glyph):
            if g is not None:
                g.x += ox
                g.y += oy
    for cand in report.candidates:
        cand["x"] += ox
        cand["y"] += oy
    _explain_failures(read)
    report.elapsed = time.perf_counter() - t0
    return read


def _explain_failures(read: TableRead) -> None:
    rep = read.report
    if rep.ink_holes == 0:
        rep.problems.append("Nessun simbolo scuro dentro zone chiare: carte non visibili, troppo scure "
                            "o screenshot del monitor sbagliato")
    elif rep.pairs == 0:
        rep.problems.append(f"{rep.ink_holes} simboli trovati ma nessuna coppia valore+seme riconosciuta")
    if len(read.hole) < 2:
        if read.uncertain:
            rep.problems.append("Carte personali forse tra le incerte: "
                                + ", ".join(f"{c.text}? (valore {c.rank_score:.2f}, seme {c.suit_score:.2f})"
                                            for c in read.uncertain))
        else:
            rep.problems.append("Nessuna coppia di carte sotto il board: carte personali non visibili "
                                "o indice (valore/seme nell'angolo) coperto")
    if read.uncertain:
        rep.problems.append(f"{len(read.uncertain)} carte lette con poca sicurezza: non inserite")


# ---------------------------------------------------------------- learning, diagnostics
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
    n = 0
    for c in read.hole + read.board:
        if c.confidence < min_conf:
            learn_correction(c, c.card, bank)
            n += 1
    return n


def user_glyph_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "glyphs"


SURE_COLOR = (60, 200, 60)      # BGR
UNSURE_COLOR = (0, 170, 255)
CANDIDATE_COLOR = (60, 60, 230)


def draw_overlay(img: np.ndarray, read: TableRead) -> np.ndarray:
    """Copy of ``img`` with every read drawn: green = sure, orange = uncertain, red = rank without suit."""
    out = img.copy()
    roles = {id(c): "M" for c in read.hole}
    roles.update({id(c): ("F", "F", "F", "T", "R")[i] for i, c in enumerate(read.board)})
    if read.report.roi:
        x, y, w, h = read.report.roi
        cv2.rectangle(out, (x, y), (x + w, y + h), (255, 200, 0), 2)
    for c in read.hole + read.board + read.others + read.uncertain:
        x, y, w, h = c.index_box
        col = SURE_COLOR if c.certain else UNSURE_COLOR
        cv2.rectangle(out, (x, y), (x + w, y + h), col, 2)
        tag = f"{roles.get(id(c), '')} {c.text}{'' if c.certain else '?'}".strip()
        fs = max(0.4, min(1.0, c.glyph_h / 30))
        (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, fs, 1)
        cv2.rectangle(out, (x, y - th - 6), (x + tw + 6, y), col, -1)
        cv2.putText(out, tag, (x + 3, y - 4), cv2.FONT_HERSHEY_SIMPLEX, fs, (0, 0, 0), 1, cv2.LINE_AA)
        # confidence (rank / suit) under the box
        conf = f"{c.rank_score:.2f}/{c.suit_score:.2f}"
        cs = fs * 0.75
        (cw, chh), _ = cv2.getTextSize(conf, cv2.FONT_HERSHEY_SIMPLEX, cs, 1)
        cv2.rectangle(out, (x, y + h), (x + cw + 4, y + h + chh + 5), col, -1)
        cv2.putText(out, conf, (x + 2, y + h + chh + 2), cv2.FONT_HERSHEY_SIMPLEX, cs, (0, 0, 0), 1, cv2.LINE_AA)
    for cand in read.report.candidates:
        cv2.rectangle(out, (cand["x"] - 2, cand["y"] - 2), (cand["x"] + cand["h"], cand["y"] + cand["h"] + 2),
                      CANDIDATE_COLOR, 1)
    return out


def save_debug(directory: Path, img: np.ndarray, read: TableRead, keep: int = 10) -> Path:
    """Store screenshot, overlay and JSON report of a scan (local folder only)."""
    from .capture import save_image

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
    save_image(img, directory / f"scan-{stamp}.png")
    save_image(draw_overlay(img, read), directory / f"scan-{stamp}-overlay.png")
    path = directory / f"scan-{stamp}.json"
    path.write_text(json.dumps(read.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    for old in sorted(directory.glob("scan-*.json"))[:-keep]:
        stem = old.name[:-5]
        for p in (old, directory / f"{stem}.png", directory / f"{stem}-overlay.png"):
            p.unlink(missing_ok=True)
    return path
