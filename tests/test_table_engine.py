"""Table Manager and hand engine (M1 + M2)."""

import pytest

from core.cards import parse_cards
from table import ActionType as A
from table import HandEngine, IllegalAction, Street, TableConfig, TableError
from table.config import PresetStore, SeatConfig
from table.positions import position_names, positions_for_seats, postflop_order, preflop_order
from table.record import HandRecord, parse_text


def cfg_with(stacks, sb=1.0, bb=2.0, dealer=0, **kw):
    cfg = TableConfig(seats=[SeatConfig(f"P{i}", s) for i, s in enumerate(stacks)], small_blind=sb,
                      big_blind=bb, dealer_seat=dealer, **kw)
    cfg.validate()
    return cfg


# ------------------------------------------------------------------ positions
@pytest.mark.parametrize("n,expected", [
    (2, ("BTN", "BB")), (3, ("BTN", "SB", "BB")),
    (6, ("UTG", "HJ", "CO", "BTN", "SB", "BB")),
    (8, ("UTG", "UTG+1", "LJ", "HJ", "CO", "BTN", "SB", "BB")),
    (9, ("UTG", "UTG+1", "UTG+2", "LJ", "HJ", "CO", "BTN", "SB", "BB")),
])
def test_position_names(n, expected):
    assert position_names(n) == expected
    for d in range(n):
        assert sorted(positions_for_seats(n, d)) == sorted(expected)


def test_positions_follow_the_dealer():
    assert positions_for_seats(6, 2) == ["HJ", "CO", "BTN", "SB", "BB", "UTG"]
    assert preflop_order(6, 2) == [5, 0, 1, 2, 3, 4]
    assert postflop_order(6, 2) == [3, 4, 5, 0, 1, 2]
    # heads-up: button is the small blind, acts first preflop and last postflop
    assert preflop_order(2, 0) == [0, 1] and postflop_order(2, 0) == [1, 0]
    with pytest.raises(ValueError):
        position_names(10)


def test_config_derived_values_and_presets(tmp_path):
    cfg = TableConfig.default(6, stack_bb=100, small_blind=1, big_blind=2, hero_position="CO")
    assert cfg.hero_position == "CO" and cfg.initial_pot == 3
    s = cfg.summary()
    assert s["effective_stack_bb"] == 100 and s["spr"] == pytest.approx(200 / 3)
    cfg.ante = 0.25
    assert cfg.initial_pot == pytest.approx(3 + 6 * 0.25)
    cfg.ante, cfg.bb_ante = 0, 2
    assert cfg.initial_pot == 5 and "BB ante" in cfg.blind_level
    cfg.seats[1].stack = 40
    cfg.hero_seat = 1
    assert cfg.effective_stack() == 40
    store = PresetStore(tmp_path / "p.json")
    cfg.seats[0].hole = tuple(parse_cards("AsKs"))
    store.save(cfg, "torneo")
    back = store.load("torneo")
    assert store.names() == ["torneo"] and back.bb_ante == 2 and back.seats[0].hole is None
    cfg.resize(9)
    assert cfg.n_players == 9 and len({s.name for s in cfg.seats}) == 9
    cfg.resize(2)
    cfg.validate()
    with pytest.raises(TableError):
        cfg_with([100, 0])
    with pytest.raises(TableError):
        cfg_with([100, 100], ante=1, bb_ante=1)


# ------------------------------------------------------------------ betting
def test_blinds_order_and_pot_updates():
    e = HandEngine(cfg_with([200] * 6))          # dealer 0: SB=1, BB=2, UTG=3
    assert e.pot == 3 and e.players[e.to_act].position == "UTG"
    a = e.act(A.RAISE, 5)
    assert a.label == "raise" and a.pct_pot == pytest.approx(3 / 5) and e.pot == 8
    e.act(A.FOLD)
    e.act(A.FOLD)
    a = e.act(A.RAISE, 16)                        # BTN 3-bets
    assert a.label == "3-bet" and a.position == "BTN"
    e.act(A.FOLD)
    e.act(A.FOLD)
    lg = e.legal()
    assert lg.to_call == 11 and lg.min_to == 27 and lg.max_to == 200
    assert e.pot_odds() == pytest.approx(11 / (24 + 11))
    a = e.act(A.RAISE, 40)
    assert a.label == "4-bet"
    a = e.act(A.RAISE, 200)
    assert a.label == "5-bet" and a.all_in
    e.act(A.CALL)
    assert e.complete and e.street == Street.SHOWDOWN and e.pot == 403
    assert [p.amount for p in e.pots()] == [403]


