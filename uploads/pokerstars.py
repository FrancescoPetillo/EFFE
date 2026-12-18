"""Parser for the publicly documented PokerStars-style text hand history.

Only what the file states is used: seats, stacks, button, blinds/antes, the
hero's cards (``Dealt to``), the action lines, shown cards and collected pots.
Anything the engine cannot reproduce exactly is reported as an issue.
"""

from __future__ import annotations

import re
from datetime import datetime

from core.cards import CardError, parse_cards
from table.actions import ActionType
from table.config import SeatConfig, TableConfig, TableError
from table.engine import HandEngine, IllegalAction
from table.record import HandRecord

_MONEY = r"[$€£]?([0-9][0-9,]*(?:\.[0-9]+)?)"
_HEAD = re.compile(r"Hand #(\d+).*?\(\s*" + _MONEY + r"\s*/\s*" + _MONEY, re.I)
_DATE = re.compile(r"(\d{4})[/-](\d{2})[/-](\d{2})\s+(\d{1,2}):(\d{2}):(\d{2})")
_BUTTON = re.compile(r"Seat #(\d+) is the button", re.I)
_SEAT = re.compile(r"^Seat (\d+): (.+?) \(\s*" + _MONEY + r" in chips\)(.*)$")
_DEALT = re.compile(r"^Dealt to (.+?) \[(.+?)\]")
_BOARD = re.compile(r"^\*\*\* (FLOP|TURN|RIVER) \*\*\*.*\[([^\]]+)\]\s*$")
_ACT = re.compile(r"^(.+?): (folds|checks|calls|bets|raises|posts|shows|mucks|doesn't show|sits out|is sitting out)"
                  r"(.*)$")
_COLLECT = re.compile(r"^(.+?) collected " + _MONEY)


def _num(text: str) -> float:
    return float(text.replace(",", ""))


def looks_like(text: str) -> bool:
    return bool(re.search(r"Hand #\d+", text)) and "*** HOLE CARDS ***" in text


def split_hands(text: str) -> list[str]:
    parts = re.split(r"(?m)^(?=\S.*Hand #\d+)", text)
    return [p.strip() for p in parts if "*** HOLE CARDS ***" in p]


