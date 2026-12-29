"""Windows Raw Input thread (mouse + keyboard) for the keymapping engine.

Why Raw Input instead of Qt/global hooks?
  * Raw mouse deltas are unprocessed (no Windows "enhance pointer
    precision" acceleration) and arrive at the device polling rate -
    this is the same technique BlueStacks-style players rely on for
    flick-shot aiming.
  * Registered with RIDEV_INPUTSINK + RIDEV_NOLEGACYDATA the hidden
    sink window receives input even while the emulator window has
    focus, and legacy messages don't fight with it.

Pointer lock: while the engine reports ``mouse_captured()`` the UI
warps the cursor back to the capture anchor after each tick. Physical
mouse motion does not generate raw deltas from SetCursorPos, so this
does not create feedback jitter.

Everything is guarded: on non-Windows, or if registration fails, the
thread simply never starts and the app falls back to Qt events.
"""
from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes

from .keymap import key_from_scancode
from .paths import is_windows

WM_INPUT = 0x00FF
WM_DESTROY = 0x0002
RIDEV_NOLEGACYDATA = 0x00000020
RIDEV_INPUTSINK = 0x00000100
RID_INPUT = 0x10000003
RIM_TYPEMOUSE, RIM_TYPEKEYBOARD = 0, 1

RI_MOUSE_LEFT_BUTTON_DOWN = 0x0001
RI_MOUSE_LEFT_BUTTON_UP = 0x0002
RI_MOUSE_RIGHT_BUTTON_DOWN = 0x0004
RI_MOUSE_RIGHT_BUTTON_UP = 0x0008
RI_MOUSE_MIDDLE_BUTTON_DOWN = 0x0010
RI_MOUSE_MIDDLE_BUTTON_UP = 0x0020
RI_MOUSE_BUTTON_4_DOWN = 0x0040
RI_MOUSE_BUTTON_4_UP = 0x0080
RI_MOUSE_BUTTON_5_DOWN = 0x0100
RI_MOUSE_BUTTON_5_UP = 0x0200
RI_MOUSE_WHEEL = 0x0400

RI_KEY_BREAK = 0x01
RI_KEY_E0 = 0x02

_BUTTON_EVENTS = [
    (RI_MOUSE_LEFT_BUTTON_DOWN, RI_MOUSE_LEFT_BUTTON_UP, "MOUSE_LEFT"),
    (RI_MOUSE_RIGHT_BUTTON_DOWN, RI_MOUSE_RIGHT_BUTTON_UP, "MOUSE_RIGHT"),
    (RI_MOUSE_MIDDLE_BUTTON_DOWN, RI_MOUSE_MIDDLE_BUTTON_UP, "MOUSE_MIDDLE"),
    (RI_MOUSE_BUTTON_4_DOWN, RI_MOUSE_BUTTON_4_UP, "MOUSE_X1"),
    (RI_MOUSE_BUTTON_5_DOWN, RI_MOUSE_BUTTON_5_UP, "MOUSE_X2"),
]


class _MouseButtons(ctypes.Union):
    _fields_ = [
        ("ulButtons", ctypes.c_ulong),
        ("sButtonDataPlaceholder", ctypes.c_ulong),
    ]


class RAWMOUSE(ctypes.Structure):
    _fields_ = [
        ("usFlags", ctypes.c_ushort),
        ("usButtonFlags", ctypes.c_ushort),
        ("usButtonData", ctypes.c_ushort),
        ("ulRawButtons", ctypes.c_ulong),
        ("lLastX", ctypes.c_long),
        ("lLastY", ctypes.c_long),
        ("ulExtraInformation", ctypes.c_ulong),
    ]


class RAWKEYBOARD(ctypes.Structure):
    _fields_ = [
        ("MakeCode", ctypes.c_ushort),
        ("Flags", ctypes.c_ushort),
        ("Reserved", ctypes.c_ushort),
        ("VKey", ctypes.c_ushort),
    ]


class RAWHID(ctypes.Structure):
    _fields_ = [("dwSizeHid", ctypes.c_ulong), ("dwCount", ctypes.c_ulong)]


class _RawDataUnion(ctypes.Union):
    _fields_ = [("mouse", RAWMOUSE), ("keyboard", RAWKEYBOARD), ("hid", RAWHID)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [
        ("dwType", ctypes.c_ulong),
        ("dwSize", ctypes.c_ulong),
        ("hDevice", ctypes.c_void_p),
        ("wParam", ctypes.c_void_p),
    ]


class RAWINPUT(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("data", _RawDataUnion)]


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [
        ("usUsagePage", ctypes.c_ushort),
        ("usUsage", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("hwndTarget", wintypes.HWND),
    ]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", ctypes.c_uint),
        ("lpfnWndProc", ctypes.c_void_p),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HCURSOR),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_longlong, wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM
)


def get_cursor_pos() -> tuple[int, int]:
    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    pt = POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def set_cursor_pos(x: int, y: int) -> None:
    ctypes.windll.user32.SetCursorPos(int(x), int(y))


