"""Drill sessions: generation, grading, persistence, progression and statistics."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field

from analytics.study_stats import StudyLog
from study.reference import DecisionReview, build_reference, grade_decision

from .catalog import DRILLS, DrillSpot, build_spot

LEVELS = {1: "Base", 2: "Intermedio", 3: "Avanzato"}
LEVEL_GOAL = 8          # correct answers needed at a level
LEVEL_ACCURACY = 0.70   # ... with at least this accuracy over the last 10 graded answers of the level
GOOD = ("correct", "acceptable")
BAD = ("mistake", "blunder")


@dataclass
class DrillProgress:
    key: str
    attempts: int = 0
    graded: int = 0
    good: int = 0
    score: float | None = None
    level: int = 1                                    # highest unlocked level
    per_level: dict[int, tuple[int, int]] = field(default_factory=dict)   # level -> (graded, good)
    open_errors: int = 0

    @property
    def accuracy(self) -> float | None:
        return self.good / self.graded if self.graded else None

    @property
    def completion(self) -> float:
        done = sum(min(self.per_level.get(lv, (0, 0))[1], LEVEL_GOAL) for lv in LEVELS)
        return done / (LEVEL_GOAL * len(LEVELS))


class DrillService:
    def __init__(self, log: StudyLog, seed: int | None = None) -> None:
        self.log = log
        self.rng = random.Random(seed)

    # ------------------------------------------------------------ spots
    def next_spot(self, key: str, level: int | None = None) -> DrillSpot:
        if level is None:
            level = self.progress(key).level
        return build_spot(key, level, self.rng)

    def retry_spot(self, decision_id: int) -> DrillSpot:
        row = self.log.decision(decision_id)
        if row is None:
            raise KeyError(decision_id)
        data = json.loads(row["data"])
        spot = DrillSpot.from_dict(data["spot"])
        spot.retry_of = data["spot"].get("retry_of") or decision_id
        return spot

    @staticmethod
    def grade(spot: DrillSpot, kind: str, to_amount: float | None = None, progress=None,
              should_stop=None) -> DecisionReview:
        """Grade an answer (pure computation: safe in a worker thread)."""
        eng = spot.engine()
        ref = build_reference(eng, iterations=250, progress=progress, should_stop=should_stop)
        return grade_decision(ref, kind, to_amount, eng.legal().max_to)

    def record(self, spot: DrillSpot, review: DecisionReview) -> None:
        self.log.record_decision(review, "drill", drill_key=spot.drill_key, difficulty=spot.level,
                                 data={"spot": spot.to_dict(), "retry_of": spot.retry_of})

    def answer(self, spot: DrillSpot, kind: str, to_amount: float | None = None, progress=None,
               should_stop=None) -> DecisionReview:
        review = self.grade(spot, kind, to_amount, progress, should_stop)
        self.record(spot, review)
        return review

    # ------------------------------------------------------------ statistics
    def _rows(self, key: str | None = None) -> list[dict]:
        return list(reversed(self.log.decisions("drill", key)))       # oldest first

    def progress(self, key: str) -> DrillProgress:
        rows = self._rows(key)
        p = DrillProgress(key, attempts=len(rows))
        scores = []
        by_level: dict[int, list[bool]] = {}
        for r in rows:
            if r["grade"] in GOOD or r["grade"] in BAD:
                p.graded += 1
                ok = r["grade"] in GOOD
                p.good += ok
                by_level.setdefault(r["difficulty"], []).append(ok)
                if r["score"] is not None:
                    scores.append(r["score"])
        p.score = sum(scores) / len(scores) if scores else None
        level = 1
        for lv in sorted(LEVELS):
            res = by_level.get(lv, [])
            p.per_level[lv] = (len(res), sum(res))
            last = res[-10:]
            if lv == level and sum(res) >= LEVEL_GOAL and last and sum(last) / len(last) >= LEVEL_ACCURACY:
                level = min(lv + 1, max(LEVELS))
        p.level = level
        p.open_errors = len(self.wrong_queue(key))
        return p

    def all_progress(self) -> dict[str, DrillProgress]:
        return {k: self.progress(k) for k in DRILLS}

    def wrong_queue(self, key: str | None = None) -> list[dict]:
        """Wrong answers not yet repeated correctly (newest first)."""
        rows = self._rows(key)
        solved: set[int] = set()
        for r in rows:
            if r["grade"] in GOOD:
                ro = json.loads(r["data"]).get("retry_of")
                if ro:
                    solved.add(int(ro))
        out = []
        for r in rows:
            if r["grade"] not in BAD:
                continue
            origin = json.loads(r["data"]).get("retry_of") or r["id"]
            if int(origin) in solved or (origin != r["id"]):
                continue                     # solved, or itself a failed retry of an older error
            out.append(r)
        return list(reversed(out))

    def history(self, key: str | None = None, limit: int = 50) -> list[dict]:
        return self.log.decisions("drill", key, limit=limit)

    def improvement(self, key: str | None = None, block: int = 10) -> list[tuple[int, float]]:
        """Accuracy of consecutive blocks of ``block`` graded answers: ``(last answer number, accuracy)``."""
        res = [r["grade"] in GOOD for r in self._rows(key) if r["grade"] in GOOD or r["grade"] in BAD]
        out = []
        for i in range(0, len(res), block):
            chunk = res[i: i + block]
            if len(chunk) >= max(3, block // 2):
                out.append((i + len(chunk), sum(chunk) / len(chunk)))
        return out

    def recurring_errors(self, key: str | None = None) -> list[tuple[str, int]]:
        from collections import Counter
        c = Counter(r["error_tag"] for r in self._rows(key) if r["error_tag"])
        return c.most_common()
