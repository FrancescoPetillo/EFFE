"""Reading a hand state: who did what preflop and which chart range that implies.

Ranges are **assigned from EFFE's indicative charts** according to each
player's preflop line (open, call, 3-bet, squeeze, 4-bet...).  They are never
narrowed by postflop actions: every consumer states this limit.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from core import range_presets as charts
from core.preflop import top_range
from core.ranges import Range, RangeError
from table.actions import ActionType, Street
from table.engine import HandEngine
from table.positions import is_in_position

LIMP_SHARE = 0.60     # declared assumption for lines without a chart (limp, blind check)


@dataclass
class SeatRange:
    seat: int
    position: str
    range: Range | None            # None = any two cards
    line: str                      # "open", "call vs open", "3-bet", ...
    assumed: bool = False          # True when no chart exists and a declared assumption is used

    @property
    def label(self) -> str:
        if self.range is None:
            return f"{self.position}: qualsiasi mano ({self.line})"
        return f"{self.position}: {self.line} · {self.range.coverage():.0%} delle mani"


@dataclass
class PreflopLine:
    level: int = 0                           # raises so far
    opener: int | None = None                # seat of the first raiser
    last_raiser: int | None = None
    callers_of_open: list[int] = field(default_factory=list)
    limpers: list[int] = field(default_factory=list)
    raise_level: dict[int, int] = field(default_factory=dict)    # seat -> highest raise level made
    called_level: dict[int, int] = field(default_factory=dict)   # seat -> highest level called
    squeezer: int | None = None

    @property
    def pot_type(self) -> str:
        return {0: "piatto limpato", 1: "piatto rilanciato (single raised)", 2: "piatto 3-bettato",
                3: "piatto 4-bettato"}.get(self.level, f"piatto {self.level + 1}-bettato")


def preflop_line(engine: HandEngine, upto: int | None = None) -> PreflopLine:
    """Summarise the preflop betting (optionally only the first ``upto`` actions)."""
    line = PreflopLine()
    actions = engine.actions if upto is None else engine.actions[:upto]
    for a in actions:
        if a.street != Street.PREFLOP or a.type.is_post:
            continue
        if a.type.is_aggressive:
            line.level += 1
            if line.level == 1:
                line.opener = a.seat
            elif line.level == 2 and line.callers_of_open:
                line.squeezer = a.seat
            line.last_raiser = a.seat
            line.raise_level[a.seat] = line.level
        elif a.type == ActionType.CALL:
            line.called_level[a.seat] = line.level
            if line.level == 0:
                line.limpers.append(a.seat)
            elif line.level == 1:
                line.callers_of_open.append(a.seat)
    return line


def _nonempty(r: Range) -> Range | None:
    return r if len(r) else None


def seat_range(engine: HandEngine, seat: int, line: PreflopLine | None = None) -> SeatRange:
    """Chart range implied by ``seat``'s preflop line."""
    line = line or preflop_line(engine)
    cfg = engine.config
    n = cfg.n_players
    pos = engine.players[seat].position
    rl = line.raise_level.get(seat, 0)
    cl = line.called_level.get(seat)
    opener_pos = engine.players[line.opener].position if line.opener is not None else None
    ip = True
    if line.last_raiser is not None and line.last_raiser != seat:
        ip = is_in_position(n, cfg.dealer_seat, seat, line.last_raiser)
    try:
        if cl is not None and cl >= rl:              # the last voluntary action was a call
            if cl == 0:
                return SeatRange(seat, pos, top_range(LIMP_SHARE, "limp"), "limp (assunto top 60%)", True)
            if cl == 1:
                r = _nonempty(charts.call_range(pos, opener_pos, n))
                if r is None:
                    return SeatRange(seat, pos, top_range(0.25, "call"), "call vs open (assunto top 25%)", True)
                return SeatRange(seat, pos, r, f"call vs open {opener_pos}")
            if cl == 2:
                return SeatRange(seat, pos, charts.call_3bet_range(ip), "call vs 3-bet")
            return SeatRange(seat, pos, charts.call_4bet_range(), "call vs 4-bet")
        if rl == 1:
            r = _nonempty(charts.open_range(pos, n))
            if r is None or line.limpers:
                r = charts.open_range("CO" if n >= 4 else "BTN", n) if r is None else r
                return SeatRange(seat, pos, r, "raise (chart di open, approssimato)", True)
            return SeatRange(seat, pos, r, "open raise")
        if rl == 2:
            if line.squeezer == seat:
                return SeatRange(seat, pos, charts.squeeze_range(pos), "squeeze")
            return SeatRange(seat, pos, charts.three_bet_range(pos, opener_pos, n), f"3-bet vs {opener_pos}")
        if rl == 3:
            return SeatRange(seat, pos, charts.four_bet_range(ip), "4-bet")
        if rl >= 4:
            return SeatRange(seat, pos, charts.five_bet_range(), "5-bet")
    except (RangeError, KeyError):
        pass
    if pos == "BB" and line.level == 0:
        return SeatRange(seat, pos, None, "big blind senza rilanci")
    return SeatRange(seat, pos, None, "linea senza chart")


