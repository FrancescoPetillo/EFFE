"""Statistics over recorded hands.

Only hands with a recorded ``result`` contribute to profit, win rate and
bb/100; hands without a result are counted separately and never imputed.
Real, simulated and study hands are reported per source so that actual data
is never mixed silently with simulations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from core.ranges import POSITIONS
from database.models import HandRecord


@dataclass
class GroupStats:
    hands: int = 0
    with_result: int = 0
    won: int = 0
    lost: int = 0
    net_chips: float = 0.0
    net_bb: float = 0.0

    def add(self, h: HandRecord) -> None:
        self.hands += 1
        if h.result is None:
            return
        self.with_result += 1
        self.net_chips += h.result
        self.net_bb += h.result / h.big_blind
        if h.result > 0:
            self.won += 1
        elif h.result < 0:
            self.lost += 1

    @property
    def win_rate(self) -> float | None:
        """Share of hands (with a result) that were won."""
        return self.won / self.with_result if self.with_result else None

    @property
    def bb_per_100(self) -> float | None:
        return self.net_bb / self.with_result * 100 if self.with_result else None


@dataclass
class Report:
    total: GroupStats
    by_source: dict[str, GroupStats]
    by_position: dict[str, GroupStats]
    by_hand_type: dict[str, GroupStats]
    by_hand_class: dict[str, GroupStats]
    cumulative_bb: list[float] = field(default_factory=list)   # running net (bb), hands with result
    cumulative_chips: list[float] = field(default_factory=list)

    @property
    def unrecorded(self) -> int:
        return self.total.hands - self.total.with_result


def hand_type(hand_class: str) -> str:
    """Coarse starting-hand family used for 'results by hand type'."""
    if not hand_class:
        return "Sconosciuta"
    hi, lo = hand_class[0], hand_class[1]
    broad = "AKQJT"
    if len(hand_class) == 2:
        return "Coppie alte (TT+)" if hi in broad else "Coppie medio-basse"
    suited = hand_class.endswith("s")
    if hi in broad and lo in broad:
        return "Broadway suited" if suited else "Broadway offsuit"
    if hi == "A":
        return "Ax suited" if suited else "Ax offsuit"
    gap = "23456789TJQKA".index(hi) - "23456789TJQKA".index(lo)
    if suited and gap <= 2:
        return "Suited connectors/gappers"
    return "Altre suited" if suited else "Altre offsuit"


def build_report(hands: Iterable[HandRecord]) -> Report:
    total = GroupStats()
    by_source: dict[str, GroupStats] = {}
    by_position: dict[str, GroupStats] = {p: GroupStats() for p in POSITIONS}
    by_type: dict[str, GroupStats] = {}
    by_class: dict[str, GroupStats] = {}
    cum_bb: list[float] = []
    cum_chips: list[float] = []
    run_bb = run_chips = 0.0
    for h in hands:
        total.add(h)
        by_source.setdefault(h.source, GroupStats()).add(h)
        if h.position:
            by_position.setdefault(h.position, GroupStats()).add(h)
        by_type.setdefault(hand_type(h.hand_class), GroupStats()).add(h)
        by_class.setdefault(h.hand_class, GroupStats()).add(h)
        if h.result is not None:
            run_bb += h.result / h.big_blind
            run_chips += h.result
            cum_bb.append(run_bb)
            cum_chips.append(run_chips)
    by_position = {k: v for k, v in by_position.items() if v.hands}
    return Report(total, by_source, by_position, by_type, by_class, cum_bb, cum_chips)
