"""Screenshots and table images → import draft, through EFFE's Vision module.

Vision reads **cards only** (hero hand and board).  Positions, stacks, blinds
and actions are not in the picture as far as EFFE can tell, so the draft
contains explicit ``??`` placeholders that the user must replace on the
validation screen: the hand cannot be saved until they are filled in.
"""

from __future__ import annotations

from pathlib import Path

from core.cards import card_str

from .pipeline import ImportDraft, Issue, _validate

PLACEHOLDER = "??"


def draft_from_read(read, name: str = "") -> ImportDraft:
    hole = [c for c in read.hole if c.certain]
    board = [c for c in read.board if c.certain]
    lines = [f"players: {PLACEHOLDER}", f"blinds: {PLACEHOLDER}/{PLACEHOLDER}", f"stacks: {PLACEHOLDER}",
             f"hero: {PLACEHOLDER} " + "".join(card_str(c.card) for c in hole) if len(hole) == 2
             else f"hero: {PLACEHOLDER}",
             "PREFLOP", f"# azioni preflop: {PLACEHOLDER}"]
    cards = [card_str(c.card) for c in board]
    if len(cards) >= 3:
        lines += ["FLOP " + " ".join(cards[:3]), f"# azioni flop: {PLACEHOLDER}"]
    if len(cards) >= 4:
        lines += ["TURN " + cards[3], f"# azioni turn: {PLACEHOLDER}"]
    if len(cards) >= 5:
        lines += ["RIVER " + cards[4], f"# azioni river: {PLACEHOLDER}"]
    d = ImportDraft("screenshot", "\n".join(lines) + "\n", origin_name=name,
                    stages={"Input": "ok", "Parsing": "ok", "Normalization": "ok"},
                    extra={"read": read.explain(),
                           "confidence": {c.text: round(c.confidence, 3) for c in read.hole + read.board}})
    d.issues.append(Issue("info", "Vision: " + read.explain()))
    if len(hole) != 2:
        d.issues.append(Issue("info", "Carte dell'hero non lette con sicurezza: non sono state inserite."))
    for c in read.uncertain:
        d.issues.append(Issue("info", f"Carta incerta non inserita: {c.text}? "
                                      f"(alternative: {', '.join(map(str, c.alternatives)) or 'nessuna'})"))
    d.issues.append(Issue("info", "Dallo screenshot EFFE legge solo le carte. Sostituisci ogni '??' con i dati "
                                  "reali (giocatori, blind, stack, posizione, azioni) prima di salvare."))
    return _validate(d)


def import_image(path: str | Path) -> ImportDraft:
    from vision.auto_detect import read_table
    from vision.capture import load_image

    path = Path(path)
    try:
        img = load_image(path)
        read = read_table(img)
    except Exception as exc:  # unreadable or unsupported image: reported, never guessed
        return ImportDraft("screenshot", "", None, [Issue("error", f"Immagine non leggibile: {exc}")],
                           {"Input": "ok", "Parsing": "error"}, path.name)
    return draft_from_read(read, path.name)
