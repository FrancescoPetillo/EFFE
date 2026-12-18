import pytest

from core.advisor import Situation, advise, thresholds
from core.cards import CardError, parse_cards as p
from core.preflop import ORDER, hand_percentile, percentile, top_range


def adv(hole, board="", n=1, pot=None, call=None, bb=1.0):
    return advise(Situation(p(hole), p(board) if board else [], n, pot, call, bb), iterations=6000)


def test_preflop_order_is_sane():
    assert len(ORDER) == 169 and len(set(ORDER)) == 169
    assert ORDER[0] == "AA" and ORDER.index("KK") == 1
    assert percentile("AA") < percentile("AKs") < percentile("T9s") < percentile("72o")
    assert hand_percentile(*p("2c7d")) > 0.95
    assert 0.09 < top_range(0.10).coverage() < 0.12


def test_preflop_decisions():
    assert adv("AsAh").action == "raise"
    assert adv("7c2d", n=3, pot=1.5, call=1).action == "fold"
    assert adv("7c2d", n=1, pot=1.5, call=0).action == "check"     # big blind, free flop
    assert adv("AsKs", n=1, pot=7, call=6).action == "raise"        # 3-bet with a premium
    assert adv("KdQs", n=1, pot=40, call=30).action == "fold"       # huge raise
    a = adv("4c4d", n=1, pot=4.5, call=2)
    assert a.action == "call" and "set" in a.detail


def test_postflop_value_bet_and_raise():
    a = adv("AsQd", "AhQc7s", n=1, pot=20, call=0)
    assert a.action == "bet" and a.strength == "monster" and a.bet_size == 15
    assert adv("AsQd", "AhQc7s", n=1, pot=20, call=10).action == "raise"


def test_postflop_pot_odds():
    a = adv("5c4c", "Kc8c2d", n=1, pot=10, call=3)                  # flush draw, cheap
    assert a.action == "call" and "colore" in a.hand_label and a.outs >= 9
    assert adv("2c3d", "KsQh9d4s8c", n=1, pot=10, call=10).action == "fold"


def test_checks_weak_hand_and_reports_max_call():
    a = adv("2c3d", "KsQh9d", n=2, pot=10, call=0)
    assert a.action == "check" and a.max_call_pot < 0.3


def test_thresholds_lower_with_more_opponents():
    assert thresholds(1)[1] > thresholds(3)[1] > thresholds(6)[1]


def test_invalid_situations():
    with pytest.raises(CardError):
        advise(Situation(p("As"), []))
    with pytest.raises(CardError):
        advise(Situation(p("AsKs"), p("AsQd7c")))
    with pytest.raises(ValueError):
        advise(Situation(p("AsKs"), [], opponents=0))
