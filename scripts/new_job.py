"""Create job(s): the working folder of one edit, under ``jobs/<project>/<YYYYMMDD>-<edit>/``.

    wf.py new ["<title>"] [--project P] [--edit E ...] [--each | --combine] [--variant V]
              [--inputs in/P/a.mp4 ...] [--json] [--niche datos-curiosos] [--preset random-facts]
              [--platforms reels,tiktok,shorts] [--duration 30-45]
              [--engine auto|ffmpeg|remotion|hyperframes] [--music none]

Project: --project → a path given in --inputs/--edit → the only project with inputs not yet in a
job → otherwise exit 2 with a question for the user. Edits: every folder in/<P>/<edit>/ is one
edit; loose media in in/<P>/ need --each (one edit per video) or --combine (one edit). Several
pending edit folders → exit 2 with a question. --variant makes another edit of the same input.
The job snapshots the layered config (global < project < edit) and its sources.

Writes job.json (brief, inputs, config snapshot, history), questions.json (only for the brief
fields left undefined), an empty answers.json, notes.md and the work/, renders/, assets/
subfolders. An existing job is never overwritten (suffix -2, -3…).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import projects as pj
import wf_common as wc

FONT_EXTS = {".ttf", ".otf", ".woff", ".woff2"}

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


def create_job(title: str, brief: dict, *, inputs: list[str] | None = None, jobs_dir: Path | None = None,
               in_dir: Path | None = None, fonts_dir: Path | None = None, root: Path | None = None,
               config: dict | None = None, today: str | None = None, project: str | None = None,
               edit: str | None = None, variant: str | None = None, edit_dir: str | None = None,
               config_sources: list[str] | None = None, font_files: list[str] | None = None,
               workspace: wc.Workspace | None = None) -> Path:
    """Create the job folder and its files; returns its path.

    With ``project`` the job goes to ``jobs/<project>/<YYYYMMDD>-<edit>[-N]/``; without it the
    legacy flat ``jobs/<YYYYMMDD>-<slug>/`` is used (kept for old callers).
    """
    ws = workspace or wc.current_workspace()
    root = Path(root) if root else ws.root
    config = config if config is not None else wc.load_config(ws.config_path)
    full_brief = {k: brief.get(k) for k in BRIEF_KEYS}
    full_brief["duration_range"] = parse_duration(full_brief["duration"])
    if inputs is None:
        inputs = [wc.rel(p, root) for p in wc.list_media(in_dir or ws.dir("in"), wc.VIDEO_EXTS | wc.AUDIO_EXTS | wc.IMAGE_EXTS)]
    day = today or date.today().strftime("%Y%m%d")
    if project:
        slug = edit or wc.edit_id(title)
        job_path = wc.new_job_dir(project, slug, day, ws)
    else:
        slug = wc.slugify(title)
        job_path = _unique_job_dir(Path(jobs_dir or ws.dir("jobs")), f"{day}-{slug}")
    for sub in ("work", "renders", "assets"):
        (job_path / sub).mkdir(parents=True)
    created = wc.now_iso()
    job = {
        "id": job_path.name, "slug": slug, "title": title, "created_at": created, "status": "created",
        "project": project, "edit": slug if project else None, "variant": variant, "edit_dir": edit_dir,
        "brief": full_brief, "inputs": inputs,
        "canvas": config.get("canvas"), "resolution_ladder": config.get("resolution_ladder"),
        "config_sources": config_sources or [], "effective_config": config,
        "watermark": False, "approved_overlays": [], "cleared_references": [], "history": [],
    }
    wc.add_history(job, "created", inputs=len(inputs))
    if font_files is None:
        font_files = [p.name for p in wc.list_media(fonts_dir or ws.dir("fonts"), FONT_EXTS, recursive=True)]
    questions = initial_questions(full_brief, font_files)
    wc.save_job(job_path, job)
    wc.write_json_atomic(job_path / "questions.json", questions)
    wc.write_json_atomic(job_path / "answers.json", {})
    ref = wc.job_ref(job_path, ws.dir("jobs")) if project else job_path.name
    brief_md = "\n".join(f"- {k}: {v if v is not None else '(pending question)'}" for k, v in full_brief.items())
    (job_path / "notes.md").write_text(
        NOTES_TEMPLATE.format(title=title, job_id=ref, created=created, brief=brief_md), encoding="utf-8")
    return job_path


# ------------------------------------------------------------------ edit planning


@dataclass
class Unit:
    """One edit to create a job for."""

    edit: str
    inputs: list[str]
    edit_dir: str | None = None
    title: str | None = None


class NeedsAnswers(Exception):
    """The plan is ambiguous: these questions must be answered by the user (never guessed)."""

    def __init__(self, questions: list[dict]) -> None:
        super().__init__("; ".join(q["question"] for q in questions))
        self.questions = questions


def _covers(edit: dict, inputs: list[str]) -> bool:
    return all(i.startswith(edit["folder"] + "/") for i in inputs)


def _find_edit(project: dict, name: str) -> dict:
    wanted = wc.slugify(Path(name).name)
    for e in project["edits"]:
        if e["id"] == wanted or e["folder"] == name.rstrip("/"):
            return e
    known = ", ".join(e["id"] for e in project["edits"]) or "none"
    raise wc.WorkflowError(f"edit '{name}' not found in project {project['name']} (edits: {known})")


def plan_units(project: dict, edits: list[str] | None = None, each: bool = False, combine: bool = False,
               inputs: list[str] | None = None, title: str | None = None, variant: str | None = None,
               language: str | None = "es") -> list[Unit]:
    """Pure: which edits to create for ``project`` (a ``projects.discover`` entry).

    Raises ``NeedsAnswers`` when the user must choose (loose inputs without --each/--combine,
    several pending edit folders) and WorkflowError for impossible requests.
    """
    if each and combine:
        raise wc.WorkflowError("--each and --combine are exclusive")
    if inputs:
        folder = next((e for e in project["edits"] if _covers(e, inputs)), None)
        name = title or (folder["id"] if folder else Path(inputs[0]).stem)
        return [Unit(wc.edit_id(name, variant), list(inputs), folder["folder"] if folder else None, title)]
    units = []
    for name in edits or []:
        e = _find_edit(project, name)
        units.append(Unit(wc.edit_id(e["id"], variant), e["inputs"], e["folder"]))
    loose = project["loose_inputs"]
    if (each or combine) and not loose:
        raise wc.WorkflowError(f"project {project['name']} has no loose inputs in in/{project['name']}/")
    if each:
        units += [Unit(wc.edit_id(Path(i).stem, variant), [i]) for i in loose]
    if combine:
        units.append(Unit(wc.edit_id(title or "combined", variant), list(loose), None, title))
    if units:
        if len(units) == 1 and title and not units[0].title:
            units[0].title = title
        return units
    return _default_units(project, language)


def _default_units(project: dict, language: str | None) -> list[Unit]:
    pending = set(project["pending_inputs"])
    pending_edits = [e for e in project["edits"] if pending & set(e["inputs"])]
    loose_pending = [i for i in project["loose_inputs"] if i in pending]
    if len(pending_edits) == 1 and not loose_pending:
        e = pending_edits[0]
        return [Unit(e["id"], e["inputs"], e["folder"])]
    questions = []
    if loose_pending:
        questions.append(pj.split_question(loose_pending, language))
    if len(pending_edits) > 1 or (pending_edits and loose_pending):
        questions.append(pj.edit_question(pending_edits, language))
    if not questions and project["edits"]:
        questions.append(pj.edit_question(project["edits"], language))  # every edit has a job: variant?
    if not questions:
        raise wc.WorkflowError(f"in/{project['name']}/ has no media: the user must add footage first")
    raise NeedsAnswers(questions)


# ------------------------------------------------------------------------------ CLI


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("new", help="create job(s) for the edits of a project", description=__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("title", nargs="?", help="title (default: the edit id)")
    p.add_argument("--project", help="project (in/<project>/); auto-detected when unambiguous")
    p.add_argument("--edit", action="append", help="edit folder in/<project>/<edit>/ (repeatable)")
    split = p.add_mutually_exclusive_group()
    split.add_argument("--each", action="store_true", help="one edit per loose video in in/<project>/")
    split.add_argument("--combine", action="store_true", help="one edit with every loose input")
    p.add_argument("--variant", help="another edit of the same input: edit id becomes <edit>-<variant>")
    p.add_argument("--inputs", nargs="+", help="explicit input files (inside in/<project>/)")
    p.add_argument("--json", action="store_true", help="print pending questions as JSON when ambiguous")
    p.add_argument("--niche")
    p.add_argument("--preset", help=", ".join(name for name, _ in PRESETS))
    p.add_argument("--platforms", help="comma-separated: reels,tiktok,shorts")
    p.add_argument("--duration", help="seconds range, e.g. 30-45")
    p.add_argument("--engine", choices=[name for name, _ in ENGINES])
    p.add_argument("--music", help="none | user-file | royalty-free | original-audio | free text")
    p.set_defaults(func=run)
    return p


def _rel_inputs(raw: list[str], ws: wc.Workspace) -> list[str]:
    found, missing = [], []
    for i in raw:
        p = Path(i).expanduser()
        if not p.is_absolute() and (ws.root / p).exists():
            p = ws.root / p  # relative to the workspace first, then to the cwd
        (found if p.exists() else missing).append(wc.rel(p, ws.root) if p.exists() else i)
    if missing:
        raise wc.WorkflowError(f"input(s) not found: {', '.join(missing)}")
    return found


def _ask(questions: list[dict], as_json: bool, hint: str) -> int:
    from questions import format_question  # sibling CLI module

    if as_json:
        print(json.dumps(questions, ensure_ascii=False, indent=2))
    else:
        print("The user must answer before a job can be created (never guess):")
        for n, q in enumerate(questions, 1):
            print(format_question(q, n))
    wc.eprint(hint)
    return 2


def run(args: argparse.Namespace) -> int:
    try:
        parse_duration(args.duration)
    except ValueError as exc:
        raise wc.WorkflowError(str(exc)) from exc
    ws = wc.current_workspace()
    language = wc.load_effective_config(workspace=ws)[0].get("language", "es")
    data = pj.discover(ws)
    inputs = _rel_inputs(args.inputs, ws) if args.inputs else None
    paths = (inputs or []) + [e for e in args.edit or [] if "/" in e]
    det = pj.detect_project(data, args.project, paths, ws)
    if det.project is None:
        if not det.candidates:
            extra = f" Unassigned media: {', '.join(data['unassigned_inputs'])}." if data["unassigned_inputs"] else ""
            raise wc.WorkflowError("no projects yet: the user must create in/<project>/ with the media "
                                   f"(agents never move user files).{extra}")
        return _ask([pj.project_question(det.candidates, language)], args.json,
                    "Ask the user, then rerun with --project <name>.")
    project = data["projects"][det.project]
    try:
        units = plan_units(project, args.edit, args.each, args.combine, inputs, args.title, args.variant, language)
    except NeedsAnswers as exc:
        return _ask(exc.questions, args.json,
                    "Ask the user, then rerun with --edit <id> (repeatable) and/or --each | --combine.")
    platforms = [p.strip() for p in args.platforms.split(",") if p.strip()] if args.platforms else None
    brief = {"niche": args.niche, "preset": args.preset, "platforms": platforms,
             "duration": args.duration, "engine": args.engine, "music": args.music}
    fonts = [a["name"] for a in wc.resolve_assets("fonts", det.project, FONT_EXTS, ws)]
    print(f"Project {det.project} ({det.reason})")
    for unit in units:
        config, sources, warnings = wc.load_effective_config(det.project, unit.edit_dir, workspace=ws)
        for w in warnings:
            wc.warn(w)
        job = create_job(unit.title or unit.edit, brief, inputs=unit.inputs, config=config, project=det.project,
                         edit=unit.edit, variant=wc.slugify(args.variant) if args.variant else None,
                         edit_dir=unit.edit_dir, config_sources=sources, font_files=fonts, workspace=ws)
        ref = wc.job_ref(job, ws.dir("jobs"))
        pending = wc.read_json(job / "questions.json", default=[])
        print(f"Created job {wc.rel(job, ws.root)}  ({len(unit.inputs)} input(s), config: {' < '.join(sources)})")
        print(f"  pending questions: {len(pending)} → python scripts/wf.py questions {ref}")
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "new"))
