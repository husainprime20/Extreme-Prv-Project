"""ExtremeAppPlayer entry point.

Run on Windows:  python -m app.main     (or double-click ExtremeAppPlayer.exe)
"""
from __future__ import annotations

import ctypes
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from app.core.paths import AppPaths, is_windows
from app.ui.main_window import MainWindow


def _set_windows_app_id() -> None:
    if is_windows():
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "ExtremeAppPlayer.WindowsPlayer.1"
            )
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _set_windows_app_id()
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("ExtremeAppPlayer")
    app.setOrganizationName("Extreme")
    from app import __version__

    app.setApplicationVersion(__version__)

    # Icon next to the executable / source tree when available.
    import os

    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(os.path.dirname(os.path.dirname(here)), "assets", "extreme.ico"),
        os.path.join(sys.executable.rsplit(os.sep, 1)[0], "extreme.ico"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            app.setWindowIcon(QIcon(path))
            break

    window = MainWindow(AppPaths.default())
    app.installEventFilter(window)  # APK drag-and-drop anywhere in the app
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
