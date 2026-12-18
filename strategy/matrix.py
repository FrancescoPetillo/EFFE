"""Range-vs-range matrices: combo expansion, showdown and all-in equity.

``E[i, j]`` is the hero combo ``i``'s equity against villain combo ``j`` when
all remaining cards are dealt with no further betting; ``V[i, j]`` says whether
the two combos can coexist (no shared card).  River matrices are exact
showdowns; flop/turn matrices enumerate every run-out (or a seeded random
sample of run-outs when the work would be too large — reported to the caller).
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from typing import Callable, Sequence

import numpy as np

from core.cards import FULL_DECK, CardError, ensure_unique
from core.fast_eval import combination_indices, evaluate_many
from core.monte_carlo import EquityCancelled
from core.ranges import Range, hand_to_class

ProgressFn = Callable[[float], None]
StopFn = Callable[[], bool]

# pairwise comparisons budget before run-outs are sampled (flop only in practice)
DEFAULT_BUDGET = 260_000_000


def expand(spec: Range | tuple[int, int] | None, dead: Sequence[int] = (),
           include: tuple[int, int] | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Combos (n, 2) and weights (n,) of a range / hand / random hand without dead cards.

    ``include`` forces a combo into the result (weight 1 if the range lacks it).
    """
    dead_set = set(dead)
    items: dict[tuple[int, int], float] = {}
    if spec is None:
        for a, b in combinations(FULL_DECK, 2):
            if a not in dead_set and b not in dead_set:
                items[(a, b)] = 1.0
    elif isinstance(spec, Range):
        for wc in spec.combos(dead=dead_set):
            a, b = sorted(wc.cards)
            items[(a, b)] = wc.weight
    else:
        a, b = sorted(spec)
        items[(a, b)] = 1.0
    if include is not None:
        a, b = sorted(include)
        if a in dead_set or b in dead_set:
            raise CardError("La mano da includere usa carte già note")
        items.setdefault((a, b), 1.0)
    if not items:
        raise CardError("Il range non ha combinazioni compatibili con le carte note")
    combos = np.asarray(list(items), dtype=np.int16)
    return combos, np.asarray(list(items.values()), dtype=np.float64)


def compat(hc: np.ndarray, vc: np.ndarray) -> np.ndarray:
    one = np.uint64(1)
    mh = (one << hc[:, 0].astype(np.uint64)) | (one << hc[:, 1].astype(np.uint64))
    mv = (one << vc[:, 0].astype(np.uint64)) | (one << vc[:, 1].astype(np.uint64))
    return (mh[:, None] & mv[None, :]) == 0


@dataclass
class EquityMatrix:
    hero: np.ndarray          # (nh, 2) combos
    villain: np.ndarray       # (nv, 2)
    equity: np.ndarray        # (nh, nv) float32, hero equity where valid
    valid: np.ndarray         # (nh, nv) bool
    ahead: np.ndarray         # (nh, nv) float32: 1 ahead now, .5 tied, 0 behind (current made hands)
    runouts: int              # run-outs used
    total_runouts: int        # run-outs that exist
    exact: bool

    def hero_index(self, hand: tuple[int, int]) -> int:
        a, b = sorted(hand)
        hit = np.nonzero((self.hero[:, 0] == a) & (self.hero[:, 1] == b))[0]
        if not len(hit):
            raise CardError("La mano non fa parte del range analizzato")
        return int(hit[0])

    def classes(self, side: str = "hero") -> list[str]:
        arr = self.hero if side == "hero" else self.villain
        return [hand_to_class(int(a), int(b)) for a, b in arr]


def _scores(combos: np.ndarray, board: np.ndarray) -> np.ndarray:
    rows = np.concatenate([combos, np.broadcast_to(board, (len(combos), len(board)))], axis=1)
    return evaluate_many(rows)


def equity_matrix(hero: np.ndarray, villain: np.ndarray, board: Sequence[int],
                  progress: ProgressFn | None = None, should_stop: StopFn | None = None,
                  budget: int = DEFAULT_BUDGET, seed: int = 7) -> EquityMatrix:
    board = list(board)
    if len(board) not in (3, 4, 5):
        raise CardError("Servono 3, 4 o 5 carte sul board")
    ensure_unique(board)
    bset = set(board)
    for arr in (hero, villain):
        if any(int(c) in bset for c in arr.ravel()):
            raise CardError("Un range contiene carte del board")
    barr = np.asarray(board, dtype=np.int16)
    valid = compat(hero, villain)
    nh, nv = len(hero), len(villain)
    if len(board) >= 5:
        sh, sv = _scores(hero, barr), _scores(villain, barr)
        e = (sh[:, None] > sv[None, :]).astype(np.float32) + 0.5 * (sh[:, None] == sv[None, :])
        e *= valid
        if progress:
            progress(1.0)
        return EquityMatrix(hero, villain, e, valid, e.copy(), 1, 1, True)

    # current made hands (ahead / behind right now)
    sh0, sv0 = _scores(hero, barr), _scores(villain, barr)
    ahead = ((sh0[:, None] > sv0[None, :]).astype(np.float32) + 0.5 * (sh0[:, None] == sv0[None, :])) * valid

    need = 5 - len(board)
    deck = np.asarray([c for c in FULL_DECK if c not in bset], dtype=np.int16)
    runs = deck[combination_indices(len(deck), need)]          # (R, need)
    total = len(runs)
    exact = True
    max_runs = max(60, budget // max(1, nh * nv))
    if total > max_runs:
        rng = np.random.default_rng(seed)
        runs = runs[np.sort(rng.choice(total, size=max_runs, replace=False))]
        exact = False
    wins = np.zeros((nh, nv), dtype=np.float32)
    count = np.zeros((nh, nv), dtype=np.float32)
    big = np.int32(2**31 - 1)
    step = max(1, len(runs) // 50)
    for k, run in enumerate(runs):
        full = np.concatenate([barr, run])
        okh = ~np.isin(hero, run).any(axis=1)
        okv = ~np.isin(villain, run).any(axis=1)
        sh = np.full(nh, -1, dtype=np.int32)
        sv = np.full(nv, big, dtype=np.int32)
        sh[okh] = _scores(hero[okh], full)
        sv[okv] = _scores(villain[okv], full)
        wins += sh[:, None] > sv[None, :]
        wins += 0.5 * (sh[:, None] == sv[None, :])
        count += okh[:, None].astype(np.float32) * okv[None, :].astype(np.float32)
        if k % step == 0:
            if should_stop and should_stop():
                raise EquityCancelled()
            if progress:
                progress(k / len(runs))
    count *= valid
    with np.errstate(invalid="ignore", divide="ignore"):
        e = np.where(count > 0, wins / np.maximum(count, 1), 0).astype(np.float32)
    valid = valid & (count > 0)
    e *= valid
    if progress:
        progress(1.0)
    return EquityMatrix(hero, villain, e, valid, ahead * valid, len(runs), total, exact)
