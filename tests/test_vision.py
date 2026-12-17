import json

import numpy as np
import pytest

from core.cards import card_str, parse_cards
from vision.calibration import CalibrationProfile, Slot, list_profiles
from vision.capture import load_image, save_image
from vision.card_detector import CardDetector, TemplateSet, bundled_templates_dir, generate_default_templates
from vision.synthetic import CARD_H, CARD_W, render_table

POS = [(380, 400), (450, 400), (250, 200), (320, 200), (390, 200), (460, 200), (530, 200)]
NAMES = ["hole1", "hole2", "flop1", "flop2", "flop3", "turn", "river"]


def make_profile(img_w=900, img_h=560, pad=6, card=(CARD_W, CARD_H), pos=POS):
    p = CalibrationProfile("test")
    for name, (x, y) in zip(NAMES, pos):
        p.set_slot(Slot.from_pixels(name, x - pad, y - pad, card[0] + 2 * pad, card[1] + 2 * pad, img_w, img_h))
    return p


@pytest.fixture(scope="module")
def default_set():
    ts = TemplateSet("default", bundled_templates_dir() / "default")
    assert ts.complete, "eseguire tools/make_templates.py"
    return ts


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_detects_all_cards_on_synthetic_table(default_set, seed):
    rng = np.random.default_rng(seed)
    cards = [int(c) for c in rng.choice(52, size=7, replace=False)]
    img = render_table([(c, x, y) for c, (x, y) in zip(cards, POS)], noise=4.0, seed=seed)
    det = CardDetector(default_set).detect(img, make_profile())
    assert [d.card for d in det] == cards
    assert all(d.confidence > 0.9 and not d.needs_review for d in det)


def test_scaled_cards_are_recognised(default_set):
    cards = parse_cards("As Td 7h 7c 2s Kd Qc")
    size = (72, 101)  # 20% bigger than templates
    pos = [(380, 380), (460, 380), (200, 180), (285, 180), (370, 180), (455, 180), (540, 180)]
    img = render_table([(c, x, y) for c, (x, y) in zip(cards, pos)], card_size=size, noise=3.0)
    det = CardDetector(default_set).detect(img, make_profile(card=size, pos=pos))
    assert [card_str(d.card) for d in det] == [card_str(c) for c in cards]


def test_all_52_templates_are_distinguishable(default_set):
    det = CardDetector(default_set)
    from vision.synthetic import render_card
    for c in range(52):
        card, conf, margin = det.match(np.pad(render_card(c), ((5, 5), (5, 5), (0, 0)), constant_values=40))
        assert card == c, f"{card_str(c)} riconosciuta come {card_str(card)}"
        assert margin > 0.01


def test_empty_slots(default_set):
    cards = parse_cards("As Kd Qh Jc Ts")
    img = render_table([(c, x, y) for c, (x, y) in zip(cards, POS[:5])])
    det = CardDetector(default_set).detect(img, make_profile())
    assert [d.empty for d in det] == [False] * 5 + [True, True]
    assert det[-1].card_text == "vuoto"


def test_learn_custom_template_set(tmp_path, default_set):
    """A table with a different look is learned from one labelled capture."""
    from vision.synthetic import render_card
    import cv2

    def alt(c):  # different style: inverted colours
        return 255 - render_card(c)

    cards = parse_cards("Ah Kh Qh Jh Th 9h 8h")
    img = np.full((560, 900, 3), 30, np.uint8)
    for c, (x, y) in zip(cards, POS):
        img[y:y + CARD_H, x:x + CARD_W] = alt(c)
    prof = make_profile(pad=0)
    custom = TemplateSet("custom", tmp_path / "custom")
    det = CardDetector.__new__(CardDetector)
    det.templates = custom
    for slot, c in zip(prof.slots, cards):
        det.learn(img, slot, c, prof)
    assert len(TemplateSet("custom", tmp_path / "custom").templates) == 7
    res = CardDetector(custom).detect(img, make_profile(pad=4))
    assert [d.card for d in res] == cards


def test_profile_roundtrip_and_validation(tmp_path):
    p = make_profile()
    path = p.save(tmp_path)
    q = CalibrationProfile.load(path)
    assert [s.name for s in q.slots] == NAMES
    assert json.loads(path.read_text())["format"] == "effe-calibration"
    assert [x.name for x in list_profiles(tmp_path)] == ["test"]
    with pytest.raises(ValueError):
        p.set_slot(Slot("hole1", 0.9, 0.9, 0.5, 0.5))
    with pytest.raises(ValueError):
        p.set_slot(Slot("bogus", 0, 0, 0.1, 0.1))


def test_image_io_roundtrip(tmp_path):
    img = render_table([(0, 10, 10)], size=(100, 120))
    save_image(img, tmp_path / "àccentata" / "x.png")
    assert np.array_equal(load_image(tmp_path / "àccentata" / "x.png"), img)
    with pytest.raises(ValueError):
        load_image(tmp_path / "missing.png")


def test_generate_default_templates(tmp_path):
    assert generate_default_templates(tmp_path / "t") == 52
    assert TemplateSet("x", tmp_path / "t").complete
