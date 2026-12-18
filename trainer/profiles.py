"""Virtual opponents.

Each profile is a small set of numbers; :func:`decide` turns them into an
action with the rules written below, so the behaviour of an opponent can be
read, checked and tested.  Randomness only comes from the seeded generator
passed by the caller (mixed frequencies), never from an unstated source.

Preflop (``pct`` = strength percentile of the hand, 0 = AA):

* first in: raise when ``pct ≤ open × position factor``; otherwise limp when
  ``pct ≤ open × factor + limp``; otherwise fold;
* facing a raise: 3-bet when ``pct ≤ three_bet``; call when ``pct ≤ call_open``
  (× 1.5 in the big blind); otherwise fold;
* facing a 3-bet or more: re-raise when ``pct ≤ four_bet`` (all-in from the
  5-bet on), call when ``pct ≤ call_3bet``, otherwise fold.

Postflop (``eq`` = Monte Carlo equity against random hands for the opponents
still in, seeded):

* no bet to face: bet ``bet_size`` × pot when ``eq ≥ value_equity``; with
  ``eq < 0.40`` bluff with probability ``bluff``; otherwise check;
* facing a bet: raise when ``eq ≥ raise_equity``; call when
  ``eq ≥ pot odds × continue_factor + 0.15`` (the 0.15 accounts for a betting
  range being stronger than a random hand); otherwise fold.

The **Reference** profile ("GTO-inspired") does not use these numbers: it
samples its action from EFFE's reference strategy for the spot (charts
preflop, CFR+ model/solver postflop) and falls back to the TAG rules where no
reference with frequencies exists.  It is inspired by equilibrium play; it is
not a solver-perfect opponent.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from core import range_presets as charts
from core.equity import calculate_equity
from core.preflop import hand_percentile
from core.ranges import RangeError
from study.context import preflop_line
from table.actions import ActionType, Street
from table.engine import HandEngine

EPS = 1e-9
RANGE_STRENGTH_SHIFT = 0.15
POSITION_FACTOR = {0: 1.0, 1: 0.68, 2: 0.50, 3: 0.40, 4: 0.33, 5: 0.30, 6: 0.28, -1: 0.85}


@dataclass(frozen=True)
class OpponentProfile:
    key: str
    name: str
    description: str
    open: float = 0.45            # share of hands opened first-in on the button
    limp: float = 0.0             # extra share limped instead of folded
    call_open: float = 0.12       # share called against an open
    three_bet: float = 0.06
    call_3bet: float = 0.06
    four_bet: float = 0.025
    value_equity: float = 0.65
    bluff: float = 0.15
    continue_factor: float = 1.0
    raise_equity: float = 0.85
    bet_size: float = 0.66
    uses_reference: bool = False
    uniform_random: bool = False

    def parameters(self) -> list[tuple[str, str]]:
        """Human readable parameter table (shown in the Trainer)."""
        if self.uses_reference:
            return [("Preflop", "frequenze dei range indicativi EFFE"),
                    ("Postflop", "campiona dalla strategia di riferimento (modello CFR+ / solver river)"),
                    ("Senza riferimento", "regole del profilo TAG")]
        if self.uniform_random:
            return [("Scelta", "uniforme tra fold (se c'è da chiamare), check/call e bet/raise"),
                    ("Dimensione", "uniforme tra 33%, 75% e 100% del piatto")]
        return [
            ("Open dal bottone", f"{self.open:.0%} (ridotto dalle posizioni iniziali)"),
            ("Limp", f"{self.limp:.0%}"), ("Call vs open", f"{self.call_open:.0%}"),
            ("3-bet", f"{self.three_bet:.1%}"), ("Call vs 3-bet", f"{self.call_3bet:.1%}"),
            ("4-bet", f"{self.four_bet:.1%}"),
            ("Bet per valore", f"equity ≥ {self.value_equity:.0%}"), ("Frequenza di bluff", f"{self.bluff:.0%}"),
            ("Call", f"equity ≥ pot odds × {self.continue_factor:g} + {RANGE_STRENGTH_SHIFT:.0%}"),
            ("Raise postflop", f"equity ≥ {self.raise_equity:.0%}"),
            ("Dimensione", f"{self.bet_size:.0%} del piatto"),
        ]


PROFILES: dict[str, OpponentProfile] = {p.key: p for p in (
    OpponentProfile("reference", "GTO-inspired", "Segue la strategia di riferimento di EFFE (range indicativi, "
                    "modello CFR+). Ispirato all'equilibrio, non un solver perfetto.", uses_reference=True),
    OpponentProfile("tight", "Tight", "Gioca poche mani e continua solo con mani forti.",
                    open=0.24, call_open=0.06, three_bet=0.03, call_3bet=0.03, four_bet=0.015,
                    value_equity=0.72, bluff=0.05, continue_factor=1.35, raise_equity=0.90, bet_size=0.6),
    OpponentProfile("loose", "Loose", "Gioca molte mani e chiama spesso.",
                    open=0.62, limp=0.12, call_open=0.32, three_bet=0.05, call_3bet=0.12, four_bet=0.02,
                    value_equity=0.62, bluff=0.15, continue_factor=0.75, raise_equity=0.88, bet_size=0.6),
    OpponentProfile("passive", "Passive", "Chiama e fa check, punta solo con mani molto forti.",
                    open=0.22, limp=0.28, call_open=0.26, three_bet=0.015, call_3bet=0.08, four_bet=0.01,
                    value_equity=0.80, bluff=0.02, continue_factor=0.85, raise_equity=0.95, bet_size=0.5),
    OpponentProfile("aggressive", "Aggressive", "Punta e rilancia spesso, con molti bluff.",
                    open=0.55, call_open=0.10, three_bet=0.12, call_3bet=0.07, four_bet=0.045,
                    value_equity=0.58, bluff=0.45, continue_factor=0.95, raise_equity=0.75, bet_size=0.8),
    OpponentProfile("tag", "TAG", "Tight-aggressive: selettivo preflop, aggressivo quando entra.",
                    open=0.42, call_open=0.10, three_bet=0.07, call_3bet=0.055, four_bet=0.025,
                    value_equity=0.64, bluff=0.22, continue_factor=1.05, raise_equity=0.82, bet_size=0.66),
    OpponentProfile("lag", "LAG", "Loose-aggressive: molte mani giocate con pressione continua.",
                    open=0.58, call_open=0.16, three_bet=0.11, call_3bet=0.09, four_bet=0.04,
                    value_equity=0.60, bluff=0.35, continue_factor=0.90, raise_equity=0.78, bet_size=0.75),
    OpponentProfile("random", "Random strategy", "Sceglie a caso tra le azioni legali: utile come controllo, "
                    "non è una strategia sensata.", uniform_random=True),
)}


def _clip_raise(engine: HandEngine, to: float) -> tuple[ActionType, float | None]:
    lg = engine.legal()
    if not (lg.can_raise or lg.can_bet):
        return (ActionType.CALL if lg.can_call else ActionType.CHECK), None
    to = max(lg.min_to, min(lg.max_to, to))
    stack_total = lg.max_to
    if to >= 0.4 * stack_total:               # committing 40% of the stack: just move all-in
        to = lg.max_to
    return (ActionType.BET if lg.can_bet else ActionType.RAISE), to


def _passive(engine: HandEngine) -> tuple[ActionType, float | None]:
    lg = engine.legal()
    return (ActionType.CHECK if lg.can_check else ActionType.CALL), None


def _fold_or_check(engine: HandEngine) -> tuple[ActionType, float | None]:
    lg = engine.legal()
    return (ActionType.CHECK if lg.can_check else ActionType.FOLD), None


def position_factor(engine: HandEngine, seat: int) -> float:
    try:
        d = charts.button_distance(engine.players[seat].position, engine.config.n_players)
    except RangeError:
        d = 0
    if d is None:
        return 1.0
    return POSITION_FACTOR.get(min(d, 6), 0.28)


def _preflop(profile: OpponentProfile, engine: HandEngine, seat: int) -> tuple[ActionType, float | None]:
    p = engine.players[seat]
    pct = hand_percentile(*p.hole)
    line = preflop_line(engine)
    bb = engine.config.big_blind
    lg = engine.legal()
    if line.level == 0:
        open_share = profile.open * position_factor(engine, seat)
        if pct <= open_share:
            return _clip_raise(engine, (3.0 if p.position == "SB" else 2.5) * bb + len(line.limpers) * bb)
        if lg.can_check:
            return ActionType.CHECK, None
        if pct <= open_share + profile.limp:
            return ActionType.CALL, None
        return ActionType.FOLD, None
    if line.level == 1:
        if pct <= profile.three_bet:
            mult = 4.0 if p.position in ("SB", "BB") else 3.0
            return _clip_raise(engine, engine.current_bet * mult + len(line.callers_of_open) * engine.current_bet)
        if pct <= profile.call_open * (1.5 if p.position == "BB" else 1.0):
            return ActionType.CALL, None
        return ActionType.FOLD, None
    if pct <= profile.four_bet:
        return _clip_raise(engine, lg.max_to if line.level >= 3 else engine.current_bet * 2.3)
    if pct <= profile.call_3bet:
        return ActionType.CALL, None
    return ActionType.FOLD, None


def bot_equity(engine: HandEngine, seat: int, rng: random.Random, iterations: int = 1500) -> float:
    """Equity of the bot's hand against random hands of the opponents still in (seeded Monte Carlo)."""
    p = engine.players[seat]
    n_opp = max(1, len(engine.alive) - 1)
    res = calculate_equity(tuple(p.hole), [None] * n_opp, engine.board_for(), method="monte_carlo",
                           iterations=iterations, seed=rng.randrange(1 << 30))
    return res.hero.equity


