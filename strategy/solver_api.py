"""Solver abstraction.

EFFE talks to solvers only through :class:`SolverBackend`.  The built-in
backend solves a one-street game with CFR+; an external engine can be plugged
in by subclassing :class:`SolverBackend` and calling :func:`register_backend`
— nothing else in the project depends on a specific solver.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from core.cards import CardError
from core.ranges import ALL_CLASSES, Range, hand_to_class

from .cfr import GameSpec, StreetGame
from .matrix import EquityMatrix, equity_matrix, expand
from .sources import Provenance, Source


@dataclass
class SolverRequest:
    board: list[int]
    hero_range: Range | None            # None = any two cards
    villain_range: Range | None
    pot: float
    stack: float                        # hero's effective remaining stack
    hero_hand: tuple[int, int] | None = None
    facing_bet: float = 0.0
    hero_closes: bool = False
    hero_bets: tuple[float, ...] = (0.33, 0.75)
    villain_bets: tuple[float, ...] = (0.33, 0.75)
    raises: tuple[float, ...] = (1.0,)
    max_raises: int = 1
    iterations: int = 600
    target_exploitability_pct: float = 0.1
    algorithm: str = "cfr+"             # see solver.interface.ALGORITHMS
    matrix_budget: int | None = None    # pairwise comparisons before run-outs are sampled (None = default)
    seed: int = 7

    def spec(self) -> GameSpec:
        return GameSpec(self.pot, self.stack, self.facing_bet, self.hero_closes, tuple(self.hero_bets),
                        tuple(self.villain_bets), tuple(self.raises), self.max_raises)


@dataclass
class SolvedAction:
    label: str
    kind: str                       # fold check call bet raise allin
    amount: float                   # chips added
    pot_fraction: float | None
    range_frequency: float          # over the whole hero range
    hand_frequency: float | None    # for the hero's hand
    hand_ev: float | None           # chips, relative to folding now = 0 baseline of the model
    villain_response: dict[str, float] = field(default_factory=dict)


@dataclass
class SolverResult:
    backend: str
    source: Source
    actions: list[SolvedAction]
    provenance: Provenance
    exploitability_pct: float | None
    iterations: int
    hero_range_ev: float
    class_strategy: dict[str, list[float]] = field(default_factory=dict)   # hand class -> freq per action
    matrix: EquityMatrix | None = None
    weights: tuple[np.ndarray, np.ndarray] | None = None
    range_equity: float | None = None       # hero range vs villain range (all-in equity)
    hand_equity: float | None = None
    game: object | None = None              # the solved StreetGame (for strategy evaluation)


class SolverBackend(ABC):
    """Contract for any strategy solver used by EFFE."""

    name: str = "abstract"
    description: str = ""

    @abstractmethod
    def supports(self, request: SolverRequest) -> tuple[bool, str]:
        """``(True, "")`` or ``(False, reason)``."""

    @abstractmethod
    def solve(self, request: SolverRequest, progress: Callable[[float], None] | None = None,
              should_stop: Callable[[], bool] | None = None) -> SolverResult:
        """Solve and return frequencies / EVs with their provenance."""


class BuiltinStreetSolver(SolverBackend):
    name = "effe-cfr"
    description = "CFR+ interno su un albero a una street (river: equilibrio; flop/turn: modello senza puntate future)"

    def supports(self, request: SolverRequest) -> tuple[bool, str]:
        if len(request.board) not in (3, 4, 5):
            return False, "Il solver interno lavora dal flop in poi (preflop: range indicativi)."
        if request.pot <= 0:
            return False, "Il piatto deve essere maggiore di zero."
        return True, ""

    def solve(self, request, progress=None, should_stop=None) -> SolverResult:
        ok, why = self.supports(request)
        if not ok:
            raise CardError(why)
        dead = list(request.board)
        hc, hw = expand(request.hero_range, dead, include=request.hero_hand)
        vdead = dead + (list(request.hero_hand) if request.hero_hand and request.hero_range is None else [])
        vc, vw = expand(request.villain_range, vdead)
        kw = {"budget": request.matrix_budget} if request.matrix_budget else {}
        em = equity_matrix(hc, vc, request.board, progress=(lambda f: progress(0.6 * f)) if progress else None,
                           should_stop=should_stop, seed=request.seed, **kw)
        game = StreetGame(request.spec(), em.equity, em.valid, hw, vw)
        sol = game.solve(request.iterations, request.target_exploitability_pct,
                         progress=(lambda f: progress(0.6 + 0.4 * f)) if progress else None,
                         should_stop=should_stop, algorithm=request.algorithm, seed=request.seed)
        idx = em.hero_index(request.hero_hand) if request.hero_hand else None
        actions = []
        for a, label in enumerate(sol.root.labels):
            actions.append(SolvedAction(
                label, sol.root.kinds[a], sol.root.amounts[a], sol.root.fractions[a],
                float(sol.range_frequency[a]),
                float(sol.root_strategy[a, idx]) if idx is not None else None,
                float(sol.root_ev[a, idx]) if idx is not None else None,
                sol.responses[a]))
        # per-class strategy for the 13×13 view
        wt = hw * sol.reach_mass
        acc: dict[str, np.ndarray] = {}
        tot: dict[str, float] = {}
        for i, (c1, c2) in enumerate(hc):
            k = hand_to_class(int(c1), int(c2))
            acc[k] = acc.get(k, 0) + sol.root_strategy[:, i] * wt[i]
            tot[k] = tot.get(k, 0.0) + wt[i]
        cls = {k: (acc[k] / tot[k]).tolist() for k in ALL_CLASSES if tot.get(k, 0) > 0}
        v = em.valid.astype(np.float64)
        z = float(hw @ v @ vw)
        range_eq = float(hw @ (em.equity * v) @ vw) / z
        hand_eq = None
        if idx is not None:
            m = float(v[idx] @ vw)
            hand_eq = float((em.equity[idx] * v[idx]) @ vw) / m if m > 0 else None
        river = len(request.board) == 5
        sizes = ", ".join(f"{f:.0%}" for f in request.hero_bets) or "nessuna"
        assumptions = [
            f"Due giocatori, range dichiarati ({len(hc)} combo hero, {len(vc)} combo avversario).",
            f"Puntate ammesse: {sizes} del piatto, all-in se ≤ {request.spec().allin_threshold:g}× il piatto; "
            f"rilanci {', '.join(f'{f:.0%}' for f in request.raises)} (max {request.max_raises}).",
            f"Piatto {request.pot:g}, stack effettivo {request.stack:g}.",
        ]
        if river:
            prov = Provenance(
                Source.SOLVER, f"{request.algorithm.upper()} sull'albero di puntate del river "
                               "(showdown esatto)", assumptions,
                ["L'equilibrio vale per l'albero semplificato indicato, non per il gioco completo.",
                 "Le frequenze dipendono dai range inseriti: range diversi danno strategie diverse.",
                 "Rake non considerato."],
                samples=sol.iterations, precision=f"exploitability {sol.exploitability_pct:.2f}% del piatto")
        else:
            assumptions.append("Dopo questa street non ci sono altre puntate: il piatto va allo showdown "
                               "(equity all-in sulle carte restanti).")
            runs = (f"tutti i {em.total_runouts} run-out" if em.exact
                    else f"campione di {em.runouts} run-out su {em.total_runouts} (seed fisso)")
            prov = Provenance(
                Source.HEURISTIC, f"{request.algorithm.upper()} su modello a una street con matrice di equity ({runs})", assumptions,
                ["NON è una soluzione GTO della mano: ignora le puntate di turn/river, la posizione sulle "
                 "street successive e la realizzazione dell'equity.",
                 "Tende a sopravvalutare i progetti (realizzano sempre tutta l'equity) e i call marginali.",
                 "Le frequenze dipendono dai range inseriti. Rake non considerato."],
                samples=sol.iterations,
                precision=f"exploitability del modello {sol.exploitability_pct:.2f}% del piatto"
                          + ("" if em.exact else "; equity stimate su run-out campionati"))
        return SolverResult(self.name, prov.source, actions, prov, sol.exploitability_pct, sol.iterations,
                            sol.hero_ev, cls, em, (hw, vw), range_eq, hand_eq, game)


_BACKENDS: dict[str, SolverBackend] = {}


def register_backend(backend: SolverBackend) -> None:
    _BACKENDS[backend.name] = backend


def get_backend(name: str | None = None) -> SolverBackend:
    if not _BACKENDS:
        register_backend(BuiltinStreetSolver())
    if name is None:
        return next(iter(_BACKENDS.values()))
    if name not in _BACKENDS:
        raise KeyError(f"Solver non registrato: {name}")
    return _BACKENDS[name]


def available_backends() -> list[str]:
    get_backend()
    return list(_BACKENDS)
