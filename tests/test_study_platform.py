"""Study reference, hand archive, imports, trainer, drills, reports and coaching (no Qt)."""

import json
import random

import pytest

from analytics.study_stats import StudyLog
from coaching import CONCEPTS, build_insights, explain, study_plan
from core.ranges import Range
from drills import DRILLS, DrillService, build_spot
from hands import HandQuery, HandStore, Replayer, hero_result, record_to_text
from ranges import RangeLibrary, intersection, preflop_range_equity, range_stats
from reports import ReportScope, build_report, to_csv, to_html
from study.options import action_choices
from study.reference import build_reference, grade_decision, review_hand
from study.review import analyse_record, reviews_from
from study.scenario import ScenarioStore, StudyScenario
from table.record import parse_text
from trainer import PROFILES, TrainerConfig, TrainerSession, decide
from uploads import import_text, revalidate

HAND = """players: 6
blinds: 0.5/1
stacks: 100
hero: BTN AsKd
PREFLOP
CO: raise 2.5
BTN: raise 7.5
CO: call
FLOP Kh 7d 2c
CO: check
BTN: bet 33%
CO: call
TURN 9s
CO: check
BTN: check
RIVER 3h
CO: check
BTN: bet 50%
CO: fold
"""

POKERSTARS = """PokerStars Hand #251234567890:  Hold'em No Limit ($0.50/$1.00 USD) - 2024/01/15 20:30:00 ET
Table 'Alpha II' 6-max Seat #3 is the button
Seat 1: Anna ($100 in chips)
Seat 2: Bruno ($120.50 in chips)
Seat 3: Carla ($100 in chips)
Seat 4: Dario ($80 in chips)
Seat 5: Hero ($100 in chips)
Seat 6: Franco ($100 in chips)
Dario: posts small blind $0.50
Hero: posts big blind $1
*** HOLE CARDS ***
Dealt to Hero [As Kd]
Franco: folds
Anna: raises $1.50 to $2.50
Bruno: folds
Carla: calls $2.50
Dario: folds
Hero: raises $9 to $11.50
Anna: folds
Carla: calls $9
*** FLOP *** [Kh 7d 2c]
Hero: bets $8
Carla: calls $8
*** TURN *** [Kh 7d 2c] [9s]
Hero: checks
Carla: checks
*** RIVER *** [Kh 7d 2c 9s] [3h]
Hero: bets $20
Carla: calls $20
*** SHOW DOWN ***
Hero: shows [As Kd] (a pair of Kings)
Carla: shows [Kc Qc] (a pair of Kings)
Hero collected $82 from pot
*** SUMMARY ***
Total pot $82 | Rake $0
"""


# --------------------------------------------------------------------------- reference & grading
def test_chart_reference_and_grading():
    rec = parse_text("players: 6\nblinds: 0.5/1\nstacks: 100\nhero: UTG AsAd\nPREFLOP\n")
    ref = build_reference(rec.engine())
    assert ref.kind == "chart" and ref.best().key == "raise"
    assert grade_decision(ref, "raise", ref.best().to_amount).grade == "correct"
    bad = grade_decision(ref, "fold")
    assert bad.grade == "mistake" and bad.error_tag == "overfold"
    assert any("euristico" in line for line in bad.explanation)


def test_pushfold_reference_for_short_stacks():
    rec = parse_text("players: 2\nblinds: 0.5/1\nstacks: 10\nhero: BTN AhAd\nPREFLOP\n")
    ref = build_reference(rec.engine())
    assert ref.kind == "solver" and [o.key for o in ref.options] == ["fold", "allin"]
    assert ref.options[1].frequency == pytest.approx(1.0) and ref.options[1].ev > 0
    rec = parse_text("players: 2\nblinds: 0.5/1\nstacks: 12\nhero: BB 7h2d\nPREFLOP\nBTN: allin\n")
    ref = build_reference(rec.engine())
    assert ref.kind == "solver" and ref.best().key == "fold"
    deep = parse_text("players: 2\nblinds: 0.5/1\nstacks: 100\nhero: BTN AhAd\nPREFLOP\n")
    assert build_reference(deep.engine()).kind == "chart"


def test_review_hand_marks_each_decision():
    rec = parse_text(HAND)
    reviews = review_hand(rec, iterations=80)
    assert [r.street for r in reviews] == [0, 1, 2, 3]
    assert [r.kind for r in reviews] == ["chart", "model", "model", "solver"]
    assert all(r.step >= 0 for r in reviews)
    an = analyse_record(rec, iterations=80)
    assert an["summary"]["decisions"] == 4 and len(reviews_from(an)) == 4
    json.dumps(an)                                   # storable as-is


