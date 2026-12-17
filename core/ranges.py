"""Starting-hand ranges: the 13×13 matrix, weighted ranges and notation.

Grid convention (as in most poker tools)::

    row i, col j with ranks ordered A, K, Q … 2
    i == j  -> pocket pair            (6 combos)
    i <  j  -> suited hand  (upper)   (4 combos)
    i >  j  -> offsuit hand (lower)   (12 combos)

A :class:`Range` maps hand classes such as ``"AKs"`` to a weight in
``[0, 1]`` (the fraction of that class's combos included).  Ranges support
standard notation (``"QQ+, AKs, KTs-K7s, ATo+, 22-55, AK"``), JSON
import/export, coverage and comparison.

No third-party dependencies.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from itertools import combinations
from typing import Iterable, Iterator

from .cards import RANKS, CardError, card_str

GRID_RANKS = RANKS[::-1]  # "AKQJT98765432"
POSITIONS = ("UTG", "MP", "CO", "BTN", "SB", "BB")
TOTAL_COMBOS = 1326


class RangeError(ValueError):
    pass


def hand_class_at(row: int, col: int) -> str:
    a, b = GRID_RANKS[row], GRID_RANKS[col]
    if row == col:
        return a + b
    if row < col:
        return a + b + "s"
    return b + a + "o"


def grid_position(hand_class: str) -> tuple[int, int]:
    hc = normalize_class(hand_class)
    i, j = GRID_RANKS.index(hc[0]), GRID_RANKS.index(hc[1])
    if len(hc) == 2:
        return i, i
    return (i, j) if hc[2] == "s" else (j, i)


ALL_CLASSES: tuple[str, ...] = tuple(hand_class_at(r, c) for r in range(13) for c in range(13))


def normalize_class(text: str) -> str:
    t = text.strip()
    if len(t) not in (2, 3):
        raise RangeError(f"Mano non valida: {text!r}")
    a, b = t[0].upper(), t[1].upper()
    if a not in RANKS or b not in RANKS:
        raise RangeError(f"Mano non valida: {text!r}")
    if RANKS.index(a) < RANKS.index(b):
        a, b = b, a
    if a == b:
        if len(t) == 3:
            raise RangeError(f"Una coppia non può essere suited/offsuit: {text!r}")
        return a + b
    if len(t) == 2:
        raise RangeError(f"Specificare 's' o 'o' per {text!r}")
    s = t[2].lower()
    if s not in "so":
        raise RangeError(f"Suffisso non valido in {text!r}")
    return a + b + s


def class_combos(hand_class: str) -> list[tuple[int, int]]:
    """All concrete two-card combos (card ints, high card first) of a class."""
    hc = normalize_class(hand_class)
    ra, rb = RANKS.index(hc[0]), RANKS.index(hc[1])
    out = []
    if ra == rb:
        for s1, s2 in combinations(range(4), 2):
            out.append((ra * 4 + s1, rb * 4 + s2))
    elif hc[2] == "s":
        for s in range(4):
            out.append((ra * 4 + s, rb * 4 + s))
    else:
        for s1 in range(4):
            for s2 in range(4):
                if s1 != s2:
                    out.append((ra * 4 + s1, rb * 4 + s2))
    return out


def class_size(hand_class: str) -> int:
    hc = normalize_class(hand_class)
    return 6 if len(hc) == 2 else (4 if hc[2] == "s" else 12)


def hand_to_class(c1: int, c2: int) -> str:
    """Hand class of two concrete cards, e.g. (As, Kd) -> 'AKo'."""
    r1, r2 = c1 >> 2, c2 >> 2
    if r1 < r2:
        r1, r2, c1, c2 = r2, r1, c2, c1
    if r1 == r2:
        return RANKS[r1] * 2
    return RANKS[r1] + RANKS[r2] + ("s" if (c1 & 3) == (c2 & 3) else "o")


# ---------------------------------------------------------------- notation
_TOKEN = re.compile(r"^([2-9TJQKA])([2-9TJQKA])([so]?)(\+?)$", re.I)
_DASH = re.compile(r"^([2-9TJQKA])([2-9TJQKA])([so]?)-([2-9TJQKA])([2-9TJQKA])([so]?)$", re.I)
_WEIGHT = re.compile(r"^(.*?)(?::|@)\s*([0-9.]+)(%?)$")


def _expand_token(tok: str) -> list[str]:
    t = tok.strip()
    m = _DASH.match(t)
    if m:
        a1, b1, s1, a2, b2, s2 = (x.upper() if i % 3 != 2 else x.lower() for i, x in enumerate(m.groups()))
        if s1 != s2:
            raise RangeError(f"Intervallo con suffissi diversi: {tok!r}")
        if a1 == b1 and a2 == b2:  # pairs: 22-55
            lo, hi = sorted((RANKS.index(a1), RANKS.index(a2)))
            return [RANKS[r] * 2 for r in range(lo, hi + 1)]
        if a1 != a2:
            raise RangeError(f"Intervallo non valido: {tok!r} (la prima carta deve coincidere)")
        hi_r = RANKS.index(a1)
        lo, hi = sorted((RANKS.index(b1), RANKS.index(b2)))
        if hi >= hi_r:
            raise RangeError(f"Intervallo non valido: {tok!r}")
        return _with_suffix([a1 + RANKS[r] for r in range(lo, hi + 1)], s1)
    m = _TOKEN.match(t)
    if not m:
        raise RangeError(f"Notazione non riconosciuta: {tok!r}")
    a, b, s, plus = m.group(1).upper(), m.group(2).upper(), m.group(3).lower(), m.group(4)
    ia, ib = RANKS.index(a), RANKS.index(b)
    if ia < ib:
        a, b, ia, ib = b, a, ib, ia
    if a == b:
        if s:
            raise RangeError(f"Una coppia non può avere suffisso: {tok!r}")
        if plus:
            return [RANKS[r] * 2 for r in range(ia, 13)]
        return [a + a]
    if plus:  # ATs+ -> ATs, AJs, AQs, AKs
        return _with_suffix([a + RANKS[r] for r in range(ib, ia)], s)
    return _with_suffix([a + b], s)


def _with_suffix(bases: list[str], s: str) -> list[str]:
    if s:
        return [b + s for b in bases]
    return [b + x for b in bases for x in ("s", "o")]


@dataclass(frozen=True)
class WeightedCombo:
    cards: tuple[int, int]
    weight: float


class Range:
    """Weighted set of the 169 starting-hand classes."""

    def __init__(self, weights: dict[str, float] | None = None, name: str = "") -> None:
        self.name = name
        self._w: dict[str, float] = {}
        for k, v in (weights or {}).items():
            self.set(k, v)

    # -- construction ---------------------------------------------------
    @classmethod
    def parse(cls, text: str, name: str = "") -> "Range":
        """Parse notation such as ``"QQ+, AKs, AQo:0.5, KTs-K7s, 76s@50%"``."""
        rng = cls(name=name)
        for raw in re.split(r"[,\s]+", text.strip()):
            if not raw:
                continue
            weight = 1.0
            m = _WEIGHT.match(raw)
            body = raw
            if m:
                body, num, pct = m.group(1), float(m.group(2)), m.group(3)
                weight = num / 100.0 if pct or num > 1 else num
            for hc in _expand_token(body):
                rng.set(hc, weight)
        return rng

    @classmethod
    def full(cls) -> "Range":
        return cls({hc: 1.0 for hc in ALL_CLASSES}, name="Any two")

    @classmethod
    def from_json(cls, text: str) -> "Range":
        data = json.loads(text)
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict) -> "Range":
        if not isinstance(data, dict) or "hands" not in data:
            raise RangeError("JSON del range non valido: manca 'hands'")
        hands = data["hands"]
        if not isinstance(hands, dict):
            raise RangeError("'hands' deve essere un oggetto {mano: peso}")
        return cls({k: float(v) for k, v in hands.items()}, name=str(data.get("name", "")))

    # -- mutation -------------------------------------------------------
    def set(self, hand_class: str, weight: float) -> None:
        hc = normalize_class(hand_class)
        w = float(weight)
        if not 0.0 <= w <= 1.0:
            raise RangeError(f"Peso fuori intervallo [0,1] per {hc}: {weight}")
        if w == 0.0:
            self._w.pop(hc, None)
        else:
            self._w[hc] = w

    def clear(self) -> None:
        self._w.clear()

    # -- queries --------------------------------------------------------
    def weight(self, hand_class: str) -> float:
        return self._w.get(normalize_class(hand_class), 0.0)

    def __contains__(self, hand_class: str) -> bool:
        return self.weight(hand_class) > 0

    def __len__(self) -> int:
        return len(self._w)

    def items(self) -> Iterator[tuple[str, float]]:
        for hc in ALL_CLASSES:
            if hc in self._w:
                yield hc, self._w[hc]

    def combo_count(self) -> float:
        """Weighted number of combos (out of 1326)."""
        return sum(class_size(hc) * w for hc, w in self._w.items())

    def coverage(self) -> float:
        """Weighted fraction of all 1326 starting combos (0..1)."""
        return self.combo_count() / TOTAL_COMBOS

    def combos(self, dead: Iterable[int] = ()) -> list[WeightedCombo]:
        """Concrete combos with their weight, excluding any with dead cards."""
        dead_set = set(dead)
        out = []
        for hc, w in self.items():
            for a, b in class_combos(hc):
                if a not in dead_set and b not in dead_set:
                    out.append(WeightedCombo((a, b), w))
        return out

    def to_notation(self) -> str:
        """Compact, lossless textual form (one token per class, weights as %)."""
        parts = []
        for hc, w in self.items():
            parts.append(hc if w == 1.0 else f"{hc}:{round(w * 100, 2):g}%")
        return ", ".join(parts)

    def to_dict(self) -> dict:
        return {"format": "effe-range", "version": 1, "name": self.name,
                "hands": {hc: w for hc, w in self.items()}}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    def copy(self) -> "Range":
        return Range(dict(self._w), self.name)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Range) and self._w == other._w

    def __repr__(self) -> str:
        return f"Range({self.name!r}, {len(self)} classes, {self.coverage():.1%})"


@dataclass(frozen=True)
class RangeComparison:
    both: list[str]
    only_a: list[str]
    only_b: list[str]
    overlap_combos: float  # weighted by min(wa, wb)
    coverage_a: float
    coverage_b: float

    @property
    def overlap_of_a(self) -> float:
        total = self.coverage_a * TOTAL_COMBOS
        return self.overlap_combos / total if total else 0.0


def compare_ranges(a: Range, b: Range) -> RangeComparison:
    both, only_a, only_b = [], [], []
    overlap = 0.0
    for hc in ALL_CLASSES:
        wa, wb = a.weight(hc), b.weight(hc)
        if wa and wb:
            both.append(hc)
            overlap += class_size(hc) * min(wa, wb)
        elif wa:
            only_a.append(hc)
        elif wb:
            only_b.append(hc)
    return RangeComparison(both, only_a, only_b, overlap, a.coverage(), b.coverage())


def parse_hand_or_range(text: str) -> tuple[int, int] | Range:
    """Interpret user input as either a concrete hand (``"AsKd"``) or a range."""
    from .cards import parse_cards

    t = text.strip()
    try:
        cards = parse_cards(t)
        if len(cards) == 2:
            return (cards[0], cards[1])
    except CardError:
        pass
    return Range.parse(t)


# ---------------------------------------------------------------- presets
# Illustrative 6-max opening ranges, editable by the user.  They are generic
# study starting points, NOT solver output.
DEFAULT_POSITION_RANGES: dict[str, str] = {
    "UTG": "77+, ATs+, KTs+, QTs+, JTs, T9s, 98s, AJo+, KQo",
    "MP": "66+, A9s+, A5s, KTs+, QTs+, J9s+, T9s, 98s, 87s, ATo+, KJo+",
    "CO": "44+, A2s+, K8s+, Q9s+, J9s+, T8s+, 97s+, 86s+, 76s, 65s, A9o+, KTo+, QTo+, JTo",
    "BTN": "22+, A2s+, K4s+, Q6s+, J7s+, T7s+, 96s+, 85s+, 75s+, 64s+, 54s, A4o+, K9o+, Q9o+, J9o+, T9o, 98o",
    "SB": "22+, A2s+, K5s+, Q7s+, J7s+, T7s+, 97s+, 86s+, 75s+, 65s, 54s, A7o+, KTo+, QTo+, JTo",
    "BB": "22+, A2s+, K2s+, Q5s+, J7s+, T7s+, 96s+, 86s+, 75s+, 64s+, 54s, A2o+, K8o+, Q9o+, J9o+, T8o+, 98o",
}


def default_position_range(position: str) -> Range:
    if position not in DEFAULT_POSITION_RANGES:
        raise RangeError(f"Posizione sconosciuta: {position}")
    return Range.parse(DEFAULT_POSITION_RANGES[position], name=position)


def combo_str(combo: tuple[int, int]) -> str:
    return card_str(combo[0]) + card_str(combo[1])
