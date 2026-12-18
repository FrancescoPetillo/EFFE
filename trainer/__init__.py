"""Trainer: simulated hands against virtual opponents driven by declared, inspectable models."""

from .profiles import PROFILES, OpponentProfile, decide
from .session import TrainerConfig, TrainerSession

__all__ = ["PROFILES", "OpponentProfile", "TrainerConfig", "TrainerSession", "decide"]
