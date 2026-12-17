"""Texas Hold'em hand evaluator.

Two layers:

* :func:`evaluate` — a fast scorer for 5, 6 or 7 cards (card ints).  It returns
  a single ``int`` where a higher value is a stronger hand and equal values
  are exact ties.  Used in the hot loops of the probability engine.
* :func:`analyze` — a descriptive analysis (best five cards, category,
  kickers, human readable description and the reasoning behind the
  classification).  Used by the Hand Analyzer UI.

Score layout (``int``)::

    category << 20 | r1 << 16 | r2 << 12 | r3 << 8 | r4 << 4 | r5

``category`` follows :class:`HandCategory` (0 = High Card … 8 = Straight
Flush) and ``r1..r5`` are rank indexes (0 = deuce … 12 = ace) in order of
significance.  A Royal Flush is the highest Straight Flush; it shares the
Straight Flush score space and gets its own display category.

The module is pure Python and has no third-party dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from itertools import combinations
from typing import Sequence

from .cards import RANK_NAMES, RANK_PLURALS, RANKS, CardError, card_str, ensure_unique


class HandCategory(IntEnum):
    HIGH_CARD = 0
    ONE_PAIR = 1
    TWO_PAIR = 2
    THREE_OF_A_KIND = 3
    STRAIGHT = 4
    FLUSH = 5
    FULL_HOUSE = 6
    FOUR_OF_A_KIND = 7
    STRAIGHT_FLUSH = 8
    ROYAL_FLUSH = 9  # display-only: scored as the best STRAIGHT_FLUSH

    @property
    def label(self) -> str:
        return CATEGORY_LABELS[self]


CATEGORY_LABELS = {
    HandCategory.HIGH_CARD: "High Card",
    HandCategory.ONE_PAIR: "One Pair",
    HandCategory.TWO_PAIR: "Two Pair",
    HandCategory.THREE_OF_A_KIND: "Three of a Kind",
    HandCategory.STRAIGHT: "Straight",
    HandCategory.FLUSH: "Flush",
    HandCategory.FULL_HOUSE: "Full House",
    HandCategory.FOUR_OF_A_KIND: "Four of a Kind",
    HandCategory.STRAIGHT_FLUSH: "Straight Flush",
    HandCategory.ROYAL_FLUSH: "Royal Flush",
}

# --------------------------------------------------------------------------
# Lookup tables over 13-bit rank masks (bit i set = rank index i present).
# --------------------------------------------------------------------------

_POPCOUNT = [bin(m).count("1") for m in range(1 << 13)]


def _build_straight_table() -> list[int]:
    """``table[mask]`` = (highest straight rank index + 1) or 0 if none."""
    windows = []
    for high in range(12, 3, -1):  # A-high (12) down to 6-high (4)
        windows.append((high, sum(1 << r for r in range(high - 4, high + 1))))
    wheel = (1 << 12) | 0b1111  # A,2,3,4,5 -> five-high (index 3)
    table = [0] * (1 << 13)
    for mask in range(1 << 13):
        for high, w in windows:
            if mask & w == w:
                table[mask] = high + 1
                break
        else:
            if mask & wheel == wheel:
                table[mask] = 3 + 1
    return table


def _build_top5_table() -> list[int]:
    """``table[mask]`` = packed top-5 ranks of the mask (for flush/high card)."""
    table = [0] * (1 << 13)
    for mask in range(1 << 13):
        packed = 0
        n = 0
        for r in range(12, -1, -1):
            if mask >> r & 1:
                packed |= r << (16 - 4 * n)
                n += 1
                if n == 5:
                    break
        table[mask] = packed
    return table


_STRAIGHT = _build_straight_table()
_TOP5 = _build_top5_table()

_C = 20  # category shift


def evaluate(cards: Sequence[int]) -> int:
    """Score the best five-card hand among 5 to 7 cards (higher is better).

    No validation is performed here for speed; use :func:`evaluate_checked`
    or :func:`analyze` on untrusted input.
    """
    suit_masks = [0, 0, 0, 0]
    counts = [0] * 13
    for c in cards:
        r = c >> 2
        suit_masks[c & 3] |= 1 << r
        counts[r] += 1

    for m in suit_masks:
        if _POPCOUNT[m] >= 5:
            # With at most 7 cards a flush excludes quads and full houses.
            s = _STRAIGHT[m]
            if s:
                return (8 << _C) | ((s - 1) << 16)
            return (5 << _C) | _TOP5[m]

    quad = -1
    trips: list[int] = []
    pairs: list[int] = []
    rank_mask = 0
    for r in range(12, -1, -1):
        n = counts[r]
        if n:
            rank_mask |= 1 << r
            if n == 4:
                quad = r
            elif n == 3:
                trips.append(r)
            elif n == 2:
                pairs.append(r)

    if quad >= 0:
        kicker = _highest(rank_mask & ~(1 << quad))
        return (7 << _C) | (quad << 16) | (kicker << 12)

    if trips and (len(trips) > 1 or pairs):
        t = trips[0]
        p = trips[1] if len(trips) > 1 else -1
        if pairs and pairs[0] > p:
            p = pairs[0]
        return (6 << _C) | (t << 16) | (p << 12)

    s = _STRAIGHT[rank_mask]
    if s:
        return (4 << _C) | ((s - 1) << 16)

    if trips:
        t = trips[0]
        rest = rank_mask & ~(1 << t)
        k1 = _highest(rest)
        k2 = _highest(rest & ~(1 << k1))
        return (3 << _C) | (t << 16) | (k1 << 12) | (k2 << 8)

    if len(pairs) >= 2:
        p1, p2 = pairs[0], pairs[1]
        k = _highest(rank_mask & ~(1 << p1) & ~(1 << p2))
        return (2 << _C) | (p1 << 16) | (p2 << 12) | (k << 8)

    if pairs:
        p = pairs[0]
        rest = rank_mask & ~(1 << p)
        k1 = _highest(rest)
        rest &= ~(1 << k1)
        k2 = _highest(rest)
        rest &= ~(1 << k2)
        k3 = _highest(rest)
        return (1 << _C) | (p << 16) | (k1 << 12) | (k2 << 8) | (k3 << 4)

    return _TOP5[rank_mask]


def _highest(mask: int) -> int:
    return mask.bit_length() - 1


def evaluate_checked(cards: Sequence[int]) -> int:
    """Like :func:`evaluate` but validates count and duplicates first."""
    cards = list(cards)
    if not 5 <= len(cards) <= 7:
        raise CardError(f"Servono da 5 a 7 carte, ricevute {len(cards)}")
    ensure_unique(cards)
    return evaluate(cards)


def score_category(score: int) -> HandCategory:
    cat = HandCategory(score >> _C)
    if cat == HandCategory.STRAIGHT_FLUSH and (score >> 16) & 0xF == 12:
        return HandCategory.ROYAL_FLUSH
    return cat


def score_ranks(score: int) -> list[int]:
    """Unpack the five significance slots of a score (unused slots are 0)."""
    return [(score >> s) & 0xF for s in (16, 12, 8, 4, 0)]


def compare(a: Sequence[int], b: Sequence[int]) -> int:
    """Compare two hands: ``1`` if *a* wins, ``-1`` if *b* wins, ``0`` tie."""
    sa, sb = evaluate(a), evaluate(b)
    return (sa > sb) - (sa < sb)


# --------------------------------------------------------------------------
# Descriptive analysis
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class HandAnalysis:
    score: int
    category: HandCategory
    best_five: tuple[int, ...]
    kickers: tuple[int, ...]  # card ints used only as kickers
    description: str
    reasoning: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return self.category.label

    @property
    def best_five_str(self) -> str:
        return " ".join(card_str(c) for c in self.best_five)

    @property
    def kickers_str(self) -> str:
        return " ".join(card_str(c) for c in self.kickers)


# Number of "core" ranks (non-kicker) per category in a 5 card hand.
_KICKER_FROM = {
    HandCategory.HIGH_CARD: 1,       # top card is the hand, the other 4 kick
    HandCategory.ONE_PAIR: 2,
    HandCategory.TWO_PAIR: 4,
    HandCategory.THREE_OF_A_KIND: 3,
    HandCategory.FOUR_OF_A_KIND: 4,
}


def analyze(hole: Sequence[int], board: Sequence[int] = ()) -> HandAnalysis:
    """Analyse the best five-card hand made from ``hole`` + ``board``.

    ``hole`` must contain two cards, ``board`` 3 to 5 cards (or a total of 5–7
    cards when ``board`` is empty, which allows analysing arbitrary hands).
    """
    hole = list(hole)
    board = list(board)
    if board and len(hole) != 2:
        raise CardError("Servono esattamente 2 hole cards")
    if board and not 3 <= len(board) <= 5:
        raise CardError("Il board deve contenere da 3 a 5 carte")
    all_cards = hole + board
    if not 5 <= len(all_cards) <= 7:
        raise CardError(f"Servono da 5 a 7 carte in totale, ricevute {len(all_cards)}")
    ensure_unique(all_cards)

    best_score = -1
    best: tuple[int, ...] = ()
    for combo in combinations(all_cards, 5):
        s = evaluate(combo)
        if s > best_score:
            best_score, best = s, combo
    # Prefer, among equivalent five-card sets, the one using more hole cards
    # is unnecessary for value; keep deterministic ordering instead.
    category = score_category(best_score)
    ordered = _order_five(best, best_score)
    nk = _KICKER_FROM.get(category)
    kickers = tuple(ordered[nk:]) if nk is not None else ()
    description = _describe(category, best_score)
    reasoning = _reasoning(category, best_score, ordered, kickers, hole, all_cards)
    return HandAnalysis(best_score, category, tuple(ordered), kickers, description, reasoning)


def _order_five(five: Sequence[int], score: int) -> list[int]:
    """Order five cards by significance: groups first, then kickers.

    For wheels (A-2-3-4-5) the ace is placed last.
    """
    by_rank: dict[int, list[int]] = {}
    for c in five:
        by_rank.setdefault(c >> 2, []).append(c)
    groups = sorted(by_rank.items(), key=lambda kv: (len(kv[1]), kv[0]), reverse=True)
    ordered = [c for _, cs in groups for c in sorted(cs, reverse=True)]
    cat = HandCategory(score >> _C)
    if cat in (HandCategory.STRAIGHT, HandCategory.STRAIGHT_FLUSH) and (score >> 16) & 0xF == 3:
        ordered = ordered[1:] + ordered[:1]  # 5-4-3-2-A
    return ordered


def _r(i: int) -> str:
    return RANK_NAMES[RANKS[i]]


def _rp(i: int) -> str:
    return RANK_PLURALS[RANKS[i]]


def _describe(cat: HandCategory, score: int) -> str:
    r = score_ranks(score)
    if cat == HandCategory.ROYAL_FLUSH:
        return "Royal Flush"
    if cat == HandCategory.STRAIGHT_FLUSH:
        return f"Straight Flush, {_r(r[0])}-high"
    if cat == HandCategory.FOUR_OF_A_KIND:
        return f"Four of a Kind, {_rp(r[0])} ({_r(r[1])} kicker)"
    if cat == HandCategory.FULL_HOUSE:
        return f"Full House, {_rp(r[0])} full of {_rp(r[1])}"
    if cat == HandCategory.FLUSH:
        return f"Flush, {_r(r[0])}-high"
    if cat == HandCategory.STRAIGHT:
        return f"Straight, {_r(r[0])}-high" + (" (wheel)" if r[0] == 3 else "")
    if cat == HandCategory.THREE_OF_A_KIND:
        return f"Three of a Kind, {_rp(r[0])}"
    if cat == HandCategory.TWO_PAIR:
        return f"Two Pair, {_rp(r[0])} and {_rp(r[1])} ({_r(r[2])} kicker)"
    if cat == HandCategory.ONE_PAIR:
        return f"One Pair, {_rp(r[0])}"
    return f"High Card, {_r(r[0])}"


def _reasoning(cat, score, ordered, kickers, hole, all_cards) -> list[str]:
    five = " ".join(card_str(c) for c in ordered)
    lines = [f"Migliore combinazione di 5 carte su {len(all_cards)}: {five}."]
    r = score_ranks(score)
    if cat == HandCategory.ROYAL_FLUSH:
        lines.append("Scala A-K-Q-J-T tutta dello stesso seme: la mano più alta possibile.")
    elif cat == HandCategory.STRAIGHT_FLUSH:
        lines.append(f"Cinque carte consecutive dello stesso seme, carta alta {RANKS[r[0]]}.")
        if r[0] == 3:
            lines.append("Scala 'wheel': l'Asso vale 1 (A-2-3-4-5).")
    elif cat == HandCategory.FOUR_OF_A_KIND:
        lines.append(f"Quattro carte di rank {RANKS[r[0]]}.")
    elif cat == HandCategory.FULL_HOUSE:
        lines.append(f"Tris di {RANKS[r[0]]} più coppia di {RANKS[r[1]]}; il tris decide il confronto.")
    elif cat == HandCategory.FLUSH:
        lines.append("Cinque carte dello stesso seme non consecutive; il confronto avviene carta per carta.")
    elif cat == HandCategory.STRAIGHT:
        lines.append(f"Cinque carte consecutive di semi diversi, carta alta {RANKS[r[0]]}.")
        if r[0] == 3:
            lines.append("Scala 'wheel': l'Asso vale 1 (A-2-3-4-5), è la scala più bassa.")
    elif cat == HandCategory.THREE_OF_A_KIND:
        lines.append(f"Tre carte di rank {RANKS[r[0]]}.")
    elif cat == HandCategory.TWO_PAIR:
        lines.append(f"Coppia di {RANKS[r[0]]} e coppia di {RANKS[r[1]]}; prima la coppia alta, poi la bassa, poi il kicker.")
    elif cat == HandCategory.ONE_PAIR:
        lines.append(f"Coppia di {RANKS[r[0]]}.")
    else:
        lines.append("Nessuna combinazione: conta la carta più alta, poi le successive.")
    if kickers:
        lines.append("Kicker: " + " ".join(card_str(c) for c in kickers) + " (decidono in caso di parità).")
    used_hole = [c for c in hole if c in ordered]
    if len(all_cards) > 5 and hole:
        if not used_hole:
            lines.append("Nessuna hole card è usata: si gioca il board.")
        else:
            lines.append(f"Hole cards utilizzate: {len(used_hole)} di {len(hole)}.")
    return lines
