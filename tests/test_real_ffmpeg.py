"""What ``scene`` and ``qa --project-dir`` ask ffmpeg for, on small files made here: the other tests make up its answers.

Skipped on a machine without ffmpeg.
"""

from __future__ import annotations

import math
import wave
from array import array

import pytest

import frames
import hyperframes
import levels
import wf_common as wc
from conftest import touch

pytestmark = pytest.mark.skipif(not wc.find_ffmpeg(), reason="ffmpeg is not installed")


def _ffmpeg(*args) -> None:
    wc.run([wc.require_ffmpeg(), "-v", "error", "-y", *map(str, args)], check=True)


# ---------------------------------------------------------------------------- picture


def _photos(folder, colors):
    """A picture of each colour, numbered as the ones of the project."""
    folder.mkdir()
    for i, color in enumerate(colors):
        target = folder / f"{i:04d}.png"
        made = folder.parent / f"{color}.png"
        if not made.exists():
            _ffmpeg("-f", "lavfi", "-i", f"color={color}:s=108x192", "-frames:v", "1", made)
        target.write_bytes(made.read_bytes())
    return folder / "%04d.png"


def _film(path, colors, seconds, matrix="bt709", says="bt709"):
    """A film of plain colours, one after the other, 5 frames per second. HyperFrames writes bt709 and says so."""
    sources = [arg for color in colors for arg in ("-f", "lavfi", "-i", f"color={color}:s=108x192:r=5:d={seconds}")]
    _ffmpeg(*sources, "-filter_complex", f"concat=n={len(colors)},format=rgb24,scale=out_color_matrix={matrix}:out_range=tv,"
            f"format=yuv420p,setparams=colorspace={says}", path)
    return path


@pytest.fixture(scope="module")
def film(tmp_path_factory):
    """62 s, red and then blue."""
    return _film(tmp_path_factory.mktemp("film") / "film.mp4", ["red", "blue"], 31)


def test_a_long_film_is_compared_moment_by_moment(film, tmp_path):
    changed = frames.changes(film)
    assert len(changed) == 310 and max(changed, key=lambda frame: frame[1])[0] == pytest.approx(31, abs=0.01)
    chosen = frames.pick(changed)
    assert len(chosen) > 100  # more than the terms that ffmpeg takes in one sum
    seconds = [changed[i][0] for i in chosen]
    expected = ["red" if second < 31 else "blue" for second in seconds]
    gaps = frames.gaps(film, chosen, seconds, _photos(tmp_path / "good", expected))
    assert [gap.second for gap in gaps] == seconds and max(gap.percent for gap in gaps) < 3
    expected[7] = "blue"
    gaps = frames.gaps(film, chosen, seconds, _photos(tmp_path / "bad", expected))
    assert [i for i, gap in enumerate(gaps) if gap.percent > 3] == [7] and gaps[7].percent > 40
    with pytest.raises(wc.WorkflowError, match=f"{len(chosen) - 1} moments of {len(chosen)}"):
        frames.gaps(film, chosen, seconds, _photos(tmp_path / "fewer", expected[1:]))


@pytest.mark.parametrize("matrix, says, equal", [
    ("bt709", "bt709", True), ("bt601", "smpte170m", True),
    ("bt709", "unknown", True),  # an encode that loses the mark: every player shows the colours of the project
    ("bt601", "unknown", False), ("bt709", "smpte170m", False),  # every player shows other colours
])
def test_the_colours_of_a_file_are_the_ones_that_a_player_shows(tmp_path, matrix, says, equal):
    path = _film(tmp_path / "film.mp4", ["green"], 1, matrix, says)
    assert wc.probe(path)["color_space"] == (None if says == "unknown" else says)
    photos = _photos(tmp_path / "photos", ["green"])
    (gap,) = frames.gaps(path, [2], [0.4], photos)
    assert gap.percent < 1 if equal else gap.percent > 5
    _ffmpeg("-i", frames.sheet(path, [2], [0], photos, tmp_path / "sheet.jpg"), "-vf", "scale=1:2:flags=area,format=rgb24",
            "-f", "rawvideo", tmp_path / "halves.raw")
    *above, _, green, _ = (tmp_path / "halves.raw").read_bytes()
    assert abs(green - 128) < 4 and (abs(above[1] - 128) < 4) is equal