class RawInputThread(threading.Thread):
    """Sink-window thread translating WM_INPUT into engine callbacks.

    Callbacks (all optional):
        on_key(name, pressed)     on_mouse_button(name, pressed)
        on_mouse_move(dx, dy)     on_wheel(direction)
    """

    def __init__(self, *, on_key=None, on_mouse_button=None,
                 on_mouse_move=None, on_wheel=None):
        super().__init__(daemon=True, name="ExtremeAppPlayer-RawInput")
        self._on_key = on_key
        self._on_mouse_button = on_mouse_button
        self._on_mouse_move = on_mouse_move
        self._on_wheel = on_wheel
        self._hwnd = None
        self._thread_id = 0
        self.available = False
        self._proc_ref = None  # keep callback alive

    # -- lifecycle ---------------------------------------------------------
    def run(self) -> None:
        if not is_windows():
            return
        try:
            self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
            hwnd = self._create_window()
            if not hwnd:
                return
            if not self._register(hwnd):
                return
            self.available = True
            self._message_loop()
        except Exception:
            # Never take the app down because an input sink failed; the
            # UI falls back to Qt keyboard events.
            self.available = False

    def stop(self) -> None:
        if is_windows() and self._thread_id:
            try:
                WM_QUIT = 0x0012
                ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass

    # -- window plumbing ------------------------------------------------------
    def _create_window(self):
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hinstance = kernel32.GetModuleHandleW(None)

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_INPUT:
                self._handle_raw_input(lparam)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._proc_ref = WNDPROC(wndproc)
        wc = WNDCLASSW()
        wc.style = 0
        wc.lpfnWndProc = ctypes.cast(self._proc_ref, ctypes.c_void_p)
        wc.hInstance = hinstance
        wc.lpszClassName = "ExtremeAppPlayerRawInputSink"
        atom = user32.RegisterClassW(ctypes.byref(wc))
        if not atom:
            # Already registered by a previous instance in this process.
            if kernel32.GetLastError() != 1410:  # ERROR_CLASS_ALREADY_EXISTS
                return None
        hwnd = user32.CreateWindowExW(
            0, "ExtremeAppPlayerRawInputSink", "ExtremeAppPlayer Raw Input",
            0, 0, 0, 0, 0, None, None, hinstance, None,
        )
        self._hwnd = hwnd
        return hwnd

    def _register(self, hwnd) -> bool:
        devices = (RAWINPUTDEVICE * 2)()
        # Generic desktop: mouse (page 1 usage 2), keyboard (page 1 usage 6)
        devices[0].usUsagePage = 0x01
        devices[0].usUsage = 0x02
        devices[0].dwFlags = RIDEV_NOLEGACYDATA | RIDEV_INPUTSINK
        devices[0].hwndTarget = hwnd
        devices[1].usUsagePage = 0x01
        devices[1].usUsage = 0x06
        devices[1].dwFlags = RIDEV_NOLEGACYDATA | RIDEV_INPUTSINK
        devices[1].hwndTarget = hwnd
        ok = ctypes.windll.user32.RegisterRawInputDevices(
            ctypes.byref(devices), 2, ctypes.sizeof(RAWINPUTDEVICE)
        )
        return bool(ok)

    def _message_loop(self) -> None:
        user32 = ctypes.windll.user32
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    # -- parsing ---------------------------------------------------------------
    def _handle_raw_input(self, lparam) -> None:
        user32 = ctypes.windll.user32
        size = ctypes.c_uint(0)
        # First call: query required size.
        header_size = ctypes.sizeof(RAWINPUT)
        if user32.GetRawInputData(lparam, RID_INPUT, None,
                                  ctypes.byref(size), header_size) != 0:
            size = ctypes.c_uint(ctypes.sizeof(RAWINPUT))
        buffer = ctypes.create_string_buffer(size.value)
        got = user32.GetRawInputData(
            lparam, RID_INPUT, buffer, ctypes.byref(size), header_size
        )
        if got == ctypes.c_uint(-1).value or got == 0:
            return
        raw = ctypes.cast(buffer, ctypes.POINTER(RAWINPUT)).contents
        rtype = raw.header.dwType
        if rtype == RIM_TYPEMOUSE:
            self._handle_mouse(raw.data.mouse)
        elif rtype == RIM_TYPEKEYBOARD:
            self._handle_keyboard(raw.data.keyboard)

    def _handle_mouse(self, mouse: RAWMOUSE) -> None:
        flags = mouse.usButtonFlags
        for down_flag, up_flag, name in _BUTTON_EVENTS:
            if flags & down_flag and self._on_mouse_button:
                self._on_mouse_button(name, True)
            if flags & up_flag and self._on_mouse_button:
                self._on_mouse_button(name, False)
        if flags & RI_MOUSE_WHEEL and self._on_wheel:
            data = ctypes.c_short(mouse.usButtonData).value
            if data:
                self._on_wheel(1 if data > 0 else -1)
        # Absolute-motion mice (flags bit 0) report position, not deltas;
        # gaming mice in relative mode give us clean deltas here.
        if not (mouse.usFlags & 0x0001) and self._on_mouse_move:
            if mouse.lLastX or mouse.lLastY:
                self._on_mouse_move(float(mouse.lLastX), float(mouse.lLastY))

    def _handle_keyboard(self, kb: RAWKEYBOARD) -> None:
        if not self._on_key:
            return
        name = key_from_scancode(kb.MakeCode, bool(kb.Flags & RI_KEY_E0))
        if name:
            self._on_key(name, not (kb.Flags & RI_KEY_BREAK))
