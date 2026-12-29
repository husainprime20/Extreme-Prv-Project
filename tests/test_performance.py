import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import performance as perf


def test_recommend_ram_clamps():
    assert perf.recommend_ram_mb(0) == 4096
    assert perf.recommend_ram_mb(4096) == 2048     # tiny PC floor
    assert perf.recommend_ram_mb(8192) == 4096
    assert perf.recommend_ram_mb(16384) == 8192
    assert perf.recommend_ram_mb(65536) == 8192    # cap


def test_recommend_cores_clamps():
    assert perf.recommend_cores(0) == 4
    assert perf.recommend_cores(4) == 2
    assert perf.recommend_cores(16) == 8
    assert perf.recommend_cores(64) == 8


def test_launch_command_uses_only_documented_flags():
    cmd = perf.build_launch_command(
        "emulator.exe", "ExtremeAppPlayer",
        ram_mb=4096, cores=4, gpu_mode="host", accel="on",
        netfast=True, fast_boot=True,
    )
    assert cmd[0] == "emulator.exe"
    assert cmd[1:3] == ["-avd", "ExtremeAppPlayer"]
    assert "-accel" in cmd and "on" in cmd
    assert "-gpu" in cmd and "host" in cmd
    assert "-memory" in cmd and "4096" in cmd
    assert "-cores" in cmd and "4" in cmd
    assert "-netfast" in cmd
    assert "-no-boot-anim" in cmd
    assert "-port" in cmd and "5554" in cmd


def test_launch_command_slow_boot_flag():
    cmd = perf.build_launch_command(
        "emulator", "X", ram_mb=2048, cores=2, gpu_mode="auto",
        fast_boot=False,
    )
    assert "-no-snapshot-load" in cmd


def test_avd_config_rendering():
    cfg = perf.render_avd_config(
        resolution_key="720p", dpi=320, ram_mb=2048, cores=2, gpu_mode="host"
    )
    assert cfg["hw.lcd.width"] == "720"
    assert cfg["hw.lcd.height"] == "1280"
    assert cfg["hw.lcd.density"] == "320"
    assert cfg["hw.ramSize"] == "2048"
    assert cfg["hw.cpu.ncore"] == "2"
    assert cfg["hw.gpu.mode"] == "host"
    assert cfg["PlayStore.enabled"] == "true"
    assert cfg["disk.dataPartition.size"] == "12G"


def test_guest_tweaks_disable_animations_and_set_refresh():
    cmds = perf.guest_tweak_commands(120)
    flat = [" ".join(c) for c in cmds]
    assert any("window_animation_scale 0.0" in c for c in flat)
    assert any("peak_refresh_rate 120" in c for c in flat)


def test_presets_are_consistent():
    for name, preset in perf.PRESETS.items():
        assert preset.name == name
        assert preset.resolution in perf.RESOLUTIONS
        assert preset.gpu_mode in perf.GPU_MODES
        assert preset.fps_target in perf.FPS_OPTIONS
