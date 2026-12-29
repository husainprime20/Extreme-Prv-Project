"""Windows XInput gamepad polling thread (Xbox-style controllers).

Feeds the same KeymapEngine surface as keyboard/mouse:
  left stick  -> movement joystick vector (deadzone-aware)
  right stick -> camera drag
  buttons     -> GAMEPAD_* key names (bindable like keyboard keys;
                 BlueStacks .cfg gamepad binds import to these names)

Guarded like the Raw Input thread: non-Windows or no XInput DLL means
the thread exits quietly and keyboard/mouse play is unaffected.
"""
from __future__ import annotations

import ctypes
import threading
import time
from .paths import is_windows

ERROR_SUCCESS = 0
XINPUT_DEADZONE = 7849  # standard left/right thumb deadzone (raw units)

BUTTON_BITS = [
    (0x0001, "GAMEPAD_DPAD_UP"),
    (0x0002, "GAMEPAD_DPAD_DOWN"),
    (0x0004, "GAMEPAD_DPAD_LEFT"),
    (0x0008, "GAMEPAD_DPAD_RIGHT"),
    (0x0010, "GAMEPAD_START"),
    (0x0020, "GAMEPAD_BACK"),
    (0x0040, "GAMEPAD_L3"),
    (0x0080, "GAMEPAD_R3"),
    (0x0100, "GAMEPAD_LB"),
    (0x0200, "GAMEPAD_RB"),
    (0x1000, "GAMEPAD_A"),
    (0x2000, "GAMEPAD_B"),
    (0x4000, "GAMEPAD_X"),
    (0x8000, "GAMEPAD_Y"),
]
TRIGGER_THRESHOLD = 30  # analog trigger 0-255 treated as digital past this


class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", ctypes.c_ushort),
        ("bLeftTrigger", ctypes.c_ubyte),
        ("bRightTrigger", ctypes.c_ubyte),
        ("sThumbLX", ctypes.c_short),
        ("sThumbLY", ctypes.c_short),
        ("sThumbRX", ctypes.c_short),
        ("sThumbRY", ctypes.c_short),
    ]


class XINPUT_STATE(ctypes.Structure):
    _fields_ = [
        ("dwPacketNumber", ctypes.c_ulong),
        ("Gamepad", XINPUT_GAMEPAD),
    ]


def _load_xinput():
    for dll_name in ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll"):
        try:
            return ctypes.windll.LoadLibrary(dll_name)
        except OSError:
            continue
    return None


def normalize_stick(value: int, deadzone: int = XINPUT_DEADZONE,
                    maximum: int = 32767) -> float:
    """Raw stick axis -> [-1, 1] with deadzone (pure, unit tested)."""
    v = max(-32768, min(32767, int(value)))
    if abs(v) <= deadzone:
        return 0.0
    sign = 1.0 if v > 0 else -1.0
    magnitude = (abs(v) - deadzone) / max(1, maximum - deadzone)
    return sign * min(1.0, magnitude)


class XInputThread(threading.Thread):
    def __init__(self, *, on_left_stick=None, on_right_stick=None,
                 on_button=None, poll_interval: float = 0.008):
        super().__init__(daemon=True, name="ExtremeAppPlayer-Gamepad")
        self._on_left = on_left_stick
        self._on_right = on_right_stick
        self._on_button = on_button
        self._poll_interval = poll_interval
        self._stop = threading.Event()
        self.available = False

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:  # noqa: D102
        if not is_windows():
            return
        dll = _load_xinput()
        if dll is None:
            return
        self.available = True
        state = XINPUT_STATE()
        get_state = dll.XInputGetState
        get_state.argtypes = [ctypes.c_ulong, ctypes.POINTER(XINPUT_STATE)]
        get_state.restype = ctypes.c_ulong

        pressed: set[str] = set()
        while not self._stop.is_set():
            found = False
            for index in range(4):
                if get_state(index, ctypes.byref(state)) == ERROR_SUCCESS:
                    found = True
                    break
            if not found:
                if pressed and self._on_button:
                    for name in pressed:
                        self._on_button(name, False)
                    pressed = set()
                time.sleep(0.05)
                continue

            gp = state.Gamepad
            if self._on_left:
                self._on_left(normalize_stick(gp.sThumbLX),
                              normalize_stick(gp.sThumbLY))
            if self._on_right:
                self._on_right(normalize_stick(gp.sThumbRX),
                               normalize_stick(gp.sThumbRY))

            now_pressed = {name for bit, name in BUTTON_BITS if gp.wButtons & bit}
            if gp.bLeftTrigger > TRIGGER_THRESHOLD:
                now_pressed.add("GAMEPAD_LT")
            if gp.bRightTrigger > TRIGGER_THRESHOLD:
                now_pressed.add("GAMEPAD_RT")
            if self._on_button:
                for name in now_pressed - pressed:
                    self._on_button(name, True)
                for name in pressed - now_pressed:
                    self._on_button(name, False)
            pressed = now_pressed
            time.sleep(self._poll_interval)
        if pressed and self._on_button:
            for name in pressed:
                self._on_button(name, False)
