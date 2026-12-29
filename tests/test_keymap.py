import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import presets
from app.core.input_engine import (
    SLOT_CAMERA,
    SLOT_JOYSTICK,
    KeymapEngine,
    TouchDevice,
    parse_getevent,
    scale_to_device,
)
from app.core.keymap import (
    KeymapProfile,
    joystick_vector,
    key_from_scancode,
    normalized_to_device,
    normalize_key,
)


# ----------------------------------------------------------------------
class FakeInjector:
    def __init__(self):
        self.slots: dict[int, tuple[float, float]] = {}
        self.released: list[int] = []
        self.taps: list[tuple[float, float]] = []

    def set_slot(self, slot, x, y):
        self.slots[slot] = (x, y)

    def release_slot(self, slot):
        self.slots.pop(slot, None)
        self.released.append(slot)

    def tap(self, x, y):
        self.taps.append((x, y))


def make_engine(profile=None, size=(1080, 1920)):
    profile = profile or presets.default_profile()
    inj = FakeInjector()
    engine = KeymapEngine(profile, inj, lambda: size)
    return engine, inj


# ----------------------------------------------------------------------
def test_presets_validate_clean():
    for profile in presets.all_presets():
        problems = profile.validate()
        assert problems == [], f"{profile.name}: {problems}"
        ids = [c.id for c in profile.controls]
        assert len(ids) == len(set(ids))
        for ctl in profile.controls:
            assert 0.02 <= ctl.x <= 0.98
            assert 0.02 <= ctl.y <= 0.98


def test_preset_packages():
    pkgs = {p.package for p in presets.all_presets()}
    assert "com.dts.freefiremax" in pkgs
    assert "com.tencent.ig" in pkgs
    assert "com.activision.callofduty.shooter" in pkgs


def test_profile_roundtrip():
    profile = presets.free_fire_profile()
    restored = KeymapProfile.from_dict(profile.to_dict())
    assert restored.name == profile.name
    assert restored.package == profile.package
    assert len(restored.controls) == len(profile.controls)
    fire = restored.button_for_key("MOUSE_LEFT")
    assert fire is not None and fire.label == "Fire"


def test_profile_rejects_duplicate_ids_on_load():
    data = presets.default_profile().to_dict()
    dup = dict(data["controls"][0])
    data["controls"].append(dup)
    restored = KeymapProfile.from_dict(data)
    ids = [c.id for c in restored.controls]
    assert len(ids) == len(set(ids))


def test_key_normalization_and_scancodes():
    assert normalize_key("spacebar") == "SPACE"
    assert normalize_key("lmb") == "MOUSE_LEFT"
    assert key_from_scancode(0x11) == "W"
    assert key_from_scancode(0x1E) == "A"
    assert key_from_scancode(0x39) == "SPACE"
    assert key_from_scancode(0x2A) == "SHIFT"
    assert key_from_scancode(0x1D, extended=True) == "CTRL_R"
    assert key_from_scancode(0xFFFF) is None


def test_geometry():
    assert normalized_to_device(0.0, 0.0, 1080, 1920) == (0, 0)
    assert normalized_to_device(1.0, 1.0, 1080, 1920) == (1079, 1919)
    assert normalized_to_device(9.9, -3, 100, 100) == (99, 0)


def test_joystick_vector():
    keys = {"up": "W", "down": "S", "left": "A", "right": "D"}
    assert joystick_vector(set(), keys) == (0.0, 0.0)
    assert joystick_vector({"W"}, keys) == (0.0, -1.0)
    dx, dy = joystick_vector({"W", "D"}, keys)
    assert dx > 0 and dy < 0
    assert abs((dx * dx + dy * dy) ** 0.5 - 1.0) < 1e-9


def test_engine_joystick_moves_and_releases():
    engine, inj = make_engine()
    engine.on_key("W", True)
    engine.tick()
    assert SLOT_JOYSTICK in inj.slots
    x, y = inj.slots[SLOT_JOYSTICK]
    stick = engine.profile.joystick()
    assert y < stick.y           # pushed up
    assert abs(x - stick.x) < 1e-9
    engine.on_key("W", False)
    engine.tick()
    assert SLOT_JOYSTICK not in inj.slots


def test_engine_fire_button_hold_and_release():
    engine, inj = make_engine()
    engine.on_mouse_button("MOUSE_LEFT", True)
    engine.tick()
    assert len(inj.slots) >= 1   # fire slot down (plus camera right after first move none)
    engine.on_mouse_button("MOUSE_LEFT", False)
    engine.tick()
    assert inj.slots == {}


