"""Import BlueStacks/MSI-style keymapping files (``.cfg``, ParserVersion 17).

The reference file this was built against is a real BlueStacks export:

- ``Pan``     - shooting mode: look area, sensitivity + Y-ratio, fire
                button position, ``KeyStartStop`` (toggle shooting),
                ``KeySuspend`` (free cursor), mouse-acceleration flag.
- ``Dpad``    - movement stick (KeyUp/Down/Left/Right + center X/Y).
- ``Tap`` / ``TapRepeat`` / ``Script`` - buttons at X/Y (%) bound to a
  key, with a human label in ``Guidance.Key`` (e.g. "Jump", "Use scope").
- ``Key_alt1`` may bind a gamepad input ("GamepadA", chords...). We have
  no gamepad engine yet, so alternates are counted and reported, not
  silently dropped.

Coordinates in the file are screen percentages (0-100); ours are
normalized (0-1). Duplicate keys (players often leave several tap
positions for the same key while tuning) keep the *first* occurrence -
our engine binds one key to one button, and pressing one key must not
touch the screen in five places at once.

Known lossy bits (reported in the import result, never silent):
mouse-wheel/expr-driven controls, script *macros* (imported as plain
taps at their position), gamepad alternates, TapRepeat repeat-rate.
"""
from __future__ import annotations

import json
from pathlib import Path

from .keymap import Control, KeymapProfile, new_id, normalize_key

# BlueStacks sensitivity is a multiplier (1.0 ~= raw in-game drag).
# Our engine uses device-px-per-raw-count; ~6.0 reproduces a similar feel
# and stays adjustable per profile in the editor afterwards.
BS_SENSITIVITY_FACTOR = 6.0

_BS_KEY_MAP = {
    "MouseLButton": "MOUSE_LEFT",
    "MouseLeftButton": "MOUSE_LEFT",
    "MouseRButton": "MOUSE_RIGHT",
    "MouseRightButton": "MOUSE_RIGHT",
    "MouseMButton": "MOUSE_MIDDLE",
    "MouseMiddleButton": "MOUSE_MIDDLE",
    "MouseX1Button": "MOUSE_X1",
    "MouseX2Button": "MOUSE_X2",
    "MouseWheelUp": "MOUSE_WHEEL_UP",
    "MouseWheelDown": "MOUSE_WHEEL_DOWN",
    "Oem3": "`",
    "Oemcomma": ",",
    "OemPeriod": ".",
    "OemMinus": "-",
    "Oemplus": "=",
    "OemOpenBrackets": "[",
    "OemCloseBrackets": "]",
    "OemBackslash": "\\",
    "OemSemicolon": ";",
    "OemQuotes": "'",
    "OemQuestion": "/",
}


_BS_GAMEPAD_MAP = {
    "GamepadA": "GAMEPAD_A",
    "GamepadB": "GAMEPAD_B",
    "GamepadX": "GAMEPAD_X",
    "GamepadY": "GAMEPAD_Y",
    "GamepadDpadUp": "GAMEPAD_DPAD_UP",
    "GamepadDpadDown": "GAMEPAD_DPAD_DOWN",
    "GamepadDpadLeft": "GAMEPAD_DPAD_LEFT",
    "GamepadDpadRight": "GAMEPAD_DPAD_RIGHT",
    "GamepadLeftShoulder": "GAMEPAD_LB",
    "GamepadRightShoulder": "GAMEPAD_RB",
    "GamepadLTrigger": "GAMEPAD_LT",
    "GamepadRTrigger": "GAMEPAD_RT",
    "GamepadStart": "GAMEPAD_START",
    "GamepadBack": "GAMEPAD_BACK",
    "GamepadLeftThumb": "GAMEPAD_L3",
    "GamepadRightThumb": "GAMEPAD_R3",
}


def map_bs_key(raw: str | None) -> str | None:
    """BlueStacks key name -> our normalized key name (None = unsupported)."""
    if not raw:
        return None
    name = str(raw).strip()
    if not name:
        return None
    if name in _BS_GAMEPAD_MAP:
        return _BS_GAMEPAD_MAP[name]
    if name.lower().startswith("gamepad"):
        # Unknown gamepad input (sticks/chords like "A + B"): unsupported.
        return None
    if name in _BS_KEY_MAP:
        return _BS_KEY_MAP[name]
    return normalize_key(name)


def _pct(value, default: float = 50.0) -> float:
    try:
        return max(0.0, min(100.0, float(value))) / 100.0
    except (TypeError, ValueError):
        return default / 100.0


def _label(control: dict, fallback: str) -> str:
    guidance = control.get("Guidance") or {}
    for field in ("Key", "KeyAction", "Movement"):
        text = guidance.get(field)
        if isinstance(text, str) and text.strip() and len(text.strip()) < 40 \
                and " " not in text.strip().split("-", 1)[0][:1]:
            # Guidance values are short labels like "Jump"/"Use scope"
            # (translations live in the file's Strings table, not here).
            return text.strip()[:32]
    return fallback


