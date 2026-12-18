"""Review of a recorded hand: every hero decision graded, plus a summary that can be stored."""

from __future__ import annotations

from typing import Callable

from table.record import HandRecord

from .reference import DecisionReview, review_hand


def summarise_reviews(reviews: list[DecisionReview]) -> dict:
    graded = [r for r in reviews if r.graded]
    scores = [r.score for r in graded if r.score is not None]
    losses = [r.ev_loss_bb for r in graded if r.ev_loss_bb is not None]
    return {
        "decisions": len(reviews), "graded": len(graded),
        "correct": sum(r.grade == "correct" for r in graded),
        "acceptable": sum(r.grade == "acceptable" for r in graded),
        "mistakes": sum(r.grade == "mistake" for r in graded),
        "blunders": sum(r.grade == "blunder" for r in graded),
        "score": sum(scores) / len(scores) if scores else None,
        "ev_loss_bb": sum(losses) if losses else None,
        "kinds": sorted({r.kind for r in reviews}),
    }


def analyse_record(record: HandRecord, iterations: int = 250, progress: Callable[[float], None] | None = None,
                   should_stop: Callable[[], bool] | None = None) -> dict:
    """Full strategic review as a JSON-serialisable dict (``reviews`` + ``summary``)."""
    reviews = review_hand(record, iterations=iterations, progress=progress, should_stop=should_stop)
    return {"reviews": [r.to_dict() for r in reviews], "summary": summarise_reviews(reviews)}


def reviews_from(analysis: dict | None) -> list[DecisionReview]:
    if not analysis:
        return []
    return [DecisionReview.from_dict(d) for d in analysis.get("reviews", [])]
