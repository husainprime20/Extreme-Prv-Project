"""Persistent user settings (JSON in the app-data folder)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .performance import (
    PRESET_NAMES,
    Resolution,
    get_preset,
    recommend_cores,
    recommend_ram_mb,
    resolution_by_name,
)


@dataclass
class AppConfig:
    # Performance
    preset: str = "balanced"               # low | balanced | performance | extreme
    resolution: str = "1080p"              # key into RESOLUTIONS
    dpi: int = 440
    ram_mb: int = 0                        # 0 = auto
    cores: int = 0                         # 0 = auto
    gpu_mode: str = "host"                 # host | angle_indirect | auto | swiftshader_indirect
    fps_target: int = 90                   # guest display refresh target
    accel: str = "auto"                    # auto | on
    engine_mode: str = "whpx"              # whpx (Hyper-V accel) | tcg (no hypervisor)
    custom_image_dir: str = ""             # optional: our own AOSP image folder
    netfast: bool = True                   # -netfast (no simulated latency/slowdown)
    fast_boot: bool = True                 # snapshot boot when available
    # Keymapping
    keymapping_enabled: bool = True
    aim_mode: str = "shoot"                # shoot | drag | always
    mouse_sensitivity: float = 6.0
    toggle_key: str = "F9"                 # suspend/resume keymapping
    gamepad_enabled: bool = True           # XInput controller support
    show_fps_overlay: bool = False         # in-game FPS corner overlay
    # Misc
    first_run_done: bool = False
    last_package: str = ""
    # Gaming-shell customization (see app/core/gaming_profile.py)
    extreme_home_enabled: bool = True     # Extreme Game Center home screen in Android
    hide_stock_apps: bool = True          # hide Gmail/Maps/YouTube etc in the guest
    boot_into_last_game: bool = True      # launch last played game right after boot
    auto_focus_game: bool = True          # bring the game window to front on play
    minimize_on_play: bool = False        # minimize launcher to tray while playing
    window_fit: str = "fit"               # fit | default | 60..100 (percent)
    accent_color: str = "#ff9100"         # UI accent (Customize page)

    # -- derived ----------------------------------------------------------
    def resolution_spec(self) -> Resolution:
        return resolution_by_name(self.resolution)

    def preset_spec(self):
        return get_preset(self.preset)

    def effective_ram_mb(self, total_ram_mb: int) -> int:
        return self.ram_mb if self.ram_mb > 0 else recommend_ram_mb(total_ram_mb)

    def effective_cores(self, logical_cores: int) -> int:
        return self.cores if self.cores > 0 else recommend_cores(logical_cores)

    def apply_preset(self, name: str) -> None:
        if name not in PRESET_NAMES:
            raise ValueError(f"unknown preset: {name}")
        p = get_preset(name)
        self.preset = name
        self.resolution = p.resolution
        self.dpi = p.dpi
        self.gpu_mode = p.gpu_mode
        self.fps_target = p.fps_target
        self.accel = p.accel
        self.netfast = p.netfast
        self.engine_mode = "tcg" if name == "lowpc" else "whpx"

    # -- persistence --------------------------------------------------------
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "AppConfig":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        clean = {k: v for k, v in (data or {}).items() if k in known}
        cfg = cls(**clean)
        if cfg.preset not in PRESET_NAMES:
            cfg.preset = "balanced"
        return cfg

    @classmethod
    def load(cls, path: Path) -> "AppConfig":
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return cls.from_dict(json.load(fh))
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)
        tmp.replace(path)
