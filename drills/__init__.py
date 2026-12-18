"""Drills: targeted exercises generated on demand and graded against EFFE's reference strategy."""

from .catalog import DRILLS, Drill, DrillSpot, build_spot
from .service import LEVELS, DrillProgress, DrillService

__all__ = ["DRILLS", "Drill", "DrillProgress", "DrillService", "DrillSpot", "LEVELS", "build_spot"]
