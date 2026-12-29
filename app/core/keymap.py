"""Keymapping profiles: schema, storage, coordinate math, key names.

Coordinates are *normalized* (0..1 across the Android display) so one
profile works at 720p, 1080p and after rotation. The input engine
converts them to device pixels using the live ``wm size``.

Control types:
  joystick - WASD-style movement stick (keys: up/down/left/right)
  button   - a tappable/holdable on-screen button bound to one key/mouse
  aim      - the free-look camera drag area (mouse movement while aiming)
"""
from __future__ import annotations

import json
import math
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

CONTROL_TYPES = ("joystick", "button", "aim")
BEHAVIORS = ("hold", "toggle")

DEFAULT_SETTINGS: dict = {
    "mouse_sensitivity": 6.0,   # device px per raw mouse count
    "aim_mode": "shoot",        # shoot | drag | always
    "invert_y": False,
}


def clamp01(v: float, lo: float = 0.02, hi: float = 0.98) -> float:
    return max(lo, min(hi, float(v)))


def new_id(prefix: str = "ctl") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


@dataclass
class Control:
    id: str
    type: str = "button"
    label: str = "Button"
    key: str | None = None                 # for button controls
    x: float = 0.5
    y: float = 0.5
    size: float = 0.13                     # fraction of the smaller display edge
    keys: dict = field(default_factory=dict)  # joystick: {up,down,left,right}
    behavior: str = "hold"                 # hold | toggle (buttons)
    show: bool = True

    def __post_init__(self):
        if self.type not in CONTROL_TYPES:
            self.type = "button"
        if self.behavior not in BEHAVIORS:
            self.behavior = "hold"
        self.x = clamp01(self.x)
        self.y = clamp01(self.y)
        self.size = max(0.04, min(0.45, float(self.size)))
        if self.key:
            self.key = normalize_key(self.key)
        if self.keys:
            self.keys = {str(k): (normalize_key(v) if v else v) for k, v in self.keys.items()}

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Control":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        clean = {k: v for k, v in (data or {}).items() if k in known}
        if not clean.get("id"):
            clean["id"] = new_id()
        return cls(**clean)


@dataclass
class KeymapProfile:
    name: str = "Default"
    package: str = ""                      # Android package this profile targets ("" = fallback)
    version: int = 1
    enabled: bool = True
    settings: dict = field(default_factory=lambda: dict(DEFAULT_SETTINGS))
    controls: list[Control] = field(default_factory=list)

    def __post_init__(self):
        merged = dict(DEFAULT_SETTINGS)
        merged.update(self.settings or {})
        self.settings = merged

    # -- helpers ------------------------------------------------------------
    def control(self, control_id: str) -> Control | None:
        for c in self.controls:
            if c.id == control_id:
                return c
        return None

    def by_type(self, ctype: str) -> list[Control]:
        return [c for c in self.controls if c.type == ctype and c.show]

    def joystick(self) -> Control | None:
        sticks = self.by_type("joystick")
        return sticks[0] if sticks else None

    def button_for_key(self, key: str) -> Control | None:
        key = normalize_key(key)
        for c in self.by_type("button"):
            if c.key == key:
                return c
        return None

    # -- persistence ----------------------------------------------------------
    def to_dict(self) -> dict:
        data = {
            "name": self.name,
            "package": self.package,
            "version": self.version,
            "enabled": self.enabled,
            "settings": self.settings,
            "controls": [c.to_dict() for c in self.controls],
        }
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "KeymapProfile":
        data = data or {}
        profile = cls(
            name=str(data.get("name") or "Default"),
            package=str(data.get("package") or ""),
            version=int(data.get("version") or 1),
            enabled=bool(data.get("enabled", True)),
            settings=dict(data.get("settings") or {}),
        )
        seen: set[str] = set()
        for raw in data.get("controls") or []:
            ctl = Control.from_dict(raw)
            if ctl.id in seen:  # guarantee uniqueness after hand-edits
                ctl.id = new_id(ctl.type)
            seen.add(ctl.id)
            profile.controls.append(ctl)
        return profile

    def validate(self) -> list[str]:
        problems: list[str] = []
        ids = [c.id for c in self.controls]
        if len(ids) != len(set(ids)):
            problems.append("duplicate control ids")
        for c in self.controls:
            if not (0 < c.x < 1 and 0 < c.y < 1):
                problems.append(f"control {c.id} is off-screen")
            if c.type == "button" and not c.key:
                problems.append(f"button {c.label} has no key bound")
            if c.type == "joystick" and len(c.keys) < 4:
                problems.append(f"joystick {c.label} needs up/down/left/right keys")
        return problems


