"""Index the edit references (videos in video-references/, images in frame-references/).

    wf.py refs --project P     # P + _shared + loose root refs → <category>/P/index.json
    wf.py refs                 # _shared + loose root refs → <category>/_shared/index.json
    wf.py refs --job <job>     # the job's project chain → jobs/<P>/<job>/references.json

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

import agents
import locks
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
    return index_paths(wc.list_media(folder, REF_EXTS, recursive=True), folder, probe_fn, contact_fn, contact_dir)


def index_chain(category: str, project: str | None, workspace: wc.Workspace | None = None,
                probe_fn: Callable[[Path], dict | None] = wc.probe,
                contact_fn: Callable[..., Path | None] | None = wc.make_contact_sheet,
                contact_dir: Path | None = None) -> list[dict]:
    """Index the references visible to ``project`` (project → _shared → loose root files)."""
    ws = workspace or wc.current_workspace()
    assets = wc.resolve_assets(category, project, sorted(REF_EXTS), ws)
    folder = ws.dir(category)
    items = index_paths([a["path"] for a in assets], folder, probe_fn, contact_fn,
                        contact_dir or (ws.project_dir(category, project) if project else folder / wc.SHARED) / ".contact")
    for item, asset in zip(items, assets):
        item["scope"] = asset["scope"]
    return items


def index_path(category: str, project: str | None, workspace: wc.Workspace | None = None) -> Path:
    ws = workspace or wc.current_workspace()
    return (ws.project_dir(category, project) if project else ws.dir(category) / wc.SHARED) / "index.json"


def index_paths(paths: list[Path], folder: Path, probe_fn: Callable[[Path], dict | None] = wc.probe,
                contact_fn: Callable[..., Path | None] | None = wc.make_contact_sheet,
                contact_dir: Path | None = None) -> list[dict]:
    items = []
    for path in paths:
        info = probe_fn(path)
        sheet = None
        if contact_fn and info and path.suffix.lower() in wc.VIDEO_EXTS:
            target = (contact_dir or folder / ".contact") / f"{path.name}.jpg"  # a.mp4 ≠ a.mov
            made = target if target.exists() else contact_fn(path, target, info.get("duration"))
            sheet = wc.rel(made) if made else None
        items.append(build_ref_entry(path, folder, info, sheet))
    return items


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("refs", help="index video/frame references", description=__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--project", help="index <category>/<project>/ + _shared + loose root references")
    p.add_argument("--job", help="write jobs/<project>/<job>/references.json (the job's project chain)")
    p.set_defaults(func=run)
    return p


CATEGORIES = {"video_references": "video-references", "frame_references": "frame-references"}


def run(args: argparse.Namespace) -> int:
    if not wc.find_ffprobe() and not wc.find_ffmpeg():
        wc.warn(f"ffmpeg/ffprobe missing: probe data and contact sheets skipped. {wc.FFMPEG_HINT}")
    ws = wc.current_workspace()
    project = wc.slugify(args.project) if args.project else None
    if args.job:
        job_path = wc.resolve_job(args.job)
        with agents.operation(job_path, "refs") as job:
            return _index_for_job(job_path, project or job.get("project"), ws)
    for category in CATEGORIES.values():
        target = index_path(category, project, ws)
        with locks.assets(target):  # scan + write: a slower, older scan never replaces a newer one
            items = index_chain(category, project, ws)
            wc.write_json_atomic(target, {"generated_at": wc.now_iso(), "project": project, "items": items})
        print(f"{len(items)} reference(s) → {wc.rel(target)}")
    return 0


def _index_for_job(job_path: Path, project: str | None, ws: wc.Workspace) -> int:
    data = {"generated_at": wc.now_iso(), "project": project, "usable_as_footage_default": False}
    for key, category in CATEGORIES.items():
        data[key] = index_chain(category, project, ws, contact_dir=job_path / "work" / "contact" / "refs")
    wc.write_json_atomic(job_path / "references.json", data)
    videos, frames = len(data["video_references"]), len(data["frame_references"])
    agents.update_job(job_path, lambda job: wc.add_history(job, "references_indexed", videos=videos, frames=frames))
    print(f"Wrote {wc.rel(job_path / 'references.json')} ({videos} video, {frames} frame refs)")
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "refs"))
