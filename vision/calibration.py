"""Calibration profiles: where the cards are on a given table layout.

Slot rectangles are stored in *relative* coordinates (0..1 of the captured
image), so a profile keeps working when the table window is resized while
keeping its aspect ratio.  Profiles are JSON files in the user data folder.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

SLOT_NAMES = ("hole1", "hole2", "flop1", "flop2", "flop3", "turn", "river")
SLOT_LABELS = {
    "hole1": "Hole 1", "hole2": "Hole 2", "flop1": "Flop 1", "flop2": "Flop 2",
    "flop3": "Flop 3", "turn": "Turn", "river": "River",
}


@dataclass
class Slot:
    name: str
    x: float
    y: float
    w: float
    h: float

    def validate(self) -> None:
        if self.name not in SLOT_NAMES:
            raise ValueError(f"Slot sconosciuto: {self.name}")
        for v in (self.x, self.y, self.w, self.h):
            if not 0.0 <= v <= 1.0:
                raise ValueError("Le coordinate degli slot devono essere tra 0 e 1")
        if self.w <= 0 or self.h <= 0 or self.x + self.w > 1.0001 or self.y + self.h > 1.0001:
            raise ValueError(f"Rettangolo non valido per {self.name}")

    def to_pixels(self, img_w: int, img_h: int) -> tuple[int, int, int, int]:
        x, y = int(round(self.x * img_w)), int(round(self.y * img_h))
        w, h = max(1, int(round(self.w * img_w))), max(1, int(round(self.h * img_h)))
        return x, y, min(w, img_w - x), min(h, img_h - y)

    @classmethod
    def from_pixels(cls, name: str, x: int, y: int, w: int, h: int, img_w: int, img_h: int) -> "Slot":
        return cls(name, x / img_w, y / img_h, w / img_w, h / img_h)


@dataclass
class CalibrationProfile:
    name: str
    template_set: str = "default"
    threshold: float = 0.80
    monitor: int = 1
    region: dict | None = None  # absolute capture region, optional
    slots: list[Slot] = field(default_factory=list)

    def set_slot(self, slot: Slot) -> None:
        slot.validate()
        self.slots = [s for s in self.slots if s.name != slot.name] + [slot]
        self.slots.sort(key=lambda s: SLOT_NAMES.index(s.name))

    def remove_slot(self, name: str) -> None:
        self.slots = [s for s in self.slots if s.name != name]

    def slot(self, name: str) -> Slot | None:
        return next((s for s in self.slots if s.name == name), None)

    def crop(self, img: np.ndarray, slot: Slot) -> np.ndarray:
        h, w = img.shape[:2]
        x, y, sw, sh = slot.to_pixels(w, h)
        return img[y:y + sh, x:x + sw]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["format"] = "effe-calibration"
        d["version"] = 1
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "CalibrationProfile":
        if d.get("format") != "effe-calibration":
            raise ValueError("File di calibrazione non valido")
        p = cls(name=d["name"], template_set=d.get("template_set", "default"),
                threshold=float(d.get("threshold", 0.80)), monitor=int(d.get("monitor", 1)),
                region=d.get("region"))
        for s in d.get("slots", []):
            p.set_slot(Slot(**s))
        return p

    def save(self, directory: Path) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{safe_name(self.name)}.json"
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> "CalibrationProfile":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def safe_name(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", name.strip()).strip("_")
    return s or "profilo"


def list_profiles(directory: Path) -> list[CalibrationProfile]:
    out = []
    if directory.exists():
        for p in sorted(directory.glob("*.json")):
            try:
                out.append(CalibrationProfile.load(p))
            except (ValueError, KeyError, json.JSONDecodeError):
                continue
    return out