def _postflop(profile: OpponentProfile, engine: HandEngine, seat: int, rng: random.Random
              ) -> tuple[ActionType, float | None]:
    lg = engine.legal()
    eq = bot_equity(engine, seat, rng)
    if lg.to_call <= EPS:
        if eq >= profile.value_equity or (eq < 0.40 and rng.random() < profile.bluff):
            return _clip_raise(engine, engine.size_for_fraction(profile.bet_size))
        return ActionType.CHECK, None
    if eq >= profile.raise_equity and lg.can_raise:
        return _clip_raise(engine, engine.size_for_fraction(1.0))
    need = lg.call_amount / (engine.pot + lg.call_amount)
    if eq >= need * profile.continue_factor + RANGE_STRENGTH_SHIFT:
        return ActionType.CALL, None
    return ActionType.FOLD, None


def _uniform(engine: HandEngine, rng: random.Random) -> tuple[ActionType, float | None]:
    lg = engine.legal()
    choices = ["passive"]
    if lg.to_call > EPS:
        choices.append("fold")
    if lg.can_bet or lg.can_raise:
        choices.append("aggressive")
    pick = rng.choice(choices)
    if pick == "fold":
        return ActionType.FOLD, None
    if pick == "passive":
        return _passive(engine)
    return _clip_raise(engine, engine.size_for_fraction(rng.choice((0.33, 0.75, 1.0))))


