"""Shared helpers: locate ffmpeg/ffprobe, run commands, probe media.

Works with a system ffmpeg or, as a fallback, the static binary shipped by the
`imageio-ffmpeg` Python package (which has no ffprobe, so probing falls back to
parsing `ffmpeg -i` output).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


class MissingDependency(RuntimeError):
    pass


def find_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # noqa: BLE001
        raise MissingDependency(
            "ffmpeg not found. Install it (apt install ffmpeg | brew install ffmpeg | "
            "winget install ffmpeg) or `pip install imageio-ffmpeg`. "
            "Run scripts/check_deps.py for details."
        ) from exc


def find_ffprobe() -> str | None:
    return shutil.which("ffprobe")


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    """Run a command, capturing text output (ffmpeg writes its logs to stderr)."""
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if check and proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-15:])
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd[:6])}...\n{tail}")
    return proc


def _parse_rate(value: str | None) -> float | None:
    if not value or value in ("0/0", "N/A"):
        return None
    if "/" in value:
        num, den = value.split("/", 1)
        try:
            return round(float(num) / float(den), 3) if float(den) else None
        except ValueError:
            return None
    try:
        return float(value)
    except ValueError:
        return None


def probe(path: Path) -> dict:
    """Return duration, resolution, fps, codecs and whether there is audio."""
    ffprobe = find_ffprobe()
    if ffprobe:
        proc = run([ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
        data = json.loads(proc.stdout or "{}")
        info: dict = {"duration": None, "width": None, "height": None, "fps": None,
                      "video_codec": None, "has_audio": False, "audio_codec": None, "sample_rate": None}
        fmt = data.get("format", {})
        if fmt.get("duration"):
            info["duration"] = round(float(fmt["duration"]), 3)
        for st in data.get("streams", []):
            if st.get("codec_type") == "video" and info["width"] is None:
                info.update(width=st.get("width"), height=st.get("height"),
                            fps=_parse_rate(st.get("avg_frame_rate")) or _parse_rate(st.get("r_frame_rate")),
                            video_codec=st.get("codec_name"))
                rotation = _rotation_from_stream(st)
                if rotation in (90, 270, -90, -270):
                    info["width"], info["height"] = info["height"], info["width"]
            elif st.get("codec_type") == "audio" and not info["has_audio"]:
                info.update(has_audio=True, audio_codec=st.get("codec_name"),
                            sample_rate=int(st["sample_rate"]) if st.get("sample_rate") else None)
        return info
    return _probe_with_ffmpeg(path)


def _rotation_from_stream(st: dict) -> int:
    tags = st.get("tags") or {}
    if "rotate" in tags:
        try:
            return int(tags["rotate"])
        except ValueError:
            return 0
    for side in st.get("side_data_list") or []:
        if "rotation" in side:
            try:
                return int(side["rotation"])
            except (TypeError, ValueError):
                return 0
    return 0


def _probe_with_ffmpeg(path: Path) -> dict:
    proc = run([find_ffmpeg(), "-hide_banner", "-i", str(path)], check=False)
    err = proc.stderr
    info: dict = {"duration": None, "width": None, "height": None, "fps": None,
                  "video_codec": None, "has_audio": False, "audio_codec": None, "sample_rate": None}
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if m:
        h, mi, s = m.groups()
        info["duration"] = round(int(h) * 3600 + int(mi) * 60 + float(s), 3)
    m = re.search(r"Stream #\S+.*?Video: (\w+).*?, (\d{2,5})x(\d{2,5})", err)
    if m:
        info["video_codec"], info["width"], info["height"] = m.group(1), int(m.group(2)), int(m.group(3))
    m = re.search(r"(\d+(?:\.\d+)?) fps", err)
    if m:
        info["fps"] = float(m.group(1))
    m = re.search(r"rotate\s*:\s*(-?\d+)|rotation of (-?\d+(?:\.\d+)?)", err)
    if m and info["width"]:
        rot = int(float(m.group(1) or m.group(2)))
        if rot % 180 != 0:
            info["width"], info["height"] = info["height"], info["width"]
    m = re.search(r"Stream #\S+.*?Audio: (\w+).*?, (\d+) Hz", err)
    if m:
        info.update(has_audio=True, audio_codec=m.group(1), sample_rate=int(m.group(2)))
    return info


def fmt_ts(seconds: float) -> str:
    """12.345 -> '00:12.35' (mm:ss.cc), compact for short-form timelines."""
    seconds = max(0.0, seconds)
    m, s = divmod(seconds, 60)
    return f"{int(m):02d}:{s:05.2f}"


def is_url(value: str) -> bool:
    return bool(re.match(r"^https?://", value.strip(), re.I))


def slugify(text: str, max_len: int = 60) -> str:
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE).strip().lower()
    text = re.sub(r"[\s_-]+", "-", text)
    return (text[:max_len].strip("-")) or "video"


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def eprint(*args) -> None:
    print(*args, file=sys.stderr)
