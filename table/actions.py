"""Action data model."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum, IntEnum


class Street(IntEnum):
    PREFLOP = 0
    FLOP = 1
    TURN = 2
    RIVER = 3
    SHOWDOWN = 4

    @property
    def label(self) -> str:
        return ("Preflop", "Flop", "Turn", "River", "Showdown")[int(self)]

    @property
    def board_cards(self) -> int:
        return (0, 3, 4, 5, 5)[int(self)]


class ActionType(str, Enum):
    POST_ANTE = "ante"
    POST_SB = "sb"
    POST_BB = "bb"
    FOLD = "fold"
    CHECK = "check"
    CALL = "call"
    BET = "bet"
    RAISE = "raise"
    ALL_IN = "allin"      # input shortcut: resolved by the engine to call / bet / raise

    @property
    def is_post(self) -> bool:
        return self in (ActionType.POST_ANTE, ActionType.POST_SB, ActionType.POST_BB)

    @property
    def is_aggressive(self) -> bool:
        return self in (ActionType.BET, ActionType.RAISE)


_AGGRO_LABELS_PRE = {1: "raise", 2: "3-bet", 3: "4-bet", 4: "5-bet"}
_AGGRO_LABELS_POST = {1: "bet", 2: "raise", 3: "3-bet", 4: "4-bet", 5: "5-bet"}


def aggression_label(street: Street, level: int) -> str:
    """Name of the ``level``-th bet/raise of a street ("raise", "3-bet", ...)."""
    table = _AGGRO_LABELS_PRE if street == Street.PREFLOP else _AGGRO_LABELS_POST
    return table.get(level, f"{level + (1 if street == Street.PREFLOP else 0)}-bet")


@dataclass(frozen=True)
class Action:
    """One recorded action, with everything derived by the engine.

    ``amount`` is the chips added by this action, ``to_amount`` the player's
    total on the street afterwards, ``invested`` the player's total in the hand.
    ``pct_pot`` is the size relative to the pot: for a bet ``amount / pot``; for
    a raise ``(raise increment) / (pot after calling)``.
    """

    seq: int
    street: Street
    seat: int
    position: str
    type: ActionType
    amount: float = 0.0
    to_amount: float = 0.0
    invested: float = 0.0
    pot_before: float = 0.0
    pot_after: float = 0.0
    to_call_before: float = 0.0
    pct_pot: float | None = None
    level: int = 0            # 1 = first bet/raise of the street, 2 = next raise...
    all_in: bool = False
    full_raise: bool = True   # False for an all-in that does not reopen the betting

    @property
    def label(self) -> str:
        if self.type.is_aggressive:
            return aggression_label(self.street, self.level)
        return {"ante": "ante", "sb": "small blind", "bb": "big blind", "fold": "fold", "check": "check",
                "call": "call"}[self.type.value]

    def describe(self, unit: float = 1.0, suffix: str = "") -> str:
        """Human readable line, amounts divided by ``unit`` (e.g. the big blind)."""
        def f(x: float) -> str:
            return f"{x / unit:.2f}".rstrip("0").rstrip(".") + suffix
        t = self.label
        if self.type in (ActionType.FOLD, ActionType.CHECK):
            s = t
        elif self.type == ActionType.CALL or self.type.is_post:
            s = f"{t} {f(self.amount)}"
        elif self.type == ActionType.BET:
            s = f"{t} {f(self.to_amount)}"
        else:
            s = f"{t} a {f(self.to_amount)}"
        if self.pct_pot is not None and self.type.is_aggressive:
            s += f" ({self.pct_pot:.0%} pot)"
        if self.all_in:
            s += " · all-in"
        return f"{self.position}: {s}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["street"] = int(self.street)
        d["type"] = self.type.value
        return d
