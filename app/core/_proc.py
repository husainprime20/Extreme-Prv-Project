"""Subprocess helpers.

Windows cannot CreateProcess a ``.bat``/``.cmd`` file directly (the
Android SDK ships ``sdkmanager.bat``, ``avdmanager.bat``, ``d8.bat``,
``apksigner.bat``...). Those must go through ``cmd.exe /c``. This helper
wraps such commands transparently; ``.exe`` commands pass through.
"""
from __future__ import annotations

from .paths import is_windows


def wrap_cmd(argv: list[str], _is_windows: bool | None = None) -> list[str]:
    windows = is_windows() if _is_windows is None else _is_windows
    if not argv:
        return argv
    first = str(argv[0])
    if windows and (first.lower().endswith(".bat") or first.lower().endswith(".cmd")):
        return ["cmd", "/c", *argv]
    return list(argv)
