"""Index the edit references (videos in video-references/, images in frame-references/).

    wf.py refs                 # → video-references/index.json and frame-references/index.json
    wf.py refs --job <job>     # → jobs/<job>/references.json (contact sheets in the job)

Each entry has probe data, a contact sheet for videos (when ffmpeg exists) and the sidecars
``<file>.source.json`` / ``<file|stem>.analysis.md``. References inspire the edit; they are
NOT footage: every entry is marked ``usable_as_footage: false`` (they may carry platform
watermarks or third-party copyright). Reference files are never modified.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Callable

import wf_common as wc

REF_EXTS = wc.VIDEO_EXTS | wc.IMAGE_EXTS


def find_sidecars(path: Path) -> dict[str, Path | None]:
    source = path.with_name(path.name + ".source.json")
    analysis = next((c for c in (path.with_name(path.name + ".analysis.md"),
                                 path.with_name(path.stem + ".analysis.md")) if c.exists()), None)
    return {"source": source if source.exists() else None, "analysis": analysis}


def build_ref_entry(path: Path, folder: Path, info: dict | None, contact_sheet: str | None = None) -> dict:
    """One index entry (reads only the small sidecar files)."""
    side = find_sidecars(path)
    entry: dict[str, Any] = {
        "file": path.relative_to(folder).as_posix(),
        "kind": "video" if path.suffix.lower() in wc.VIDEO_EXTS else "image",
        "size_bytes": path.stat().st_size,
        "usable_as_footage": False,
        "source": wc.read_json(side["source"], default=None) if side["source"] else None,
        "analysis": side["analysis"].relative_to(folder).as_posix() if side["analysis"] else None,
        "contact_sheet": contact_sheet,
        "probed": info is not None,
    }
    for key in ("duration", "width", "height", "fps", "video_codec", "has_audio"):
        entry[key] = (info or {}).get(key)
    return entry


def index_folder(folder: Path, probe_fn: Callable[[Path], dict | None] = wc.probe,
                 contact_fn: Callable[..., Path | None] | None = wc.make_contact_sheet,
                 contact_dir: Path | None = None) -> list[dict]:
    items = []
    for path in wc.list_media(folder, REF_EXTS, recursive=True):
        info = probe_fn(path)
        sheet = None
        if contact_fn and info and path.suffix.lower() in wc.VIDEO_EXTS:
            target = (contact_dir or folder / ".contact") / f"{path.stem}.jpg"
            made = target if target.exists() else contact_fn(path, target, info.get("duration"))
            sheet = wc.rel(made) if made else None
        items.append(build_ref_entry(path, folder, info, sheet))
    return items


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("refs", help="index video/frame references", description=__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--job", help="write jobs/<job>/references.json instead of the folder indexes")
    p.set_defaults(func=run)
    return p


def run(args: argparse.Namespace) -> int:
    if not wc.find_ffprobe() and not wc.find_ffmpeg():
        wc.warn(f"ffmpeg/ffprobe missing: probe data and contact sheets skipped. {wc.FFMPEG_HINT}")
    folders = {"video_references": wc.VIDEO_REFS_DIR, "frame_references": wc.FRAME_REFS_DIR}
    if args.job:
        job_path = wc.resolve_job(args.job)
        data = {"generated_at": wc.now_iso(), "usable_as_footage_default": False}
        for key, folder in folders.items():
            data[key] = index_folder(folder, contact_dir=job_path / "work" / "contact" / "refs")
        wc.write_json_atomic(job_path / "references.json", data)
        job = wc.load_job(job_path)
        wc.add_history(job, "references_indexed",
                       videos=len(data["video_references"]), frames=len(data["frame_references"]))
        wc.save_job(job_path, job)
        print(f"Wrote {wc.rel(job_path / 'references.json')} "
              f"({len(data['video_references'])} video, {len(data['frame_references'])} frame refs)")
        return 0
    for key, folder in folders.items():
        items = index_folder(folder)
        wc.write_json_atomic(folder / "index.json", {"generated_at": wc.now_iso(), "items": items})
        print(f"{len(items)} reference(s) → {wc.rel(folder / 'index.json')}")
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "refs"))