def test_min_raise_and_illegal_actions():
    e = HandEngine(cfg_with([200] * 3))           # BTN, SB, BB
    with pytest.raises(IllegalAction):
        e.act(A.CHECK)
    with pytest.raises(IllegalAction):
        e.act(A.RAISE, 3)                         # min raise is to 4
    e.act(A.RAISE, 6)
    with pytest.raises(IllegalAction):
        e.act(A.RAISE, 9)                         # min re-raise is to 10
    with pytest.raises(IllegalAction):
        e.act(A.RAISE, 500)
    e.act(A.CALL)
    e.act(A.CALL)
    assert e.street == Street.FLOP and e.pot == 18 and e.players[e.to_act].position == "SB"
    with pytest.raises(IllegalAction):
        e.act(A.BET, 1)                           # min bet = big blind
    with pytest.raises(IllegalAction):
        e.act(A.CALL)
    a = e.act(A.BET, 9)
    assert a.pct_pot == pytest.approx(0.5)
    a = e.act(A.RAISE, 27)                        # pot-sized raise: 9 + (18 + 9 + 9) = 45 would be pot
    assert a.label == "raise" and a.pct_pot == pytest.approx(18 / 36)
    assert e.size_for_fraction(1.0) == pytest.approx(27 + (54 + 27))


def test_big_blind_option_and_limped_pot():
    e = HandEngine(cfg_with([100] * 3))
    e.act(A.CALL)
    e.act(A.CALL)
    assert e.players[e.to_act].position == "BB" and e.legal().can_check and e.legal().can_raise
    e.act(A.CHECK)
    assert e.street == Street.FLOP and e.pot == 6


def test_short_all_in_does_not_reopen_betting():
    # A bets 20, B all-in 25 (raise of 5 < 20), C calls 25, A may only call or fold.
    e = HandEngine(cfg_with([200, 200, 31, 200], dealer=3))   # seats 0=SB 1=BB 2=UTG(short) 3=BTN
    for _ in range(3):
        e.act(A.CALL)
    e.act(A.CHECK)
    assert e.street == Street.FLOP
    e.act(A.BET, 20)                              # SB
    e.act(A.FOLD)                                 # BB
    a = e.act(A.ALL_IN)                           # UTG: 29 all-in → raise by 9 < 20
    assert a.type == A.RAISE and a.all_in and not a.full_raise
    lg = e.legal()                                # BTN has not acted yet: may still raise
    assert lg.can_raise and lg.min_to == 29 + 20
    e.act(A.CALL)
    lg = e.legal()                                # SB already acted: call or fold only
    assert lg.seat == 0 and not lg.can_raise and lg.to_call == 9
    with pytest.raises(IllegalAction):
        e.act(A.RAISE, 80)
    e.act(A.CALL)
    assert e.street == Street.TURN


def test_side_pots_with_multiple_all_ins():
    e = HandEngine(cfg_with([50, 120, 300, 300], dealer=3))   # 0=SB 1=BB 2=UTG 3=BTN
    e.act(A.RAISE, 300)       # UTG shoves
    e.act(A.CALL)             # BTN calls 300
    e.act(A.ALL_IN)           # SB all-in 50
    e.act(A.ALL_IN)           # BB all-in 120
    assert e.complete and e.street == Street.SHOWDOWN
    pots = e.pots()
    assert [(p.amount, p.eligible) for p in pots] == [(200, [0, 1, 2, 3]), (210, [1, 2, 3]), (360, [2, 3])]
    assert sum(p.amount for p in pots) == e.pot == 770
    e.board = parse_cards("2c 7d 9h Js 3c")
    for seat, cards in enumerate(["AsAh", "KsKh", "QsQh", "5d4d"]):
        e.players[seat].hole = tuple(parse_cards(cards))
    pay = e.showdown()
    assert pay == {0: 200, 1: 210, 2: 360}
    assert e.net_results() == {0: 150, 1: 90, 2: 60, 3: -300}
    assert sum(e.net_results().values()) == 0


def test_uncalled_bet_is_returned_and_fold_ends_hand():
    e = HandEngine(cfg_with([100, 100]))          # heads-up: seat 0 = BTN/SB
    e.act(A.RAISE, 6)
    e.act(A.FOLD)
    assert e.complete and e.payouts == {0: 4} and e.returned == {0: 4}
    assert e.net_results() == {0: 2, 1: -2}
    # a covering shove called by a shorter stack: the excess comes back
    e = HandEngine(cfg_with([500, 80]))
    e.act(A.ALL_IN)
    e.act(A.CALL)
    assert e.returned == {0: 420} and e.pot == 160 and [p.amount for p in e.pots()] == [160]
    assert e.showdown(winners=[1]) == {1: 160}
    assert e.net_results() == {0: -80, 1: 80}


