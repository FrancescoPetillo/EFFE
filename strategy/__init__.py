"""Strategy Engine.

Every number produced here carries its :class:`~strategy.sources.Provenance`
and belongs to exactly one of four families that the UI never mixes up:

1. **equity** – probability computations (exact enumeration or Monte Carlo);
2. **heuristic** – model based estimates (one-street model, charts, formulas);
3. **solver** – equilibrium of an explicitly stated abstract game;
4. **exploit** – deviations driven by observed opponent tendencies.
"""

from .sources import Provenance, Source

__all__ = ["Provenance", "Source"]