def convert_scheme(scheme: dict) -> tuple[KeymapProfile, dict]:
    """One BlueStacks ControlScheme -> (KeymapProfile, import report)."""
    report = {
        "controls": 0, "buttons": 0, "joystick": 0, "aim": 0,
        "duplicate_keys_skipped": 0, "scripts_as_taps": 0,
        "gamepad_alts_ignored": 0, "unknown_types": 0, "repeat_taps": 0,
    }
    settings = {
        "mouse_sensitivity": 6.0,
        "sensitivity_y_ratio": 1.0,
        "aim_mode": "shoot",
        "invert_y": False,
        "shoot_toggle_key": "CTRL",
        "suspend_key": "P",
    }
    controls: list[Control] = []
    seen_keys: set[str] = set()

    def add_button(label: str, key: str | None, x: float, y: float,
                   size: float = 0.115) -> None:
        if not key:
            report["gamepad_alts_ignored"] += 1
            return
        if key in seen_keys:
            report["duplicate_keys_skipped"] += 1
            return
        seen_keys.add(key)
        controls.append(Control(
            id=new_id("btn"), type="button", label=label or key, key=key,
            x=x, y=y, size=size,
        ))
        report["buttons"] += 1

    for raw in scheme.get("GameControls") or []:
        ctype = str(raw.get("Type") or "")
        alt = raw.get("Key_alt1") or ""
        if isinstance(alt, str) and alt.lower().startswith("gamepad"):
            report["gamepad_alts_ignored"] += 1

        if ctype == "Pan":
            settings["aim_mode"] = "toggle"
            try:
                bs_sens = float(raw.get("Sensitivity") or 1.0)
            except (TypeError, ValueError):
                bs_sens = 1.0
            settings["mouse_sensitivity"] = round(
                max(0.5, min(20.0, bs_sens * BS_SENSITIVITY_FACTOR)), 2)
            try:
                ratio = float(raw.get("SensitivityRatioY") or 1.0)
            except (TypeError, ValueError):
                ratio = 1.0
            settings["sensitivity_y_ratio"] = max(0.1, min(2.0, ratio))
            settings["invert_y"] = False  # MouseAcceleration=False: raw deltas, like ours
            toggle = map_bs_key(raw.get("KeyStartStop"))
            if toggle:
                settings["shoot_toggle_key"] = toggle
            suspend = map_bs_key(raw.get("KeySuspend"))
            if suspend:
                settings["suspend_key"] = suspend
            controls.append(Control(
                id="aim", type="aim", label="Aim (shooting mode)",
                x=_pct(raw.get("X")), y=_pct(raw.get("Y")), size=0.22,
            ))
            report["aim"] += 1
            fire_key = map_bs_key(raw.get("KeyAction")) or "MOUSE_LEFT"
            add_button("Fire", fire_key,
                       _pct(raw.get("LButtonX"), 85.0),
                       _pct(raw.get("LButtonY"), 60.0), size=0.13)
        elif ctype == "Dpad":
            controls.append(Control(
                id="move", type="joystick", label="Move (WASD)",
                x=_pct(raw.get("X"), 20.0), y=_pct(raw.get("Y"), 80.0), size=0.20,
                keys={
                    "up": map_bs_key(raw.get("KeyUp")) or "W",
                    "down": map_bs_key(raw.get("KeyDown")) or "S",
                    "left": map_bs_key(raw.get("KeyLeft")) or "A",
                    "right": map_bs_key(raw.get("KeyRight")) or "D",
                },
            ))
            report["joystick"] += 1
        elif ctype in ("Tap", "TapRepeat", "Script"):
            if ctype == "TapRepeat":
                report["repeat_taps"] += 1
            if ctype == "Script":
                report["scripts_as_taps"] += 1
            key = map_bs_key(raw.get("Key"))
            add_button(_label(raw, key or "Button"), key,
                       _pct(raw.get("X")), _pct(raw.get("Y")))
        else:
            report["unknown_types"] += 1

    report["controls"] = len(controls)
    name = str(scheme.get("Name") or "Imported").strip()
    profile = KeymapProfile(
        name=f"{name} (imported)", package="", enabled=True,
        settings=settings, controls=controls,
    )
    return profile, report


def parse_bluestacks_cfg(source: str | Path) -> list[tuple[KeymapProfile, dict]]:
    """Parse a .cfg file (path or raw JSON text) -> [(profile, report), ...]."""
    text = Path(source).read_text(encoding="utf-8-sig") \
        if Path(source).exists() and len(str(source)) < 4096 else str(source)
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"Not a BlueStacks .cfg JSON file: {exc}") from exc
    schemes = data.get("ControlSchemes")
    if not isinstance(schemes, list) or not schemes:
        raise ValueError("No ControlSchemes found - is this a BlueStacks/MSI keymapping .cfg?")
    return [convert_scheme(s) for s in schemes if isinstance(s, dict)]


def import_cfg_file(path: str | Path, store) -> tuple[KeymapProfile, dict]:
    """Import the selected scheme from a .cfg into the store.

    The scheme marked Selected wins; otherwise the first scheme.
    """
    parsed = parse_bluestacks_cfg(path)
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    schemes = data.get("ControlSchemes") or []
    chosen = 0
    for i, scheme in enumerate(schemes):
        if isinstance(scheme, dict) and scheme.get("Selected"):
            chosen = i
            break
    profile, report = parsed[min(chosen, len(parsed) - 1)]
    report = dict(report)
    report["schemes"] = len(parsed)
    report["scheme_name"] = profile.name
    store.save(profile)
    return profile, report
