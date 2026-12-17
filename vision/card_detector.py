"""Card recognition by template matching (OpenCV, no machine learning).

For every calibrated slot the crop is compared with the 52 card templates of
the active template set using normalised cross-correlation
(``cv2.TM_CCOEFF_NORMED`` on colour images), over a few scales so that a
slightly imprecise calibration still works.  The best score is the
*confidence*; the gap to the second-best card is reported as *margin*.
Results below the profile threshold are flagged for manual review.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from core.cards import FULL_DECK, card_str, parse_card

from .calibration import CalibrationProfile, Slot
from .capture import load_image, save_image

EMPTY_STD_THRESHOLD = 12.0   # uniform crop (felt, no card)


def bundled_templates_dir() -> Path:
    """Templates shipped with the app (also inside a PyInstaller bundle)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "vision" / "templates"


@dataclass
class Detection:
    slot: str
    card: int | None
    confidence: float
    margin: float
    empty: bool = False
    needs_review: bool = False

    @property
    def card_text(self) -> str:
        if self.empty:
            return "vuoto"
        return card_str(self.card) if self.card is not None else "?"


class TemplateSet:
    """A named set of up to 52 card images (``<dir>/<card>.png``)."""

    def __init__(self, name: str, directory: Path) -> None:
        self.name = name
        self.directory = Path(directory)
        self.templates: dict[int, np.ndarray] = {}
        self.reload()

    def reload(self) -> None:
        self.templates.clear()
        if not self.directory.exists():
            return
        for p in self.directory.glob("*.png"):
            try:
                card = parse_card(p.stem)
            except ValueError:
                continue
            self.templates[card] = load_image(p)

    @property
    def complete(self) -> bool:
        return len(self.templates) == 52

    @property
    def missing(self) -> list[int]:
        return [c for c in FULL_DECK if c not in self.templates]

    def add(self, card: int, image: np.ndarray) -> None:
        if image.size == 0:
            raise ValueError("Immagine vuota")
        self.directory.mkdir(parents=True, exist_ok=True)
        save_image(image, self.directory / f"{card_str(card)}.png")
        self.templates[card] = image.copy()


def generate_default_templates(directory: Path) -> int:
    """(Re)create EFFE's synthetic default template set."""
    from .synthetic import render_card

    directory.mkdir(parents=True, exist_ok=True)
    for c in FULL_DECK:
        save_image(render_card(c), directory / f"{card_str(c)}.png")
    return 52


class CardDetector:
    SCALES = (1.0, 0.94, 0.88, 0.82)

    def __init__(self, templates: TemplateSet) -> None:
        if not templates.templates:
            raise ValueError(f"Il set di template '{templates.name}' è vuoto")
        self.templates = templates

    def match(self, crop: np.ndarray, exclude: set[int] | None = None) -> tuple[int | None, float, float]:
        """Best (card, confidence, margin) for a crop."""
        if crop.size == 0:
            return None, 0.0, 0.0
        ch, cw = crop.shape[:2]
        scores: list[tuple[float, int]] = []
        for card, tpl in self.templates.templates.items():
            if exclude and card in exclude:
                continue
            th, tw = tpl.shape[:2]
            fit = min(cw / tw, ch / th)
            best = -1.0
            for s in self.SCALES:
                w, h = int(tw * fit * s), int(th * fit * s)
                if w < 8 or h < 8:
                    continue
                t = cv2.resize(tpl, (w, h), interpolation=cv2.INTER_AREA)
                res = cv2.matchTemplate(crop, t, cv2.TM_CCOEFF_NORMED)
                v = float(res.max())
                if v > best:
                    best = v
            scores.append((best, card))
        if not scores:
            return None, 0.0, 0.0
        scores.sort(reverse=True)
        top, card = scores[0]
        second = scores[1][0] if len(scores) > 1 else -1.0
        return card, max(0.0, top), max(0.0, top - second)

    @staticmethod
    def is_empty(crop: np.ndarray) -> bool:
        if crop.size == 0:
            return True
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        return float(gray.std()) < EMPTY_STD_THRESHOLD

    def detect(self, image: np.ndarray, profile: CalibrationProfile) -> list[Detection]:
        """Recognise every calibrated slot; never assigns the same card twice."""
        out: list[Detection] = []
        used: set[int] = set()
        for slot in profile.slots:
            crop = profile.crop(image, slot)
            if self.is_empty(crop):
                out.append(Detection(slot.name, None, 0.0, 0.0, empty=True))
                continue
            card, conf, margin = self.match(crop, exclude=used)
            if card is not None:
                used.add(card)
            out.append(Detection(slot.name, card, conf, margin,
                                 needs_review=conf < profile.threshold or margin < 0.02))
        return out

    def learn(self, image: np.ndarray, slot: Slot, card: int, profile: CalibrationProfile) -> None:
        """Store the crop of ``slot`` as the template for ``card``."""
        self.templates.add(card, profile.crop(image, slot))
