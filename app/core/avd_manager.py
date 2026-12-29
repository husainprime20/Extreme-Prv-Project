"""AVD creation and config.ini tuning via avdmanager."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from . import performance
from ._proc import wrap_cmd
from .paths import AppPaths

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _env(paths: AppPaths, java_home: str | None) -> dict[str, str]:
    env = dict(os.environ)
    env["ANDROID_SDK_ROOT"] = str(paths.sdk_root)
    env["ANDROID_AVD_HOME"] = str(paths.avd_home)
    if java_home:
        env["JAVA_HOME"] = java_home
    # Make sure emulator/adb/cmdline-tools resolve inside child processes.
    extra = [
        str(paths.emulator_dir),
        str(paths.platform_tools_dir),
        str(paths.cmdline_tools_dir / "bin"),
    ]
    if java_home:
        extra.append(str(Path(java_home) / "bin"))
    env["PATH"] = os.pathsep.join(extra + [env.get("PATH", "")])
    return env


def avd_dir(paths: AppPaths, avd_name: str) -> Path:
    return paths.avd_home / f"{avd_name}.avd"


def avd_exists(paths: AppPaths, avd_name: str) -> bool:
    return (avd_dir(paths, avd_name) / "config.ini").is_file()


def create_avd(
    paths: AppPaths,
    avd_name: str,
    system_image_package: str,
    java_home: str | None,
    on_log=None,
    timeout: int = 300,
) -> None:
    """Create (or recreate) an AVD. Answers 'no' to the custom-hardware prompt."""
    if not paths.avdmanager().is_file():
        raise RuntimeError(f"avdmanager not found at {paths.avdmanager()}")
    cmd = [
        str(paths.avdmanager()), "create", "avd",
        "--force", "-n", avd_name, "-k", system_image_package, "--abi", "x86_64",
    ]
    proc = subprocess.Popen(
        wrap_cmd(cmd), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, env=_env(paths, java_home), creationflags=_CREATE_NO_WINDOW,
    )
    assert proc.stdin is not None and proc.stdout is not None
    try:
        proc.stdin.write("no\n")
        proc.stdin.flush()
        proc.stdin.close()
    except BrokenPipeError:
        pass
    out_lines: list[str] = []
    for line in proc.stdout:
        out_lines.append(line)
        if on_log:
            on_log(line.rstrip())
    proc.wait(timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(
            "avdmanager failed:\n" + "\n".join(out_lines[-25:]).strip()
            or "avdmanager failed"
        )
    if not avd_exists(paths, avd_name):
        raise RuntimeError("avdmanager finished but no AVD config was created")


def update_avd_config(
    paths: AppPaths,
    avd_name: str,
    *,
    resolution_key: str,
    dpi: int,
    ram_mb: int,
    cores: int,
    gpu_mode: str,
) -> bool:
    """Merge our tuning keys into config.ini, preserving avdmanager's keys
    (notably image.sysdir.1). Returns False if the AVD does not exist yet."""
    cfg_path = avd_dir(paths, avd_name) / "config.ini"
    if not cfg_path.is_file():
        return False
    values = performance.render_avd_config(
        resolution_key=resolution_key, dpi=dpi,
        ram_mb=ram_mb, cores=cores, gpu_mode=gpu_mode,
    )
    existing: dict[str, str] = {}
    order: list[str] = []
    for raw in cfg_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in raw:
            key, value = raw.split("=", 1)
            key = key.strip()
            existing[key] = value.strip()
            order.append(key)
    for key, value in values.items():
        if key not in existing:
            order.append(key)
        existing[key] = value
    lines = [f"{k}={existing[k]}" for k in order]
    cfg_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


def list_avds(paths: AppPaths) -> list[str]:
    exe = paths.emulator_exe()
    if not exe.is_file():
        return []
    try:
        proc = subprocess.run(
            [str(exe), "-list-avds"], capture_output=True, text=True, timeout=60,
            env=_env(paths, None), creationflags=_CREATE_NO_WINDOW,
        )
    except Exception:
        return []
    return [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]


def remove_avd(paths: AppPaths, avd_name: str) -> None:
    folder = avd_dir(paths, avd_name)
    if folder.is_dir():
        import shutil

        shutil.rmtree(folder, ignore_errors=True)
    ini = paths.avd_home / f"{avd_name}.ini"
    if ini.is_file():
        ini.unlink(missing_ok=True)
