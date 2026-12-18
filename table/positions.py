"""Position names for 2 to 9 players.

Names are listed in **preflop action order** (first to act ... big blind).
Heads-up the button posts the small blind and acts first preflop.
"""

from __future__ import annotations

ALL_POSITIONS = ("UTG", "UTG+1", "UTG+2", "LJ", "HJ", "CO", "BTN", "SB", "BB")

_EARLY = {
    2: (), 3: (), 4: ("CO",), 5: ("HJ", "CO"), 6: ("UTG", "HJ", "CO"),
    7: ("UTG", "LJ", "HJ", "CO"), 8: ("UTG", "UTG+1", "LJ", "HJ", "CO"),
    9: ("UTG", "UTG+1", "UTG+2", "LJ", "HJ", "CO"),
}

FORMATS = {2: "Heads-up", 3: "3-max", 4: "4-max", 5: "5-max", 6: "6-max", 7: "7-max", 8: "8-max",
           9: "9-max (full ring)"}


def position_names(n_players: int) -> tuple[str, ...]:
    """Positions for ``n_players`` in preflop action order."""
    if n_players not in _EARLY:
        raise ValueError(f"Numero di giocatori non supportato: {n_players} (2–9)")
    if n_players == 2:
        return ("BTN", "BB")
    return _EARLY[n_players] + ("BTN", "SB", "BB")


def positions_for_seats(n_players: int, dealer_seat: int) -> list[str]:
    """Position of every seat (index 0..n-1, clockwise) given the dealer seat."""
    if not 0 <= dealer_seat < n_players:
        raise ValueError("Dealer fuori dal tavolo")
    names = position_names(n_players)
    out = [""] * n_players
    if n_players == 2:
        out[dealer_seat] = "BTN"
        out[(dealer_seat + 1) % 2] = "BB"
        return out
    # names[-3] is BTN: seat order clockwise from the dealer is BTN, SB, BB, then early seats
    clockwise = ("BTN", "SB", "BB") + names[:-3]
    for k, name in enumerate(clockwise):
        out[(dealer_seat + k) % n_players] = name
    return out


def preflop_order(n_players: int, dealer_seat: int) -> list[int]:
    """Seats in preflop action order (first to act first)."""
    pos = positions_for_seats(n_players, dealer_seat)
    return [pos.index(name) for name in position_names(n_players)]


def postflop_order(n_players: int, dealer_seat: int) -> list[int]:
    """Seats in postflop action order: first seat left of the dealer ... dealer."""
    return [(dealer_seat + k) % n_players for k in range(1, n_players + 1)]


def blind_seats(n_players: int, dealer_seat: int) -> tuple[int, int]:
    """``(small blind seat, big blind seat)``."""
    if n_players == 2:
        return dealer_seat, (dealer_seat + 1) % 2
    return (dealer_seat + 1) % n_players, (dealer_seat + 2) % n_players


def is_in_position(n_players: int, dealer_seat: int, seat: int, versus: int) -> bool:
    """True when ``seat`` acts after ``versus`` on postflop streets."""
    order = postflop_order(n_players, dealer_seat)
    return order.index(seat) > order.index(versus)
