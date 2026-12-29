"""Performance presets, launch-command building and AVD tuning.

Design notes (why these choices):

* Engine: Google's official Android Emulator. On Windows it uses the
  Hyper-V hypervisor via WHPX (``-accel``) and renders with the host GPU
  through gfxstream (``-gpu host``). That is the fastest *supported* path
  on Windows 10/11. Running SwagPlayer's Linux/redroid stack through WSL2
  instead would add a VM-inside-a-VM plus a video-streaming encode hop,
  which measurably *adds* latency and caps frames lower - see README.
* Only emulator flags that exist in the official ``emulator -help`` output
  are emitted, so a launch never fails on an unknown option:
  ``-avd``, ``-accel``, ``-gpu``, ``-memory``, ``-cores``, ``-netfast``,
  ``-no-boot-anim``, ``-port`` and snapshot flags.
* Resolution/DPI are written to the AVD ``config.ini`` (``hw.lcd.*``),
  which is the supported place for them, instead of a CLI flag.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Resolution:
    key: str
    label: str
    width: int
    height: int
    dpi: int


RESOLUTIONS: dict[str, Resolution] = {
    "720p": Resolution("720p", "720 x 1280  (fastest)", 720, 1280, 320),
    "900p": Resolution("900p", "900 x 1600", 900, 1600, 380),
    "1080p": Resolution("1080p", "1080 x 1920  (sharp)", 1080, 1920, 440),
    "1440p": Resolution("1440p", "1440 x 2560  (sharpest, heaviest)", 1440, 2560, 560),
}

GPU_MODES: dict[str, str] = {
    "host": "Host GPU (fastest, recommended)",
    "angle_indirect": "ANGLE / DirectX (fallback for odd drivers)",
    "auto": "Auto",
    "swiftshader_indirect": "Software rendering (slowest, always works)",
}

FPS_OPTIONS = (60, 90, 120, 144, 240)

ENGINE_MODES: dict[str, str] = {
    "whpx": "WHPX / Hyper-V hardware acceleration (fastest)",
    "tcg": "No hypervisor - software CPU (TCG, slowest, low PCs)",
}


def launch_accel_for(engine_mode: str, accel_pref: str) -> str:
    # TCG never touches a hypervisor; WHPX follows the user's preference.
    if engine_mode == "tcg":
        return "off"
    return accel_pref if accel_pref in ("auto", "on", "off") else "auto"


def resolution_by_name(key: str) -> Resolution:
    return RESOLUTIONS.get(key, RESOLUTIONS["1080p"])


# --------------------------------------------------------------------------
# Auto sizing helpers
# --------------------------------------------------------------------------
def recommend_ram_mb(total_ram_mb: int) -> int:
    """Give the guest roughly half the host RAM, clamped to [2 GB, 8 GB]."""
    if total_ram_mb <= 0:
        return 4096
    half = total_ram_mb // 2
    rounded = max(1024, (half // 1024) * 1024)
    return max(2048, min(8192, rounded))


def recommend_cores(logical_cores: int) -> int:
    """Give the guest half the logical cores, clamped to [2, 8]."""
    if logical_cores <= 0:
        return 4
    return max(2, min(8, logical_cores // 2))


# --------------------------------------------------------------------------
# Presets
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class PerformancePreset:
    name: str
    label: str
    description: str
    resolution: str
    dpi: int
    gpu_mode: str
    fps_target: int
    accel: str = "auto"
    netfast: bool = True


PRESETS: dict[str, PerformancePreset] = {
    "low": PerformancePreset(
        name="low",
        label="Low (weak PCs)",
        description="720p, software-friendly settings. For 4-8 GB RAM machines.",
        resolution="720p", dpi=320, gpu_mode="angle_indirect", fps_target=60,
    ),
    "lowpc": PerformancePreset(
        name="lowpc",
        label="Low PC - NO hypervisor (software)",
        description="Runs Android with NO Hyper-V/virtualization at all "
                    "(pure software CPU). Works on PCs where Hyper-V/VBS kills "
                    "other emulators, but expect roughly 15-40 FPS in light games. "
                    "For shooters on weak PCs, WHPX with Memory Integrity OFF is faster.",
        resolution="720p", dpi=320, gpu_mode="angle_indirect", fps_target=60, accel="off",
    ),
    "balanced": PerformancePreset(
        name="balanced",
        label="Balanced (recommended)",
        description="1080p on the host GPU at a 90 Hz guest refresh target.",
        resolution="1080p", dpi=440, gpu_mode="host", fps_target=90,
    ),
    "performance": PerformancePreset(
        name="performance",
        label="Performance",
        description="1080p host GPU, forced hardware acceleration, 120 Hz target.",
        resolution="1080p", dpi=440, gpu_mode="host", fps_target=120, accel="on",
    ),
    "extreme": PerformancePreset(
        name="extreme",
        label="Extreme (max FPS)",
        description="720p for the highest frame rate, forced acceleration, 240 Hz target. "
                    "The guest display itself becomes the bottleneck above the panel refresh.",
        resolution="720p", dpi=320, gpu_mode="host", fps_target=240, accel="on",
    ),
}

PRESET_NAMES = tuple(PRESETS.keys())


def get_preset(name: str) -> PerformancePreset:
    return PRESETS.get(name, PRESETS["balanced"])


# --------------------------------------------------------------------------
# Emulator launch command
# --------------------------------------------------------------------------
def build_launch_command(
    emulator_exe: str,
    avd_name: str,
    *,
    ram_mb: int,
    cores: int,
    gpu_mode: str,
    accel: str = "auto",
    netfast: bool = True,
    fast_boot: bool = True,
    port: int = 5554,
    quick_boot: bool = True,
) -> list[str]:
    """Build the ``emulator`` argv. Only documented flags are used."""
    cmd = [emulator_exe, "-avd", avd_name]
    if accel in ("auto", "on", "off"):
        cmd += ["-accel", accel]
    if gpu_mode:
        cmd += ["-gpu", gpu_mode]
    if ram_mb > 0:
        cmd += ["-memory", str(int(ram_mb))]
    if cores > 0:
        cmd += ["-cores", str(int(cores))]
    if netfast:
        cmd += ["-netfast"]  # = -netspeed full -netdelay none
    cmd += ["-no-boot-anim"]
    if port:
        cmd += ["-port", str(int(port))]
    if not fast_boot:
        cmd += ["-no-snapshot-load"]
    elif not quick_boot:
        cmd += ["-no-snapshot-save"]
    return cmd


# --------------------------------------------------------------------------
# AVD config.ini tuning (merged into the file avdmanager generated)
# --------------------------------------------------------------------------
def render_avd_config(
    *,
    resolution_key: str,
    dpi: int,
    ram_mb: int,
    cores: int,
    gpu_mode: str,
) -> dict[str, str]:
    res = resolution_by_name(resolution_key)
    return {
        "hw.lcd.width": str(res.width),
        "hw.lcd.height": str(res.height),
        "hw.lcd.density": str(int(dpi) if dpi else res.dpi),
        "hw.ramSize": str(int(ram_mb)),
        "hw.cpu.ncore": str(int(cores)),
        "hw.gpu.enabled": "yes",
        "hw.gpu.mode": gpu_mode or "host",
        "hw.keyboard": "yes",
        "hw.ramdisk": "yes",
        "disk.dataPartition.size": "12G",
        "PlayStore.enabled": "true",
        "tag.id": "google_apis_playstore",
        "tag.display": "Google Play (ExtremeAppPlayer)",
    }


# --------------------------------------------------------------------------
# Guest-side tweaks applied over ADB after boot (all best-effort)
# --------------------------------------------------------------------------
def guest_tweak_commands(fps_target: int) -> list[list[str]]:
    """adb-shell argv lists (without the leading ``shell``)."""
    cmds: list[list[str]] = [
        # Kill window animations - pure latency, no gameplay value.
        ["settings", "put", "global", "window_animation_scale", "0.0"],
        ["settings", "put", "global", "transition_animation_scale", "0.0"],
        ["settings", "put", "global", "animator_duration_scale", "0.0"],
        # Don't keep every finished activity around in the background.
        ["settings", "put", "global", "always_finish_activities", "0"],
    ]
    if fps_target and fps_target > 0:
        # Preferred display refresh used by the Android 11+ display picker.
        # Harmless on images that ignore it.
        cmds.append(["settings", "put", "global", "peak_refresh_rate", str(int(fps_target))])
        cmds.append(["settings", "put", "system", "user_refresh_rate", str(int(fps_target))])
    return cmds
