"""Find/focus/fit the official emulator's window (Windows only).

From the player's point of view there should be no "separate VM window"
to manage: ExtremeAppPlayer finds the qemu/emulator window, brings it
to the front, and fits it to the screen - the way MSI/BlueStacks focus
their game display.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from pathlib import Path

from app.core.paths import is_windows

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def is_emulator_process_name(name: str | None) -> bool:
    if not name:
        return False
    low = str(name).replace("\\", "/").rsplit("/", 1)[-1].lower()
    return (
        low.startswith("qemu-system")
        or low in ("emulator.exe", "emulator")
    )


def choose_largest(candidates: list[tuple[int, int]]) -> int | None:
    """candidates: [(hwnd, area_px)] -> hwnd with the largest area."""
    if not candidates:
        return None
    return max(candidates, key=lambda c: c[1])[0]


def fit_rect(screen_w: int, screen_h: int, mode: str,
             current: tuple[int, int] | None = None) -> tuple[int, int, int, int] | None:
    """Pure geometry: (x, y, w, h) for a window sizing mode, or None to
    leave the emulator window exactly as it is."""
    if screen_w <= 0 or screen_h <= 0:
        return None
    if mode == "fit":
        w = int(screen_w * 0.94)
        h = int(screen_h * 0.94)
        return (screen_w - w) // 2, (screen_h - h) // 2, w, h
    if mode and mode.isdigit():
        pct = max(30, min(100, int(mode)))
        h = int(screen_h * pct / 100)
        if current and current[1] > 0:
            w = int(h * current[0] / current[1])
        else:
            w = int(screen_w * pct / 100)
        w = min(w, screen_w)
        return (screen_w - w) // 2, (screen_h - h) // 2, w, h
    return None  # "default": don't touch the emulator's own window size


# --------------------------------------------------------------------------
# Win32 implementation (guarded; every function is a no-op off Windows)
# --------------------------------------------------------------------------
def _process_path(pid: int) -> str:
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = ctypes.c_ulong(1024)
        buf = ctypes.create_unicode_buffer(1024)
        ok = kernel32.QueryFullPathImageNameW(handle, 0, buf, ctypes.byref(size))
        return buf.value if ok else ""
    finally:
        kernel32.CloseHandle(handle)


def find_emulator_window(emulator_exe: str | Path | None = None) -> int | None:
    if not is_windows():
        return None
    user32 = ctypes.windll.user32
    wanted = str(Path(emulator_exe).resolve()).lower() if emulator_exe else ""

    found: list[tuple[int, int]] = []
    ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        path = _process_path(pid.value)
        if not path:
            return True
        matched = is_emulator_process_name(path)
        if wanted and Path(path).resolve().as_posix().lower() == Path(wanted).as_posix().lower():
            matched = True
        if matched:
            rect = wintypes.RECT()
            if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                area = max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)
                if area > 10000:
                    found.append((int(hwnd), int(area)))
        return True

    user32.EnumWindows(ENUMPROC(callback), 0)
    return choose_largest(found)


def get_window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """(x, y, w, h) of a window, or None off-Windows/on failure."""
    if not is_windows() or not hwnd:
        return None
    rect = wintypes.RECT()
    if ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return (rect.left, rect.top,
                rect.right - rect.left, rect.bottom - rect.top)
    return None


def _force_foreground(hwnd: int) -> None:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    SW_RESTORE = 9
    user32.ShowWindow(hwnd, SW_RESTORE)
    foreground = user32.GetForegroundWindow()
    if foreground == hwnd:
        return
    fg_thread = user32.GetWindowThreadProcessId(foreground, None)
    this_thread = kernel32.GetCurrentThreadId()
    attached = False
    try:
        if fg_thread and fg_thread != this_thread:
            attached = bool(user32.AttachThreadInput(this_thread, fg_thread, True))
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.SetActiveWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(this_thread, fg_thread, False)


def focus_emulator_window(
    emulator_exe: str | Path | None = None,
    fit_mode: str = "fit",
) -> bool:
    """Bring the game window to front and (optionally) fit it to the screen."""
    if not is_windows():
        return False
    hwnd = find_emulator_window(emulator_exe)
    if not hwnd:
        return False
    user32 = ctypes.windll.user32
    rect = fit_rect(
        user32.GetSystemMetrics(0), user32.GetSystemMetrics(1), fit_mode,
        current=None,
    )
    if rect is not None:
        x, y, w, h = rect
        SWP_NOZORDER = 0x0004
        user32.SetWindowPos(hwnd, None, x, y, w, h, SWP_NOZORDER)
    _force_foreground(hwnd)
    return True
