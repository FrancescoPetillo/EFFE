"""Table Manager: positions, table configuration, action model and hand engine.

Pure Python (no Qt, no NumPy): usable from tests, analytics and the GUI.
"""

from .actions import Action, ActionType, Street
from .config import SeatConfig, TableConfig, TableError
from .engine import HandEngine, IllegalAction, Pot
from .positions import position_names, positions_for_seats
from .record import HandRecord

__all__ = [
    "Action", "ActionType", "Street", "SeatConfig", "TableConfig", "TableError", "HandEngine",
    "IllegalAction", "Pot", "position_names", "positions_for_seats", "HandRecord",
]
