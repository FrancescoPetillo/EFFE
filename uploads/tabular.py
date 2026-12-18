"""CSV and JSON hand files.

CSV: one hand per row, header required.  Columns (all optional except
``preflop``)::

    played_at, players, sb, bb, ante, stacks, hero, hero_cards,
    preflop, flop, flop_actions, turn, turn_actions, river, river_actions,
    winner, notes

``hero`` is the hero's position; action columns hold EFFE action lines
separated by ``|`` or ``;`` (``UTG: raise 2.5 | BTN: call``); ``flop`` /
``turn`` / ``river`` hold the cards dealt on that street.

JSON: an ``effe-hand`` object, a list of them, ``{"hands": [...]}``, or objects
with the same keys as the CSV columns.
"""

from __future__ import annotations

import csv
import io
import json

from table.config import TableError

COLUMNS = ("played_at", "players", "sb", "bb", "ante", "stacks", "hero", "hero_cards", "preflop", "flop",
           "flop_actions", "turn", "turn_actions", "river", "river_actions", "winner", "notes")


def row_to_text(row: dict) -> tuple[str, list[str]]:
    """Normalise a CSV/JSON row into EFFE text notation.  Returns ``(text, missing fields)``."""
    g = {str(k).strip().lower(): ("" if v is None else str(v).strip()) for k, v in row.items()}
    missing = []
    lines = []
    if g.get("players"):
        lines.append(f"players: {g['players']}")
    else:
        missing.append("numero di giocatori")
    if g.get("sb") and g.get("bb"):
        lines.append(f"blinds: {g['sb']}/{g['bb']}")
    else:
        missing.append("blind")
    if g.get("ante"):
        lines.append(f"ante: {g['ante']}")
    if g.get("stacks"):
        lines.append(f"stacks: {g['stacks']}")
    else:
        missing.append("stack")
    if g.get("hero"):
        lines.append(f"hero: {g['hero']} {g.get('hero_cards', '')}".rstrip())
    else:
        missing.append("posizione dell'hero")
    if not g.get("hero_cards"):
        missing.append("carte dell'hero")

    def acts(key: str) -> list[str]:
        return [a.strip() for a in g.get(key, "").replace(";", "|").split("|") if a.strip()]

    lines.append("PREFLOP")
    lines += acts("preflop")
    for street in ("flop", "turn", "river"):
        cards, actions = g.get(street, ""), acts(f"{street}_actions")
        if cards or actions:
            lines.append(f"{street.upper()} {cards}".rstrip())
            lines += actions
    if g.get("winner"):
        lines.append(f"winner: {g['winner']}")
    if g.get("notes"):
        lines.append(f"note: {g['notes']}")
    return "\n".join(lines) + "\n", missing


def read_csv(text: str) -> list[dict]:
    sample = text[:2000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames or "preflop" not in [f.strip().lower() for f in reader.fieldnames if f]:
        raise TableError("CSV non riconosciuto: manca la colonna 'preflop' (vedi formato nel README)")
    return [r for r in reader if any((v or "").strip() for v in r.values())]


def read_json(text: str) -> list[dict]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TableError(f"JSON non valido: {exc}") from None
    if isinstance(data, dict) and isinstance(data.get("hands"), list):
        data = data["hands"]
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
        raise TableError("JSON non riconosciuto: attesi oggetti mano")
    return data
