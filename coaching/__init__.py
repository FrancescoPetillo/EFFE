"""Local, rule-based study coach.  No external service: rules + EFFE's own computations."""

from .coach import Insight, build_insights, study_plan
from .concepts import CONCEPTS, Concept, Explanation, Fact, explain

__all__ = ["CONCEPTS", "Concept", "Explanation", "Fact", "Insight", "build_insights", "explain", "study_plan"]
