"""Built-in keymapping presets (starting layouts, BlueStacks-style).

Positions are normalized landscape coordinates. They are *starting
points*: every player must drag controls to match their own in-game
button layout once, exactly like BlueStacks/MSI first-run setup.
"""
from __future__ import annotations

from .keymap import Control, KeymapProfile


def _stick() -> Control:
    return Control(
        id="move", type="joystick", label="Move (WASD)",
        x=0.155, y=0.70, size=0.20,
        keys={"up": "W", "down": "S", "left": "A", "right": "D"},
    )


def _aim() -> Control:
    return Control(
        id="aim", type="aim", label="Aim (mouse)",
        x=0.72, y=0.42, size=0.20,
    )


def _btn(cid: str, label: str, key: str, x: float, y: float,
         size: float = 0.115, behavior: str = "hold") -> Control:
    return Control(id=cid, type="button", label=label, key=key,
                   x=x, y=y, size=size, behavior=behavior)


def default_profile() -> KeymapProfile:
    return KeymapProfile(
        name="Default", package="", enabled=True,
        settings={"mouse_sensitivity": 6.0, "aim_mode": "shoot", "invert_y": False},
        controls=[
            _stick(),
            _aim(),
            _btn("fire", "Fire", "MOUSE_LEFT", 0.845, 0.57, 0.125),
            _btn("jump", "Jump", "SPACE", 0.77, 0.80),
            _btn("crouch", "Crouch", "C", 0.885, 0.80),
            _btn("reload", "Reload", "R", 0.75, 0.66, 0.095),
            _btn("scope", "Scope", "MOUSE_RIGHT", 0.70, 0.55, 0.095, behavior="toggle"),
        ],
    )


def free_fire_profile() -> KeymapProfile:
    return KeymapProfile(
        name="Free Fire / MAX", package="com.dts.freefiremax", enabled=True,
        settings={"mouse_sensitivity": 7.0, "aim_mode": "shoot", "invert_y": False},
        controls=[
            _stick(),
            _aim(),
            _btn("fire", "Fire", "MOUSE_LEFT", 0.855, 0.55, 0.135),
            _btn("jump", "Jump", "SPACE", 0.775, 0.815),
            _btn("crouch", "Crouch", "C", 0.885, 0.815, 0.10),
            _btn("prone", "Prone", "X", 0.885, 0.70, 0.10),
            _btn("reload", "Reload", "R", 0.745, 0.67, 0.095),
            _btn("skill", "Skill", "F", 0.655, 0.80, 0.105),
            _btn("grenade", "Grenade", "G", 0.60, 0.68, 0.095),
            _btn("weapon1", "Weapon 1", "1", 0.50, 0.12, 0.085),
            _btn("weapon2", "Weapon 2", "2", 0.57, 0.12, 0.085),
            _btn("scope", "Scope", "MOUSE_RIGHT", 0.695, 0.54, 0.095, behavior="toggle"),
            _btn("map", "Map", "TAB", 0.055, 0.14, 0.09),
        ],
    )


def pubg_profile() -> KeymapProfile:
    return KeymapProfile(
        name="PUBG Mobile / BGMI", package="com.tencent.ig", enabled=True,
        settings={"mouse_sensitivity": 6.5, "aim_mode": "shoot", "invert_y": False},
        controls=[
            _stick(),
            _aim(),
            _btn("fire", "Fire", "MOUSE_LEFT", 0.86, 0.55, 0.13),
            _btn("ads", "Aim / ADS", "MOUSE_RIGHT", 0.715, 0.545, 0.10, behavior="toggle"),
            _btn("jump", "Jump", "SPACE", 0.79, 0.815),
            _btn("crouch", "Crouch", "CTRL", 0.885, 0.815, 0.10),
            _btn("prone", "Prone", "Z", 0.885, 0.70, 0.10),
            _btn("lean_left", "Lean L", "Q", 0.615, 0.80, 0.10),
            _btn("lean_right", "Lean R", "E", 0.68, 0.80, 0.10),
            _btn("reload", "Reload", "R", 0.75, 0.67, 0.095),
            _btn("weapon1", "Weapon 1", "1", 0.485, 0.11, 0.085),
            _btn("weapon2", "Weapon 2", "2", 0.555, 0.11, 0.085),
            _btn("scope_item", "Scope item", "T", 0.645, 0.11, 0.085),
            _btn("fire2", "Fire (2nd)", "MOUSE_X1", 0.80, 0.40, 0.10),
        ],
    )


def codm_profile() -> KeymapProfile:
    return KeymapProfile(
        name="COD Mobile", package="com.activision.callofduty.shooter", enabled=True,
        settings={"mouse_sensitivity": 7.5, "aim_mode": "shoot", "invert_y": False},
        controls=[
            _stick(),
            _aim(),
            _btn("fire", "Fire", "MOUSE_LEFT", 0.86, 0.54, 0.135),
            _btn("ads", "ADS", "MOUSE_RIGHT", 0.715, 0.545, 0.10),
            _btn("jump", "Jump", "SPACE", 0.785, 0.815),
            _btn("slide", "Slide", "CTRL", 0.885, 0.815, 0.10),
            _btn("crouch", "Crouch", "C", 0.885, 0.70, 0.10),
            _btn("reload", "Reload", "R", 0.75, 0.66, 0.095),
            _btn("tactical", "Tactical", "Q", 0.63, 0.80, 0.105),
            _btn("lethal", "Lethal", "E", 0.695, 0.80, 0.105),
            _btn("weapon1", "Weapon 1", "1", 0.49, 0.12, 0.085),
            _btn("weapon2", "Weapon 2", "2", 0.56, 0.12, 0.085),
        ],
    )


def all_presets() -> list[KeymapProfile]:
    return [default_profile(), free_fire_profile(), pubg_profile(), codm_profile()]
