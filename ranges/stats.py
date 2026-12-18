"""Numbers describing a range and the relation between two ranges."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from core.ranges import ALL_CLASSES, TOTAL_COMBOS, Range, class_size

DATA_FILE = "preflop_equity_169.npz"


def _data_path() -> Path:
    import sys
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return root / "assets" / "data" / DATA_FILE


@dataclass(frozen=True)
class RangeStats:
    classes: int                 # hand classes with weight > 0
    combos: float                # weighted combos (of 1326)
    coverage: float              # combos / 1326
    pairs: float                 # weighted combos by shape
    suited: float
    offsuit: float
    full_weight: int             # classes at 100%
    mixed: int                   # classes with 0 < weight < 100%
    mean_weight: float           # average weight of the selected classes

    @property
    def shares(self) -> dict[str, float]:
        t = self.combos or 1.0
        return {"Coppie": self.pairs / t, "Suited": self.suited / t, "Offsuit": self.offsuit / t}


def range_stats(r: Range) -> RangeStats:
    pairs = suited = off = 0.0
    full = mixed = 0
    ws = []
    for hc, w in r.items():
        n = class_size(hc) * w
        if len(hc) == 2:
            pairs += n
        elif hc.endswith("s"):
            suited += n
        else:
            off += n
        full += w >= 1.0
        mixed += w < 1.0
        ws.append(w)
    combos = pairs + suited + off
    return RangeStats(len(ws), combos, combos / TOTAL_COMBOS, pairs, suited, off, int(full), int(mixed),
                      sum(ws) / len(ws) if ws else 0.0)


def intersection(a: Range, b: Range) -> Range:
    """Hands in both ranges, each at the smaller of the two weights."""
    out = Range(name=f"{a.name or 'A'} ∩ {b.name or 'B'}")
    for hc, w in a.items():
        m = min(w, b.weight(hc))
        if m > 0:
            out.set(hc, m)
    return out


def difference(a: Range, b: Range) -> Range:
    """Part of ``a`` not covered by ``b`` (weights subtracted)."""
    out = Range(name=f"{a.name or 'A'} − {b.name or 'B'}")
    for hc, w in a.items():
        m = w - b.weight(hc)
        if m > 1e-9:
            out.set(hc, m)
    return out


@lru_cache(maxsize=1)
def preflop_table() -> dict | None:
    """All-in preflop equity of every class against every other (Monte Carlo table shipped with EFFE)."""
    path = _data_path()
    if not path.exists():
        return None
    z = np.load(path)
    return {"equity": z["equity"].astype(np.float64), "pairs": z["pairs"].astype(np.float64),
            "boards": int(z["boards"]), "seed": int(z["seed"])}


def weights_vector(r: Range) -> np.ndarray:
    return np.asarray([r.weight(hc) for hc in ALL_CLASSES], dtype=np.float64)


@dataclass(frozen=True)
class PreflopEdge:
    equity_a: float
    equity_b: float
    boards: int                 # Monte Carlo boards behind the table
    precision: str

    @property
    def advantage(self) -> float:
        return self.equity_a - self.equity_b


def preflop_range_equity(a: Range, b: Range) -> PreflopEdge | None:
    """All-in preflop equity of range ``a`` against range ``b`` (card removal included).

    Returns ``None`` when the table is missing or the ranges share no compatible combos.
    It is an **equity simulation** (hands run to showdown), not a strategy.
    """
    t = preflop_table()
    if t is None:
        return None
    wa, wb = weights_vector(a), weights_vector(b)
    den = float(wa @ t["pairs"] @ wb)
    if den <= 0:
        return None
    eq = float(wa @ (t["pairs"] * t["equity"]) @ wb) / den
    se = 0.5 / (0.7 * t["boards"]) ** 0.5
    boards = f"{t['boards']:,}".replace(",", ".")
    return PreflopEdge(eq, 1.0 - eq, t["boards"], f"tabella Monte Carlo, {boards} board (±{2 * se:.1%})")


def class_equity_vs_range(b: Range) -> dict[str, float] | None:
    """All-in preflop equity of each of the 169 classes against range ``b``."""
    t = preflop_table()
    if t is None:
        return None
    wb = weights_vector(b)
    den = t["pairs"] @ wb
    num = (t["pairs"] * t["equity"]) @ wb
    return {hc: float(num[i] / den[i]) for i, hc in enumerate(ALL_CLASSES) if den[i] > 0}
