import random
from itertools import combinations

import pytest

from core.cards import CardError, card_str, parse_cards
from core.evaluator import (
    HandCategory, analyze, compare, evaluate, evaluate_checked, score_category,
)
from tests.reference_evaluator import best_of, classify5

H = HandCategory


def ev(text):
    return evaluate(parse_cards(text))


def cat(text):
    return score_category(ev(text))


# ---------------------------------------------------------------- categories
@pytest.mark.parametrize("hand,expected", [
    ("As Ks Qs Js Ts", H.ROYAL_FLUSH),
    ("9h 8h 7h 6h 5h", H.STRAIGHT_FLUSH),
    ("5d 4d 3d 2d Ad", H.STRAIGHT_FLUSH),           # steel wheel
    ("Qc Qd Qh Qs 2c", H.FOUR_OF_A_KIND),
    ("Kc Kd Kh 2s 2c", H.FULL_HOUSE),
    ("Ah Jh 8h 4h 2h", H.FLUSH),
    ("Tc 9d 8h 7s 6c", H.STRAIGHT),
    ("Ac 2d 3h 4s 5c", H.STRAIGHT),                 # wheel
    ("Ac Kd Qh Js Tc", H.STRAIGHT),                 # broadway
    ("7c 7d 7h Ks 2c", H.THREE_OF_A_KIND),
    ("Jc Jd 4h 4s 9c", H.TWO_PAIR),
    ("Tc Td 8h 4s 2c", H.ONE_PAIR),
    ("Ac Jd 8h 4s 2c", H.HIGH_CARD),
])
def test_five_card_categories(hand, expected):
    assert cat(hand) == expected


@pytest.mark.parametrize("hand,expected", [
    ("As Ks Qs Js Ts 2d 3c", H.ROYAL_FLUSH),
    ("Ah Kh 2c 3d 4s 5c 9h", H.STRAIGHT),           # wheel in 7 cards
    ("Ac Ad Ah 2s 2c 3d 3h", H.FULL_HOUSE),         # trips + two pairs
    ("Kc Kd Kh Qs Qc Qd 2h", H.FULL_HOUSE),         # two trips
    ("9c 9d 9h 9s Kc Kd Kh", H.FOUR_OF_A_KIND),
    ("2h 3h 4h 5h 6h 7c 8d", H.STRAIGHT_FLUSH),     # SF beats a longer offsuit straight
    ("2h 3h 4h 5h 7h 6c 8d", H.FLUSH),              # flush + straight, no SF
    ("Ah 2h 3h 4h 9h 5c Kd", H.FLUSH),              # flush beats wheel straight
    ("Jc Jd 5h 5s 3c 3d Ah", H.TWO_PAIR),           # three pairs
    ("6c 7d 8h 9s Tc Jd Qh", H.STRAIGHT),           # 7 card straight
])
def test_seven_card_categories(hand, expected):
    assert cat(hand) == expected


# ---------------------------------------------------------------- comparisons
@pytest.mark.parametrize("better,worse", [
    ("As Ks Qs Js Ts", "Kh Qh Jh Th 9h"),
    ("6d 5d 4d 3d 2d", "Ac 2c 3c 4c 5c"),       # 6-high SF beats steel wheel
    ("2c 2d 2h 2s 3c", "Ac Ad Ah Ks Kd"),       # any quads beats any FH
    ("Ac Ad Ah 2s 2d", "Kc Kd Kh Qs Qd"),
    ("3c 3d 3h As Ad", "2c 2d 2h Ac Ah"),       # trips decide FH
    ("Ah 9h 8h 4h 2h", "Kd Qd Jd 9d 7d"),
    ("Ah Kh 8h 4h 3h", "Ad Kd 8d 4d 2d"),       # flush last card
    ("6c 5d 4h 3s 2c", "Ac 2d 3h 4s 5c"),       # 6-high straight beats wheel
    ("Ac Kd Qh Js Tc", "Kc Qd Jh Ts 9c"),
    ("Jc Jd 4h 4s Ac", "Jh Js 4c 4d Kc"),       # two pair kicker
    ("Jc Jd 5h 5s 2c", "Th Ts 9c 9d Ac"),       # higher top pair
    ("Qc Qd 5h 5s 2c", "Qh Qs 4c 4d Ac"),       # second pair
    ("Tc Td Ah 4s 2c", "Th Ts Kh 4d 3c"),       # one-pair kicker
    ("Tc Td Ah 5s 2c", "Th Ts Ad 4h 3c"),       # second kicker
    ("Ac Jd 8h 5s 3c", "Ad Jh 8s 5c 2d"),       # high card 5th card
])
def test_comparisons(better, worse):
    assert compare(parse_cards(better), parse_cards(worse)) == 1
    assert compare(parse_cards(worse), parse_cards(better)) == -1


@pytest.mark.parametrize("a,b", [
    ("Ac Kd Qh Js Tc", "Ad Kh Qs Jc Th"),
    ("Ah Kh 8h 4h 3h", "As Ks 8s 4s 3s"),
    ("2c 2d 5h 7s 9c", "2h 2s 5c 7d 9h"),
])
def test_exact_ties(a, b):
    assert compare(parse_cards(a), parse_cards(b)) == 0


