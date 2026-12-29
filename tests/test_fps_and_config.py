import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import AppConfig
from app.core.fps_monitor import fps_from_timestamps, frame_stats, parse_framestats_timestamps

NS = 1_000_000


def _framestats_text(timestamps):
    lines = ["Stats since: 123456789ns", "---PROFILEDATA---"]
    for ts in timestamps:
        lines.append(f"{ts} 0 0 0 0 0 0 0 0 0 0 0 0 0 0")
    return "\n".join(lines)


def test_parse_framestats():
    stamps = [i * 16 * NS + 10**12 for i in range(61)]  # 60 fps grid
    parsed = parse_framestats_timestamps(_framestats_text(stamps))
    assert parsed == stamps


def test_fps_calculation():
    stamps = [i * 16 * NS for i in range(61)]
    fps = fps_from_timestamps(stamps)
    assert fps is not None and abs(fps - 62.5) < 0.2  # 60 intervals in 0.96 s


def test_frame_stats_long_frames():
    stamps = [i * 10 * NS for i in range(50)]
    stamps += [stamps[-1] + 100 * NS]  # one huge hitch
    stats = frame_stats(stamps)
    assert stats["frames"] == 51
    assert stats["long_frame_pct"] > 0


def test_fps_none_when_no_data():
    assert fps_from_timestamps([]) is None
    assert frame_stats([1, 2]) == {}


def test_config_roundtrip(tmp_path):
    cfg = AppConfig(preset="extreme", resolution="720p", dpi=320,
                    ram_mb=4096, cores=4, gpu_mode="host", fps_target=240)
    path = tmp_path / "config.json"
    cfg.save(path)
    loaded = AppConfig.load(path)
    assert loaded.preset == "extreme"
    assert loaded.resolution == "720p"
    assert loaded.fps_target == 240


def test_config_missing_file_gives_defaults(tmp_path):
    cfg = AppConfig.load(tmp_path / "nope.json")
    assert cfg.preset == "balanced"
    assert cfg.gpu_mode == "host"


def test_config_apply_preset():
    cfg = AppConfig()
    cfg.apply_preset("extreme")
    assert cfg.resolution == "720p"
    assert cfg.fps_target == 240
    assert cfg.accel == "on"
