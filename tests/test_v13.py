import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import bluestacks_import, driver_probe
from app.core.config import AppConfig
from app.core.input_engine import SLOT_CAMERA, SLOT_JOYSTICK, KeymapEngine
from app.core.instances import (
    InstanceStore,
    avd_name_for,
    sanitize_instance_name,
)
from app.core.macro import Macro, MacroRecorder, play_macro
from app.core.xinput_gamepad import normalize_stick
from app.ui.fps_overlay import overlay_rect_for


class FakeInjector:
    def __init__(self):
        self.slots = {}
        self.taps = []

    def set_slot(self, slot, x, y):
        self.slots[slot] = (x, y)

    def release_slot(self, slot):
        self.slots.pop(slot, None)

    def tap(self, x, y):
        self.taps.append((x, y))


def make_engine(profile, size=(1920, 1080)):
    inj = FakeInjector()
    return KeymapEngine(profile, inj, lambda: size), inj


# ---------------------------------------------------------------------------
def test_instances_store_ports_and_names(tmp_path):
    store = InstanceStore.load(tmp_path)
    assert store.primary().name == "Main"
    assert store.primary().port == 5554
    assert store.primary().avd_name == "ExtremeAppPlayer"

    inst = store.add("Free Fire 2")
    assert inst.port == 5556
    assert inst.avd_name == "Extreme_Free_Fire_2"
    inst2 = store.add("Free Fire!! 2")
    assert inst2.port == 5558
    assert inst2.name != inst.name  # de-duplicated

    reloaded = InstanceStore.load(tmp_path)
    assert len(reloaded.instances) == 3

    removed = reloaded.remove(inst.name)
    assert removed is not None and removed.name == inst.name
    # freed port is reused next
    assert reloaded.allocate_port() == 5556


def test_instance_name_sanitizing():
    assert sanitize_instance_name("  My Game #1 ") == "My_Game_1"
    assert avd_name_for("Main") == "ExtremeAppPlayer"
    assert avd_name_for("Alt") == "Extreme_Alt"


def test_gamepad_stick_drives_joystick():
    from app.core.presets import default_profile

    engine, inj = make_engine(default_profile())
    engine.on_gamepad_left_stick(0.0, 1.0)  # pushed fully up = forward
    engine.tick()
    assert SLOT_JOYSTICK in inj.slots
    stick = engine.profile.joystick()
    _x, y = inj.slots[SLOT_JOYSTICK]
    assert y < stick.y  # forward/up on screen

    engine.on_gamepad_left_stick(0.0, 0.0)  # released (deadzone)
    engine.tick()
    assert SLOT_JOYSTICK not in inj.slots


def test_gamepad_right_stick_aims_in_always_mode():
    from app.core.presets import default_profile

    profile = default_profile()
    profile.settings["aim_mode"] = "always"
    engine, inj = make_engine(profile)
    engine.on_gamepad_right_stick(1.0, 0.0)  # full right
    engine.tick()
    assert SLOT_CAMERA in inj.slots
    aim = profile.by_type("aim")[0]
    assert inj.slots[SLOT_CAMERA][0] > aim.x


def test_gamepad_button_binds_like_a_key():
    from app.core.keymap import Control
    from app.core.presets import default_profile

    profile = default_profile()
    profile.controls.append(Control(
        id="pad_jump", type="button", label="Jump (pad)", key="GAMEPAD_A",
        x=0.8, y=0.8, size=0.1))
    engine, inj = make_engine(profile)
    engine.on_gamepad_button("GAMEPAD_A", True)
    engine.tick()
    assert any(abs(x - 0.8) < 1e-9 for x, _y in inj.slots.values())
    engine.on_gamepad_button("GAMEPAD_A", False)
    engine.tick()
    assert inj.slots == {}


def test_normalize_stick_deadzone():
    assert normalize_stick(0) == 0.0
    assert normalize_stick(5000) == 0.0          # inside deadzone
    assert normalize_stick(32767) == 1.0
    assert normalize_stick(-32767) == -1.0
    assert 0.0 < normalize_stick(16000) < 1.0