def live_ranges(engine: HandEngine) -> dict[int, SeatRange]:
    """Chart ranges of every player still in the hand."""
    line = preflop_line(engine)
    return {p.seat: seat_range(engine, p.seat, line) for p in engine.alive}


@dataclass
class Spot:
    """A decision point, described with numbers taken from the engine."""

    seat: int
    position: str
    street: Street
    pot: float
    to_call: float
    pot_odds: float | None
    effective_stack: float
    spr: float | None
    n_alive: int
    in_position: bool | None        # heads-up only
    line: PreflopLine
    big_blind: float
    description: str
    key: str                        # stable grouping key for statistics

    def bb(self, chips: float) -> float:
        return chips / self.big_blind


def describe_spot(engine: HandEngine, seat: int | None = None) -> Spot:
    seat = engine.to_act if seat is None else seat
    if seat is None:
        raise ValueError("Nessun giocatore deve agire")
    p = engine.players[seat]
    line = preflop_line(engine)
    alive = engine.alive
    others = [o for o in alive if o.seat != seat]
    ip = None
    if len(others) == 1:
        ip = is_in_position(engine.config.n_players, engine.config.dealer_seat, seat, others[0].seat)
    to_call = engine.to_call(seat)
    street = engine.street
    if street == Street.PREFLOP:
        what = {0: "primo a parlare" if not line.limpers else "dopo limp", 1: "contro open raise",
                2: "contro 3-bet", 3: "contro 4-bet"}.get(line.level, "contro 5-bet")
        if line.level == 1 and line.callers_of_open:
            what = "contro open + call (spot da squeeze)"
        key = f"preflop:{('unopened', 'vs_open', 'vs_3bet', 'vs_4bet')[min(line.level, 3)]}"
    else:
        role = "aggressore preflop" if engine.preflop_aggressor == seat else "difensore"
        face = "contro puntata" if to_call > 1e-9 else "nessuna puntata"
        if to_call > 1e-9 and engine.level >= 2:
            face = "contro rilancio"
        what = f"{line.pot_type}, {role}, {face}"
        key = f"{street.label.lower()}:{'facing_bet' if to_call > 1e-9 else 'first_in'}:" \
              f"{'pfr' if engine.preflop_aggressor == seat else 'caller'}"
    posn = "" if ip is None else (" in posizione" if ip else " fuori posizione")
    desc = f"{street.label} · {p.position}{posn} · {what} · {len(alive)} giocatori"
    return Spot(seat, p.position, street, engine.pot, to_call, engine.pot_odds() if engine.to_act == seat else None,
                engine.effective_stack(seat), engine.spr(seat), len(alive), ip, line,
                engine.config.big_blind, desc, key)
