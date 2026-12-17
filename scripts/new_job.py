"""Create a job: the working folder of one edit, under ``jobs/<YYYYMMDD>-<slug>/``.

    wf.py new "<title>" [--inputs in/a.mp4 ...] [--niche datos-curiosos] [--preset random-facts]
                        [--platforms reels,tiktok,shorts] [--duration 30-45]
                        [--engine auto|ffmpeg|remotion|hyperframes] [--music none]

Writes job.json (brief, inputs, config snapshot, history), questions.json (only for the brief
fields left undefined), an empty answers.json, notes.md and the work/, renders/, assets/
subfolders. An existing job is never overwritten (suffix -2, -3…).
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

import wf_common as wc

PRESETS = [
    ("random-facts", "Fast random facts to camera, big accent keywords"),
    ("educational-tech", "Explainers / tech, chunked captions"),
    ("storytelling-lifestyle", "Vlogs and storytelling, calmer pacing"),
    ("product-ugc", "Marketing / UGC product videos"),
    ("entertainment", "Humor and entertainment"),
    ("podcast", "Podcast clips, two-speaker captions"),
]
NICHES = [
    ("datos-curiosos", "Random facts / curiosities"),
    ("motion-graphics", "Motion-graphics driven video"),
    ("vlog", "Vlog / day in the life"),
    ("marketing", "Marketing, product or service promotion"),
    ("educational", "Tutorials and explainers"),
]
ENGINES = [
    ("auto", "Let the agent pick per the brief (recommended)"),
    ("ffmpeg", "content-creator-video-editor skill (ffmpeg, captions, cuts)"),
    ("remotion", "Remotion (React) for motion graphics"),
    ("hyperframes", "HyperFrames (HTML to video) compositions"),
]
PLATFORMS = [("reels", "Instagram Reels"), ("tiktok", "TikTok"), ("shorts", "YouTube Shorts")]
DURATIONS = [("15-30", "Very short, high retention"), ("30-45", "Standard short"),
             ("45-60", "Long short"), ("60-90", "Extended (Reels/TikTok only)")]
MUSIC = [("none", "No music"), ("user-file", "I will put a music file in the job assets/"),
         ("royalty-free", "Agent proposes royalty-free music for my approval"),
         ("original-audio", "Keep only the original audio")]
BRIEF_KEYS = ("niche", "preset", "platforms", "duration", "engine", "music", "fonts")


def parse_duration(value: str | None) -> dict | None:
    """'30-45' -> {'min': 30, 'max': 45}; '60' -> {'min': 60, 'max': 60}."""
    if not value:
        return None
    m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", str(value))
    if not m:
        raise ValueError(f"duration must look like 30-45 or 60, got '{value}'")
    lo = int(m.group(1))
    hi = int(m.group(2) or lo)
    return {"min": min(lo, hi), "max": max(lo, hi)}


def _q(qid: str, header: str, question: str, options: list[tuple[str, str]], *, multi: bool = False,
       free: bool = False, required: bool = True, context: str | None = None) -> dict:
    q = {"id": qid, "header": header, "question": question,
         "options": [{"label": label, "description": desc} for label, desc in options],
         "multi_select": multi, "allow_free_text": free, "required": required}
    if context:
        q["context"] = context
    return q


def initial_questions(brief: dict, font_files: list[str]) -> list[dict]:
    """Questions for brief fields left undefined (pure)."""
    out: list[dict] = []
    if not brief.get("niche"):
        out.append(_q("niche", "Niche", "What niche is this video?", NICHES, free=True))
    if not brief.get("preset"):
        out.append(_q("preset", "Style", "Which editing style preset should be used?", PRESETS,
                      context="Presets of the content-creator-video-editor skill (captions, pacing)."))
    if not brief.get("duration"):
        out.append(_q("duration", "Duration", "Target duration in seconds?", DURATIONS, free=True))
    if not brief.get("platforms"):
        out.append(_q("platforms", "Platforms", "Where will it be published?", PLATFORMS, multi=True))
    if not brief.get("engine"):
        out.append(_q("engine", "Engine", "Which render engine?", ENGINES, required=False))
    if not brief.get("fonts") and font_files:
        options = [(name, "Font from fonts/") for name in font_files[:20]]
        options.append(("skill-default", "Fonts bundled with the editing skill"))
        out.append(_q("fonts", "Fonts", "Which font for captions and keywords?", options, multi=True))
    if not brief.get("music"):
        out.append(_q("music", "Music", "What music source?", MUSIC, free=True))
    return out


def _unique_job_dir(jobs_dir: Path, base: str) -> Path:
    candidate, n = jobs_dir / base, 2
    while candidate.exists():
        candidate = jobs_dir / f"{base}-{n}"
        n += 1
    return candidate


NOTES_TEMPLATE = """# {title}

