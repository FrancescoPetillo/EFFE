"""How a scan result goes onto the Tavolo screen.

Pure logic, no Qt: given the cards already on the table, which of them the
user typed by hand, and a :class:`~vision.auto_detect.TableRead`, decide what
the table becomes.

Rules
-----
* Only cards read with certainty are inserted; uncertain ones are reported
  with their alternatives, never guessed.
* A card read twice is dropped (both copies): a duplicate means one of the two
  reads is wrong and we cannot tell which.
* A board must be 3, 4 or 5 cards; a shorter row is reported as incomplete.
* New hole cards mean a new hand: the old board goes away.  With the same hole
  cards a shorter board read never erases streets already on the table.
* Slots filled by hand are never overwritten silently: every change to them
  is listed in ``conflicts`` and applied only with ``apply(confirm=True)``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from core.cards import card_str

HOLE_KEYS = ("hole0", "hole1")
BOARD_KEYS = ("board0", "board1", "board2", "board3", "board4")
SLOT_LABEL = {"hole0": "carta 1", "hole1": "carta 2", "board0": "flop 1", "board1": "flop 2",
              "board2": "flop 3", "board3": "turn", "board4": "river"}


def _txt(card: int | None) -> str:
    return "vuoto" if card is None else card_str(card)


@dataclass
class MergePlan:
    hole: list[int | None]
    board: list[int | None]
    found: dict[str, object] = field(default_factory=dict)        # slot key -> FoundCard placed by the scan
    conflicts: list[tuple[str, int | None, int | None]] = field(default_factory=list)  # (slot, manual, scanned)
    uncertain: list[object] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    new_hand: bool = False
    _old: dict[str, int | None] = field(default_factory=dict)

    @property
    def changed(self) -> bool:
        return any(self._old.get(k) != v for k, v in self._slots().items())

    def _slots(self) -> dict[str, int | None]:
        return {**dict(zip(HOLE_KEYS, self.hole)), **dict(zip(BOARD_KEYS, self.board))}

    def conflict_text(self) -> str:
        return "\n".join(f"• {SLOT_LABEL[k]}: {_txt(old)} (a mano) → {_txt(new)} (letta)"
                         for k, old, new in self.conflicts)

    def apply(self, confirm: bool) -> tuple[list[int | None], list[int | None]]:
        """Final hole/board.  Without ``confirm`` the cards typed by hand stay."""
        slots = self._slots()
        if not confirm:
            for k, old, _new in self.conflicts:
                slots[k] = old
                self.found.pop(k, None)
            # a kept manual card wins over the same card read in another slot
            manual_vals = {old for _k, old, _n in self.conflicts if old is not None}
            keep = {k for k, _o, _n in self.conflicts}
            for k in list(slots):
                if k not in keep and slots[k] in manual_vals:
                    slots[k] = None
                    self.found.pop(k, None)
        hole = [slots[k] for k in HOLE_KEYS]
        board = [slots[k] for k in BOARD_KEYS]
        # never leave a gap inside the board
        for i in range(5):
            if board[i] is None:
                for j in range(i + 1, 5):
                    if board[j] is not None and BOARD_KEYS[j] in self.found:
                        board[j] = None
                        self.found.pop(BOARD_KEYS[j], None)
                break
        return hole, board

    def describe(self) -> str:
        parts = []
        if self.missing:
            parts.append("Mancano: " + ", ".join(self.missing))
        if self.uncertain:
            parts.append("Incerte (non inserite): " + ", ".join(
                f"{c.text}?" + (f" o {'/'.join(c.alternatives)}" if getattr(c, 'alternatives', None) else "")
                for c in self.uncertain))
        if self.rejected:
            parts.append("Scartate: " + "; ".join(self.rejected))
        return " · ".join(parts)


def merge_scan(cur_hole: list[int | None], cur_board: list[int | None], manual: set[str], read) -> MergePlan:
    cur_hole = (list(cur_hole) + [None, None])[:2]
    cur_board = (list(cur_board) + [None] * 5)[:5]
    old = {**dict(zip(HOLE_KEYS, cur_hole)), **dict(zip(BOARD_KEYS, cur_board))}
    plan = MergePlan(list(cur_hole), list(cur_board), uncertain=list(read.uncertain), _old=old)

    # 1. validate what was read
    hole_found = list(read.hole)
    board_found = list(read.board)
    seen: dict[int, int] = {}
    for f in hole_found + board_found:
        seen[f.card] = seen.get(f.card, 0) + 1
    dups = {c for c, n in seen.items() if n > 1}
    if dups:
        plan.rejected.append("lette due volte: " + ", ".join(card_str(c) for c in sorted(dups)))
        hole_found = [f for f in hole_found if f.card not in dups]
        board_found = [f for f in board_found if f.card not in dups]
    if 0 < len(board_found) < 3:
        plan.rejected.append(f"board incompleto ({len(board_found)} carte lette)")
        board_found = []
    board_found = board_found[:5]

    cur_hole_set = {c for c in cur_hole if c is not None}
    cur_board_cards = []
    for c in cur_board:
        if c is None:
            break
        cur_board_cards.append(c)
    scanned_board = [f.card for f in board_found]

    # 2. new hand or same hand?
    if len(hole_found) == 2:
        plan.new_hand = {f.card for f in hole_found} != cur_hole_set
    else:
        n = min(len(cur_board_cards), len(scanned_board))
        plan.new_hand = n > 0 and cur_board_cards[:n] != scanned_board[:n]
        if hole_found and cur_hole_set and len(cur_hole_set) == 2 and hole_found[0].card not in cur_hole_set:
            plan.new_hand = True

    new: dict[str, int | None] = dict(old)
    placed: dict[str, object] = {}
    if plan.new_hand:
        new = {k: None for k in old}
    # hole
    if len(hole_found) == 2:
        if plan.new_hand:
            for k, f in zip(HOLE_KEYS, sorted(hole_found, key=lambda f: f.x)):
                new[k], placed[k] = f.card, f
        else:   # same cards (maybe in another order): keep the slots, refresh the reads
            for k in HOLE_KEYS:
                f = next((f for f in hole_found if f.card == new[k]), None)
                if f is not None:
                    placed[k] = f
    elif len(hole_found) == 1:
        f = hole_found[0]
        if f.card in {new[k] for k in HOLE_KEYS}:
            placed[next(k for k in HOLE_KEYS if new[k] == f.card)] = f
        else:
            empty = next((k for k in HOLE_KEYS if new[k] is None), None)
            if empty is not None:
                new[empty], placed[empty] = f.card, f
    # board: a read row replaces the streets it covers, never erases later ones of the same hand
    for k, f in zip(BOARD_KEYS, board_found):
        new[k], placed[k] = f.card, f

    # 3. hand-typed slots are not overwritten without confirmation
    for k in HOLE_KEYS + BOARD_KEYS:
        if k in manual and old[k] is not None and new[k] != old[k]:
            plan.conflicts.append((k, old[k], new[k]))

    # 4. a card can only be in one slot
    vals = [v for v in new.values() if v is not None]
    if len(vals) != len(set(vals)):
        for k in list(placed):
            v = new[k]
            if sum(1 for x in new.values() if x == v) > 1:
                plan.rejected.append(f"{card_str(v)} già presente sul tavolo")
                new[k] = old[k] if old[k] != v else None
                placed.pop(k)

    plan.hole = [new[k] for k in HOLE_KEYS]
    plan.board = [new[k] for k in BOARD_KEYS]
    plan.found = placed
    hole_n = sum(1 for c in plan.hole if c is not None)
    if hole_n < 2:
        plan.missing.append("le tue carte" if hole_n == 0 else "una delle tue carte")
    if not board_found and not cur_board_cards and read.others:
        plan.missing.append("board (carte viste ma non in fila)")
    return plan
