"""Custom solutions: a JSON-able request, the solved report and its storage."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from core.cards import parse_cards
from core.ranges import Range
from database.db import Database

from .actions import ActionSpace
from .ev import StrategyEvaluator, StrategyScore
from .interface import ALGORITHMS, SolutionClass, SolverRequest, SolverResult, classify, get_backend
from .tree import GameTreeBuilder, TreeStats


@dataclass
class SolutionRequest:
    name: str = "Soluzione"
    board: str = ""
    hero_range: str = ""               # notation; empty = any two cards
    villain_range: str = ""
    pot: float = 6.0
    stack: float = 97.0
    facing_bet: float = 0.0
    hero_closes: bool = False
    hero_hand: str = ""
    space: ActionSpace = field(default_factory=ActionSpace)
    algorithm: str = "cfr+"
    iterations: int = 500
    target_exploitability_pct: float = 0.2
    hero_position: str = ""
    villain_position: str = ""
    n_players: int = 2
    constraints: str = ""              # free text describing the situation (kept with the solution)

    def validate(self) -> None:
        algo = ALGORITHMS.get(self.algorithm)
        if algo is None or not algo.available:
            raise ValueError(f"Algoritmo non disponibile: {self.algorithm}"
                             + (f" — {algo.note}" if algo else ""))
        if self.n_players != 2:
            raise ValueError("Il solver interno risolve solo situazioni heads-up (due giocatori nel piatto)")
        if not 10 <= self.iterations <= 20_000:
            raise ValueError("Iterazioni tra 10 e 20.000")

    def to_solver(self) -> SolverRequest:
        self.validate()
        board = parse_cards(self.board) if self.board.strip() else []
        hand = parse_cards(self.hero_hand) if self.hero_hand.strip() else []
        if hand and len(hand) != 2:
            raise ValueError("La mano dell'hero deve avere 2 carte")
        sp = self.space
        return SolverRequest(
            board, Range.parse(self.hero_range) if self.hero_range.strip() else None,
            Range.parse(self.villain_range) if self.villain_range.strip() else None, float(self.pot),
            float(self.stack), (hand[0], hand[1]) if hand else None, float(self.facing_bet), self.hero_closes,
            sp.hero_bets, sp.villain_bets, sp.raises, sp.max_raises, int(self.iterations),
            float(self.target_exploitability_pct), self.algorithm)

    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in (
            "name", "board", "hero_range", "villain_range", "pot", "stack", "facing_bet", "hero_closes",
            "hero_hand", "algorithm", "iterations", "target_exploitability_pct", "hero_position",
            "villain_position", "n_players", "constraints")}
        d["space"] = self.space.to_dict()
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "SolutionRequest":
        d = dict(d)
        space = ActionSpace.from_dict(d.pop("space", {}))
        return cls(space=space, **{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class SolutionReport:
    request: SolutionRequest
    result: SolverResult
    klass: SolutionClass
    tree: TreeStats
    comparisons: list[StrategyScore]

    def summary(self) -> dict:
        r = self.result
        return {
            "class": self.klass.value, "class_label": self.klass.label, "backend": r.backend,
            "board": self.request.board,
            "exploitability_pct": r.exploitability_pct, "iterations": r.iterations, "hero_range_ev": r.hero_range_ev,
            "range_equity": r.range_equity, "hand_equity": r.hand_equity,
            "actions": [{"label": a.label, "kind": a.kind, "amount": a.amount, "range_frequency": a.range_frequency,
                         "hand_frequency": a.hand_frequency, "hand_ev": a.hand_ev,
                         "villain_response": a.villain_response} for a in r.actions],
            "comparisons": [{"name": c.name, "ev": c.ev, "ev_loss": c.ev_loss, "frequencies": c.frequencies}
                            for c in self.comparisons],
            "tree": vars(self.tree), "provenance": r.provenance.lines(),
        }


def solve_custom(req: SolutionRequest, progress: Callable[[float], None] | None = None,
                 should_stop: Callable[[], bool] | None = None, backend: str | None = None) -> SolutionReport:
    sreq = req.to_solver()
    be = get_backend(backend)
    ok, why = be.supports(sreq)
    if not ok:
        raise ValueError(why)
    result = be.solve(sreq, progress, should_stop)
    tree = GameTreeBuilder(sreq.spec()).stats()
    comparisons = StrategyEvaluator(result).compare() if result.game is not None else []
    return SolutionReport(req, result, classify(result.provenance, result.backend), tree, comparisons)


class SolutionStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, name: str, kind: str, request: dict, summary: dict) -> int:
        with self.db.conn:
            cur = self.db.execute(
                "INSERT INTO solutions(name, created_at, kind, request, summary) VALUES (?,?,?,?,?)",
                (name.strip() or "Soluzione", datetime.now().isoformat(sep=" ", timespec="seconds"), kind,
                 json.dumps(request, ensure_ascii=False), json.dumps(summary, ensure_ascii=False)))
        return cur.lastrowid

    def list(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT id, name, created_at, kind FROM solutions ORDER BY created_at DESC, id DESC")]

    def get(self, solution_id: int) -> dict | None:
        r = self.db.execute("SELECT * FROM solutions WHERE id = ?", (solution_id,)).fetchone()
        if r is None:
            return None
        return {"id": r["id"], "name": r["name"], "created_at": r["created_at"], "kind": r["kind"],
                "request": json.loads(r["request"]), "summary": json.loads(r["summary"])}

    def delete(self, solution_id: int) -> None:
        with self.db.conn:
            self.db.execute("DELETE FROM solutions WHERE id = ?", (solution_id,))
