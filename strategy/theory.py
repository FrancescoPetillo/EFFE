"""Game-theory formulas for a single bet (closed form, exact).

Notation: ``pot`` is the pot before the bet, ``bet`` the size of the bet.

* The caller is offered ``bet : (pot + bet)`` and needs equity
  ``bet / (pot + 2·bet)`` to call.
* **Alpha** = ``bet / (pot + bet)``: how often a pure bluff must work to break
  even; it is also the largest folding frequency that does not make bluffing
  any two cards automatically profitable.
* **MDF** (minimum defence frequency) = ``1 - alpha = pot / (pot + bet)``.
* A polarised bettor makes a bluff-catcher **indifferent** when bluffs are
  ``bet / (pot + 2·bet)`` of the betting range.
"""

from __future__ import annotations

from dataclasses import dataclass


def alpha(pot: float, bet: float) -> float:
    if pot < 0 or bet <= 0:
        raise ValueError("pot >= 0 e bet > 0")
    return bet / (pot + bet)


def mdf(pot: float, bet: float) -> float:
    return 1.0 - alpha(pot, bet)


def caller_required_equity(pot: float, bet: float) -> float:
    if pot < 0 or bet <= 0:
        raise ValueError("pot >= 0 e bet > 0")
    return bet / (pot + 2 * bet)


def bluff_share(pot: float, bet: float) -> float:
    """Share of bluffs in a polarised betting range that makes a bluff-catcher indifferent."""
    return caller_required_equity(pot, bet)


def value_to_bluff_ratio(pot: float, bet: float) -> float:
    """Value combos per bluff combo at indifference: ``(pot + bet) / bet``."""
    return (pot + bet) / bet


def bluff_ev(pot: float, bet: float, fold_frequency: float) -> float:
    """EV of a pure bluff (zero equity when called)."""
    if not 0 <= fold_frequency <= 1:
        raise ValueError("frequenza di fold tra 0 e 1")
    return fold_frequency * pot - (1 - fold_frequency) * bet


def raise_alpha(pot: float, bet: float, raise_to: float) -> float:
    """Break-even fold frequency for a bluff-raise to ``raise_to`` over ``bet``.

    Risk ``raise_to`` to win ``pot + bet`` (``pot`` excludes the bet).
    """
    if raise_to <= bet:
        raise ValueError("Il rilancio deve superare la puntata")
    return raise_to / (pot + bet + raise_to)


def geometric_fraction(spr: float, streets: int) -> float:
    """Pot fraction to bet on each of ``streets`` so that the last bet is all-in."""
    if streets < 1 or spr < 0:
        raise ValueError("streets >= 1 e SPR >= 0")
    return ((1 + 2 * spr) ** (1 / streets) - 1) / 2


@dataclass(frozen=True)
class BetTheory:
    pot: float
    bet: float
    pct_pot: float
    alpha: float
    mdf: float
    caller_equity: float
    bluff_share: float
    value_per_bluff: float


def bet_theory(pot: float, bet: float) -> BetTheory:
    return BetTheory(pot, bet, bet / pot if pot else float("inf"), alpha(pot, bet), mdf(pot, bet),
                     caller_required_equity(pot, bet), bluff_share(pot, bet), value_to_bluff_ratio(pot, bet))


@dataclass(frozen=True)
class RangeShape:
    label: str            # "polarizzato" | "lineare (merged)" | "condensato" | "misto"
    strong: float         # weighted share of combos with equity >= 0.70
    medium: float         # 0.40 .. 0.70
    weak: float           # < 0.40
    polarization: float   # strong + weak


def range_shape(equities, weights) -> RangeShape:
    """Classify a range from its combos' equities against the opposing range.

    Definition used by EFFE (a descriptive convention, not a theorem):
    polarised when strong + weak >= 75% with both ends >= 15%; condensed when
    the middle band holds >= 60%; linear/merged when strong + medium >= 80%
    with strong >= 25%.
    """
    tot = float(sum(weights))
    if tot <= 0:
        return RangeShape("vuoto", 0.0, 0.0, 0.0, 0.0)
    s = sum(w for e, w in zip(equities, weights) if e >= 0.70) / tot
    k = sum(w for e, w in zip(equities, weights) if e < 0.40) / tot
    m = 1.0 - s - k
    if s + k >= 0.75 and s >= 0.15 and k >= 0.15:
        label = "polarizzato"
    elif m >= 0.60:
        label = "condensato"
    elif s + m >= 0.80 and s >= 0.25:
        label = "lineare (merged)"
    else:
        label = "misto"
    return RangeShape(label, s, m, k, s + k)
