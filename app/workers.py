"""Background execution of CPU-heavy core functions (keeps the GUI responsive).

A :class:`TaskRunner` runs a callable in a ``QThread``.  The callable may
accept ``progress`` and ``should_stop`` keyword arguments, which are wired to
the runner's ``progress`` signal and to :meth:`TaskRunner.cancel`.
"""

from __future__ import annotations

import threading
import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QThread, Signal


class _Worker(QObject):
    progress = Signal(float)
    done = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, fn: Callable[..., Any], kwargs: dict, stop: threading.Event, pass_hooks: bool):
        super().__init__()
        self.fn, self.kwargs, self.stop, self.pass_hooks = fn, kwargs, stop, pass_hooks

    def run(self) -> None:
        from core.monte_carlo import EquityCancelled

        try:
            kw = dict(self.kwargs)
            if self.pass_hooks:
                kw.setdefault("progress", self.progress.emit)
                kw.setdefault("should_stop", self.stop.is_set)
            result = self.fn(**kw)
        except EquityCancelled:
            self.cancelled.emit()
        except Exception as exc:  # surfaced to the UI, never swallowed
            traceback.print_exc()
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            if self.stop.is_set():
                self.cancelled.emit()
            else:
                self.done.emit(result)


class TaskRunner(QObject):
    progress = Signal(float)
    done = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    running_changed = Signal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread: QThread | None = None
        self._worker: _Worker | None = None
        self._stop = threading.Event()

    @property
    def running(self) -> bool:
        return self._thread is not None

    def start(self, fn: Callable[..., Any], pass_hooks: bool = True, **kwargs) -> bool:
        if self.running:
            return False
        self._stop = threading.Event()
        thread = QThread()
        worker = _Worker(fn, kwargs, self._stop, pass_hooks)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self.progress)
        worker.done.connect(self.done)
        worker.failed.connect(self.failed)
        worker.cancelled.connect(self.cancelled)
        for sig in (worker.done, worker.failed, worker.cancelled):
            sig.connect(thread.quit)
        thread.finished.connect(self._cleanup)
        self._thread, self._worker = thread, worker
        thread.start()
        self.running_changed.emit(True)
        return True

    def cancel(self) -> None:
        self._stop.set()

    def wait(self, ms: int = 5000) -> None:
        if self._thread is not None:
            # quit() reaches the thread through the main event loop, which is blocked
            # while we wait here: ask the thread's loop to stop directly (thread-safe)
            self._thread.quit()
            self._thread.wait(ms)

    def _cleanup(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
        if self._thread is not None:
            self._thread.deleteLater()
        self._thread = self._worker = None
        self.running_changed.emit(False)
