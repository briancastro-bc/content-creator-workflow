"""The picture of a video against pictures of its project, cell by cell: ffmpeg subtracts them.

Each cell is 40 px of a frame 1080 px wide. It is compared as 4x4 samples, where the grain of a paper or of a camera
and the compression average out: a word, a picture or a colour that is missing does not.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import NamedTuple

import wf_common as wc

COLUMNS, ROWS, SAMPLES = 27, 48, 4
STEADY, MAX_STEADY = 0.5, 120  # seconds between moments, and how many of them
CHANGES, STILL = 20, 0.02  # the biggest changes of the film, over this one (0-1)
SHEET_MOMENTS = 5
APART = "settb=1/1000,setpts=1000*N"  # moments go to ffmpeg a second apart: it would repeat the last one of a slow film


class Gap(NamedTuple):
    """The cell of a moment that is furthest from the project."""

    second: float
    percent: float  # 0 = equal, 100 = black instead of white
    x: int  # of a frame of 1080x1920
    y: int


def parse_changes(text: str) -> list[tuple[float, float]]:
    """``(second, change)`` of each frame, from the metadata that ffmpeg prints (pure)."""
    found = re.findall(r"pts_time:([\d.]+)\s+lavfi\.scene_score=([\d.]+)", text)
    return [(float(t), float(change)) for t, change in found]


def changes(video: Path) -> list[tuple[float, float]]:
    """How much the picture changes in each frame, from 0 to 1."""
    proc = wc.run([wc.require_ffmpeg(), "-v", "error", "-i", str(video), "-an", "-vf", "scale=270:-2,"
                   "select='gte(scene,0)',metadata=print:key=lavfi.scene_score:file=-", "-f", "null", "-"], check=True)
    found = parse_changes(proc.stdout)
    if not found:
        raise wc.WorkflowError("ffmpeg read no frame of the video")
    return found


def pick(changed: list[tuple[float, float]]) -> list[int]:
    """Frames to compare: some at a steady pace, and both sides of the biggest changes (pure).

    A wrong picture comes and goes with a change, and while it stays nothing changes.
    """
    every = max(STEADY, changed[-1][0] / MAX_STEADY)
    steady = {int(t / every + 1e-6): i for i, (t, _) in reversed(list(enumerate(changed)))}  # the first of each interval
    size = [change for _, change in changed] + [0.0]
    peaks = [i for i in range(1, len(changed)) if size[i] > STILL and size[i] >= max(size[i - 1], size[i + 1])]
    biggest = sorted(peaks, key=lambda i: -size[i])[:CHANGES]
    return sorted({*steady.values(), len(changed) - 1, *biggest, *(i - 1 for i in biggest)})


def parse_gaps(raw: bytes, seconds: list[float]) -> list[Gap]:
    """The worst cell of each moment, from the cells that ffmpeg wrote: light, and the two planes of colour (pure)."""
    cells = COLUMNS * ROWS
    if len(raw) != 3 * cells * len(seconds) or not seconds:
        raise wc.WorkflowError(f"ffmpeg compared {len(raw) / 3 / cells:g} moments of {len(seconds)}")
    out = []
    for i, second in enumerate(seconds):
        moment = raw[3 * cells * i:3 * cells * (i + 1)]
        at = max(range(len(moment)), key=moment.__getitem__)
        row, column = divmod(at % cells, COLUMNS)
        out.append(Gap(second, 100 * moment[at] / 255, 1080 * column // COLUMNS, 1920 * row // ROWS))
    return out


def _any(terms: list[str]) -> str:
    """Their sum, added in pairs: ffmpeg refuses a+b+c+… from about a hundred terms."""
    half = len(terms) // 2
    return f"({_any(terms[:half])}+{_any(terms[half:])})" if half else terms[0]


def _chosen(frames: list[int]) -> str:
    return f"select='{_any([f'eq(n,{n})' for n in frames])}',{APART}"


def _chosen_of(video: Path, frames: list[int]) -> str:
    """Of a video that is the first input. One that does not say its colours is taken as bt709, as the players do."""
    known = (wc.probe(video) or {}).get("color_space")
    return f"[0:v]{'' if known else 'setparams=colorspace=bt709,'}{_chosen(frames)}"


def gaps(video: Path, frames: list[int], seconds: list[float], photos: Path) -> list[Gap]:
    """``frames`` of the video against the pictures of the project at the same moments (``photos``: pattern of names)."""
    small = f"scale={COLUMNS * SAMPLES}:{ROWS * SAMPLES}:flags=area:out_color_matrix=bt709:out_range=tv,format=yuv444p"
    graph = (f"{_chosen_of(video, frames)},{small}[a];[1:v]{APART},{small}[b];"
             f"[a][b]blend=all_mode=difference:shortest=1,scale={COLUMNS}:{ROWS}:flags=area")
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "cells.raw"
        wc.run([wc.require_ffmpeg(), "-v", "error", "-i", str(video), "-framerate", "25", "-i", str(photos),
                "-filter_complex", graph, "-r", "1", "-f", "rawvideo", str(raw)], check=True)
        return parse_gaps(raw.read_bytes(), seconds)


def sheet(video: Path, frames: list[int], worst: list[int], photos: Path, out: Path) -> Path:
    """Some moments side by side: above, the video; below, the project. ``worst``: their places in ``frames``."""
    row = f"scale=270:480:out_color_matrix=bt601,tile={len(worst)}x1"  # the one of a JPG
    graph = f"{_chosen_of(video, [frames[i] for i in worst])},{row}[a];[1:v]{_chosen(worst)},{row}[b];[a][b]vstack"
    out.parent.mkdir(parents=True, exist_ok=True)
    wc.run([wc.require_ffmpeg(), "-y", "-v", "error", "-i", str(video), "-framerate", "25", "-i", str(photos),
            "-filter_complex", graph, "-frames:v", "1", "-update", "1", "-q:v", "3", str(out)], check=True)
    return out
