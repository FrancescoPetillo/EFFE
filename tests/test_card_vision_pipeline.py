"""End-to-end checks of the card reading pipeline on client-like screenshots.

The images come from ``tests/realistic_tables.py``: hero cards fanned and
partly covered by a name plate with a light frame, chat box, buttons, card
backs — the situation where the first reader found the board but never the
hole cards.  Every test checks the cards that come out, not only that the
code runs: a wrong card inserted is always a failure.
"""

import json
import os
import random

import cv2
import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from core.cards import parse_cards  # noqa: E402
from vision.auto_detect import (  # noqa: E402
    FoundCard, TableRead, draw_overlay, read_table, save_debug,
)
from vision.calibration import CalibrationProfile, Slot  # noqa: E402
from vision.glyphs import default_bank, reset_default_bank  # noqa: E402
from vision.scan_merge import merge_scan  # noqa: E402

from .realistic_tables import client_table, ensure_fonts  # noqa: E402


@pytest.fixture(scope="module")
def bank():
    QApplication.instance() or QApplication([])
    ensure_fonts()          # before the bank: it also draws references with the system fonts
    reset_default_bank()
    return default_bank()


def deal(seed, n_board=None):
    rng = random.Random(seed)
    cards = rng.sample(range(52), 7)
    n = rng.choice([3, 4, 5]) if n_board is None else n_board
    return cards[:2], cards[2:2 + n]


def run(bank, seeds, **kw):
    """(hands with hole right, hands with board right, wrong cards inserted)."""
    ok_h = ok_b = wrong = 0
    for s in seeds:
        hole, board = deal(s)
        r = read_table(client_table(hole, board, **kw), bank)
        ok_h += sorted(r.hole_cards) == sorted(hole)
        ok_b += r.board_cards == board
        wrong += len(set(r.hole_cards + r.board_cards) - set(hole + board))
    return ok_h, ok_b, wrong


# ---------------------------------------------------------------- recognition (client-like tables)
# Reading rates depend on the fonts of the machine (DejaVu on Linux, Arial/Segoe on Windows), so the
# thresholds are prudent; a wrong card read as sure is never accepted.
@pytest.mark.parametrize("variant,min_hole", [
    ({}, 5),                                   # fanned hero cards under a name plate (the reported failure)
    ({"cover": 0.0}, 5),                       # no name plate
    ({"four": True, "font": "Noto Sans"}, 5),  # four-colour deck
    ({"W": 2560, "H": 1440, "scale": 1.6}, 5),  # high resolution
    # small window: the tilted hole-card suits are ~12 px and with Arial-like fonts spade and club
    # stay uncertain (reported, not inserted); the board must still be read
    ({"W": 1280, "H": 800, "scale": 0.8}, 1),
])
def test_client_tables_hole_and_board(bank, variant, min_hole):
    from PySide6.QtGui import QFontDatabase

    assert QFontDatabase.families(), "no fonts: the test tables would have no ranks or suits"
    ok_h, ok_b, wrong = run(bank, range(10), **variant)
    assert wrong == 0
    assert ok_b >= 7, (variant, ok_h, ok_b)
    assert ok_h >= min_hole, (variant, ok_h, ok_b)


def test_client_table_never_turns_board_into_hole(bank):
    """Even when some cards are unsure, cards of the board row are never given as hole cards."""
    for s in range(10):
        hole, board = deal(s)
        r = read_table(client_table(hole, board, scale=0.7), bank)
        assert not set(r.hole_cards) & set(board)
        assert set(r.hole_cards) <= set(hole)


# ---------------------------------------------------------------- coordinates (deterministic images)
# Drawn with OpenCV only: identical on every platform.
POS = [(380, 400), (450, 400), (250, 200), (320, 200), (390, 200), (460, 200), (530, 200)]


def table(cards, scale=1.0, size=(900, 560)):
    from vision.synthetic import CARD_H, CARD_W, render_table

    k = scale
    return render_table([(c, int(x * k), int(y * k)) for c, (x, y) in zip(cards, POS)],
                        size=(int(size[0] * k), int(size[1] * k)), card_size=(int(CARD_W * k), int(CARD_H * k)))


