from analytics.hand_history import HandFilter, HandHistory
from analytics.session import SessionRepository
from analytics.table_tracker import TableTracker
from core.cards import parse_cards as p
from database.db import Database


def make():
    db = Database(":memory:")
    return TableTracker(SessionRepository(db), HandHistory(db))


def test_streets_and_new_hands_are_tracked():
    t = make()
    assert t.update_cards(p("AsKs"), []) == "new_hand"
    assert t.table is not None and t.hand.number == 1
    t.record_advice(0.6, "RILANCIA")
    assert t.update_cards(p("KsAs"), []) == "same"            # order does not matter
    assert t.update_cards(p("AsKs"), p("Qh7c2d")) == "street"
    t.record_advice(0.7, "PUNTA")
    assert t.update_cards(p("AsKs"), p("Qh7c2d5s")) == "street"
    assert t.update_cards(p("AsKs"), p("Qh7c2d6s")) == "edit"  # corrected turn
    assert [s.street for s in t.hand.streets] == ["Preflop", "Flop", "Turn"]
    assert t.update_cards(p("9c9d"), p("Ah5c2s")) == "new_hand"
    assert t.hand.number == 2 and [s.street for s in t.hand.streets] == ["Preflop", "Flop"]
    recs = t.hands.query(HandFilter(session_id=t.table.id))
    assert len(recs) == 2
    assert recs[0].board == p("Qh7c2d6s")
    assert "Preflop: eq 60% → RILANCIA" in recs[0].notes and "PUNTA" in recs[0].notes


def test_incomplete_input_is_ignored():
    t = make()
    assert t.update_cards(p("As"), []) == "incomplete"
    assert t.update_cards(p("AsKs"), p("Qh7c")) == "incomplete"
    assert t.table is None


def test_new_table_closes_previous_and_resume():
    t = make()
    t.update_cards(p("AsKs"), [])
    first = t.table.id
    second = t.new_table(big_blind=2)
    assert t.sessions.get(first).ended_at is not None
    assert second.big_blind == 2 and t.hand is None and t.hand_count == 0
    t.update_cards(p("2c2d"), [])
    t2 = TableTracker(t.sessions, t.hands)
    assert t2.resume(second.id) and t2.hand_count == 1
    assert not t2.resume(first)                                 # closed tables are not resumed
