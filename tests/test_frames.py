"""The picture of a video against the one of its project (no ffmpeg: its answers are made here)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import frames
import wf_common as wc

CELLS = frames.COLUMNS * frames.ROWS


def test_parse_changes():
    text = ("frame:0    pts:0       pts_time:0\nlavfi.scene_score=0.000000\n"
            "frame:1    pts:512     pts_time:0.0333333\nlavfi.scene_score=0.417000\n")
    assert frames.parse_changes(text) == [(0.0, 0.0), (0.0333333, 0.417)]
    assert frames.parse_changes("garbage") == []


def test_a_video_without_readable_frames_is_not_compared(monkeypatch):
    monkeypatch.setattr(wc, "require_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(wc, "run", lambda *a, **k: SimpleNamespace(stdout=""))
    with pytest.raises(wc.WorkflowError, match="no frame"):
        frames.changes(Path("v.mp4"))


def _film(seconds, **changes):
    """30 frames a second in which nothing moves, except in ``changes``: f100=0.4."""
    return [(i / 30, changes.get(f"f{i}", 0.0)) for i in range(round(seconds * 30))]


def test_pick_has_a_steady_pace():
    still = frames.pick(_film(10))
    assert still == [*range(0, 300, 15), 299]  # every half a second, and the last one
    assert frames.pick([(0.0, 0.0)]) == [0]
    assert len(frames.pick(_film(3600))) == frames.MAX_STEADY + 1


def test_pick_takes_both_sides_of_the_big_changes():
    extra = lambda **changes: sorted(set(frames.pick(_film(10, **changes))) - set(frames.pick(_film(10))))  # noqa: E731
    assert extra(f100=0.4) == [99, 100]  # a picture that was frozen until then is in 99
    assert extra(f100=0.4, f101=0.4) == [99, 100, 101]  # one foreign frame
    assert extra(f100=0.1, f101=0.4, f102=0.1) == [100, 101]  # a fast move counts once
    assert extra(f100=0.01) == []
    assert extra(f299=0.4) == [298]


def test_pick_has_a_limit():
    busy = [(i / 30, 0.5 * (i % 2)) for i in range(600)]
    assert len(frames.pick(busy)) <= 41 + 2 * frames.CHANGES


def _cells(*moments):
    """What ffmpeg writes: the difference of every cell, in light and in two planes of colour."""
    out = bytearray()
    for cells in moments:
        moment = bytearray(3 * CELLS)
        for (plane, column, row), value in cells.items():
            moment[plane * CELLS + row * frames.COLUMNS + column] = value
        out += moment
    return bytes(out)


def test_parse_gaps_finds_the_worst_cell_of_each_moment():
    raw = _cells({(0, 3, 10): 51, (0, 4, 10): 20}, {(2, 26, 47): 255}, {})
    assert frames.parse_gaps(raw, [0.0, 0.5, 1.0]) == [
        frames.Gap(0.0, 20.0, 120, 400), frames.Gap(0.5, 100.0, 1040, 1880), frames.Gap(1.0, 0.0, 0, 0)]


@pytest.mark.parametrize("raw, seconds", [(b"", []), (b"", [0.0]), (_cells({}), [0.0, 0.5]), (_cells({}, {}), [0.0])])
def test_a_comparison_that_lost_a_moment_is_never_a_pass(raw, seconds):
    with pytest.raises(wc.WorkflowError, match=f"of {len(seconds)}"):
        frames.parse_gaps(raw, seconds)
