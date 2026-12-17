"""Card primitives for EFFE.

A card is represented internally as an ``int`` in ``0..51``::

    card = rank_index * 4 + suit_index

where ``rank_index`` is ``0`` for a deuce and ``12`` for an ace, and
``suit_index`` follows :data:`SUITS` (``c, d, h, s``).  Integers keep the
evaluator and the probability engine fast; the :class:`Card` dataclass offers
a friendly, immutable view for the UI and for tests.

This module has no third-party dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

RANKS = "23456789TJQKA"
SUITS = "cdhs"

RANK_NAMES = {
    "2": "Two", "3": "Three", "4": "Four", "5": "Five", "6": "Six",
    "7": "Seven", "8": "Eight", "9": "Nine", "T": "Ten", "J": "Jack",
    "Q": "Queen", "K": "King", "A": "Ace",
}
RANK_PLURALS = {
    "2": "Twos", "3": "Threes", "4": "Fours", "5": "Fives", "6": "Sixes",
    "7": "Sevens", "8": "Eights", "9": "Nines", "T": "Tens", "J": "Jacks",
    "Q": "Queens", "K": "Kings", "A": "Aces",
}
SUIT_NAMES = {"c": "Clubs", "d": "Diamonds", "h": "Hearts", "s": "Spades"}
SUIT_SYMBOLS = {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}

_SUIT_ALIASES = {
    "c": "c", "d": "d", "h": "h", "s": "s",
    "♣": "c", "♧": "c",
    "♦": "d", "♢": "d",
    "♥": "h", "♡": "h",
    "♠": "s", "♤": "s",
}
_RANK_ALIASES = {r: r for r in RANKS}
_RANK_ALIASES.update({"10": "T", "t": "T", "j": "J", "q": "Q", "k": "K", "a": "A"})

FULL_DECK: tuple[int, ...] = tuple(range(52))


class CardError(ValueError):
    """Raised for malformed, unknown or duplicated cards."""


def make_card(rank: str, suit: str) -> int:
    """Build a card int from a rank char (``2..A``) and a suit char (``cdhs``)."""
    r = _RANK_ALIASES.get(rank, _RANK_ALIASES.get(rank.upper() if rank else rank))
    s = _SUIT_ALIASES.get(suit.lower() if suit else suit, _SUIT_ALIASES.get(suit))
    if r is None:
        raise CardError(f"Rank non valido: {rank!r}")
    if s is None:
        raise CardError(f"Seme non valido: {suit!r}")
    return RANKS.index(r) * 4 + SUITS.index(s)


def parse_card(text: str) -> int:
    """Parse a single card such as ``"As"``, ``"td"``, ``"10h"`` or ``"K♠"``."""
    if not isinstance(text, str):
        raise CardError(f"Carta non valida: {text!r}")
    t = text.strip()
    if len(t) < 2:
        raise CardError(f"Carta non valida: {text!r}")
    return make_card(t[:-1], t[-1])


def parse_cards(text: str | Iterable[str] | Iterable[int]) -> list[int]:
    """Parse a list of cards.

    Accepts a string (``"AsKd"``, ``"As Kd"``, ``"As,Kd"``), an iterable of card
    strings or an iterable of card ints.  Duplicates raise :class:`CardError`.
    """
    if isinstance(text, str):
        cleaned = text.replace(",", " ").split()
        tokens: list[str] = []
        for chunk in cleaned:
            tokens.extend(_split_compact(chunk))
        cards = [parse_card(tok) for tok in tokens]
    else:
        cards = []
        for item in text:
            if isinstance(item, int):
                cards.append(validate_card(item))
            else:
                cards.append(parse_card(item))
    ensure_unique(cards)
    return cards


def _split_compact(chunk: str) -> list[str]:
    """Split ``"AsKd10h"`` into ``["As", "Kd", "10h"]``."""
    out: list[str] = []
    i = 0
    while i < len(chunk):
        if chunk.startswith("10", i):
            out.append(chunk[i:i + 3])
            i += 3
        else:
            out.append(chunk[i:i + 2])
            i += 2
    return out


def validate_card(card: int) -> int:
    if not isinstance(card, int) or isinstance(card, bool) or not 0 <= card < 52:
        raise CardError(f"Carta non valida: {card!r}")
    return card


def ensure_unique(cards: Sequence[int]) -> None:
    """Raise :class:`CardError` listing every card that appears more than once."""
    seen: set[int] = set()
    dupes: list[int] = []
    for c in cards:
        validate_card(c)
        if c in seen and c not in dupes:
            dupes.append(c)
        seen.add(c)
    if dupes:
        raise CardError("Carte duplicate: " + ", ".join(card_str(c) for c in dupes))


def rank_of(card: int) -> int:
    return card >> 2


def suit_of(card: int) -> int:
    return card & 3


def card_str(card: int) -> str:
    return RANKS[card >> 2] + SUITS[card & 3]


def cards_str(cards: Iterable[int], sep: str = " ") -> str:
    return sep.join(card_str(c) for c in cards)


def card_pretty(card: int) -> str:
    """Rank + unicode suit symbol, e.g. ``A♠``."""
    return RANKS[card >> 2] + SUIT_SYMBOLS[SUITS[card & 3]]


def is_red(card: int) -> bool:
    return SUITS[card & 3] in "dh"


@dataclass(frozen=True, order=True)
class Card:
    """Immutable, ordered view of a card (ordered by rank, then suit)."""

    value: int

    def __post_init__(self) -> None:
        validate_card(self.value)

    @classmethod
    def parse(cls, text: str) -> "Card":
        return cls(parse_card(text))

    @property
    def rank(self) -> str:
        return RANKS[self.value >> 2]

    @property
    def suit(self) -> str:
        return SUITS[self.value & 3]

    @property
    def rank_index(self) -> int:
        return self.value >> 2

    @property
    def pretty(self) -> str:
        return card_pretty(self.value)

    @property
    def name(self) -> str:
        return f"{RANK_NAMES[self.rank]} of {SUIT_NAMES[self.suit]}"

    def __int__(self) -> int:
        return self.value

    def __str__(self) -> str:
        return card_str(self.value)
