"""Serializable hand record and import of a simple text notation."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime

from core.cards import CardError, card_str, parse_cards

from .actions import ActionType, Street
from .config import TableConfig, TableError
from .engine import HandEngine, IllegalAction
from .positions import ALL_POSITIONS

SOURCES = ("real", "manual", "simulated")
SOURCE_LABELS = {"real": "Reale importata", "manual": "Inserita a mano", "simulated": "Simulata"}


@dataclass
class HandRecord:
    config: TableConfig
    inputs: list[tuple[str, float | None]] = field(default_factory=list)
    board: list[int] = field(default_factory=list)
    winners: list[int] | None = None
    source: str = "manual"
    notes: str = ""
    played_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    id: int | None = None

    def validate(self) -> None:
        if self.source not in SOURCES:
            raise TableError(f"Origine non valida: {self.source}")
        self.engine()

    def engine(self, upto: int | None = None) -> HandEngine:
        return HandEngine.replay(self.config, self.inputs, self.board, upto)

    def to_dict(self) -> dict:
        return {"format": "effe-hand", "version": 1, "config": self.config.to_dict(),
                "inputs": [[k, a] for k, a in self.inputs], "board": [card_str(c) for c in self.board],
                "winners": self.winners, "source": self.source, "notes": self.notes,
                "played_at": self.played_at}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)

    @classmethod
    def from_dict(cls, d: dict) -> "HandRecord":
        if not isinstance(d, dict) or d.get("format") != "effe-hand":
            raise TableError("File mano non valido (formato atteso: effe-hand)")
        rec = cls(TableConfig.from_dict(d["config"]),
                  [(str(k), None if a is None else float(a)) for k, a in d.get("inputs", [])],
                  parse_cards(d.get("board", [])), d.get("winners"), d.get("source", "manual"),
                  d.get("notes", ""), d.get("played_at") or datetime.now().isoformat(timespec="seconds"))
        rec.validate()
        return rec

    @classmethod
    def from_json(cls, text: str) -> "HandRecord":
        try:
            return cls.from_dict(json.loads(text))
        except json.JSONDecodeError as exc:
            raise TableError(f"JSON non valido: {exc}") from None


# --------------------------------------------------------------------------- text notation
_HEADER = re.compile(r"^(preflop|pre-flop|flop|turn|river)\b[:\s]*(.*)$", re.I)
_ACTION = re.compile(r"^-?\s*([A-Za-z+0-9]+)\s*[:]\s*(.+)$")
_NUM = r"([0-9]+(?:[.,][0-9]+)?)"
_STREETS = {"preflop": Street.PREFLOP, "pre-flop": Street.PREFLOP, "flop": Street.FLOP,
            "turn": Street.TURN, "river": Street.RIVER}


def parse_text(text: str, source: str = "real") -> HandRecord:
    """Import a hand written in EFFE's text notation.

    ::

        players: 6          blinds: 0.5/1      ante: 0       stacks: 100
        hero: BTN AsKd
        stack UTG: 250      name UTG: Marco    cards BB: QhQs
        PREFLOP
        UTG: raise 2.5
        BTN: call
        BB: call
        FLOP Kh 7d 2c
        BB: check
        UTG: bet 33%
        BTN: call
        BB: fold
        winner: BTN

    ``raise X`` / ``bet X`` are street totals in table units; ``N%`` is a fraction
    of the pot; ``3-bet``/``4-bet``/``5-bet`` are accepted as ``raise``.  Players
    skipped between two lines fold (preflop, or when facing a bet) or check.
    """
    n, sb, bb, ante, bb_ante, stacks = 6, 0.5, 1.0, 0.0, 0.0, 100.0
    hero_pos, hero_cards = None, None
    per_stack: dict[str, float] = {}
    per_name: dict[str, str] = {}
    per_cards: dict[str, tuple[int, int]] = {}
    body: list[str] = []
    winners_pos: list[str] = []
    notes: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        low = line.lower()
        try:
            if low.startswith(("players", "giocatori")):
                n = int(re.search(r"\d+", line).group())
            elif low.startswith(("blinds", "blind", "bui")):
                m = re.search(_NUM + r"\s*/\s*" + _NUM, line)
                sb, bb = float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", "."))
            elif low.startswith("bb ante"):
                bb_ante = float(re.search(_NUM, line).group(1).replace(",", "."))
            elif low.startswith("ante"):
                ante = float(re.search(_NUM, line).group(1).replace(",", "."))
            elif low.startswith(("stacks", "stack:")):
                stacks = float(re.search(_NUM, line).group(1).replace(",", "."))
            elif low.startswith("stack "):
                m = re.match(r"stack\s+(\S+)\s*:\s*" + _NUM, line, re.I)
                per_stack[m.group(1).upper()] = float(m.group(2).replace(",", "."))
            elif low.startswith(("name ", "nome ")):
                m = re.match(r"\w+\s+(\S+)\s*:\s*(.+)$", line)
                per_name[m.group(1).upper()] = m.group(2).strip()
            elif low.startswith(("cards ", "carte ")):
                m = re.match(r"\w+\s+(\S+)\s*:\s*(.+)$", line)
                c = parse_cards(m.group(2))
                per_cards[m.group(1).upper()] = (c[0], c[1])
            elif low.startswith("hero"):
                parts = line.split(":", 1)[1].split()
                hero_pos = parts[0].upper()
                if len(parts) > 1:
                    c = parse_cards(" ".join(parts[1:]))
                    hero_cards = (c[0], c[1])
            elif low.startswith(("winner", "vincitore", "vince")):
                winners_pos = [w.upper() for w in re.split(r"[,\s]+", line.split(":", 1)[1].strip()) if w]
            elif low.startswith(("note", "notes")):
                notes.append(line.split(":", 1)[1].strip())
            else:
                body.append(line)
        except (AttributeError, IndexError, ValueError) as exc:
            if isinstance(exc, CardError):
                raise TableError(f"Riga non valida: {line!r} ({exc})") from None
            raise TableError(f"Riga non valida: {line!r}") from None

    cfg = TableConfig.default(n, stacks / bb if bb else 100, sb, bb, name="Mano importata")
    cfg.ante, cfg.bb_ante = ante, bb_ante
    for s in cfg.seats:
        s.stack = stacks
    cfg.hero_seat = 0
    if hero_pos:
        cfg.set_hero_position(hero_pos)
    positions = cfg.positions
    for i, s in enumerate(cfg.seats):
        s.name = positions[i]
    cfg.seats[cfg.hero_seat].name = "Hero"
    for pos, v in per_stack.items():
        cfg.seats[_seat(cfg, pos)].stack = v
    for pos, v in per_name.items():
        cfg.seats[_seat(cfg, pos)].name = v
    for pos, v in per_cards.items():
        cfg.seats[_seat(cfg, pos)].hole = v
    if hero_cards:
        cfg.seats[cfg.hero_seat].hole = hero_cards
    try:
        cfg.validate()
        eng = HandEngine(cfg)
    except CardError as exc:
        raise TableError(str(exc)) from None
    board: list[int] = []
    for line in body:
        h = _HEADER.match(line)
        if h:
            street = _STREETS[h.group(1).lower()]
            cards_txt = h.group(2).strip(" []()")
            if cards_txt:
                try:
                    cards = parse_cards(cards_txt)
                except CardError as exc:
                    raise TableError(f"Carte del board non valide: {line!r} ({exc})") from None
                board = (board + cards) if len(cards) + len(board) <= street.board_cards else cards
                board = board[: street.board_cards]
            _advance_to(eng, street)
            continue
        m = _ACTION.match(line)
        if not m:
            raise TableError(f"Riga non riconosciuta: {line!r}")
        pos = m.group(1).upper()
        seat = _seat(cfg, pos)
        _skip_to(eng, seat, line)
        kind, amount = _parse_action(eng, m.group(2).strip().lower(), line)
        try:
            eng.act(kind, amount)
        except IllegalAction as exc:
            raise TableError(f"{line!r}: {exc}") from None
    try:
        from core.cards import ensure_unique
        ensure_unique(board + [c for s in cfg.seats if s.hole for c in s.hole])
    except CardError as exc:
        raise TableError(str(exc)) from None
    winners = [_seat(cfg, w) for w in winners_pos] or None
    rec = HandRecord(cfg, list(eng.inputs), board, winners, source, " ".join(notes))
    rec.validate()
    return rec


def _seat(cfg: TableConfig, pos: str) -> int:
    pos = {"BU": "BTN", "BUTTON": "BTN", "D": "BTN", "MP": "HJ", "EP": "UTG"}.get(pos, pos)
    if pos == "HERO":
        return cfg.hero_seat
    if pos not in ALL_POSITIONS or pos not in cfg.positions:
        raise TableError(f"Posizione {pos} non presente a un tavolo da {cfg.n_players}")
    return cfg.positions.index(pos)


def _skip_to(eng: HandEngine, seat: int, line: str) -> None:
    guard = 0
    while eng.to_act is not None and eng.to_act != seat:
        if eng.players[seat].folded:
            raise TableError(f"{line!r}: {eng.players[seat].position} ha già foldato")
        lg = eng.legal()
        eng.act(ActionType.CHECK if lg.can_check and eng.street != Street.PREFLOP else ActionType.FOLD)
        guard += 1
        if guard > 40:
            break
    if eng.to_act != seat:
        raise TableError(f"{line!r}: non tocca a {eng.players[seat].position}")


def _advance_to(eng: HandEngine, street: Street) -> None:
    guard = 0
    while not eng.complete and eng.street < street and eng.to_act is not None and guard < 40:
        lg = eng.legal()
        eng.act(ActionType.CHECK if lg.can_check else ActionType.FOLD)
        guard += 1
    if not eng.complete and eng.street != street:
        raise TableError(f"Impossibile arrivare al {street.label}: azioni mancanti")


def _parse_action(eng: HandEngine, text: str, line: str) -> tuple[ActionType, float | None]:
    word = text.split()[0].rstrip(".,;")
    rest = text[len(word):]
    if word in ("fold", "folds", "passa"):
        return ActionType.FOLD, None
    if word in ("check", "checks", "x"):
        return ActionType.CHECK, None
    if word in ("call", "calls", "chiama", "limp"):
        return ActionType.CALL, None
    if word in ("allin", "all-in", "shove", "jam") or "all-in" in text or "all in" in text and word == "all":
        return ActionType.ALL_IN, None
    if word in ("bet", "bets", "punta", "raise", "raises", "rilancia", "3-bet", "3bet", "4-bet", "4bet",
                "5-bet", "5bet", "open", "cbet", "c-bet"):
        pct = re.search(_NUM + r"\s*%", rest)
        if pct:
            return ActionType.BET, eng.size_for_fraction(float(pct.group(1).replace(",", ".")) / 100)
        if "pot" in rest and not re.search(_NUM, rest):
            return ActionType.BET, eng.size_for_fraction(1.0)
        num = re.search(_NUM, rest)
        if not num:
            raise TableError(f"{line!r}: manca l'importo")
        return ActionType.BET, float(num.group(1).replace(",", "."))
    raise TableError(f"{line!r}: azione non riconosciuta")
