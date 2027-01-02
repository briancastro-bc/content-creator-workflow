"""Quality gate for a deliverable.

    wf.py qa <video> [--job <job>] [--expect 4k|2k|1080p] [--project-dir <dir>]

Checks 9:16 aspect, size on the ladder (>= 1080x1920), fps, codec (h264/hevc), yuv420p,
48 kHz audio, loudness (-14 LUFS ± tolerance, true peak <= -1 dBTP) and the duration
against the brief; saves a contact sheet with safe-zone guides. The watermark guard (rules,
no ML) fails on watermark/logo/editing-tool branding in job.json/edit.json overlays or text
(unless listed in job.json ``approved_overlays``) and on footage taken from
video-references/ (unless listed in ``cleared_references``); it warns on editor metadata tags.

``--project-dir``, for a video rendered whole from a HyperFrames project: also checks that the project has not
changed since that render, and that the file lasts, looks and sounds like it. It finds an old version, and a
render that broke: frozen, black or foreign frames, something that is not drawn or has another colour, a sound
missing, cut or late. When the picture is not the same it leaves the worst moments side by side in a JPG.

Writes ``<stem>.qa.json`` (in jobs/<job>/work/qa/ with --job, else beside the video).
Exit codes: 0 pass, 1 any failure, 2 incomplete (a check could not run, e.g. no ffmpeg),
3 refused (--job belongs to another agent or is busy).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

import agents
import frames
import hyperframes
import levels
import wf_common as wc

FPS_TOLERANCE = 0.01
CODECS = {"h264", "hevc"}
# Terms that mark a watermark or editing-tool branding inside overlays.
OVERLAY_TERMS = ["watermark", "marca de agua", "marca_de_agua", "marca-de-agua", "marcadeagua", "capcut",
                 "tiktok", "inshot", "kinemaster", "made with", "made_with", "made-with", "madewith",
                 "hecho con", "logo"]
# In on-screen text a platform name can be legitimate speech ("follow me on TikTok"), a tool tag is not.
TEXT_TERMS = ["watermark", "marca de agua", "made with", "hecho con", "capcut", "inshot", "kinemaster"]
TEXT_KEYS = {"text", "title", "label", "caption", "subtitle", "cta"}
WATERMARK_KEYS = ("watermark", "marca_de_agua", "marca de agua", "marcadeagua")
MAX_GAP = 5  # % that a cell of the picture may differ from the project (see frames.py)
CANNOT_RUN = (wc.WorkflowError, OSError)  # what could not be checked is a skip: incomplete, and the rest goes on
METADATA_TOOLS = ["capcut", "tiktok", "inshot", "kinemaster", "made with", "vn video", "splice", "videoleap"]


def _check(cid: str, status: str, detail: str) -> dict:
    return {"id": cid, "status": status, "detail": detail}


# --------------------------------------------------------------- media rules (pure)


def check_aspect(w: int, h: int) -> dict:
    ok = abs(w * 16 - h * 9) <= max(w, h) * 0.002
    return _check("aspect", "pass" if ok else "fail", f"{w}x{h} {'is' if ok else 'is not'} 9:16")


def check_ladder(w: int, h: int, rungs: list[dict], preview: bool = False) -> dict:
    sizes = {(r["width"], r["height"]): r["name"] for r in rungs}
    if (w, h) in sizes:
        return _check("ladder", "pass", f"rung {sizes[(w, h)]}")
    if preview:
        return _check("ladder", "warn", f"{w}x{h} preview (not a deliverable)")
    return _check("ladder", "fail", f"{w}x{h} is not a ladder rung (minimum 1080x1920)")


def check_expect(w: int, h: int, rungs: list[dict], expect: str) -> dict:
    want = next((r for r in rungs if r["name"] == expect), None)
    if want is None:
        return _check("expect", "fail", f"unknown rung '{expect}'")
    ok = (w, h) == (want["width"], want["height"])
    return _check("expect", "pass" if ok else "fail", f"expected {expect} {want['width']}x{want['height']}, got {w}x{h}")


def check_fps(fps: float | None, expected: float) -> dict:
    ok = fps is not None and abs(fps - expected) <= FPS_TOLERANCE
    return _check("fps", "pass" if ok else "fail", f"{fps} fps (expected {expected})")


def check_codec(codec: str | None) -> dict:
    return _check("codec", "pass" if codec in CODECS else "fail", f"video codec {codec}")


def check_pix_fmt(pix_fmt: str | None) -> dict:
    return _check("pix_fmt", "pass" if pix_fmt == "yuv420p" else "fail", f"pixel format {pix_fmt}")


def check_audio(has_audio: bool, sample_rate: int | None) -> dict:
    if not has_audio:
        return _check("audio", "fail", "no audio track")
    ok = sample_rate == 48000
    return _check("audio", "pass" if ok else "fail", f"audio {sample_rate} Hz (expected 48000)")


def check_duration(duration: float | None, duration_range: dict | None) -> dict:
    if not duration_range or duration is None:
        return _check("duration", "skip", "no duration range in the brief")
    lo, hi = duration_range["min"], duration_range["max"]
    ok = lo <= duration <= hi
    return _check("duration", "pass" if ok else "warn", f"{duration:.1f} s (brief {lo}-{hi} s)")


def parse_ebur128(stderr: str) -> dict | None:
    """Integrated loudness, LRA and true peak from the ebur128 summary (pure)."""
    idx = stderr.rfind("Summary:")
    if idx < 0:
        return None
    summary = stderr[idx:]
    i = re.search(r"I:\s*(-?[\d.]+) LUFS", summary)
    lra = re.search(r"LRA:\s*(-?[\d.]+) LU", summary)
    peak = re.search(r"Peak:\s*(-?[\d.]+|-inf) dBFS", summary)
    if not i:
        return None
    return {"integrated": float(i.group(1)), "lra": float(lra.group(1)) if lra else None,
            "true_peak": float(peak.group(1)) if peak and peak.group(1) != "-inf" else None}


def check_loudness(measured: dict | None, cfg: dict) -> list[dict]:
    if not measured:
        return [_check("loudness_integrated", "skip", "loudness not measured"),
                _check("true_peak", "skip", "true peak not measured")]
    target, tol, ceiling = cfg["integrated_lufs"], cfg["tolerance_lu"], cfg["true_peak_dbtp"]
    lufs = measured["integrated"]
    ok = abs(lufs - target) <= tol + 1e-9
    out = [_check("loudness_integrated", "pass" if ok else "fail", f"{lufs} LUFS (target {target} ± {tol})")]
    peak = measured.get("true_peak")
    if peak is None:
        out.append(_check("true_peak", "skip", "true peak not reported"))
    else:
        out.append(_check("true_peak", "pass" if peak <= ceiling + 1e-9 else "fail",
                          f"{peak} dBTP (max {ceiling})"))
    return out


def evaluate_media(info: dict | None, config: dict, expect: str | None = None, loudness: dict | None = None,
                   preview: bool = False, duration_range: dict | None = None) -> list[dict]:
    """Every media check for a probed file; ``info=None`` yields skipped checks (pure)."""
    if info is None or not info.get("width"):
        return [_check(cid, "skip", "probe unavailable (ffprobe/ffmpeg missing)")
                for cid in ("aspect", "ladder", "fps", "codec", "pix_fmt", "audio")] + check_loudness(None, config["loudness"])
    w, h = int(info["width"]), int(info["height"])
    rungs = wc.ladder(config)
    checks = [check_aspect(w, h), check_ladder(w, h, rungs, preview)]
    if expect:
        checks.append(check_expect(w, h, rungs, expect))
    checks += [check_fps(info.get("fps"), config["canvas"]["fps"]), check_codec(info.get("video_codec")),
               check_pix_fmt(info.get("pix_fmt")), check_audio(info.get("has_audio"), info.get("sample_rate"))]
    if info.get("has_audio"):
        checks += check_loudness(loudness, config["loudness"])
    checks.append(check_duration(info.get("duration"), duration_range))
    return checks


def check_same_version(delivery: dict, project: str, digest: str) -> dict:
    """Is this the project that the file was rendered from? ``delivery``: what ``render`` wrote down ({}: nothing)."""
    if not delivery.get("digest"):
        return _check("same_version", "warn", "nothing says which version of the project this file is (`render --engine "
                                              "hyperframes` writes it down): a change of colour or of something small can "
                                              "go unnoticed")
    if delivery["digest"] == digest:
        return _check("same_version", "pass", "index.html and the files that it names have not changed since this render")
    if delivery["project"] == project:
        return _check("same_version", "fail", "the project changed after this render: render it again")
    return _check("same_version", "fail", f"this file was rendered from {delivery['project']}, and {project} is not equal to "
                                          "it: compare it with that one, or render again")


def check_same_picture(gaps: list[frames.Gap], sheet: str | None = None) -> dict:
    """``sheet``: where the worst moments are drawn."""
    worst = max(gaps, key=lambda gap: gap.percent)
    most = f"{worst.percent:.1f} % at {worst.second:.2f} s, around x {worst.x} y {worst.y} of 1080x1920"
    bad = [f"{gap.second:.2f}" for gap in gaps if gap.percent > MAX_GAP]
    if not bad:
        return _check("same_picture", "pass", f"{len(gaps)} moments like the project (the most different, {most})")
    times = ", ".join(bad[:8]) + (f" and {len(bad) - 8} more" if len(bad) > 8 else "")
    look = f". Look at {sheet}: above, the file; below, the project" if sheet else ""
    return _check("same_picture", "fail", f"the picture is not the one of the project at {times} s (the most different, {most}; "
                                          f"{MAX_GAP} % allowed): render it again, and if it comes back something in the "
                                          f"project is not drawn the same twice{look}")


def check_same_sound(ranges: list[tuple[float, float]]) -> dict:
    if not ranges:
        return _check("same_sound", "pass", "the sound of the project, from start to end")
    where = ", ".join(f"{a:.2f}-{b:.2f}" for a, b in ranges[:6]) + (f" and {len(ranges) - 6} more" if len(ranges) > 6 else "")
    return _check("same_sound", "fail", f"it does not sound like the project at {where} s: something is missing, late "
                                        "or added, or the file is another version")


def check_same_duration(video: float, project: float, measured: bool = True) -> dict:
    """``measured``: the length of the project is the one of its mix, and not the one that its page declares."""
    if abs(video - project) <= 0.1:
        return _check("same_duration", "pass", f"{video:.2f} s, like the project")
    return _check("same_duration", "fail" if measured else "warn", f"{video:.2f} s, and the project {project:.2f} s" + (
        "" if measured else " (what its page declares)"))


def print_checks(checks: list[dict]) -> tuple[str, int]:
    """Print one line per check; the overall status and its exit code."""
    for c in checks:
        print(f"[{c['status'].upper():<4}] {c['id']:<20} {c['detail']}")
    status = overall(checks)
    return status, {"pass": 0, "fail": 1}.get(status, 2)


def overall(checks: list[dict]) -> str:
    """fail if any check failed; incomplete if a required check could not run; else pass."""
    if any(c["status"] == "fail" for c in checks):
        return "fail"
    # A missing brief duration range is informational, not an unverified requirement.
    if any(c["status"] == "skip" and c.get("id") != "duration" for c in checks):
        return "incomplete"
    return "pass"


# ------------------------------------------------------------ watermark guard (pure)


def _has_term(value: str, terms: list[str]) -> str | None:
    low = value.lower()
    return next((t for t in terms if t in low), None)


def _walk(obj: Any, path: str = "") -> Any:
    """Yield (path, key, value) for every dict entry, recursively."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield f"{path}.{k}" if path else str(k), str(k), v
            yield from _walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk(v, f"{path}[{i}]")


