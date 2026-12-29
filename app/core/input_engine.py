"""Keymapping runtime: keyboard/mouse state -> Android multitouch events.

Pipeline (the low-latency path):

    Raw Input (Windows, 1000 Hz mice welcome)          [raw_input_windows]
        -> KeymapEngine state machine                  [this file]
        -> SendeventInjector over one persistent
           ``adb shell`` (no process spawn per event)  [this file + adb.py]
        -> /dev/input/event* multitouch slots          [Android kernel]

Touch slots: 0 = movement joystick, 1 = camera/aim drag,
2.. = buttons. A tap is a down+up on its slot; a hold keeps the slot
down while the key/mouse button is held.

Aim modes (BlueStacks-style):
  * ``shoot``  - hold Fire (LMB) to fire *and* steer the camera with the
                 mouse; hold Scope (RMB) to ADS *and* steer. This is the
                 mode FPS players expect.
  * ``drag``   - hold RMB to drag the camera (no firing side-effect).
  * ``always`` - mouse always steers the camera (pointer-lock style).
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field

from .keymap import (
    KeymapProfile,
    clamp_device_point,
    joystick_vector,
    normalize_key,
    normalized_to_device,
)

# Linux input event codes
EV_SYN, EV_KEY, EV_ABS = 0x00, 0x01, 0x03
SYN_REPORT = 0
BTN_TOUCH = 330
ABS_X, ABS_Y = 0, 1
ABS_MT_SLOT = 47
ABS_MT_TOUCH_MAJOR = 48
ABS_MT_POSITION_X, ABS_MT_POSITION_Y = 53, 54
ABS_MT_TRACKING_ID = 57

SLOT_JOYSTICK = 0
SLOT_CAMERA = 1
FIRST_BUTTON_SLOT = 2


# --------------------------------------------------------------------------
# getevent parsing (pure, testable)
# --------------------------------------------------------------------------
_GETEVENT_DEVICE = re.compile(r"^(/dev/input/event\d+):\s*(.*)$")
_GETEVENT_MAX = re.compile(
    r"(ABS_MT_POSITION_X|ABS_MT_POSITION_Y|ABS_X|ABS_Y)\s*:.*?max\s+(\d+)", re.IGNORECASE
)


@dataclass
class TouchDevice:
    path: str
    max_x: int = 65535
    max_y: int = 65535
    name: str = ""


def parse_getevent(text: str) -> list[TouchDevice]:
    """Parse ``getevent -lp`` output into touch devices (best match first)."""
    devices: list[TouchDevice] = []
    current: TouchDevice | None = None
    for line in (text or "").splitlines():
        m = _GETEVENT_DEVICE.match(line.strip())
        if m:
            current = TouchDevice(path=m.group(1), name=m.group(2).strip())
            devices.append(current)
            continue
        if current is None:
            continue
        am = _GETEVENT_MAX.search(line)
        if am:
            axis, value = am.group(1).upper(), int(am.group(2))
            if axis.endswith("_X") or axis == "ABS_MT_POSITION_X":
                current.max_x = value
            elif axis.endswith("_Y") or axis == "ABS_MT_POSITION_Y":
                current.max_y = value
    # Real touchscreens have MT_POSITION axes; prefer those, then name hints.
    def score(dev: TouchDevice) -> int:
        s = 0
        if dev.max_x != 65535 or dev.max_y != 65535:
            s += 2
        name = dev.name.lower()
        if "touch" in name or "ft5x" in name or "syna" in name or "goodix" in name:
            s += 3
        if "mouse" in name or "keyboard" in name or "joystick" in name:
            s -= 5
        return s

    devices.sort(key=score, reverse=True)
    return devices


def scale_to_device(value_norm: float, axis_max: int) -> int:
    return max(0, min(axis_max, int(round(value_norm * axis_max))))


# --------------------------------------------------------------------------
# Sendevent injector
# --------------------------------------------------------------------------
class SendeventInjector:
    """Writes multitouch protocol-B events to a persistent adb shell."""

    def __init__(self, shell, device: TouchDevice):
        self.shell = shell            # PersistentShell-compatible (write_lines)
        self.device = device
        self._tracking = 1000
        self._active: dict[int, int] = {}   # slot -> tracking id
        self._lock = threading.Lock()

    # -- event builders -----------------------------------------------------
    def _next_tracking(self) -> int:
        self._tracking += 1
        return self._tracking

    def _slot_events(self, slot: int, x_norm: float, y_norm: float) -> list[str]:
        dev = self.device.path
        x = scale_to_device(x_norm, self.device.max_x)
        y = scale_to_device(y_norm, self.device.max_y)
        tracking = self._active.get(slot)
        lines: list[str] = []
        if tracking is None:
            tracking = self._next_tracking()
            self._active[slot] = tracking
            lines.append(f"sendevent {dev} {EV_ABS} {ABS_MT_SLOT} {slot}")
            lines.append(f"sendevent {dev} {EV_ABS} {ABS_MT_TRACKING_ID} {tracking}")
            lines.append(f"sendevent {dev} {EV_KEY} {BTN_TOUCH} 1")
        else:
            lines.append(f"sendevent {dev} {EV_ABS} {ABS_MT_SLOT} {slot}")
        lines.append(f"sendevent {dev} {EV_ABS} {ABS_MT_POSITION_X} {x}")
        lines.append(f"sendevent {dev} {EV_ABS} {ABS_MT_POSITION_Y} {y}")
        lines.append(f"sendevent {dev} {EV_SYN} {SYN_REPORT} 0")
        return lines

    def _release_events(self, slot: int) -> list[str]:
        if slot not in self._active:
            return []
        del self._active[slot]
        dev = self.device.path
        lines = [
            f"sendevent {dev} {EV_ABS} {ABS_MT_SLOT} {slot}",
            f"sendevent {dev} {EV_ABS} {ABS_MT_TRACKING_ID} -1",
        ]
        if not self._active:
            lines.append(f"sendevent {dev} {EV_KEY} {BTN_TOUCH} 0")
        lines.append(f"sendevent {dev} {EV_SYN} {SYN_REPORT} 0")
        return lines

    # -- public slot API (also used by tests with a fake shell) --------------
    def set_slot(self, slot: int, x_norm: float, y_norm: float) -> None:
        with self._lock:
            lines = self._slot_events(slot, x_norm, y_norm)
        self.shell.write_lines(lines)

    def release_slot(self, slot: int) -> None:
        with self._lock:
            lines = self._release_events(slot)
        if lines:
            self.shell.write_lines(lines)

    def tap(self, x_norm: float, y_norm: float) -> None:
        slot = 9  # dedicated tap slot, independent of held controls
        self.set_slot(slot, x_norm, y_norm)
        self.release_slot(slot)

    def release_all(self) -> None:
        with self._lock:
            lines: list[str] = []
            for slot in sorted(self._active):
                lines += self._release_events(slot)
        if lines:
            self.shell.write_lines(lines)


# --------------------------------------------------------------------------
# Engine state machine
# --------------------------------------------------------------------------
@dataclass
class EngineState:
    pressed_keys: set[str] = field(default_factory=set)
    pressed_mouse: set[str] = field(default_factory=set)
    delta_x: float = 0.0     # accumulated raw mouse counts since last tick
    delta_y: float = 0.0
    toggled: set[str] = field(default_factory=set)  # control ids toggled ON
    shooting_mode: bool = False  # BlueStacks Pan toggle (aim_mode="toggle")
    gamepad_left: tuple[float, float] = (0.0, 0.0)   # (x right+, y up+)
    gamepad_right: tuple[float, float] = (0.0, 0.0)  # (x right+, y up+)


class KeymapEngine:
    """Converts input state into injector slot updates on each tick."""

    def __init__(self, profile: KeymapProfile, injector, display_size_provider):
        """
        injector: object with set_slot(slot, x_norm, y_norm) / release_slot(slot)
        display_size_provider: callable() -> (width_px, height_px)
        """
        self.profile = profile
        self.injector = injector
        self.display_size = display_size_provider
        self.state = EngineState()
        self.enabled = bool(profile.enabled)
        self._slot_of: dict[str, int] = {}       # control id -> slot
        self._next_slot = FIRST_BUTTON_SLOT
        self._camera_xy: tuple[int, int] | None = None
        self.observer = None  # optional MacroRecorder (see app/core/macro.py)
        self._joystick_active = False
        self._lock = threading.Lock()

    # -- profile / settings ---------------------------------------------------
    def set_profile(self, profile: KeymapProfile) -> None:
        with self._lock:
            self.release_all_locked()
            self.profile = profile
            self.enabled = bool(profile.enabled)
            self.state = EngineState()

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self.enabled = enabled
            if not enabled:
                self.release_all_locked()
                self.state = EngineState()
            else:
                # Re-enabling must not resurrect stale stick deflection.
                self.state.gamepad_left = (0.0, 0.0)
                self.state.gamepad_right = (0.0, 0.0)

    @property
    def sensitivity(self) -> float:
        return float(self.profile.settings.get("mouse_sensitivity", 6.0))

    @property
    def aim_mode(self) -> str:
        return str(self.profile.settings.get("aim_mode", "shoot"))

    # -- input callbacks ---------------------------------------------------------
    def on_key(self, key: str, pressed: bool) -> bool:
        """Feed a keyboard key. Returns True if the key was consumed."""
        key_norm = normalize_key(key)
        if not key_norm:
            return False
        with self._lock:
            rising = pressed and key_norm not in self.state.pressed_keys
            if pressed:
                self.state.pressed_keys.add(key_norm)
            else:
                self.state.pressed_keys.discard(key_norm)
            # Toggle buttons flip on the rising edge.
            if pressed:
                self._flip_toggles(key_norm)
            # BlueStacks Pan model: one key toggles shooting mode on/off,
            # another suspends it (free cursor) - from the .cfg import.
            if rising:
                toggle_key = normalize_key(
                    str(self.profile.settings.get("shoot_toggle_key") or ""))
                suspend_key = normalize_key(
                    str(self.profile.settings.get("suspend_key") or ""))
                if toggle_key and key_norm == toggle_key \
                        and self.aim_mode == "toggle":
                    self.state.shooting_mode = not self.state.shooting_mode
                elif suspend_key and key_norm == suspend_key:
                    self.state.shooting_mode = False
            if self.observer is not None:
                try:
                    self.observer.on_key(key_norm, pressed)
                except Exception:
                    pass
        return self.enabled

    def on_mouse_button(self, button: str, pressed: bool) -> bool:
        btn = normalize_key(button) or button.upper()
        with self._lock:
            if pressed:
                self.state.pressed_mouse.add(btn)
            else:
                self.state.pressed_mouse.discard(btn)
            if pressed:
                self._flip_toggles(btn)
            if self.observer is not None:
                try:
                    self.observer.on_mouse_button(btn, pressed)
                except Exception:
                    pass
        return self.enabled

    def on_mouse_move(self, dx: float, dy: float) -> None:
        with self._lock:
            self.state.delta_x += dx
            self.state.delta_y += dy
            if self.observer is not None:
                try:
                    self.observer.on_mouse_move(dx, dy)
                except Exception:
                    pass

    # -- gamepad (XInput thread feeds these) --------------------------------
    def on_gamepad_left_stick(self, x: float, y: float) -> None:
        with self._lock:
            self.state.gamepad_left = (float(x), float(y))

    def on_gamepad_right_stick(self, x: float, y: float) -> None:
        with self._lock:
            self.state.gamepad_right = (float(x), float(y))

    def on_gamepad_button(self, name: str, pressed: bool) -> bool:
        return self.on_key(name, pressed)

    def on_wheel(self, direction: int) -> None:
        """direction: +1 wheel up, -1 wheel down -> tap bound buttons."""
        key = "MOUSE_WHEEL_UP" if direction > 0 else "MOUSE_WHEEL_DOWN"
        ctl = self.profile.button_for_key(key)
        if ctl is not None:
            self.injector.tap(ctl.x, ctl.y)
        if self.observer is not None:
            try:
                self.observer.on_wheel(direction)
            except Exception:
                pass

    def _flip_toggles(self, key_norm: str) -> None:
        for ctl in self.profile.by_type("button"):
            if ctl.key == key_norm and ctl.behavior == "toggle":
                if ctl.id in self.state.toggled:
                    self.state.toggled.discard(ctl.id)
                else:
                    self.state.toggled.add(ctl.id)

    def _is_down(self, key: str | None) -> bool:
        if not key:
            return False
        return key in self.state.pressed_keys or key in self.state.pressed_mouse

    # -- aim logic ------------------------------------------------------------
    def aim_active(self) -> bool:
        mode = self.aim_mode
        if mode == "always":
            return True
        if mode == "drag":
            return "MOUSE_RIGHT" in self.state.pressed_mouse
        if mode == "toggle":
            # BlueStacks Pan: shooting mode stays captured until toggled
            # off or suspended - mouse always steers, LMB still fires.
            return self.state.shooting_mode
        # shoot: steering while firing (LMB) or scoping (RMB)
        return bool(self.state.pressed_mouse & {"MOUSE_LEFT", "MOUSE_RIGHT"})

    def mouse_captured(self) -> bool:
        """Caller should pointer-lock (warp cursor back to anchor) when True."""
        return self.enabled and self.aim_active()

    # -- per-tick update ---------------------------------------------------------
    def tick(self) -> None:
        with self._lock:
            if not self.enabled:
                self.state.delta_x = 0.0
                self.state.delta_y = 0.0
                return
            width, height = self.display_size()
            self._tick_joystick(width, height)
            self._tick_buttons()
            self._tick_camera(width, height)

    def _tick_joystick(self, width: int, height: int) -> None:
        stick = self.profile.joystick()
        if stick is None:
            return
        gx, gy = self.state.gamepad_left
        if (gx * gx + gy * gy) ** 0.5 > 0.25:
            vx, vy = gx, -gy  # stick up (+y) = forward = screen up (-y)
        else:
            vx, vy = joystick_vector(self.state.pressed_keys, stick.keys)
        if vx == 0.0 and vy == 0.0:
            if self._joystick_active:
                self.injector.release_slot(SLOT_JOYSTICK)
                self._joystick_active = False
            return
        radius_norm = stick.size * 0.5  # deflection radius (fraction of min edge)
        # Convert radius from min-edge fraction to per-axis normalized units.
        min_edge = min(width, height)
        dx_norm = vx * radius_norm * min_edge / max(1, width)
        dy_norm = vy * radius_norm * min_edge / max(1, height)
        nx = stick.x + dx_norm
        ny = stick.y + dy_norm
        # Clamp deflection inside the display so the stick never leaves the screen.
        nx = max(0.01, min(0.99, nx))
        ny = max(0.01, min(0.99, ny))
        self.injector.set_slot(SLOT_JOYSTICK, nx, ny)
        self._joystick_active = True

    def _tick_buttons(self) -> None:
        held_ids: set[str] = set()
        for ctl in self.profile.by_type("button"):
            down = self._is_down(ctl.key) or (ctl.id in self.state.toggled)
            if down:
                held_ids.add(ctl.id)
        # Press newly-held buttons.
        for ctl_id in held_ids - set(self._slot_of):
            slot = self._next_slot
            self._next_slot += 1
            self._slot_of[ctl_id] = slot
            ctl = self.profile.control(ctl_id)
            if ctl is not None:
                self.injector.set_slot(slot, ctl.x, ctl.y)
        # Release buttons that went up.
        for ctl_id in list(self._slot_of):
            if ctl_id not in held_ids:
                self.injector.release_slot(self._slot_of.pop(ctl_id))

    def _tick_camera(self, width: int, height: int) -> None:
        dx, dy = self.state.delta_x, self.state.delta_y
        self.state.delta_x = 0.0
        self.state.delta_y = 0.0
        aims = self.profile.by_type("aim")
        if not aims or not self.aim_active():
            if self._camera_xy is not None:
                self.injector.release_slot(SLOT_CAMERA)
                self._camera_xy = None
            return
        aim = aims[0]
        if self._camera_xy is None:
            self._camera_xy = normalized_to_device(aim.x, aim.y, width, height)
        # Mouse right (dx>0) = look right. Mouse up (dy<0) = look up =
        # smaller device y, which is exactly dy's sign. Invert flips it.
        sign_y = -1.0 if self.profile.settings.get("invert_y") else 1.0
        try:
            y_ratio = float(self.profile.settings.get("sensitivity_y_ratio", 1.0))
        except (TypeError, ValueError):
            y_ratio = 1.0
        move_x = dx * self.sensitivity
        move_y = dy * self.sensitivity * y_ratio * sign_y
        # Right stick: full tilt ~600 device px/s at sens=6 (per-tick add).
        rsx, rsy = self.state.gamepad_right
        if rsx or rsy:
            move_x += rsx * self.sensitivity * 0.8
            move_y += (-rsy) * self.sensitivity * y_ratio * 0.8 * sign_y
        if move_x == 0 and move_y == 0:
            return
        x, y = self._camera_xy
        x, y = clamp_device_point(x + int(round(move_x)), y + int(round(move_y)), width, height)
        self._camera_xy = (x, y)
        self.injector.set_slot(SLOT_CAMERA, x / max(1, width - 1), y / max(1, height - 1))

    # -- teardown ---------------------------------------------------------------
    def release_all_locked(self) -> None:
        try:
            if self._joystick_active:
                self.injector.release_slot(SLOT_JOYSTICK)
                self._joystick_active = False
            self.injector.release_slot(SLOT_CAMERA)
            self._camera_xy = None
            for slot in self._slot_of.values():
                self.injector.release_slot(slot)
            self._slot_of.clear()
            self._next_slot = FIRST_BUTTON_SLOT
        except Exception:
            pass

    def release_all(self) -> None:
        with self._lock:
            self.release_all_locked()


def discover_touch_device(adb: AdbClientLike, timeout: int = 30):
    """Find the multitouch device via ``getevent -lp``. None if unavailable."""
    try:
        text = adb.shell("getevent -lp", timeout=timeout)
    except Exception:
        return None
    devices = parse_getevent(text)
    return devices[0] if devices else None


class AdbClientLike:
    """Typing hint only (AdbClient satisfies it)."""

    def shell(self, command: str, timeout: int = 30) -> str:  # pragma: no cover
        raise NotImplementedError
