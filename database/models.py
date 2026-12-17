"""Plain dataclasses persisted by :mod:`database.db` (no ORM)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from core.cards import CardError, card_str, ensure_unique, parse_cards
from core.ranges import POSITIONS, hand_to_class

SOURCES = ("real", "simulated", "study")
SOURCE_LABELS = {"real": "Reale", "simulated": "Simulata", "study": "Studio"}


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


@dataclass
class Session:
    name: str
    big_blind: float = 1.0
    source: str = "study"
    started_at: str = field(default_factory=now_iso)
    ended_at: str | None = None
    notes: str = ""
    id: int | None = None

    def validate(self) -> None:
        if not self.name.strip():
            raise ValueError("Il nome della sessione è obbligatorio")
        if self.big_blind <= 0:
            raise ValueError("La big blind deve essere > 0")
        if self.source not in SOURCES:
            raise ValueError(f"Origine non valida: {self.source}")


@dataclass
class HandRecord:
    hole: list[int]
    board: list[int] = field(default_factory=list)
    position: str = ""
    stack: float | None = None
    big_blind: float = 1.0
    result: float | None = None      # net chips won/lost; None = not recorded
    source: str = "study"
    session_id: int | None = None
    played_at: str = field(default_factory=now_iso)
    notes: str = ""
    category: str = ""               # best-hand label at the recorded street
    id: int | None = None

    @property
    def hand_class(self) -> str:
        return hand_to_class(self.hole[0], self.hole[1]) if len(self.hole) == 2 else ""

    @property
    def hole_str(self) -> str:
        return " ".join(card_str(c) for c in self.hole)

    @property
    def board_str(self) -> str:
        return " ".join(card_str(c) for c in self.board)

    @property
    def result_bb(self) -> float | None:
        return None if self.result is None else self.result / self.big_blind

    def validate(self) -> None:
        if len(self.hole) != 2:
            raise CardError("Servono 2 hole cards")
        if len(self.board) not in (0, 3, 4, 5):
            raise CardError("Il board deve avere 0, 3, 4 o 5 carte")
        ensure_unique(list(self.hole) + list(self.board))
        if self.position and self.position not in POSITIONS:
            raise ValueError(f"Posizione non valida: {self.position}")
        if self.big_blind <= 0:
            raise ValueError("La big blind deve essere > 0")
        if self.stack is not None and self.stack < 0:
            raise ValueError("Lo stack non può essere negativo")
        if self.source not in SOURCES:
            raise ValueError(f"Origine non valida: {self.source}")

    @staticmethod
    def cards_from_text(text: str | None) -> list[int]:
        return parse_cards(text) if text else []
