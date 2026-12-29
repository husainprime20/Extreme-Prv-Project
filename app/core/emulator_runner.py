"""Spawning / stopping the Android Emulator process."""
from __future__ import annotations

import os
import subprocess
import time

from . import performance
from .adb import AdbClient
from .paths import AppPaths


class EmulatorRunner:
    def __init__(self, paths: AppPaths, serial: str = "emulator-5554"):
        self.paths = paths
        self.serial = serial
        self._proc: subprocess.Popen | None = None

    # -- lifecycle ----------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def build_command(
        self,
        avd_name: str,
        *,
        ram_mb: int,
        cores: int,
        gpu_mode: str,
        accel: str = "auto",
        netfast: bool = True,
        fast_boot: bool = True,
    ) -> list[str]:
        return performance.build_launch_command(
            str(self.paths.emulator_exe()), avd_name,
            ram_mb=ram_mb, cores=cores, gpu_mode=gpu_mode, accel=accel,
            netfast=netfast, fast_boot=fast_boot, port=_port_from_serial(self.serial),
        )

    def start(self, command: list[str], on_log=None) -> subprocess.Popen:
        if self.running:
            return self._proc  # type: ignore[return-value]
        env = dict(os.environ)
        env["ANDROID_SDK_ROOT"] = str(self.paths.sdk_root)
        env["ANDROID_AVD_HOME"] = str(self.paths.avd_home)
        extra = [str(self.paths.emulator_dir), str(self.paths.platform_tools_dir)]
        env["PATH"] = os.pathsep.join(extra + [env.get("PATH", "")])
        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        # Emulator logs can be voluminous; send them to a file instead of a
        # pipe nobody drains (a full pipe would stall the emulator).
        self.paths.logs_dir.mkdir(parents=True, exist_ok=True)
        log_path = self.paths.logs_dir / "emulator.log"
        self._log_handle = open(log_path, "ab", buffering=0)
        self._proc = subprocess.Popen(
            command, cwd=str(self.paths.emulator_dir), env=env,
            stdout=self._log_handle, stderr=subprocess.STDOUT,
            creationflags=creationflags,
        )
        return self._proc

    def stop(self, adb: AdbClient | None = None, timeout_s: int = 25) -> None:
        if adb is not None:
            adb.emu_kill()
        deadline = time.time() + timeout_s
        while self.running and time.time() < deadline:
            time.sleep(0.5)
        if self.running:
            try:
                self._proc.terminate()  # type: ignore[union-attr]
            except Exception:
                pass
            deadline = time.time() + 8
            while self.running and time.time() < deadline:
                time.sleep(0.5)
        if self.running:
            try:
                self._proc.kill()  # type: ignore[union-attr]
            except Exception:
                pass
        self._proc = None
        if self._log_handle is not None:
            try:
                self._log_handle.close()
            except Exception:
                pass
            self._log_handle = None

    def apply_guest_tweaks(self, adb: AdbClient, fps_target: int, on_log=None) -> None:
        for argv in performance.guest_tweak_commands(fps_target):
            try:
                adb.shell(" ".join(argv), timeout=20)
            except Exception as exc:  # best-effort only
                if on_log:
                    on_log(f"Advisory tweak skipped ({' '.join(argv)}): {exc}")


def _port_from_serial(serial: str) -> int:
    # emulator-5554 -> 5554 (console port; adb uses port+1)
    tail = serial.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 5554
