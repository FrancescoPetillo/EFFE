"""Heads-up push/fold game: the small blind jams or folds, the big blind calls or folds.

A complete, well defined abstract game that EFFE solves to an approximate Nash
equilibrium with CFR+ over the 169 starting-hand classes.  Pay-offs use the
shipped preflop equity table (Monte Carlo) with card removal between the two
players.  It is the equilibrium of *this* game: strategies that min-raise or
limp are outside the model.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from core.ranges import ALL_CLASSES, Range, class_size
from ranges.stats import preflop_table
from strategy.sources import Provenance, Source

MAX_STACK_BB = 25.0


@dataclass
class PushFoldSolution:
    stack_bb: float
    push: np.ndarray            # (169,) jam frequency of the small blind
    call: np.ndarray            # (169,) call frequency of the big blind
    ev_push: np.ndarray         # (169,) EV in BB of jamming (folding = -small blind)
    ev_call: np.ndarray         # (169,) EV in BB of calling (folding = -1)
    exploitability_bb: float    # average best-response gain, BB per hand
    iterations: int
    small_blind: float
    ante: float

    def _range(self, arr: np.ndarray, name: str) -> Range:
        r = Range(name=name)
        for i, hc in enumerate(ALL_CLASSES):
            w = float(np.round(arr[i], 3))
            if w >= 0.005:
                r.set(hc, min(1.0, w))
        return r

    @property
    def push_range(self) -> Range:
        return self._range(self.push, f"Push SB {self.stack_bb:g} BB")

    @property
    def call_range(self) -> Range:
        return self._range(self.call, f"Call BB {self.stack_bb:g} BB")

    def frequency(self, hand_class: str, role: str) -> float:
        return float((self.push if role == "push" else self.call)[ALL_CLASSES.index(hand_class)])

    def ev(self, hand_class: str, role: str) -> float:
        return float((self.ev_push if role == "push" else self.ev_call)[ALL_CLASSES.index(hand_class)])

    @property
    def provenance(self) -> Provenance:
        t = preflop_table() or {"boards": 0}
        return Provenance(
            Source.SOLVER, "CFR+ sul gioco push/fold heads-up (169 classi, rimozione delle carte inclusa)",
            [f"Stack effettivo {self.stack_bb:g} BB, small blind {self.small_blind:g} BB"
             + (f", ante {self.ante:g} BB a testa" if self.ante else "") + ".",
             "Lo small blind può solo andare all-in o foldare; il big blind solo chiamare o foldare."],
            ["Equilibrio del gioco push/fold, non del No-Limit completo (niente limp o min-raise).",
             f"Equity all-in da tabella Monte Carlo ({t['boards']} board): le mani al confine possono cambiare lato.",
             "Rake non considerato."],
            samples=self.iterations, precision=f"exploitability {self.exploitability_bb * 1000:.1f} mBB per mano")


def available() -> bool:
    return preflop_table() is not None


@lru_cache(maxsize=64)
def solve(stack_bb: float, small_blind: float = 0.5, ante: float = 0.0, iterations: int = 3000) -> PushFoldSolution:
    """Solve the game for an effective stack of ``stack_bb`` big blinds (before blinds and antes)."""
    t = preflop_table()
    if t is None:
        raise RuntimeError("Tabella di equity preflop non disponibile (assets/data/preflop_equity_169.npz)")
    if stack_bb <= 1:
        raise ValueError("Lo stack deve superare 1 BB")
    pairs, eq = t["pairs"], t["equity"]
    n = len(ALL_CLASSES)
    s = stack_bb - ante                       # chips behind after the ante; blinds are part of them
    dead = 2 * ante
    # utilities in BB relative to the start of the hand
    u_fold_sb = -small_blind - ante
    u_steal = 1.0 + ante                      # wins the big blind and the opponent's ante
    u_fold_bb = -1.0 - ante
    show_sb = (2 * s + dead) * eq - s - ante          # (n, n) SB's result when called
    show_bb = (2 * s + dead) * (1 - eq) - s - ante
    mass_sb = pairs.sum(axis=1)
    reg_p = np.zeros((2, n))
    reg_c = np.zeros((2, n))
    sum_p = np.zeros(n)
    sum_c = np.zeros(n)

    def strat(reg: np.ndarray) -> np.ndarray:
        pos = np.maximum(reg, 0.0)
        tot = pos.sum(axis=0)
        return np.where(tot > 0, pos[0] / np.where(tot > 0, tot, 1.0), 0.5)

    def values(push: np.ndarray, call: np.ndarray):
        # SB: per class, EV of jamming
        ev_jam = (pairs * ((1 - call)[None, :] * u_steal + call[None, :] * show_sb)).sum(axis=1) / mass_sb
        reach = pairs * push[:, None]                         # (i, j) weight of SB jamming with i
        m = reach.sum(axis=0)
        ev_call = np.divide((reach * show_bb).sum(axis=0), m, out=np.full(n, u_fold_bb), where=m > 0)
        return ev_jam, ev_call, m

    for it in range(1, iterations + 1):
        push, call = strat(reg_p), strat(reg_c)
        ev_jam, ev_call, m = values(push, call)
        v = push * ev_jam + (1 - push) * u_fold_sb
        reg_p = np.maximum(reg_p + np.stack([ev_jam - v, u_fold_sb - v]) * mass_sb, 0.0)
        push = strat(reg_p)
        ev_jam, ev_call, m = values(push, call)
        vc = call * ev_call + (1 - call) * u_fold_bb
        reg_c = np.maximum(reg_c + np.stack([ev_call - vc, u_fold_bb - vc]) * m, 0.0)
        sum_p += it * push
        sum_c += it * strat(reg_c)
    w = iterations * (iterations + 1) / 2
    push, call = sum_p / w, sum_c / w
    ev_jam, ev_call, m = values(push, call)
    total = pairs.sum()
    gain_sb = float((mass_sb * (np.maximum(ev_jam, u_fold_sb) - (push * ev_jam + (1 - push) * u_fold_sb))).sum() / total)
    gain_bb = float((m * (np.maximum(ev_call, u_fold_bb) - (call * ev_call + (1 - call) * u_fold_bb))).sum() / total)
    return PushFoldSolution(stack_bb, push, call, ev_jam - u_fold_sb, ev_call - u_fold_bb, (gain_sb + gain_bb) / 2,
                            iterations, small_blind, ante)


def coverage(arr: np.ndarray) -> float:
    return float(sum(class_size(hc) * arr[i] for i, hc in enumerate(ALL_CLASSES)) / 1326)
