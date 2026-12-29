import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import gaming_profile, home_launcher
from app.core._proc import wrap_cmd
from app.core.config import AppConfig
from app.core.keymap import KeymapStore
from app.ui.theme import stylesheet_for
from app.ui.win32_window import choose_largest, fit_rect, is_emulator_process_name


def test_stock_hide_never_includes_essentials():
    assert set(gaming_profile.STOCK_APPS_TO_HIDE).isdisjoint(
        gaming_profile.ESSENTIAL_PACKAGES
    )
    assert "com.android.vending" not in gaming_profile.STOCK_APPS_TO_HIDE  # Play Store


def test_hide_and_restore_commands():
    hide = gaming_profile.hide_stock_commands(True)
    show = gaming_profile.hide_stock_commands(False)
    assert len(hide) == len(show) == len(gaming_profile.STOCK_APPS_TO_HIDE)
    assert all(c.startswith("pm disable-user --user 0 ") for c in hide)
    assert all(c.startswith("pm enable --user 0 ") for c in show)


def test_gaming_shell_commands():
    cmds = gaming_profile.gaming_shell_commands()
    joined = "\n".join(cmds)
    assert "immersive_mode_confirmations 1" in joined
    assert "stay_on_while_plugged_in 3" in joined
    assert "device_name ExtremeAppPlayer" in joined


def test_config_gaming_defaults_and_roundtrip(tmp_path):
    cfg = AppConfig()
    assert cfg.extreme_home_enabled is True
    assert cfg.hide_stock_apps is True
    assert cfg.boot_into_last_game is True
    assert cfg.window_fit == "fit"

    cfg.extreme_home_enabled = False
    cfg.accent_color = "#3ec6ff"
    cfg.window_fit = "90"
    path = tmp_path / "config.json"
    cfg.save(path)
    loaded = AppConfig.load(path)
    assert loaded.extreme_home_enabled is False
    assert loaded.accent_color == "#3ec6ff"
    assert loaded.window_fit == "90"


def test_stylesheet_accent_replacement():
    css = stylesheet_for("#3ec6ff")
    assert "#3ec6ff" in css
    assert "#ff6a00" not in css
    assert "#ff9100" not in css
    # Bad input falls back instead of breaking the theme.
    assert "#ff9100" in stylesheet_for("not-a-color")


def test_wrap_cmd_bat_on_windows_only():
    wrapped = wrap_cmd([r"C:\sdk\sdkmanager.bat", "--licenses"], _is_windows=True)
    assert wrapped[:2] == ["cmd", "/c"]
    assert wrapped[2].endswith("sdkmanager.bat")
    plain = wrap_cmd([r"C:\sdk\adb.exe", "devices"], _is_windows=True)
    assert plain == [r"C:\sdk\adb.exe", "devices"]
    linux = wrap_cmd(["sdkmanager.bat"], _is_windows=False)
    assert linux == ["sdkmanager.bat"]


def test_window_helpers():
    assert is_emulator_process_name("qemu-system-x86_64.exe")
    assert is_emulator_process_name(r"C:\sdk\emulator\emulator.exe")
    assert not is_emulator_process_name("chrome.exe")
    assert not is_emulator_process_name(None)

    assert choose_largest([(1, 100), (2, 500), (3, 300)]) == 2
    assert choose_largest([]) is None

    assert fit_rect(1920, 1080, "default") is None
    x, y, w, h = fit_rect(1920, 1080, "fit")
    assert w < 1920 and h < 1080 and x > 0 and y > 0
    # percent mode keeps the current aspect ratio
    _x, _y, w2, h2 = fit_rect(1920, 1080, "90", current=(800, 600))
    assert abs(w2 / h2 - 800 / 600) < 0.02


def test_home_launcher_tool_discovery(tmp_path):
    sdk = tmp_path / "sdk"
    bt_old = sdk / "build-tools" / "34.0.0"
    bt_new = sdk / "build-tools" / "35.0.0"
    for bt in (bt_old, bt_new):
        bt.mkdir(parents=True)
        (bt / "aapt2.exe").write_bytes(b"x")
    plat34 = sdk / "platforms" / "android-34"
    plat35 = sdk / "platforms" / "android-35"
    for plat in (plat34, plat35):
        plat.mkdir(parents=True)
        (plat / "android.jar").write_bytes(b"x")

    assert home_launcher.latest_build_tools(sdk) == bt_new
    assert home_launcher.android_jar(sdk) == plat35 / "android.jar"
    assert home_launcher.latest_build_tools(tmp_path / "empty") is None


def test_home_sources_resolve_and_look_right():
    source = home_launcher.resolve_source_dir()
    assert source is not None
    manifest = (source / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert home_launcher.HOME_PACKAGE in manifest
    assert "android.intent.category.HOME" in manifest
    java = source / "src/com/extremeappplayer/home/MainActivity.java"
    assert java.is_file()
    code = java.read_text(encoding="utf-8")
    assert "CATEGORY_LAUNCHER" in code
    assert "getLaunchIntentForPackage" in code


def test_ensure_profile_for_package_creates_once(tmp_path):
    store = KeymapStore(tmp_path / "keymaps")
    store.seed_presets()

    profile = store.ensure_profile_for_package("com.example.game")
    assert profile.package == "com.example.game"
    assert profile.controls, "auto-created profile must have controls"
    assert (tmp_path / "keymaps").glob("*.json")

    again = store.ensure_profile_for_package("com.example.game")
    assert again.name == profile.name

    # Known preset games keep their dedicated preset instead of a clone.
    ff = store.ensure_profile_for_package("com.dts.freefiremax")
    assert ff.package == "com.dts.freefiremax"
    assert ff.name == "Free Fire / MAX"