Job `{job_id}` — created {created}.

## Brief

{brief}

## Decisions

- (record user answers and editorial decisions here)

## Open doubts

- Run `python scripts/wf.py questions {job_id}`; never assume an answer.
"""


def create_job(title: str, brief: dict, *, inputs: list[str] | None = None, jobs_dir: Path = wc.JOBS_DIR,
               in_dir: Path = wc.IN_DIR, fonts_dir: Path = wc.FONTS_DIR, root: Path = wc.ROOT,
               config: dict | None = None, today: str | None = None) -> Path:
    """Create the job folder and its files; returns its path."""
    config = config if config is not None else wc.load_config()
    full_brief = {k: brief.get(k) for k in BRIEF_KEYS}
    full_brief["duration_range"] = parse_duration(full_brief["duration"])
    if inputs is None:
        inputs = [wc.rel(p, root) for p in wc.list_media(in_dir, wc.VIDEO_EXTS | wc.AUDIO_EXTS | wc.IMAGE_EXTS)]
    slug = wc.slugify(title)
    job_path = _unique_job_dir(Path(jobs_dir), f"{today or date.today().strftime('%Y%m%d')}-{slug}")
    for sub in ("work", "renders", "assets"):
        (job_path / sub).mkdir(parents=True)
    created = wc.now_iso()
    job = {
        "id": job_path.name, "slug": slug, "title": title, "created_at": created, "status": "created",
        "brief": full_brief, "inputs": inputs,
        "canvas": config.get("canvas"), "resolution_ladder": config.get("resolution_ladder"),
        "watermark": False, "approved_overlays": [], "cleared_references": [], "history": [],
    }
    wc.add_history(job, "created", inputs=len(inputs))
    fonts = [p.name for p in wc.list_media(fonts_dir, {".ttf", ".otf", ".woff", ".woff2"}, recursive=True)]
    questions = initial_questions(full_brief, fonts)
    wc.save_job(job_path, job)
    wc.write_json_atomic(job_path / "questions.json", questions)
    wc.write_json_atomic(job_path / "answers.json", {})
    brief_md = "\n".join(f"- {k}: {v if v is not None else '(pending question)'}" for k, v in full_brief.items())
    (job_path / "notes.md").write_text(
        NOTES_TEMPLATE.format(title=title, job_id=job_path.name, created=created, brief=brief_md),
        encoding="utf-8")
    return job_path


# ------------------------------------------------------------------------------ CLI


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("new", help="create a job folder for one edit", description=__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("title")
    p.add_argument("--inputs", nargs="+", help="input files (default: every media file in in/)")
    p.add_argument("--niche")
    p.add_argument("--preset", help=", ".join(name for name, _ in PRESETS))
    p.add_argument("--platforms", help="comma-separated: reels,tiktok,shorts")
    p.add_argument("--duration", help="seconds range, e.g. 30-45")
    p.add_argument("--engine", choices=[name for name, _ in ENGINES])
    p.add_argument("--music", help="none | user-file | royalty-free | original-audio | free text")
    p.set_defaults(func=run)
    return p


def run(args: argparse.Namespace) -> int:
    try:
        parse_duration(args.duration)
    except ValueError as exc:
        raise wc.WorkflowError(str(exc)) from exc
    inputs = None
    if args.inputs:
        missing = [i for i in args.inputs if not (wc.ROOT / i).exists() and not Path(i).exists()]
        if missing:
            raise wc.WorkflowError(f"input(s) not found: {', '.join(missing)}")
        inputs = [wc.rel(Path(i) if Path(i).exists() else wc.ROOT / i) for i in args.inputs]
    platforms = [p.strip() for p in args.platforms.split(",") if p.strip()] if args.platforms else None
    brief = {"niche": args.niche, "preset": args.preset, "platforms": platforms,
             "duration": args.duration, "engine": args.engine, "music": args.music}
    job = create_job(args.title, brief, inputs=inputs)
    data = wc.load_job(job)
    questions = wc.read_json(job / "questions.json", default=[])
    print(f"Created job {wc.rel(job)}")
    print(f"  inputs: {len(data['inputs'])}" + ("" if data["inputs"] else " (in/ is empty: add footage)"))
    print(f"  pending questions: {len(questions)} → python scripts/wf.py questions {job.name}")
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "new"))