# --------------------------------------------------------------------------
# Key names
# --------------------------------------------------------------------------
MOUSE_KEYS = {
    "MOUSE_LEFT", "MOUSE_RIGHT", "MOUSE_MIDDLE",
    "MOUSE_X1", "MOUSE_X2", "MOUSE_WHEEL_UP", "MOUSE_WHEEL_DOWN",
}

# Windows raw-input scancodes (Set 1) -> friendly names. Extended keys
# (E0 prefix) are handled separately in key_from_scancode.
SCANCODE_TO_KEY: dict[int, str] = {
    0x02: "1", 0x03: "2", 0x04: "3", 0x05: "4", 0x06: "5",
    0x07: "6", 0x08: "7", 0x09: "8", 0x0A: "9", 0x0B: "0",
    0x0C: "-", 0x0D: "=", 0x0F: "TAB", 0x10: "Q", 0x11: "W",
    0x12: "E", 0x13: "R", 0x14: "T", 0x15: "Y", 0x16: "U",
    0x17: "I", 0x18: "O", 0x19: "P", 0x1A: "[", 0x1B: "]",
    0x1E: "A", 0x1F: "S", 0x20: "D", 0x21: "F", 0x22: "G",
    0x23: "H", 0x24: "J", 0x25: "K", 0x26: "L", 0x27: ";",
    0x28: "'", 0x29: "`", 0x2B: "\\", 0x2C: "Z", 0x2D: "X",
    0x2E: "C", 0x2F: "V", 0x30: "B", 0x31: "N", 0x32: "M",
    0x33: ",", 0x34: ".", 0x35: "/", 0x39: "SPACE",
    0x3A: "CAPSLOCK",
    0x3B: "F1", 0x3C: "F2", 0x3D: "F3", 0x3E: "F4",
    0x3F: "F5", 0x40: "F6", 0x41: "F7", 0x42: "F8",
    0x43: "F9", 0x44: "F10",
    0x57: "F11", 0x58: "F12",
    0x0E: "BACKSPACE", 0x1C: "ENTER", 0x01: "ESCAPE",
}

EXTENDED_SCANCODE_TO_KEY: dict[int, str] = {
    0x1D: "CTRL_R", 0x38: "ALT_R",
    0x47: "HOME", 0x48: "UP", 0x49: "PAGEUP",
    0x4B: "LEFT", 0x4D: "RIGHT", 0x4F: "END",
    0x50: "DOWN", 0x51: "PAGEDOWN", 0x52: "INSERT", 0x53: "DELETE",
    0x5B: "LWIN", 0x5C: "RWIN",
}

_LEFT_MODIFIERS = {0x2A: "SHIFT", 0x1D: "CTRL", 0x38: "ALT"}


def key_from_scancode(scancode: int, extended: bool = False) -> str | None:
    if extended:
        return EXTENDED_SCANCODE_TO_KEY.get(scancode)
    if scancode in _LEFT_MODIFIERS:
        return _LEFT_MODIFIERS[scancode]
    return SCANCODE_TO_KEY.get(scancode)


