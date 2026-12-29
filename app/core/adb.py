"""ADB client + persistent shell used for input injection.

The keymapping engine writes ``sendevent`` lines into one long-lived
``adb shell`` process instead of spawning ``adb shell input ...`` per
event - spawning a process per keystroke would add tens of milliseconds
per event, which is exactly the latency we are trying to avoid.
"""
from __future__ import annotations

import re
import subprocess
import threading
from pathlib import Path


class AdbError(RuntimeError):
    pass


def _creationflags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


class AdbClient:
    def __init__(self, adb_exe: str | Path, serial: str = "emulator-5554"):
        self.adb = str(adb_exe)
        self.serial = serial

    # -- low level --------------------------------------------------------
    def run(self, *args: str, timeout: int = 60, check: bool = True) -> str:
        cmd = [self.adb, "-s", self.serial, *args]
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout,
                creationflags=_creationflags(),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AdbError(str(exc)) from exc
        out = (proc.stdout or "") + (proc.stderr or "")
        if check and proc.returncode != 0:
            raise AdbError(out.strip() or f"adb exited {proc.returncode}")
        return proc.stdout or ""

    def run_global(self, *args: str, timeout: int = 60) -> str:
        proc = subprocess.run(
            [self.adb, *args], capture_output=True, text=True, timeout=timeout,
            creationflags=_creationflags(),
        )
        if proc.returncode != 0:
            raise AdbError(((proc.stdout or "") + (proc.stderr or "")).strip())
        return proc.stdout or ""

    # -- device state -------------------------------------------------------
    def is_device_online(self) -> bool:
        try:
            out = self.run_global("devices", timeout=15)
        except Exception:
            return False
        return self.serial + "\tdevice" in out.replace("\r", "")

    def boot_completed(self) -> bool:
        try:
            out = self.run("shell", "getprop", "sys.boot_completed", timeout=20, check=False)
        except AdbError:
            return False
        return out.strip().splitlines()[-1].strip() == "1" if out.strip() else False

    def wait_boot_completed(self, timeout_s: int = 300, on_progress=None) -> bool:
        import time

        deadline = time.time() + timeout_s
        seen_device = False
        while time.time() < deadline:
            if not seen_device:
                try:
                    self.run_global("wait-for-device", timeout=30)
                    seen_device = True
                except Exception:
                    pass
            if seen_device and self.boot_completed():
                return True
            if on_progress:
                on_progress("Booting Android...")
            time.sleep(2)
        return self.boot_completed()

    def get_property(self, name: str) -> str:
        try:
            return self.run("shell", "getprop", name, timeout=15, check=False).strip()
        except AdbError:
            return ""

    # -- display --------------------------------------------------------------
    def wm_size(self) -> tuple[int, int]:
        """Current display size in device pixels (override aware)."""
        try:
            out = self.run("shell", "wm", "size", timeout=20, check=False)
        except AdbError:
            return (1080, 1920)
        override = re.search(r"Override size:\s*(\d+)x(\d+)", out)
        m = override or re.search(r"Physical size:\s*(\d+)x(\d+)", out)
        if m:
            return int(m.group(1)), int(m.group(2))
        return (1080, 1920)

    # -- packages -------------------------------------------------------------
    def install_apk(self, apk_path: str | Path, timeout: int = 600) -> str:
        out = self.run("install", "-r", str(apk_path), timeout=timeout, check=False)
        if "Success" not in out:
            raise AdbError(out.strip() or "adb install failed")
        return out.strip()

    def list_packages(self) -> list[str]:
        out = self.run("shell", "pm", "list", "packages", timeout=60, check=False)
        pkgs = []
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("package:"):
                pkgs.append(line[len("package:"):].strip())
        return sorted(set(pkgs))

    def launch_package(self, package: str) -> None:
        self.run(
            "shell", "monkey", "-p", package, "-c",
            "android.intent.category.LAUNCHER", "1",
            timeout=30, check=False,
        )

    def uninstall_package(self, package: str) -> None:
        self.run("uninstall", package, timeout=120, check=False)

    def shell(self, command: str, timeout: int = 30) -> str:
        return self.run("shell", command, timeout=timeout, check=False)

    def screencap_png(self) -> bytes:
        proc = subprocess.run(
            [self.adb, "-s", self.serial, "exec-out", "screencap", "-p"],
            capture_output=True, timeout=60, creationflags=_creationflags(),
        )
        return proc.stdout or b""

    def emu_kill(self) -> None:
        try:
            self.run("emu", "kill", timeout=20, check=False)
        except AdbError:
            pass


class PersistentShell:
    """One long-lived ``adb shell``; write command lines, no replies read.

    Used for high-frequency ``sendevent`` injection. Input commands produce
    no meaningful stdout, so stdout/stderr go to DEVNULL (avoids pipe-fill
    deadlock).
    """

    def __init__(self, adb_exe: str | Path, serial: str = "emulator-5554"):
        self.adb = str(adb_exe)
        self.serial = serial
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        self.close()
        self._proc = subprocess.Popen(
            [self.adb, "-s", self.serial, "shell"],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, text=True, bufsize=1,
            creationflags=_creationflags(),
        )

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def write_lines(self, lines: list[str]) -> None:
        if not lines:
            return
        with self._lock:
            if not self.running:
                self.start()
            assert self._proc is not None and self._proc.stdin is not None
            try:
                self._proc.stdin.write("\n".join(lines) + "\n")
                self._proc.stdin.flush()
            except (BrokenPipeError, OSError):
                # Shell died (device rebooted?) - restart once next write.
                self._proc = None
                raise

    def write_line(self, line: str) -> None:
        self.write_lines([line])

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
