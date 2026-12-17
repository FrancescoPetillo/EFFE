"""Board texture analysis (deterministic, rule-based).

Reports suit pattern, pairing, connectedness, the possible draws and the
current nut hand (found by enumerating every two-card holding).  The
"wetness" score is a transparent heuristic documented in :func:`analyze_board`.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from typing import Sequence

from .cards import FULL_DECK, RANKS, CardError, ensure_unique
from .evaluator import HandCategory, evaluate, score_category


@dataclass
class BoardTexture:
    cards: tuple[int, ...]
    suit_pattern: str            # rainbow / two-tone / monotone / ...
    max_suit: int
    pairing: str                 # unpaired / paired / two pair / trips / ...
    flush_possible: bool
    flush_draw_possible: bool
    straight_possible: bool
    straight_draw_possible: bool
    high_card: str
    connectedness: int           # max number of board ranks inside any 5-rank window
    wetness: int                 # 0 (very dry) .. 10 (very wet)
    nut_category: HandCategory
    nut_examples: list[tuple[int, int]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def wetness_label(self) -> str:
        if self.wetness <= 2:
            return "Molto secco"
        if self.wetness <= 4:
            return "Secco"
        if self.wetness <= 6:
            return "Medio"
        if self.wetness <= 8:
            return "Bagnato"
        return "Molto bagnato"


_WINDOWS = [frozenset([12, 0, 1, 2, 3])] + [frozenset(range(lo, lo + 5)) for lo in range(0, 9)]


def analyze_board(board: Sequence[int], dead: Sequence[int] = ()) -> BoardTexture:
    board = list(board)
    if not 3 <= len(board) <= 5:
        raise CardError("Il board deve contenere da 3 a 5 carte")
    ensure_unique(board + list(dead))

    suits = Counter(c & 3 for c in board)
    max_suit = max(suits.values())
    n = len(board)
    if max_suit == 1:
        suit_pattern = "rainbow"
    elif max_suit == n:
        suit_pattern = "monotone"
    elif max_suit == 2 and n == 3:
        suit_pattern = "two-tone"
    elif max_suit == 2 and list(suits.values()).count(2) == 2:
        suit_pattern = "double two-tone"
    else:
        suit_pattern = f"{max_suit} dello stesso seme"

    ranks = [c >> 2 for c in board]
    rc = sorted(Counter(ranks).values(), reverse=True)
    if rc[0] == 4:
        pairing = "quads"
    elif rc[0] == 3 and len(rc) > 1 and rc[1] >= 2:
        pairing = "full house"
    elif rc[0] == 3:
        pairing = "trips"
    elif rc[:2] == [2, 2]:
        pairing = "doppia coppia"
    elif rc[0] == 2:
        pairing = "paired"
    else:
        pairing = "unpaired"

    rset = set(ranks)
    connectedness = max(len(rset & w) for w in _WINDOWS)
    straight_possible = connectedness >= 3
    straight_draw_possible = connectedness >= 2 and n < 5
    flush_possible = max_suit >= 3
    flush_draw_possible = max_suit == 2 and n < 5

    # Transparent heuristic: flush potential + straight potential + high cards
    # density, minus pairing (paired boards reduce the number of strong draws).
    wet = 0
    wet += {1: 0, 2: 2, 3: 4}.get(max_suit, 5)
    wet += {1: 0, 2: 1, 3: 3}.get(connectedness, 4)
    wet += 1 if sum(1 for r in rset if r >= 8) >= 2 else 0  # T+ broadway density
    wet -= 1 if rc[0] >= 2 else 0
    wetness = max(0, min(10, wet))

    # Nut hand: enumerate every holding from the unseen cards.
    unseen = [c for c in FULL_DECK if c not in set(board) | set(dead)]
    best = -1
    examples: list[tuple[int, int]] = []
    for a, b in combinations(unseen, 2):
        s = evaluate((a, b, *board))
        if s > best:
            best, examples = s, [(a, b)]
        elif s == best and len(examples) < 6:
            examples.append((a, b))

    notes = []
    if flush_possible:
        notes.append("Colore già possibile.")
    elif flush_draw_possible:
        notes.append("Progetto di colore possibile.")
    if straight_possible:
        notes.append("Scala già possibile.")
    elif straight_draw_possible:
        notes.append("Progetti di scala possibili.")
    if pairing != "unpaired":
        notes.append(f"Board {pairing}: full house / quads possibili." if pairing != "trips"
                     else "Board con tris: quads e full house possibili.")

    return BoardTexture(
        cards=tuple(board), suit_pattern=suit_pattern, max_suit=max_suit, pairing=pairing,
        flush_possible=flush_possible, flush_draw_possible=flush_draw_possible,
        straight_possible=straight_possible, straight_draw_possible=straight_draw_possible,
        high_card=RANKS[max(ranks)], connectedness=connectedness, wetness=wetness,
        nut_category=score_category(best), nut_examples=examples, notes=notes,
    )
