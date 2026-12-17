"""Outs and improvement probabilities (exact, by enumeration of the runouts).

Definitions used by EFFE (stated in the UI as well):

* **Improvement out** (no opponent hand given): an unseen card that raises the
  hero's hand category *and* whose new category is better than what the board
  alone would show with that card (so a card that only pairs the board for
  everybody is not counted).
* **Winning out** (opponent hands given): an unseen card that turns the hero
  from behind (or tied) to strictly ahead of every opponent on the next street.
  **Tying outs** are reported separately.

Probabilities are exact: every remaining card / pair of cards is enumerated.
The "rule of 2 and 4" approximation is reported only as a comparison.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from math import comb
from typing import Sequence

from .cards import FULL_DECK, CardError, ensure_unique
from .evaluator import HandCategory, evaluate, score_category


def partial_category(cards: Sequence[int]) -> HandCategory:
    """Category of fewer than five cards, from rank multiplicities only."""
    if len(cards) >= 5:
        return score_category(evaluate(cards))
    shape = sorted(Counter(c >> 2 for c in cards).values(), reverse=True)
    if shape and shape[0] == 4:
        return HandCategory.FOUR_OF_A_KIND
    if shape and shape[0] == 3:
        return HandCategory.THREE_OF_A_KIND
    if shape[:2] == [2, 2]:
        return HandCategory.TWO_PAIR
    if shape and shape[0] == 2:
        return HandCategory.ONE_PAIR
    return HandCategory.HIGH_CARD


def _cat_rank(cat: HandCategory) -> int:
    """Royal flush is display-only: compare it as a straight flush."""
    return min(int(cat), int(HandCategory.STRAIGHT_FLUSH))


@dataclass
class OutsResult:
    street: str                       # "flop" or "turn"
    current_category: HandCategory
    unseen: int
    outs: list[int]                   # improvement or winning outs
    tie_outs: list[int] = field(default_factory=list)
    out_categories: dict[int, HandCategory] = field(default_factory=dict)
    vs_opponents: bool = False
    p_next_card: float = 0.0          # P(hit an out on the next card), exact
    p_by_river: float = 0.0           # P(hit at least one out by the river), exact (flop only)
    p_improve_by_river: float = 0.0   # P(final category > current), exact over all runouts
    final_distribution: dict[HandCategory, float] = field(default_factory=dict)
    rule_of_2_4: float = 0.0          # approximation for comparison

    @property
    def count(self) -> int:
        return len(self.outs)


def compute_outs(hole: Sequence[int], board: Sequence[int],
                 opponents: Sequence[Sequence[int]] = (), dead: Sequence[int] = ()) -> OutsResult:
    hole, board = list(hole), list(board)
    if len(hole) != 2:
        raise CardError("Servono 2 hole cards")
    if len(board) not in (3, 4):
        raise CardError("Gli outs si calcolano su flop (3 carte) o turn (4 carte)")
    opp = [list(o) for o in opponents]
    for o in opp:
        if len(o) != 2:
            raise CardError("Ogni avversario deve avere 2 carte")
    known = hole + board + [c for o in opp for c in o] + list(dead)
    ensure_unique(known)
    known_set = set(known)
    unseen = [c for c in FULL_DECK if c not in known_set]

    current_score = evaluate(hole + board)
    current_cat = score_category(current_score)
    result = OutsResult("flop" if len(board) == 3 else "turn", current_cat, len(unseen), [],
                        vs_opponents=bool(opp))

    for c in unseen:
        nb = board + [c]
        hero = evaluate(hole + nb)
        if opp:
            before_best = max(evaluate(o + board) for o in opp)
            best_opp = max(evaluate(o + nb) for o in opp)
            if current_score > before_best:
                continue  # already ahead: not an out by definition
            if hero > best_opp:
                result.outs.append(c)
                result.out_categories[c] = score_category(hero)
            elif hero == best_opp:
                result.tie_outs.append(c)
        else:
            new_cat = score_category(hero)
            board_cat = partial_category(nb)
            if _cat_rank(new_cat) > _cat_rank(current_cat) and _cat_rank(new_cat) > _cat_rank(board_cat):
                result.outs.append(c)
                result.out_categories[c] = new_cat

    n_out, n = len(result.outs), len(unseen)
    result.p_next_card = n_out / n if n else 0.0
    if result.street == "flop":
        result.p_by_river = 1 - comb(n - n_out, 2) / comb(n, 2) if n >= 2 else 0.0
        result.rule_of_2_4 = min(1.0, n_out * 0.04)
    else:
        result.p_by_river = result.p_next_card
        result.rule_of_2_4 = min(1.0, n_out * 0.02)

    # Exact distribution of the hero's final category over every runout.
    need = 5 - len(board)
    dist: Counter = Counter()
    total = 0
    improved = 0
    base = _cat_rank(current_cat)
    for runout in combinations(unseen, need):
        cat = score_category(evaluate(hole + board + list(runout)))
        dist[cat] += 1
        total += 1
        if _cat_rank(cat) > base:
            improved += 1
    result.final_distribution = {k: v / total for k, v in sorted(dist.items())}
    result.p_improve_by_river = improved / total
    return result