def _overlay_findings(overlays: Any, approved: set[str], where: str) -> list[str]:
    out = []
    for i, ov in enumerate(overlays if isinstance(overlays, list) else []):
        if not isinstance(ov, dict):
            continue
        ident = {str(ov.get("file", "")), str(ov.get("id", ""))} - {""}
        if ident & approved:
            continue
        blob = " ".join([*map(str, ov.keys()), *(str(v) for v in ov.values() if isinstance(v, (str, int, float)))])
        term = _has_term(blob, OVERLAY_TERMS)
        if term:
            label = ov.get("file") or ov.get("text") or ov.get("id") or f"#{i}"
            out.append(f"{where}[{i}] '{label}' looks like a watermark/branding ('{term}'); "
                       "remove it or list it in job.json approved_overlays")
    return out


def _enables_watermark(value: Any) -> bool:
    """Anything truthy, except exactly ``{"allowed": false}``: the flag every job's config snapshot carries."""
    disabled = isinstance(value, dict) and set(value) == {"allowed"} and value["allowed"] is False
    return bool(value) and not disabled


def watermark_findings(edit: dict, job: dict) -> list[str]:
    """Failures for watermarks / editing-tool branding in the edit or job."""
    findings: list[str] = []
    if _enables_watermark(job.get("watermark")):
        findings.append("job.json watermark is enabled: watermarks are never allowed")
    approved = {str(x) for x in job.get("approved_overlays") or []}
    findings += _overlay_findings(edit.get("overlays"), approved, "edit.overlays")
    findings += _overlay_findings(job.get("overlays"), approved, "job.overlays")
    for source, name in ((edit, "edit"), (job, "job")):
        for path, key, value in _walk(source):
            if name == "job" and path == "watermark":
                continue  # top-level job flag handled above
            if key.lower() in WATERMARK_KEYS and _enables_watermark(value):
                findings.append(f"{name}.{path} enables a watermark")
    fixes = (edit.get("captions") or {}).get("fixes") or {}
    texts = [(f"edit.captions.fixes.{k}", v) for k, v in fixes.items() if isinstance(v, str)]
    texts += [(f"edit.{p}", v) for p, k, v in _walk(edit) if k.lower() in TEXT_KEYS and isinstance(v, str)]
    for where, text in texts:
        term = _has_term(text, TEXT_TERMS)
        if term:
            findings.append(f"{where} '{text}' contains tool/watermark text ('{term}')")
    return findings


