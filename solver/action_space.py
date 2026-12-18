"""Action Space Generator: which bet and raise sizes the abstract game allows."""

from __future__ import annotations

from dataclasses import dataclass

from strategy import theory
from strategy.cfr import GameSpec


@dataclass(frozen=True)
class ActionSpace:
    hero_bets: tuple[float, ...] = (0.33, 0.75)       # pot fractions
    villain_bets: tuple[float, ...] = (0.33, 0.75)
    raises: tuple[float, ...] = (1.0,)
    max_raises: int = 1
    allin_threshold: float = 2.5                      # all-in offered when ≤ this many pots

    @classmethod
    def preset(cls, name: str) -> "ActionSpace":
        return PRESETS[name]

    @classmethod
    def geometric(cls, pot: float, stack: float, streets_left: int) -> "ActionSpace":
        """One size per player: the fraction that gets the stack in by the river with equal bets."""
        f = round(theory.geometric_fraction(stack / pot if pot > 0 else 0.0, max(1, streets_left)), 2)
        f = min(max(f, 0.1), 2.0)
        return cls((f,), (f,), (1.0,), 1)

    def validate(self) -> None:
        for name, fr in (("hero", self.hero_bets), ("avversario", self.villain_bets), ("rilanci", self.raises)):
            if any(f <= 0 or f > 5 for f in fr):
                raise ValueError(f"Dimensioni non valide per {name}: frazioni del piatto tra 0 e 5")
            if len(fr) > 4:
                raise ValueError("Al massimo 4 dimensioni per tipo di azione")
        if not 0 <= self.max_raises <= 3:
            raise ValueError("Numero massimo di rilanci tra 0 e 3")

    def spec(self, pot: float, stack: float, facing_bet: float = 0.0, hero_closes: bool = False) -> GameSpec:
        self.validate()
        return GameSpec(pot, stack, facing_bet, hero_closes, tuple(sorted(set(self.hero_bets))),
                        tuple(sorted(set(self.villain_bets))), tuple(sorted(set(self.raises))), self.max_raises,
                        self.allin_threshold)

    def describe(self) -> str:
        def pc(fr):
            return ", ".join(f"{f:.0%}" for f in fr) or "nessuna"
        return (f"Bet hero {pc(self.hero_bets)} · bet avversario {pc(self.villain_bets)} · "
                f"raise {pc(self.raises)} (max {self.max_raises})")


PRESETS = {
    "minimo": ActionSpace((0.75,), (0.75,), (1.0,), 1),
    "standard": ActionSpace((0.33, 0.75), (0.33, 0.75), (1.0,), 1),
    "ampio": ActionSpace((0.33, 0.66, 1.25), (0.33, 0.66, 1.25), (0.75,), 2),
}


def parse_sizes(text: str) -> tuple[float, ...]:
    """``"33, 75, 125"`` or ``"0.33 0.75"`` → pot fractions."""
    out = []
    for tok in text.replace("%", " ").replace(",", " ").replace(";", " ").split():
        v = float(tok)
        out.append(v / 100.0 if v > 5 else v)
    return tuple(sorted(set(round(v, 4) for v in out)))
