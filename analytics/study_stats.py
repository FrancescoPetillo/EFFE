"""Study statistics: graded decisions, activity log and their aggregates.

Every metric here is computed from rows actually stored in SQLite:

* **accuracy** – ``(correct + acceptable) / graded`` decisions;
* **score** – mean of the per-decision score (0–100) defined in
  :func:`study.reference.grade_decision`;
* **EV lost** – sum of the EV loss in big blinds, only for decisions whose
  reference provides an EV (equity / model / solver references);
* **study time** – seconds logged by the pages while a module is in use.

No synthetic "GTO score" is produced: decisions without a reliable reference
are stored as ``ungraded`` and excluded from accuracy and score.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from database.db import Database

GRADED = ("correct", "acceptable", "mistake", "blunder")
MODULE_LABELS = {
    "study": "Study", "solutions": "Custom Solutions", "reports": "Custom Reports", "trainer": "Trainer",
    "ranges": "Range Builder", "drills": "Drills", "uploads": "Uploads", "hands": "Hands", "coaching": "Coaching",
}


def _now() -> str:
    return datetime.now().isoformat(sep=" ", timespec="seconds")


@dataclass
class Bucket:
    """Aggregate of a group of decisions."""

    total: int = 0
    graded: int = 0
    correct: int = 0
    acceptable: int = 0
    mistakes: int = 0
    blunders: int = 0
    score_sum: float = 0.0
    score_n: int = 0
    ev_loss_bb: float = 0.0
    ev_n: int = 0

    def add(self, row: dict) -> None:
        self.total += 1
        g = row["grade"]
        if g in GRADED:
            self.graded += 1
            if g == "correct":
                self.correct += 1
            elif g == "acceptable":
                self.acceptable += 1
            elif g == "mistake":
                self.mistakes += 1
            else:
                self.blunders += 1
        if row.get("score") is not None and g in GRADED:
            self.score_sum += row["score"]
            self.score_n += 1
        if row.get("ev_loss_bb") is not None and g in GRADED:
            self.ev_loss_bb += row["ev_loss_bb"]
            self.ev_n += 1

    @property
    def errors(self) -> int:
        return self.mistakes + self.blunders

    @property
    def accuracy(self) -> float | None:
        return (self.correct + self.acceptable) / self.graded if self.graded else None

    @property
    def score(self) -> float | None:
        return self.score_sum / self.score_n if self.score_n else None

    @property
    def ungraded(self) -> int:
        return self.total - self.graded


@dataclass
class StudySummary:
    overall: Bucket = field(default_factory=Bucket)
    by_position: dict[str, Bucket] = field(default_factory=dict)
    by_street: dict[int, Bucket] = field(default_factory=dict)
    by_origin: dict[str, Bucket] = field(default_factory=dict)
    by_day: dict[str, Bucket] = field(default_factory=dict)
    by_kind: dict[str, Bucket] = field(default_factory=dict)
    error_tags: Counter = field(default_factory=Counter)
    error_spots: Counter = field(default_factory=Counter)


class StudyLog:
    """Persistence and aggregation of graded decisions and of the activity log."""

    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------ decisions
    def record_decision(self, review, origin: str, ref_id: int | None = None, drill_key: str = "",
                        difficulty: int = 0, data: dict | None = None) -> int:
        """Store a :class:`study.reference.DecisionReview`."""
        payload = {"review": review.to_dict()}
        payload.update(data or {})
        with self.db.conn:
            cur = self.db.execute(
                "INSERT INTO decisions(created_at, origin, ref_id, drill_key, difficulty, position, street, spot, "
                "hand_class, chosen, best, grade, score, ref_frequency, ev_loss_bb, source, error_tag, data) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (_now(), origin, ref_id, drill_key, difficulty, review.position, review.street, review.spot_key,
                 review.hand_class, review.chosen, review.best, review.grade, review.score, review.ref_frequency,
                 review.ev_loss_bb, review.kind, review.error_tag, json.dumps(payload, ensure_ascii=False)))
        return cur.lastrowid

    def decisions(self, origin: str | None = None, drill_key: str | None = None, since: str | None = None,
                  limit: int | None = None, ref_id: int | None = None) -> list[dict]:
        sql, params = "SELECT * FROM decisions WHERE 1=1", []
        if origin:
            sql += " AND origin = ?"
            params.append(origin)
        if drill_key:
            sql += " AND drill_key = ?"
            params.append(drill_key)
        if since:
            sql += " AND created_at >= ?"
            params.append(since)
        if ref_id is not None:
            sql += " AND ref_id = ?"
            params.append(ref_id)
        sql += " ORDER BY id DESC"
        if limit:
            sql += f" LIMIT {int(limit)}"
        return [dict(r) for r in self.db.execute(sql, tuple(params))]

    def decision(self, decision_id: int) -> dict | None:
        r = self.db.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
        return dict(r) if r else None

    def delete_for(self, origin: str, ref_id: int) -> None:
        with self.db.conn:
            self.db.execute("DELETE FROM decisions WHERE origin = ? AND ref_id = ?", (origin, ref_id))

    def summary(self, origin: str | None = None, since: str | None = None) -> StudySummary:
        s = StudySummary()
        for row in self.decisions(origin, since=since):
            s.overall.add(row)
            s.by_position.setdefault(row["position"] or "?", Bucket()).add(row)
            s.by_street.setdefault(row["street"], Bucket()).add(row)
            s.by_origin.setdefault(row["origin"], Bucket()).add(row)
            s.by_day.setdefault(row["created_at"][:10], Bucket()).add(row)
            s.by_kind.setdefault(row["source"] or "none", Bucket()).add(row)
            if row["error_tag"]:
                s.error_tags[row["error_tag"]] += 1
                s.error_spots[(row["error_tag"], row["spot"])] += 1
        return s

    def recurring_errors(self, min_count: int = 2, origin: str | None = None) -> list[dict]:
        """Error patterns seen at least ``min_count`` times: tag + spot, most frequent first."""
        s = self.summary(origin)
        out = []
        for (tag, spot), n in s.error_spots.most_common():
            if n >= min_count:
                out.append({"tag": tag, "spot": spot, "count": n})
        return out

    # ------------------------------------------------------------ activity
    def log_activity(self, module: str, kind: str, title: str = "", seconds: float = 0.0) -> None:
        with self.db.conn:
            self.db.execute("INSERT INTO activity(at, module, kind, title, seconds) VALUES (?,?,?,?,?)",
                            (_now(), module, kind, title, max(0.0, float(seconds))))

    def recent_activity(self, limit: int = 8) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM activity WHERE kind != 'time' ORDER BY id DESC LIMIT ?", (limit,))]

    def study_seconds(self, since: str | None = None) -> dict[str, float]:
        sql, params = "SELECT module, SUM(seconds) AS s FROM activity", ()
        if since:
            sql += " WHERE at >= ?"
            params = (since,)
        return {r["module"]: r["s"] or 0.0 for r in self.db.execute(sql + " GROUP BY module", params)}

    def total_seconds(self) -> float:
        return float(sum(self.study_seconds().values()))

    # ------------------------------------------------------------ counters
    def counters(self) -> dict[str, int]:
        q = self.db.execute
        return {
            "hands": q("SELECT COUNT(*) FROM hand_records").fetchone()[0],
            "hands_analysed": q("SELECT COUNT(*) FROM hand_records WHERE analysis IS NOT NULL").fetchone()[0],
            "scenarios": q("SELECT COUNT(*) FROM study_scenarios").fetchone()[0],
            "decisions": q("SELECT COUNT(*) FROM decisions").fetchone()[0],
            "solutions": q("SELECT COUNT(*) FROM solutions").fetchone()[0],
            "ranges": q("SELECT COUNT(*) FROM range_library").fetchone()[0],
        }


def format_duration(seconds: float) -> str:
    seconds = int(seconds)
    h, m = seconds // 3600, seconds % 3600 // 60
    if h:
        return f"{h} h {m:02d} min"
    if m:
        return f"{m} min"
    return f"{seconds} s"
