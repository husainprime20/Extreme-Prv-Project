"""Use OUR OWN compiled Android system image instead of Google's stock one.

Pipeline (see android-custom/README.md): build AOSP ``sdk_phone64_x86_64``
on a big Linux machine -> copy the output folder (system.img, vendor.img,
ramdisk.img, userdata.img, build.prop...) -> point ExtremeAppPlayer at
that folder here. We then create a dedicated AVD whose ``image.sysdir.1``
is that folder, so the emulator boots *our* image: debloated, Extreme
props, Extreme Game Center baked in (if you built it that way).

Validation is honest: ``system.img`` is required; vendor/ramdisk/kernel/
userdata are strongly recommended (the emulator will complain clearly
on launch if a required piece is missing for the image type).
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

REQUIRED_FILES = ("system.img",)
RECOMMENDED_FILES = ("vendor.img", "ramdisk.img", "userdata.img", "build.prop")

# Subfolders a typical AOSP build drops images into.
_CANDIDATE_SUBDIRS = ("emulator_x86_64", "sdk_phone64_x86_64", "aosp_x86_64", "generic_x86_64")


def find_image_dir(path: str | Path) -> Path | None:
    """Resolve a user-picked path to the folder that contains system.img."""
    root = Path(path).expanduser()
    if root.is_file():
        root = root.parent
    if not root.is_dir():
        return None
    if (root / "system.img").is_file():
        return root
    for name in _CANDIDATE_SUBDIRS:
        cand = root / name
        if (cand / "system.img").is_file():
            return cand
    for cand in sorted(root.glob("*x86_64*")):
        if cand.is_dir() and (cand / "system.img").is_file():
            return cand
    return None


def validate_custom_image(path: str | Path) -> tuple[bool, list[str], Path | None]:
    """(ok, problems, resolved_dir). ok=True when system.img exists."""
    resolved = find_image_dir(path)
    if resolved is None:
        return False, [
            f"No system.img found in '{path}'. Pick the AOSP output folder "
            "(the one containing system.img, vendor.img, ramdisk.img...)."
        ], None
    problems = []
    for name in RECOMMENDED_FILES:
        if not (resolved / name).is_file():
            problems.append(f"missing recommended file: {name}")
    return True, problems, resolved


def parse_build_prop_sdk(text: str) -> int | None:
    """ro.build.version.sdk from a build.prop text (pure, tested)."""
    m = re.search(r"^ro\.build\.version\.sdk\s*=\s*(\d+)", text or "", re.MULTILINE)
    return int(m.group(1)) if m else None


def image_api_level(image_dir: Path) -> int:
    prop = image_dir / "build.prop"
    if prop.is_file():
        try:
            sdk = parse_build_prop_sdk(prop.read_text(encoding="utf-8", errors="ignore"))
            if sdk:
                return sdk
        except OSError:
            pass
    return 35


def create_custom_avd(
    paths,
    image_dir: Path,
    avd_name: str = "ExtremeAppPlayer",
    *,
    resolution_key: str = "1080p",
    dpi: int = 440,
    ram_mb: int = 4096,
    cores: int = 4,
    gpu_mode: str = "host",
) -> Path:
    """Write <avd>.ini + <avd>.avd/config.ini pointing at our image.

    Mirrors the layout avdmanager/sdkmanager produce, with
    ``image.sysdir.1`` set to the absolute custom image folder.
    Returns the .avd directory.
    """
    from . import performance

    avd_home = paths.avd_home
    avd_home.mkdir(parents=True, exist_ok=True)
    avd_dir = avd_home / f"{avd_name}.avd"
    avd_dir.mkdir(parents=True, exist_ok=True)
    api = image_api_level(image_dir)
    sysdir = str(image_dir.resolve()).replace("\\", "/").rstrip("/") + "/"

    values = performance.render_avd_config(
        resolution_key=resolution_key, dpi=dpi,
        ram_mb=ram_mb, cores=cores, gpu_mode=gpu_mode,
    )
    values.update({
        "AvdId": avd_name,
        "avd.ini.displayname": "ExtremeAppPlayer (custom image)",
        "image.sysdir.1": sysdir,
        "abi.type": "x86_64",
        "target": f"android-{api}",
        "tag.id": "extreme_custom",
        "tag.display": "Extreme custom Android",
        "PlayStore.enabled": "false",
        "hw.sensor.accelerometer": "yes",
        "hw.sensors.gyroscope": "yes",
    })
    (avd_dir / "config.ini").write_text(
        "".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    (avd_home / f"{avd_name}.ini").write_text(
        "avd.ini.encoding=UTF-8\n"
        f"path={avd_dir}\n"
        f"path.rel=avd/{avd_name}.avd\n"
        f"target=android-{api}\n",
        encoding="utf-8")
    return avd_dir


def device_ready(paths, custom_image_dir: str) -> bool:
    """Android can boot: stock image installed, OR our custom image +
    emulator/adb binaries present."""
    if paths.android_ready():
        return True
    if not custom_image_dir:
        return False
    ok, _problems, _resolved = validate_custom_image(custom_image_dir)
    return bool(ok and paths.emulator_exe().is_file() and paths.adb_exe().is_file())


def copy_image_dir(src: Path, dest_root: Path) -> Path:
    """Copy a validated image folder into app data (stable location)."""
    dest_root.mkdir(parents=True, exist_ok=True)
    dest = dest_root / "custom-image"
    if dest.resolve() == src.resolve():
        return dest
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(src, dest)
    return dest