def parse(text: str) -> tuple[HandRecord, list[str]]:
    """Return the reconstructed hand and a list of warnings.  Raises ``TableError`` on failure."""
    lines = [ln.rstrip() for ln in text.strip().splitlines() if ln.strip()]
    warnings: list[str] = []
    head = _HEAD.search(lines[0]) if lines else None
    if head is None:
        raise TableError("Intestazione non riconosciuta (attesa: 'Hand #… (sb/bb)')")
    sb, bb = _num(head.group(2)), _num(head.group(3))
    played = None
    d = _DATE.search(lines[0])
    if d:
        played = datetime(*map(int, d.groups())).isoformat(timespec="seconds")
    else:
        warnings.append("Data della mano non presente: usata la data di importazione")
    button = None
    seats: list[tuple[int, str, float]] = []
    sitting_out: set[str] = set()
    i = 1
    while i < len(lines) and not lines[i].startswith("*** HOLE CARDS"):
        ln = lines[i]
        b = _BUTTON.search(ln)
        if b:
            button = int(b.group(1))
        m = _SEAT.match(ln)
        if m:
            if "sitting out" in m.group(4):
                sitting_out.add(m.group(2))
            else:
                seats.append((int(m.group(1)), m.group(2), _num(m.group(3))))
        i += 1
    pre = lines[1:i]
    ante = 0.0
    posted: dict[str, list[str]] = {}
    for ln in pre:
        m = _ACT.match(ln)
        if not m:
            continue
        if m.group(2) in ("sits out", "is sitting out"):
            sitting_out.add(m.group(1))
        if m.group(2) == "posts":
            posted.setdefault(m.group(1), []).append(m.group(3))
            a = re.search(r"the ante " + _MONEY, m.group(3))
            if a:
                ante = _num(a.group(1))
    seats = [s for s in seats if s[1] not in sitting_out]
    if len(seats) < 2:
        raise TableError("Servono almeno due giocatori con stack dichiarato")
    if button is None:
        raise TableError("Posizione del button non indicata")
    seats.sort()
    numbers = [s[0] for s in seats]
    if button not in numbers:
        # dead button: the nearest seated player before it acts as the button for positions
        prev = [n for n in numbers if n < button]
        button = prev[-1] if prev else numbers[-1]
        warnings.append("Il button è su un posto vuoto: posizioni calcolate dal giocatore precedente")
    names = [s[1] for s in seats]
    cfg = TableConfig(name="Mano importata", small_blind=sb, big_blind=bb, ante=ante,
                      seats=[SeatConfig(n, st) for _k, n, st in seats], dealer_seat=numbers.index(button))
    hero_name = None
    shown: dict[str, tuple[int, int]] = {}
    board: list[int] = []
    winners: list[str] = []
    body = lines[i:]
    for ln in body:
        m = _DEALT.match(ln)
        if m:
            hero_name = m.group(1)
            try:
                c = parse_cards(m.group(2))
                shown[hero_name] = (c[0], c[1])
            except (CardError, IndexError):
                warnings.append(f"Carte dell'hero non leggibili: {m.group(2)!r}")
        m = _BOARD.match(ln)
        if m:
            cards = parse_cards(m.group(2))
            board = board + cards if m.group(1) != "FLOP" else cards
        m = _ACT.match(ln)
        if m and m.group(2) == "shows":
            c = re.search(r"\[([^\]]+)\]", m.group(3))
            if c and m.group(1) in names:
                try:
                    cc = parse_cards(c.group(1))
                    if len(cc) == 2:
                        shown[m.group(1)] = (cc[0], cc[1])
                except CardError:
                    warnings.append(f"Carte mostrate non leggibili: {ln!r}")
        m = _COLLECT.match(ln)
        if m and m.group(1) in names and m.group(1) not in winners:
            winners.append(m.group(1))
    if hero_name is None or hero_name not in names:
        raise TableError("Riga 'Dealt to …' mancante: impossibile sapere chi è l'hero")
    cfg.hero_seat = names.index(hero_name)
    for n, h in shown.items():
        cfg.seats[names.index(n)].hole = h
    try:
        cfg.validate()
        eng = HandEngine(cfg, board)
    except (TableError, CardError) as exc:
        raise TableError(str(exc)) from None
    # blinds posted by the file must be the ones the engine posts from the button position
    for a in eng.actions:
        if a.type in (ActionType.POST_SB, ActionType.POST_BB):
            who = names[a.seat]
            kind = "small blind" if a.type == ActionType.POST_SB else "big blind"
            if not any(kind in p for p in posted.get(who, [])):
                raise TableError(f"I blind del file non corrispondono alle posizioni: {who} dovrebbe postare "
                                 f"lo {kind}. Mani con blind morti o straddle non sono supportate.")
    for ln in body:
        if ln.startswith("*** SUMMARY"):
            break
        m = _ACT.match(ln)
        if not m or m.group(1) not in names:
            continue
        who, verb, rest = names.index(m.group(1)), m.group(2), m.group(3)
        if verb in ("posts", "shows", "mucks", "doesn't show", "sits out", "is sitting out"):
            continue
        try:
            if eng.to_act is None:
                warnings.append(f"Azione dopo la fine della mano ignorata: {ln!r}")
                continue
            if verb == "folds":
                eng.act(ActionType.FOLD, seat=who)
            elif verb == "checks":
                eng.act(ActionType.CHECK, seat=who)
            elif verb == "calls":
                eng.act(ActionType.CALL, seat=who)
            elif verb == "bets":
                eng.act(ActionType.BET, _num(re.search(_MONEY, rest).group(1)), seat=who)
            elif verb == "raises":
                to = re.search(r"to " + _MONEY, rest)
                if to is None:
                    raise TableError(f"Rilancio senza importo finale: {ln!r}")
                eng.act(ActionType.RAISE, _num(to.group(1)), seat=who)
        except IllegalAction as exc:
            raise TableError(f"{ln!r}: {exc}") from None
    rake = re.search(r"Rake " + _MONEY, text)
    if rake and _num(rake.group(1)) > 0:
        warnings.append(f"Rake di {rake.group(1)} non modellato: il risultato è calcolato senza rake")
    rec = HandRecord(cfg, list(eng.inputs), board, [names.index(w) for w in winners] or None, "real",
                     played_at=played or datetime.now().isoformat(timespec="seconds"))
    rec.validate()
    return rec, warnings
