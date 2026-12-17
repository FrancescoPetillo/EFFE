"""Shared machinery for equity computations: player specs, scenario scoring and
the Monte Carlo sampler.

A *player spec* is one of:

* ``(c1, c2)`` – a concrete hand (card ints),
* a :class:`core.ranges.Range` – weighted range of hands,
* ``None`` – a random hand (any two cards).

Each spec is turned into a list of ``(combo, weight)`` candidates; concrete
hands have a single candidate.  Sampling is done by *whole-assignment
rejection*: combos are drawn for every player independently (proportionally to
their weights) and the assignment is rejected if any two players share a card,
which yields exactly the joint distribution conditioned on compatibility.
"""

from __future__ import annotations

import math
import random
import secrets
from bisect import bisect_right
from dataclasses import dataclass, field
from itertools import accumulate
from typing import Callable, Sequence, Union

from .cards import FULL_DECK, CardError, card_str, ensure_unique, validate_card
from .evaluator import evaluate
from .ranges import Range

PlayerSpec = Union[tuple[int, int], Range, None]
ProgressFn = Callable[[float], None]
StopFn = Callable[[], bool]

Z95 = 1.959963984540054


class EquityCancelled(Exception):
    """Raised when a computation is stopped through ``should_stop``."""


@dataclass
class PlayerResult:
    label: str
    win: float = 0.0
    tie: float = 0.0
    lose: float = 0.0
    equity: float = 0.0
    margin95: float | None = None  # half-width of 95% CI on equity (MC only)

    def as_dict(self) -> dict:
        return {"label": self.label, "win": self.win, "tie": self.tie, "lose": self.lose,
                "equity": self.equity, "margin95": self.margin95}


@dataclass
class EquityResult:
    method: str                 # "exact" or "monte_carlo"
    players: list[PlayerResult]
    scenarios: int              # enumerated scenarios or MC iterations
    seed: int | None = None
    board: tuple[int, ...] = ()
    dead: tuple[int, ...] = ()
    elapsed: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def is_exact(self) -> bool:
        return self.method == "exact"

    @property
    def hero(self) -> PlayerResult:
        return self.players[0]

    def method_label(self) -> str:
        n = f"{self.scenarios:,}".replace(",", ".")
        if self.is_exact:
            return f"Enumerazione esatta ({n} scenari)"
        return f"Stima Monte Carlo ({n} simulazioni, seed {self.seed})"


def spec_label(spec: PlayerSpec) -> str:
    if spec is None:
        return "Random"
    if isinstance(spec, Range):
        return spec.name or f"Range {spec.coverage():.1%}"
    return card_str(spec[0]) + card_str(spec[1])


def build_candidates(specs: Sequence[PlayerSpec], known: set[int]) -> list[list[tuple[tuple[int, int], float]]]:
    """Expand specs into candidate combos, removing combos that use known cards."""
    out = []
    for i, spec in enumerate(specs):
        if spec is None:
            cands = [((a, b), 1.0) for a in FULL_DECK for b in FULL_DECK
                     if a < b and a not in known and b not in known]
        elif isinstance(spec, Range):
            cands = [(wc.cards, wc.weight) for wc in spec.combos(dead=known)]
        else:
            a, b = spec
            validate_card(a)
            validate_card(b)
            cands = [((a, b), 1.0)]
        if not cands:
            raise CardError(f"Il giocatore {i + 1} non ha combinazioni possibili con le carte note")
        out.append(cands)
    return out


def validate_setup(specs: Sequence[PlayerSpec], board: Sequence[int], dead: Sequence[int]) -> set[int]:
    if len(specs) < 2:
        raise CardError("Servono almeno 2 giocatori")
    if len(specs) > 10:
        raise CardError("Massimo 10 giocatori")
    if len(board) > 5:
        raise CardError("Il board ha al massimo 5 carte")
    fixed: list[int] = list(board) + list(dead)
    for spec in specs:
        if spec is not None and not isinstance(spec, Range):
            if len(spec) != 2:
                raise CardError("Ogni mano deve avere 2 carte")
            fixed.extend(spec)
    ensure_unique(fixed)
    # Known cards include fixed hands: ranges are pre-filtered (card removal).
    return set(fixed)


def score_scenario(holes: Sequence[tuple[int, int]], board: Sequence[int]) -> list[int]:
    return [evaluate((h[0], h[1], *board)) for h in holes]


