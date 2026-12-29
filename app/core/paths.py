"""Filesystem layout for ExtremeAppPlayer.

Everything the app downloads (Android SDK, system image, JDK, AVD) lives
under one per-user folder so the setup stays small and uninstalling is
simply deleting that folder:

    %LOCALAPPDATA%\\ExtremeAppPlayer\\        (Windows)
    ~/Library/Application Support/...          (macOS, dev only)
    ~/.local/share/ExtremeAppPlayer/          (Linux, dev only)

Override with the EXTREMEAPLAYER_HOME environment variable (portable mode).
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


def is_windows() -> bool:
    return sys.platform.startswith("win")


def default_data_root() -> Path:
    override = os.environ.get("EXTREMEAPLAYER_HOME")
    if override:
        return Path(override).expanduser()
    if is_windows():
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "ExtremeAppPlayer"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ExtremeAppPlayer"
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "ExtremeAppPlayer"


@dataclass(frozen=True)
class AppPaths:
    root: Path

    # -- constructors -----------------------------------------------------
    @classmethod
    def default(cls) -> "AppPaths":
        return cls(default_data_root())

    # -- directories ------------------------------------------------------
    @property
    def sdk_root(self) -> Path:
        return self.root / "sdk"

    @property
    def cmdline_tools_dir(self) -> Path:
        return self.sdk_root / "cmdline-tools" / "latest"

    @property
    def emulator_dir(self) -> Path:
        return self.sdk_root / "emulator"

    @property
    def platform_tools_dir(self) -> Path:
        return self.sdk_root / "platform-tools"

    @property
    def system_images_dir(self) -> Path:
        return self.sdk_root / "system-images"

    @property
    def avd_home(self) -> Path:
        return self.root / "avd"

    @property
    def downloads_dir(self) -> Path:
        return self.root / "downloads"

    @property
    def jdk_dir(self) -> Path:
        return self.root / "runtime" / "jdk"

    @property
    def keymaps_dir(self) -> Path:
        return self.root / "keymaps"

    @property
    def logs_dir(self) -> Path:
        return self.root / "logs"

    # -- files ------------------------------------------------------------
    @property
    def config_file(self) -> Path:
        return self.root / "config.json"

    # -- executables ------------------------------------------------------
    def emulator_exe(self) -> Path:
        name = "emulator.exe" if is_windows() else "emulator"
        return self.emulator_dir / name

    def adb_exe(self) -> Path:
        name = "adb.exe" if is_windows() else "adb"
        return self.platform_tools_dir / name

    def sdkmanager(self) -> Path:
        return self.cmdline_tools_dir / "bin" / ("sdkmanager.bat" if is_windows() else "sdkmanager")

    def avdmanager(self) -> Path:
        return self.cmdline_tools_dir / "bin" / ("avdmanager.bat" if is_windows() else "avdmanager")

    def java_exe(self) -> Path:
        name = "java.exe" if is_windows() else "java"
        return self.jdk_dir / "bin" / name

    # -- helpers ----------------------------------------------------------
    def ensure(self) -> None:
        for d in (
            self.root,
            self.sdk_root,
            self.avd_home,
            self.downloads_dir,
            self.root / "runtime",
            self.keymaps_dir,
            self.logs_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

    def installed_system_image(self) -> str | None:
        """Return the sdkmanager package path of an installed x86_64 image."""
        if not self.system_images_dir.is_dir():
            return None
        for api_dir in sorted(self.system_images_dir.glob("android-*")):
            for tag_dir in sorted(api_dir.iterdir()):
                if tag_dir.is_dir() and (tag_dir / "x86_64").is_dir():
                    return f"system-images;{api_dir.name};{tag_dir.name};x86_64"
        return None

    def android_ready(self) -> bool:
        """True once SDK + emulator + ADB + a system image are on disk."""
        return (
            self.emulator_exe().is_file()
            and self.adb_exe().is_file()
            and self.sdkmanager().is_file()
            and self.installed_system_image() is not None
        )
