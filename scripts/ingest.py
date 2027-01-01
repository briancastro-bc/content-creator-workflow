"""Probe every input of a job into ``jobs/<job>/inventory.json`` (+ contact sheets).

    wf.py ingest <job>

Records duration, size, rotation, fps, VFR, codec, HDR, audio and warnings (VFR → convert to
CFR, rotation, HDR, low resolution, no audio, horizontal source needing a 9:16 reframe).
Inputs are never modified.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import agents
import wf_common as wc


def input_warnings(info: dict, canvas: dict) -> list[dict]:
    """Editorial/technical warnings for one probed input (pure)."""
    out: list[dict] = []

    def add(code: str, message: str) -> None:
        out.append({"code": code, "message": message})

    w, h = info.get("width"), info.get("height")
    if info.get("vfr"):
        add("vfr", "Variable frame rate: convert to CFR "
                   f"({canvas.get('fps', 30)} fps) in work/ before cutting to avoid A/V drift.")
    if info.get("rotation"):
        add("rotation", f"Rotation metadata {info['rotation']}°: dimensions shown already rotated; "
                        "check the orientation in the contact sheet.")
    if info.get("hdr"):
        add("hdr", "HDR source (HLG/PQ): tone-map to SDR bt709 before editing or colours will look washed out.")
    if w and h:
        if min(w, h) < canvas.get("width", 1080):
            add("low_resolution", f"{w}x{h} is below a {canvas.get('width', 1080)}px short side: "
                                  "upscaling will soften the image.")
        if w > h:
            add("horizontal", f"Horizontal source ({w}x{h}): needs a 9:16 reframe (crop/punch-in or blur fill).")
    if info.get("width") is not None and not info.get("has_audio"):
        add("no_audio", "No audio track: voice/music must come from another source.")
    return out


def build_inventory(job_path: Path, job: dict, config: dict, probe_fn: Any = wc.probe,
                    contact_fn: Any = wc.make_contact_sheet, root: Path | None = None) -> dict:
    """Probe each input; returns the inventory dict (side effects only via injected fns)."""
    root = Path(root) if root else wc.current_workspace().root
    items: list[dict] = []
    for rel_path in job.get("inputs") or []:
        path = (root / rel_path) if not Path(rel_path).is_absolute() else Path(rel_path)
        entry: dict = {"path": rel_path, "exists": path.exists()}
        if not path.exists():
            entry["warnings"] = [{"code": "missing", "message": "File not found."}]
            items.append(entry)
            continue
        entry["size_bytes"] = path.stat().st_size
        info = probe_fn(path) if path.suffix.lower() in wc.VIDEO_EXTS | wc.AUDIO_EXTS | wc.IMAGE_EXTS else None
        entry["probed"] = info is not None
        if info is None:
            entry["warnings"] = [{"code": "probe_unavailable", "message": f"Not probed. {wc.FFMPEG_HINT}"}]
        else:
            entry.update({k: v for k, v in info.items() if k != "tags"})
            entry["warnings"] = input_warnings(info, config.get("canvas", {}))
            if path.suffix.lower() in wc.VIDEO_EXTS:
                sheet = contact_fn(path, job_path / "work" / "contact" / f"{path.stem}.jpg", info.get("duration"))
                entry["contact_sheet"] = wc.rel(sheet) if sheet else None
        items.append(entry)
    return {"job": job.get("id"), "generated_at": wc.now_iso(), "inputs": items}


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("ingest", help="probe job inputs into inventory.json", description=__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("job")
    p.set_defaults(func=run)
    return p


def run(args: argparse.Namespace) -> int:
    job_path = wc.resolve_job(args.job)
    with agents.operation(job_path, "ingest") as job:
        return _ingest(job_path, job)


def _ingest(job_path: Path, job: dict) -> int:
    if not job.get("inputs"):
        raise wc.WorkflowError("job has no inputs. A video made from scratch (new --no-footage) skips this step; "
                               "otherwise the user adds footage to in/<project>/ and the job is recreated "
                               "(wf.py new), or job.json 'inputs' is edited")
    if not wc.find_ffprobe() and not wc.find_ffmpeg():
        wc.warn(f"ffprobe/ffmpeg not available: probe skipped. {wc.FFMPEG_HINT}")
    config, sources, warnings = wc.job_config(job)
    for w in warnings:
        wc.warn(w)
    inventory = build_inventory(job_path, job, config)
    inventory["config_sources"] = sources
    wc.write_json_atomic(job_path / "inventory.json", inventory)
    for item in inventory["inputs"]:
        dims = f"{item.get('width')}x{item.get('height')}" if item.get("width") else "?"
        print(f"{item['path']}: {dims} {item.get('fps') or '?'} fps, {item.get('duration') or '?'} s")
        for w in item.get("warnings", []):
            print(f"   ! {w['code']}: {w['message']}")

    def ingested(current: dict) -> None:
        current["status"] = "ingested"
        wc.add_history(current, "ingested", inputs=len(inventory["inputs"]),
                       probed=sum(1 for i in inventory["inputs"] if i.get("probed")))

    agents.update_job(job_path, ingested)
    print(f"Wrote {wc.rel(job_path / 'inventory.json')}")
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "ingest"))
