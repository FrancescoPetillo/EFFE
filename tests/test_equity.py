from itertools import combinations

import pytest

from core.cards import FULL_DECK, CardError, parse_cards
from core.equity import EquityCancelled, calculate_equity, enumerate_exact, estimate_exact_work
from core.ranges import Range
from tests.reference_evaluator import best_of


def H(text):
    return tuple(parse_cards(text))


def brute_force(hands, board):
    """Independent oracle using the naive reference evaluator."""
    known = set(board) | {c for h in hands for c in h}
    deck = [c for c in FULL_DECK if c not in known]
    n = len(hands)
    win = [0.0] * n
    tie = [0.0] * n
    eq = [0.0] * n
    total = 0
    for run in combinations(deck, 5 - len(board)):
        b = list(board) + list(run)
        vals = [best_of(list(h) + b) for h in hands]
        best = max(vals)
        ws = [i for i, v in enumerate(vals) if v == best]
        for i in ws:
            if len(ws) == 1:
                win[i] += 1
            else:
                tie[i] += 1
            eq[i] += 1 / len(ws)
        total += 1
    return [w / total for w in win], [t / total for t in tie], [e / total for e in eq]


@pytest.mark.parametrize("hands,board", [
    (["AsKs", "QhQd"], "Kh7d2c"),
    (["Th9h", "AcAd"], "8h7h2s"),
    (["AhKd", "AcKc"], "Qs Jd 2h 3c"),
    (["5c5d", "AhKh", "QsJs"], "2h 7h Td"),
    (["2c3d", "2h3s"], "Ac Kd Qh"),
])
def test_exact_matches_independent_bruteforce(hands, board):
    hs = [H(h) for h in hands]
    b = parse_cards(board)
    r = enumerate_exact(hs, b)
    win, tie, eq = brute_force(hs, b)
    assert r.method == "exact" and r.is_exact
    for i, p in enumerate(r.players):
        assert p.win == pytest.approx(win[i], abs=1e-12)
        assert p.tie == pytest.approx(tie[i], abs=1e-12)
        assert p.equity == pytest.approx(eq[i], abs=1e-12)
    assert sum(p.equity for p in r.players) == pytest.approx(1.0)


def test_scenario_count_turn():
    r = enumerate_exact([H("AsKs"), H("QhQd")], parse_cards("Kh7d2c3h"))
    assert r.scenarios == 44


def test_board_plays_full_tie():
    r = calculate_equity(H("2c3d"), [H("4h5h")], board=parse_cards("As Ks Qs Js Ts"))
    assert r.is_exact
    assert r.hero.tie == 1.0 and r.hero.win == 0.0 and r.hero.equity == 0.5


def test_three_way_split_equity():
    r = calculate_equity(H("2c3d"), [H("4h5h"), H("6c7c")], board=parse_cards("As Ks Qs Js Ts"))
    for p in r.players:
        assert p.equity == pytest.approx(1 / 3)
        assert p.tie == 1.0


def test_river_known_winner():
    r = calculate_equity(H("AhAd"), [H("KhKd")], board=parse_cards("2c 7s 9d Jh 3c"))
    assert r.hero.win == 1.0 and r.players[1].lose == 1.0


def test_duplicate_cards_rejected():
    with pytest.raises(CardError):
        calculate_equity(H("AsKs"), [H("AsQd")])
    with pytest.raises(CardError):
        calculate_equity(H("AsKs"), [H("QhQd")], board=parse_cards("Ks 7d As"))


