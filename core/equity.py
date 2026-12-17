"""Equity engine: exact enumeration and Monte Carlo with automatic selection.

Public entry point: :func:`calculate_equity`.  Player 0 is the hero.  Every
result states its method; exact results come from full enumeration of every
compatible hand assignment and every board completion (weighted by range
weights), Monte Carlo results carry iterations, seed and a 95% margin.
"""

from __future__ import annotations

import time
from itertools import combinations, product
from math import comb
from typing import Sequence

import numpy as np

from .cards import FULL_DECK, CardError
from .evaluator import evaluate
from .fast_eval import combination_indices, evaluate_many
from .ranges import Range
from .monte_carlo import (
    EquityCancelled, EquityResult, PlayerResult, PlayerSpec, ProgressFn, StopFn,
    accumulate_outcome, build_candidates, run_monte_carlo, spec_label, validate_setup,
)

__all__ = [
    "calculate_equity", "enumerate_exact", "estimate_exact_work", "EquityResult",
    "PlayerResult", "EquityCancelled", "DEFAULT_EXACT_LIMIT",
]

# Maximum number of hand evaluations accepted for exact enumeration in "auto".
DEFAULT_EXACT_LIMIT = 600_000

# Assignments with at least this many board run-outs are scored with the
# vectorised evaluator (core.fast_eval); smaller ones use the plain loop.
VECTOR_MIN_RUNOUTS = 200
# Rows scored per NumPy batch: bounds memory and sets cancel/progress granularity.
VECTOR_CHUNK = 65_536


def _accumulate_vector(scores: np.ndarray, weight: float, win: list[float], tie: list[float],
                       eq: list[float]) -> None:
    """Vectorised :func:`accumulate_outcome` over columns of ``scores`` (players × run-outs)."""
    is_best = scores == scores.max(axis=0)
    n_best = is_best.sum(axis=0)
    single = n_best == 1
    share = 1.0 / n_best
    for i in range(scores.shape[0]):
        row = is_best[i]
        win[i] += weight * int(np.count_nonzero(row & single))
        tie[i] += weight * int(np.count_nonzero(row & ~single))
        eq[i] += weight * float(share[row].sum())


def estimate_exact_work(specs: Sequence[PlayerSpec], board: Sequence[int] = (),
                        dead: Sequence[int] = ()) -> int:
    """Upper bound on hand evaluations needed by :func:`enumerate_exact`."""
    known = validate_setup(specs, board, dead)
    cands = build_candidates(specs, known)
    assignments = 1
    for c in cands:
        assignments *= len(c)
    remaining = 52 - len(known)
    # players holding ranges remove 2 more cards each
    remaining -= 2 * sum(1 for c in cands if len(c) > 1)
    boards = comb(max(remaining, 0), 5 - len(board))
    return assignments * boards * len(specs)


def enumerate_exact(specs: Sequence[PlayerSpec], board: Sequence[int] = (), dead: Sequence[int] = (),
                    progress: ProgressFn | None = None, should_stop: StopFn | None = None,
                    labels: Sequence[str] | None = None) -> EquityResult:
    t0 = time.perf_counter()
    known = validate_setup(specs, board, dead)
    cands = build_candidates(specs, known)
    n = len(specs)
    need = 5 - len(board)
    board_t = tuple(board)
    base_deck = [c for c in FULL_DECK if c not in known]

    win = [0.0] * n
    tie = [0.0] * n
    eq = [0.0] * n
    total_w = 0.0
    scenarios = 0
    n_assign = 1
    for c in cands:
        n_assign *= len(c)
    # Fixed hands are already excluded from base_deck: only range/random players
    # remove two further cards per assignment.
    variable = sum(1 for s in specs if s is None or isinstance(s, Range))
    est_total = max(1, n_assign * comb(max(len(base_deck) - 2 * variable, 0), need))
    step = max(1, min(20_000, est_total // 200))

    for assignment in product(*cands):
        used: set[int] = set()
        ok = True
        weight = 1.0
        for (a, b), w in assignment:
            if a in used or b in used:
                ok = False
                break
            used.add(a)
            used.add(b)
            weight *= w
        if not ok:
            continue
        holes = [combo for combo, _ in assignment]
        deck = [c for c in base_deck if c not in used]
        n_runouts = comb(len(deck), need)
        if n_runouts >= VECTOR_MIN_RUNOUTS:
            deck_arr = np.asarray(deck, dtype=np.int16)
            idx = combination_indices(len(deck), need)
            fixed = [np.asarray((h[0], h[1], *board_t), dtype=np.int16) for h in holes]
            for start in range(0, n_runouts, VECTOR_CHUNK):
                runouts = deck_arr[idx[start:start + VECTOR_CHUNK]]
                rows = len(runouts)
                scores = np.empty((n, rows), dtype=np.int32)
                for i, f in enumerate(fixed):
                    hands = np.concatenate([np.broadcast_to(f, (rows, len(f))), runouts], axis=1)
                    scores[i] = evaluate_many(hands)
                _accumulate_vector(scores, weight, win, tie, eq)
                total_w += weight * rows
                scenarios += rows
                if should_stop and should_stop():
                    raise EquityCancelled()
                if progress:
                    progress(min(scenarios / est_total, 0.99))
            continue
        for runout in combinations(deck, need):
            full = board_t + runout
            scores = [evaluate((h[0], h[1], *full)) for h in holes]
            accumulate_outcome(scores, weight, win, tie, eq)
            total_w += weight
            scenarios += 1
            if scenarios % step == 0:
                if should_stop and should_stop():
                    raise EquityCancelled()
                if progress:
                    progress(min(scenarios / est_total, 0.99))

    if total_w == 0:
        raise CardError("Nessuna combinazione compatibile tra i giocatori")
    lbls = list(labels) if labels else [spec_label(s) for s in specs]
    players = []
    for i in range(n):
        w, t = win[i] / total_w, tie[i] / total_w
        players.append(PlayerResult(lbls[i], w, t, max(0.0, 1.0 - w - t), eq[i] / total_w))
    if progress:
        progress(1.0)
    return EquityResult("exact", players, scenarios, None, board_t, tuple(dead),
                        time.perf_counter() - t0)


def calculate_equity(hero: PlayerSpec, opponents: Sequence[PlayerSpec], board: Sequence[int] = (),
                     dead: Sequence[int] = (), method: str = "auto", iterations: int = 100_000,
                     seed: int | None = None, exact_limit: int = DEFAULT_EXACT_LIMIT,
                     progress: ProgressFn | None = None, should_stop: StopFn | None = None,
                     labels: Sequence[str] | None = None) -> EquityResult:
    """Compute equity of ``hero`` against ``opponents``.

    ``method`` is ``"auto"`` (exact when the enumeration needs at most
    ``exact_limit`` evaluations, otherwise Monte Carlo), ``"exact"`` or
    ``"monte_carlo"``.
    """
    specs = [hero, *opponents]
    if method not in ("auto", "exact", "monte_carlo"):
        raise ValueError(f"Metodo sconosciuto: {method}")
    if method == "auto":
        work = estimate_exact_work(specs, board, dead)
        method = "exact" if work <= exact_limit else "monte_carlo"
    if method == "exact":
        return enumerate_exact(specs, board, dead, progress, should_stop, labels)
    return run_monte_carlo(specs, board, dead, iterations, seed, progress, should_stop, labels)
