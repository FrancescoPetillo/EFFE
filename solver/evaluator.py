"""Strategy Evaluator: compares alternative strategies on a solved spot.

For each candidate root strategy of the hero the evaluator reports

* ``ev`` – range EV when the opponent keeps the solved strategy;
* ``ev_worst`` – range EV when the opponent best-responds to the candidate;
* ``exploitable`` – ``ev − ev_worst``: what a perfectly adapting opponent takes.

Deeper hero decisions (after a check-raise, for instance) stay on the solved
strategy, so the comparison isolates the first decision.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from strategy.solver_api import SolverResult


@dataclass
class StrategyScore:
    name: str
    description: str
    frequencies: dict[str, float]      # action label -> range frequency
    ev: float
    ev_worst: float

    @property
    def exploitable(self) -> float:
        return self.ev - self.ev_worst


def _combo_equity(result: SolverResult) -> np.ndarray:
    em = result.matrix
    hw, vw = result.weights
    v = em.valid.astype(np.float64)
    mass = v @ vw
    return np.divide((em.equity * v) @ vw, mass, out=np.zeros_like(mass), where=mass > 0)


def candidate_strategies(result: SolverResult) -> list[tuple[str, str, np.ndarray]]:
    """Built-in alternatives: equilibrium, each pure action, and equity-threshold strategies."""
    game = result.game
    root = game.root
    a, n = root.strat_sum.shape
    eq = _combo_equity(result)
    out = [("Soluzione", "Strategia calcolata dal solver", game.average(root).copy())]
    passive = next((i for i, k in enumerate(root.kinds) if k in ("check", "call")), 0)
    for i, label in enumerate(root.labels):
        if root.kinds[i] == "fold":
            continue
        s = np.zeros((a, n))
        s[i] = 1.0
        out.append((f"Sempre {label}", f"Tutto il range gioca {label}", s))
    aggro = [i for i, k in enumerate(root.kinds) if k in ("bet", "raise")]
    if aggro:
        big = aggro[-1]
        for thr in (0.5, 0.7):
            s = np.zeros((a, n))
            s[big, eq >= thr] = 1.0
            fallback = passive if "fold" not in root.kinds else root.kinds.index("fold")
            if "fold" in root.kinds:
                # facing a bet: raise strong, call what has the odds, fold the rest
                need = result.game.spec.facing_bet / (result.game.spec.pot + result.game.spec.facing_bet)
                call = root.kinds.index("call")
                s[call, (eq < thr) & (eq >= need)] = 1.0
                s[fallback, eq < need] = 1.0
                desc = f"{root.labels[big]} con equity ≥ {thr:.0%}, call con le odds, fold il resto"
            else:
                s[passive, eq < thr] = 1.0
                desc = f"{root.labels[big]} con equity ≥ {thr:.0%}, {root.labels[passive]} il resto (solo valore)"
            out.append((f"Solo valore ≥ {thr:.0%}", desc, s))
    return out


def evaluate(result: SolverResult, name: str, description: str, strategy: np.ndarray) -> StrategyScore:
    game = result.game
    hw = result.weights[0] * game.mv[0] @ game.w[1] if False else result.weights[0] * (game.mv[0] @ game.w[1])
    s = strategy / np.maximum(strategy.sum(axis=0, keepdims=True), 1e-12)
    freq = (s * hw).sum(axis=1) / hw.sum()
    vals = game.evaluate_root_strategy(s)
    return StrategyScore(name, description, {lab: float(f) for lab, f in zip(game.root.labels, freq)},
                         vals["ev"], vals["ev_worst"])


def compare_strategies(result: SolverResult, extra: list[tuple[str, str, np.ndarray]] | None = None
                       ) -> list[StrategyScore]:
    if result.game is None or result.matrix is None:
        raise ValueError("La soluzione non contiene il gioco risolto")
    return [evaluate(result, n, d, s) for n, d, s in candidate_strategies(result) + list(extra or [])]


def class_strategy_matrix(result: SolverResult, per_class: dict[str, list[float]]) -> np.ndarray:
    """Build a root strategy from per-class action frequencies (missing classes keep the solution)."""
    from core.ranges import hand_to_class

    game = result.game
    s = game.average(game.root).copy()
    for i, (c1, c2) in enumerate(result.matrix.hero):
        fr = per_class.get(hand_to_class(int(c1), int(c2)))
        if fr is not None:
            col = np.asarray(fr, dtype=np.float64)
            if col.sum() > 0:
                s[:, i] = col / col.sum()
    return s
