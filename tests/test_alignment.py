from pathlib import Path
import numpy as np
import pytest
from align_audio import build_timemap, coarse_offset, find_inputs, fill_weak_chunks
from app_runtime import tool_path
import app_runtime


@pytest.mark.parametrize("delay", [0, -2.0, 1.5])
def test_timemap_applies_offset_exactly_once(tmp_path, delay):
    chunks = [{"center": t, "shift_smooth": 0} for t in [18, 54]]
    path = tmp_path / "timemap.txt"
    trim, duration, padding = build_timemap(chunks, delay, 72, 72, path)
    points = np.loadtxt(path)
    np.testing.assert_allclose(points[0], [0, 0], atol=1e-8)
    assert trim == max(0, -delay)
    assert padding == max(0, delay)
    assert duration == 72 - abs(delay)
    # Undo normalization: each source moment must land at source + delay.
    np.testing.assert_allclose(points[:, 0] + trim + delay, points[:, 1] + padding)


def test_timemap_drift_direction(tmp_path):
    chunks = [{"center": 20, "shift_smooth": 0}, {"center": 60, "shift_smooth": 0.1}]
    path = tmp_path / "map"
    build_timemap(chunks, 0, 80, 80, path)
    points = np.loadtxt(path)
    assert any(np.allclose(p, [59.9, 60]) for p in points)


def test_coarse_offset_sign():
    x = np.random.default_rng(42).normal(size=1000)
    delayed = np.r_[np.zeros(100), x]
    offset, score = coarse_offset(x, delayed, 100)
    assert offset == -1
    assert score > 0.9


def test_frozen_never_falls_back_to_installed_tools(tmp_path, monkeypatch):
    monkeypatch.setattr(app_runtime.sys, "frozen", True, raising=False)
    monkeypatch.setattr(app_runtime.sys, "_MEIPASS", str(tmp_path), raising=False)
    with pytest.raises(FileNotFoundError):
        tool_path("ffmpeg")


def test_inputs_ignore_previous_output_and_directories(tmp_path):
    (tmp_path / "Camera.MoV").touch()
    (tmp_path / "Voice.WaV").touch()
    (tmp_path / "Camera__synced.mp4").touch()
    (tmp_path / "directory.mp4").mkdir()
    assert find_inputs(tmp_path) == (tmp_path / "Camera.MoV", tmp_path / "Voice.WaV")


def test_unrelated_tracks_fail_instead_of_guessing():
    with pytest.raises(SystemExit):
        fill_weak_chunks([{"score": 0.01}, {"score": 0.02}])
