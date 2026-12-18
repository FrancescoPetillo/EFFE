"""A reusable study situation: table, cards, board, actions so far and declared ranges."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime

from core.ranges import Range, RangeError
from database.db import Database
from table.config import TableConfig, TableError
from table.engine import HandEngine
from table.record import HandRecord


def _now() -> str:
    return datetime.now().isoformat(sep=" ", timespec="seconds")


@dataclass
class StudyScenario:
    name: str
    record: HandRecord
    ranges: dict[int, str] = field(default_factory=dict)     # seat -> range notation declared by the user
    tags: str = ""
    notes: str = ""
    id: int | None = None

    @classmethod
    def new(cls, n_players: int = 6, hero_position: str = "BTN", stack_bb: float = 100.0,
            small_blind: float = 0.5, big_blind: float = 1.0, name: str = "Nuovo scenario") -> "StudyScenario":
        cfg = TableConfig.default(n_players, stack_bb, small_blind, big_blind, hero_position, name)
        return cls(name, HandRecord(cfg, source="manual"))

    @property
    def config(self) -> TableConfig:
        return self.record.config

    def engine(self, upto: int | None = None) -> HandEngine:
        return self.record.engine(upto)

    def declared_ranges(self) -> dict[int, Range]:
        out = {}
        for seat, text in self.ranges.items():
            if text.strip():
                out[int(seat)] = Range.parse(text)
        return out

    def validate(self) -> None:
        if not self.name.strip():
            raise TableError("Lo scenario deve avere un nome")
        self.record.validate()
        try:
            self.declared_ranges()
        except RangeError as exc:
            raise TableError(f"Range non valido: {exc}") from None

    def to_dict(self) -> dict:
        return {"format": "effe-scenario", "version": 1, "name": self.name, "tags": self.tags,
                "notes": self.notes, "ranges": {str(k): v for k, v in self.ranges.items()},
                "hand": self.record.to_dict()}

    @classmethod
    def from_dict(cls, d: dict) -> "StudyScenario":
        if not isinstance(d, dict) or d.get("format") != "effe-scenario":
            raise TableError("Scenario non valido (formato atteso: effe-scenario)")
        return cls(str(d.get("name", "Scenario")), HandRecord.from_dict(d["hand"]),
                   {int(k): str(v) for k, v in d.get("ranges", {}).items()}, d.get("tags", ""), d.get("notes", ""))


class ScenarioStore:
    """SQLite persistence of study scenarios (with the last analysis summary)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, scn: StudyScenario, analysis: dict | None = None) -> StudyScenario:
        scn.validate()
        eng = scn.engine()
        data = json.dumps(scn.to_dict(), ensure_ascii=False)
        an = json.dumps(analysis, ensure_ascii=False) if analysis is not None else None
        args = (scn.name.strip(), scn.tags, int(min(eng.street, 3)), scn.config.hero_position,
                scn.config.n_players, data)
        with self.db.conn:
            if scn.id is None:
                cur = self.db.execute(
                    "INSERT INTO study_scenarios(name, tags, street, hero_position, n_players, data, analysis, "
                    "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)", (*args, an, _now(), _now()))
                scn.id = cur.lastrowid
            else:
                self.db.execute(
                    "UPDATE study_scenarios SET name=?, tags=?, street=?, hero_position=?, n_players=?, data=?, "
                    "analysis=COALESCE(?, analysis), updated_at=? WHERE id=?", (*args, an, _now(), scn.id))
        return scn

    def get(self, scenario_id: int) -> StudyScenario | None:
        r = self.db.execute("SELECT * FROM study_scenarios WHERE id = ?", (scenario_id,)).fetchone()
        if r is None:
            return None
        scn = StudyScenario.from_dict(json.loads(r["data"]))
        scn.id = r["id"]
        return scn

    def analysis(self, scenario_id: int) -> dict | None:
        r = self.db.execute("SELECT analysis FROM study_scenarios WHERE id = ?", (scenario_id,)).fetchone()
        return json.loads(r["analysis"]) if r and r["analysis"] else None

    def list(self, text: str = "") -> list[dict]:
        sql = "SELECT id, name, tags, street, hero_position, n_players, updated_at, analysis IS NOT NULL AS analysed " \
              "FROM study_scenarios"
        params: tuple = ()
        if text:
            sql += " WHERE name LIKE ? OR tags LIKE ?"
            params = (f"%{text}%", f"%{text}%")
        return [dict(r) for r in self.db.execute(sql + " ORDER BY updated_at DESC, id DESC", params)]

    def delete(self, scenario_id: int) -> None:
        with self.db.conn:
            self.db.execute("DELETE FROM study_scenarios WHERE id = ?", (scenario_id,))

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM study_scenarios").fetchone()[0]