def _edit_media_paths(edit: dict) -> list[str]:
    paths = [v for v in (edit.get("sources") or {}).values() if isinstance(v, str)]
    for key in ("overlays", "sfx"):
        paths += [i["file"] for i in edit.get(key) or [] if isinstance(i, dict) and isinstance(i.get("file"), str)]
    music = edit.get("music")
    if isinstance(music, dict) and isinstance(music.get("file"), str):
        paths.append(music["file"])
    return paths


def reference_findings(edit: dict, job: dict, edit_base: Path,
                       root: Path | None = None) -> tuple[list[str], list[str]]:
    """(failures, warnings) for edit media taken from the reference folders (any project sub-folder)."""
    root = Path(root or wc.current_workspace().root).resolve()
    cleared = {str(x) for x in job.get("cleared_references") or []}
    fails, warns = [], []
    for raw in _edit_media_paths(edit):
        p = Path(raw)
        resolved = (p if p.is_absolute() else Path(edit_base) / p).resolve()
        try:
            relp = resolved.relative_to(root).as_posix()
        except ValueError:
            continue
        if relp in cleared:
            continue
        if relp.startswith("video-references/"):
            fails.append(f"{relp} comes from video-references/ (may carry a platform watermark); "
                         "references are not footage unless listed in job.json cleared_references")
        elif relp.startswith("frame-references/"):
            warns.append(f"{relp} comes from frame-references/: make sure it has no watermark, "
                         "then list it in cleared_references")
    return fails, warns


