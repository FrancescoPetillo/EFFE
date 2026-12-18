"""Glyph bank for calibration-free card reading (no machine learning).

A card is read from its *index* (the rank and the suit symbol printed in a
corner).  Every ink blob found on a card face is normalised to a small fixed
grid and compared, by normalised correlation, with a bank of reference glyphs:

* ranks ``2..9, 10, J, Q, K, A`` drawn with several fonts and weights,
* the four suit symbols drawn with several shapes,
* auxiliary ``1`` / ``0`` glyphs, used to join the two halves of a "10".

References come from OpenCV's Hershey fonts and EFFE's own suit shapes
(always available), from the system fonts through Qt when a GUI is running
(see :func:`qt_font_glyphs`), and from glyphs the user confirmed on their own
table (:meth:`GlyphBank.learn`), which makes recognition improve with use.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import cv2
import numpy as np

GW, GH = 20, 28                # normalised glyph grid (width, height)
RANK_GLYPHS = ("2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A")
SUIT_GLYPHS = ("c", "d", "h", "s")
AUX_GLYPHS = ("1", "0")
RANK_TO_CODE = {g: ("T" if g == "10" else g) for g in RANK_GLYPHS}
SUIT_CHARS = {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}

# Fonts commonly used by card decks; missing ones are simply skipped.
QT_FONTS = (
    "Arial", "Arial Black", "Helvetica", "Verdana", "Tahoma", "Segoe UI", "Segoe UI Semibold",
    "Calibri", "Trebuchet MS", "Roboto", "Roboto Condensed", "Open Sans", "Montserrat", "Lato",
    "Times New Roman", "Georgia", "Cambria", "Palatino Linotype", "Book Antiqua", "Impact",
    "Franklin Gothic Medium", "Bahnschrift", "DejaVu Sans", "DejaVu Serif", "Liberation Sans",
    "Liberation Serif", "Noto Sans", "Noto Serif", "Bitstream Charter", "Segoe UI Symbol",
    "Noto Sans Symbols2", "Noto Sans Symbols",
)


def normalise(mask: np.ndarray) -> tuple[np.ndarray, float] | None:
    """Crop a binary glyph mask to its ink and scale it to the GW×GH grid.

    Returns the zero-mean, unit-norm feature vector and the glyph aspect ratio
    (width / height), or ``None`` for an empty mask.
    """
    m = (mask > 0).astype(np.uint8)
    ys, xs = np.nonzero(m)
    if len(xs) == 0:
        return None
    m = m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = m.shape
    v = cv2.resize(m.astype(np.float32), (GW, GH), interpolation=cv2.INTER_AREA)
    v = cv2.GaussianBlur(v, (3, 3), 0.6).ravel()
    v = v - v.mean()
    n = float(np.linalg.norm(v))
    if n < 1e-6:
        # a solid rectangle (e.g. the stem of "1"): keep a constant marker vector
        v = np.full(GW * GH, 1.0 / np.sqrt(GW * GH), np.float32)
    else:
        v = v / n
    return v.astype(np.float32), w / h


@dataclass
class Match:
    label: str
    score: float
    second: float


class GlyphBank:
    """Reference glyphs with nearest-neighbour matching."""

    ASPECT_PENALTY = 0.35

    def __init__(self) -> None:
        self.labels: list[str] = []
        self._vecs: list[np.ndarray] = []
        self._aspects: list[float] = []
        self._matrix: np.ndarray | None = None
        self.user_dir: Path | None = None
        self.raw_suits: list[tuple[str, np.ndarray]] = []   # tight suit masks (for small glyphs)
        self._small_cache: dict[tuple[int, int], tuple[list[str], np.ndarray]] = {}

    def __len__(self) -> int:
        return len(self.labels)

    def add_mask(self, label: str, mask: np.ndarray) -> bool:
        res = normalise(mask)
        if res is None:
            return False
        self.labels.append(label)
        self._vecs.append(res[0])
        self._aspects.append(res[1])
        self._matrix = None
        if label.startswith("s:"):
            m = (mask > 0).astype(np.uint8)
            ys, xs = np.nonzero(m)
            self.raw_suits.append((label, m[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float32)))
            self._small_cache.clear()
        return True

    def match_small_suit(self, ink: np.ndarray, allowed: Iterable[str] | None = None) -> Match | None:
        best = self.small_suit_scores(ink, allowed)
        if not best:
            return None
        ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
        return Match(ranked[0][0], ranked[0][1], ranked[1][1] if len(ranked) > 1 else -1.0)

    def small_suit_scores(self, ink: np.ndarray, allowed: Iterable[str] | None = None) -> dict[str, float]:
        """Suit of a *small* glyph, compared at its own size on grey levels.

        References are shrunk to the glyph's size with area averaging, which
        reproduces the anti-aliasing of a small symbol on screen; the binary
        mask used by :meth:`match` loses exactly that information.
        """
        h, w = ink.shape
        if h < 4 or w < 4 or not self.raw_suits:
            return {}
        key = (h, w)
        if key not in self._small_cache:
            labs, vecs = [], []
            for lab, m in self.raw_suits:
                r = cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA).ravel()
                r = r - r.mean()
                n = float(np.linalg.norm(r))
                if n > 1e-6:
                    labs.append(lab)
                    vecs.append(r / n)
            self._small_cache[key] = (labs, np.stack(vecs) if vecs else np.zeros((0, h * w), np.float32))
        labs, mat = self._small_cache[key]
        v = ink.astype(np.float32).ravel()
        v = v - v.mean()
        n = float(np.linalg.norm(v))
        if n < 1e-6 or len(labs) == 0:
            return {}
        scores = mat @ (v / n)
        best: dict[str, float] = {}
        for lab, sc in zip(labs, scores):
            if allowed is not None and lab not in allowed:
                continue
            if sc > best.get(lab, -9.0):
                best[lab] = float(sc)
        return best

    def _ensure(self) -> None:
        if self._matrix is None:
            self._matrix = np.stack(self._vecs) if self._vecs else np.zeros((0, GW * GH), np.float32)
            self._asp = np.log(np.asarray(self._aspects, np.float32))
            self._lab = np.asarray(self.labels)
            self._uniq, self._lab_id = np.unique(self._lab, return_inverse=True)

    def label_scores(self, mask: np.ndarray, allowed: Iterable[str] | None = None) -> dict[str, float]:
        """Best score per label (same scoring as :meth:`match`)."""
        res = normalise(mask)
        if res is None or not self.labels:
            return {}
        self._ensure()
        vec, aspect = res
        scores = self._matrix @ vec - self.ASPECT_PENALTY * np.abs(self._asp - np.log(aspect))
        out: dict[str, float] = {}
        allowed = set(allowed) if allowed is not None else None
        for lab, sc in zip(self.labels, scores):
            if allowed is not None and lab not in allowed:
                continue
            if sc > out.get(lab, -9.0):
                out[lab] = float(sc)
        return out

    def match(self, mask: np.ndarray, allowed: Iterable[str] | None = None) -> Match | None:
        """Best label for ``mask`` (score = correlation minus an aspect-ratio penalty)."""
        res = normalise(mask)
        if res is None or not self.labels:
            return None
        self._ensure()
        vec, aspect = res
        scores = self._matrix @ vec - self.ASPECT_PENALTY * np.abs(self._asp - np.log(aspect))
        if allowed is not None:
            ok = np.isin(self._lab, list(allowed))
            if not ok.any():
                return None
            scores = np.where(ok, scores, -9.0)
        # best score of every label over all its references: with many fonts the top
        # matches can all be one label, and the runner-up must still be the next label
        per = np.full(len(self._uniq), -9.0, np.float32)
        np.maximum.at(per, self._lab_id, scores.astype(np.float32))
        if allowed is not None:
            per[~np.isin(self._uniq, list(allowed))] = -9.0
        order = np.argsort(per)[::-1]
        top = (str(self._uniq[order[0]]), float(per[order[0]]))
        second = float(per[order[1]]) if len(order) > 1 and per[order[1]] > -9.0 else -1.0
        return Match(top[0], top[1], second)

    # ------------------------------------------------------------ learning
    def learn(self, label: str, mask: np.ndarray) -> None:
        """Add a confirmed glyph from the user's table (persisted if possible)."""
        if not self.add_mask(label, mask):
            return
        if self.user_dir is not None:
            d = self.user_dir / _safe(label)
            d.mkdir(parents=True, exist_ok=True)
            existing = sorted(d.glob("*.png"))
            for old in existing[:-59]:  # keep the 60 most recent per label
                old.unlink(missing_ok=True)
            ok, buf = cv2.imencode(".png", (mask > 0).astype(np.uint8) * 255)
            if ok:
                buf.tofile(str(d / f"{int(time.time() * 1000)}.png"))

    def load_user(self, directory: Path) -> int:
        self.user_dir = Path(directory)
        n = 0
        if not self.user_dir.exists():
            return 0
        for d in self.user_dir.iterdir():
            if not d.is_dir():
                continue
            label = _unsafe(d.name)
            for p in d.glob("*.png"):
                data = np.fromfile(str(p), dtype=np.uint8)
                img = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE) if data.size else None
                if img is not None and self.add_mask(label, img):
                    n += 1
        return n