def test_scenario_store_roundtrip(db):
    scn = StudyScenario.new(6, "CO", 100)
    scn.name, scn.ranges = "CO vs BB", {1: "22+, A2s+"}
    store = ScenarioStore(db)
    store.save(scn, {"equity": 0.5})
    again = store.get(scn.id)
    assert again.name == "CO vs BB" and again.config.hero_position == "CO" and again.ranges == {1: "22+, A2s+"}
    assert store.analysis(scn.id) == {"equity": 0.5} and store.count() == 1
    store.delete(scn.id)
    assert store.list() == []


# --------------------------------------------------------------------------- hands & uploads
def test_text_roundtrip_and_archive(db):
    rec = parse_text(HAND)
    again = parse_text(record_to_text(rec))
    assert again.inputs == rec.inputs and again.board == rec.board
    assert again.engine().pot == pytest.approx(rec.engine().pot)
    store = HandStore(db)
    hid = store.add(rec, origin="manual", session_tag="s1")
    sh = store.get(hid)
    assert sh.hero_position == "BTN" and sh.hero_class == "AKo" and sh.street_reached == 3
    assert sh.result == pytest.approx(hero_result(rec)) and sh.result > 0      # villain folded: result is known
    q = store.query
    assert len(q(HandQuery(position="BTN", hand="AKo, AKs", action="3-bet", result="won", street=3))) == 1
    assert q(HandQuery(position="BB")) == [] and q(HandQuery(hand="22")) == [] and q(HandQuery(result="lost")) == []
    assert len(q(HandQuery(opponent="CO", session_tag="s1", ids=[hid]))) == 1
    store.set_notes(hid, "nota")
    store.set_analysis(hid, {"summary": {}})
    sh = store.get(hid)
    assert sh.notes == "nota" and sh.record.notes == "nota" and sh.analysis == {"summary": {}}
    store.update(hid, parse_text(HAND.replace("AsKd", "QsQd")))
    assert store.get(hid).hero_class == "QQ" and store.get(hid).analysis is None
    store.delete(hid)
    assert store.count() == 0


def test_unknown_result_is_not_invented():
    rec = parse_text(HAND.replace("CO: fold", "CO: call"))       # showdown, villain cards unknown, no winner
    assert rec.engine().complete and hero_result(rec) is None


def test_replayer():
    rp = Replayer(parse_text(HAND))
    assert rp.pos == 0 and rp.visible_board() == []
    assert rp.next_street() and rp.street == 1 and len(rp.visible_board()) == 3
    assert rp.step(1) and rp.last_action.type.value == "check"
    assert rp.prev_street() and rp.street == 1 and rp.last_action.street == 0
    assert rp.prev_street() and rp.pos == 0
    while rp.step(1):
        pass
    assert rp.at_end and len(rp.visible_board()) == 5 and not rp.step(1)
    assert rp.back() and not rp.at_end


def test_import_pokerstars_history():
    (d,) = import_text(POKERSTARS)
    assert d.source_format == "pokerstars" and d.ok
    s = d.summary()
    assert s["players"] == 6 and s["hero_position"] == "BB" and s["pot"] == pytest.approx(82.0)
    assert s["result"] == pytest.approx(42.5) and d.record.played_at.startswith("2024-01-15")
    assert "Carla" in s["names"] and len(s["board"]) == 5
    assert all(v == "ok" for k, v in d.stages.items() if k != "Analysis")


def test_import_rejects_inconsistent_history():
    (d,) = import_text(POKERSTARS.replace("Carla: calls $2.50", "Carla: raises $1 to $1.50"))
    assert not d.ok and d.record is None and d.issues[0].level == "error"


def test_import_csv_json_and_missing_data():
    csv_text = ("players,sb,bb,stacks,hero,hero_cards,preflop,flop,flop_actions\n"
                "6,0.5,1,100,BTN,AhQh,CO: raise 2.5 | BTN: call,Qs 7d 2c,CO: bet 33% | BTN: raise 9 | CO: fold\n"
                "6,0.5,1,100,BTN,,CO: raise 2.5 | BTN: call | SB: fold | BB: fold,Qs 7d 2c,CO: check | BTN: check\n")
    a, b = import_text(csv_text, suffix=".csv")
    assert a.ok and a.summary()["result"] > 0
    assert b.record is not None and b.summary()["hero_cards"] is None
    assert any("Carte dell'hero mancanti" in i.message for i in b.issues)
    assert any("non è completa" in i.message for i in b.issues) and b.summary()["result"] is None
    rec = parse_text(HAND)
    (j,) = import_text(json.dumps({"hands": [rec.to_dict()]}))
    assert j.source_format == "effe-hand" and j.ok and j.record.inputs == rec.inputs
    (bad,) = import_text("questo non è una mano")
    assert not bad.ok
    fixed = revalidate(bad, HAND)
    assert fixed.ok


