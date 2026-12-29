import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import bluestacks_import, custom_image, performance
from app.core.config import AppConfig
from app.core.input_engine import SLOT_CAMERA, KeymapEngine
from app.core.keymap import KeymapStore
from app.core.paths import AppPaths
from app.core.system_check import hvci_enabled_from_value

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "nov.cfg"


class FakeInjector:
    def __init__(self):
        self.slots = {}

    def set_slot(self, slot, x, y):
        self.slots[slot] = (x, y)

    def release_slot(self, slot):
        self.slots.pop(slot, None)

    def tap(self, x, y):
        pass


def imported_profile():
    profiles = bluestacks_import.parse_bluestacks_cfg(FIXTURE)
    assert len(profiles) == 1
    return profiles[0]


def test_nov_cfg_import_structure():
    profile, report = imported_profile()
    assert profile.name == "old (imported)"
    assert report["joystick"] == 1
    assert report["aim"] == 1
    assert report["scripts_as_taps"] == 4
    assert report["duplicate_keys_skipped"] > 0
    assert report["buttons"] == len(profile.by_type("button"))
    # every button key is unique (first occurrence wins)
    keys = [c.key for c in profile.by_type("button")]
    assert len(keys) == len(set(keys))


def test_nov_cfg_import_values():
    profile, _report = imported_profile()
    # Pan (shooting mode) from the file: Sens 0.84, YRatio 0.7738..., Ctrl/P
    assert profile.settings["aim_mode"] == "toggle"
    assert abs(profile.settings["mouse_sensitivity"] - 0.84 * 6.0) < 0.01
    assert abs(profile.settings["sensitivity_y_ratio"] - 0.7738095238) < 0.001
    assert profile.settings["shoot_toggle_key"] == "CTRL"
    assert profile.settings["suspend_key"] == "P"

    stick = profile.joystick()
    assert stick is not None
    assert (stick.x, stick.y) == (0.20, 0.80)
    assert stick.keys == {"up": "W", "down": "S", "left": "A", "right": "D"}

    fire = profile.button_for_key("MOUSE_LEFT")
    assert fire is not None
    assert abs(fire.x - 0.7765) < 0.001 and abs(fire.y - 0.8461) < 0.001

    scope = profile.button_for_key("MOUSE_RIGHT")
    assert scope is not None and scope.label == "Use scope"
    jump = profile.button_for_key("SPACE")
    assert jump is not None and jump.label == "Jump"
    backpack = profile.button_for_key("TAB")
    assert backpack is not None and backpack.label == "Backpack"

    aim = profile.by_type("aim")[0]
    assert abs(aim.x - 0.7343) < 0.001 and abs(aim.y - 0.5687) < 0.001


def test_map_bs_key():
    assert bluestacks_import.map_bs_key("MouseLButton") == "MOUSE_LEFT"
    assert bluestacks_import.map_bs_key("MouseRButton") == "MOUSE_RIGHT"
    assert bluestacks_import.map_bs_key("Space") == "SPACE"
    assert bluestacks_import.map_bs_key("Oem3") == "`"
    assert bluestacks_import.map_bs_key("GamepadA") == "GAMEPAD_A"  # gamepad binds mapped in v1.3
    assert bluestacks_import.map_bs_key("") is None


def test_engine_toggle_shooting_mode():
    profile, _ = imported_profile()
    inj = FakeInjector()
    engine = KeymapEngine(profile, inj, lambda: (1920, 1080))

    # Not captured before toggling on.
    engine.on_mouse_move(10, 0)
    engine.tick()
    assert SLOT_CAMERA not in inj.slots

    # Ctrl toggles shooting mode on (BlueStacks Pan KeyStartStop).
    engine.on_key("CTRL", True)
    engine.on_key("CTRL", False)
    assert engine.mouse_captured()
    engine.on_mouse_move(10, 0)
    engine.tick()
    assert SLOT_CAMERA in inj.slots

    # P suspends (KeySuspend): camera released, cursor free again.
    engine.on_key("P", True)
    engine.on_key("P", False)
    assert not engine.mouse_captured()
    engine.tick()
    assert SLOT_CAMERA not in inj.slots


