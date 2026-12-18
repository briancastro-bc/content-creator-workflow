"""Delivery encode: the final, platform-ready MP4 of a render.

H.264 High, yuv420p, bt709 tags, AAC 320k 48 kHz stereo, ``+faststart``, metadata stripped.
Lanczos scaling only when the source size differs from the target. Nothing is ever drawn on
the picture (no drawtext, overlay or logo of any kind).
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Callable

import locks
import wf_common as wc


def needs_scaling(src_info: dict | None, width: int, height: int) -> bool:
    if not src_info or not src_info.get("width"):
        return True
    return (int(src_info["width"]), int(src_info["height"])) != (int(width), int(height))


def build_delivery_cmd(ffmpeg: str, src: str | Path, dst: str | Path, width: int, height: int,
                       config: dict, src_info: dict | None = None, preview: bool = False) -> list[str]:
    """Pure: the ffmpeg command that produces the deliverable (never overwrites ``dst``)."""
    d = config["delivery"]
    quality = config["preview"] if preview else d
    fps = config["canvas"]["fps"]
    filters = []
    if needs_scaling(src_info, width, height):
        filters.append(f"scale={int(width)}:{int(height)}:flags=lanczos")
    filters += ["setsar=1", f"format={d['pix_fmt']}"]
    color = d.get("color", "bt709")
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-stats", "-n", "-i", str(src),
           "-map", "0:v:0", "-map", "0:a:0?", "-vf", ",".join(filters), "-r", str(fps),
           "-c:v", d["video_codec"], "-profile:v", d["profile"], "-preset", str(quality["preset"]),
           "-crf", str(quality["crf"]), "-pix_fmt", d["pix_fmt"],
           "-color_primaries", color, "-color_trc", color, "-colorspace", color,
           "-c:a", d["audio_codec"], "-b:a", str(d["audio_bitrate"]), "-ar", str(d["audio_rate"]), "-ac", "2",
           "-map_metadata", "-1", "-map_chapters", "-1",
           "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact"]
    if d.get("faststart", True):
        cmd += ["-movflags", "+faststart"]
    return cmd + [str(dst)]


def encode_delivery(src: Path, dst: Path, width: int, height: int, config: dict,
                    src_info: dict | None = None, preview: bool = False,
                    runner: Callable[..., Any] | None = None) -> Path:
    """Encode ``src`` into the new file ``dst``; raises WorkflowError/MissingDependency on failure.

    ``dst`` is a private partial of the caller, who publishes or removes it: nothing is deleted here.
    """
    ffmpeg = wc.require_ffmpeg()
    if Path(dst).exists():
        raise wc.WorkflowError(f"refusing to overwrite {dst}")
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    timeout = config["render"]["timeout_seconds"]
    try:
        proc = (runner or wc.run)(build_delivery_cmd(ffmpeg, src, dst, width, height, config, src_info, preview),
                                  timeout=timeout, pass_fds=locks.held_fds())
    except subprocess.TimeoutExpired as exc:
        raise wc.WorkflowError(f"delivery encode timed out after {timeout} s") from exc
    if proc.returncode != 0:
        raise wc.WorkflowError(f"delivery encode failed: {proc.stderr.strip()[-600:]}")
    return Path(dst)


def partial_name(slug: str, uid: str) -> str:
    """Hidden work file of one job in the shared out dir (never counted as a version or as media)."""
    return f".{slug}.{uid}.partial.mp4"


def publish(partial: Path, out_dir: Path, slug: str, name_for: Callable[[str], str]) -> Path:
    """Give ``partial`` the next free version name (``name_for("v03")``); never overwrites a file.

    Versions are chosen only now, with the encode finished and under the out-dir lock, so jobs that
    share the folder get consecutive versions.
    """
    with locks.out_dir(out_dir):
        while True:
            try:
                return wc.publish_new(partial, Path(out_dir) / name_for(wc.next_version(out_dir, slug)))
            except FileExistsError:
                continue  # a program that does not use the lock took the name: next version