def test_engine_shoot_mode_camera_follows_mouse():
    engine, inj = make_engine(size=(1920, 1080))  # landscape game
    engine.on_mouse_button("MOUSE_LEFT", True)
    engine.tick()
    aim_area = engine.profile.by_type("aim")[0]
    start = normalized_to_device(aim_area.x, aim_area.y, 1920, 1080)
    engine.on_mouse_move(10, -5)  # right + up
    engine.tick()
    assert SLOT_CAMERA in inj.slots
    cx, cy = inj.slots[SLOT_CAMERA]
    dev = normalized_to_device(cx, cy, 1920, 1080)
    assert dev[0] > start[0]      # looked right
    assert dev[1] < start[1]      # looked up
    engine.on_mouse_button("MOUSE_LEFT", False)
    engine.tick()
    assert SLOT_CAMERA not in inj.slots


def test_engine_drag_mode_needs_right_mouse():
    profile = presets.default_profile()
    profile.settings["aim_mode"] = "drag"
    engine, inj = make_engine(profile)
    engine.on_mouse_move(20, 0)
    engine.tick()
    assert SLOT_CAMERA not in inj.slots
    engine.on_mouse_button("MOUSE_RIGHT", True)
    engine.on_mouse_move(20, 0)
    engine.tick()
    assert SLOT_CAMERA in inj.slots


def test_engine_toggle_scope_stays_on():
    profile = presets.pubg_profile()
    engine, inj = make_engine(profile)
    engine.on_mouse_button("MOUSE_RIGHT", True)
    engine.tick()
    ads = engine.profile.control("ads")
    assert ads is not None and ads.behavior == "toggle"
    assert any(abs(x - ads.x) < 1e-9 for x, _y in inj.slots.values())
    engine.on_mouse_button("MOUSE_RIGHT", False)
    engine.tick()
    # toggle keeps ADS held after release
    assert any(abs(x - ads.x) < 1e-9 for x, _y in inj.slots.values())
    # second click turns it off
    engine.on_mouse_button("MOUSE_RIGHT", True)
    engine.on_mouse_button("MOUSE_RIGHT", False)
    engine.tick()
    assert not any(abs(x - ads.x) < 1e-9 for x, _y in inj.slots.values())


def test_engine_disabled_releases_everything():
    engine, inj = make_engine()
    engine.on_key("D", True)
    engine.tick()
    assert inj.slots
    engine.set_enabled(False)
    assert inj.slots == {}


def test_engine_wheel_tap():
    profile = presets.default_profile()
    profile.controls.append(
        type(profile.controls[2])(
            id="wheel_up", type="button", label="Next weapon",
            key="MOUSE_WHEEL_UP", x=0.6, y=0.3, size=0.1,
        )
    )
    engine, inj = make_engine(profile)
    engine.on_wheel(1)
    assert inj.taps == [(0.6, 0.3)]


# ----------------------------------------------------------------------
def test_parse_getevent_prefers_touchscreen():
    samples = """/dev/input/event3: "qemu-input-mouse"
  ABS_X                 : value 0, min 0, max 32767, fuzz 0, flat 0, resolution 0
  ABS_Y                 : value 0, min 0, max 32767, fuzz 0, flat 0, resolution 0
/dev/input/event5: "ft5x_ts"
  ABS_MT_SLOT           : value 0, min 0, max 9, fuzz 0, flat 0, resolution 0
  ABS_MT_POSITION_X     : value 0, min 0, max 1079, fuzz 0, flat 0, resolution 0
  ABS_MT_POSITION_Y     : value 0, min 0, max 1919, fuzz 0, flat 0, resolution 0
/dev/input/event2: "AT Translated Set 2 keyboard"
"""
    devices = parse_getevent(samples)
    assert devices[0].path == "/dev/input/event5"
    assert devices[0].max_x == 1079
    assert devices[0].max_y == 1919


def test_sendevent_injector_lines():
    from app.core.input_engine import SendeventInjector

    class FakeShell:
        def __init__(self):
            self.lines: list[str] = []

        def write_lines(self, lines):
            self.lines.extend(lines)

    shell = FakeShell()
    inj = SendeventInjector(shell, TouchDevice(path="/dev/input/event5",
                                               max_x=1079, max_y=1919))
    inj.set_slot(0, 0.5, 0.5)
    text = "\n".join(shell.lines)
    assert "sendevent /dev/input/event5 3 47 0" in text          # ABS_MT_SLOT 0
    assert "sendevent /dev/input/event5 3 57" in text            # tracking id
    assert "sendevent /dev/input/event5 3 53 540" in text        # ~half of 1079
    assert "sendevent /dev/input/event5 1 330 1" in text         # BTN_TOUCH down
    shell.lines.clear()
    inj.release_slot(0)
    text = "\n".join(shell.lines)
    assert " 57 -1" in text
    assert "sendevent /dev/input/event5 1 330 0" in text         # BTN_TOUCH up
    assert scale_to_device(2.0, 100) == 100