def _safe(label: str) -> str:
    return label.replace(":", "_")


def _unsafe(name: str) -> str:
    return name.replace("_", ":", 1)


# ---------------------------------------------------------------- built-in references
_HERSHEY = (cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_COMPLEX,
            cv2.FONT_HERSHEY_TRIPLEX, cv2.FONT_HERSHEY_PLAIN)


def _text_mask(text: str, font: int, thickness: int) -> np.ndarray:
    img = np.zeros((160, 220), np.uint8)
    cv2.putText(img, text, (10, 120), font, 3.0, 255, thickness, cv2.LINE_AA)
    return (img > 110).astype(np.uint8)


def hershey_glyphs() -> Iterable[tuple[str, np.ndarray]]:
    for font in _HERSHEY:
        for th in (3, 6, 10):
            for g in RANK_GLYPHS:
                yield "r:" + g, _text_mask(g, font, th)
            for g in AUX_GLYPHS:
                yield "x:" + g, _text_mask(g, font, th)


def shape_glyphs() -> Iterable[tuple[str, np.ndarray]]:
    from .synthetic import _DRAW

    for suit, draw in _DRAW.items():
        for sx, sy in ((1.0, 1.0), (0.85, 1.0), (1.0, 0.85), (1.1, 1.0)):
            img = np.zeros((240, 240), np.uint8)
            draw(img, 120, 120, 160, 255)
            if (sx, sy) != (1.0, 1.0):
                img = cv2.resize(img, None, fx=sx, fy=sy, interpolation=cv2.INTER_AREA)
            yield "s:" + suit, (img > 110).astype(np.uint8)