def metadata_findings(tags: dict) -> list[str]:
    out = []
    for key, value in (tags or {}).items():
        term = _has_term(str(value), METADATA_TOOLS)
        if term:
            out.append(f"metadata {key}='{value}' mentions '{term}': the delivery encode strips metadata; "
                       "check the source was not exported with a tool watermark")
    return out


# ------------------------------------------------------------------------- I/O + CLI


def measure_loudness(video: Path) -> dict | None:
    ffmpeg = wc.find_ffmpeg()
    if not ffmpeg:
        return None
    proc = wc.run([ffmpeg, "-hide_banner", "-nostats", "-i", str(video), "-vn",
                   "-af", "ebur128=peak=true", "-f", "null", "-"])
    return parse_ebur128(proc.stderr)


def compare_picture(video: Path, copy: Path, sheet: Path | None) -> dict:
    """The video against the pictures of its project. ``copy``: a clone of it; ``sheet``: where to draw the worst moments."""
    changed = frames.changes(video)
    chosen = frames.pick(changed)
    seconds = [changed[i][0] for i in chosen]
    photos = hyperframes.photos(copy, seconds, copy.parent / "photos")
    gaps = frames.gaps(video, chosen, seconds, photos)
    worst = sorted(range(len(gaps)), key=lambda i: -gaps[i].percent)[:frames.SHEET_MOMENTS]
    if sheet:
        sheet.unlink(missing_ok=True)  # the one of another run
        if gaps[worst[0]].percent > MAX_GAP:
            frames.sheet(video, chosen, worst, photos, sheet)
    return check_same_picture(gaps, wc.rel(sheet) if sheet else None)


