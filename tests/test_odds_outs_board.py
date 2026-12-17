from math import comb

import pytest

from core.board_analyzer import analyze_board
from core.cards import CardError, card_str, parse_cards
from core.evaluator import HandCategory
from core.odds import (
    OddsError, analyze_call, bb_per_100, bb_to_chips, chips_to_bb, effective_stack, ev_bet, ev_call,
    expected_value, implied_odds_needed, pot_odds_ratio, required_equity,
    required_equity_with_implied, reverse_implied_tolerance, spr,
)
from core.outs import compute_outs


# ------------------------------------------------------------------ odds
def test_pot_odds_and_required_equity():
    assert pot_odds_ratio(100, 50) == 2.0
    assert required_equity(100, 50) == pytest.approx(1 / 3)
    assert required_equity(150, 50) == pytest.approx(0.25)  # pot-sized bet: 50 into 100 -> 150 pot


def test_ev_call_break_even_at_required_equity():
    assert ev_call(required_equity(100, 50), 100, 50) == pytest.approx(0.0)
    assert ev_call(0.25, 100, 50) == pytest.approx(25 - 37.5)
    assert ev_call(0.5, 100, 50) == pytest.approx(25.0)


def test_generic_ev():
    assert expected_value([(0.5, 100), (0.5, -50)]) == 25
    with pytest.raises(OddsError):
        expected_value([(0.5, 100), (0.4, -50)])


def test_ev_bet():
    # always folds -> wins pot
    assert ev_bet(1.0, 100, 50, 0.0) == 100
    # never folds, 50% equity, bet 100 into 100 -> 0.5*200 - 0.5*100 = 50
    assert ev_bet(0.0, 100, 100, 0.5) == 50


def test_implied_and_reverse():
    needed = implied_odds_needed(0.25, 100, 50)
    assert needed == pytest.approx(50)
    assert ev_call(0.25, 100, 50, implied=needed) == pytest.approx(0)
    assert implied_odds_needed(0.5, 100, 50) == 0.0
    tol = reverse_implied_tolerance(0.5, 100, 50)
    assert tol == pytest.approx(50)
    assert ev_call(0.5, 100, 50, reverse=tol) == pytest.approx(0)
    assert required_equity_with_implied(100, 50, implied=50) == pytest.approx(0.25)
    a = analyze_call(100, 50, 0.25, implied=60)
    assert not (a.ev > 0) and a.profitable


def test_spr_effective_stack_and_conversions():
    assert spr(300, 100) == 3
    assert effective_stack(500, [200, 800]) == 500
    assert effective_stack(500, [200, 300]) == 300
    assert chips_to_bb(250, 2) == 125
    assert bb_to_chips(125, 2) == 250
    assert bb_per_100(15, 300) == 5
    for bad in (lambda: chips_to_bb(1, 0), lambda: spr(1, 0), lambda: pot_odds_ratio(-1, 1),
                lambda: ev_call(1.2, 10, 5), lambda: effective_stack(10, [])):
        with pytest.raises(OddsError):
            bad()


# ------------------------------------------------------------------ outs
def test_flush_draw_outs():
    r = compute_outs(parse_cards("Ah Kh"), parse_cards("7h 2h 9c"))
    # 9 hearts improve to a flush; A and K (3+3) improve high card to a pair
    hearts = [c for c in r.outs if card_str(c)[1] == "h"]
    assert len(hearts) == 9
    assert r.count == 15
    assert r.unseen == 47
    assert r.p_next_card == pytest.approx(15 / 47)
    assert r.p_by_river == pytest.approx(1 - comb(32, 2) / comb(47, 2))
    assert r.rule_of_2_4 == pytest.approx(0.60)


def test_open_ended_vs_opponent_winning_outs():
    r = compute_outs(parse_cards("9s 8s"), parse_cards("7d 6c 2h"), opponents=[parse_cards("Ac Ad")])
    # Straights: four tens and four fives = 8 winning outs
    assert sorted(card_str(c)[0] for c in r.outs) == sorted("TTTT5555")
    assert r.vs_opponents


def test_board_pair_is_not_an_out():
    r = compute_outs(parse_cards("Ah Kd"), parse_cards("7c 7d 2s 9h"))
    # current: pair of sevens (board).  A 2 or 9 makes two pair on board only
    # for everyone -> not counted; an A or K makes a real second pair.
    ranks = sorted(card_str(c)[0] for c in r.outs)
    assert ranks == sorted("AAAKKK")


def test_outs_distribution_sums_to_one_and_validation():
    r = compute_outs(parse_cards("Ah Kh"), parse_cards("7h 2h 9c"))
    assert sum(r.final_distribution.values()) == pytest.approx(1.0)
    assert 0 < r.p_improve_by_river < 1
    with pytest.raises(CardError):
        compute_outs(parse_cards("Ah Kh"), parse_cards("7h 2h"))
    with pytest.raises(CardError):
        compute_outs(parse_cards("Ah Kh"), parse_cards("Ah 2h 3c"))


# ------------------------------------------------------------------ board
def test_board_texture_monotone_connected():
    t = analyze_board(parse_cards("9h 8h 7h"))
    assert t.suit_pattern == "monotone" and t.flush_possible and t.straight_possible
    assert t.nut_category == HandCategory.STRAIGHT_FLUSH
    assert t.wetness >= 7


def test_board_texture_dry_paired():
    t = analyze_board(parse_cards("Kc Kd 2s"))
    assert t.suit_pattern == "rainbow" or t.suit_pattern == "two-tone"
    assert t.pairing == "paired"
    assert t.nut_category == HandCategory.FOUR_OF_A_KIND
    assert t.wetness <= 3


def test_board_texture_rainbow_dry():
    t = analyze_board(parse_cards("Kc 7d 2s"))
    assert t.suit_pattern == "rainbow" and not t.straight_possible
    assert t.nut_category == HandCategory.THREE_OF_A_KIND
    assert t.wetness_label in ("Molto secco", "Secco")
