"""How loud a sound is over time, by bands: ffmpeg decodes and filters, the standard library adds up."""

from __future__ import annotations

import math
import operator
import statistics
import tempfile
from array import array
from pathlib import Path

import wf_common as wc

RATE = 24000
CHANNELS = 2
WORDS = (300, 4000)  # Hz: what makes speech understandable
BANDS = ((60, 300), WORDS, (4000, 11000))

FRAME = 0.05  # seconds: the step of a profile
FLOOR_DB = 45  # under the loudest moment of the plan: nobody hears what is below
VOLUME_DB = 12  # a whole file this much louder or quieter is the same sound
DIFFERENCE_DB = 6
CLICK_DB = 18  # a single frame this far off is heard too
ENDING = 2  # last frames: encoders shorten or fade them
SHIFTS = (0.01, 0.02, 0.03, 0.04)  # seconds: an encoder moves the sound a little, and it falls in other frames


def samples(path: Path, band: tuple[int, int]) -> array:
    """Stereo samples (interleaved, 24 kHz) of a file from its start, between the two frequencies of ``band``."""
    low, high = band
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "samples.raw"
        wc.run([wc.require_ffmpeg(), "-v", "error", "-i", str(path), "-map", "0:a:0", "-af",
                f"aresample=async=1:first_pts=0,highpass=f={low}:p=2,lowpass=f={high}:p=2",  # a late track, with its silence
                "-ar", str(RATE), "-ac", str(CHANNELS),
                "-f", "f32le", str(raw)], check=True)
        out = array("f")
        out.frombytes(raw.read_bytes())
    return out


def energy(data: array, seconds: float, channels: int = CHANNELS) -> list[float]:
    """Mean energy of each piece of ``seconds`` (the last one may be shorter)."""
    size = round(RATE * seconds) * channels
    pieces = (data[i:i + size] for i in range(0, len(data), size))
    return [sum(map(operator.mul, piece, piece)) / len(piece) for piece in pieces]


def subtract(a: array, b: array) -> array:
    """What ``a`` has and ``b`` does not: two mixes of the same film line up sample by sample."""
    return array("f", map(operator.sub, a, b))


def db(value: float) -> float:
    return 10 * math.log10(max(value, 1e-12))


def profile(path: Path, shift: float = 0.0) -> list[list[float]]:
    """dB of every ``FRAME`` in each band of each ear, without the first ``shift`` seconds."""
    out = []
    for band in BANDS:
        data = samples(path, band)[round(RATE * shift) * CHANNELS:]
        out += [[db(e) for e in energy(data[ear::CHANNELS], FRAME, 1)] for ear in range(CHANNELS)]
    return out


def _frame_gaps(plan: list[list[float]], other: list[list[float]]) -> list[float]:
    """dB that each frame of ``other`` is away from the plan, in the band where it is further.

    A frame is compared with the same one of the plan and its two neighbours. A change of volume of the whole file is
    not a difference.
    """
    top = max((max(band, default=-120.0) for band in plan), default=-120.0)
    floor = top - FLOOR_DB
    louder = [round(o - p) for a, b in zip(plan, other) for p, o in zip(a, b) if p > top - 30 and abs(o - p) <= VOLUME_DB]
    offset = statistics.mode(louder) if louder else 0  # of most of the file, and not half way to the one of a phrase
    gaps = [0.0] * max((len(band) for band in (*plan, *other)), default=0)
    for a, b in zip(plan, other):
        a = [max(floor, v) for v in a] + [floor] * (len(gaps) - len(a))
        b = [max(floor, v - offset) for v in b] + [floor] * (len(gaps) - len(b))
        for i, value in enumerate(b):
            near = a[max(0, i - 1):i + 2]
            gaps[i] = max(gaps[i], value - max(near), min(near) - value)
    return gaps[:-ENDING]


def differences(plan: list[list[float]], other: list[list[float]]) -> list[tuple[float, float]]:
    """``(from, to)`` seconds where ``other`` does not sound like ``plan`` (two profiles; pure)."""
    gaps = _frame_gaps(plan, other)
    runs: list[list[int]] = []
    for i, gap in enumerate(gaps):
        if gap <= DIFFERENCE_DB:
            continue
        if runs and i == runs[-1][1] + 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    heard = [(a, b) for a, b in runs if b > a or gaps[a] > CLICK_DB]
    return [(round(a * FRAME, 2), round((b + 1) * FRAME, 2)) for a, b in heard]


def compare(plan: Path, other: Path) -> list[tuple[float, float]]:
    """``(from, to)`` seconds where a file does not sound like ``plan``."""
    expected = profile(plan)
    found = differences(expected, profile(other))
    if found:
        moved = (differences(expected, profile(other, shift)) for shift in SHIFTS)
        found = min([found, *moved], key=lambda runs: sum(end - start for start, end in runs))
    return found
