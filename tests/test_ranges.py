import json

import pytest

from core.ranges import (
    ALL_CLASSES, DEFAULT_POSITION_RANGES, POSITIONS, Range, RangeError, class_combos, compare_ranges,
    default_position_range, grid_position, hand_class_at, hand_to_class, normalize_class,
    parse_hand_or_range,
)
from core.cards import parse_cards


def test_grid_has_169_unique_classes():
    assert len(ALL_CLASSES) == 169 == len(set(ALL_CLASSES))
    assert sum(1 for c in ALL_CLASSES if len(c) == 2) == 13
    assert sum(1 for c in ALL_CLASSES if c.endswith("s")) == 78
    assert sum(1 for c in ALL_CLASSES if c.endswith("o")) == 78
    assert sum(len(class_combos(c)) for c in ALL_CLASSES) == 1326


def test_grid_layout():
    assert hand_class_at(0, 0) == "AA"
    assert hand_class_at(0, 1) == "AKs"
    assert hand_class_at(1, 0) == "AKo"
    assert hand_class_at(12, 12) == "22"
    for r in range(13):
        for c in range(13):
            assert grid_position(hand_class_at(r, c)) == (r, c)


def test_normalize_and_hand_to_class():
    assert normalize_class("kas") == "AKs"
    assert hand_to_class(*parse_cards("Kd As")) == "AKo"
    assert hand_to_class(*parse_cards("7h 8h")) == "87s"
    assert hand_to_class(*parse_cards("7h 7c")) == "77"
    with pytest.raises(RangeError):
        normalize_class("AK")
    with pytest.raises(RangeError):
        normalize_class("AAs")


@pytest.mark.parametrize("text,combos", [
    ("AA", 6), ("AKs", 4), ("AKo", 12), ("AK", 16), ("QQ+", 18), ("22+", 78),
    ("ATs+", 16), ("KTs-K7s", 16), ("22-55", 24), ("A2s+", 48), ("ATo+", 48),
    ("QQ+, AKs, AKo", 34),
])
def test_notation_combo_counts(text, combos):
    assert Range.parse(text).combo_count() == combos


def test_weights_in_notation():
    r = Range.parse("AA, KK:0.5, QQ@25%, JJ:50")
    assert r.weight("AA") == 1 and r.weight("KK") == 0.5
    assert r.weight("QQ") == 0.25 and r.weight("JJ") == 0.5
    assert r.combo_count() == 6 + 3 + 1.5 + 3


def test_invalid_notation():
    for bad in ["AX", "AKx+", "AKs-QJs", "A2s-K3s", "AAs"]:
        with pytest.raises(RangeError):
            Range.parse(bad)
    with pytest.raises(RangeError):
        Range({"AA": 1.5})


def test_full_range_coverage():
    r = Range.full()
    assert r.coverage() == 1.0 and r.combo_count() == 1326


def test_json_roundtrip():
    r = Range.parse("QQ+, AKs, 76s:0.5", name="test")
    data = json.loads(r.to_json())
    assert data["format"] == "effe-range"
    r2 = Range.from_json(r.to_json())
    assert r2 == r and r2.name == "test"
    with pytest.raises(RangeError):
        Range.from_json('{"nope": 1}')


def test_notation_roundtrip():
    r = Range.parse("22+, A2s+, KQo, 76s:0.5")
    assert Range.parse(r.to_notation()) == r


def test_combos_with_dead_cards():
    r = Range.parse("AKs")
    assert len(r.combos(dead=parse_cards("As"))) == 3
    assert all(wc.weight == 1.0 for wc in r.combos())


def test_compare_ranges():
    a, b = Range.parse("QQ+, AKs"), Range.parse("KK+, AQs+")
    cmp = compare_ranges(a, b)
    assert set(cmp.both) == {"AA", "KK", "AKs"}
    assert cmp.only_a == ["QQ"]
    assert cmp.only_b == ["AQs"]
    assert cmp.overlap_combos == 16


def test_position_presets():
    assert set(DEFAULT_POSITION_RANGES) == set(POSITIONS)
    cov = [default_position_range(p).coverage() for p in ("UTG", "MP", "CO", "BTN")]
    assert cov == sorted(cov)  # ranges widen with position
    with pytest.raises(RangeError):
        default_position_range("XX")


def test_parse_hand_or_range():
    assert parse_hand_or_range("AsKd") == tuple(parse_cards("AsKd"))
    assert isinstance(parse_hand_or_range("QQ+"), Range)
