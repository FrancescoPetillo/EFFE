"""Action Space Generator: which bets and raises a solution may use."""

from __future__ import annotations

import re
from dataclasses import dataclass

from strategy.cfr import GameSpec

PRESETS = {
    "Standard (33% · 75%)": ((0.33, 0.75), (0.33, 0.75), (1.0,)),
    "Piccolo (25% · 50%)": ((0.25, 0.5), (0.25, 0.5), (0.75,)),
    "Polarizzato (75% · 150%)": ((0.75, 1.5), (0.75, 1.5), (1.0,)),
    "Singola size (50%)": ((0.5,), (0.5,), (1.0,)),
    "Ampio (33% · 66% · 125%)": ((0.33, 0.66, 1.25), (0.33, 0.66, 1.25), (1.0,)),
}


def parse_sizes(text: str) -> tuple[float, ...]:
    """``"33, 75, 150"`` or ``"0.33 0.75"`` → pot fractions (sorted, unique)."""
    out = set()
    for tok in re.split(r"[,;\s]+", text.strip()):
        if not tok:
            continue
        try:
            v = float(tok.rstrip("%").replace(",", "."))
        except ValueError:
            raise ValueError(f"Size non valida: {tok!r}") from None
        if tok.endswith("%") or v > 5:
            v /= 100.0
        if not 0.05 <= v <= 5.0:
            raise ValueError(f"Size fuori intervallo (5%–500% del piatto): {tok!r}")
        out.add(round(v, 4))
    return tuple(sorted(out))


@dataclass(frozen=True)
class ActionSpace:
    hero_bets: tuple[float, ...] = (0.33, 0.75)
    villain_bets: tuple[float, ...] = (0.33, 0.75)
    raises: tuple[float, ...] = (1.0,)
    max_raises: int = 1
    allin_threshold: float = 2.5

    @classmethod
    def preset(cls, name: str) -> "ActionSpace":
        h, v, r = PRESETS[name]
        return cls(h, v, r)

    @classmethod
    def from_text(cls, hero: str, villain: str = "", raises: str = "100", max_raises: int = 1) -> "ActionSpace":
        h = parse_sizes(hero)
        return cls(h, parse_sizes(villain) if villain.strip() else h, parse_sizes(raises) or (1.0,),
                   max(0, min(3, int(max_raises))))

    def spec(self, pot: float, stack: float, facing_bet: float = 0.0, hero_closes: bool = False) -> GameSpec:
        return GameSpec(pot, stack, facing_bet, hero_closes, self.hero_bets, self.villain_bets, self.raises,
                        self.max_raises, self.allin_threshold)

    def describe(self) -> str:
        def f(xs):
            return " · ".join(f"{x:.0%}" for x in xs) or "nessuna"
        return (f"Puntate hero {f(self.hero_bets)}; avversario {f(self.villain_bets)}; rilanci {f(self.raises)} "
                f"(max {self.max_raises}); all-in se ≤ {self.allin_threshold:g}× piatto")

    def to_dict(self) -> dict:
        return {"hero_bets": list(self.hero_bets), "villain_bets": list(self.villain_bets),
                "raises": list(self.raises), "max_raises": self.max_raises, "allin_threshold": self.allin_threshold}

    @classmethod
    def from_dict(cls, d: dict) -> "ActionSpace":
        return cls(tuple(d.get("hero_bets", (0.33, 0.75))), tuple(d.get("villain_bets", (0.33, 0.75))),
                   tuple(d.get("raises", (1.0,))), int(d.get("max_raises", 1)), float(d.get("allin_threshold", 2.5)))
