"""A standard 52-card deck with dead-card removal and reproducible shuffling."""

from __future__ import annotations

import random
from typing import Iterable

from .cards import FULL_DECK, CardError, ensure_unique, validate_card


class Deck:
    """52-card deck.  ``dead`` cards (already dealt/known) are excluded.

    Shuffling uses :class:`random.Random` seeded explicitly, so every
    simulation can be reproduced from its seed.
    """

    def __init__(self, dead: Iterable[int] = (), seed: int | None = None) -> None:
        dead_list = list(dead)
        ensure_unique(dead_list)
        self._dead = frozenset(dead_list)
        self._cards = [c for c in FULL_DECK if c not in self._dead]
        self._rng = random.Random(seed)

    @property
    def remaining(self) -> list[int]:
        return list(self._cards)

    def __len__(self) -> int:
        return len(self._cards)

    def __contains__(self, card: int) -> bool:
        return card in self._cards

    def shuffle(self) -> None:
        self._rng.shuffle(self._cards)

    def remove(self, card: int) -> None:
        validate_card(card)
        try:
            self._cards.remove(card)
        except ValueError:
            raise CardError("Carta non presente nel mazzo") from None

    def draw(self, n: int = 1) -> list[int]:
        if n < 0 or n > len(self._cards):
            raise CardError(f"Impossibile pescare {n} carte da un mazzo di {len(self._cards)}")
        drawn, self._cards = self._cards[:n], self._cards[n:]
        return drawn