def _from_reference(engine: HandEngine, seat: int, rng: random.Random) -> tuple[ActionType, float | None] | None:
    from study.reference import build_reference

    try:
        ref = build_reference(engine, seat, iterations=120, matrix_budget=25_000_000)
    except Exception:  # no reference for this spot: the caller falls back to the TAG rules
        return None
    opts = [o for o in ref.options if o.frequency is not None and o.frequency > 0]
    if ref.kind == "none" or not opts or (not ref.reliable and ref.kind == "equity"):
        return None
    r = rng.random() * sum(o.frequency for o in opts)
    pick = opts[-1]
    for o in opts:
        r -= o.frequency
        if r <= 0:
            pick = o
            break
    lg = engine.legal()
    if pick.key == "fold":
        return _fold_or_check(engine)
    if pick.key in ("check", "call"):
        return _passive(engine)
    to = lg.max_to if pick.key == "allin" or pick.to_amount is None else pick.to_amount
    if not (lg.can_bet or lg.can_raise):
        return _passive(engine)
    return (ActionType.BET if lg.can_bet else ActionType.RAISE), max(lg.min_to, min(lg.max_to, to))


def decide(profile: OpponentProfile, engine: HandEngine, seat: int, rng: random.Random
           ) -> tuple[ActionType, float | None]:
    """Action of ``seat`` (which must be the player to act and have hole cards)."""
    if engine.to_act != seat:
        raise ValueError("Il giocatore indicato non deve agire")
    if engine.players[seat].hole is None:
        raise ValueError("Il profilo ha bisogno delle carte del giocatore")
    if profile.uniform_random:
        return _uniform(engine, rng)
    if profile.uses_reference:
        act = _from_reference(engine, seat, rng)
        if act is not None:
            return act
        profile = PROFILES["tag"]
    if engine.street == Street.PREFLOP:
        return _preflop(profile, engine, seat)
    return _postflop(profile, engine, seat, rng)