def test_split_pot_and_manual_winners():
    e = HandEngine(cfg_with([100, 100]), board=parse_cards("As Ks Qs Js Ts"))
    e.act(A.CALL)
    e.act(A.CHECK)
    for _ in range(3):
        e.act(A.CHECK)
        e.act(A.CHECK)
    assert e.complete and e.reached_showdown
    with pytest.raises(IllegalAction):
        e.showdown()                              # hole cards unknown
    e.players[0].hole = tuple(parse_cards("2c2d"))
    e.players[1].hole = tuple(parse_cards("3c3d"))
    assert e.showdown() == {0: 2, 1: 2}           # board plays
    assert e.showdown(winners=[0]) == {0: 4} and e.net_results() == {0: 2, 1: -2}


def test_antes_go_to_the_pot():
    e = HandEngine(cfg_with([100] * 4, ante=0.5))
    assert e.pot == 5 and e.players[0].stack == 99.5
    e = HandEngine(cfg_with([100] * 4, bb_ante=2))
    assert e.pot == 5 and e.players[2].invested == 4 and e.to_call() == 2
    for _ in range(3):
        e.act(A.FOLD)
    assert e.net_results()[2] == pytest.approx(1)


def test_all_in_runout_skips_betting():
    e = HandEngine(cfg_with([40, 100, 100], dealer=2))   # 0=SB 1=BB 2=BTN
    e.act(A.FOLD)
    e.act(A.ALL_IN)
    e.act(A.CALL)
    assert e.complete and e.street == Street.SHOWDOWN and e.pot == 80


def test_undo_and_replay_are_consistent():
    e = HandEngine(cfg_with([200] * 6))
    seq = [(A.RAISE, 5), (A.FOLD, None), (A.CALL, None), (A.FOLD, None), (A.FOLD, None), (A.CALL, None),
           (A.CHECK, None), (A.BET, 8)]
    for k, amt in seq:
        e.act(k, amt)
    pot = e.pot
    e.act(A.FOLD)
    assert e.undo() and e.pot == pot and len(e.inputs) == len(seq)
    again = HandEngine.replay(e.config, e.inputs)
    assert [a.to_dict() for a in again.actions] == [a.to_dict() for a in e.actions]
    half = HandEngine.replay(e.config, e.inputs, upto=3)
    assert half.street == Street.PREFLOP and half.pot == 13


# ------------------------------------------------------------------ records
EXAMPLE = """
players: 6
blinds: 0.5/1
hero: UTG AsKd
PREFLOP
UTG: raise 2.5
CO: fold
BTN: call
SB: fold
BB: call
FLOP Kh 7d 2c
BB: check
UTG: bet 33%
BTN: call
BB: fold
TURN 9s
UTG: check
BTN: bet 75%
UTG: call
RIVER 3c
UTG: check
BTN: bet 20
"""


def test_text_import_rebuilds_the_hand():
    rec = parse_text(EXAMPLE)
    e = rec.engine()
    assert rec.source == "real" and len(rec.board) == 5
    assert e.street == Street.RIVER and e.players[e.to_act].name == "Hero"
    assert e.pot == pytest.approx(8 + 2 * 2.64 + 2 * 9.96 + 20)
    assert e.to_call() == 20 and e.pot_odds() == pytest.approx(20 / (e.pot + 20))
    labels = [a.describe() for a in e.actions if not a.type.is_post]
    assert labels[0].startswith("UTG: raise a 2.5") and "HJ: fold" in labels[1]
    back = HandRecord.from_json(rec.to_json())
    assert back.inputs == rec.inputs and back.board == rec.board
    assert back.engine().pot == pytest.approx(e.pot)


@pytest.mark.parametrize("bad", [
    "players: 6\nPREFLOP\nXX: fold",
    "players: 6\nPREFLOP\nUTG: raise",
    "players: 6\nPREFLOP\nUTG: dance 3",
    "players: 6\nPREFLOP\nUTG: fold\nUTG: call",
    "players: 6\nhero: UTG AsAs",
    "players: 6\nhero: UTG AsKd\nPREFLOP\nUTG: raise 3\nBB: call\nFLOP As 7d 2c",
])
def test_text_import_errors(bad):
    with pytest.raises(TableError):
        parse_text(bad)
