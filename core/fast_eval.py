"""Vectorised (NumPy) hand evaluation for the exact-enumeration hot loop.

:func:`evaluate_many` scores many 7-card hands at once and returns exactly the
same integers as :func:`core.evaluator.evaluate` (same layout, same ties), so
the two can be mixed freely.  It is used by :mod:`core.equity` when a single
hand assignment has many board run-outs (e.g. preflop: 1.7M boards), where a
per-hand Python loop is the bottleneck.

:func:`combination_indices` builds the ``C(n, k)`` index table without a Python
loop per combination.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from .evaluator import _C, _STRAIGHT, _TOP5

STRAIGHT = np.asarray(_STRAIGHT, dtype=np.int32)
TOP5 = np.asarray(_TOP5, dtype=np.int32)
POPCOUNT = np.asarray([bin(m).count("1") for m in range(1 << 13)], dtype=np.int8)
HIGHEST = np.asarray([m.bit_length() - 1 for m in range(1 << 13)], dtype=np.int32)
_BITS = (1 << np.arange(13, dtype=np.int32))
_RANK_IDX = np.arange(13, dtype=np.int16)


@lru_cache(maxsize=8)
def combination_indices(n: int, k: int) -> np.ndarray:
    """All ``k``-combinations of ``range(n)`` in lexicographic order, shape (C(n,k), k).

    Matches the order of :func:`itertools.combinations`.  Cached (read-only).
    """
    if k == 0:
        out = np.zeros((1, 0), dtype=np.int8)
    elif k > n:
        out = np.zeros((0, k), dtype=np.int8)
    else:
        rows = np.arange(n - k + 1, dtype=np.int16)[:, None]
        for col in range(1, k):
            last = rows[:, -1]
            # each row is extended by every value v with last < v <= n - k + col
            hi = n - k + col
            counts = hi - last
            rep = np.repeat(rows, counts, axis=0)
            starts = np.repeat(last + 1, counts)
            offsets = np.arange(len(rep), dtype=np.int64) - np.repeat(np.cumsum(counts) - counts, counts)
            new = (starts + offsets).astype(np.int16)
            rows = np.concatenate([rep, new[:, None]], axis=1)
        out = rows.astype(np.int8)
    out.setflags(write=False)
    return out


def evaluate_many(cards: np.ndarray) -> np.ndarray:
    """Score each row of ``cards`` (shape (N, 5..7), card ints 0-51).

    Returns an ``int32`` array equal to ``[evaluate(row) for row in cards]``.
    """
    cards = np.asarray(cards, dtype=np.int16)
    n = cards.shape[0]
    if n == 0:
        return np.zeros(0, dtype=np.int32)
    ranks = cards >> 2
    suits = cards & 3
    bits = _BITS[ranks]  # (N, k)

    # per-rank counts (N, 13)
    counts = (ranks[:, :, None] == _RANK_IDX).sum(axis=1, dtype=np.int8)
    rank_mask = np.bitwise_or.reduce(bits, axis=1)

    # flush: rank mask of the (at most one) suit with >= 5 cards
    flush_suit_mask = np.zeros(n, dtype=np.int32)
    for s in range(4):
        m = np.where(suits == s, bits, 0).sum(axis=1, dtype=np.int32)
        flush_suit_mask = np.where(POPCOUNT[m] >= 5, m, flush_suit_mask)
    has_flush = flush_suit_mask > 0

    # group ranks by (count, rank): key = count * 16 + rank, descending
    keys = counts.astype(np.int16) * 16 + np.arange(13, dtype=np.int16)
    keys = np.where(counts > 0, keys, -1)
    top = -np.sort(-keys, axis=1)[:, :3]
    c1, r1 = top[:, 0] // 16, (top[:, 0] % 16).astype(np.int32)
    c2, r2 = np.where(top[:, 1] >= 0, top[:, 1] // 16, 0), (top[:, 1] % 16).astype(np.int32)
    c3, r3 = np.where(top[:, 2] >= 0, top[:, 2] // 16, 0), (top[:, 2] % 16).astype(np.int32)

    score = TOP5[rank_mask].copy()  # high card

    # one pair
    m = (c1 == 2) & (c2 < 2)
    rest = rank_mask & ~(1 << r1)
    score = np.where(m, (1 << _C) | (r1 << 16) | ((TOP5[rest] >> 4) & 0xFFF0), score)
    # two pair (pairs sorted by rank: r1 > r2 when both counts are 2)
    m = (c1 == 2) & (c2 == 2)
    rest = rank_mask & ~(1 << r1) & ~(1 << r2)
    score = np.where(m, (2 << _C) | (r1 << 16) | (r2 << 12) | ((TOP5[rest] >> 8) & 0xF00), score)
    # three of a kind (single trips, no pair)
    m = (c1 == 3) & (c2 < 2)
    rest = rank_mask & ~(1 << r1)
    score = np.where(m, (3 << _C) | (r1 << 16) | ((TOP5[rest] >> 4) & 0xFF00), score)
    # straight (beats trips / pairs, loses to full house and better)
    st = STRAIGHT[rank_mask]
    m = (st > 0) & (c1 < 4) & ~((c1 == 3) & (c2 >= 2))
    score = np.where(m, (4 << _C) | ((st - 1) << 16), score)
    # full house: trips + best other group with >= 2 cards
    m = (c1 == 3) & (c2 >= 2)
    pair_rank = np.where((c2 == 3) & (c3 == 2) & (r3 > r2), r3, r2)
    score = np.where(m, (6 << _C) | (r1 << 16) | (pair_rank << 12), score)
    # quads
    m = c1 == 4
    score = np.where(m, (7 << _C) | (r1 << 16) | (HIGHEST[rank_mask & ~(1 << r1)] << 12), score)
    # flush / straight flush (with <= 7 cards a flush excludes quads and full houses)
    sf = STRAIGHT[flush_suit_mask]
    flush_score = np.where(sf > 0, (8 << _C) | ((sf - 1) << 16), (5 << _C) | TOP5[flush_suit_mask])
    score = np.where(has_flush, flush_score, score)
    return score.astype(np.int32)
