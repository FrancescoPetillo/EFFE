"""A training session: hands dealt at random, virtual opponents, review at the end of each hand."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime

from analytics.study_stats import StudyLog
from hands.store import HandStore, hero_result
from study.reference import DecisionReview
from study.review import analyse_record, reviews_from
from table.actions import ActionType, Street
from table.config import SeatConfig, TableConfig
from table.engine import HandEngine
from table.positions import position_names
from table.record import HandRecord

from .profiles import PROFILES, decide


@dataclass
class TrainerConfig:
    n_players: int = 6
    stack_bb: float = 100.0
    hero_position: str = "rotate"            # a position name, or "rotate"
    profiles: list[str] = field(default_factory=lambda: ["tag"])   # one per opponent, cycled when shorter
    small_blind: float = 0.5
    big_blind: float = 1.0
    seed: int | None = None

    def validate(self) -> None:
        if not 2 <= self.n_players <= 9:
            raise ValueError("Da 2 a 9 giocatori")
        if self.stack_bb < 2:
            raise ValueError("Stack di almeno 2 BB")
        if not self.profiles or any(p not in PROFILES for p in self.profiles):
            raise ValueError("Profilo avversario sconosciuto")
        if self.hero_position != "rotate" and self.hero_position not in position_names(self.n_players):
            raise ValueError(f"Posizione {self.hero_position} non disponibile a {self.n_players} giocatori")


@dataclass
class HandOutcome:
    record: HandRecord
    result_bb: float | None
    reviews: list[DecisionReview]
    summary: dict
    hand_id: int | None = None


class TrainerSession:
    """Deals hands, plays the opponents, records the hero's decisions.  No Qt."""

    def __init__(self, config: TrainerConfig, hands: HandStore | None = None, log: StudyLog | None = None) -> None:
        config.validate()
        self.config = config
        self.rng = random.Random(config.seed)
        self.hands, self.log = hands, log
        self.tag = "trainer " + datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.hand_no = 0
        self.engine: HandEngine | None = None
        self.table: TableConfig | None = None
        self.board: list[int] = []
        self.outcomes: list[HandOutcome] = []
        self.bot_log: list[str] = []

    # ------------------------------------------------------------ dealing
    def profile_of(self, seat: int):
        opp = [i for i in range(self.config.n_players) if i != self.table.hero_seat]
        return PROFILES[self.config.profiles[opp.index(seat) % len(self.config.profiles)]]

    def deal(self) -> HandEngine:
        c = self.config
        names = position_names(c.n_players)
        pos = names[self.hand_no % len(names)] if c.hero_position == "rotate" else c.hero_position
        self.hand_no += 1
        deck = list(range(52))
        self.rng.shuffle(deck)
        seats = []
        k = 0
        for i in range(c.n_players):
            prof = "Hero" if i == 0 else f"{PROFILES[c.profiles[(i - 1) % len(c.profiles)]].name} {i}"
            seats.append(SeatConfig(prof, c.stack_bb * c.big_blind, (deck[2 * i], deck[2 * i + 1])))
            k = 2 * i + 2
        self.board = deck[k: k + 5]
        cfg = TableConfig(name="Trainer", seats=seats, small_blind=c.small_blind, big_blind=c.big_blind, hero_seat=0)
        cfg.set_hero_position(pos)
        self.table = cfg
        self.engine = HandEngine(cfg, self.board)
        self.bot_log = []
        return self.engine

    # ------------------------------------------------------------ play
    @property
    def hero_seat(self) -> int:
        return self.table.hero_seat

    @property
    def hero_folded(self) -> bool:
        return self.engine.players[self.hero_seat].folded

    @property
    def finished(self) -> bool:
        return self.engine is not None and (self.engine.complete or self.hero_folded)

    @property
    def hero_to_act(self) -> bool:
        return self.engine is not None and not self.finished and self.engine.to_act == self.hero_seat

    def run_bots(self, progress=None, should_stop=None) -> int:
        """Let the opponents act until the hero must decide or the hand ends.  Returns actions played."""
        eng = self.engine
        n = 0
        while not self.finished and eng.to_act is not None and eng.to_act != self.hero_seat:
            if should_stop and should_stop():
                break
            seat = eng.to_act
            kind, to = decide(self.profile_of(seat), eng, seat, self.rng)
            a = eng.act(kind, to)
            self.bot_log.append(a.describe(eng.config.big_blind, " BB"))
            n += 1
        return n

    def hero_act(self, kind: str | ActionType, to_amount: float | None = None):
        if not self.hero_to_act:
            raise ValueError("Non tocca all'hero")
        return self.engine.act(kind, to_amount)

    def visible_board(self) -> list[int]:
        eng = self.engine
        if eng.complete and not self.hero_folded and len(eng.alive) > 1:
            return list(self.board)
        return list(self.board[: Street(min(int(eng.street), 3)).board_cards])

    def showdown_visible(self) -> bool:
        return self.engine.complete and len(self.engine.alive) > 1 and not self.hero_folded

    # ------------------------------------------------------------ end of hand
    def record(self) -> HandRecord:
        eng = self.engine
        shown = max((int(a.street) for a in eng.actions), default=0)
        cards = 5 if self.showdown_visible() else Street(min(shown, 3)).board_cards
        return HandRecord(self.table.copy(), list(eng.inputs), list(self.board[:cards]), source="simulated")

    def analyse(self, progress=None, should_stop=None, iterations: int = 200) -> dict:
        """Strategic review of the finished hand (pure computation: safe in a worker thread)."""
        if not self.finished:
            raise ValueError("La mano non è terminata")
        return analyse_record(self.record(), iterations=iterations, progress=progress, should_stop=should_stop)

    def finish(self, progress=None, should_stop=None, iterations: int = 200,
               analysis: dict | None = None) -> HandOutcome:
        """Review the hand that just ended (or take a ready ``analysis``), store it and its graded decisions."""
        if not self.finished:
            raise ValueError("La mano non è terminata")
        rec = self.record()
        res = hero_result(rec)
        if analysis is None:
            analysis = analyse_record(rec, iterations=iterations, progress=progress, should_stop=should_stop)
        reviews = reviews_from(analysis)
        out = HandOutcome(rec, None if res is None else res / self.table.big_blind, reviews, analysis["summary"])
        if self.hands is not None:
            out.hand_id = self.hands.add(rec, origin="trainer", session_tag=self.tag, analysis=analysis)
            if self.log is not None:
                for r in reviews:
                    self.log.record_decision(r, "trainer", out.hand_id)
        self.outcomes.append(out)
        return out

    # ------------------------------------------------------------ session score
    def score(self) -> dict:
        """Totals of the session, all from graded decisions and recorded results."""
        revs = [r for o in self.outcomes for r in o.reviews]
        graded = [r for r in revs if r.graded]
        scores = [r.score for r in graded if r.score is not None]
        results = [o.result_bb for o in self.outcomes if o.result_bb is not None]
        losses = [r.ev_loss_bb for r in graded if r.ev_loss_bb is not None]
        return {
            "hands": len(self.outcomes), "decisions": len(revs), "graded": len(graded),
            "correct": sum(r.grade in ("correct", "acceptable") for r in graded),
            "errors": sum(r.is_error for r in graded),
            "accuracy": sum(r.grade in ("correct", "acceptable") for r in graded) / len(graded) if graded else None,
            "score": sum(scores) / len(scores) if scores else None,
            "ev_loss_bb": sum(losses) if losses else None,
            "net_bb": sum(results) if results else None,
        }