def normalize_key(raw: str | None) -> str | None:
    if not raw:
        return None
    key = str(raw).strip().upper()
    aliases = {
        "SPACEBAR": "SPACE", "SPACE_BAR": "SPACE", " ": "SPACE",
        "CONTROL": "CTRL", "LCTRL": "CTRL", "RCTRL": "CTRL_R",
        "LSHIFT": "SHIFT", "RSHIFT": "SHIFT",
        "LALT": "ALT", "RALT": "ALT_R",
        "ESC": "ESCAPE", "RETURN": "ENTER", "BACK": "BACKSPACE",
        "LMB": "MOUSE_LEFT", "RMB": "MOUSE_RIGHT", "MMB": "MOUSE_MIDDLE",
        "LEFT_CLICK": "MOUSE_LEFT", "RIGHT_CLICK": "MOUSE_RIGHT",
    }
    return aliases.get(key, key)


# --------------------------------------------------------------------------
# Geometry (pure functions - unit tested)
# --------------------------------------------------------------------------
def normalized_to_device(x: float, y: float, width: int, height: int) -> tuple[int, int]:
    dx = int(round(clamp01(x, 0.0, 1.0) * max(1, width - 1)))
    dy = int(round(clamp01(y, 0.0, 1.0) * max(1, height - 1)))
    return dx, dy


def joystick_vector(pressed_keys: set[str], keys: dict) -> tuple[float, float]:
    """Movement vector in [-1, 1] from the currently pressed keys."""
    dx = dy = 0.0
    up = normalize_key(keys.get("up", ""))
    down = normalize_key(keys.get("down", ""))
    left = normalize_key(keys.get("left", ""))
    right = normalize_key(keys.get("right", ""))
    if up and up in pressed_keys:
        dy -= 1.0
    if down and down in pressed_keys:
        dy += 1.0
    if left and left in pressed_keys:
        dx -= 1.0
    if right and right in pressed_keys:
        dx += 1.0
    if dx == 0 and dy == 0:
        return (0.0, 0.0)
    mag = math.hypot(dx, dy)
    return (dx / mag, dy / mag)


def clamp_device_point(x: int, y: int, width: int, height: int, margin: int = 8) -> tuple[int, int]:
    return (
        max(margin, min(width - 1 - margin, int(x))),
        max(margin, min(height - 1 - margin, int(y))),
    )


# --------------------------------------------------------------------------
# Storage
# --------------------------------------------------------------------------
class KeymapStore:
    def __init__(self, directory: Path):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)

    def _path_for(self, profile: KeymapProfile) -> Path:
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in profile.name)
        return self.dir / f"{safe}.json"

    def save(self, profile: KeymapProfile) -> Path:
        path = self._path_for(profile)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(profile.to_dict(), indent=2, ensure_ascii=False),
                       encoding="utf-8")
        tmp.replace(path)
        return path

    def load_file(self, path: Path) -> KeymapProfile | None:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return KeymapProfile.from_dict(data)

    def load_all(self) -> list[KeymapProfile]:
        profiles = []
        for path in sorted(self.dir.glob("*.json")):
            profile = self.load_file(path)
            if profile is not None:
                profiles.append(profile)
        return profiles

    def get_for_package(self, package: str, profiles: list[KeymapProfile] | None = None) -> KeymapProfile:
        all_profiles = profiles if profiles is not None else self.load_all()
        for profile in all_profiles:
            if profile.package and profile.package == package:
                return profile
        for profile in all_profiles:
            if not profile.package:
                return profile
        from .presets import default_profile

        return default_profile()

    def ensure_profile_for_package(self, package: str) -> KeymapProfile:
        """Return the dedicated profile for a package, creating one from
        the Default template the first time a game is launched.

        Real emulators (MSI/BlueStacks) do this automatically: every game
        gets its own customizable keymapping profile instead of sharing
        one generic layout forever.
        """
        import copy

        existing = self.get_for_package(package) if package else None
        if package and existing is not None and existing.package == package:
            return existing
        from .presets import default_profile

        profile = copy.deepcopy(default_profile())
        profile.package = package or ""
        short = package.rsplit(".", 1)[-1] if package else "default"
        profile.name = f"{short} ({package})" if package else "Default"
        self.save(profile)
        return profile

    def seed_presets(self) -> None:
        """Write built-in presets the first time (never overwrite user edits)."""
        from .presets import all_presets

        for preset in all_presets():
            path = self._path_for(preset)
            if not path.exists():
                self.save(preset)
