"""No-Limit Hold'em hand engine: betting state machine, pots and side pots.

The engine is deterministic and replayable: a hand is fully described by its
:class:`~table.config.TableConfig` plus the ordered list of *inputs*
``(type, to_amount)``; every derived number (pot, sizes, labels, side pots) is
recomputed from them, so undo and step-by-step replay are simple re-runs.

Rules implemented
-----------------
* Blinds, classic ante (every player) or big-blind ante (dead money).
* Action order for 2–9 players, heads-up button = small blind.
* Minimum bet = big blind; minimum raise = size of the last full bet/raise.
* An all-in for less than a full raise does **not** reopen the betting for
  players who already acted (they may only call or fold).
* Side pots for any number of all-ins; uncalled bets are returned.

Simplifications (stated, not hidden): several consecutive short all-ins are
never summed up to reopen the betting; antes are always added to the main pot.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from core.evaluator import evaluate

from .actions import Action, ActionType, Street
from .config import TableConfig
from .positions import blind_seats, postflop_order, preflop_order

EPS = 1e-9


class IllegalAction(ValueError):
    pass


@dataclass
class PlayerState:
    seat: int
    name: str
    position: str
    start_stack: float
    stack: float
    hole: tuple[int, int] | None = None
    street_bet: float = 0.0      # live chips on the current street
    live: float = 0.0            # live chips in the whole hand (blinds and bets, not antes)
    ante: float = 0.0
    folded: bool = False
    all_in: bool = False
    sitting_out: bool = False

    @property
    def invested(self) -> float:
        return self.live + self.ante

    @property
    def active(self) -> bool:
        """Can still act (not folded, not all-in)."""
        return not self.folded and not self.all_in


@dataclass
class Pot:
    amount: float
    eligible: list[int] = field(default_factory=list)


@dataclass
class LegalActions:
    seat: int
    to_call: float
    can_fold: bool
    can_check: bool
    can_call: bool
    call_amount: float           # chips actually paid by a call (capped by the stack)
    can_bet: bool
    can_raise: bool
    min_to: float                # smallest legal bet / raise-to (may equal max_to when short)
    max_to: float                # all-in amount as a street total

    def types(self) -> list[ActionType]:
        out = []
        if self.can_fold:
            out.append(ActionType.FOLD)
        if self.can_check:
            out.append(ActionType.CHECK)
        if self.can_call:
            out.append(ActionType.CALL)
        if self.can_bet:
            out.append(ActionType.BET)
        if self.can_raise:
            out.append(ActionType.RAISE)
        return out


class HandEngine:
    def __init__(self, config: TableConfig, board: list[int] | tuple[int, ...] = ()) -> None:
        config.validate()
        self.config = config.copy()
        self.board: list[int] = list(board)
        self.inputs: list[tuple[str, float | None]] = []
        self.actions: list[Action] = []
        self.events: list[str] = []
        self._start()

    # ------------------------------------------------------------------ setup
    def _start(self) -> None:
        cfg = self.config
        n = cfg.n_players
        pos = cfg.positions
        self.players = [PlayerState(i, s.name, pos[i], s.stack, s.stack, s.hole, sitting_out=s.sitting_out)
                        for i, s in enumerate(cfg.seats)]
        self.actions = []
        self.events = []
        self.street = Street.PREFLOP
        self.complete = False
        self.payouts: dict[int, float] | None = None
        self.returned: dict[int, float] = {}
        self.preflop_aggressor: int | None = None
        self.street_aggressor: int | None = None
        self.level = 0
        self.current_bet = 0.0
        self.min_raise = cfg.big_blind
        self.pending: list[int] = []
        self.can_raise: set[int] = set()
        for p in self.players:
            if p.sitting_out:
                p.folded = True
        sb, bb = blind_seats(n, cfg.dealer_seat)
        if cfg.ante:
            for p in self.players:
                if not p.folded:
                    self._post(p, ActionType.POST_ANTE, cfg.ante)
        if cfg.bb_ante:
            self._post(self.players[bb], ActionType.POST_ANTE, cfg.bb_ante)
        if cfg.small_blind:
            self._post(self.players[sb], ActionType.POST_SB, cfg.small_blind)
        self._post(self.players[bb], ActionType.POST_BB, cfg.big_blind)
        self.current_bet = cfg.big_blind
        order = [s for s in preflop_order(n, cfg.dealer_seat) if self.players[s].active]
        self.pending = order
        self.can_raise = set(order)
        self._settle_round_if_needed()

    def _post(self, p: PlayerState, kind: ActionType, amount: float) -> None:
        if p.folded:
            return
        pay = min(amount, p.stack)
        pot_before = self.pot
        p.stack -= pay
        if kind == ActionType.POST_ANTE:
            p.ante += pay
        else:
            p.street_bet += pay
            p.live += pay
        if p.stack <= EPS:
            p.stack = 0.0
            p.all_in = True
        self.actions.append(Action(len(self.actions), Street.PREFLOP, p.seat, p.position, kind, pay,
                                   p.street_bet, p.invested, pot_before, self.pot, all_in=p.all_in))

    # ------------------------------------------------------------------ queries
    @property
    def pot(self) -> float:
        return sum(p.live + p.ante for p in self.players)

    @property
    def to_act(self) -> int | None:
        return self.pending[0] if self.pending and not self.complete else None

    @property
    def alive(self) -> list[PlayerState]:
        return [p for p in self.players if not p.folded]

    def to_call(self, seat: int | None = None) -> float:
        seat = self.to_act if seat is None else seat
        if seat is None:
            return 0.0
        return max(0.0, self.current_bet - self.players[seat].street_bet)

    def legal(self) -> LegalActions | None:
        seat = self.to_act
        if seat is None:
            return None
        p = self.players[seat]
        to_call = self.to_call(seat)
        max_to = p.street_bet + p.stack
        facing = to_call > EPS
        no_bet = self.current_bet <= EPS
        can_raise = (not no_bet) and seat in self.can_raise and p.stack > to_call + EPS \
            and any(o.active for o in self.players if o.seat != seat)
        can_bet = no_bet and p.stack > EPS
        if no_bet:
            min_to = min(self.config.big_blind, max_to)
        else:
            min_to = min(self.current_bet + self.min_raise, max_to)
        return LegalActions(seat, to_call, True, not facing, facing, min(to_call, p.stack), can_bet,
                            can_raise, min_to, max_to)

    def pot_odds(self) -> float | None:
        """Required equity for the player to act: ``call / (pot + call)``."""
        lg = self.legal()
        if lg is None or lg.call_amount <= EPS:
            return None
        return lg.call_amount / (self.pot + lg.call_amount)

    def effective_stack(self, seat: int) -> float:
        """Remaining stack that can still be won/lost by ``seat`` against the live opponents."""
        me = self.players[seat]
        others = [o.stack + o.street_bet for o in self.players if o.seat != seat and not o.folded]
        if not others:
            return 0.0
        return max(0.0, min(me.stack + me.street_bet, max(others)) - me.street_bet)

    def spr(self, seat: int) -> float | None:
        return self.effective_stack(seat) / self.pot if self.pot > EPS else None

    def size_for_fraction(self, fraction: float) -> float:
        """Street total for a bet/raise of ``fraction`` of the pot, clipped to the legal range.

        Bet: ``fraction * pot``.  Raise: call first, then raise ``fraction`` of the new pot.
        """
        lg = self.legal()
        if lg is None:
            raise IllegalAction("Nessun giocatore deve agire")
        if self.current_bet <= EPS:
            to = fraction * self.pot
        else:
            to = self.current_bet + fraction * (self.pot + lg.to_call)
        return max(lg.min_to, min(lg.max_to, to))

    def board_for(self, street: Street | None = None) -> list[int]:
        street = self.street if street is None else street
        return self.board[: street.board_cards]

    def street_actions(self, street: Street) -> list[Action]:
        return [a for a in self.actions if a.street == street]

    # ------------------------------------------------------------------ acting
    def act(self, kind: ActionType | str, to_amount: float | None = None, seat: int | None = None) -> Action:
        """Apply an action for the player to act.

        ``to_amount`` is the street total for BET / RAISE (ignored otherwise).
        """
        kind = ActionType(kind)
        lg = self.legal()
        if lg is None:
            raise IllegalAction("La mano è terminata o nessuno deve agire")
        if seat is not None and seat != lg.seat:
            raise IllegalAction(f"Tocca a {self.players[lg.seat].position}, non a {self.players[seat].position}")
        if kind.is_post:
            raise IllegalAction("Blind e ante sono registrati automaticamente")
        p = self.players[lg.seat]
        raw_kind, raw_amount = kind, to_amount
        if kind == ActionType.ALL_IN:
            if lg.to_call >= p.stack - EPS and lg.to_call > EPS:
                kind = ActionType.CALL
            elif self.current_bet <= EPS:
                kind, to_amount = ActionType.BET, lg.max_to
            elif lg.can_raise:
                kind, to_amount = ActionType.RAISE, lg.max_to
            else:
                kind = ActionType.CALL
        pot_before = self.pot
        to_call = lg.to_call
        pct = None
        full = True
        level = 0
        if kind == ActionType.FOLD:
            p.folded = True
            paid = 0.0
        elif kind == ActionType.CHECK:
            if not lg.can_check:
                raise IllegalAction(f"{p.position} non può fare check: deve chiamare {to_call:g}")
            paid = 0.0
        elif kind == ActionType.CALL:
            if not lg.can_call:
                raise IllegalAction(f"{p.position} non ha nulla da chiamare")
            paid = lg.call_amount
        elif kind in (ActionType.BET, ActionType.RAISE):
            if to_amount is None:
                raise IllegalAction("Serve l'importo della puntata")
            to_amount = float(to_amount)
            if kind == ActionType.BET and not lg.can_bet:
                kind = ActionType.RAISE     # forgiving: "bet" facing a bet is a raise
            if kind == ActionType.RAISE and self.current_bet <= EPS:
                kind = ActionType.BET
            if kind == ActionType.RAISE and not lg.can_raise:
                raise IllegalAction(f"{p.position} non può rilanciare (all-in incompleto o stack insufficiente)")
            if to_amount > lg.max_to + 1e-6:
                raise IllegalAction(f"{p.position} ha solo {lg.max_to:g} disponibili")
            to_amount = min(to_amount, lg.max_to)
            is_allin = abs(to_amount - lg.max_to) <= 1e-6
            if to_amount < lg.min_to - 1e-6 and not is_allin:
                what = "puntata minima" if kind == ActionType.BET else "rilancio minimo a"
                raise IllegalAction(f"{what.capitalize()} {lg.min_to:g}")
            if kind == ActionType.RAISE and to_amount <= self.current_bet + EPS:
                raise IllegalAction("Il rilancio deve superare la puntata corrente")
            increment = to_amount - self.current_bet
            if kind == ActionType.BET:
                pct = to_amount / pot_before if pot_before > EPS else None
                full = True
            else:
                base = pot_before + to_call
                pct = increment / base if base > EPS else None
                full = increment >= self.min_raise - 1e-6
            paid = to_amount - p.street_bet
            self.level += 1
            level = self.level
        else:  # pragma: no cover
            raise IllegalAction(f"Azione sconosciuta: {kind}")

        p.stack -= paid
        p.street_bet += paid
        p.live += paid
        if p.stack <= EPS and not p.folded and paid > 0:
            p.stack = 0.0
            p.all_in = True
        if kind.is_aggressive:
            before = list(self.pending)
            prev_bet = self.current_bet
            self.current_bet = p.street_bet
            self.street_aggressor = p.seat
            if self.street == Street.PREFLOP:
                self.preflop_aggressor = p.seat
            others = [s for s in self._order_after(p.seat) if self.players[s].active]
            if full:
                self.min_raise = max(self.current_bet - prev_bet, self.config.big_blind) \
                    if kind == ActionType.RAISE else max(self.current_bet, self.config.big_blind)
                self.pending = others
                self.can_raise = set(others)
            else:
                self.pending = [s for s in others if self.players[s].street_bet < self.current_bet - EPS]
                self.can_raise = {s for s in self.pending if s in before and s in self.can_raise}
        else:
            self.pending = [s for s in self.pending if s != p.seat]
            self.can_raise.discard(p.seat)

        action = Action(len(self.actions), self.street, p.seat, p.position, kind, paid, p.street_bet,
                        p.invested, pot_before, self.pot, to_call, pct, level, p.all_in, full)
        self.actions.append(action)
        self.inputs.append((raw_kind.value, raw_amount if raw_kind.is_aggressive else None))
        self._settle_round_if_needed()
        return action

    def _order_after(self, seat: int) -> list[int]:
        n = self.config.n_players
        base = (preflop_order if self.street == Street.PREFLOP else postflop_order)(n, self.config.dealer_seat)
        i = base.index(seat)
        return base[i + 1:] + base[:i]

    # ------------------------------------------------------------------ flow
    def _settle_round_if_needed(self) -> None:
        while not self.complete:
            alive = self.alive
            if len(alive) == 1:
                self._refund_uncalled()
                self.complete = True
                self.pending = []
                self.payouts = {alive[0].seat: self.pot}
                self.events.append(f"{alive[0].position} vince {self.pot:g} senza showdown")
                self._apply_payouts()
                return
            # nobody left who must act
            self.pending = [s for s in self.pending if self.players[s].active]
            if self.pending:
                actors = [p for p in alive if p.active]
                # a lone active player with nothing to call has no decision left
                if len(actors) == 1 and self.to_call(self.pending[0]) <= EPS and \
                        all(o.all_in for o in alive if o.seat != actors[0].seat):
                    self.pending = []
                else:
                    return
            self._refund_uncalled()
            if self.street >= Street.RIVER:
                self.street = Street.SHOWDOWN
                self.complete = True
                return
            self.street = Street(self.street + 1)
            for p in self.players:
                p.street_bet = 0.0
            self.current_bet = 0.0
            self.min_raise = self.config.big_blind
            self.level = 0
            self.street_aggressor = None
            order = [s for s in postflop_order(self.config.n_players, self.config.dealer_seat)
                     if self.players[s].active]
            self.pending = order if len(order) > 1 else []
            self.can_raise = set(self.pending)

    def _refund_uncalled(self) -> None:
        alive = self.alive
        if not alive:
            return
        top = max(alive, key=lambda p: p.live)
        others = max((p.live for p in self.players if p.seat != top.seat), default=0.0)
        extra = top.live - others
        if extra > EPS:
            top.live -= extra
            top.street_bet = max(0.0, top.street_bet - extra)
            top.stack += extra
            top.all_in = False if top.stack > EPS and len([p for p in alive if p.active]) == 0 else top.all_in
            self.returned[top.seat] = self.returned.get(top.seat, 0.0) + extra
            self.events.append(f"Puntata non chiamata ({extra:g}) restituita a {top.position}")

    # ------------------------------------------------------------------ pots
    def pots(self) -> list[Pot]:
        """Main pot and side pots, in order.  Antes are part of the main pot."""
        alive = self.alive
        contrib = [p.live for p in self.players]
        levels = sorted({p.live for p in alive})
        pots: list[Pot] = []
        prev = 0.0
        for lv in levels:
            amount = sum(min(c, lv) - min(c, prev) for c in contrib)
            elig = [p.seat for p in alive if p.live >= lv - EPS]
            if pots and pots[-1].eligible == elig:
                pots[-1].amount += amount
            elif amount > EPS or not pots:
                pots.append(Pot(amount, elig))
            prev = lv
        if not pots:
            pots.append(Pot(0.0, [p.seat for p in alive]))
        pots[-1].amount += sum(max(0.0, c - prev) for c in contrib)
        pots[0].amount += sum(p.ante for p in self.players)
        return pots

    def showdown(self, winners: list[int] | None = None) -> dict[int, float]:
        """Distribute the pots.

        Without ``winners`` every eligible player needs known hole cards and the
        board must have five cards.  With ``winners`` (seats) each pot is split
        among the listed players eligible for it.
        """
        if not self.complete:
            raise IllegalAction("La mano non è ancora terminata")
        if self.payouts is not None and len(self.alive) == 1:
            return self.payouts
        self._undo_payouts()
        payouts: dict[int, float] = {}
        for pot in self.pots():
            if pot.amount <= EPS:
                continue
            if winners is None:
                if len(self.board) < 5:
                    raise IllegalAction("Servono le 5 carte del board per lo showdown automatico")
                scores = {}
                for s in pot.eligible:
                    hole = self.players[s].hole
                    if hole is None:
                        raise IllegalAction(f"Carte di {self.players[s].name} sconosciute: indica il vincitore")
                    scores[s] = evaluate((*hole, *self.board[:5]))
                best = max(scores.values())
                win = [s for s, v in scores.items() if v == best]
            else:
                win = [s for s in winners if s in pot.eligible]
                if not win:
                    raise IllegalAction("Nessuno dei vincitori indicati partecipa a un piatto laterale")
            for s in win:
                payouts[s] = payouts.get(s, 0.0) + pot.amount / len(win)
        self.payouts = payouts
        self._apply_payouts()
        return payouts

    def _apply_payouts(self) -> None:
        for s, amt in (self.payouts or {}).items():
            self.players[s].stack += amt
        self._paid = dict(self.payouts or {})

    def _undo_payouts(self) -> None:
        for s, amt in getattr(self, "_paid", {}).items():
            self.players[s].stack -= amt
        self._paid = {}
        self.payouts = None

    def net_results(self) -> dict[int, float] | None:
        """Net chips won/lost per seat, once the pots have been distributed."""
        if self.payouts is None:
            return None
        return {p.seat: p.stack - p.start_stack for p in self.players}

    @property
    def reached_showdown(self) -> bool:
        return self.complete and len(self.alive) > 1

    # ------------------------------------------------------------------ replay
    def undo(self) -> bool:
        if not self.inputs:
            return False
        inputs = self.inputs[:-1]
        self.inputs = []
        self._paid = {}
        self._start()
        for kind, amount in inputs:
            self.act(kind, amount)
        return True

    @classmethod
    def replay(cls, config: TableConfig, inputs: list, board: list[int] | tuple[int, ...] = (),
               upto: int | None = None) -> "HandEngine":
        eng = cls(config, board)
        for kind, amount in list(inputs)[: upto if upto is not None else len(inputs)]:
            eng.act(kind, amount)
        return eng
