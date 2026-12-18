"""Provenance of analytical results."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Source(str, Enum):
    EQUITY = "equity"
    THEORY = "theory"          # closed formulas (pot odds, MDF, break-even points)
    CHART = "chart"            # indicative preflop ranges shipped with EFFE
    HEURISTIC = "heuristic"    # model based estimate
    SOLVER = "solver"          # equilibrium of a stated abstract game
    EXPLOIT = "exploit"        # deviation based on observed opponent data
    UNAVAILABLE = "unavailable"

    @property
    def label(self) -> str:
        return {
            "equity": "Calcolo di equity", "theory": "Formula teorica", "chart": "Range indicativi",
            "heuristic": "Stima euristica", "solver": "Soluzione solver", "exploit": "Exploitativa",
            "unavailable": "Non disponibile",
        }[self.value]

    @property
    def short(self) -> str:
        return {"equity": "EQUITY", "theory": "TEORIA", "chart": "CHART", "heuristic": "STIMA",
                "solver": "SOLVER", "exploit": "EXPLOIT", "unavailable": "N/D"}[self.value]


@dataclass
class Provenance:
    source: Source
    method: str
    assumptions: list[str] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)
    samples: int | None = None
    precision: str | None = None

    def lines(self) -> list[str]:
        out = [f"Tipo: {self.source.label}", f"Metodo: {self.method}"]
        if self.samples is not None:
            out.append("Scenari / iterazioni: " + f"{self.samples:,}".replace(",", "."))
        if self.precision:
            out.append(f"Precisione: {self.precision}")
        out += [f"Ipotesi: {a}" for a in self.assumptions]
        out += [f"Limite: {x}" for x in self.limits]
        return out
