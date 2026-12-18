"""Studio window: every module page does real work end to end (Qt offscreen platform)."""

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from study.options import action_choices  # noqa: E402
from tests.test_study_platform import HAND, POKERSTARS  # noqa: E402

pytestmark = pytest.mark.gui


def pump(n: int = 15) -> None:
    for _ in range(n):
        QApplication.processEvents()


def wait(page, timeout: float = 120.0) -> None:
    end = time.time() + timeout
    pump()
    while (page.busy or page._pending) and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    pump()
    assert not page.busy, "background task did not finish"


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "data"))
    from app.studio.context import StudioContext
    from app.studio.window import StudioWindow

    app = QApplication.instance() or QApplication([])
    app.setStyleSheet("")
    ctx = StudioContext(":memory:", QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
    w = StudioWindow(ctx)
    w.resize(1366, 768)
    w.show()
    pump()
    yield w
    w.close()
    ctx.close()


def page(w, key):
    w.show_module(key)
    pump()
    return w.pages[key]


def test_home_has_nine_working_modules_and_fits_the_window(studio):
    home = studio.pages["home"]
    assert list(home.cards) == ["study", "solutions", "reports", "trainer", "ranges", "drills", "uploads", "hands",
                                "coaching"]
    assert studio.minimumSizeHint().height() <= 720 and studio.minimumSizeHint().width() <= 1280
    for key, card in home.cards.items():
        studio.show_module("home")
        card.clicked.emit(key)
        pump()
        assert studio.current == key and studio.nav_buttons[key].isChecked()
    assert home.t_stats[0].val.text() == "0" and "Nessuna mano" in home.t_note.text()


def test_study_builds_analyses_and_saves_a_spot(studio):
    p = page(studio, "study")
    p.hole.set_text("As Kd")
    p._cards_changed()
    for kind, amount in [("fold", None), ("fold", None), ("raise", 2.5), ("raise", 7.5), ("fold", None),
                         ("fold", None), ("call", None)]:
        p._act(kind, amount)
    p.board.set_text("Kh 7d 2c")
    p._cards_changed()
    p._act("check", None)
    assert "Tocca a BTN" in p.turn_lbl.text()
    p.analyse()
    wait(p)
    an = p.analysis
    assert an.equity.hero.equity > 0.7 and an.spr == pytest.approx(92.5 / 16.5, abs=0.01)
    assert an.edge is not None and an.reference.kind == "model" and p.options.rowCount() >= 3
    assert p.tiles["equity"].val.text().endswith("%") and "Top pair" in p.hand_lbl.text()
    p.name.setText("3-bet pot BTN")
    p.save()
    assert studio.ctx.scenarios.count() == 1
    p.new_scenario()
    assert p.scn.id is None and p.scn.record.inputs == []
    p.saved.setCurrentIndex(1)
    p._load_selected()
    assert p.scn.name == "3-bet pot BTN" and len(p.scn.record.inputs) == 8
    p.players.setValue(4)                      # recorded actions no longer fit: dropped, not silently kept
    assert p.scn.record.inputs == [] and p.scn.config.n_players == 4


def test_solutions_solves_classifies_compares_and_saves(studio):
    p = page(studio, "solutions")
    p.build_tree()
    assert p.tree_list.count() > 5 and "nodi decisionali" in p.tree_summary.text()
    p.solve()
    wait(p)
    assert p.class_badge.text() == "Approximate equilibrium" and p.actions_table.rowCount() >= 2
    assert p.cmp_table.rowCount() >= 3 and p.matrix.strategy
    p.save()
    assert len(studio.ctx.solutions.list()) == 1
    p.board.set_text("Kh 7d 2c")               # flop: one-street model, must not be called an equilibrium
    p.iters.setValue(120)
    p.solve()
    wait(p)
    assert p.class_badge.text() == "Heuristic strategy"
    p.n_players.setValue(3)
    p.solve()
    assert "heads-up" in p.status_lbl.text() and not p.busy
    p.solve_pushfold()
    wait(p)
    assert p.pf_solution is not None and "all-in con il" in p.pf_text.text()


def test_trainer_plays_reviews_and_stores_a_hand(studio):
    p = page(studio, "trainer")
    p.start()
    wait(p)
    guard = 0
    while p.outcome is None and guard < 40:
        guard += 1
        wait(p)
        if p.session.hero_to_act:
            assert p.review_box.count() <= 2          # no advice while the hand is being played
            choices = action_choices(p.session.engine)
            pick = next((c for c in choices if c.kind in ("check", "call")), choices[0])
            p._hero_act(pick.kind, pick.to_amount)
            pump()
    wait(p)
    assert p.outcome is not None and p.outcome.hand_id is not None
    assert studio.ctx.hands.count() == 1 and p.score_tiles["hands"].val.text() == "1"
    assert len(studio.ctx.log.decisions("trainer")) == len(p.outcome.reviews) >= 1
    assert p.next_btn.isVisible()
    p.deal()
    wait(p)
    assert p.outcome is None or len(p.session.outcomes) == 2


def test_range_builder_edits_saves_and_compares(studio):
    p = page(studio, "ranges")
    assert p.tiles["pct"].val.text() != "0.0%"                  # default BTN open range is loaded
    p.category.setCurrentIndex(p.category.findData("custom"))
    p._category_changed()
    p.custom.setCurrentText("mio")
    p.notation.setText("TT+, AQs+, AKo:50%")
    p._notation_entered()
    assert p.tiles["combos"].val.text() == "44"                  # 5*6 + 2*4 + 12*0.5
    p.save_slot()
    assert studio.ctx.ranges.custom_names() == ["mio"]
    p.b_text.setText("QQ+, AKs")
    p._b_edited()
    p.view.setCurrentIndex(1)
    p._update()
    assert p.cmp_tiles["both"].val.text() == "22 combo" and p.matrix.compare is not None
    assert p.cmp_tiles["edge"].val.text().startswith("-")        # the tighter range B is ahead
    p.view.setCurrentIndex(3)
    p._update()
    assert p.matrix.heat and len(p.matrix.heat) == 169


def test_drills_grade_answers_and_queue_errors(studio):
    p = page(studio, "drills")
    assert p.list.rowCount() == 9
    p.f_street.setCurrentIndex(3)               # Turn
    p._fill_list()
    assert p.list.rowCount() == 1
    p.f_street.setCurrentIndex(0)
    p._fill_list()
    p.list.selectRow(0)
    p.start()
    assert p.spot is not None and p.bar.isEnabled()
    p._answer("fold", None)
    wait(p)
    assert p.review_holder.isVisible() and p.next_btn.isVisible()
    assert len(studio.ctx.log.decisions("drill")) == 1 and p.tiles["n"].val.text() == "1"
    p.next()
    assert not p.review_holder.isVisible()


def test_uploads_validation_screen_blocks_bad_hands(studio):
    p = page(studio, "uploads")
    p.paste.setPlainText(POKERSTARS)
    p.parse_paste()
    p.paste.setPlainText("questa non è una mano")
    p.parse_paste()
    assert p.queue.rowCount() == 2
    p.queue.selectRow(1)
    assert not p.save_btn.isEnabled()
    p.save_current()
    assert studio.ctx.hands.count() == 0
    p.editor.setPlainText(HAND)                 # the user fixes the text on the validation screen
    p.recheck()
    assert p.save_btn.isEnabled()
    p.queue.selectRow(0)
    assert p.summary.item(10, 1).text() == "+42.5 BB"
    p.save_all()
    assert studio.ctx.hands.count() == 2 and not p.save_btn.isEnabled() and p.open_btn.isEnabled()
    p.open_saved()
    pump()
    assert studio.current == "hands" and studio.pages["hands"].hand is not None


def test_hands_replayer_analysis_notes_edit_and_report(studio, tmp_path):
    from table.record import parse_text

    hid = studio.ctx.hands.add(parse_text(HAND), origin="upload")
    p = page(studio, "hands")
    assert p.list.rowCount() == 1
    p.list.selectRow(0)
    pump()
    assert p.hand.id == hid and p.rp.pos == 0
    p._next_street()
    assert int(p.rp.street) == 1 and len(p.table_view.board) == 3
    p._step(-1)
    assert int(p.rp.street) == 0
    p._goto(10 ** 6)
    assert p.rp.at_end and "fine della mano" in p.step_lbl.text()
    p.f_pos.setCurrentText("BB")
    p.reload()
    assert p.list.rowCount() == 0
    p.reset_filters()
    assert p.list.rowCount() == 1
    p.analyse()
    wait(p)
    assert len(p.reviews) == 4 and studio.ctx.hands.get(hid).analysis is not None
    assert len(studio.ctx.log.decisions("review")) == 4
    p._goto(p.reviews[1].step)
    assert p.tiles["equity"].val.text().endswith("%") and p.alt_btn.isEnabled()
    p.alternatives()
    wait(p)
    assert p.alt_table.rowCount() >= 2
    p.notes.setPlainText("da rivedere")
    p.save_notes()
    assert studio.ctx.hands.get(hid).notes == "da rivedere"
    # reports on this hand, with exports
    p.report_selection()
    pump()
    r = studio.pages["reports"]
    assert studio.current == "reports" and r.report.hands == 1 and r.pdf_btn.isEnabled()
    from reports import write_csv, write_pdf
    assert write_csv(r.report, tmp_path / "r.csv").read_text(encoding="utf-8-sig").startswith("sezione;")
    assert write_pdf(r.report, tmp_path / "r.pdf").read_bytes().startswith(b"%PDF")
    # editing the hand drops the analysis that no longer applies
    p = page(studio, "hands")
    p.editor.setPlainText(HAND.replace("AsKd", "QsQd"))
    p.save_edit()
    stored = studio.ctx.hands.get(hid)
    assert stored.hero_class == "QQ" and stored.analysis is None and studio.ctx.log.decisions("review") == []
    p.editor.setPlainText("players: 6\nhero: BTN AsAs\n")
    p.save_edit()
    assert "non valida" in p.status_lbl.text() and studio.ctx.hands.get(hid).hero_class == "QQ"


def test_coaching_explains_with_computed_facts(studio):
    p = page(studio, "coaching")
    assert p.list.count() == 8
    p.list.setCurrentRow(p.keys.index("sizing"))
    p.explain()
    wait(p)
    assert "Spiegazione pronta" in p.status_lbl.text() and p.ex_box.count() > 4
    p.list.setCurrentRow(p.keys.index("bluff"))
    p.inputs["hand"].setText("non una mano")
    p.explain()
    wait(p)
    assert p.status_lbl.property("tone") == "bad"              # bad input is reported, not hidden
    assert p.ins_box.count() >= 3


def test_classic_tools_keep_their_own_theme(studio):
    sheet = studio.styleSheet()
    studio.open_classic(2)
    pump()
    assert studio.classic.isVisible() and studio.classic.styleSheet() and studio.styleSheet() == sheet
    assert QApplication.instance().styleSheet() == ""
