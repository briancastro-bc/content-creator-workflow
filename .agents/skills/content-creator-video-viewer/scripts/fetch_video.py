#!/usr/bin/env python3
"""Get a video into a working folder, from a URL (yt-dlp) or a local file.

Usage:
  python scripts/fetch_video.py <url|path> [--out video-analysis]

Writes <out>/<slug>/source.mp4 (URLs) and <out>/<slug>/source.json with the public
metadata the platform exposes (views, likes, comments, caption, hashtags, music).
Prints the working folder path on the last stdout line.

Only download content the user is allowed to view; this is for analysis, never
for re-uploading.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import eprint, is_url, slugify, write_json  # noqa: E402

KEEP_FIELDS = (
    "id", "title", "description", "uploader", "uploader_id", "channel", "channel_follower_count",
    "upload_date", "timestamp", "duration", "view_count", "like_count", "comment_count",
    "repost_count", "save_count", "track", "artist", "album", "tags", "categories",
    "webpage_url", "extractor", "width", "height", "fps",
)


def _hashtags(text: str | None) -> list[str]:
    return sorted(set(re.findall(r"#(\w+)", text or "", flags=re.UNICODE)))


def fetch_url(url: str, out_root: Path) -> Path:
    """Download with the yt-dlp Python module, or its CLI as a fallback."""
    tmp = out_root / "_download"
    tmp.mkdir(parents=True, exist_ok=True)
    # Prefer mp4/h264 up to 1080p: enough detail for frames, light enough to process.
    fmt = "bv*[height<=1920][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b"
    info = None
    try:
        import yt_dlp  # type: ignore

        opts = {
            "format": fmt, "outtmpl": str(tmp / "source.%(ext)s"), "merge_output_format": "mp4",
            "quiet": True, "no_warnings": True, "noplaylist": True,
        }
        try:
            from common import find_ffmpeg
            opts["ffmpeg_location"] = find_ffmpeg()
        except Exception:  # noqa: BLE001
            pass
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.sanitize_info(ydl.extract_info(url, download=True))
    except ImportError:
        cli = shutil.which("yt-dlp")
        if not cli:
            raise SystemExit("yt-dlp is not installed. Run scripts/check_deps.py, or ask the user for the file.")
        subprocess.run([cli, "-f", fmt, "--merge-output-format", "mp4", "--no-playlist",
                        "--write-info-json", "-o", str(tmp / "source.%(ext)s"), url], check=True)
        import json

        info_file = next(tmp.glob("*.info.json"), None)
        info = json.loads(info_file.read_text(encoding="utf-8")) if info_file else {}

    video = next((p for p in tmp.iterdir() if p.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov")), None)
    if not video:
        raise SystemExit("Download finished but no video file was found.")

    base = info.get("title") or info.get("description") or info.get("id") or "video"
    slug = f"{slugify(base, 40)}-{info.get('id', '')}".strip("-")
    work = out_root / slug
    work.mkdir(parents=True, exist_ok=True)
    target = work / f"source{video.suffix.lower()}"
    shutil.move(str(video), target)
    shutil.rmtree(tmp, ignore_errors=True)

    meta = {k: info.get(k) for k in KEEP_FIELDS if info.get(k) is not None}
    meta["hashtags"] = _hashtags(info.get("description")) or meta.get("tags", [])
    if meta.get("view_count") and meta.get("like_count"):
        meta["like_to_view_ratio"] = round(meta["like_count"] / meta["view_count"], 4)
    if meta.get("view_count") and meta.get("comment_count"):
        meta["comment_to_view_ratio"] = round(meta["comment_count"] / meta["view_count"], 5)
    meta["source_kind"] = "url"
    meta["video_path"] = str(target)
    write_json(work / "source.json", meta)
    return work


def fetch_local(path: Path, out_root: Path) -> Path:
    if not path.exists():
        raise SystemExit(f"File not found: {path}")
    work = out_root / slugify(path.stem)
    work.mkdir(parents=True, exist_ok=True)
    meta = {"source_kind": "file", "video_path": str(path.resolve()), "title": path.stem,
            "note": "Local file: no public metrics (views, likes) available unless the user provides them."}
    write_json(work / "source.json", meta)
    return work


def fetch(source: str, out_root: Path) -> Path:
    out_root.mkdir(parents=True, exist_ok=True)
    return fetch_url(source, out_root) if is_url(source) else fetch_local(Path(source).expanduser(), out_root)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="URL (TikTok, Instagram, YouTube…) or local video path")
    ap.add_argument("--out", default="video-analysis", help="root folder for analyses")
    args = ap.parse_args()
    work = fetch(args.source, Path(args.out))
    eprint(f"Saved to {work}")
    print(work)
    return 0


if __name__ == "__main__":
    sys.exit(main())
