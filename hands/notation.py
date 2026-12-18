"""Write a :class:`~table.record.HandRecord` in EFFE's text notation (inverse of ``parse_text``)."""

from __future__ import annotations

from core.cards import card_str
from table.actions import ActionType, Street
from table.record import HandRecord


def _n(x: float) -> str:
    return f"{x:.4f}".rstrip("0").rstrip(".")


def record_to_text(rec: HandRecord) -> str:
    cfg = rec.config
    eng = rec.engine()
    pos = cfg.positions
    stacks = [s.stack for s in cfg.seats]
    common = max(set(stacks), key=stacks.count)
    out = [f"players: {cfg.n_players}", f"blinds: {_n(cfg.small_blind)}/{_n(cfg.big_blind)}"]
    if cfg.ante:
        out.append(f"ante: {_n(cfg.ante)}")
    if cfg.bb_ante:
        out.append(f"bb ante: {_n(cfg.bb_ante)}")
    out.append(f"stacks: {_n(common)}")
    hero = cfg.seats[cfg.hero_seat]
    out.append(f"hero: {pos[cfg.hero_seat]}" + (" " + "".join(card_str(c) for c in hero.hole) if hero.hole else ""))
    for i, s in enumerate(cfg.seats):
        if s.stack != common:
            out.append(f"stack {pos[i]}: {_n(s.stack)}")
        default = "Hero" if i == cfg.hero_seat else pos[i]
        if s.name and s.name != default and not s.name.startswith("Giocatore "):
            out.append(f"name {pos[i]}: {s.name}")
        if s.hole and i != cfg.hero_seat:
            out.append(f"cards {pos[i]}: " + "".join(card_str(c) for c in s.hole))
    street = None
    for a in eng.actions:
        if a.type.is_post:
            continue
        if a.street != street:
            street = a.street
            head = street.label.upper()
            if street != Street.PREFLOP:
                lo = {Street.FLOP: 0, Street.TURN: 3, Street.RIVER: 4}[street]
                cards = rec.board[lo: street.board_cards]
                if cards:
                    head += " " + " ".join(card_str(c) for c in cards)
            out.append(head)
        if a.type == ActionType.FOLD:
            what = "fold"
        elif a.type == ActionType.CHECK:
            what = "check"
        elif a.type == ActionType.CALL:
            what = "call"
        elif a.type == ActionType.BET:
            what = f"bet {_n(a.to_amount)}"
        else:
            what = f"raise {_n(a.to_amount)}"
        out.append(f"{a.position}: {what}")
    # board cards of streets without any action (all-in run-outs, checked-down imports)
    shown = {Street.PREFLOP: 0, Street.FLOP: 3, Street.TURN: 4, Street.RIVER: 5}.get(street or Street.PREFLOP, 0)
    for st, lo in ((Street.FLOP, 0), (Street.TURN, 3), (Street.RIVER, 4)):
        if st.board_cards > shown and len(rec.board) >= st.board_cards and eng.complete:
            out.append(f"{st.label.upper()} " + " ".join(card_str(c) for c in rec.board[lo: st.board_cards]))
    if rec.winners:
        out.append("winner: " + " ".join(pos[w] for w in rec.winners))
    if rec.notes:
        out.append(f"note: {rec.notes}")
    return "\n".join(out) + "\n"
