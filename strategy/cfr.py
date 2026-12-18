"""CFR+ solver for a two-player, single-street betting game over ranges.

The game: a pot is in the middle, both players have ``stack`` behind, the hero
is to act (optionally facing a bet).  Players may check, bet one of a few
sizes, fold, call or raise (limited number of raises); when the betting ends
the pot is awarded according to an equity matrix.

* On the **river** the matrix is the showdown, so the result is a Nash
  equilibrium approximation of the stated abstract game (sizes and raise cap
  are the abstraction).  Its distance from equilibrium is measured and
  reported as *exploitability*.
* On **flop / turn** the matrix is all-in equity, i.e. the model assumes no
  betting on later streets.  That is a heuristic, and is labelled as such by
  the callers.

Vector-form CFR+ with alternating updates and linear averaging.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from core.monte_carlo import EquityCancelled

EPS = 1e-9


@dataclass(frozen=True)
class GameSpec:
    pot: float                      # chips in the middle now (a faced bet included)
    stack: float                    # hero's effective remaining stack (covers the call)
    facing_bet: float = 0.0         # amount the hero must call (0 = no bet)
    hero_closes: bool = False       # True: villain already checked, a hero check ends the street
    hero_bets: tuple[float, ...] = (0.33, 0.75)       # pot fractions
    villain_bets: tuple[float, ...] = (0.33, 0.75)    # after a hero check (when hero does not close)
    raises: tuple[float, ...] = (1.0,)                # pot-fraction raises ("call, then raise x·pot")
    max_raises: int = 1
    allin_threshold: float = 2.5    # all-in is offered when it is at most this many pots

    def validate(self) -> None:
        if self.pot <= 0:
            raise ValueError("Il piatto deve essere > 0")
        if self.stack < 0 or self.facing_bet < 0:
            raise ValueError("Stack e puntata non possono essere negativi")
        if self.facing_bet > self.pot:
            raise ValueError("La puntata da chiamare non può superare il piatto")


@dataclass
class Node:
    player: int                              # 0 hero, 1 villain
    labels: list[str] = field(default_factory=list)
    kinds: list[str] = field(default_factory=list)       # fold check call bet raise allin
    amounts: list[float] = field(default_factory=list)   # chips added by the action
    fractions: list[float | None] = field(default_factory=list)
    children: list["Node | Terminal"] = field(default_factory=list)
    regret: np.ndarray | None = None
    strat_sum: np.ndarray | None = None


@dataclass
class Terminal:
    kind: str            # "fold" or "showdown"
    folder: int          # who folded (fold only)
    c: tuple[float, float]


def build_tree(spec: GameSpec) -> Node:
    spec.validate()
    pot0 = spec.pot - spec.facing_bet
    cap = spec.stack                       # max chips each player can add on this street

    def sizes(fracs: tuple[float, ...], c: tuple[float, float], p: int, is_raise: bool) -> list[tuple[str, str, float, float | None]]:
        """(label, kind, new total contribution, fraction)"""
        out: list[tuple[str, str, float, float | None]] = []
        o = 1 - p
        pot_now = pot0 + c[0] + c[1]
        seen: set[float] = set()
        for f in fracs:
            if is_raise:
                to = c[o] + f * (pot_now + (c[o] - c[p]))
                kind = "raise"
            else:
                to = c[p] + f * pot_now
                kind = "bet"
            if to >= cap - 1e-6:
                continue                    # covered by the all-in option
            if to <= c[o] + EPS:
                continue
            key = round(to, 6)
            if key in seen:
                continue
            seen.add(key)
            verb = "Raise" if is_raise else "Bet"
            out.append((f"{verb} {f:.0%} pot", kind, to, f))
        room = cap - max(c[o], c[p])
        if room > EPS:
            base = pot_now + (c[o] - c[p] if is_raise else 0.0)
            if (cap - c[o] if is_raise else cap - c[p]) <= spec.allin_threshold * base + EPS or not out:
                out.append(("All-in", "allin", cap, None))
        return out

    def make(p: int, c: tuple[float, float], raises: int, checked: bool) -> Node:
        node = Node(p)
        o = 1 - p
        to_call = c[o] - c[p]

        def add(label: str, kind: str, amount: float, frac: float | None, child) -> None:
            node.labels.append(label)
            node.kinds.append(kind)
            node.amounts.append(amount)
            node.fractions.append(frac)
            node.children.append(child)

        if to_call > EPS:
            add("Fold", "fold", 0.0, None, Terminal("fold", p, c))
            cc = list(c)
            cc[p] = c[o]
            add("Call", "call", to_call, None, Terminal("showdown", -1, (cc[0], cc[1])))
            if raises < spec.max_raises and cap - c[o] > EPS:
                for label, kind, to, frac in sizes(spec.raises, c, p, True):
                    nc = list(c)
                    nc[p] = to
                    add(label, kind, to - c[p], frac, make(o, (nc[0], nc[1]), raises + 1, True))
        else:
            if checked:
                add("Check", "check", 0.0, None, Terminal("showdown", -1, c))
            else:
                add("Check", "check", 0.0, None, make(o, c, raises, True))
            fr = spec.hero_bets if p == 0 else spec.villain_bets
            if cap - c[p] > EPS and fr:
                for label, kind, to, frac in sizes(fr, c, p, False):
                    nc = list(c)
                    nc[p] = to
                    add(label, kind, to - c[p], frac, make(o, (nc[0], nc[1]), raises, True))
        return node

    if spec.facing_bet > EPS:
        return make(0, (0.0, spec.facing_bet), 0, True)
    return make(0, (0.0, 0.0), 0, spec.hero_closes)


@dataclass
class Solution:
    spec: GameSpec
    root: Node
    iterations: int
    exploitability: float            # chips per hand (average of both best-response gains)
    exploitability_pct: float        # as % of the starting pot
    hero_ev: float                   # range EV of the hero (chips, pot share included)
    root_strategy: np.ndarray        # (A, nh) average strategy at the root
    root_ev: np.ndarray              # (A, nh) EV in chips of each root action per combo
    combo_ev: np.ndarray             # (nh,) EV of each combo under the average strategy
    reach_mass: np.ndarray           # (nh,) villain weight compatible with each hero combo
    range_frequency: np.ndarray      # (A,) frequency of each root action over the hero range
    responses: list[dict[str, float]]  # villain's aggregated reply to each root action


class StreetGame:
    """Matrices + CFR state for one street."""

    def __init__(self, spec: GameSpec, equity: np.ndarray, valid: np.ndarray, w_hero: np.ndarray,
                 w_villain: np.ndarray) -> None:
        self.spec = spec
        self.pot0 = spec.pot - spec.facing_bet
        self.root = build_tree(spec)
        v = valid.astype(np.float64)
        e = equity.astype(np.float64) * v
        self.mv = (v, v.T.copy())                        # compat, seen by each player
        self.me = (e, ((1.0 - equity.astype(np.float64)) * v).T.copy())
        self.w = (np.asarray(w_hero, dtype=np.float64), np.asarray(w_villain, dtype=np.float64))
        self.n = (len(self.w[0]), len(self.w[1]))
        self.plus = True                                  # CFR+ (False: vanilla CFR)
        self.z = float(self.w[0] @ v @ self.w[1])
        if self.z <= 0:
            raise ValueError("I due range non hanno combinazioni compatibili")
        self._init(self.root)

    def _init(self, node) -> None:
        if isinstance(node, Terminal):
            return
        a = len(node.children)
        node.regret = np.zeros((a, self.n[node.player]))
        node.strat_sum = np.zeros((a, self.n[node.player]))
        for ch in node.children:
            self._init(ch)

    # ------------------------------------------------------------ utilities
    def _terminal(self, t: Terminal, p: int, r_opp: np.ndarray) -> np.ndarray:
        mass = self.mv[p] @ r_opp
        if t.kind == "fold":
            if t.folder == p:
                return -t.c[p] * mass
            return (self.pot0 + t.c[1 - p]) * mass
        total = self.pot0 + t.c[0] + t.c[1]
        return total * (self.me[p] @ r_opp) - t.c[p] * mass

    @staticmethod
    def _current(node: Node) -> np.ndarray:
        pos = np.maximum(node.regret, 0.0)
        s = pos.sum(axis=0)
        return np.where(s > 0, pos / np.where(s > 0, s, 1.0), 1.0 / len(node.children))

    @staticmethod
    def average(node: Node) -> np.ndarray:
        s = node.strat_sum.sum(axis=0)
        return np.where(s > 0, node.strat_sum / np.where(s > 0, s, 1.0), 1.0 / len(node.children))

    # ------------------------------------------------------------ CFR+
    def _cfr(self, node, p: int, r_self: np.ndarray, r_opp: np.ndarray, t: int) -> np.ndarray:
        if isinstance(node, Terminal):
            return self._terminal(node, p, r_opp)
        strat = self._current(node)
        if node.player == p:
            vals = np.stack([self._cfr(ch, p, r_self * strat[a], r_opp, t) for a, ch in enumerate(node.children)])
            value = (strat * vals).sum(axis=0)
            if self.plus:        # CFR+: regrets floored at zero, linear averaging
                node.regret = np.maximum(node.regret + vals - value, 0.0)
                node.strat_sum += t * r_self * strat
            else:                # vanilla CFR: cumulative regrets, uniform averaging
                node.regret = node.regret + vals - value
                node.strat_sum += r_self * strat
            return value
        out = np.zeros(self.n[p])
        for a, ch in enumerate(node.children):
            out += self._cfr(ch, p, r_self, r_opp * strat[a], t)
        return out

    def _value(self, node, p: int, r_opp: np.ndarray, best: bool) -> np.ndarray:
        """Counterfactual values of ``p`` against the opponent's average strategy.

        ``best=True``: ``p`` plays a best response; otherwise its own average strategy.
        """
        if isinstance(node, Terminal):
            return self._terminal(node, p, r_opp)
        strat = self.average(node)
        if node.player == p:
            vals = np.stack([self._value(ch, p, r_opp, best) for ch in node.children])
            return vals.max(axis=0) if best else (strat * vals).sum(axis=0)
        out = np.zeros(self.n[p])
        for a, ch in enumerate(node.children):
            out += self._value(ch, p, r_opp * strat[a], best)
        return out

    def _exploitability(self) -> float:
        gain = 0.0
        for p in (0, 1):
            r_opp = self.w[1 - p]
            br = float(self.w[p] @ self._value(self.root, p, r_opp, True))
            ev = float(self.w[p] @ self._value(self.root, p, r_opp, False))
            gain += (br - ev) / self.z
        return gain / 2

    def solve(self, iterations: int = 400, target_pct: float = 0.25,
              progress: Callable[[float], None] | None = None,
              should_stop: Callable[[], bool] | None = None, check_every: int = 50,
              algorithm: str = "cfr+", seed: int = 7) -> Solution:
        if algorithm not in ("cfr+", "cfr", "mccfr"):
            raise ValueError(f"Algoritmo non disponibile: {algorithm}")
        if algorithm == "mccfr":
            return self._solve_mccfr(iterations, target_pct, progress, should_stop, seed)
        self.plus = algorithm == "cfr+"
        done = 0
        expl = float("inf")
        for t in range(1, iterations + 1):
            for p in (0, 1):
                self._cfr(self.root, p, self.w[p], self.w[1 - p], t)
            done = t
            if t % check_every == 0 or t == iterations:
                if should_stop and should_stop():
                    raise EquityCancelled()
                if progress:
                    progress(t / iterations)
                expl = self._exploitability()
                if expl / self.pot0 * 100 <= target_pct:
                    break
        return self._solution(done, expl)

    # ------------------------------------------------------------ Monte Carlo CFR (chance sampling)
    def _solve_mccfr(self, iterations: int, target_pct: float, progress, should_stop, seed: int) -> Solution:
        """Chance-sampled MCCFR: each iteration deals one hand to each player and walks the whole
        betting tree for that deal.  Unbiased but noisy: it needs far more iterations than the
        vector CFR above and is meant for trees/ranges too large for full sweeps.  The result is
        measured with the same exact exploitability computation.
        """
        rng = np.random.default_rng(seed)
        v, e = self.mv[0], self.me[0]
        first = self.w[0] * (v @ self.w[1])
        first = first / first.sum()
        cond = v * self.w[1][None, :]
        csum = np.cumsum(cond, axis=1)
        pot0 = self.pot0
        ratio = np.divide(e, v, out=np.zeros_like(e), where=v > 0)

        def walk(node, i: int, j: int, p0: float, p1: float) -> float:
            if isinstance(node, Terminal):
                if node.kind == "fold":
                    return -node.c[0] if node.folder == 0 else pot0 + node.c[1]
                return (pot0 + node.c[0] + node.c[1]) * ratio[i, j] - node.c[0]
            h = i if node.player == 0 else j
            pos = np.maximum(node.regret[:, h], 0.0)
            tot = pos.sum()
            strat = pos / tot if tot > 0 else np.full(len(pos), 1.0 / len(pos))
            utils = np.empty(len(strat))
            for a, ch in enumerate(node.children):
                if node.player == 0:
                    utils[a] = walk(ch, i, j, p0 * strat[a], p1)
                else:
                    utils[a] = walk(ch, i, j, p0, p1 * strat[a])
            u = float(strat @ utils)
            if node.player == 0:
                node.regret[:, h] += p1 * (utils - u)
                node.strat_sum[:, h] += p0 * strat
            else:
                node.regret[:, h] += p0 * (u - utils)
                node.strat_sum[:, h] += p1 * strat
            return u

        hands = rng.choice(len(first), size=iterations, p=first)
        draws = rng.random(iterations)
        expl = float("inf")
        done = 0
        check = max(500, iterations // 20)
        for t in range(iterations):
            i = int(hands[t])
            j = int(np.searchsorted(csum[i], draws[t] * csum[i, -1]))
            walk(self.root, i, min(j, self.n[1] - 1), 1.0, 1.0)
            done = t + 1
            if done % check == 0 or done == iterations:
                if should_stop and should_stop():
                    raise EquityCancelled()
                if progress:
                    progress(done / iterations)
                expl = self._exploitability()
                if expl / pot0 * 100 <= target_pct:
                    break
        return self._solution(done, expl)

    # ------------------------------------------------------------ evaluation of a fixed strategy
    def evaluate_root_strategy(self, strategy: np.ndarray) -> dict[str, float]:
        """EV of the hero range when it plays ``strategy`` (A × combos) at the root.

        Deeper hero decisions stay on the solved strategy.  Returns the EV against
        the solved opponent (``ev``) and against an opponent that best-responds to
        the new strategy (``ev_worst``): the gap is how exploitable the change is.
        """
        root = self.root
        strategy = np.asarray(strategy, dtype=np.float64)
        if strategy.shape != root.strat_sum.shape:
            raise ValueError("La strategia deve avere una riga per azione e una colonna per combo")
        keep = root.strat_sum
        try:
            root.strat_sum = strategy + 1e-12
            ev = float(self.w[0] @ self._value(root, 0, self.w[1], False)) / self.z
            br = float(self.w[1] @ self._value(root, 1, self.w[0], True)) / self.z
        finally:
            root.strat_sum = keep
        return {"ev": ev, "ev_worst": self.pot0 - br}

    def _solution(self, iterations: int, expl: float) -> Solution:
        root = self.root
        strat = self.average(root)
        mass = self.mv[0] @ self.w[1]
        safe = np.where(mass > 0, mass, 1.0)
        vals = np.stack([self._value(ch, 0, self.w[1], False) for ch in root.children])
        root_ev = vals / safe
        combo_ev = (strat * vals).sum(axis=0) / safe
        wt = self.w[0] * mass
        freq = (strat * wt).sum(axis=1) / wt.sum()
        hero_ev = float(self.w[0] @ (strat * vals).sum(axis=0)) / self.z
        responses: list[dict[str, float]] = []
        for a, ch in enumerate(root.children):
            if isinstance(ch, Terminal) or ch.player != 1:
                responses.append({})
                continue
            vs = self.average(ch)
            # villain combos weighted by how often the hero reaches this node with compatible hands
            reach = self.w[1] * (self.mv[1] @ (self.w[0] * strat[a]))
            tot = reach.sum()
            agg: dict[str, float] = {}
            for b, kind in enumerate(ch.kinds):
                key = "raise" if kind in ("raise", "allin") and "fold" in ch.kinds else kind
                if key in ("bet", "allin"):
                    key = "bet"
                agg[key] = agg.get(key, 0.0) + (float((vs[b] * reach).sum() / tot) if tot > 0 else 0.0)
            responses.append(agg)
        return Solution(self.spec, root, iterations, expl, expl / self.pot0 * 100, hero_ev, strat, root_ev,
                        combo_ev, mass, freq, responses)
