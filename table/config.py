"""Table configuration: seats, blinds, antes, stacks, presets."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .positions import FORMATS, blind_seats, position_names, positions_for_seats


class TableError(ValueError):
    pass


@dataclass
class SeatConfig:
    name: str
    stack: float
    hole: tuple[int, int] | None = None
    sitting_out: bool = False

    def to_dict(self) -> dict:
        return {"name": self.name, "stack": self.stack, "hole": list(self.hole) if self.hole else None,
                "sitting_out": self.sitting_out}

    @classmethod
    def from_dict(cls, d: dict) -> "SeatConfig":
        hole = d.get("hole")
        return cls(str(d.get("name", "")), float(d.get("stack", 0)), tuple(hole) if hole else None,
                   bool(d.get("sitting_out", False)))


@dataclass
class TableConfig:
    """Everything needed to start a hand.  Amounts share one unit (``currency``)."""

    name: str = "Tavolo studio"
    seats: list[SeatConfig] = field(default_factory=list)
    small_blind: float = 0.5
    big_blind: float = 1.0
    ante: float = 0.0             # classic ante paid by every player
    bb_ante: float = 0.0          # big-blind ante: paid once by the big blind (dead money)
    dealer_seat: int = 0
    hero_seat: int = 0
    currency: str = "BB"

    @classmethod
    def default(cls, n_players: int = 6, stack_bb: float = 100.0, small_blind: float = 0.5,
                big_blind: float = 1.0, hero_position: str = "BTN", name: str = "Tavolo studio") -> "TableConfig":
        names = position_names(n_players)
        if hero_position not in names:
            hero_position = names[0]
        cfg = cls(name=name, small_blind=small_blind, big_blind=big_blind,
                  seats=[SeatConfig(f"Giocatore {i + 1}", stack_bb * big_blind) for i in range(n_players)])
        cfg.dealer_seat = n_players - 3 if n_players > 2 else 0
        cfg.set_hero_position(hero_position)
        return cfg

    # ------------------------------------------------------------ validation
    def validate(self) -> None:
        n = len(self.seats)
        if not 2 <= n <= 9:
            raise TableError("Il tavolo deve avere da 2 a 9 giocatori")
        if self.big_blind <= 0:
            raise TableError("La big blind deve essere > 0")
        if not 0 <= self.small_blind <= self.big_blind:
            raise TableError("La small blind deve essere tra 0 e la big blind")
        if self.ante < 0 or self.bb_ante < 0:
            raise TableError("L'ante non può essere negativo")
        if self.ante > 0 and self.bb_ante > 0:
            raise TableError("Scegli ante classico oppure big blind ante, non entrambi")
        if not 0 <= self.dealer_seat < n or not 0 <= self.hero_seat < n:
            raise TableError("Dealer o hero fuori dal tavolo")
        seen: set[int] = set()
        for i, s in enumerate(self.seats):
            if s.stack <= 0:
                raise TableError(f"Lo stack di {s.name or 'posto ' + str(i + 1)} deve essere > 0")
            if s.hole:
                if len(s.hole) != 2 or len(set(s.hole)) != 2:
                    raise TableError(f"Carte non valide per {s.name}")
                for c in s.hole:
                    if c in seen:
                        raise TableError("La stessa carta è assegnata a due giocatori")
                    seen.add(c)
        names = [s.name for s in self.seats]
        if len(set(names)) != len(names):
            raise TableError("I nomi dei giocatori devono essere diversi")

    # ------------------------------------------------------------ derived
    @property
    def n_players(self) -> int:
        return len(self.seats)

    @property
    def format_label(self) -> str:
        return FORMATS.get(self.n_players, f"{self.n_players} giocatori")

    @property
    def positions(self) -> list[str]:
        return positions_for_seats(self.n_players, self.dealer_seat)

    @property
    def hero_position(self) -> str:
        return self.positions[self.hero_seat]

    def set_hero_position(self, position: str) -> None:
        """Move the dealer button so that the hero seat gets ``position``."""
        n = self.n_players
        for d in range(n):
            if positions_for_seats(n, d)[self.hero_seat] == position:
                self.dealer_seat = d
                return
        raise TableError(f"Posizione {position} non disponibile con {n} giocatori")

    def seat_of(self, position: str) -> int:
        return self.positions.index(position)

    @property
    def blind_level(self) -> str:
        def f(x: float) -> str:
            return f"{x:g}"
        s = f"{f(self.small_blind)}/{f(self.big_blind)}"
        if self.ante:
            s += f" ante {f(self.ante)}"
        if self.bb_ante:
            s += f" BB ante {f(self.bb_ante)}"
        return s

    @property
    def initial_pot(self) -> float:
        """Blinds and antes posted before the first action (capped by stacks)."""
        n = self.n_players
        sb, bb = blind_seats(n, self.dealer_seat)
        pot = 0.0
        left = [s.stack for s in self.seats]
        if self.ante:
            for i in range(n):
                a = min(self.ante, left[i])
                left[i] -= a
                pot += a
        if self.bb_ante:
            a = min(self.bb_ante, left[bb])
            left[bb] -= a
            pot += a
        pot += min(self.small_blind, left[sb]) + min(self.big_blind, left[bb])
        return pot

    def stack_bb(self, seat: int) -> float:
        return self.seats[seat].stack / self.big_blind

    def effective_stack(self, seat: int | None = None) -> float:
        """``min(own stack, largest opposing stack)`` for ``seat`` (hero by default)."""
        seat = self.hero_seat if seat is None else seat
        others = [s.stack for i, s in enumerate(self.seats) if i != seat]
        return min(self.seats[seat].stack, max(others))

    def summary(self) -> dict:
        eff = self.effective_stack()
        pot = self.initial_pot
        return {
            "format": self.format_label, "blind_level": self.blind_level, "initial_pot": pot,
            "initial_pot_bb": pot / self.big_blind, "effective_stack": eff,
            "effective_stack_bb": eff / self.big_blind, "spr": eff / pot if pot else None,
            "hero_position": self.hero_position,
        }

    def rotate_dealer(self) -> None:
        self.dealer_seat = (self.dealer_seat + 1) % self.n_players

    def resize(self, n_players: int) -> None:
        if not 2 <= n_players <= 9:
            raise TableError("Il tavolo deve avere da 2 a 9 giocatori")
        base = self.seats[0].stack if self.seats else 100 * self.big_blind
        used = {s.name for s in self.seats}
        while len(self.seats) < n_players:
            k = len(self.seats) + 1
            name = f"Giocatore {k}"
            while name in used:
                k += 1
                name = f"Giocatore {k}"
            used.add(name)
            self.seats.append(SeatConfig(name, base))
        del self.seats[n_players:]
        self.dealer_seat %= n_players
        self.hero_seat = min(self.hero_seat, n_players - 1)

    # ------------------------------------------------------------ persistence
    def to_dict(self) -> dict:
        return {"format": "effe-table", "version": 1, "name": self.name,
                "seats": [s.to_dict() for s in self.seats], "small_blind": self.small_blind,
                "big_blind": self.big_blind, "ante": self.ante, "bb_ante": self.bb_ante,
                "dealer_seat": self.dealer_seat, "hero_seat": self.hero_seat, "currency": self.currency}

    @classmethod
    def from_dict(cls, d: dict) -> "TableConfig":
        if not isinstance(d, dict) or "seats" not in d:
            raise TableError("Configurazione tavolo non valida")
        cfg = cls(name=str(d.get("name", "Tavolo")), seats=[SeatConfig.from_dict(s) for s in d["seats"]],
                  small_blind=float(d.get("small_blind", 0.5)), big_blind=float(d.get("big_blind", 1.0)),
                  ante=float(d.get("ante", 0.0)), bb_ante=float(d.get("bb_ante", 0.0)),
                  dealer_seat=int(d.get("dealer_seat", 0)), hero_seat=int(d.get("hero_seat", 0)),
                  currency=str(d.get("currency", "BB")))
        cfg.validate()
        return cfg

    def copy(self) -> "TableConfig":
        return TableConfig.from_dict(self.to_dict())


class PresetStore:
    """Named table presets saved as one JSON file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _load(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def names(self) -> list[str]:
        return sorted(self._load())

    def save(self, cfg: TableConfig, name: str | None = None) -> None:
        cfg.validate()
        data = self._load()
        d = cfg.to_dict()
        for s in d["seats"]:
            s["hole"] = None          # presets never store cards
        data[name or cfg.name] = d
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def load(self, name: str) -> TableConfig:
        data = self._load()
        if name not in data:
            raise TableError(f"Preset non trovato: {name}")
        return TableConfig.from_dict(data[name])

    def delete(self, name: str) -> None:
        data = self._load()
        if data.pop(name, None) is not None:
            self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
