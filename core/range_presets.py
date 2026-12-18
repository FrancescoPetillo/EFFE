"""Library of indicative preflop ranges (100 BB cash game, no ante).

IMPORTANT: these ranges are **generic study starting points written for
EFFE**, not the output of a solver and not copied from any product.  They are
editable in the Range Lab.  Every number shown from them is labelled "chart".

Positions are mapped by their distance from the button, so a 6-max UTG and a
9-max LJ (both three seats before the button) share the same range.
"""

from __future__ import annotations

from .ranges import DEFAULT_POSITION_RANGES, Range, RangeError

SCENARIOS = ("open", "call", "3bet", "squeeze", "4bet", "bbdef")
SCENARIO_LABELS = {
    "open": "Open raise", "call": "Call vs open", "3bet": "3-bet vs open", "squeeze": "Squeeze (open + call)",
    "4bet": "4-bet vs 3-bet",
    "bbdef": "Difesa del big blind",
}

# open-raise (first in) by seats before the button
_OPEN = {
    6: "77+, AJs+, KQs, AQo+, KJs:50%, QJs:50%, JTs:50%, ATs:50%",
    5: "66+, ATs+, KJs+, QJs, JTs, AQo+, KTs:50%, T9s:50%",
    4: "66+, ATs+, A5s, KTs+, QTs+, JTs, T9s, AQo+, KQo:50%, AJo:50%",
    3: DEFAULT_POSITION_RANGES["UTG"],
    2: DEFAULT_POSITION_RANGES["MP"],
    1: DEFAULT_POSITION_RANGES["CO"],
    0: DEFAULT_POSITION_RANGES["BTN"],
    -1: DEFAULT_POSITION_RANGES["SB"],
}

_DISTANCE = {
    2: {"BTN": 0, "BB": None},
    3: {"BTN": 0, "SB": -1, "BB": None},
}
_NAMES_BY_DISTANCE = {6: "UTG (9-max)", 5: "UTG+1", 4: "UTG+2", 3: "LJ / UTG 6-max", 2: "HJ", 1: "CO",
                      0: "BTN", -1: "SB"}

# hero's reaction to an open: (opener group "early"/"late") -> (hero group) -> notation
_3BET = {
    ("early", "ip"): "QQ+, AKs, AKo:50%, JJ:50%, AQs:50%, A5s:50%",
    ("late", "ip"): "TT+, AQs+, AKo, A5s, A4s, 99:50%, KQs:50%, KJs:50%, AQo:50%, 76s:50%",
    ("early", "sb"): "QQ+, AKs, AKo, JJ:50%, AQs:50%, A5s:50%",
    ("late", "sb"): "88+, ATs+, KTs+, QJs, AJo+, KQo, A5s, A4s, JTs:50%, T9s:50%",
    ("early", "bb"): "QQ+, AKs, AKo:50%, JJ:50%, A5s:50%",
    ("late", "bb"): "TT+, AQs+, AKo, A5s, A4s, A3s, A2s, K9s:50%, AQo:50%, 87s:50%, 76s:50%",
}
_CALL = {
    ("early", "ip"): "TT-66, JJ:50%, AQs:50%, AJs, KQs, QJs, JTs, T9s, 98s",
    ("late", "ip"): "99:50%, 88-22, AJs, ATs, KQs:50%, KJs:50%, KTs, QJs, QTs, JTs, T9s, 98s, 87s, AQo:50%, KQo",
    ("early", "sb"): "",
    ("late", "sb"): "",
    ("early", "bb"): "JJ:50%, TT-22, AQs-A6s, A5s:50%, A4s-A2s, K9s+, Q9s+, J9s+, T8s+, 97s+, 86s+, 75s+, "
                     "65s, 54s, AQo-ATo, KJo+, QJo, AKo:50%",
    ("late", "bb"): "99-22, AJs-A6s, K2s+, Q4s+, J6s+, T6s+, 95s+, 85s+, 74s+, 64s+, 53s+, 43s, AJo-A2o, "
                    "K8o+, Q9o+, J9o+, T8o+, 98o, 87o, K9s:50%, AQo:50%, 87s:50%, 76s:50%",
}
# squeeze: re-raise after an open and at least one call (tighter value, a few suited blockers)
_SQUEEZE = {
    "ip": "JJ+, AKs, AKo, AQs, A5s:50%, TT:50%, KQs:50%",
    "sb": "JJ+, AKs, AKo, AQs, A5s:50%, A4s:50%, TT:50%",
    "bb": "JJ+, AKs, AKo, AQs, A5s, A4s:50%, TT:50%, KJs:50%",
}
_VS_3BET = {
    "4bet": {"ip": "KK+, AKs, QQ:50%, AKo:50%, A5s:50%", "oop": "KK+, AKs, QQ:50%, AKo:50%, A5s:50%"},
    "call": {"ip": "QQ:50%, JJ-88, AQs, AJs, KQs, JTs, QJs:50%, T9s:50%, AKo:50%",
             "oop": "QQ:50%, JJ-99, AQs, KQs, AKo:50%"},
}
_VS_4BET = {"5bet": "KK+, AKs, QQ:50%, AKo:50%", "call": "QQ:50%, JJ, AKo:50%, AQs:50%"}


