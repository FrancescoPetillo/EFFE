"""Vectorised evaluator (core.fast_eval) and its use in exact enumeration."""

import random
from itertools import combinations

import numpy as np
import pytest

import core.equity as equity_mod
from core.cards import parse_cards
from core.equity import EquityCancelled, enumerate_exact
from core.evaluator import evaluate
from core.fast_eval import combination_indices, evaluate_many
from core.ranges import Range


def H(text):
    return tuple(parse_cards(text))


@pytest.mark.parametrize("n,k", [(5, 0), (3, 5), (6, 1), (7, 3), (10, 5), (47, 2), (20, 4)])
def test_combination_indices_match_itertools(n, k):
    got = combination_indices(n, k)
    expected = list(combinations(range(n), k))
    assert got.shape == (len(expected), k)
    assert [tuple(int(x) for x in row) for row in got] == expected
    assert not got.flags.writeable


@pytest.mark.parametrize("size", [5, 6, 7])
def test_evaluate_many_matches_scalar_on_random_hands(size):
    rng = random.Random(1234 + size)
    hands = np.array([rng.sample(range(52), size) for _ in range(30_000)], dtype=np.int16)
    got = evaluate_many(hands)
    expected = np.array([evaluate(tuple(int(c) for c in h)) for h in hands], dtype=np.int32)
    assert np.array_equal(got, expected)


@pytest.mark.parametrize("text", [
    "As Ks Qs Js Ts 2c 3d",   # royal flush
    "Ah 2d 3c 4s 5h Kd Kc",   # wheel beats a pair
    "Ah 2h 3h 4h 5h 6c 7d",   # steel wheel
    "9h 8h 7h 6h 5h 4h 3h",   # seven-card straight flush
    "Ac Ad Kc Kd Qc Qd 2s",   # three pairs: best two + best kicker
    "Ac Ad Ah Kc Kd Kh 2s",   # two trips: full house aces full of kings
    "2c 2d 2h 3c 3d 4c 4d",   # trips + two pairs: best pair is used
    "Ac Ad Ah As Kc Kd Kh",   # quads with trips as kicker
    "Ac Kc Qc Jc 9c Ad Ah",   # flush beats trips
    "Th Jd Qc Kh As Ac Ah",   # trips of aces that also make broadway
    "2c 3d 5h 7s 9c Jd Kh",   # high card
    "2c 2d 5h 7s 9c Jd Kh",   # one pair
])
def test_evaluate_many_edge_cases(text):
    cards = parse_cards(text)
    assert int(evaluate_many(np.array([cards]))[0]) == evaluate(tuple(cards))


def test_evaluate_many_empty():
    assert evaluate_many(np.zeros((0, 7), dtype=np.int16)).shape == (0,)


@pytest.mark.parametrize("specs,board", [
    pytest.param(["AsKs", "QhQd"], "", marks=pytest.mark.slow),
    (["7c7d", "AhKh", "QsJs"], "2h 7h"),
    (["AsKs", "QQ+, AKo"], "Kh7d2c"),
    (["AhAd", None], "Kc 9s 4d"),
])
def test_vectorised_enumeration_matches_scalar_loop(monkeypatch, specs, board):
    def build(s):
        if s is None:
            return None
        return Range.parse(s) if "," in s or "+" in s else H(s)

    sp = [build(s) for s in specs]
    b = parse_cards(board) if board else ()
    monkeypatch.setattr(equity_mod, "VECTOR_MIN_RUNOUTS", 10**12)
    loop = enumerate_exact(sp, b)
    monkeypatch.setattr(equity_mod, "VECTOR_MIN_RUNOUTS", 1)
    vec = enumerate_exact(sp, b)
    assert vec.scenarios == loop.scenarios
    for a, c in zip(vec.players, loop.players):
        assert a.win == pytest.approx(c.win, abs=1e-12)
        assert a.tie == pytest.approx(c.tie, abs=1e-12)
        assert a.equity == pytest.approx(c.equity, abs=1e-12)


def test_vectorised_enumeration_cancel_and_progress(monkeypatch):
    monkeypatch.setattr(equity_mod, "VECTOR_CHUNK", 10_000)
    with pytest.raises(EquityCancelled):
        enumerate_exact([H("AsAh"), H("KdKc")], should_stop=lambda: True)
    seen = []
    enumerate_exact([H("AsAh"), H("KdKc")], parse_cards("2c"), progress=seen.append)
    assert len(seen) > 2 and seen == sorted(seen) and seen[-1] == pytest.approx(1.0)
