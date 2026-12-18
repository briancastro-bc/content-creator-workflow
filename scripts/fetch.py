"""Download a video by URL with yt-dlp (reference by default).

    wf.py fetch <url> [--project P] [--to references|in] [--job <job>] [--confirm-rights]

Default destination is ``video-references/<P>/`` (``video-references/`` without a project;
inspiration only). ``--to in`` stores it as footage in ``in/<P>/`` and requires a project
(``--project`` or the job's) and ``--confirm-rights``: the user confirms they own or are
licensed to use it. A ``<file>.source.json`` sidecar records the origin and flags that platform downloads may
contain a platform watermark. Uses the yt_dlp module, else the ``yt-dlp`` binary; installs
nothing.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import agents
import locks
import wf_common as wc

FORMAT = "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b"
OUTTMPL = "%(title).80B [%(id)s].%(ext)s"


def resolve_destination(to: str, confirm_rights: bool, project: str | None = None,
                        workspace: wc.Workspace | None = None) -> Path:
    ws = workspace or wc.current_workspace()
    if to == "references":
        return ws.project_dir("video-references", project) if project else ws.dir("video-references")
    if to == "in":
        if not confirm_rights:
            raise wc.WorkflowError("--to in stores the download as footage for the edit: pass "
                                   "--confirm-rights only if the user owns or is licensed to use it")
        if not project:
            raise wc.WorkflowError("--to in needs a project (--project P or --job): files loose at the "
                                   "in/ root belong to no project")
        return ws.project_dir("in", project)
    raise wc.WorkflowError(f"unknown destination '{to}' (references|in)")


def ytdlp_options(dest: Path, ffmpeg: str | None) -> dict:
    opts: dict[str, Any] = {"format": FORMAT, "merge_output_format": "mp4", "noplaylist": True,
                            "overwrites": False, "outtmpl": str(Path(dest) / OUTTMPL)}
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
    return opts


def ytdlp_cli_args(binary: str, url: str, dest: Path, ffmpeg: str | None) -> list[str]:
    args = [binary, "--no-playlist", "--no-overwrites", "-f", FORMAT, "--merge-output-format", "mp4",
            "-o", str(Path(dest) / OUTTMPL), "--print", "after_move:%()j"]
    if ffmpeg:
        args += ["--ffmpeg-location", ffmpeg]
    return args + [url]


def build_sidecar(info: dict, url: str, destination: str, fetched_at: str,
                  rights_confirmed: bool = False) -> dict:
    side = {
        "url": url, "webpage_url": info.get("webpage_url"), "title": info.get("title"),
        "uploader": info.get("uploader"), "upload_date": info.get("upload_date"),
        "id": info.get("id"), "extractor": info.get("extractor"), "duration": info.get("duration"),
        "fetched_at": fetched_at, "destination": destination,
        "may_contain_platform_watermark": True,
        "usable_as_footage": destination == "in" and rights_confirmed,
    }
    if rights_confirmed:
        side["rights_confirmed_by_user"] = True
    return side


def _downloaded_path(info: dict) -> Path | None:
    for d in info.get("requested_downloads") or []:
        if d.get("filepath"):
            return Path(d["filepath"])
    return Path(info["filepath"]) if info.get("filepath") else None


def download(url: str, dest: Path) -> dict:
    """Run yt-dlp (module or binary); returns its info dict. Raises MissingDependency."""
    dest.mkdir(parents=True, exist_ok=True)
    ffmpeg = wc.find_ffmpeg()
    if importlib.util.find_spec("yt_dlp"):
        import yt_dlp  # type: ignore

        with yt_dlp.YoutubeDL(ytdlp_options(dest, ffmpeg)) as ydl:
            return ydl.sanitize_info(ydl.extract_info(url, download=True))
    binary = shutil.which("yt-dlp")
    if not binary:
        raise wc.MissingDependency(
            "yt-dlp", f"Install it ({wc.UV_HINT}) or run once without installing: "
                      f"uvx yt-dlp -f '{FORMAT}' -o '{dest}/{OUTTMPL}' '{url}'")
    proc = wc.run(ytdlp_cli_args(binary, url, dest, ffmpeg))
    if proc.returncode != 0:
        raise wc.WorkflowError(f"yt-dlp failed: {proc.stderr.strip()[-600:]}")
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("{")]
    return json.loads(lines[-1]) if lines else {}


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("fetch", help="download a video by URL (reference by default)",
                              description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("url")
    p.add_argument("--to", choices=["references", "in"], default="references")
    p.add_argument("--project", help="project folder: video-references/<P>/ or in/<P>/")
    p.add_argument("--job", help="record the download in this job (and add it to inputs with --to in)")
    p.add_argument("--confirm-rights", action="store_true",
                   help="the user owns / is licensed to use this footage (required with --to in)")
    p.set_defaults(func=run)
    return p


def run(args: argparse.Namespace) -> int:
    job_path = wc.resolve_job(args.job) if args.job else None
    job = agents.authorize(job_path) if job_path else {}
    project = wc.slugify(args.project) if args.project else job.get("project")
    dest = resolve_destination(args.to, args.confirm_rights, project)
    with locks.download(args.url, dest):
        info = download(args.url, dest)
        path = _downloaded_path(info)
        if not path or not path.exists():
            raise wc.WorkflowError("download finished but the output file could not be located")
        sidecar = path.with_name(path.name + ".source.json")
        wc.write_json_atomic(sidecar, build_sidecar(info, args.url, args.to, wc.now_iso(), args.confirm_rights))
    print(f"Downloaded {wc.rel(path)}\n  sidecar {wc.rel(sidecar)}")
    if args.to == "references":
        print("  reference only: may contain a platform watermark; do not use it as footage.")
    if job_path:
        def fetched(current: dict) -> None:
            if args.to == "in" and wc.rel(path) not in current.setdefault("inputs", []):
                current["inputs"].append(wc.rel(path))
            wc.add_history(current, "fetched", url=args.url, file=wc.rel(path), destination=args.to)

        agents.update_own_job(job_path, fetched)  # the owner may have changed during the download
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "fetch"))
