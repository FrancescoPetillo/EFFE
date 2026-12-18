"""Concrete action choices offered to the user at a decision point."""

from __future__ import annotations

from dataclasses import dataclass

from table.actions import Street
from table.engine import HandEngine

from .context import preflop_line

EPS = 1e-9


@dataclass(frozen=True)
class Choice:
    label: str
    kind: str                    # fold check call bet raise allin
    to_amount: float | None = None


def _fmt(x: float, bb: float) -> str:
    return f"{x / bb:.2f}".rstrip("0").rstrip(".") + " BB"


def action_choices(engine: HandEngine, push_fold_only: bool = False) -> list[Choice]:
    """Fold / check / call plus a few standard sizes and all-in, all legal for the player to act."""
    lg = engine.legal()
    if lg is None:
        return []
    bb = engine.config.big_blind
    out: list[Choice] = []
    if lg.can_check:
        out.append(Choice("Check", "check"))
    else:
        out.append(Choice("Fold", "fold"))
        if not push_fold_only or lg.call_amount >= engine.players[lg.seat].stack - EPS:
            out.append(Choice(f"Call {_fmt(lg.call_amount, bb)}", "call"))
    if not (lg.can_bet or lg.can_raise):
        return out
    if push_fold_only:
        out.append(Choice(f"All-in {_fmt(lg.max_to, bb)}", "allin", lg.max_to))
        return out
    sizes: list[tuple[str, float]] = []
    if engine.street == Street.PREFLOP:
        line = preflop_line(engine)
        if line.level == 0:
            for mult in (2.0, 2.5, 3.0):
                sizes.append((f"Raise {mult:g} BB", mult * bb + len(line.limpers) * bb))
        else:
            for mult in (2.2, 3.0, 4.0):
                sizes.append((f"Raise {mult:g}×", engine.current_bet * mult))
    else:
        verb = "Bet" if lg.can_bet else "Raise"
        for frac in (0.33, 0.5, 0.75, 1.0):
            sizes.append((f"{verb} {frac:.0%}", engine.size_for_fraction(frac)))
    seen: set[float] = set()
    for label, to in sizes:
        to = max(lg.min_to, min(lg.max_to, to))
        key = round(to, 4)
        if key in seen or to >= lg.max_to - EPS:
            continue
        seen.add(key)
        out.append(Choice(f"{label} ({_fmt(to, bb)})", "raise" if lg.can_raise else "bet", to))
    out.append(Choice(f"All-in {_fmt(lg.max_to, bb)}", "allin", lg.max_to))
    return out