def qt_font_glyphs(fonts: Iterable[str] = QT_FONTS) -> list[tuple[str, np.ndarray]]:
    """Render rank and suit glyphs with the installed system fonts (needs a Qt GUI app)."""
    try:
        from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication, QImage, QPainter, QColor
        from PySide6.QtCore import Qt
    except Exception:  # Qt not available
        return []
    if QGuiApplication.instance() is None:
        return []
    available = set(QFontDatabase.families())
    out: list[tuple[str, np.ndarray]] = []
    texts = [("r:" + g, g) for g in RANK_GLYPHS] + [("x:" + g, g) for g in AUX_GLYPHS]
    suits = [("s:" + s, ch) for s, ch in SUIT_CHARS.items()]
    for fam in fonts:
        if fam not in available:
            continue
        for weight in (QFont.Weight.Normal, QFont.Weight.Bold):
            f = QFont(fam)
            f.setPixelSize(96)
            f.setWeight(weight)
            for label, text in texts + suits:
                img = QImage(240, 160, QImage.Format.Format_Grayscale8)
                img.fill(0)
                qp = QPainter(img)
                qp.setRenderHint(QPainter.RenderHint.Antialiasing)
                qp.setRenderHint(QPainter.RenderHint.TextAntialiasing)
                qp.setFont(f)
                qp.setPen(QColor(255, 255, 255))
                qp.drawText(img.rect(), Qt.AlignmentFlag.AlignCenter, text)
                qp.end()
                ptr = img.constBits()
                arr = np.frombuffer(ptr, np.uint8, count=img.bytesPerLine() * img.height())
                arr = arr.reshape(img.height(), img.bytesPerLine())[:, :img.width()]
                mask = (arr > 110).astype(np.uint8)
                if label.startswith("s:") and not _plausible_suit(mask):
                    continue  # font has no real suit glyph (fallback box etc.)
                if mask.any():
                    out.append((label, mask))
    return out


def _plausible_suit(mask: np.ndarray) -> bool:
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n < 2:
        return False
    big = stats[1:, cv2.CC_STAT_AREA].max()
    ys, xs = np.nonzero(mask)
    fill = mask.sum() / max(1, (np.ptp(ys) + 1) * (np.ptp(xs) + 1))
    return big > 200 and fill > 0.35  # filled symbol, not an outline box


_DEFAULT: GlyphBank | None = None


def default_bank(user_dir: Path | None = None, use_qt: bool = True) -> GlyphBank:
    """Shared bank: built-in references (+ system fonts via Qt) + the user's glyphs."""
    global _DEFAULT
    if _DEFAULT is None:
        bank = GlyphBank()
        for label, m in hershey_glyphs():
            bank.add_mask(label, m)
        for label, m in shape_glyphs():
            bank.add_mask(label, m)
        if use_qt:
            for label, m in qt_font_glyphs():
                bank.add_mask(label, m)
        _DEFAULT = bank
    if user_dir is not None and _DEFAULT.user_dir is None:
        _DEFAULT.load_user(user_dir)
    return _DEFAULT


def reset_default_bank() -> None:
    global _DEFAULT
    _DEFAULT = None
