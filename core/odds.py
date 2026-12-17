"""Pot odds, required equity, EV, SPR, effective stack, implied odds.

Conventions (all amounts in the same unit, chips or big blinds):

* ``pot`` is the pot **before** the hero calls, *including* the opponent's bet.
* ``call`` is the amount the hero must put in to call.

Formulas::

    pot odds (ratio)        = pot : call
    required equity         = call / (pot + call)
    EV(call)                = equity * pot - (1 - equity) * call
    EV with implied/reverse = equity * (pot + W) - (1 - equity) * (call + L)
    implied odds needed W*  = call / equity - pot - call          (EV = 0)
    SPR                     = effective stack / pot
    effective stack         = min(hero, max(opponents))
    bb/100                  = (net in big blinds) / hands * 100
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence


class OddsError(ValueError):
    pass


def _non_negative(**values: float) -> None:
    for k, v in values.items():
        if v is None or v < 0:
            raise OddsError(f"{k} deve essere >= 0 (ricevuto {v})")


def _probability(name: str, p: float) -> None:
    if not 0.0 <= p <= 1.0:
        raise OddsError(f"{name} deve essere tra 0 e 1 (ricevuto {p})")


def pot_odds_ratio(pot: float, call: float) -> float:
    """``pot / call`` (e.g. 3.0 means 3:1)."""
    _non_negative(pot=pot, call=call)
    if call == 0:
        raise OddsError("call deve essere > 0")
    return pot / call


def required_equity(pot: float, call: float) -> float:
    """Minimum equity for a break-even call: ``call / (pot + call)``."""
    _non_negative(pot=pot, call=call)
    if pot + call == 0:
        raise OddsError("pot + call deve essere > 0")
    return call / (pot + call)


def expected_value(outcomes: Iterable[tuple[float, float]]) -> float:
    """Generic EV of ``(probability, value)`` outcomes; probabilities must sum to 1."""
    outs = list(outcomes)
    total = sum(p for p, _ in outs)
    if abs(total - 1.0) > 1e-9:
        raise OddsError(f"Le probabilità devono sommare a 1 (somma {total})")
    for p, _ in outs:
        _probability("probabilità", p)
    return sum(p * v for p, v in outs)


def ev_call(equity: float, pot: float, call: float, implied: float = 0.0, reverse: float = 0.0) -> float:
    """EV of calling, optionally with implied winnings and reverse-implied losses."""
    _probability("equity", equity)
    _non_negative(pot=pot, call=call, implied=implied, reverse=reverse)
    return equity * (pot + implied) - (1.0 - equity) * (call + reverse)


def ev_bet(fold_equity: float, pot: float, bet: float, equity_when_called: float) -> float:
    """EV of a bet/raise: fold equity wins the pot, otherwise an all-in-style showdown.

    ``EV = f * pot + (1 - f) * (eq * (pot + bet) - (1 - eq) * bet)``
    """
    _probability("fold_equity", fold_equity)
    _probability("equity_when_called", equity_when_called)
    _non_negative(pot=pot, bet=bet)
    called = equity_when_called * (pot + bet) - (1 - equity_when_called) * bet
    return fold_equity * pot + (1 - fold_equity) * called


def required_equity_with_implied(pot: float, call: float, implied: float = 0.0, reverse: float = 0.0) -> float:
    """Break-even equity when future winnings ``implied`` and losses ``reverse`` are included."""
    _non_negative(pot=pot, call=call, implied=implied, reverse=reverse)
    denom = pot + implied + call + reverse
    if denom == 0:
        raise OddsError("Importi tutti nulli")
    return (call + reverse) / denom


def implied_odds_needed(equity: float, pot: float, call: float) -> float:
    """Extra amount that must be won on later streets for a call to break even.

    Returns 0 when the call is already profitable on direct pot odds.
    """
    _probability("equity", equity)
    _non_negative(pot=pot, call=call)
    if equity == 0:
        return float("inf")
    return max(0.0, call / equity - pot - call)


def reverse_implied_tolerance(equity: float, pot: float, call: float) -> float:
    """Largest extra loss (when behind) that still keeps the call break-even.

    Solves ``eq * pot - (1 - eq) * (call + L) = 0`` for ``L``; 0 if the call is
    already -EV.
    """
    _probability("equity", equity)
    _non_negative(pot=pot, call=call)
    if equity == 1:
        return float("inf")
    return max(0.0, equity * pot / (1 - equity) - call)


def spr(effective: float, pot: float) -> float:
    _non_negative(effective=effective, pot=pot)
    if pot == 0:
        raise OddsError("pot deve essere > 0")
    return effective / pot


def effective_stack(hero: float, opponents: Sequence[float]) -> float:
    """``min(hero, max(opponents))`` – the most the hero can win or lose."""
    _non_negative(hero=hero)
    if not opponents:
        raise OddsError("Serve almeno uno stack avversario")
    for o in opponents:
        _non_negative(opponent=o)
    return min(hero, max(opponents))


def chips_to_bb(chips: float, big_blind: float) -> float:
    if big_blind <= 0:
        raise OddsError("big blind deve essere > 0")
    return chips / big_blind


def bb_to_chips(bb: float, big_blind: float) -> float:
    if big_blind <= 0:
        raise OddsError("big blind deve essere > 0")
    return bb * big_blind


def bb_per_100(net_bb: float, hands: int) -> float:
    if hands <= 0:
        raise OddsError("Servono mani > 0")
    return net_bb / hands * 100.0


@dataclass(frozen=True)
class CallAnalysis:
    pot_odds_ratio: float
    required_equity: float
    equity: float
    ev: float
    ev_with_implied: float
    required_equity_with_implied: float
    implied_needed: float
    reverse_tolerance: float
    profitable: bool


def analyze_call(pot: float, call: float, equity: float, implied: float = 0.0,
                 reverse: float = 0.0) -> CallAnalysis:
    ev = ev_call(equity, pot, call)
    ev_i = ev_call(equity, pot, call, implied, reverse)
    return CallAnalysis(
        pot_odds_ratio=pot_odds_ratio(pot, call), required_equity=required_equity(pot, call),
        equity=equity, ev=ev, ev_with_implied=ev_i,
        required_equity_with_implied=required_equity_with_implied(pot, call, implied, reverse),
        implied_needed=implied_odds_needed(equity, pot, call),
        reverse_tolerance=reverse_implied_tolerance(equity, pot, call),
        profitable=ev_i > 0,
    )
