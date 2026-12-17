"""Independent, deliberately naive hand evaluator used only as a test oracle.

It shares no code or tables with :mod:`core.evaluator`: hands are classified
from first principles (sorted ranks, Counter of ranks, set of suits) and
7-card hands are scored as the maximum over all 21 five-card subsets.
"""

from collections import Counter
from itertools import combinations


def _rank(c):
    return c // 4 + 2  # 2..14


def _suit(c):
    return c % 4


def classify5(cards):
    ranks = sorted((_rank(c) for c in cards), reverse=True)
    suits = {_suit(c) for c in cards}
    flush = len(suits) == 1
    uniq = sorted(set(ranks), reverse=True)
    straight_high = None
    if len(uniq) == 5:
        if uniq[0] - uniq[4] == 4:
            straight_high = uniq[0]
        elif uniq == [14, 5, 4, 3, 2]:
            straight_high = 5
    cnt = Counter(ranks)
    # groups ordered by (count desc, rank desc)
    groups = sorted(cnt.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)
    shape = [n for _, n in groups]
    order = [r for r, _ in groups]
    if straight_high and flush:
        return (8, [straight_high])
    if shape == [4, 1]:
        return (7, order)
    if shape == [3, 2]:
        return (6, order)
    if flush:
        return (5, ranks)
    if straight_high:
        return (4, [straight_high])
    if shape == [3, 1, 1]:
        return (3, order)
    if shape == [2, 2, 1]:
        return (2, order)
    if shape == [2, 1, 1, 1]:
        return (1, order)
    return (0, ranks)


def best_of(cards):
    return max(classify5(c) for c in combinations(cards, 5))
