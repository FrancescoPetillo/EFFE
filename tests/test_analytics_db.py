import sqlite3

import pytest

from analytics.hand_history import HandFilter, HandHistory
from analytics.reports import build_report, hand_type
from analytics.session import SessionRepository
from core.cards import CardError, parse_cards
from database.db import SCHEMA_VERSION, Database
from database.models import HandRecord, Session


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "test.db")
    yield d
    d.close()


def rec(hole, board="", **kw):
    return HandRecord(hole=parse_cards(hole), board=parse_cards(board) if board else [], **kw)


def test_schema_created_and_versioned(db):
    assert db.schema_version == SCHEMA_VERSION
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"sessions", "hands"} <= tables


def test_persistence_across_connections(tmp_path):
    p = tmp_path / "persist.db"
    with Database(p) as d:
        s = SessionRepository(d).create(Session("Serale", big_blind=2, source="real"))
        HandHistory(d).add(rec("As Kd", "Ah 7c 2d", position="BTN", result=10, big_blind=2,
                               source="real", session_id=s.id))
    with Database(p) as d:
        hands = HandHistory(d).query()
        assert len(hands) == 1
        h = hands[0]
        assert h.hole_str == "As Kd" and h.board_str == "Ah 7c 2d"
        assert h.hand_class == "AKo" and h.position == "BTN"
        assert h.category.startswith("One Pair")
        assert h.result_bb == 5


def test_session_crud_and_cascade(db):
    repo, hh = SessionRepository(db), HandHistory(db)
    s = repo.create(Session("Studio", big_blind=1))
    hh.add(rec("Qc Qd", session_id=s.id))
    s.name = "Studio 2"
    repo.update(s)
    assert repo.get(s.id).name == "Studio 2"
    repo.end(s.id)
    assert repo.get(s.id).ended_at
    repo.delete(s.id)
    assert repo.get(s.id) is None
    assert hh.count() == 0
    with pytest.raises(ValueError):
        repo.create(Session("  "))


def test_validation(db):
    hh = HandHistory(db)
    with pytest.raises(CardError):
        hh.add(rec("As As"[:2] + " Kd", "As 7c 2d"))
    with pytest.raises(CardError):
        hh.add(rec("As Kd", "7c 2d"))
    with pytest.raises(ValueError):
        hh.add(rec("As Kd", position="XYZ"))
    with pytest.raises(sqlite3.IntegrityError):
        with db.conn:
            db.execute("INSERT INTO hands(played_at, hole, hand_class, big_blind, source) VALUES ('x','As Kd','AKo',1,'bogus')")


def test_filters(db):
    hh = HandHistory(db)
    hh.add(rec("As Kd", position="BTN", result=5, played_at="2026-01-01 10:00:00", source="real"))
    hh.add(rec("7c 7d", position="UTG", result=-3, played_at="2026-01-02 10:00:00", source="real"))
    hh.add(rec("Ah Qh", position="BTN", result=None, played_at="2026-01-03 10:00:00", source="simulated",
               notes="test spot"))
    assert len(hh.query(HandFilter(position="BTN"))) == 2
    assert len(hh.query(HandFilter(source="simulated"))) == 1
    assert len(hh.query(HandFilter(outcome="won"))) == 1
    assert len(hh.query(HandFilter(outcome="unrecorded"))) == 1
    assert len(hh.query(HandFilter(hand_class="77"))) == 1
    assert len(hh.query(HandFilter(date_from="2026-01-02", date_to="2026-01-02"))) == 1
    assert len(hh.query(HandFilter(text="spot"))) == 1


def test_update_and_delete(db):
    hh = HandHistory(db)
    h = hh.add(rec("As Kd", result=1))
    h.result = -4
    h.board = parse_cards("Ac Ad 2c")
    hh.update(h)
    got = hh.get(h.id)
    assert got.result == -4 and got.category.startswith("Three of a Kind")
    hh.delete(h.id)
    assert hh.get(h.id) is None


def test_report_stats():
    hands = [
        rec("As Kd", position="BTN", result=10, big_blind=2, source="real"),
        rec("7c 7d", position="UTG", result=-4, big_blind=2, source="real"),
        rec("Ah Qh", position="BTN", result=None, source="real"),
        rec("9s 8s", position="CO", result=6, big_blind=1, source="simulated"),
    ]
    r = build_report(hands)
    assert r.total.hands == 4 and r.total.with_result == 3 and r.unrecorded == 1
    assert r.total.net_chips == 12
    assert r.total.net_bb == pytest.approx(5 - 2 + 6)
    assert r.total.win_rate == pytest.approx(2 / 3)
    assert r.total.bb_per_100 == pytest.approx(9 / 3 * 100)
    assert r.by_position["BTN"].hands == 2 and r.by_position["BTN"].net_bb == 5
    assert set(r.by_source) == {"real", "simulated"}
    assert r.by_source["real"].net_bb == pytest.approx(3)
    assert r.cumulative_bb == pytest.approx([5, 3, 9])
    assert r.by_hand_class["AKo"].hands == 1


def test_empty_report_has_no_invented_values():
    r = build_report([rec("As Kd")])
    assert r.total.win_rate is None and r.total.bb_per_100 is None


def test_hand_type_families():
    assert hand_type("AA") == "Coppie alte (TT+)"
    assert hand_type("55") == "Coppie medio-basse"
    assert hand_type("AKs") == "Broadway suited"
    assert hand_type("A5s") == "Ax suited"
    assert hand_type("76s") == "Suited connectors/gappers"
    assert hand_type("72o") == "Altre offsuit"