def accumulate_outcome(scores: list[int], weight: float, win: list[float], tie: list[float],
                       eq: list[float]) -> float:
    """Add one scenario to the accumulators; return hero's equity share for it."""
    best = max(scores)
    winners = [i for i, s in enumerate(scores) if s == best]
    if len(winners) == 1:
        win[winners[0]] += weight
    else:
        share = weight / len(winners)
        for i in winners:
            tie[i] += weight
            eq[i] += share
        return 1.0 / len(winners) if 0 in winners else 0.0
    eq[winners[0]] += weight
    return 1.0 if winners[0] == 0 else 0.0


class _WeightedSampler:
    def __init__(self, cands: list[tuple[tuple[int, int], float]]) -> None:
        self.combos = [c for c, _ in cands]
        self.cum = list(accumulate(w for _, w in cands))
        self.total = self.cum[-1]
        self.single = len(self.combos) == 1

    def draw(self, rng: random.Random) -> tuple[int, int]:
        if self.single:
            return self.combos[0]
        return self.combos[bisect_right(self.cum, rng.random() * self.total)]


def run_monte_carlo(specs: Sequence[PlayerSpec], board: Sequence[int] = (), dead: Sequence[int] = (),
                    iterations: int = 100_000, seed: int | None = None,
                    progress: ProgressFn | None = None, should_stop: StopFn | None = None,
                    labels: Sequence[str] | None = None) -> EquityResult:
    """Monte Carlo equity estimate.  Reproducible for a given ``seed``."""
    import time

    if iterations < 1:
        raise ValueError("Il numero di simulazioni deve essere >= 1")
    known = validate_setup(specs, board, dead)
    cands = build_candidates(specs, known)
    if seed is None:
        seed = secrets.randbits(32)
    rng = random.Random(seed)
    samplers = [_WeightedSampler(c) for c in cands]
    n = len(specs)
    need = 5 - len(board)
    base_deck = [c for c in FULL_DECK if c not in known]
    board_t = tuple(board)

    win = [0.0] * n
    tie = [0.0] * n
    eq = [0.0] * n
    hero_sum = hero_sq = 0.0
    rejected = 0
    max_reject = 1000 + iterations * 50
    t0 = time.perf_counter()
    chunk = max(1, min(5000, iterations // 100 or 1))
    done = 0
    while done < iterations:
        holes = []
        used: set[int] = set()
        ok = True
        for s in samplers:
            a, b = s.draw(rng)
            if a in used or b in used:
                ok = False
                break
            used.add(a)
            used.add(b)
            holes.append((a, b))
        if not ok:
            rejected += 1
            if rejected > max_reject:
                raise CardError("Range incompatibili: troppe combinazioni in conflitto tra i giocatori")
            continue
        if need:
            avail = [c for c in base_deck if c not in used]
            full_board = board_t + tuple(rng.sample(avail, need))
        else:
            full_board = board_t
        scores = [evaluate((h[0], h[1], *full_board)) for h in holes]
        share = accumulate_outcome(scores, 1.0, win, tie, eq)
        hero_sum += share
        hero_sq += share * share
        done += 1
        if done % chunk == 0:
            if should_stop and should_stop():
                raise EquityCancelled()
            if progress:
                progress(done / iterations)

    players = []
    lbls = list(labels) if labels else [spec_label(s) for s in specs]
    for i in range(n):
        w, t, e = win[i] / done, tie[i] / done, eq[i] / done
        players.append(PlayerResult(lbls[i], w, t, max(0.0, 1.0 - w - t), e))
    # Standard error of hero equity from per-trial shares; for other players
    # use the binomial-style bound on their equity.
    mean = hero_sum / done
    var = max(0.0, hero_sq / done - mean * mean)
    players[0].margin95 = Z95 * math.sqrt(var / done) if done > 1 else None
    for p in players[1:]:
        p.margin95 = Z95 * math.sqrt(max(p.equity * (1 - p.equity), 0.0) / done)
    notes = []
    if rejected:
        notes.append(f"{rejected} assegnazioni scartate per conflitti di carte (card removal).")
    return EquityResult("monte_carlo", players, done, seed, tuple(board), tuple(dead),
                        time.perf_counter() - t0, notes)
