"""Background workers so downloads/boots never freeze the UI."""
from __future__ import annotations

import threading

from PySide6.QtCore import QThread, Signal


class CallableWorker(QThread):
    """Runs ``fn(progress_cb, log_cb, cancelled_cb)`` off the UI thread.

    Signals: progress(message, fraction), log_line(text),
    succeeded(result), failed(message).
    """

    progress = Signal(str, float)
    log_line = Signal(str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def run(self) -> None:  # noqa: D102 - QThread override
        try:
            result = self._fn(
                lambda msg, frac: self.progress.emit(str(msg), float(frac)),
                lambda line: self.log_line.emit(str(line)),
                self.is_cancelled,
            )
            self.succeeded.emit(result)
        except Exception as exc:  # surfaced to the user, never swallowed
            if self.is_cancelled():
                self.failed.emit("Cancelled.")
            else:
                self.failed.emit(str(exc) or exc.__class__.__name__)


class FpsPoller(QThread):
    fps_updated = Signal(dict)

    def __init__(self, monitor, package_provider, parent=None):
        super().__init__(parent)
        self._monitor = monitor
        self._package_provider = package_provider
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:  # noqa: D102
        while not self._stop.wait(2.0):
            package = self._package_provider() or ""
            if package:
                stats = self._monitor.sample(package)
                if stats:
                    self.fps_updated.emit(stats)