def test_the_worst_moments_side_by_side(film, tmp_path):
    photos = _photos(tmp_path / "photos", ["red", "blue", "red"])
    sheet = wc.probe(frames.sheet(film, [0, 5, 200], [2, 0], photos, tmp_path / "qa" / "sheet.jpg"))
    assert (sheet["width"], sheet["height"]) == (2 * 270, 2 * 480)


# ------------------------------------------------------------------------------ sound


def _tone(path, hertz, left=0.5, right=0.5, seconds=1.0):
    rate = 48000
    wave_of = [math.sin(2 * math.pi * hertz * i / rate) for i in range(round(seconds * rate))]
    with wave.open(str(path), "wb") as out:
        out.setparams((2, 2, rate, 0, "NONE", ""))
        out.writeframes(array("h", (round(32767 * side * v) for v in wave_of for side in (left, right))).tobytes())
    return path


@pytest.mark.parametrize("band, hertz", [(0, 150), (1, 1000), (2, 7000)])
def test_each_band_hears_its_own_sounds_in_its_own_ear(tmp_path, band, hertz):
    loudest = [max(values) for values in levels.profile(_tone(tmp_path / "left.wav", hertz, right=0))]
    left, right = loudest[::2], loudest[1::2]
    assert left.index(max(left)) == band and max(left) == pytest.approx(-9, abs=1.5)  # the energy of a wave of 0.5
    assert max(right) < -60


def test_a_sound_that_starts_after_the_picture_keeps_its_place(tmp_path):
    late = tmp_path / "late.mp4"
    _ffmpeg("-f", "lavfi", "-i", "color=red:s=108x192:r=30:d=2", "-itsoffset", "1", "-i", _tone(tmp_path / "tone.wav", 1000),
            late)
    heard = [levels.db(e) > -30 for e in levels.energy(levels.samples(late, levels.WORDS), 0.5)]
    assert heard[:4] == [False, False, True, True]


def test_the_first_track_of_a_recording_is_the_one_that_plays(tmp_path):
    """As in HyperFrames. ffmpeg, when nobody asks for one, takes the one that the file marks by default."""
    take = tmp_path / "take.mov"
    _ffmpeg("-i", _tone(tmp_path / "tone.wav", 1000), "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000:d=1",
            "-map", "0", "-map", "1", "-c:a", "pcm_s16le", "-disposition:a:0", "0", "-disposition:a:1", "default", take)
    assert levels.db(max(levels.energy(levels.samples(take, levels.WORDS), 0.1))) > -12


def test_the_same_sound_in_another_format_and_a_piece_that_is_missing(tmp_path):
    plan, same, broken = _tone(tmp_path / "a.wav", 1000, seconds=3), tmp_path / "b.m4a", tmp_path / "c.m4a"
    _ffmpeg("-i", plan, "-c:a", "aac", "-af", "volume=-6dB", same)
    _ffmpeg("-i", plan, "-c:a", "aac", "-af", "volume=0:enable='between(t,1,1.5)'", broken)
    assert levels.compare(plan, same) == []
    ((start, end),) = levels.compare(plan, broken)
    assert (start, end) == (pytest.approx(1, abs=0.06), pytest.approx(1.5, abs=0.06))


def test_a_silenced_recording_keeps_its_picture_and_its_length(tmp_path):
    """Two tracks, as a phone records them: ffmpeg cannot read the second one."""
    take, tone = tmp_path / "film" / "take.mov", _tone(tmp_path / "tone.wav", 1000)
    touch(take.parent / "index.html")
    _ffmpeg("-f", "lavfi", "-i", "color=red:s=108x192:r=30:d=1", "-i", tone, "-i", tone, "-map", "0:v", "-map", "1:a",
            "-map", "2:a", "-pix_fmt", "yuv420p", "-c:a:0", "aac", "-c:a:1", "pcm_s16le", take)
    touch(take, take.read_bytes().replace(b"sowt", b"apac"))
    before = take.read_bytes()
    assert levels.db(max(levels.energy(levels.samples(take, levels.WORDS), 0.1))) > -12
    with hyperframes.clone(take.parent, tmp_path / "work") as copy:
        hyperframes.silence(copy, "take.mov")
        info = wc.probe(copy / "take.mov")
        assert info["width"] == 108 and info["has_audio"] and info["duration"] == pytest.approx(1, abs=0.1)
        assert max(levels.energy(levels.samples(copy / "take.mov", levels.WORDS), 0.1)) < 1e-9
    assert take.read_bytes() == before
