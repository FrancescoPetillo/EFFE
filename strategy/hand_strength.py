"""Descriptive strength of the hero's hand on the current board (exact, rule based)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from typing import Sequence

from core.board_analyzer import BoardTexture, analyze_board
from core.cards import FULL_DECK, RANKS, SUIT_SYMBOLS, SUITS, CardError, card_pretty, ensure_unique
from core.evaluator import _STRAIGHT, HandAnalysis, HandCategory, analyze, evaluate, score_category
from core.outs import OutsResult, compute_outs
from core.preflop import hand_percentile
from core.ranges import hand_to_class

CATEGORY_IT = {
    HandCategory.HIGH_CARD: "Carta alta", HandCategory.ONE_PAIR: "Coppia", HandCategory.TWO_PAIR: "Doppia coppia",
    HandCategory.THREE_OF_A_KIND: "Tris", HandCategory.STRAIGHT: "Scala", HandCategory.FLUSH: "Colore",
    HandCategory.FULL_HOUSE: "Full", HandCategory.FOUR_OF_A_KIND: "Poker",
    HandCategory.STRAIGHT_FLUSH: "Scala colore", HandCategory.ROYAL_FLUSH: "Scala reale",
}


@dataclass
class HandStrength:
    street: str
    hand_class: str
    category: HandCategory | None = None
    category_label: str = ""
    description: str = ""
    best_five: tuple[int, ...] = ()
    kickers: tuple[int, ...] = ()
    pair_type: str = ""                       # top pair, overpair, set ...
    draws: list[str] = field(default_factory=list)
    backdoors: list[str] = field(default_factory=list)
    outs: int | None = None
    out_cards: list[int] = field(default_factory=list)
    p_next: float | None = None
    p_river: float | None = None
    blockers: list[str] = field(default_factory=list)
    beats_random: float | None = None         # share of all other holdings this hand beats right now
    ties_random: float | None = None
    better_combos: int | None = None          # holdings that beat the hero right now
    is_nuts: bool = False
    nut_combos: int | None = None             # nut combos available to an opponent (hero cards removed)
    nut_combos_blocked: int | None = None     # ... that the hero's cards remove
    texture: BoardTexture | None = None
    preflop_percentile: float | None = None
    analysis: HandAnalysis | None = None
    outs_result: OutsResult | None = None

    @property
    def title(self) -> str:
        if self.category is None:
            return f"{self.hand_class} · top {self.preflop_percentile:.0%}" if self.preflop_percentile is not None \
                else self.hand_class
        return self.pair_type or self.category_label


def _mask(ranks) -> int:
    m = 0
    for r in ranks:
        m |= 1 << r
    return m


def _straight_draws(hole: Sequence[int], board: Sequence[int]) -> tuple[list[int], str]:
    """Ranks completing a straight that uses a hole card, and the draw's name."""
    all_mask = _mask(c >> 2 for c in list(hole) + list(board))
    board_mask = _mask(c >> 2 for c in board)
    if _STRAIGHT[all_mask]:
        return [], ""
    hits = []
    for r in range(13):
        if all_mask >> r & 1:
            continue
        st = _STRAIGHT[all_mask | 1 << r]
        if st and st > _STRAIGHT[board_mask | 1 << r]:
            hits.append(r)
    if not hits:
        return [], ""
    if len(hits) == 1:
        return hits, "Gutshot (scala a incastro)"
    if len(hits) == 2 and hits[1] - hits[0] == 5:
        return hits, "Scala bilaterale (OESD)"
    return hits, "Doppio incastro (double gutshot)"


def _pair_type(hole: Sequence[int], board: Sequence[int], cat: HandCategory) -> str:
    hr = sorted((c >> 2 for c in hole), reverse=True)
    br = sorted((c >> 2 for c in board), reverse=True)
    bc = Counter(br)
    if cat == HandCategory.ONE_PAIR:
        if hr[0] == hr[1]:
            if hr[0] > br[0]:
                return "Overpair"
            return "Coppia in mano sotto il board" if hr[0] < br[-1] else "Coppia in mano (underpair)"
        for r in hr:
            if r in bc:
                distinct = sorted(set(br), reverse=True)
                pos = distinct.index(r)
                return ("Top pair", "Seconda coppia", "Terza coppia")[pos] if pos < 3 else "Coppia bassa"
        return "Coppia sul board"
    if cat == HandCategory.THREE_OF_A_KIND:
        if hr[0] == hr[1]:
            return "Set"
        return "Trips" if any(bc.get(r, 0) == 2 for r in hr) else "Tris sul board"
    if cat == HandCategory.TWO_PAIR:
        used = sum(1 for r in set(hr) if r in bc)
        if hr[0] != hr[1] and used == 2:
            return "Doppia coppia (entrambe le carte)"
        return "Doppia coppia"
    return ""


