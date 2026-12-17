"""GUI smoke/integration tests (Qt offscreen platform)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QEventLoop, QSettings, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core.cards import parse_cards  # noqa: E402

pytestmark = pytest.mark.gui


def wait(ms=50):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "data"))
    from app.state import AppContext
    from app.theme import ThemeManager
    from app.window import MainWindow

    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    ctx = AppContext(":memory:", settings)
    ThemeManager.apply(app, "dark")
    w = MainWindow(ctx)
    w.show()
    yield w
    w.close()
    ctx.db.close()


def test_window_defaults(window):
    from PySide6.QtCore import Qt
    assert window.width() == 360 and window.height() == 620
    assert window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    window.set_on_top(False)
    assert not window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert window.ctx.get("always_on_top", True) is False


def test_navigation_and_theme(window):
    for i in range(6):
        window.show_page(i)
        assert window.stack.currentIndex() == i
    window.open_settings()
    assert window.stack.currentWidget() is window.settings_page
    window.go_back()
    from app.theme import ThemeManager
    window.toggle_theme()
    assert ThemeManager.current().name == "light"
    window.toggle_theme()
    assert ThemeManager.current().name == "dark"


def test_analyzer_updates_from_shared_state(window):
    c = parse_cards("Ah Kh Qh Jh Th 2c 3d")
    window.ctx.hand.set_all(c[:2], c[2:])
    page = window.pages[0]
    assert page.category.text() == "Royal Flush"
    assert "Nuts attuali" in page.texture.text()


def test_quick_entry_validation(window):
    ed = window.pages[0].editor
    ed.entry.setText("As As")
    ed._apply_entry()
    assert "duplicate" in ed.error.text()
    ed.entry.setText("AsKd Qh7c2d")
    ed._apply_entry()
    assert window.ctx.hand.hole_cards() == parse_cards("AsKd")
    assert window.ctx.hand.board_cards() == parse_cards("Qh7c2d")


def test_equity_runs_in_background_thread(window):
    c = parse_cards("As Ah")
    window.ctx.hand.set_all(c, [])
    page = window.pages[1]
    page.opponents[0].set_range("KK")
    page.method.set_index(2)
    page.iterations.setValue(5000)
    page.seed.setText("42")
    page.run()
    assert page.runner.running
    for _ in range(200):
        if not page.runner.running:
            break
        wait(50)
    assert not page.runner.running
    assert page.hero_eq.text().endswith("%")
    assert "seed 42" in page.method_lbl.text()
    assert window.ctx.last_equity is not None and 0.75 < window.ctx.last_equity < 0.88


def test_equity_input_errors(window):
    window.ctx.hand.clear()
    page = window.pages[1]
    page.run()
    assert "2 carte" in page.error.text()


def test_range_page_send_to_equity(window):
    rp = window.pages[3]
    rp.text.setText("QQ+, AKs")
    rp._apply_text()
    assert rp.current.combo_count() == 22
    rp._send()
    assert window.stack.currentIndex() == 1
    assert window.pages[1].opponents[0].range_edit.text() == "AA, AKs, KK, QQ"


def test_save_hand_and_stats(window):
    sp = window.pages[4]
    from database.models import Session
    s = window.ctx.sessions.create(Session("T", 2, "real"))
    sp.form.reload_sessions()
    sp.form.session.setCurrentIndex(sp.form.session.findData(s.id))
    sp.form.hole.set_cards(parse_cards("As Kd"))
    sp.form.result.setValue(20)
    sp.form.save()
    assert window.ctx.hands.count() == 1
    sp._tab(2)
    assert sp.t_hands.value.text() == "1"
    assert sp.t_bb100.value.text().startswith("1")  # 10 BB in 1 hand -> 1000 bb/100


def test_vision_pipeline_on_synthetic_image(window):
    from vision.calibration import Slot
    from vision.synthetic import CARD_H, CARD_W, render_table

    vp = window.pages[5]
    cards = parse_cards("AsKd Qh7c2d")
    pos = [(380, 400), (450, 400), (250, 200), (320, 200), (390, 200)]
    img = render_table([(c, x, y) for c, (x, y) in zip(cards, pos)])
    vp._set_image(img)
    for n, (x, y) in zip(["hole1", "hole2", "flop1", "flop2", "flop3"], pos):
        vp.profile.set_slot(Slot.from_pixels(n, x - 6, y - 6, CARD_W + 12, CARD_H + 12, 900, 560))
    vp.recognize()
    vp.send_to_hand()
    assert window.ctx.hand.hole_cards() == cards[:2]
    assert window.ctx.hand.board_cards() == cards[2:]