def test_screenshot_draft_requires_user_input():
    from uploads.screenshot import draft_from_read
    from vision.auto_detect import TableRead

    d = draft_from_read(TableRead())
    assert not d.ok and "??" in d.text and d.record is None


# --------------------------------------------------------------------------- ranges
def test_range_stats_and_library(db):
    r = Range.parse("AA, AKs, AKo:50%")
    st = range_stats(r)
    assert st.combos == pytest.approx(6 + 4 + 6) and st.pairs == 6 and st.suited == 4 and st.offsuit == 6
    assert st.mixed == 1 and sum(st.shares.values()) == pytest.approx(1.0)
    assert intersection(r, Range.parse("AKo, KK")).to_notation() == "AKo:50%"
    lib = RangeLibrary(db)
    base, custom = lib.get("open", "BTN")
    assert not custom and base.coverage() > 0.3
    lib.save_slot(r, "open", "BTN")
    assert lib.get("open", "BTN")[1] and lib.get("open", "BTN")[0] == r
    lib.reset_slot("open", "BTN")
    assert not lib.get("open", "BTN")[1]
    lib.save_custom("mio", r)
    dump = lib.export_all()
    lib.delete_custom("mio")
    assert lib.import_all(dump) == 1 and lib.get_custom("mio") == r
    assert lib.versus_options("3bet", "BTN") == ["UTG", "HJ", "CO"] and lib.positions("bbdef") == ["BB"]


def test_preflop_range_equity_table():
    edge = preflop_range_equity(Range.parse("AA"), Range.parse("KK"))
    if edge is None:
        pytest.skip("preflop equity table missing")
    assert edge.equity_a == pytest.approx(0.82, abs=0.03)        # exact value 81.9%
    assert preflop_range_equity(Range.parse("AKs"), Range.parse("AKs")).equity_a == pytest.approx(0.5, abs=0.02)


# --------------------------------------------------------------------------- trainer
def test_profiles_are_deterministic_and_legal():
    assert set(PROFILES) == {"reference", "tight", "loose", "passive", "aggressive", "tag", "lag", "random"}
    rec = parse_text("players: 6\nblinds: 0.5/1\nstacks: 100\nhero: UTG 7h2d\nPREFLOP\n")
    eng = rec.engine()
    for key in ("tight", "tag", "lag", "loose", "aggressive"):
        assert decide(PROFILES[key], eng, eng.to_act, random.Random(1))[0].value == "fold"
    aces = parse_text("players: 6\nblinds: 0.5/1\nstacks: 100\nhero: UTG AhAd\nPREFLOP\n").engine()
    for key in ("tight", "tag", "lag", "loose", "aggressive", "passive"):
        assert decide(PROFILES[key], aces, aces.to_act, random.Random(1))[0].value == "raise"
    a = [decide(PROFILES["random"], eng, eng.to_act, random.Random(5)) for _ in range(3)]
    assert a[0] == a[1] == a[2]


def _play_session(profiles, hands, db, seed=3):
    s = TrainerSession(TrainerConfig(profiles=profiles, seed=seed), HandStore(db), StudyLog(db))
    rr = random.Random(seed)
    for _ in range(hands):
        s.deal()
        while not s.finished:
            s.run_bots()
            if s.hero_to_act:
                c = rr.choice(action_choices(s.engine))
                s.hero_act(c.kind, c.to_amount)
        s.finish(iterations=60)
    return s


def test_trainer_session_records_everything(db):
    s = _play_session(["tight", "loose", "passive", "aggressive", "random"], 6, db)
    sc = s.score()
    assert sc["hands"] == 6 and sc["decisions"] >= 6 and sc["net_bb"] is not None
    store, log = HandStore(db), StudyLog(db)
    assert store.count() == 6 and log.counters()["hands_analysed"] == 6
    assert len(log.decisions("trainer")) == sc["decisions"]
    hands = store.query(HandQuery(session_tag=s.tag))
    assert all(h.record.source == "simulated" and h.result is not None for h in hands)
    assert sum(h.result_bb for h in hands) == pytest.approx(sc["net_bb"])
    summ = log.summary("trainer")
    assert summ.overall.total == sc["decisions"] and summ.overall.graded == sc["graded"]


@pytest.mark.slow
def test_reference_profile_plays_full_hands(db):
    s = _play_session(["reference"], 3, db, seed=8)
    assert s.score()["hands"] == 3


# --------------------------------------------------------------------------- drills
@pytest.mark.parametrize("key", sorted(DRILLS))
def test_every_drill_builds_a_decision_for_the_hero(key):
    rng = random.Random(11)
    for level in (1, 2, 3):
        spot = build_spot(key, level, rng)
        eng = spot.engine()
        assert eng.to_act == spot.record.config.hero_seat and not eng.complete
        assert eng.players[eng.to_act].hole is not None and spot.prompt
        assert int(eng.street) == DRILLS[key].street or key == "allin"
        assert len(action_choices(eng, spot.push_fold)) >= 2
        again = type(spot).from_dict(json.loads(json.dumps(spot.to_dict())))
        assert again.record.inputs == spot.record.inputs