def analyze_strength(hole: Sequence[int], board: Sequence[int] = ()) -> HandStrength:
    hole, board = list(hole), list(board)
    if len(hole) != 2:
        raise CardError("Servono le 2 carte della mano")
    if len(board) not in (0, 3, 4, 5):
        raise CardError("Il board deve avere 0, 3, 4 o 5 carte")
    ensure_unique(hole + board)
    hc = hand_to_class(hole[0], hole[1])
    if not board:
        return HandStrength("preflop", hc, preflop_percentile=hand_percentile(hole[0], hole[1]))

    street = {3: "flop", 4: "turn", 5: "river"}[len(board)]
    an = analyze(hole, board)
    cat = an.category
    hs = HandStrength(street, hc, cat, CATEGORY_IT[cat], an.description, an.best_five, an.kickers,
                      _pair_type(hole, board, cat), analysis=an, texture=analyze_board(board))

    # ---- rank among every possible holding (exact enumeration)
    known = set(hole + board)
    unseen = [c for c in FULL_DECK if c not in known]
    mine = an.score
    better = tied = total = 0
    for a, b in combinations(unseen, 2):
        s = evaluate((a, b, *board))
        total += 1
        if s > mine:
            better += 1
        elif s == mine:
            tied += 1
    hs.better_combos = better
    hs.beats_random = (total - better - tied) / total
    hs.ties_random = tied / total
    hs.is_nuts = better == 0

    # ---- nut combos and how many the hero blocks
    deck_no_board = [c for c in FULL_DECK if c not in board]
    best = -1
    nuts: list[tuple[int, int]] = []
    for a, b in combinations(deck_no_board, 2):
        s = evaluate((a, b, *board))
        if s > best:
            best, nuts = s, [(a, b)]
        elif s == best:
            nuts.append((a, b))
    blocked = sum(1 for a, b in nuts if a in hole or b in hole)
    hs.nut_combos = len(nuts) - blocked
    hs.nut_combos_blocked = blocked
    if blocked and not hs.is_nuts:
        hs.blockers.append(f"Blocchi {blocked} delle {len(nuts)} combo di nuts "
                           f"({CATEGORY_IT[score_category(best)].lower()})")
    suits = Counter(c & 3 for c in board)
    for s, n in suits.items():
        if n >= 2:
            ace = 12 * 4 + s
            top = max((c for c in range(51, -1, -1) if c & 3 == s and c not in board), default=None)
            if ace in hole or (top in hole and top is not None):
                held = ace if ace in hole else top
                what = "il colore nuts" if n >= 3 else "il progetto di colore nuts"
                if not (cat >= HandCategory.FLUSH and n >= 3):
                    hs.blockers.append(f"{card_pretty(held)} blocca {what} a {SUIT_SYMBOLS[SUITS[s]]}")
    if hs.texture.pairing == "unpaired":
        top_rank = max(c >> 2 for c in board)
        if any(c >> 2 == top_rank for c in hole) and cat <= HandCategory.TWO_PAIR:
            hs.blockers.append(f"Blocchi top set e top pair ({RANKS[top_rank]})")

    if len(board) == 5:
        return hs

    # ---- draws
    all_cards = hole + board
    sc = Counter(c & 3 for c in all_cards)
    flush_outs = 0
    for s, n in sc.items():
        mine_s = [c for c in hole if c & 3 == s]
        if not mine_s or cat >= HandCategory.FLUSH:
            continue
        if n == 4:
            high = max(c for c in range(51, -1, -1) if c & 3 == s and c not in board)
            nut = high in hole
            hs.draws.append("Progetto di colore" + (" nuts" if nut else "") + f" a {SUIT_SYMBOLS[SUITS[s]]}")
            flush_outs = 9
        elif n == 3 and len(board) == 3:
            hs.backdoors.append(f"Backdoor colore a {SUIT_SYMBOLS[SUITS[s]]}"
                                + (" (2 carte in mano)" if len(mine_s) == 2 else ""))
    hits, name = _straight_draws(hole, board)
    if name and cat < HandCategory.STRAIGHT:
        hs.draws.append(f"{name}: {len(hits) * 4} outs ({', '.join(RANKS[r] for r in hits)})")
    elif len(board) == 3 and cat < HandCategory.STRAIGHT:
        ranks = {c >> 2 for c in all_cards}
        hr = {c >> 2 for c in hole}
        lows = ranks | ({-1} if 12 in ranks else set())
        hlow = hr | ({-1} if 12 in hr else set())
        if any(len(lows & set(range(lo, lo + 5))) >= 3 and hlow & set(range(lo, lo + 5)) for lo in range(-1, 9)):
            hs.backdoors.append("Backdoor scala")
    if flush_outs and name:
        hs.draws.insert(0, "Combo draw (colore + scala)")
    if cat == HandCategory.HIGH_CARD:
        over = sum(1 for c in hole if c >> 2 > max(b >> 2 for b in board))
        if over:
            hs.draws.append(f"{over} overcard{'s' if over > 1 else ''}")
    out = compute_outs(hole, board)
    hs.outs_result = out
    hs.outs, hs.out_cards, hs.p_next, hs.p_river = out.count, list(out.outs), out.p_next_card, out.p_by_river
    return hs