def button_distance(position: str, n_players: int) -> int | None:
    """Seats before the button (BTN 0, CO 1 ...), ``-1`` for SB, ``None`` for BB."""
    from table.positions import position_names

    names = position_names(n_players)
    if position not in names:
        raise RangeError(f"Posizione {position} non presente a un tavolo da {n_players}")
    if position == "BB":
        return None
    if position == "SB":
        return -1
    return names.index("BTN") - names.index(position)


def opener_group(position: str, n_players: int) -> str:
    d = button_distance(position, n_players)
    return "late" if d is None or d <= 1 else "early"


def hero_group(position: str) -> str:
    return {"SB": "sb", "BB": "bb"}.get(position, "ip")


def open_range(position: str, n_players: int = 6) -> Range:
    d = button_distance(position, n_players)
    if d is None:
        return Range(name="BB (nessun open)")
    return Range.parse(_OPEN[min(d, 6)], name=f"Open {position}")


def three_bet_range(hero_position: str, opener_position: str, n_players: int = 6) -> Range:
    return Range.parse(_3BET[(opener_group(opener_position, n_players), hero_group(hero_position))],
                       name=f"3-bet {hero_position} vs {opener_position}")


def call_range(hero_position: str, opener_position: str, n_players: int = 6) -> Range:
    return Range.parse(_CALL[(opener_group(opener_position, n_players), hero_group(hero_position))],
                       name=f"Call {hero_position} vs {opener_position}")


def squeeze_range(hero_position: str) -> Range:
    return Range.parse(_SQUEEZE[hero_group(hero_position)], name=f"Squeeze {hero_position}")


def bb_defence_range(opener_position: str, n_players: int = 6) -> Range:
    """Union of the big blind's calling and 3-betting ranges (weights capped at 1)."""
    call = call_range("BB", opener_position, n_players)
    three = three_bet_range("BB", opener_position, n_players)
    out = Range(name=f"Difesa BB vs {opener_position}")
    for hc, w in list(call.items()) + list(three.items()):
        out.set(hc, min(1.0, out.weight(hc) + w))
    return out


def four_bet_range(in_position: bool = True) -> Range:
    return Range.parse(_VS_3BET["4bet"]["ip" if in_position else "oop"], name="4-bet vs 3-bet")


def call_3bet_range(in_position: bool = True) -> Range:
    return Range.parse(_VS_3BET["call"]["ip" if in_position else "oop"], name="Call vs 3-bet")


def five_bet_range() -> Range:
    return Range.parse(_VS_4BET["5bet"], name="5-bet / all-in vs 4-bet")


def call_4bet_range() -> Range:
    return Range.parse(_VS_4BET["call"], name="Call vs 4-bet")


def scenario_range(scenario: str, position: str, n_players: int = 6, versus: str | None = None) -> Range:
    """Range for the Range Lab: ``scenario`` in :data:`SCENARIOS`."""
    from table.positions import position_names

    names = position_names(n_players)
    if scenario == "open":
        return open_range(position, n_players)
    if versus is None or versus not in names:
        versus = next((p for p in ("CO", "BTN", names[0]) if p in names and p != position), names[0])
    if scenario == "call":
        return call_range(position, versus, n_players)
    if scenario == "3bet":
        return three_bet_range(position, versus, n_players)
    if scenario == "squeeze":
        return squeeze_range(position)
    if scenario == "4bet":
        return four_bet_range(position not in ("SB", "BB"))
    if scenario == "bbdef":
        return bb_defence_range(versus, n_players)
    raise RangeError(f"Scenario sconosciuto: {scenario}")


def action_frequencies(hand_class: str, raise_range: Range, call_range_: Range | None = None) -> dict[str, float]:
    """Chart frequencies of one hand: the range weight is the action frequency."""
    r = raise_range.weight(hand_class)
    c = min(call_range_.weight(hand_class), 1.0 - r) if call_range_ is not None else 0.0
    return {"raise": r, "call": c, "fold": max(0.0, 1.0 - r - c)}
