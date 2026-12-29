"""FPS reporting from ``dumpsys gfxinfo <package> framestats``.

The framestats table lists each frame's timestamps (ns since boot-ish
epoch). The FPS over the buffered window is simply
``(frames - 1) / (last_ts - first_ts)``. No fabricated numbers: when the
game is not rendering geometrically, we report None.
"""
from __future__ import annotations

import re

from .adb import AdbClient

_TS_ROW = re.compile(r"^(\d{10,})\s+\d+\s+\d+")


def parse_framestats_timestamps(text: str) -> list[int]:
    stamps: list[int] = []
    for line in (text or "").splitlines():
        m = _TS_ROW.match(line.strip())
        if m:
            stamps.append(int(m.group(1)))
    return sorted(set(stamps))


def fps_from_timestamps(stamps: list[int]) -> float | None:
    if len(stamps) < 3:
        return None
    span_s = (stamps[-1] - stamps[0]) / 1e9
    if span_s <= 0:
        return None
    return (len(stamps) - 1) / span_s


def frame_stats(stamps: list[int]) -> dict:
    """fps + average frame time + % long frames, or {} if not enough data."""
    if len(stamps) < 3:
        return {}
    diffs_ms = [(b - a) / 1e6 for a, b in zip(stamps, stamps[1:]) if b > a]
    if not diffs_ms:
        return {}
    avg = sum(diffs_ms) / len(diffs_ms)
    fps = fps_from_timestamps(stamps)
    long_frames = sum(1 for d in diffs_ms if d > 25.0)  # >40fps budget blown
    return {
        "fps": round(fps, 1) if fps else 0.0,
        "frame_ms": round(avg, 2),
        "long_frame_pct": round(100.0 * long_frames / len(diffs_ms), 1),
        "frames": len(stamps),
    }


class FpsMonitor:
    def __init__(self, adb: AdbClient):
        self.adb = adb

    def sample(self, package: str) -> dict:
        if not package:
            return {}
        try:
            out = self.adb.run(
                "shell", "dumpsys", "gfxinfo", package, "framestats",
                timeout=25, check=False,
            )
        except Exception:
            return {}
        return frame_stats(parse_framestats_timestamps(out))
