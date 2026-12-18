"""Calibration-free card reading (vision.auto_detect) on rendered tables."""

import os
import random

import numpy as np
import pytest

from core.cards import parse_cards
from vision.auto_detect import assign_roles, detect_cards, find_faces, learn_correction, read_table
from vision.glyphs import GlyphBank, default_bank, hershey_glyphs, shape_glyphs
from vision.synthetic import render_card, render_table

POS = [(380, 400), (450, 400), (250, 200), (320, 200), (390, 200), (460, 200), (530, 200)]


@pytest.fixture(scope="module")
def bank():
    # built-in references only: deterministic, no Qt needed
    b = GlyphBank()
    for label, m in list(hershey_glyphs()) + list(shape_glyphs()):
        b.add_mask(label, m)
    return b


@pytest.mark.parametrize("seed", range(8))
def test_reads_hole_and_board_without_calibration(bank, seed):
    rng = random.Random(seed)
    cards = rng.sample(range(52), 7)
    n_board = rng.choice([0, 3, 4, 5])
    placed = list(zip(cards[:2] + cards[2:2 + n_board], POS[:2] + POS[2:2 + n_board]))
    img = render_table([(c, x, y) for c, (x, y) in placed], noise=3.0, seed=seed)
    r = read_table(img, bank)
    assert r.hole_cards == cards[:2]
    assert r.board_cards == cards[2:2 + n_board]


def test_scaled_table(bank):
    cards = parse_cards("Td 9c Ah Ks 2d")
    img = render_table([(c, x, y) for c, (x, y) in zip(cards, [(500, 520), (580, 520), (330, 240),
                                                                 (420, 240), (510, 240)])],
                       size=(1200, 720), card_size=(78, 109))
    r = read_table(img, bank)
    assert r.hole_cards == cards[:2] and r.board_cards == cards[2:]


def test_empty_felt_has_no_cards(bank):
    img = render_table([], noise=4.0)
    r = read_table(img, bank)
    assert r.hole == [] and r.board == [] and r.summary() == "Nessuna carta trovata"


def test_faces_found_and_ten_is_read(bank):
    img = render_table([(parse_cards("Th")[0], 100, 100)])
    assert len(find_faces(img)) == 1
    assert [c.text for c in detect_cards(img, bank)] == ["Th"]


def test_hero_pair_is_the_bottom_one(bank):
    cards = parse_cards("As Ad 7c 7d")
    # two pairs of cards: the bottom one is the hero's
    img = render_table([(cards[0], 380, 420), (cards[1], 450, 420), (cards[2], 60, 60), (cards[3], 130, 60)])
    r = read_table(img, bank)
    assert r.hole_cards == cards[:2]
    assert sorted(c.text for c in r.others) == ["7c", "7d"]


def test_learning_a_correction_adds_glyphs(bank):
    img = render_table([(parse_cards("Kh")[0], 100, 100)])
    found = detect_cards(img, bank)[0]
    before = len(bank)
    learn_correction(found, parse_cards("Kd")[0], bank)
    assert len(bank) == before + 2
    assert "s:d" in bank.labels[-1]


def test_default_bank_with_qt_fonts():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])  # noqa: F841
    from vision import glyphs

    glyphs.reset_default_bank()
    b = default_bank()
    assert len(b) > 200
    m = b.match((render_card(parse_cards("Qs")[0])[3:30, 3:25].mean(axis=2) < 100).astype(np.uint8))
    assert m is not None
