"""Shared state of the Studio: database, stores and navigation between modules."""

from __future__ import annotations

from PySide6.QtCore import QObject, QSettings, Signal

from analytics.study_stats import StudyLog
from app.state import AppContext
from drills import DrillService
from hands import HandStore
from ranges import RangeLibrary
from solver import SolutionStore
from solver.range_manager import RangeManager
from study.scenario import ScenarioStore


class StudioContext(QObject):
    """One per application.  ``navigate`` asks the window to open a module, optionally with a payload."""

    navigate = Signal(str, object)
    data_changed = Signal()

    def __init__(self, db_path: str | None = None, settings: QSettings | None = None) -> None:
        super().__init__()
        self.app = AppContext(db_path, settings)          # settings + database, shared with the classic tools
        self.db = self.app.db
        self.settings = self.app.settings
        self.log = StudyLog(self.db)
        self.hands = HandStore(self.db)
        self.ranges = RangeLibrary(self.db)
        self.scenarios = ScenarioStore(self.db)
        self.solutions = SolutionStore(self.db)
        self.drills = DrillService(self.log)
        self.range_manager = RangeManager(self.ranges)

    def go(self, module: str, payload=None) -> None:
        self.navigate.emit(module, payload)

    def activity(self, module: str, kind: str, title: str = "") -> None:
        self.log.log_activity(module, kind, title)
        self.data_changed.emit()

    def close(self) -> None:
        self.db.close()