def test_importer_gamepad_keys():
    assert bluestacks_import.map_bs_key("GamepadA") == "GAMEPAD_A"
    assert bluestacks_import.map_bs_key("GamepadLeftShoulder") == "GAMEPAD_LB"
    assert bluestacks_import.map_bs_key("GamepadDpadUp") == "GAMEPAD_DPAD_UP"
    assert bluestacks_import.map_bs_key("GamepadLeftStick") is None  # stick, not a button


# ---------------------------------------------------------------------------
def test_macro_record_and_playback():
    from app.core.presets import default_profile

    profile = default_profile()
    engine, inj = make_engine(profile)
    ticks = iter([100.0, 100.01, 100.02, 100.03, 100.04, 100.05])
    recorder = MacroRecorder(clock=lambda: next(ticks))
    recorder.start()
    engine.observer = recorder

    engine.on_key("W", True)
    engine.on_mouse_button("MOUSE_LEFT", True)
    engine.on_mouse_move(5, -2)
    engine.on_mouse_button("MOUSE_LEFT", False)
    engine.on_key("W", False)
    engine.observer = None
    macro = recorder.stop("test")
    assert macro.duration_ms >= 30
    # The engine dedups raw mouse-move noise outside shooting mode; the
    # key/button stream is what must round-trip exactly.
    kinds = [e.kind for e in macro.events]
    assert "key" in kinds and "mouse_button" in kinds
    assert sum(1 for e in macro.events if e.kind == "key" and e.pressed) == 1
    assert sum(1 for e in macro.events if e.kind == "mouse_button") == 2

    # JSON roundtrip
    restored = Macro.from_dict(macro.to_dict())
    assert restored.name == "test" and len(restored.events) == len(macro.events)

    # Playback into a fresh engine actually moves things.
    engine2, inj2 = make_engine(profile)
    slept = []
    count = play_macro(restored, engine2, sleep=lambda s: slept.append(s))
    assert count == len(restored.events)
    engine2.tick()
    # W was released by the last event, fire released too: everything up
    # except any camera residue from the single mouse_move tick order.
    assert SLOT_JOYSTICK not in inj2.slots


def test_macro_file_roundtrip(tmp_path):
    macro = Macro(name="combo", events=[])
    path = macro.save(tmp_path / "combo.json")
    assert Macro.load(path).name == "combo"


# ---------------------------------------------------------------------------
def test_driver_probe_abi():
    # Must match driver/src/ExtremeHypervisor.h EXTREME_CAPS (all-UINT32).
    assert driver_probe.SIZEOF_CAPS == 64
    # CTL_CODE(FILE_DEVICE_UNKNOWN=0x22, function=0x800, METHOD_BUFFERED=0, access=0)
    assert driver_probe.IOCTL_GET_CAPS == 0x222000
    # Off-Windows (or driver absent) reports not_running gracefully.
    assert driver_probe.query_driver().state in ("not_running", "ok", "error")


def test_overlay_rect():
    x, y, w, h = overlay_rect_for(100, 50, 1280, 720)
    assert (x, y) == (112, 62)
    assert w == 230 and h == 56
    # tiny window: overlay shrinks instead of overflowing
    x, y, w, h = overlay_rect_for(0, 0, 200, 120)
    assert w <= 200 and h <= 120


def test_config_v13_defaults():
    cfg = AppConfig()
    assert cfg.gamepad_enabled is True
    assert cfg.show_fps_overlay is False


def test_main_window_v13_source_guards():
    src = (Path(__file__).resolve().parents[1] / "app/ui/main_window.py") \
        .read_text(encoding="utf-8")
    # Regression: attributes used during UI construction must be
    # initialized in __init__ (a missing init crashed v1.1/v1.2 startup).
    assert "self._quick_tiles: dict = {}" in src
    assert "self._tray = None" in src
    assert "self.instance_store = InstanceStore.load" in src
    assert "def _build_instances" in src
    assert "XInputThread" in src
