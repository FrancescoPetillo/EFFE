"""Solver Interface: one entry point for every algorithm and backend.

``ALGORITHMS`` lists what is actually implemented.  New engines plug in through
:func:`strategy.solver_api.register_backend` (a :class:`SolverBackend`
subclass); new algorithms of the built-in engine are added to ``ALGORITHMS``
and to ``StreetGame.solve``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from core.cards import card_str, parse_cards
from core.ranges import Range
from database.db import Database
from strategy.solver_api import SolverRequest, SolverResult, available_backends, get_backend
from strategy.sources import Source

from .action_space import ActionSpace
from .range_manager import RangeManager

ALGORITHMS = {
    "cfr+": {"label": "CFR+", "default_iterations": 600,
             "note": "Regret matching+ con aggiornamenti alternati e media lineare. Consigliato."},
    "cfr": {"label": "CFR", "default_iterations": 1500,
            "note": "Counterfactual Regret Minimization classico: stessa soluzione, convergenza più lenta."},
    "mccfr": {"label": "MCCFR (chance sampling)", "default_iterations": 60000,
              "note": "Monte Carlo CFR: campiona una mano per giocatore a ogni iterazione. Rumoroso: "
                      "servono molte iterazioni; l'exploitability misurata dice quanto è vicino all'equilibrio."},
}


class SolutionClass(str, Enum):
    EQUITY = "equity"
    HEURISTIC = "heuristic"
    APPROX_EQUILIBRIUM = "approx_equilibrium"
    SOLVER_EQUILIBRIUM = "solver_equilibrium"

    @property
    def label(self) -> str:
        return {"equity": "Equity simulation", "heuristic": "Heuristic strategy",
                "approx_equilibrium": "Approximate equilibrium",
                "solver_equilibrium": "Solver-derived equilibrium"}[self.value]

    @property
    def explanation(self) -> str:
        return {
            "equity": "Probabilità di vincere allo showdown contro i range indicati. Non dice come giocare.",
            "heuristic": "Stima da un modello semplificato (una sola street, senza puntate future) o da range "
                         "indicativi. Utile per studiare, non è un equilibrio della mano.",
            "approx_equilibrium": "Equilibrio di Nash approssimato di un gioco astratto dichiarato (dimensioni e "
                                  "rilanci limitati), con exploitability misurata.",
            "solver_equilibrium": "Equilibrio calcolato da un solver esterno sull'albero completo. EFFE non ne "
                                  "include uno: questa classe compare solo con un backend registrato.",
        }[self.value]


# exploitability (in % of the pot) below which a river solution is shown as converged
CONVERGED_PCT = 0.5


def classify(result: SolverResult) -> SolutionClass:
    if result.backend != "effe-cfr" and result.source == Source.SOLVER:
        return SolutionClass.SOLVER_EQUILIBRIUM
    if result.source == Source.SOLVER:
        return SolutionClass.APPROX_EQUILIBRIUM
    if result.source == Source.EQUITY:
        return SolutionClass.EQUITY
    return SolutionClass.HEURISTIC


@dataclass
class SolveJob:
    """A user-defined solve, serialisable so that it can be saved and re-run."""

    name: str = "Soluzione"
    board: str = ""
    hero_range: str = ""
    villain_range: str = ""
    hero_hand: str = ""
    pot: float = 6.0
    stack: float = 97.0
    facing_bet: float = 0.0
    hero_closes: bool = False
    hero_position: str = "BTN"
    villain_position: str = "BB"
    n_players: int = 2
    actions: ActionSpace = field(default_factory=ActionSpace)
    algorithm: str = "cfr+"
    iterations: int = 600
    target_exploitability_pct: float = 0.1
    seed: int = 7

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d["actions"] = dict(self.actions.__dict__)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "SolveJob":
        d = dict(d)
        a = d.pop("actions", {})
        job = cls(**d)
        job.actions = ActionSpace(tuple(a.get("hero_bets", ())), tuple(a.get("villain_bets", ())),
                                  tuple(a.get("raises", ())), int(a.get("max_raises", 1)),
                                  float(a.get("allin_threshold", 2.5)))
        return job

    def request(self, ranges: RangeManager | None = None) -> SolverRequest:
        ranges = ranges or RangeManager()
        if self.algorithm not in ALGORITHMS:
            raise ValueError(f"Algoritmo non disponibile: {self.algorithm}")
        if self.n_players != 2:
            raise ValueError("Il solver interno risolve spot heads-up: con più giocatori usa Study (equity e pot odds).")
        board = parse_cards(self.board)
        hand = parse_cards(self.hero_hand) if self.hero_hand.strip() else []
        if hand and len(hand) != 2:
            raise ValueError("La mano dell'hero deve avere 2 carte")
        self.actions.validate()
        spec = self.actions.spec(self.pot, self.stack, self.facing_bet, self.hero_closes)
        spec.validate()
        return SolverRequest(board, ranges.parse(self.hero_range, "hero"), ranges.parse(self.villain_range, "villain"),
                             self.pot, self.stack, (hand[0], hand[1]) if hand else None, self.facing_bet,
                             self.hero_closes, spec.hero_bets, spec.villain_bets, spec.raises, spec.max_raises,
                             self.iterations, self.target_exploitability_pct, self.algorithm, seed=self.seed)


def run_job(job: SolveJob, ranges: RangeManager | None = None, backend: str | None = None, progress=None,
            should_stop=None) -> SolverResult:
    be = get_backend(backend)
    req = job.request(ranges)
    ok, why = be.supports(req)
    if not ok:
        raise ValueError(why)
    return be.solve(req, progress, should_stop)


def summarise(job: SolveJob, result: SolverResult) -> dict:
    cls = classify(result)
    return {
        "class": cls.value, "class_label": cls.label, "backend": result.backend,
        "exploitability_pct": result.exploitability_pct, "iterations": result.iterations,
        "hero_range_ev": result.hero_range_ev, "range_equity": result.range_equity,
        "hand_equity": result.hand_equity,
        "actions": [{"label": a.label, "kind": a.kind, "range_frequency": a.range_frequency,
                     "hand_frequency": a.hand_frequency, "hand_ev": a.hand_ev,
                     "villain_response": a.villain_response} for a in result.actions],
        "class_strategy": result.class_strategy, "provenance": result.provenance.lines(),
    }


class SolutionStore:
    """Saved solves (request + summary) in the ``solutions`` table."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, job: SolveJob, result: SolverResult) -> int:
        summ = summarise(job, result)
        with self.db.conn:
            cur = self.db.execute(
                "INSERT INTO solutions(name, created_at, kind, request, summary) VALUES (?,?,?,?,?)",
                (job.name.strip() or "Soluzione", datetime.now().isoformat(sep=" ", timespec="seconds"),
                 summ["class"], json.dumps(job.to_dict(), ensure_ascii=False), json.dumps(summ, ensure_ascii=False)))
        return cur.lastrowid

    def list(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT id, name, created_at, kind FROM solutions ORDER BY id DESC")]

    def get(self, solution_id: int) -> tuple[SolveJob, dict] | None:
        r = self.db.execute("SELECT * FROM solutions WHERE id = ?", (solution_id,)).fetchone()
        if r is None:
            return None
        return SolveJob.from_dict(json.loads(r["request"])), json.loads(r["summary"])

    def delete(self, solution_id: int) -> None:
        with self.db.conn:
            self.db.execute("DELETE FROM solutions WHERE id = ?", (solution_id,))


def board_text(cards) -> str:
    return " ".join(card_str(c) for c in cards)


__all__ = ["ALGORITHMS", "SolutionClass", "SolutionStore", "SolveJob", "available_backends", "classify", "run_job",
           "summarise", "Range"]