def compare_sound(video: Path, copy: Path, info: dict) -> list[dict]:
    """The length and the sound of the video against the mix of its project."""
    mix = hyperframes.export_mix(copy, copy.parent / "mix.m4a")
    length = (wc.probe(mix) or {}).get("duration") if mix else hyperframes.duration(copy)
    checks = [check_same_duration(info["duration"], length, measured=bool(mix))] if length else []
    if mix and info.get("has_audio"):
        return [*checks, check_same_sound(levels.compare(mix, video))]
    if mix or info.get("has_audio"):
        which = ("the project", "the file") if mix else ("the file", "the project")
        checks.append(_check("same_sound", "fail", "{} has sound and {} has none".format(*which)))
    return checks


def compare_with_project(video: Path, project: Path, info: dict, work: Path, sheet: Path | None = None) -> list[dict]:
    """Does the file look, last and sound like the HyperFrames project? ``work``: a folder for a copy of it."""
    if not info.get("duration"):
        why = "the file cannot be read as a video" if info else "probe unavailable (ffprobe/ffmpeg missing)"
        return [_check(cid, "skip", why) for cid in ("same_picture", "same_duration", "same_sound")]
    wc.log("comparing the file with the project")
    checks = []
    try:
        with hyperframes.clone(project, work) as copy:
            for cid, compare in (("same_picture", lambda: [compare_picture(video, copy, sheet)]),
                                 ("same_sound", lambda: compare_sound(video, copy, info))):
                try:
                    checks += compare()
                except CANNOT_RUN as exc:
                    checks.append(_check(cid, "skip", str(exc)))
    except CANNOT_RUN as exc:  # there is no copy to look at
        checks += [_check(cid, "skip", str(exc)) for cid in ("same_picture", "same_sound")]
    return checks


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("qa", help="quality gate + watermark guard for a video", description=__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("video", type=Path)
    p.add_argument("--job", help="job whose job.json/edit.json are checked by the watermark guard")
    p.add_argument("--expect", help="rung the video must match (4k|2k|1080p)")
    p.add_argument("--project-dir", type=Path, help="HyperFrames project that the file must look and sound like")
    p.set_defaults(func=run)
    return p


def run(args: argparse.Namespace) -> int:
    video = args.video.resolve()
    if not video.exists():
        raise wc.WorkflowError(f"video not found: {args.video}")
    if args.project_dir:
        args.project_dir = hyperframes.project_dir(args.project_dir)
    job_path = wc.resolve_job(args.job) if args.job else None
    with agents.operation(job_path, "qa") if job_path else contextlib.nullcontext({}) as job:
        return _check_video(args, video, job_path, job)


def _foreign_job(video: Path) -> str | None:
    """``<job> of agent '<owner>'`` when ``video`` is a deliverable of a job the caller may not change."""
    agent, name = wc.current_agent(), wc.rel(video)
    for path in wc.list_job_dirs():
        job = wc.peek_job(path)
        if agents.access(job, agent) == "refuse" and any(
                h.get("event") == "delivered" and h.get("file") == name for h in job.get("history") or []):
            return f"{wc.job_ref(path)} of agent '{wc.job_owner(job)}'"
    return None


def delivery_of(video: Path) -> dict:
    """What ``render`` wrote down the last time that it delivered a file with this name ({}: no job did)."""
    name = wc.rel(video)
    found = [h for path in wc.list_job_dirs() for h in wc.peek_job(path).get("history") or []
             if h.get("event") == "delivered" and h.get("file") == name]
    return sorted(found, key=lambda h: h.get("at") or "")[-1] if found else {}


def _check_video(args: argparse.Namespace, video: Path, job_path: Path | None, job: dict) -> int:
    ws = wc.current_workspace()
    if job_path:
        config, sources, warnings = wc.job_config(job, ws)
    else:  # a deliverable in out/<project>/… is checked against its project's config
        config, sources, warnings = wc.load_effective_config(wc.project_from_path(video, ws), workspace=ws)
    for w in warnings:
        wc.warn(w)
    edit_path = job_path / "edit.json" if job_path else None
    edit = (wc.read_json_object(edit_path) if edit_path else None) or {}
    preview = video.stem.endswith("_preview")
    info = wc.probe(video)
    loud = measure_loudness(video) if info and info.get("has_audio") else None
    checks = evaluate_media(info, config, args.expect, loud, preview,
                            (job.get("brief") or {}).get("duration_range"))
    foreign = None if job_path else _foreign_job(video)
    report_dir = job_path / "work" / "qa" if job_path else video.parent
    project, delivery = wc.rel(args.project_dir) if args.project_dir else None, delivery_of(video)
    if project:
        try:
            checks.append(check_same_version(delivery, project, hyperframes.digest(args.project_dir)))
        except CANNOT_RUN as exc:
            checks.append(_check("same_version", "skip", f"the project cannot be read: {exc}"))
        with tempfile.TemporaryDirectory() as tmp:
            checks += compare_with_project(video, args.project_dir, info or {}, job_path / "work" if job_path else Path(tmp),
                                           None if foreign else report_dir / f"{video.stem}_vs_project.jpg")
    elif delivery.get("project"):
        checks.append(_check("same_version", "warn", f"not compared with its project: add --project-dir {delivery['project']}"))
    for f in watermark_findings(edit, job):
        checks.append(_check("watermark_guard", "fail", f))
    fails, warns = reference_findings(edit, job, edit_path.parent if edit_path else video.parent, ws.root)
    checks += [_check("reference_footage", "fail", f) for f in fails]
    checks += [_check("reference_footage", "warn", w) for w in warns]
    checks += [_check("metadata", "warn", m) for m in metadata_findings((info or {}).get("tags") or {})]
    if not any(c["id"] in ("watermark_guard", "reference_footage") for c in checks):
        checks.append(_check("watermark_guard", "pass", "no watermark/branding rules triggered"
                             + ("" if job_path else " (no --job: only metadata checked)")))
    status, exit_code = print_checks(checks)
    if foreign:
        print(f"\nQA {status.upper()} (report not written: the deliverable belongs to job {foreign})")
        return exit_code
    sheet = wc.make_contact_sheet(video, report_dir / f"{video.stem}_safezone.jpg",
                                  (info or {}).get("duration"), safe_zone=config["safe_zone"]) if info else None
    report = {"video": wc.rel(video), "project": project, "checked_at": wc.now_iso(), "status": status, "probe": info,
              "loudness": loud, "contact_sheet": wc.rel(sheet) if sheet else None, "checks": checks,
              "config_sources": sources}
    report_path = report_dir / f"{video.stem}.qa.json"
    wc.write_json_atomic(report_path, report)
    print(f"\nQA {status.upper()} → {wc.rel(report_path)}")
    if job_path:
        def checked(current: dict) -> None:
            current["status"] = f"qa_{status}"
            wc.add_history(current, "qa", video=wc.rel(video), status=status, **({"project": project} if project else {}))

        agents.update_job(job_path, checked)
    return exit_code


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "qa"))