def test_board_plays_tie():
    board = parse_cards("Ac Kc Qc Jc Tc")
    assert evaluate(parse_cards("2d 3h") + board) == evaluate(parse_cards("4s 7h") + board)


def test_kicker_beyond_five_cards_irrelevant():
    board = parse_cards("Ah Ad Kc Kd Qs")
    # Both play A A K K Q: the hole cards (J, 2 / T, 3) are below the board kicker
    assert evaluate(parse_cards("Jc 2s") + board) == evaluate(parse_cards("Tc 3s") + board)
    # but a J kicker on a board without Q matters
    board2 = parse_cards("Ah Ad Kc Kd 4s")
    assert evaluate(parse_cards("Jc 2s") + board2) > evaluate(parse_cards("Tc 3s") + board2)


def test_wheel_is_lowest_straight():
    wheel = ev("Ac 2d 3h 4s 5c")
    six = ev("2d 3h 4s 5c 6c")
    assert score_category(wheel) == H.STRAIGHT and wheel < six


def test_ace_not_wrapping_around():
    assert cat("Qc Kd Ah 2s 3c") == H.HIGH_CARD


# ---------------------------------------------------------------- validation
def test_checked_rejects_duplicates_and_sizes():
    with pytest.raises(CardError):
        evaluate_checked(parse_cards("As Kd Qh Jc") + [parse_cards("As")[0]])
    with pytest.raises(CardError):
        evaluate_checked(parse_cards("As Kd Qh Jc"))
    with pytest.raises(CardError):
        analyze(parse_cards("As Kd"), parse_cards("Qh Jc"))
    with pytest.raises(CardError):
        analyze(parse_cards("As Kd"), parse_cards("As Jc Th"))


# ---------------------------------------------------------------- analysis
def test_analyze_full_house():
    a = analyze(parse_cards("Kh Ks"), parse_cards("Kd 7c 7d 2s 3h"))
    assert a.category == H.FULL_HOUSE
    assert a.description == "Full House, Kings full of Sevens"
    assert a.kickers == ()
    assert sorted(card_str(c) for c in a.best_five) == sorted(["Kh", "Ks", "Kd", "7c", "7d"])


def test_analyze_kickers_one_pair():
    a = analyze(parse_cards("As 9d"), parse_cards("Ah Qc 7s 4d 2c"))
    assert a.category == H.ONE_PAIR
    assert [card_str(c) for c in a.kickers] == ["Qc", "9d", "7s"]
    assert any("Kicker" in line for line in a.reasoning)


def test_analyze_wheel_order_and_reason():
    a = analyze(parse_cards("Ah 2d"), parse_cards("3c 4s 5h Kd Kc"))
    assert a.category == H.STRAIGHT
    assert [card_str(c)[0] for c in a.best_five] == ["5", "4", "3", "2", "A"]
    assert "wheel" in a.description


def test_analyze_royal_and_board_play():
    a = analyze(parse_cards("2c 3d"), parse_cards("As Ks Qs Js Ts"))
    assert a.category == H.ROYAL_FLUSH
    assert any("si gioca il board" in line for line in a.reasoning)


def test_analyze_two_pair_from_three_pairs():
    a = analyze(parse_cards("Jc Jd"), parse_cards("5h 5s 3c 3d Ah"))
    assert a.description == "Two Pair, Jacks and Fives (Ace kicker)"
    assert [card_str(c) for c in a.kickers] == ["Ah"]


# ---------------------------------------------------------------- oracles
def test_random_seven_card_hands_match_reference():
    rng = random.Random(2024)
    deck = list(range(52))
    for _ in range(4000):
        a = rng.sample(deck, 7)
        rest = [c for c in deck if c not in a]
        b = rng.sample(rest, 7)
        ra, rb = best_of(a), best_of(b)
        sa, sb = evaluate(a), evaluate(b)
        assert (sa >> 20) == ra[0]
        assert (sa > sb) - (sa < sb) == (ra > rb) - (ra < rb)


def test_random_shared_board_comparisons_match_reference():
    rng = random.Random(7)
    for _ in range(3000):
        cards = rng.sample(range(52), 9)
        board, h1, h2 = cards[:5], cards[5:7], cards[7:]
        ra, rb = best_of(h1 + board), best_of(h2 + board)
        assert compare(h1 + board, h2 + board) == (ra > rb) - (ra < rb)


@pytest.mark.slow
def test_full_five_card_enumeration_frequencies():
    """All 2,598,960 five-card hands: textbook category counts and 7,462 classes."""
    counts = [0] * 9
    distinct = set()
    royal = 0
    for combo in combinations(range(52), 5):
        s = evaluate(combo)
        counts[s >> 20] += 1
        distinct.add(s)
        if (s >> 16) == ((8 << 4) | 12):
            royal += 1
    assert counts == [1302540, 1098240, 123552, 54912, 10200, 5108, 3744, 624, 40]
    assert royal == 4
    assert len(distinct) == 7462


def test_reference_sanity():
    assert classify5(parse_cards("Ac 2d 3h 4s 5c"))[0] == 4
