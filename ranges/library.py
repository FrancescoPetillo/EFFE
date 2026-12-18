"""Named ranges stored in SQLite, organised by situation and position.

The library starts from EFFE's indicative charts (``core.range_presets``): a
slot nobody edited returns the chart; an edited slot returns the user's
version, and can be reset.  Free custom ranges live in the ``custom`` category.
"""

from __future__ import annotations

import json
from datetime import datetime

from core import range_presets as charts
from core.ranges import Range, RangeError
from database.db import Database
from table.positions import position_names

CATEGORIES = {
    "open": "Open raise", "call": "Call vs open", "3bet": "3-bet", "4bet": "4-bet", "bbdef": "Difesa BB",
    "squeeze": "Squeeze", "custom": "Personalizzati",
}
NEEDS_VERSUS = ("call", "3bet", "bbdef")


def slot_name(category: str, position: str, n_players: int = 6, versus: str = "") -> str:
    return f"{category}:{n_players}:{position}:{versus}"


class RangeLibrary:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------ slots (situation × position)
    def positions(self, category: str, n_players: int = 6) -> list[str]:
        names = list(position_names(n_players))
        if category == "open":
            return [p for p in names if p != "BB"]
        if category == "bbdef":
            return ["BB"]
        if category in ("call", "3bet", "squeeze"):
            return names[1:]
        return names

    def versus_options(self, category: str, position: str, n_players: int = 6) -> list[str]:
        if category not in NEEDS_VERSUS:
            return []
        names = list(position_names(n_players))
        return [p for p in names[: names.index(position)] if p != "BB"]

    def default(self, category: str, position: str, n_players: int = 6, versus: str = "") -> Range:
        try:
            return charts.scenario_range(category, position, n_players, versus or None)
        except (RangeError, KeyError, ValueError):
            return Range()

    def get(self, category: str, position: str, n_players: int = 6, versus: str = "") -> tuple[Range, bool]:
        """``(range, customised)`` for a slot."""
        name = slot_name(category, position, n_players, versus)
        r = self.db.execute("SELECT data FROM range_library WHERE name = ?", (name,)).fetchone()
        if r is not None:
            rng = Range.from_dict(json.loads(r["data"]))
            rng.name = f"{CATEGORIES[category]} {position}" + (f" vs {versus}" if versus else "")
            return rng, True
        rng = self.default(category, position, n_players, versus)
        rng.name = f"{CATEGORIES[category]} {position}" + (f" vs {versus}" if versus else "")
        return rng, False

    def save_slot(self, rng: Range, category: str, position: str, n_players: int = 6, versus: str = "") -> None:
        self._put(slot_name(category, position, n_players, versus), category, position, versus, rng)

    def reset_slot(self, category: str, position: str, n_players: int = 6, versus: str = "") -> None:
        with self.db.conn:
            self.db.execute("DELETE FROM range_library WHERE name = ?",
                            (slot_name(category, position, n_players, versus),))

    # ------------------------------------------------------------ custom ranges
    def save_custom(self, name: str, rng: Range) -> None:
        name = name.strip()
        if not name or ":" in name:
            raise RangeError("Nome non valido (non vuoto e senza ':')")
        self._put(name, "custom", "", "", rng)

    def custom_names(self) -> list[str]:
        return [r[0] for r in self.db.execute(
            "SELECT name FROM range_library WHERE scenario = 'custom' ORDER BY name")]

    def get_custom(self, name: str) -> Range | None:
        r = self.db.execute("SELECT data FROM range_library WHERE name = ? AND scenario = 'custom'",
                            (name,)).fetchone()
        if r is None:
            return None
        rng = Range.from_dict(json.loads(r["data"]))
        rng.name = name
        return rng

    def delete_custom(self, name: str) -> None:
        with self.db.conn:
            self.db.execute("DELETE FROM range_library WHERE name = ? AND scenario = 'custom'", (name,))

    def _put(self, name: str, category: str, position: str, versus: str, rng: Range) -> None:
        data = json.dumps(rng.to_dict(), ensure_ascii=False)
        now = datetime.now().isoformat(sep=" ", timespec="seconds")
        with self.db.conn:
            self.db.execute(
                "INSERT INTO range_library(name, scenario, position, versus, data, updated_at) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(name) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
                (name, category, position, versus, data, now))

    # ------------------------------------------------------------ JSON
    def export_all(self) -> str:
        rows = self.db.execute("SELECT name, scenario, position, versus, data FROM range_library ORDER BY name")
        return json.dumps({"format": "effe-range-library", "version": 1, "ranges": [
            {"name": r["name"], "category": r["scenario"], "position": r["position"], "versus": r["versus"],
             "range": json.loads(r["data"])} for r in rows]}, indent=2, ensure_ascii=False)

    def import_all(self, text: str) -> int:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise RangeError(f"JSON non valido: {exc}") from None
        if not isinstance(data, dict) or data.get("format") != "effe-range-library":
            raise RangeError("File non riconosciuto (atteso: effe-range-library)")
        n = 0
        for item in data.get("ranges", []):
            rng = Range.from_dict(item["range"])
            cat = item.get("category", "custom")
            if cat not in CATEGORIES:
                raise RangeError(f"Categoria sconosciuta: {cat}")
            self._put(str(item["name"]), cat, item.get("position", ""), item.get("versus", ""), rng)
            n += 1
        return n