def test_resized_screenshot_same_cards_scaled_coordinates(bank):
    hole, board = parse_cards("Ah Kd"), parse_cards("Qs 7h 2c Td")
    big = table(hole + board, scale=2.0)
    small = cv2.resize(big, (big.shape[1] * 2 // 3, big.shape[0] * 2 // 3), interpolation=cv2.INTER_AREA)
    rb, rs = read_table(big, bank), read_table(small, bank)
    assert rb.board_cards == rs.board_cards == board
    assert rb.hole_cards == rs.hole_cards == hole
    # coordinates are in the pixels of the image that was read: ratio = resize factor
    for cb, cs in zip(rb.board + rb.hole, rs.board + rs.hole):
        assert abs(cb.x * 2 / 3 - cs.x) <= 3 and abs(cb.y * 2 / 3 - cs.y) <= 3
    assert rb.report.image_size == (1800, 1120) and rb.report.processed_size == (1800, 1120)


def test_roi_coordinates_are_in_original_image(bank):
    hole, board = parse_cards("9c 9d"), parse_cards("Ks 8h 3d")
    img = table(hole + board)
    full = read_table(img, bank)
    roi = (150, 120, 600, 420)
    part = read_table(img, bank, roi=roi)
    assert part.report.roi == roi and part.report.processed_size == (600, 420)
    assert part.board_cards == full.board_cards == board
    assert part.hole_cards == full.hole_cards == hole
    for a, b in zip(full.board + full.hole, part.board + part.hole):
        assert (a.x, a.y) == (b.x, b.y)
    # an area that leaves the hero out finds no hole cards and does not invent them
    top = read_table(img, bank, roi=(0, 0, 900, 330))
    assert top.hole == [] and top.board_cards == board


def test_profile_area_and_slots_follow_resolution(bank):
    first = read_table(table(parse_cards("Jc Th 2s 5d 9h")), bank)
    W, H = 900, 560
    prof = CalibrationProfile("t")
    prof.set_table_area((0.1, 0.1, 0.8, 0.85))
    for name, c in zip(("hole1", "hole2", "flop1", "flop2", "flop3"), first.hole + first.board):
        g = c.glyph_h
        prof.set_slot(Slot.from_pixels(name, int(c.x - g), int(c.y - g), int(3 * g), int(4 * g), W, H))
    loaded = CalibrationProfile.from_dict(json.loads(json.dumps(prof.to_dict())))
    assert loaded.table_area == prof.table_area
    # same layout, other cards, twice the resolution: the relative profile still fits
    cards2 = parse_cards("As 4c Qd Qh 6s 7c")
    img2 = table(cards2, scale=2.0)
    roi = loaded.table_area_pixels(W * 2, H * 2)
    assert roi == (180, 112, 1440, 952)
    r = read_table(img2, bank, roi=roi, slots=loaded.slot_pixels(W * 2, H * 2))
    assert r.by_profile
    assert r.hole_cards == cards2[:2]
    assert r.board_cards == cards2[2:5]   # only three board slots were calibrated
    with pytest.raises(ValueError):
        prof.set_table_area((0.5, 0.5, 0.8, 0.8))


def test_hidden_suit_is_not_guessed(bank):
    """Big-index cards whose suit is under the name plate: report, never invent."""
    wrong = 0
    for s in range(6):
        hole, board = deal(s)
        r = read_table(client_table(hole, board, style="lowsuit"), bank)
        wrong += len(set(r.hole_cards + r.board_cards) - set(hole + board))
        assert set(r.board_cards) <= set(board)
        if len(r.hole) < 2:
            assert r.report.problems
    assert wrong == 0


def test_explanations_when_nothing_is_found(bank):
    empty = np.full((600, 900, 3), (30, 90, 30), np.uint8)
    r = read_table(empty, bank)
    assert r.hole == [] and r.board == []
    assert any("Nessun simbolo" in p for p in r.report.problems)
    assert "non trovate" in r.explain()


def test_overlay_and_debug_files(bank, tmp_path):
    img = table(parse_cards("Ah Kd Qs 7h 2c"))
    r = read_table(img, bank)
    ov = draw_overlay(img, r)
    assert ov.shape == img.shape and (ov != img).any()
    for _ in range(3):
        save_debug(tmp_path, img, r, keep=2)
    js = sorted(tmp_path.glob("scan-*.json"))
    assert len(js) == 2 and len(list(tmp_path.glob("*-overlay.png"))) == 2
    data = json.loads(js[-1].read_text(encoding="utf-8"))
    assert data["report"]["image_size"] == [900, 560]
    assert [c["text"] for c in data["board"]] == ["Qs", "7h", "2c"]


def test_scan_image_picks_the_monitor_with_the_table(bank, tmp_path):
    from app.pages.table import scan_image

    hole, board = parse_cards("8s 8d"), parse_cards("Ac 5h Jd")
    desk = np.full((900, 1440, 3), (200, 120, 40), np.uint8)
    out = scan_image([(1, desk), (2, table(hole + board))], tmp_path, None)
    assert out["monitor"] == 2 and out["monitors"] == [1, 2]
    assert out["hole"] == hole and out["board"] == board
    assert out["overlay"].shape == (560, 900, 3)
    assert out["debug"] and (tmp_path / "debug").exists()


def test_report_text_lists_every_stage(bank, tmp_path):
    from app.components.scan_details import report_text
    from app.pages.table import scan_image

    out = scan_image(table(parse_cards("Ah Kd Qs 7h 2c")), tmp_path, None, debug=False)
    txt = report_text(out)
    for part in ("900×560", "Immagine elaborata", "zone chiare", "coppie valore+seme", "mano1", "flop1"):
        assert part in txt


# ---------------------------------------------------------------- scan → table rules
def fc(text, score=0.9, margin=0.3, x=0):
    return FoundCard(parse_cards(text)[0], x, 0, 20, score, margin, score, margin)


def tread(hole=(), board=(), uncertain=()):
    r = TableRead()
    r.hole = [fc(t, x=i) for i, t in enumerate(hole)]
    r.board = [fc(t) for t in board]
    r.uncertain = [fc(t, 0.5, 0.01) for t in uncertain]
    return r


def test_merge_new_hand_replaces_everything():
    plan = merge_scan(parse_cards("2c 3d"), parse_cards("4h 5h 6h"), set(), tread(["Ah", "Kd"], []))
    hole, board = plan.apply(True)
    assert hole == parse_cards("Ah Kd") and board == [None] * 5
    assert plan.new_hand and not plan.conflicts


def test_merge_shorter_board_does_not_erase_a_street():
    cur_board = parse_cards("Qs 7h 2c Td")
    plan = merge_scan(parse_cards("Ah Kd"), cur_board, set(), tread(["Ah", "Kd"], ["Qs", "7h", "2c"]))
    hole, board = plan.apply(True)
    assert board[:4] == cur_board and not plan.new_hand


def test_merge_board_only_is_transferred_and_hole_reported_missing():
    plan = merge_scan([None, None], [None] * 5, set(), tread([], ["Qs", "7h", "2c"]))
    hole, board = plan.apply(True)
    assert hole == [None, None] and board[:3] == parse_cards("Qs 7h 2c")
    assert "le tue carte" in plan.describe()


def test_merge_rejects_duplicates_and_incomplete_board():
    plan = merge_scan([None, None], [None] * 5, set(), tread(["Ah", "Kd"], ["Ah", "7h", "2c"]))
    hole, board = plan.apply(True)
    assert parse_cards("Ah")[0] not in hole + board
    assert "due volte" in plan.describe()
    plan = merge_scan([None, None], [None] * 5, set(), tread(["Ah", "Kd"], ["Qs", "7h"]))
    hole, board = plan.apply(True)
    assert board == [None] * 5 and "incompleto" in plan.describe()


def test_merge_uncertain_cards_are_never_inserted():
    plan = merge_scan([None, None], [None] * 5, set(), tread([], [], uncertain=["5s", "Jd"]))
    hole, board = plan.apply(True)
    assert hole == [None, None] and board == [None] * 5
    assert "5s?" in plan.describe()


def test_merge_manual_cards_need_confirmation():
    manual = {"hole0", "hole1", "board0"}
    cur_h, cur_b = parse_cards("As Ad"), parse_cards("Kc") + [None] * 4
    read = tread(["Ah", "Kd"], ["Qs", "7h", "2c"])
    plan = merge_scan(cur_h, cur_b, manual, read)
    assert {k for k, _o, _n in plan.conflicts} == manual
    assert "a mano" in plan.conflict_text()
    hole, board = plan.apply(False)
    assert hole == cur_h and board[0] == cur_b[0]
    assert parse_cards("Kc")[0] in board and len({c for c in hole + board if c is not None}) == \
        len([c for c in hole + board if c is not None])
    plan = merge_scan(cur_h, cur_b, manual, read)
    hole, board = plan.apply(True)
    assert hole == parse_cards("Ah Kd") and board[:3] == parse_cards("Qs 7h 2c")


def test_merge_single_hole_card_fills_an_empty_slot():
    plan = merge_scan([parse_cards("Ah")[0], None], [None] * 5, set(), tread(["Kd"], []))
    hole, _ = plan.apply(True)
    assert hole == parse_cards("Ah Kd")
