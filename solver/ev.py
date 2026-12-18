"""Expected Value Calculator: closed-form EVs and the per-action EVs of a solved spot."""

from __future__ import annotations

from dataclasses import dataclass

from core.odds import ev_bet, ev_call
from strategy import theory
from strategy.solver_api import SolverResult

__all__ = ["ActionEV", "action_evs", "call_ev", "bet_ev", "bluff_ev", "breakeven_fold_frequency"]


def call_ev(equity: float, pot: float, call: float) -> float:
    """EV of calling ``call`` into ``pot`` (bet included), no further betting."""
    return ev_call(equity, pot, call)


def bet_ev(fold_frequency: float, pot: float, bet: float, equity_when_called: float) -> float:
    """EV of betting ``bet`` into ``pot`` given how often the opponent folds."""
    return ev_bet(fold_frequency, pot, bet, equity_when_called)


def bluff_ev(pot: float, bet: float, fold_frequency: float) -> float:
    return theory.bluff_ev(pot, bet, fold_frequency)


def breakeven_fold_frequency(pot: float, bet: float) -> float:
    return theory.alpha(pot, bet)


@dataclass
class ActionEV:
    label: str
    kind: str
    range_frequency: float
    hand_frequency: float | None
    hand_ev: float | None          # chips; folding now = 0
    ev_loss: float | None          # vs the best action for this hand


def action_evs(result: SolverResult) -> list[ActionEV]:
    """Frequencies and EVs of the hero's root actions (EVs only when a hand was given)."""
    evs = [a.hand_ev for a in result.actions if a.hand_ev is not None]
    best = max(evs) if evs else None
    return [ActionEV(a.label, a.kind, a.range_frequency, a.hand_frequency, a.hand_ev,
                     None if a.hand_ev is None or best is None else best - a.hand_ev) for a in result.actions]
