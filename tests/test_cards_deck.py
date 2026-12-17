import pytest

from core.cards import Card, CardError, card_str, cards_str, ensure_unique, parse_card, parse_cards
from core.deck import Deck


def test_parse_roundtrip_all_52():
    for c in range(52):
        assert parse_card(card_str(c)) == c
    assert len({card_str(c) for c in range(52)}) == 52


@pytest.mark.parametrize("text,expected", [
    ("As", "As"), ("td", "Td"), ("10h", "Th"), ("K♠", "Ks"), ("2♥", "2h"), (" qc ", "Qc"),
])
def test_parse_variants(text, expected):
    assert card_str(parse_card(text)) == expected


@pytest.mark.parametrize("bad", ["", "A", "1s", "Ax", "Zz", "AsK"])
def test_parse_invalid(bad):
    with pytest.raises(CardError):
        parse_card(bad)


def test_parse_cards_formats():
    assert cards_str(parse_cards("AsKd")) == "As Kd"
    assert cards_str(parse_cards("As Kd, 10h")) == "As Kd Th"
    assert cards_str(parse_cards(["As", 0])) == "As 2c"


def test_duplicates_detected():
    with pytest.raises(CardError, match="duplicate"):
        parse_cards("As Kd As")
    with pytest.raises(CardError):
        ensure_unique([1, 2, 1])


def test_invalid_int_card():
    with pytest.raises(CardError):
        ensure_unique([52])
    with pytest.raises(CardError):
        Card(-1)


def test_card_dataclass():
    c = Card.parse("Ah")
    assert c.rank == "A" and c.suit == "h" and str(c) == "Ah"
    assert c.name == "Ace of Hearts"
    assert Card.parse("2c") < Card.parse("3c")


def test_deck_dead_cards_and_draw():
    dead = parse_cards("As Kd")
    d = Deck(dead, seed=1)
    assert len(d) == 50
    assert all(c not in d for c in dead)
    d.shuffle()
    hand = d.draw(5)
    assert len(hand) == 5 and len(d) == 45
    assert not set(hand) & set(dead)
    with pytest.raises(CardError):
        d.draw(46)


def test_deck_reproducible_with_seed():
    a, b = Deck(seed=42), Deck(seed=42)
    a.shuffle(); b.shuffle()
    assert a.draw(10) == b.draw(10)


def test_deck_rejects_duplicate_dead():
    with pytest.raises(CardError):
        Deck([5, 5])