def test_drill_answers_progress_and_retry(db):
    log = StudyLog(db)
    svc = DrillService(log, seed=2)
    spot = svc.next_spot("bb_vs_btn", 1)
    ref = build_reference(spot.engine())
    best = ref.best()
    wrong = next(o for o in ref.options if o.key != best.key and (o.frequency or 0) == 0)
    rv = svc.answer(spot, wrong.key, wrong.to_amount)
    assert rv.is_error and len(svc.wrong_queue("bb_vs_btn")) == 1
    again = svc.retry_spot(svc.wrong_queue()[0]["id"])
    assert again.record.inputs == spot.record.inputs and again.retry_of is not None
    assert svc.answer(again, best.key, best.to_amount).grade == "correct"
    assert svc.wrong_queue() == []
    p = svc.progress("bb_vs_btn")
    assert p.attempts == 2 and p.graded == 2 and p.good == 1 and p.level == 1 and 0 < p.completion < 1
    for _ in range(9):                                   # eight more correct answers unlock level 2
        sp = svc.next_spot("bb_vs_btn", 1)
        b = build_reference(sp.engine()).best()
        svc.answer(sp, b.key, b.to_amount)
    assert svc.progress("bb_vs_btn").level == 2
    assert svc.improvement("bb_vs_btn", block=5)[-1][1] == 1.0
    assert svc.recurring_errors()[0][1] == 1


# --------------------------------------------------------------------------- reports & coaching
def test_report_statuses_and_exports(db):
    s = _play_session(["tag", "loose"], 8, db, seed=4)
    store = HandStore(db)
    rep = build_report(store, ReportScope(title="Sessione", session_tag=s.tag))
    assert rep.hands == 8 and len(rep.sections) == 8
    statuses = {i.status for sec in rep.sections for i in sec.items}
    assert statuses <= {"verified", "estimate", "missing"} and "estimate" in statuses
    csv_text = to_csv(rep)
    assert csv_text.splitlines()[0] == "sezione;voce;valore;stato;nota" and "Stima" in csv_text
    assert "Dato mancante" in to_html(rep) and "<h2>Sintesi</h2>" in to_html(rep)
    empty = build_report(store, ReportScope(position="BB", range_text="AA", session_tag="nessuna"))
    assert empty.hands == 0 and empty.sections[0].items[0].status == "missing"
    one = build_report(store, ReportScope(hand_id=store.query()[0].id))
    assert one.hands == 1


def test_report_flags_missing_analysis_and_results(db):
    store = HandStore(db)
    store.add(parse_text(HAND.replace("CO: fold", "CO: call")))
    rep = build_report(store, ReportScope())
    items = {i.label: i for sec in rep.sections for i in sec.items}
    assert items["Risultato netto"].status == "missing"
    assert items["Mani analizzate"].status == "missing"


def test_coach_needs_data_then_finds_patterns(db):
    log = StudyLog(db)
    first = build_insights(log)
    assert len(first) == 1 and first[0].title == "Dati insufficienti"
    svc = DrillService(log, seed=5)
    for _ in range(10):                                   # always fold the big blind: a clear leak
        svc.answer(svc.next_spot("bb_vs_btn", 2), "fold")
    titles = [i.title for i in build_insights(log)]
    assert any("Fold di mani" in t for t in titles)
    plan = study_plan(log, svc)
    assert plan and plan[0]["action"] == "retry" and plan[0]["drill"] == "bb_vs_btn"


@pytest.mark.parametrize("key", sorted(CONCEPTS))
def test_concepts_are_backed_by_computed_facts(key):
    if CONCEPTS[key].heavy:
        pytest.skip("covered by the slow test")
    ex = explain(key)
    assert ex.rules and all(r.status in ("formula", "definition", "heuristic") for r in ex.rules)
    assert (ex.facts or ex.table) and ex.takeaway
    assert all(f.source in ("exact", "estimate", "chart", "solver", "formula") for f in ex.facts)


@pytest.mark.slow
def test_heavy_concepts():
    for key, c in CONCEPTS.items():
        if c.heavy:
            assert explain(key).facts


def test_study_log_activity(db):
    log = StudyLog(db)
    log.log_activity("drills", "time", seconds=90)
    log.log_activity("drills", "answer", "Difesa BB")
    assert log.total_seconds() == 90 and log.study_seconds() == {"drills": 90.0}
    assert [a["kind"] for a in log.recent_activity()] == ["answer"]
