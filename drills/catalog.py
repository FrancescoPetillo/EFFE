"""Catalogue of drills and the generators that build their spots.

A spot is a partial :class:`table.record.HandRecord` in which the hero is the
player to act.  The opponents' actions are scripted (stated in the drill's
description); the hero's hand is dealt from the range the hero would have on
that line, the board at random.  The difficulty level only changes *which*
hands are dealt:

1. clear decisions (very strong or very weak holdings);
2. any holding of the range;
3. marginal holdings (mixed chart frequencies, medium-strength made hands).
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable

from core import range_presets as charts
from core.cards import card_pretty
from core.preflop import hand_percentile
from core.ranges import Range, hand_to_class
from strategy.hand_strength import analyze_strength
from table.actions import ActionType, Street
from table.config import SeatConfig, TableConfig
from table.engine import HandEngine
from table.positions import position_names
from table.record import HandRecord


@dataclass
class DrillSpot:
    drill_key: str
    level: int
    record: HandRecord
    prompt: str
    push_fold: bool = False
    retry_of: int | None = None

    def engine(self) -> HandEngine:
        return self.record.engine()

    def to_dict(self) -> dict:
        return {"drill_key": self.drill_key, "level": self.level, "hand": self.record.to_dict(),
                "prompt": self.prompt, "push_fold": self.push_fold, "retry_of": self.retry_of}

    @classmethod
    def from_dict(cls, d: dict) -> "DrillSpot":
        return cls(d["drill_key"], int(d["level"]), HandRecord.from_dict(d["hand"]), d.get("prompt", ""),
                   bool(d.get("push_fold", False)), d.get("retry_of"))


@dataclass(frozen=True)
class Drill:
    key: str
    title: str
    street: int
    category: str
    description: str
    hero: str                 # hero position(s)
    stack: str                # stack depth
    build: Callable[[random.Random, int], DrillSpot]


# --------------------------------------------------------------------------- helpers
def _table(n: int, hero_pos: str, stack_bb: float, stacks: dict[str, float] | None = None) -> TableConfig:
    names = position_names(n)
    cfg = TableConfig(name="Drill", seats=[SeatConfig("x", stack_bb) for _ in range(n)], hero_seat=0)
    cfg.set_hero_position(hero_pos)
    pos = cfg.positions
    for i, s in enumerate(cfg.seats):
        s.name = "Hero" if i == 0 else pos[i]
        if stacks and pos[i] in stacks:
            s.stack = stacks[pos[i]]
    assert set(pos) == set(names)
    return cfg


def _combo_from(rng: random.Random, rng_range: Range | None, dead: set[int]) -> tuple[int, int]:
    if rng_range is None or not len(rng_range):
        cards = [c for c in range(52) if c not in dead]
        a, b = rng.sample(cards, 2)
        return a, b
    combos = rng_range.combos(dead)
    weights = [c.weight for c in combos]
    pick = rng.choices(combos, weights)[0]
    return pick.cards


def _board(rng: random.Random, n: int, dead: set[int]) -> list[int]:
    return rng.sample([c for c in range(52) if c not in dead], n)


def _play(cfg: TableConfig, board: list[int], script: list[tuple[str, str, float | None]]) -> HandRecord:
    """Run ``(position, action, pot fraction or amount)`` steps; skipped players fold / check."""
    eng = HandEngine(cfg, board)
    pos = cfg.positions
    for who, kind, arg in script:
        seat = pos.index(who)
        guard = 0
        while eng.to_act is not None and eng.to_act != seat and guard < 30:
            lg = eng.legal()
            eng.act(ActionType.CHECK if lg.can_check else ActionType.FOLD)
            guard += 1
        if kind in ("fold", "check", "call"):
            eng.act(kind)
        elif kind == "raise_to":
            eng.act(ActionType.RAISE, arg)
        elif kind == "bet_pct":
            eng.act(ActionType.BET, eng.size_for_fraction(arg))
        elif kind == "allin":
            eng.act(ActionType.ALL_IN)
        else:  # pragma: no cover
            raise ValueError(kind)
    guard = 0
    hero = cfg.hero_seat
    while eng.to_act is not None and eng.to_act != hero and guard < 30:
        lg = eng.legal()
        eng.act(ActionType.CHECK if lg.can_check else ActionType.FOLD)
        guard += 1
    if eng.to_act != hero:
        raise RuntimeError("Il copione del drill non porta l'hero a decidere")
    return HandRecord(cfg, list(eng.inputs), list(board), source="simulated")


def _preflop_ok(hole: tuple[int, int], level: int, in_range: Callable[[str], float]) -> bool:
    w = in_range(hand_to_class(*hole))
    pct = hand_percentile(*hole)
    if level == 1:
        return (w >= 0.999 and pct <= 0.15) or (w <= 0.001 and pct >= 0.60)
    if level == 3:
        return 0.001 < w < 0.999 or (w >= 0.999 and pct >= 0.30) or (w <= 0.001 and pct <= 0.45)
    return True


def _postflop_ok(hole: tuple[int, int], board: list[int], level: int, lo: float = 0.0) -> bool:
    b = analyze_strength(hole, board).beats_random or 0.0
    if b < lo:
        return False
    if level == 1:
        return b >= 0.90 or b <= 0.30
    if level == 3:
        return 0.40 <= b <= 0.86
    return True


def _deal_postflop(rng: random.Random, hero_range: Range, n_board: int, level: int, lo: float = 0.0
                   ) -> tuple[tuple[int, int], list[int]]:
    hole, board = (0, 1), [2, 3, 4]
    for _ in range(80):
        hole = _combo_from(rng, hero_range, set())
        board = _board(rng, n_board, set(hole))
        if _postflop_ok(hole, board, level, lo):
            break
    return hole, board


def _cards(cs) -> str:
    return " ".join(card_pretty(c) for c in cs)


# --------------------------------------------------------------------------- generators
def _bb_vs_btn(rng: random.Random, level: int) -> DrillSpot:
    call, three = charts.call_range("BB", "BTN", 6), charts.three_bet_range("BB", "BTN", 6)
    hole = (0, 1)
    for _ in range(200):
        hole = _combo_from(rng, None, set())
        if _preflop_ok(hole, level, lambda hc: min(1.0, call.weight(hc) + three.weight(hc))):
            break
    cfg = _table(6, "BB", 100)
    cfg.seats[0].hole = hole
    rec = _play(cfg, [], [("BTN", "raise_to", 2.5)])
    return DrillSpot("bb_vs_btn", level, rec, "Il bottone apre a 2,5 BB, lo small blind folda. Tu sei in big blind.")


def _threebet_ip(rng: random.Random, level: int) -> DrillSpot:
    hole, board = _deal_postflop(rng, charts.three_bet_range("BTN", "CO", 6), 3, level)
    cfg = _table(6, "BTN", 100)
    cfg.seats[0].hole = hole
    rec = _play(cfg, board, [("CO", "raise_to", 2.5), ("BTN", "raise_to", 7.5), ("CO", "call", None),
                             ("CO", "check", None)])
    return DrillSpot("threebet_ip", level, rec, "Hai 3-bettato dal bottone l'open del cutoff, che ha chiamato. "
                                                f"Flop {_cards(board)}: il cutoff fa check.")


def _cbet(rng: random.Random, level: int) -> DrillSpot:
    pos = rng.choice(("CO", "BTN"))
    hole, board = _deal_postflop(rng, charts.open_range(pos, 6), 3, level)
    cfg = _table(6, pos, 100)
    cfg.seats[0].hole = hole
    rec = _play(cfg, board, [(pos, "raise_to", 2.5), ("BB", "call", None), ("BB", "check", None)])
    return DrillSpot("cbet", level, rec, f"Hai aperto da {pos}, il big blind ha chiamato. "
                                         f"Flop {_cards(board)}: il big blind fa check.")


def _check_raise(rng: random.Random, level: int) -> DrillSpot:
    hole, board = _deal_postflop(rng, charts.call_range("BB", "BTN", 6), 3, level)
    cfg = _table(6, "BB", 100)
    cfg.seats[0].hole = hole
    rec = _play(cfg, board, [("BTN", "raise_to", 2.5), ("BB", "call", None), ("BB", "check", None),
                             ("BTN", "bet_pct", 0.33)])
    return DrillSpot("check_raise", level, rec, "Hai difeso il big blind contro il bottone. "
                                                f"Flop {_cards(board)}: fai check e il bottone punta il 33% del piatto.")


def _turn_barrel(rng: random.Random, level: int) -> DrillSpot:
    hole, board = _deal_postflop(rng, charts.open_range("BTN", 6), 4, level)
    cfg = _table(6, "BTN", 100)
    cfg.seats[0].hole = hole
    rec = _play(cfg, board, [
        ("BTN", "raise_to", 2.5), ("BB", "call", None),
        ("BB", "check", None), ("BTN", "bet_pct", 0.33), ("BB", "call", None),
        ("BB", "check", None)])
    return DrillSpot("turn_barrel", level, rec,
                     f"Hai aperto dal bottone e puntato il 33% al flop: il big blind ha chiamato. "
                     f"Board {_cards(board)}: il big blind fa check al turn.")


def _river_bluffcatch(rng: random.Random, level: int) -> DrillSpot:
    hole, board = _deal_postflop(rng, charts.call_range("BB", "BTN", 6), 5, level)
    cfg = _table(6, "BB", 100)
    cfg.seats[0].hole = hole
    rec = _play(cfg, board, [
        ("BTN", "raise_to", 2.5), ("BB", "call", None),
        ("BB", "check", None), ("BTN", "bet_pct", 0.33), ("BB", "call", None),
        ("BB", "check", None), ("BTN", "check", None),
        ("BB", "check", None), ("BTN", "bet_pct", 0.75)])
    return DrillSpot("river_bluffcatch", level, rec,
                     f"Big blind contro bottone. Hai chiamato una puntata del 33% al flop, turn check-check. "
                     f"Board {_cards(board)}: fai check al river e il bottone punta il 75% del piatto.")


def _value_bet(rng: random.Random, level: int) -> DrillSpot:
    lo = {1: 0.85, 2: 0.60, 3: 0.50}[level]
    hole, board = _deal_postflop(rng, charts.open_range("BTN", 6), 5, 2 if level < 3 else 3, lo)
    cfg = _table(6, "BTN", 100)
    cfg.seats[0].hole = hole
    rec = _play(cfg, board, [
        ("BTN", "raise_to", 2.5), ("BB", "call", None),
        ("BB", "check", None), ("BTN", "bet_pct", 0.33), ("BB", "call", None),
        ("BB", "check", None), ("BTN", "check", None),
        ("BB", "check", None)])
    return DrillSpot("value_bet", level, rec,
                     f"Hai aperto dal bottone e puntato il 33% al flop; turn check-check. "
                     f"Board {_cards(board)}: il big blind fa check al river.")


def _short_stack(rng: random.Random, level: int) -> DrillSpot:
    lo, hi = {1: (6, 9), 2: (9, 14), 3: (14, 20)}[level]
    stack = float(rng.randint(lo, hi))
    hole = _combo_from(rng, None, set())
    if rng.random() < 0.6:
        cfg = _table(6, "SB", stack)
        cfg.seats[0].hole = hole
        rec = _play(cfg, [], [])
        prompt = f"Stack effettivo {stack:g} BB. Tutti foldano fino a te in small blind: push o fold?"
    else:
        cfg = _table(6, "BB", stack)
        cfg.seats[0].hole = hole
        rec = _play(cfg, [], [("SB", "allin", None)])
        prompt = f"Stack effettivo {stack:g} BB. Tutti foldano, lo small blind va all-in. Tu sei in big blind."
    return DrillSpot("short_stack", level, rec, prompt, push_fold=True)


def _allin(rng: random.Random, level: int) -> DrillSpot:
    short = float(rng.randint(22, 35))
    if rng.random() < 0.5:
        opener = charts.open_range("CO", 6)
        hole = (0, 1)
        for _ in range(200):
            hole = _combo_from(rng, opener, set())
            pct = hand_percentile(*hole)
            if level == 2 or (level == 1 and (pct <= 0.04 or pct >= 0.15)) or (level == 3 and 0.03 <= pct <= 0.14):
                break
        cfg = _table(6, "CO", 100, {"BTN": short})
        cfg.seats[0].hole = hole
        rec = _play(cfg, [], [("CO", "raise_to", 2.5), ("BTN", "allin", None)])
        prompt = f"Apri dal cutoff a 2,5 BB; il bottone ({short:g} BB) va all-in e i blind foldano."
    else:
        hole, board = _deal_postflop(rng, charts.open_range("BTN", 6), 3, level)
        cfg = _table(6, "BTN", 100, {"BB": short})
        cfg.seats[0].hole = hole
        rec = _play(cfg, board, [("BTN", "raise_to", 2.5), ("BB", "call", None), ("BB", "check", None),
                                 ("BTN", "bet_pct", 0.5), ("BB", "allin", None)])
        prompt = (f"Apri dal bottone, il big blind ({short:g} BB) chiama. Flop {_cards(board)}: check, "
                  f"punti metà piatto e il big blind va all-in.")
    return DrillSpot("allin", level, rec, prompt)


DRILLS: dict[str, Drill] = {d.key: d for d in (
    Drill("bb_vs_btn", "Difesa del Big Blind contro BTN", 0, "Preflop",
          "Fold, call o 3-bet contro l'open del bottone. Riferimento: range indicativi EFFE.", "BB", "100 BB",
          _bb_vs_btn),
    Drill("threebet_ip", "3-bet pot in posizione", 1, "Flop",
          "Piatto 3-bettato, sei in posizione al flop dopo il check avversario.", "BTN", "100 BB", _threebet_ip),
    Drill("cbet", "Continuation bet", 1, "Flop",
          "Aggressore preflop contro il big blind: puntare o fare check, e con quale dimensione.", "CO / BTN",
          "100 BB", _cbet),
    Drill("check_raise", "Check-raise", 1, "Flop",
          "Fuori posizione contro una continuation bet piccola: fold, call o check-raise.", "BB", "100 BB",
          _check_raise),
    Drill("turn_barrel", "Seconda puntata al turn", 2, "Turn",
          "Dopo una continuation bet chiamata: puntare ancora al turn o fare check dietro.", "BTN", "100 BB",
          _turn_barrel),
    Drill("river_bluffcatch", "River bluff catching", 3, "River",
          "Chiamare o foldare al river contro una puntata grande. Riferimento: equilibrio approssimato "
          "dell'albero di river.", "BB", "100 BB", _river_bluffcatch),
    Drill("value_bet", "Value betting", 3, "River",
          "In posizione al river dopo il check avversario: value bet o check dietro.", "BTN", "100 BB", _value_bet),
    Drill("short_stack", "Decisioni con stack corti", 0, "Preflop",
          "Push o fold tra i blind con 6–20 BB. Riferimento: equilibrio del gioco push/fold.", "SB / BB",
          "6–20 BB", _short_stack),
    Drill("allin", "Situazioni all-in", 0, "All-in",
          "Chiamare o foldare davanti a un all-in: equity contro il range assegnato e pot odds.", "CO / BTN",
          "22–35 BB effettivi", _allin),
)}

STREET_NAMES = {0: "Preflop", 1: "Flop", 2: "Turn", 3: "River"}


def build_spot(key: str, level: int, rng: random.Random) -> DrillSpot:
    if key not in DRILLS:
        raise KeyError(f"Drill sconosciuto: {key}")
    if level not in (1, 2, 3):
        raise ValueError("Livello tra 1 e 3")
    spot = DRILLS[key].build(rng, level)
    assert spot.engine().street <= Street.RIVER
    return spot
