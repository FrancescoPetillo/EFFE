"""Range Manager: turns what the user declares into ranges the solver can use."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from core.cards import CardError
from core.ranges import Range, RangeError
from strategy.matrix import expand


@dataclass
class ResolvedRange:
    label: str
    range: Range | None           # None = any two cards
    combos: int                   # live combos after card removal
    weight: float                 # weighted live combos

    @property
    def text(self) -> str:
        return "qualsiasi mano" if self.range is None else self.range.to_notation()


class RangeManager:
    """Parses, names and checks the ranges of a solve."""

    def __init__(self, library=None) -> None:
        self.library = library                # optional ranges.library.RangeLibrary

    def parse(self, text: str, label: str = "") -> Range | None:
        """Notation, ``@name`` of a saved custom range, or empty / ``random`` for any two cards."""
        t = text.strip()
        if not t or t.lower() in ("random", "any", "any two", "qualsiasi", "*"):
            return None
        if t.startswith("@"):
            if self.library is None:
                raise RangeError("Libreria dei range non disponibile")
            r = self.library.get_custom(t[1:].strip())
            if r is None:
                raise RangeError(f"Range salvato non trovato: {t[1:].strip()}")
            return r
        r = Range.parse(t, name=label)
        if not len(r):
            raise RangeError("Il range è vuoto")
        return r

    def resolve(self, text: str, board: list[int], label: str = "", dead: tuple[int, ...] = ()) -> ResolvedRange:
        r = self.parse(text, label)
        try:
            combos, w = expand(r, list(board) + list(dead))
        except CardError as exc:
            raise RangeError(str(exc)) from None
        return ResolvedRange(label, r, int(len(combos)), float(np.sum(w)))
