"""Reference strategy for one decision and grading of the action taken.

One entry point for Study, Trainer, Drills, Hand Review, Reports and Coaching,
so that the same spot is always judged the same way.  The reference is, in
order of availability:

==========  ==============================================================
``equity``  facing an all-in (or multiway call/fold): equity against the
            assigned ranges and pot odds.  EV exact for those ranges.
``chart``   preflop: EFFE's indicative ranges → action frequencies, no EV.
``solver``  river, heads-up: CFR+ equilibrium of a small abstract betting
            tree over the assigned ranges (approximate equilibrium).
``model``   flop / turn, heads-up: same solver on a one-street model.  A
            heuristic, never called GTO.
``none``    nothing reliable: the decision is recorded but not graded.
==========  ==============================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from core import range_presets as charts
from core.cards import CardError
from core.equity import calculate_equity
from core.ranges import Range, hand_to_class
from strategy import theory
from strategy.matrix import expand
from strategy.solver_api import SolverRequest, SolverResult, get_backend
from strategy.sources import Provenance, Source
from table.actions import ActionType, Street
from table.engine import HandEngine
from table.record import HandRecord

from .context import SeatRange, Spot, describe_spot, live_ranges

EPS = 1e-9
GRADES = ("correct", "acceptable", "mistake", "blunder", "ungraded")
GRADE_LABELS = {"correct": "Corretta", "acceptable": "Accettabile", "mistake": "Errore",
                "blunder": "Errore grave", "ungraded": "Non valutabile"}
KIND_LABELS = {"equity": "Simulazione di equity", "chart": "Strategia euristica (range indicativi)",
               "model": "Strategia euristica (modello a una street)",
               "solver": "Equilibrio approssimato (albero astratto)", "none": "Riferimento non disponibile"}
ACTION_IT = {"fold": "Fold", "check": "Check", "call": "Call", "bet": "Bet", "raise": "Raise", "allin": "All-in"}
ERROR_LABELS = {
    "overfold": "Fold di mani che dovevano continuare", "overcall": "Call troppo larghi",
    "passive": "Call invece di rilanciare", "missed_bet": "Check invece di puntare",
    "overaggressive": "Puntate / rilanci non giustificati", "spew": "Aggressione con mani da fold",
    "sizing": "Dimensione della puntata", "missed_fold": "Check o call impossibili", "": "",
}
# EV-loss thresholds as a share of the pot at the decision
T_CORRECT, T_ACCEPTABLE, T_MISTAKE = 0.015, 0.05, 0.15


@dataclass
class Option:
    key: str                    # fold check call bet raise allin
    label: str
    to_amount: float | None = None      # street total for bet / raise / all-in
    frequency: float | None = None
    ev: float | None = None             # chips, folding now = 0

    def to_dict(self) -> dict:
        return {"key": self.key, "label": self.label, "to_amount": self.to_amount,
                "frequency": self.frequency, "ev": self.ev}


@dataclass
class Reference:
    spot: Spot
    hand: tuple[int, int]
    hand_class: str
    kind: str
    options: list[Option]
    provenance: Provenance
    reliable: bool = True
    notes: list[str] = field(default_factory=list)
    equity: float | None = None
    ranges: dict[int, SeatRange] = field(default_factory=dict)
    result: SolverResult | None = None
    soft: bool = False          # ranges known to be too wide: never grade as a blunder

    @property
    def kind_label(self) -> str:
        return KIND_LABELS[self.kind]

    @property
    def has_ev(self) -> bool:
        return any(o.ev is not None for o in self.options)

    @property
    def has_frequencies(self) -> bool:
        return any(o.frequency is not None for o in self.options)

    def best(self) -> Option | None:
        if self.has_ev:
            return max((o for o in self.options if o.ev is not None), key=lambda o: o.ev)
        if self.has_frequencies:
            return max((o for o in self.options if o.frequency is not None), key=lambda o: o.frequency)
        return None


@dataclass
class DecisionReview:
    street: int
    position: str
    spot: str
    spot_key: str
    hand_class: str
    kind: str
    source: str
    options: list[Option]
    chosen: str
    chosen_label: str
    best: str
    best_label: str
    grade: str
    score: float | None
    ref_frequency: float | None
    ev_loss: float | None
    ev_loss_bb: float | None
    error_tag: str
    explanation: list[str]
    reliable: bool
    equity: float | None = None
    pot: float = 0.0
    to_call: float = 0.0
    big_blind: float = 1.0
    provenance_lines: list[str] = field(default_factory=list)
    step: int = -1              # index of the action in the hand record (-1: not from a record)

    @property
    def kind_label(self) -> str:
        return KIND_LABELS.get(self.kind, self.kind)

    @property
    def grade_label(self) -> str:
        return GRADE_LABELS[self.grade]

    @property
    def graded(self) -> bool:
        return self.grade != "ungraded"

    @property
    def is_error(self) -> bool:
        return self.grade in ("mistake", "blunder")

    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in (
            "street", "position", "spot", "spot_key", "hand_class", "kind", "source", "chosen", "chosen_label",
            "best", "best_label", "grade", "score", "ref_frequency", "ev_loss", "ev_loss_bb", "error_tag",
            "explanation", "reliable", "equity", "pot", "to_call", "big_blind", "provenance_lines", "step")}
        d["options"] = [o.to_dict() for o in self.options]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "DecisionReview":
        d = dict(d)
        d["options"] = [Option(**o) for o in d.get("options", [])]
        return cls(**d)


# --------------------------------------------------------------------------- reference
def build_reference(engine: HandEngine, seat: int | None = None, *,
                    overrides: dict[int, Range | None] | None = None, extra_size: float | None = None,
                    iterations: int = 300, progress: Callable[[float], None] | None = None,
                    should_stop: Callable[[], bool] | None = None, matrix_budget: int | None = None) -> Reference:
    """Reference strategy for the player to act.

    ``overrides`` replaces the chart range of some seats (e.g. a drill that
    states the opponent's range).  ``extra_size`` (street total) adds the size
    actually used to the solver's action space.
    """
    seat = engine.to_act if seat is None else seat
    if seat is None or engine.to_act != seat:
        raise ValueError("Il giocatore indicato non deve agire in questo punto della mano")
    p = engine.players[seat]
    if p.hole is None:
        raise CardError(f"Carte di {p.name} sconosciute: nessun riferimento calcolabile")
    spot = describe_spot(engine, seat)
    ranges = live_ranges(engine)
    for s, r in (overrides or {}).items():
        if s in ranges:
            ranges[s] = SeatRange(s, engine.players[s].position, r, "range dichiarato")
    hand = (p.hole[0], p.hole[1])
    ctx = _Ctx(engine, seat, spot, hand, ranges, extra_size, iterations, progress, should_stop,
               set((overrides or {}).keys()), matrix_budget)
    pf = _pushfold_reference(ctx)
    if pf is not None:
        return pf
    if _faces_all_in(engine, seat):
        return _equity_reference(ctx, all_in=True)
    if spot.street == Street.PREFLOP:
        return _chart_reference(ctx)
    board = engine.board_for()
    if len(board) != spot.street.board_cards:
        return Reference(spot, hand, hand_to_class(*hand), "none", _plain_options(engine),
                         Provenance(Source.UNAVAILABLE, "Board incompleto per questa street"), False,
                         ["Mancano le carte del board: la decisione viene registrata ma non valutata."],
                         ranges=ranges)
    if spot.n_alive == 2:
        try:
            return _solver_reference(ctx)
        except (CardError, ValueError) as exc:
            ref = _equity_reference(ctx, all_in=False)
            ref.notes.append(f"Modello a una street non applicabile ({exc}): mostrata la sola equity.")
            return ref
    return _equity_reference(ctx, all_in=False)


@dataclass
class _Ctx:
    engine: HandEngine
    seat: int
    spot: Spot
    hand: tuple[int, int]
    ranges: dict[int, SeatRange]
    extra_size: float | None
    iterations: int
    progress: Callable[[float], None] | None
    should_stop: Callable[[], bool] | None
    declared: set[int]
    matrix_budget: int | None = None

    @property
    def hand_class(self) -> str:
        return hand_to_class(*self.hand)

    @property
    def opponents(self) -> list[SeatRange]:
        return [r for s, r in self.ranges.items() if s != self.seat]

    def range_assumptions(self) -> list[str]:
        out = [r.label for r in self.opponents]
        if any(r.assumed for r in self.opponents):
            out.append("Per le linee senza chart è stata usata un'ipotesi dichiarata (vedi sopra).")
        return out


def _faces_all_in(engine: HandEngine, seat: int) -> bool:
    lg = engine.legal()
    if lg is None or lg.to_call <= EPS:
        return False
    return not any(o.active for o in engine.alive if o.seat != seat) or lg.to_call >= engine.players[seat].stack - EPS


def _pushfold_reference(ctx: _Ctx) -> Reference | None:
    """Short-stack blind battle: equilibrium of the heads-up push/fold game (≤ 25 BB)."""
    from solver import pushfold

    eng, spot = ctx.engine, ctx.spot
    cfg = eng.config
    if spot.street != Street.PREFLOP or spot.n_alive != 2 or not pushfold.available():
        return None
    if cfg.bb_ante or (cfg.ante and cfg.n_players > 2) or ctx.declared:
        return None
    me = eng.players[ctx.seat]
    other = next(o for o in eng.alive if o.seat != ctx.seat)
    line = spot.line
    bb = cfg.big_blind
    stack_bb = min(me.start_stack, other.start_stack) / bb
    if stack_bb > pushfold.MAX_STACK_BB or stack_bb <= 1.5:
        return None
    small = "SB" if cfg.n_players > 2 else "BTN"
    lg = eng.legal()
    first_in = line.level == 0 and not line.limpers
    if me.position == small and other.position == "BB" and first_in:
        role = "push"
    elif me.position == "BB" and other.position == small and line.level == 1 and other.all_in \
            and not line.callers_of_open and not line.limpers:
        role = "call"
    else:
        return None
    sol = pushfold.solve(round(stack_bb * 2) / 2, cfg.small_blind / bb, cfg.ante / bb)
    hc = ctx.hand_class
    f = sol.frequency(hc, role)
    ev = sol.ev(hc, role) * bb
    if role == "push":
        options = [Option("fold", "Fold", frequency=1.0 - f, ev=0.0),
                   Option("allin", f"All-in {lg.max_to:.4g}", lg.max_to, f, ev)]
        notes = [f"Push/fold a {stack_bb:g} BB: all'equilibrio lo small blind va all-in con il "
                 f"{pushfold.coverage(sol.push):.0%} delle mani e il big blind chiama con il "
                 f"{pushfold.coverage(sol.call):.0%}.",
                 "Limp e rilanci piccoli non fanno parte del gioco risolto: un raise viene valutato come all-in."]
    else:
        options = [Option("fold", "Fold", frequency=1.0 - f, ev=0.0),
                   Option("call", f"Call {lg.call_amount:.4g}", frequency=f, ev=ev)]
        notes = [f"Contro un push da {stack_bb:g} BB il range di all-in all'equilibrio è il "
                 f"{pushfold.coverage(sol.push):.0%} delle mani; il big blind chiama con il "
                 f"{pushfold.coverage(sol.call):.0%}."]
        ctx.ranges[other.seat] = SeatRange(other.seat, other.position, sol.push_range,
                                           "push all'equilibrio push/fold")
    return Reference(spot, ctx.hand, hc, "solver", options, sol.provenance, True, notes, ranges=ctx.ranges)


def _plain_options(engine: HandEngine) -> list[Option]:
    lg = engine.legal()
    out = []
    if lg is None:
        return out
    if lg.can_check:
        out.append(Option("check", "Check"))
    else:
        out.append(Option("fold", "Fold"))
        out.append(Option("call", f"Call {lg.call_amount:.4g}"))
    if lg.can_bet:
        out.append(Option("bet", "Bet"))
    if lg.can_raise:
        out.append(Option("raise", "Raise"))
    return out


def _equity(ctx: _Ctx):
    specs = [r.range for r in ctx.opponents]
    return calculate_equity(ctx.hand, specs, ctx.engine.board_for(), method="auto", iterations=20_000, seed=11,
                            exact_limit=250_000, should_stop=ctx.should_stop)


def _equity_reference(ctx: _Ctx, all_in: bool) -> Reference:
    eng, spot = ctx.engine, ctx.spot
    res = _equity(ctx)
    eq = res.hero.equity
    lg = eng.legal()
    notes: list[str] = []
    options: list[Option] = []
    reliable = True
    precision = "enumerazione esatta" if res.is_exact else \
        f"Monte Carlo, ±{(res.hero.margin95 or 0):.1%} (95%)"
    if lg.to_call > EPS:
        call = lg.call_amount
        ev = eq * (eng.pot + call) - call
        options = [Option("fold", "Fold", ev=0.0, frequency=1.0 if ev < 0 else 0.0),
                   Option("call", f"Call {call:.4g}", ev=ev, frequency=1.0 if ev >= 0 else 0.0)]
        if not all_in:
            reliable = False
            notes.append("Piatto multiway con azione ancora possibile: l'EV del call ignora le puntate future "
                         "e i giocatori che devono ancora parlare. È una stima, non un riferimento.")
            if lg.can_raise:
                options.append(Option("raise", "Raise"))
        elif spot.n_alive > 2 and any(o.active for o in eng.alive if o.seat != ctx.seat):
            notes.append("Altri giocatori possono ancora agire: EV calcolato come se il piatto andasse allo showdown.")
        method = "Equity contro i range assegnati e pot odds: EV(call) = equity × (piatto + call) − call"
    else:
        reliable = False
        options = _plain_options(eng)
        notes.append("Piatto multiway senza puntata da chiamare: EFFE non ha un modello affidabile per "
                     "scegliere tra check e bet. Viene mostrata la sola equity.")
        method = "Equity contro i range assegnati"
    limits = ["I range sono quelli indicativi di EFFE per la linea preflop, non ristretti dalle azioni postflop."]
    if ctx.declared:
        limits = ["Il risultato vale per i range dichiarati nello scenario."]
    prov = Provenance(Source.EQUITY, method, ctx.range_assumptions(), limits, samples=res.scenarios,
                      precision=precision)
    ref = Reference(spot, ctx.hand, ctx.hand_class, "equity", options, prov, reliable, notes, eq, ctx.ranges)
    if not ctx.declared and any(a.street != Street.PREFLOP and a.type.is_aggressive for a in eng.actions):
        ref.soft = True
        notes.append("Ci sono state puntate postflop: i range reali sono più stretti di quelli assegnati, quindi "
                     "l'equity è probabilmente sovrastimata (giudizio indicativo, mai errore grave).")
    return ref


def _standard_raise(engine: HandEngine, spot: Spot) -> float | None:
    lg = engine.legal()
    if lg is None or not (lg.can_raise or lg.can_bet):
        return None
    bb = spot.big_blind
    lvl = spot.line.level
    if lvl == 0:
        to = (3.0 if spot.position == "SB" else 2.5) * bb + len(spot.line.limpers) * bb
    elif lvl == 1:
        to = engine.current_bet * (3.0 if spot.in_position in (True, None) and spot.position not in ("SB", "BB")
                                   else 4.0) + len(spot.line.callers_of_open) * engine.current_bet
    elif lvl == 2:
        to = engine.current_bet * 2.3
    else:
        to = lg.max_to
    return max(lg.min_to, min(lg.max_to, to))


def _chart_reference(ctx: _Ctx) -> Reference:
    eng, spot = ctx.engine, ctx.spot
    line, pos, n = spot.line, spot.position, eng.config.n_players
    hc = ctx.hand_class
    lg = eng.legal()
    notes: list[str] = []
    reliable = True
    opener_pos = eng.players[line.opener].position if line.opener is not None else None
    call_r: Range | None = None
    if line.level == 0:
        if pos == "BB":
            return Reference(spot, ctx.hand, hc, "none", _plain_options(eng),
                             Provenance(Source.UNAVAILABLE, "Nessun chart per il big blind in un piatto limpato"),
                             False, ["EFFE non ha un range di riferimento per questa linea."], ranges=ctx.ranges)
        raise_r = charts.open_range(pos, n)
        what = f"open raise da {pos}"
        if line.limpers:
            reliable = False
            notes.append("Ci sono limp prima di te: il chart di open è usato come approssimazione dell'iso-raise.")
    elif line.level == 1:
        if line.callers_of_open:
            raise_r, what = charts.squeeze_range(pos), f"squeeze da {pos}"
        else:
            raise_r, what = charts.three_bet_range(pos, opener_pos, n), f"3-bet da {pos} contro {opener_pos}"
        call_r = charts.call_range(pos, opener_pos, n)
    elif line.level == 2:
        ip = spot.in_position if spot.in_position is not None else pos not in ("SB", "BB")
        raise_r, call_r, what = charts.four_bet_range(ip), charts.call_3bet_range(ip), "risposta a una 3-bet"
        if line.raise_level.get(ctx.seat, 0) == 0:
            reliable = False
            notes.append("Cold call / cold 4-bet: il chart è quello di chi ha aperto, usato come approssimazione.")
    else:
        raise_r, call_r, what = charts.five_bet_range(), charts.call_4bet_range(), "risposta a una 4-bet"
        if line.level > 3:
            reliable = False
            notes.append("Oltre la 4-bet il chart è un'approssimazione.")
    fr = charts.action_frequencies(hc, raise_r, call_r)
    if not (lg.can_raise or lg.can_bet):
        fr["call"] += fr["raise"]
        fr["raise"] = 0.0
    options = []
    if lg.can_check:
        options.append(Option("check", "Check", frequency=fr["fold"] + fr["call"]))
    else:
        options.append(Option("fold", "Fold", frequency=fr["fold"]))
        options.append(Option("call", f"Call {lg.call_amount:.4g}", frequency=fr["call"]))
    to = _standard_raise(eng, spot)
    if to is not None:
        options.append(Option("raise", f"Raise a {to:.4g}", to, fr["raise"]))
    eff_bb = spot.effective_stack / spot.big_blind + eng.players[ctx.seat].street_bet / spot.big_blind
    if eff_bb < 40:
        reliable = False
        notes.append(f"Stack effettivo {eff_bb:.0f} BB: i chart sono scritti per 100 BB e con stack corti "
                     "sono poco indicativi.")
    if eng.config.ante or eng.config.bb_ante:
        notes.append("Con ante i range reali sono più larghi di quelli del chart (scritti senza ante).")
    prov = Provenance(
        Source.CHART, f"Range indicativi EFFE: {what}",
        ["Cash game 100 BB senza ante.", "La frequenza di un'azione è il peso della mano nel range del chart."],
        ["Non sono l'output di un solver e non danno un EV.",
         "Non considerano dimensioni delle puntate, stack e tendenze degli avversari."])
    return Reference(spot, ctx.hand, hc, "chart", options, prov, reliable, notes, ranges=ctx.ranges)


def _fraction_of(engine: HandEngine, to_amount: float) -> float:
    lg = engine.legal()
    if engine.current_bet <= EPS:
        return to_amount / engine.pot if engine.pot > EPS else 1.0
    return (to_amount - engine.current_bet) / (engine.pot + lg.to_call)


def _with_extra(base: tuple[float, ...], extra: float | None) -> tuple[float, ...]:
    if extra is None or extra <= 0.05 or extra > 3.0 or any(abs(extra - f) < 0.08 for f in base):
        return base
    return tuple(sorted((*base, round(extra, 3))))


def _solver_reference(ctx: _Ctx) -> Reference:
    eng, spot = ctx.engine, ctx.spot
    villain = next(r for r in ctx.opponents)
    hero_r = ctx.ranges[ctx.seat].range
    board = eng.board_for()
    lg = eng.legal()
    facing = lg.to_call > EPS
    closes = (not facing) and any(a.street == spot.street and a.seat == villain.seat and a.type == ActionType.CHECK
                                  for a in eng.actions)
    hero_bets: tuple[float, ...] = (0.33, 0.75)
    villain_bets: tuple[float, ...] = (0.33, 0.75)
    raises: tuple[float, ...] = (1.0,)
    iterations = ctx.iterations
    nh = len(expand(hero_r, board, include=ctx.hand)[0])
    nv = len(expand(villain.range, list(board) + list(ctx.hand))[0])
    if max(nh, nv) > 450:
        hero_bets, villain_bets, iterations = (0.5,), (0.5,), min(iterations, 150)
    if ctx.extra_size is not None:
        f = _fraction_of(eng, ctx.extra_size)
        if facing:
            raises = _with_extra(raises, f)
        else:
            hero_bets = _with_extra(hero_bets, f)
    req = SolverRequest(board, hero_r, villain.range, eng.pot, spot.effective_stack, ctx.hand, lg.to_call,
                        closes, hero_bets, villain_bets, raises, 1, iterations, 0.3,
                        matrix_budget=ctx.matrix_budget)
    res = get_backend().solve(req, ctx.progress, ctx.should_stop)
    own = eng.players[ctx.seat].street_bet
    options = []
    for a in res.actions:
        to = None
        if a.kind in ("bet", "raise", "allin"):
            to = own + a.amount
        label = a.label if a.kind not in ("call",) else f"Call {a.amount:.4g}"
        options.append(Option(a.kind, label, to, a.hand_frequency, a.hand_ev))
    kind = "solver" if spot.street == Street.RIVER else "model"
    notes = []
    narrowed = False
    if not ctx.declared:
        notes.append("I range sono quelli indicativi della linea preflop, non ristretti dalle azioni postflop.")
        narrowed = any(a.street != Street.PREFLOP and a.type.is_aggressive for a in eng.actions)
        if narrowed:
            notes.append("In questa mano ci sono già state puntate postflop: i range reali sono più stretti di "
                         "quelli usati, quindi il giudizio è indicativo (mai classificato come errore grave).")
    if any(r.assumed for r in ctx.ranges.values()):
        notes.append("Almeno un range è un'ipotesi dichiarata (linea senza chart).")
    ref = Reference(spot, ctx.hand, ctx.hand_class, kind, options, res.provenance, True, notes,
                    res.hand_equity, ctx.ranges, res)
    ref.soft = narrowed
    return ref


# --------------------------------------------------------------------------- grading
def _match(ref: Reference, kind: str, to_amount: float | None, max_to: float | None) -> Option | None:
    kind = {"bb": "check"}.get(kind, kind)
    if kind in ("fold", "check", "call"):
        return next((o for o in ref.options if o.key == kind), None)
    aggro = [o for o in ref.options if o.key in ("bet", "raise", "allin")]
    if not aggro:
        return None
    if kind == "allin" or (to_amount is not None and max_to is not None and to_amount >= max_to - 1e-6):
        hit = next((o for o in aggro if o.key == "allin"), None)
        if hit is not None:
            return hit
    sized = [o for o in aggro if o.to_amount is not None]
    if to_amount is None or not sized:
        return aggro[0]
    return min(sized, key=lambda o: abs(o.to_amount - to_amount))


def _error_tag(chosen: str, best: str) -> str:
    ag = ("bet", "raise", "allin")
    if chosen == best or not best:
        return ""
    if chosen == "fold":
        return "overfold"
    if chosen == "call":
        return "overcall" if best == "fold" else "passive"
    if chosen == "check":
        return "missed_bet" if best in ag else ""
    if chosen in ag:
        if best in ag:
            return "sizing"
        return "spew" if best == "fold" else "overaggressive"
    return ""


def _pct(x: float) -> str:
    return f"{x:.0%}"


def grade_decision(ref: Reference, kind: str, to_amount: float | None = None,
                   max_to: float | None = None) -> DecisionReview:
    """Compare the action taken with the reference."""
    spot = ref.spot
    bb = spot.big_blind
    chosen = _match(ref, kind, to_amount, max_to)
    best = ref.best()
    expl: list[str] = []
    grade, score, freq, loss = "ungraded", None, None, None
    chosen_key = chosen.key if chosen else kind
    chosen_label = chosen.label if chosen else ACTION_IT.get(kind, kind)
    if ref.kind != "none" and best is not None:
        if chosen is None:
            if ref.kind == "chart" and ref.reliable:
                freq, grade, score = 0.0, "mistake", 0.0
                expl.append(f"{chosen_label} non fa parte della strategia del chart in questo spot.")
        elif chosen.ev is not None and best.ev is not None:
            loss = max(0.0, best.ev - chosen.ev)
            rel = loss / spot.pot if spot.pot > EPS else 0.0
            freq = chosen.frequency
            if rel <= T_CORRECT or (freq is not None and freq >= 0.25 and rel <= T_ACCEPTABLE):
                grade = "correct"
            elif rel <= T_ACCEPTABLE:
                grade = "acceptable"
            elif rel <= T_MISTAKE:
                grade = "mistake"
            else:
                grade = "blunder"
            score = max(0.0, 100.0 * (1.0 - rel / T_MISTAKE))
            if ref.soft and grade == "blunder":
                grade = "mistake"
            if not ref.reliable and chosen.key not in ("fold", "call"):
                grade, score = "ungraded", None
        elif chosen.frequency is not None and best.frequency is not None:
            freq = chosen.frequency
            top = best.frequency
            if freq >= 0.5 or freq >= top - 1e-9:
                grade = "correct"
            elif freq >= 0.10:
                grade = "acceptable"
            else:
                grade = "mistake"
            score = 100.0 * min(1.0, freq / top) if top > 0 else None
        if not ref.reliable and ref.kind == "chart" and grade in ("mistake", "blunder"):
            grade = "acceptable" if (freq or 0) > 0 else "mistake"
    # ---- explanation built from the numbers of the reference
    if ref.kind == "chart" and best is not None:
        parts = [f"{o.label.split()[0]} {_pct(o.frequency)}" for o in ref.options if o.frequency is not None]
        expl.append(f"{ref.hand_class} nel chart ({ref.provenance.method.split(': ')[-1]}): " + ", ".join(parts) + ".")
        if grade == "mistake":
            expl.append(f"Hai scelto {chosen_label}, che il chart gioca {_pct(freq or 0)} delle volte: "
                        f"l'azione prevalente è {best.label} ({_pct(best.frequency)}).")
        elif grade == "acceptable":
            expl.append(f"{chosen_label} è una frequenza minoritaria del chart ({_pct(freq or 0)}): giocabile, "
                        f"ma l'azione principale è {best.label}.")
    if spot.to_call > EPS and not (spot.street == Street.PREFLOP and spot.line.level == 0):
        need = spot.to_call / (spot.pot + spot.to_call)
        line = f"Pot odds: {spot.to_call / bb:.1f} BB per un piatto di {spot.pot / bb:.1f} BB → serve {_pct(need)} di equity."
        if ref.equity is not None:
            line += f" Equity della mano contro il range assegnato: {_pct(ref.equity)}."
        expl.append(line)
        if spot.street != Street.PREFLOP:
            bet = spot.to_call
            base = spot.pot - bet
            if base > EPS and spot.n_alive == 2:
                expl.append(f"Contro una puntata del {_pct(bet / base)} del piatto la frequenza minima di difesa "
                            f"(MDF) del range è {_pct(theory.mdf(base, bet))}.")
    elif ref.equity is not None:
        expl.append(f"Equity della mano contro il range assegnato: {_pct(ref.equity)}.")
    if ref.has_ev and best is not None and best.ev is not None:
        evs = ", ".join(f"{o.label} {o.ev / bb:+.2f} BB" + (f" ({_pct(o.frequency)})" if o.frequency is not None else "")
                        for o in ref.options if o.ev is not None)
        expl.append("EV delle alternative (fold = 0): " + evs + ".")
        if loss is not None and loss > T_CORRECT * spot.pot and chosen is not None:
            expl.append(f"{chosen_label} rinuncia a {loss / bb:.2f} BB rispetto a {best.label} "
                        f"({_pct(loss / spot.pot)} del piatto).")
    expl += ref.notes
    if ref.kind in ("model", "chart") and grade != "ungraded":
        expl.append("Valutazione rispetto a un riferimento euristico, non a una soluzione GTO.")
    tag = _error_tag(chosen_key, best.key if best else "") if grade in ("mistake", "blunder") else ""
    return DecisionReview(
        int(spot.street), spot.position, spot.description, spot.key, ref.hand_class, ref.kind,
        ref.provenance.source.short, list(ref.options), chosen_key, chosen_label,
        best.key if best else "", best.label if best else "", grade, score, freq, loss,
        None if loss is None else loss / bb, tag, expl, ref.reliable, ref.equity, spot.pot, spot.to_call, bb,
        ref.provenance.lines())


def review_hand(record: HandRecord, seat: int | None = None, iterations: int = 250,
                progress: Callable[[float], None] | None = None,
                should_stop: Callable[[], bool] | None = None) -> list[DecisionReview]:
    """Grade every voluntary decision of ``seat`` (hero by default) in a recorded hand."""
    seat = record.config.hero_seat if seat is None else seat
    if record.config.seats[seat].hole is None:
        raise CardError("Carte dell'hero sconosciute: la mano non può essere valutata")
    out: list[DecisionReview] = []
    n = len(record.inputs)
    for i in range(n):
        eng = record.engine(upto=i)
        if eng.to_act != seat:
            continue
        after = record.engine(upto=i + 1).actions[-1]
        lg = eng.legal()
        extra = after.to_amount if after.type.is_aggressive else None
        ref = build_reference(eng, seat, extra_size=extra, iterations=iterations, should_stop=should_stop)
        rv = grade_decision(ref, "allin" if after.all_in and after.type.is_aggressive else after.type.value,
                            extra, lg.max_to)
        rv.step = i
        out.append(rv)
        if progress:
            progress((i + 1) / n)
    if progress:
        progress(1.0)
    return out
