"""Build ``assets/data/preflop_equity_169.npz``: all-in preflop equity of every
starting-hand class against every other (Monte Carlo over random boards, fixed seed).

    python tools/make_preflop_equity.py [boards] [seed]

``equity[i, j]`` is the equity of class ``i`` against class ``j`` (order of
``core.ranges.ALL_CLASSES``) averaged over the combo pairs that share no card;
``pairs[i, j]`` is the number of such pairs.  Boards are shared by all pairs, so
the standard error of an entry is roughly ``0.5 / sqrt(0.7 * boards)``.
"""

from __future__ import annotations

import sys
from itertools import combinations
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.cards import FULL_DECK  # noqa: E402
from core.fast_eval import evaluate_many  # noqa: E402
from core.ranges import ALL_CLASSES, hand_to_class  # noqa: E402


def build(boards: int = 20_000, seed: int = 20260101) -> tuple[np.ndarray, np.ndarray]:
    combos = np.asarray(list(combinations(FULL_DECK, 2)), dtype=np.int16)
    n = len(combos)
    cls = {c: i for i, c in enumerate(ALL_CLASSES)}
    member = np.zeros((n, len(ALL_CLASSES)), dtype=np.float64)
    for k, (a, b) in enumerate(combos):
        member[k, cls[hand_to_class(int(a), int(b))]] = 1.0
    one = np.uint64(1)
    mask = (one << combos[:, 0].astype(np.uint64)) | (one << combos[:, 1].astype(np.uint64))
    disjoint = ((mask[:, None] & mask[None, :]) == 0).astype(np.float64)
    wins = np.zeros((n, n), dtype=np.float32)
    count = np.zeros((n, n), dtype=np.float32)
    rng = np.random.default_rng(seed)
    for it in range(boards):
        board = rng.choice(52, size=5, replace=False).astype(np.int16)
        ok = ~np.isin(combos, board).any(axis=1)
        idx = np.nonzero(ok)[0]
        rows = np.concatenate([combos[idx], np.broadcast_to(board, (len(idx), 5))], axis=1)
        s = evaluate_many(rows)
        w = (s[:, None] > s[None, :]).astype(np.float32)
        w += 0.5 * (s[:, None] == s[None, :])
        ix = np.ix_(idx, idx)
        wins[ix] += w
        count[ix] += 1.0
        if it % 1000 == 0:
            print(f"{it}/{boards}", flush=True)
    num = member.T @ (wins.astype(np.float64) * disjoint) @ member
    den = member.T @ (count.astype(np.float64) * disjoint) @ member
    equity = np.divide(num, den, out=np.full_like(num, 0.5), where=den > 0)
    pairs = member.T @ disjoint @ member
    return equity.astype(np.float32), pairs.astype(np.float32)


if __name__ == "__main__":
    n_boards = int(sys.argv[1]) if len(sys.argv) > 1 else 20_000
    seed_ = int(sys.argv[2]) if len(sys.argv) > 2 else 20260101
    eq, pr = build(n_boards, seed_)
    out = ROOT / "assets" / "data" / "preflop_equity_169.npz"
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, equity=eq, pairs=pr, boards=np.int64(n_boards), seed=np.int64(seed_))
    print("saved", out, out.stat().st_size)
