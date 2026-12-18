"""Full analysis of a study scenario at its current decision point."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from core.cards import CardError, card_pretty
from core.equity import calculate_equity
from core.monte_carlo import EquityResult
from strategy import theory
from strategy.hand_strength import HandStrength, analyze_strength
from table.actions import Street

from .context import SeatRange, Spot, describe_spot, live_ranges
from .reference import Reference, build_reference
from .scenario import StudyScenario

NUT_THRESHOLD = 0.80     # a combo counts as "nutted" when its equity against the other range is >= 80%


@dataclass
class RangeEdge:
    """Range-vs-range numbers (heads-up, postflop), from the equity matrix."""

    hero_equity: float
    villain_equity: float
    hero_nutted: float          # weighted share of hero's range with equity >= NUT_THRESHOLD
    villain_nutted: float
    hero_shape: str
    villain_shape: str

    @property
    def range_advantage(self) -> float:
        return self.hero_equity - self.villain_equity

    @property
    def nut_advantage(self) -> float:
        return self.hero_nutted - self.villain_nutted


@dataclass
class StudyAnalysis:
    street: Street
    hero_seat: int
    hero_position: str
    to_act: bool                          # the hero is the player to act
    spot: Spot | None
    strength: HandStrength | None
    equity: EquityResult | None
    reference: Reference | None
    edge: RangeEdge | None
    ranges: dict[int, SeatRange]
    pot: float
    to_call: float
    pot_odds: float | None
    ev_call: float | None
    spr: float | None
    effective_stack: float
    big_blind: float
    reasons: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        ref = self.reference
        return {
            "street": int(self.street), "hero_position": self.hero_position, "pot": self.pot,
            "to_call": self.to_call, "pot_odds": self.pot_odds, "ev_call": self.ev_call, "spr": self.spr,
            "effective_stack": self.effective_stack,
            "equity": self.equity.hero.equity if self.equity else None,
            "equity_method": self.equity.method_label() if self.equity else None,
            "hand": self.strength.title if self.strength else None,
            "outs": self.strength.outs if self.strength else None,
            "reference_kind": ref.kind if ref else None,
            "options": [o.to_dict() for o in ref.options] if ref else [],
            "range_advantage": self.edge.range_advantage if self.edge else None,
            "nut_advantage": self.edge.nut_advantage if self.edge else None,
            "reasons": self.reasons, "missing": self.missing,
        }


def range_edge(result) -> RangeEdge | None:
    """Range and nut advantage from a solved spot's equity matrix."""
    if result is None or result.matrix is None or result.weights is None:
        return None
    em = result.matrix
    hw, vw = result.weights
    v = em.valid.astype(np.float64)
    e = em.equity.astype(np.float64) * v
    mass_h = v @ vw
    mass_v = v.T @ hw
    eq_h = np.divide(e @ vw, mass_h, out=np.zeros_like(mass_h), where=mass_h > 0)
    eq_v = np.divide(((1.0 - em.equity.astype(np.float64)) * v).T @ hw, mass_v, out=np.zeros_like(mass_v),
                     where=mass_v > 0)
    wh, wv = hw * mass_h, vw * mass_v
    if wh.sum() <= 0 or wv.sum() <= 0:
        return None
    he = float((eq_h * wh).sum() / wh.sum())
    return RangeEdge(he, 1.0 - he, float(wh[eq_h >= NUT_THRESHOLD].sum() / wh.sum()),
                     float(wv[eq_v >= NUT_THRESHOLD].sum() / wv.sum()),
                     theory.range_shape(eq_h, wh).label, theory.range_shape(eq_v, wv).label)


