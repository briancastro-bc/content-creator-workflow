"""Energy of a sound over time and comparison of two mixes (no ffmpeg needed)."""

from __future__ import annotations

from array import array
from pathlib import Path

import pytest

import levels

PLAN = [[-20.0] * 40, [-15.0] * 40, [-30.0] * 40]  # 2 s: three bands, 50 ms a frame


def _changed(band: int, frames: range, value: float) -> list[list[float]]:
    other = [list(b) for b in PLAN]
    for i in frames:
        other[band][i] = value
    return other


def test_energy_of_each_piece():
    half = round(levels.RATE * 0.02) * levels.CHANNELS
    data = array("f", [0.5] * half + [0.0] * half + [1.0] * 10)
    assert levels.energy(data, 0.02) == [0.25, 0.0, 1.0]  # the last piece is shorter
    assert levels.energy(array("f"), 0.02) == []


def test_subtract_keeps_what_the_other_mix_does_not_have():
    assert list(levels.subtract(array("f", [0.5, 0.25, 1.0]), array("f", [0.25, 0.25]))) == [0.25, 0.0]


def test_db():
    assert levels.db(1.0) == 0 and levels.db(0.1) == pytest.approx(-10)
    assert levels.db(0.0) == -120


def test_the_same_sound_has_no_differences():
    assert levels.differences(PLAN, PLAN) == []
    assert levels.differences([[], [], []], [[], [], []]) == []


def test_a_change_of_volume_for_the_whole_film_is_not_a_difference():
    assert levels.differences(PLAN, [[v + 9 for v in band] for band in PLAN]) == []


def test_the_silence_does_not_say_how_much_louder_a_file_is():
    plan, louder = [-20.0] * 10 + [-120.0] * 30, [-11.0] * 10 + [-120.0] * 30
    assert levels.differences([plan] * 3, [louder] * 3) == []


def test_a_silent_file_is_not_the_same_sound_at_another_volume():
    even = [[-20.0] * 40] * 3
    assert levels.differences(even, [[-120.0] * 40] * 3) == [(0.0, 1.9)]
    assert levels.differences(even, [[-20.0] * 12 + [-120.0] * 28] * 3) == [(0.6, 1.9)]  # most of it is missing: not the start


def test_half_of_the_film_quieter_is_not_another_volume():
    assert levels.differences([[-20.0] * 40] * 3, [[-20.0] * 20 + [-29.0] * 20] * 3) == [(1.0, 1.9)]


@pytest.mark.parametrize("value", [-60.0, -2.0], ids=["missing", "added"])
def test_a_part_that_is_missing_or_added(value):
    assert levels.differences(PLAN, _changed(1, range(10, 14), value)) == [(0.5, 0.7)]


def test_a_part_that_is_a_bit_quieter_is_the_same():
    assert levels.differences(PLAN, _changed(1, range(10, 14), -19.0)) == []
    assert levels.differences(PLAN, _changed(1, range(10, 14), -23.0)) == [(0.5, 0.7)]


def test_one_frame_counts_only_when_it_is_far_off():
    assert levels.differences(PLAN, _changed(1, range(10, 11), -5.0)) == []  # 10 dB: nobody hears 50 ms of it
    assert levels.differences(PLAN, _changed(1, range(10, 11), 10.0)) == [(0.5, 0.55)]  # a click


def test_a_sound_moved_less_than_a_frame_is_the_same():
    plan = [[-60.0] * 10 + [-10.0] * 10 + [-60.0] * 20]
    moved = [[-60.0] * 11 + [-10.0] * 10 + [-60.0] * 19]
    late = [[-60.0] * 14 + [-10.0] * 10 + [-60.0] * 16]
    assert levels.differences(plan, moved) == []
    assert levels.differences(plan, late) == [(0.55, 0.7), (1.05, 1.2)]


def test_what_nobody_hears_does_not_count():
    assert levels.differences(PLAN, _changed(2, range(10, 20), -90.0)) != []
    quiet = [PLAN[0], PLAN[1], [-70.0] * 40]  # 55 dB under the loudest band
    assert levels.differences(quiet, [PLAN[0], PLAN[1], [-95.0] * 40]) == []


def test_a_file_that_ends_early_or_late():
    short = [band[:30] for band in PLAN]
    assert levels.differences(PLAN, short) == [(1.5, 1.9)]  # the very end is not judged: encoders shorten it
    assert levels.differences(PLAN, [band[:39] for band in PLAN]) == []
    assert levels.differences(short, PLAN) == [(1.55, 1.9)]


@pytest.fixture
def files(monkeypatch):
    """Sounds by name; every band of a file hears the same, a bit quieter in the next one."""
    sounds: dict[str, array] = {}

    def samples(path, band):
        return array("f", (v / (1 + levels.BANDS.index(band)) for v in sounds[path.name]))

    monkeypatch.setattr(levels, "samples", samples)
    return sounds


def _words(word, late=0.0):
    """Four words of ``word`` seconds with 50 ms between them, after ``late`` seconds of silence."""
    lasts = lambda seconds, value: [value] * round(seconds * levels.RATE) * levels.CHANNELS  # noqa: E731
    return array("f", lasts(late, 0.0) + (lasts(word, 0.5) + lasts(0.05, 0.0)) * 4)


def _compare(files, plan, other):
    files.update({"plan": plan, "other": other})
    return levels.compare(Path("plan"), Path("other"))


@pytest.mark.parametrize("word", [0.475, 0.5], ids=["pauses between two frames", "pauses in one frame"])
@pytest.mark.parametrize("late", [0.0, 0.015, 0.025, 0.04])
def test_an_encoder_may_move_the_sound_some_milliseconds(files, word, late):
    assert _compare(files, _words(word), _words(word, late)) == []
    assert _compare(files, _words(word, late), _words(word)) == []


@pytest.mark.parametrize("late", [0.01, 0.02, 0.03, 0.04])
def test_a_sound_is_compared_where_it_lines_up(files, late):
    """Its pauses fall in every part of a frame: a shift of other milliseconds does not help."""
    assert _compare(files, _words(0.51) + _words(0.51), _words(0.51, late) + _words(0.51)) == []


@pytest.mark.parametrize("late", [0.15, 0.3])
def test_a_late_sound_is_a_difference(files, late):
    assert _compare(files, _words(0.5), _words(0.5, late)) and _compare(files, _words(0.5, late), _words(0.5))


def test_each_band_is_compared_on_its_own(monkeypatch):
    def samples(path, band):
        return array("f", [0.0 if (path.name, band) == ("other", lost) else 0.5] * 96000)

    monkeypatch.setattr(levels, "samples", samples)
    bass, words, esses = levels.BANDS
    assert bass[1] <= words[0] and words[1] <= esses[0]
    for lost in levels.BANDS:  # a voice without one of them
        assert levels.compare(Path("plan"), Path("other")) == [(0.0, 1.9)]


def test_a_sound_in_one_ear_only_is_not_the_same(files):
    assert _compare(files, array("f", [0.5, 0.5] * 48000), array("f", [0.5, 0.0] * 48000)) == [(0.0, 1.9)]