def test_engine_y_ratio_scales_vertical_look():
    def cam_y(ratio):
        profile, _ = imported_profile()
        profile.settings["aim_mode"] = "always"
        profile.settings["mouse_sensitivity"] = 10.0
        profile.settings["sensitivity_y_ratio"] = ratio
        inj = FakeInjector()
        engine = KeymapEngine(profile, inj, lambda: (1000, 1000))
        engine.on_mouse_move(0, 10)  # mouse down 10 counts
        engine.tick()
        return inj.slots[SLOT_CAMERA][1]

    half = cam_y(0.5)
    full = cam_y(1.0)
    aim = imported_profile()[0].by_type("aim")[0]
    # Both moved down from the aim center; ratio 1.0 moves twice as far
    # below the center as ratio 0.5.
    assert full > half > aim.y > 0


def test_engine_modes_and_lowpc_preset():
    assert performance.launch_accel_for("tcg", "on") == "off"
    assert performance.launch_accel_for("whpx", "on") == "on"
    assert performance.launch_accel_for("whpx", "junk") == "auto"

    cfg = AppConfig()
    cfg.apply_preset("lowpc")
    assert cfg.engine_mode == "tcg"
    assert cfg.resolution == "720p"
    cfg.apply_preset("extreme")
    assert cfg.engine_mode == "whpx"


def test_hvci_parser():
    assert hvci_enabled_from_value(1) is True
    assert hvci_enabled_from_value(0) is False
    assert hvci_enabled_from_value("1") is True
    assert hvci_enabled_from_value(None) is False
    assert hvci_enabled_from_value("junk") is False


def test_custom_image_validation_and_avd(tmp_path):
    img = tmp_path / "extreme-image"
    img.mkdir()
    (img / "system.img").write_bytes(b"x" * 16)
    (img / "vendor.img").write_bytes(b"x" * 16)
    (img / "build.prop").write_text(
        "ro.build.version.sdk=34\nro.extreme.player=1\n", encoding="utf-8")

    ok, problems, resolved = custom_image.validate_custom_image(img)
    assert ok and resolved == img
    assert any("ramdisk" in p for p in problems)  # recommended-but-missing reported

    ok2, _p2, _r2 = custom_image.validate_custom_image(tmp_path / "nowhere")
    assert not ok2

    # nested layout (out/target/product/...) also resolves
    nested = tmp_path / "build-out" / "emulator_x86_64"
    nested.mkdir(parents=True)
    (nested / "system.img").write_bytes(b"x")
    assert custom_image.find_image_dir(tmp_path / "build-out") == nested

    paths = AppPaths(tmp_path / "appdata")
    paths.ensure()
    avd_dir = custom_image.create_custom_avd(
        paths, img, "ExtremeAppPlayer", ram_mb=2048, cores=2)
    config_text = (avd_dir / "config.ini").read_text(encoding="utf-8")
    assert "image.sysdir.1=" in config_text
    assert str(img.resolve()).replace("\\", "/") in config_text
    assert "target=android-34" in config_text
    assert (paths.avd_home / "ExtremeAppPlayer.ini").is_file()

    # device_ready needs emulator/adb binaries too
    assert not custom_image.device_ready(paths, str(img))
    paths.emulator_exe().parent.mkdir(parents=True, exist_ok=True)
    paths.emulator_exe().write_bytes(b"x")
    paths.adb_exe().parent.mkdir(parents=True, exist_ok=True)
    paths.adb_exe().write_bytes(b"x")
    assert custom_image.device_ready(paths, str(img))


def test_import_into_store(tmp_path):
    store = KeymapStore(tmp_path / "keymaps")
    profile, report = bluestacks_import.import_cfg_file(FIXTURE, store)
    assert report["schemes"] == 1
    loaded = store.load_all()
    assert any(p.name == profile.name for p in loaded)


def test_main_window_source_regressions():
    """Guard against sneaky identifier corruption in the big UI file
    (a 'self.cast_boot' typo once shipped - pyflakes cannot catch
    attribute typos, this can)."""
    src = (Path(__file__).resolve().parents[1] / "app/ui/main_window.py") \
        .read_text(encoding="utf-8")
    assert "self.cast_" not in src
    assert "fast_boot=self.config.fast_boot" in src
    assert "performance.launch_accel_for" in src
    assert "ensure_profile_for_package" in src