def analyze_scenario(scn: StudyScenario, iterations: int = 300, equity_iterations: int = 30_000,
                     progress: Callable[[float], None] | None = None,
                     should_stop: Callable[[], bool] | None = None) -> StudyAnalysis:
    scn.validate()
    eng = scn.engine()
    cfg = scn.config
    hero = cfg.hero_seat
    hp = eng.players[hero]
    street = Street(min(int(eng.street), int(Street.RIVER)))
    board = eng.board[: street.board_cards] if len(eng.board) >= street.board_cards else []
    missing: list[str] = []
    if hp.hole is None:
        missing.append("Carte dell'hero")
    if street != Street.PREFLOP and not board:
        missing.append(f"Carte del board per il {street.label.lower()}")
    declared = scn.declared_ranges()
    ranges = live_ranges(eng)
    for s, r in declared.items():
        if s in ranges:
            ranges[s] = SeatRange(s, eng.players[s].position, r, "range dichiarato")
    to_act = eng.to_act == hero and not eng.complete
    spot = describe_spot(eng, hero) if to_act else None
    strength = equity = reference = edge = None
    reasons: list[str] = []

    def sub(lo: float, hi: float):
        return (lambda f: progress(lo + (hi - lo) * f)) if progress else None

    if hp.hole is not None and not hp.folded and not missing:
        try:
            strength = analyze_strength(hp.hole, board)
        except CardError as exc:
            missing.append(str(exc))
        opp = [r.range for s, r in ranges.items() if s != hero]
        if opp:
            equity = calculate_equity(tuple(hp.hole), opp, board, method="auto", iterations=equity_iterations,
                                      seed=11, progress=sub(0.0, 0.35), should_stop=should_stop)
        if to_act:
            reference = build_reference(eng, hero, overrides=declared, iterations=iterations,
                                        progress=sub(0.35, 1.0), should_stop=should_stop)
            edge = range_edge(reference.result)
    pot = eng.pot
    to_call = eng.to_call(hero) if to_act else 0.0
    pot_odds = to_call / (pot + to_call) if to_call > 1e-9 else None
    ev_call = None
    if equity is not None and pot_odds is not None:
        ev_call = equity.hero.equity * (pot + to_call) - to_call
    bb = cfg.big_blind
    # ---- mathematical reasons, each tied to a number above
    if equity is not None:
        who = ", ".join(r.label for s, r in ranges.items() if s != hero)
        reasons.append(f"Equity {equity.hero.equity:.1%} ({equity.method_label()}) contro: {who}.")
    if pot_odds is not None and equity is not None:
        verdict = "il call è +EV" if ev_call >= 0 else "il call è −EV"
        reasons.append(f"Pot odds: chiami {to_call / bb:.2f} BB per vincerne {(pot + to_call) / bb:.2f}: servono "
                       f"{pot_odds:.1%} di equity, ne hai {equity.hero.equity:.1%} → EV(call) "
                       f"{ev_call / bb:+.2f} BB ({verdict}, senza puntate future).")
    if to_act and to_call > 1e-9 and street != Street.PREFLOP:
        base = pot - to_call
        if base > 1e-9:
            t = theory.bet_theory(base, to_call)
            reasons.append(f"Puntata del {t.pct_pot:.0%} del piatto: MDF {t.mdf:.0%}, un bluff deve funzionare "
                           f"{t.alpha:.0%} delle volte, un range polarizzato bilanciato ha {t.bluff_share:.0%} di bluff.")
    spr = eng.spr(hero) if not eng.complete else None
    if spr is not None and street != Street.PREFLOP:
        if spr <= 1:
            txt = "stack praticamente impegnato: le mani forti vanno all-in senza piani complessi"
        elif spr <= 4:
            txt = "SPR basso: top pair e overpair sono mani da stack"
        elif spr <= 10:
            txt = "SPR medio: servono due pair o meglio per giocare tutto lo stack"
        else:
            txt = "SPR alto: contano nuts e progetti forti, le coppie singole perdono valore"
        reasons.append(f"SPR {spr:.1f}: {txt} (regola empirica).")
    if strength is not None and strength.texture is not None:
        t = strength.texture
        reasons.append(f"Board {t.wetness_label.lower()} ({t.suit_pattern}, {t.pairing}); mano: {strength.title}"
                       + (f", {strength.outs} outs" if strength.outs else "") + ".")
        for b in strength.blockers:
            reasons.append(f"Blocker: {b}.")
    if edge is not None:
        lead = "tuo" if edge.range_advantage >= 0 else "dell'avversario"
        reasons.append(f"Range advantage {lead}: equity di range {edge.hero_equity:.1%} vs {edge.villain_equity:.1%}.")
        nlead = "tuo" if edge.nut_advantage >= 0 else "dell'avversario"
        reasons.append(f"Nut advantage {nlead}: mani con equity ≥ {NUT_THRESHOLD:.0%} nel {edge.hero_nutted:.1%} "
                       f"del tuo range contro il {edge.villain_nutted:.1%} del suo.")
    if reference is not None:
        best = reference.best()
        if best is not None and reference.kind != "none":
            f = f" con frequenza {best.frequency:.0%}" if best.frequency is not None else ""
            reasons.append(f"Riferimento ({reference.kind_label}): azione principale {best.label}{f}.")
        reasons += reference.notes
    return StudyAnalysis(street, hero, hp.position, to_act, spot, strength, equity, reference, edge, ranges, pot,
                         to_call, pot_odds, ev_call, spr, eng.effective_stack(hero), bb, reasons, missing)


def describe_cards(cards) -> str:
    return " ".join(card_pretty(c) for c in cards)