def test_monte_carlo_reproducible_and_close_to_exact():
    hero, vil, board = H("AsKs"), H("QhQd"), parse_cards("Kh7d2c")
    exact = calculate_equity(hero, [vil], board=board, method="exact")
    mc1 = calculate_equity(hero, [vil], board=board, method="monte_carlo", iterations=20000, seed=123)
    mc2 = calculate_equity(hero, [vil], board=board, method="monte_carlo", iterations=20000, seed=123)
    assert mc1.method == "monte_carlo" and not mc1.is_exact
    assert mc1.seed == 123 and mc1.scenarios == 20000
    assert mc1.hero.equity == mc2.hero.equity
    assert mc1.hero.margin95 is not None and mc1.hero.margin95 > 0
    # within 4 standard errors (margin95 is ~1.96 se)
    assert abs(mc1.hero.equity - exact.hero.equity) < 2.1 * mc1.hero.margin95 + 1e-9


def test_monte_carlo_preflop_aa_vs_kk():
    # Exact value (EFFE full enumeration of 1,712,304 boards, see slow test): 0.81255
    r = calculate_equity(H("AsAh"), [H("KdKc")], iterations=40000, seed=7)
    assert r.method == "monte_carlo"
    assert abs(r.hero.equity - 0.81255) < 3 * r.hero.margin95


@pytest.mark.slow
def test_exact_preflop_aa_vs_kk():
    r = calculate_equity(H("AsAh"), [H("KdKc")], method="exact")
    assert r.scenarios == 1712304
    # Published reference (PokerStove/Equilab): AsAh vs KdKc 81.06% win, 0.38% tie
    assert r.hero.win == pytest.approx(0.8106, abs=5e-5)
    assert r.hero.tie == pytest.approx(0.0038, abs=5e-5)


def test_auto_selects_method():
    assert calculate_equity(H("AsKs"), [H("QhQd")], board=parse_cards("Kh7d2c")).is_exact
    assert not calculate_equity(H("AsKs"), [H("QhQd")], iterations=2000, seed=1).is_exact
    assert estimate_exact_work([H("AsKs"), H("QhQd")]) == 1712304 * 2


def test_range_equity_equals_weighted_average_of_combos():
    hero, board = H("AsAh"), parse_cards("2c 7d 9s")
    rng = Range({"KK": 1.0, "QQ": 0.5})
    r = calculate_equity(hero, [rng], board=board, method="exact")
    total_w = 0.0
    acc = 0.0
    for hc, w in (("KK", 1.0), ("QQ", 0.5)):
        for combo in Range({hc: 1}).combos(dead=list(hero) + board):
            e = enumerate_exact([hero, combo.cards], board).hero.equity
            acc += w * e
            total_w += w
    assert r.hero.equity == pytest.approx(acc / total_w, abs=1e-12)


def test_range_card_removal():
    # Hero holds As: villain's AA combos must exclude As -> only 3 combos remain
    rng = Range.parse("AA")
    assert len(rng.combos(dead=parse_cards("As"))) == 3
    r = calculate_equity(H("AsKd"), [rng], board=parse_cards("2c 7d 9s"), method="exact")
    assert r.scenarios == 3 * 990


def test_random_opponent_mc_sanity():
    r = calculate_equity(H("AsAh"), [None], iterations=20000, seed=3)
    assert 0.83 < r.hero.equity < 0.87  # AA vs random hand ~85.2%


def test_multiway_mc_sums_to_one():
    r = calculate_equity(H("AsAh"), [H("KdKc"), H("8c7c")], iterations=10000, seed=5)
    assert sum(p.equity for p in r.players) == pytest.approx(1.0)
    for p in r.players:
        assert p.win + p.tie + p.lose == pytest.approx(1.0)


def test_incompatible_ranges():
    with pytest.raises(CardError):
        calculate_equity(H("AsAh"), [Range.parse("AA")], board=parse_cards("Ad Ac 2s"))


def test_cancellation():
    with pytest.raises(EquityCancelled):
        calculate_equity(H("AsAh"), [H("KdKc")], iterations=100000, seed=1, should_stop=lambda: True)


def test_progress_reported():
    seen = []
    calculate_equity(H("AsAh"), [H("KdKc")], iterations=10000, seed=1, progress=seen.append)
    assert seen and seen[-1] == pytest.approx(1.0)
