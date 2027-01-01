"""Create job(s): the working folder of one edit, under ``jobs/<project>/<YYYYMMDD>-<edit>-<uid>/``.

    wf.py new ["<title>"] [--project P] [--edit E ...] [--each | --combine | --no-footage] [--variant V]
              [--again] [--inputs in/P/a.mp4 ...] [--json] [--niche datos-curiosos] [--preset random-facts]
              [--platforms reels,tiktok,shorts] [--duration 30-45]
              [--engine auto|ffmpeg|remotion|hyperframes] [--music none]

Project: --project → a path given in --inputs/--edit → the only project with inputs not yet in a
job → otherwise exit 2 with a question for the user. Edits: every folder in/<P>/<edit>/ is one
edit; loose media in in/<P>/ need --each (one edit per video) or --combine (one edit). Several
pending edit folders → exit 2 with a question. --variant makes another edit of the same input.
--no-footage creates the job of a video made from scratch (motion graphics, voice-over): it needs
"<title>" and --project, and has no inputs.
If the edit already has an active job (of any agent) → exit 2 with a question; --again creates one
more anyway. The job snapshots the layered config (global < project < edit) and its sources.

Writes job.json (brief, inputs, config snapshot, history), questions.json (only for the brief
fields left undefined), an empty answers.json, notes.md and the work/, renders/, assets/
subfolders. Every job gets a random uid, which alone identifies it (``wf.py render k7m2xq``), and
belongs to the agent that creates it; several agents can run ``new`` at the same time. --json prints
``{"project", "agent", "jobs": [{"ref", "uid", "path", "agent", "edit", "pending_questions"}]}``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable

import identity
import locks
import projects as pj
import training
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


def initial_questions(brief: dict, font_files: list[str], footage: bool = True) -> list[dict]:
    """Questions for brief fields left undefined (pure); without footage, none about editing a recording."""
    out: list[dict] = []
    if not brief.get("niche"):
        out.append(_q("niche", "Niche", "What niche is this video?", NICHES, free=True))
    if footage and not brief.get("preset"):
        out.append(_q("preset", "Style", "Which editing style preset should be used?", PRESETS,
                      context="Presets of the content-creator-video-editor skill (captions, pacing)."))
    if not brief.get("duration"):
        out.append(_q("duration", "Duration", "Target duration in seconds?", DURATIONS, free=True))
    if not brief.get("platforms"):
        out.append(_q("platforms", "Platforms", "Where will it be published?", PLATFORMS, multi=True))
    if not brief.get("engine"):
        engines = [e for e in ENGINES if footage or e[0] != "ffmpeg"]
        out.append(_q("engine", "Engine", "Which render engine?", engines, required=False))
    if not brief.get("fonts") and font_files:
        options = [(name, "Font from fonts/") for name in font_files[:20]]
        options.append(("skill-default", "Fonts bundled with the editing skill"))
        out.append(_q("fonts", "Fonts", "Which font for captions and keywords?", options, multi=True))
    if not brief.get("music"):
        music = [m for m in MUSIC if footage or m[0] != "original-audio"]
        out.append(_q("music", "Music", "What music source?", music, free=True))
    return out


NOTES_TEMPLATE = """# {title}

Job `{job_id}` — uid `{uid}`, agent `{agent}`, created {created}.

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
               footage: bool = True, workspace: wc.Workspace | None = None) -> Path:
    """Create the job folder and its files; returns its path.

    With ``project`` the job goes to ``jobs/<project>/<YYYYMMDD>-<edit>-<uid>/``; without it the
    legacy flat ``jobs/<YYYYMMDD>-<slug>-<uid>/`` is used (kept for old callers). ``job.json`` is
    written last, so other agents never see a half-created job.
    """
    ws = workspace or wc.current_workspace()
    root = Path(root) if root else ws.root
    config = config if config is not None else wc.load_config(ws.config_path)
    full_brief = {k: brief.get(k) for k in BRIEF_KEYS}
    full_brief["duration_range"] = parse_duration(full_brief["duration"])
    if inputs is None:
        inputs = [wc.rel(p, root) for p in wc.list_media(in_dir or ws.dir("in"), wc.VIDEO_EXTS | wc.AUDIO_EXTS | wc.IMAGE_EXTS)]
    day = today or date.today().strftime("%Y%m%d")
    slug = (edit or wc.edit_id(title)) if project else wc.slugify(title)
    if font_files is None:
        font_files = [p.name for p in wc.list_media(fonts_dir or ws.dir("fonts"), FONT_EXTS, recursive=True)]
    questions = initial_questions(full_brief, font_files, footage)
    agent, created = wc.current_agent(), wc.now_iso()
    owner = {"id": agent.id, "provider": agent.provider, "claimed_at": created} if agent.id else None
    brief_md = "\n".join(f"- {k}: {v if v is not None else '(pending question)'}" for k, v in full_brief.items()
                         if footage or k != "preset" or v is not None)
    job_path, uid = wc.claim_job_dir(project, slug, day, ws, jobs_dir)
    try:
        job = {
            "id": job_path.name, "uid": uid, "agent": owner, "slug": slug, "title": title,
            "created_at": created, "status": "created",
            "project": project, "edit": slug if project else None, "variant": variant, "edit_dir": edit_dir,
            "brief": full_brief, "inputs": inputs,
            "canvas": config.get("canvas"), "resolution_ladder": config.get("resolution_ladder"),
            "config_sources": config_sources or [], "effective_config": config,
            "watermark": False, "approved_overlays": [], "cleared_references": [], "history": [],
        }
        wc.add_history(job, "created", inputs=len(inputs))
        ref = wc.job_ref(job_path, ws.dir("jobs")) if project else job_path.name
        for sub in ("work", "renders", "assets"):
            (job_path / sub).mkdir()
        wc.write_json_atomic(job_path / "questions.json", questions)
        wc.write_json_atomic(job_path / "answers.json", {})
        (job_path / "notes.md").write_text(
            NOTES_TEMPLATE.format(title=title, job_id=ref, uid=uid, agent=agent.id or "none", created=created,
                                  brief=brief_md), encoding="utf-8")
        wc.save_job(job_path, job)
    except BaseException:
        shutil.rmtree(job_path, ignore_errors=True)  # the folder this call created; it never was a job
        raise
    return job_path


# ------------------------------------------------------------------ edit planning


@dataclass
class Unit:
    """One edit to create a job for."""

    edit: str
    inputs: list[str]
    edit_dir: str | None = None
    title: str | None = None
    file: str | None = None  # the loose input this edit is named after


class NeedsAnswers(Exception):
    """The plan is ambiguous: these questions must be answered by the user (never guessed)."""

    def __init__(self, questions: list[dict]) -> None:
        super().__init__("; ".join(q["question"] for q in questions))
        self.questions = questions


def _covers(edit: dict, inputs: list[str]) -> bool:
    return all(i.startswith(edit["folder"] + "/") for i in inputs)


def _find_edit(project: dict, name: str) -> dict:
    wanted = wc.slugify(Path(name).name)
    found = [e for e in project["edits"] if e["folder"] == name.rstrip("/")] \
        or [e for e in project["edits"] if e["id"] == wanted]
    if found:
        return found[0]
    known = ", ".join(e["id"] for e in project["edits"]) or "none"
    raise wc.WorkflowError(f"edit '{name}' not found in project {project['name']} (edits: {known})")


def loose_ids(project: dict) -> dict[str, str]:
    """Pure: the edit id of every loose input, all different and independent of the options of ``new``.

    The id is the file name without extension. Where that is not unique in the project, the extension
    is appended (``clip-mp4``, ``clip-mov``), and a hash of the name if it is still not enough.
    """
    ids = {i: wc.edit_id(Path(i).stem) for i in project["loose_inputs"]}
    for extra in (lambda i: Path(i).suffix, lambda i: hashlib.sha256(Path(i).name.encode()).hexdigest()[:6]):
        count = Counter([*ids.values(), *(e["id"] for e in project["edits"])])
        ids = {i: name if count[name] == 1 else f"{name}-{wc.slugify(extra(i))}" for i, name in ids.items()}
    return ids


def plan_units(project: dict, edits: list[str] | None = None, each: bool = False, combine: bool = False,
               inputs: list[str] | None = None, title: str | None = None, variant: str | None = None,
               language: str | None = "es", no_footage: bool = False) -> list[Unit]:
    """Pure: which edits to create for ``project`` (a ``projects.discover`` entry).

    Raises ``NeedsAnswers`` when the user must choose (loose inputs without --each/--combine,
    several pending edit folders) and WorkflowError for impossible requests.
    """
    if each and combine:
        raise wc.WorkflowError("--each and --combine are exclusive")
    if no_footage:
        if edits or inputs:
            raise wc.WorkflowError("--no-footage makes a video from scratch: it takes no --edit or --inputs")
        if not title:
            raise wc.WorkflowError("--no-footage needs a title: it names the edit")
        edit = wc.edit_id(title, variant)
        if edit in {*(e["id"] for e in project["edits"]), *loose_ids(project).values()}:
            raise wc.WorkflowError(f"'{edit}' is an edit with footage in in/{project['name']}/: give the video made "
                                   "from scratch another title")
        return [Unit(edit, [], title=title)]
    if inputs:
        folder = next((e for e in project["edits"] if _covers(e, inputs)), None)
        loose_id = loose_ids(project).get(inputs[0]) if len(inputs) == 1 and not title else None
        name = title or loose_id or (folder["id"] if folder else Path(inputs[0]).stem)
        return [Unit(wc.edit_id(name, variant), list(inputs), folder["folder"] if folder else None, title,
                     inputs[0] if loose_id else None)]
    chosen = {e["folder"]: e for e in (_find_edit(project, name) for name in edits or [])}  # repeated: once
    units = [Unit(wc.edit_id(e["id"], variant), e["inputs"], e["folder"]) for e in chosen.values()]
    loose = project["loose_inputs"]
    if (each or combine) and not loose:
        raise wc.WorkflowError(f"project {project['name']} has no loose inputs in in/{project['name']}/")
    if each:
        units += [Unit(wc.edit_id(name, variant), [i], file=i) for i, name in loose_ids(project).items()]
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
        raise wc.WorkflowError(f"in/{project['name']}/ has no media: the user must add footage first, or "
                               "--no-footage makes a video from scratch")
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
    split.add_argument("--no-footage", action="store_true",
                       help="a video made from scratch, without inputs (needs a title and --project)")
    p.add_argument("--variant", help="another edit of the same input: edit id becomes <edit>-<variant>")
    p.add_argument("--again", action="store_true",
                   help="the user wants one more job for an edit that already has an active one")
    p.add_argument("--inputs", nargs="+", help="explicit input files (inside in/<project>/)")
    p.add_argument("--json", action="store_true",
                   help="print the created jobs, or the pending questions (exit 2), as JSON")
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


def _ensure_identity() -> None:
    """Give an unidentified caller an identity, so that its new jobs have an owner."""
    agent = wc.current_agent()
    if agent.id is None:
        os.environ["WF_AGENT_ID"] = identity.mint_agent_id(agent.provider)
        wc.warn(f"no agent identity found: you are now '{os.environ['WF_AGENT_ID']}'. "
                f"Pass --agent {os.environ['WF_AGENT_ID']} in every following command")


def _summary(job_path: Path, ws: wc.Workspace) -> dict:
    job = wc.load_job(job_path)
    return {"ref": wc.job_ref(job_path, ws.dir("jobs")), "uid": job["uid"], "path": wc.rel(job_path, ws.root),
            "agent": wc.job_owner(job), "edit": job["edit"],
            "pending_questions": len(wc.read_json(job_path / "questions.json", default=[]))}


def _create_units(units: list[Unit], project: str, brief: dict, variant: str | None, ws: wc.Workspace,
                  say: Callable[[str], None]) -> list[dict]:
    """Create one job per unit; every config is validated before the first one is created."""
    fonts = [a["name"] for a in wc.resolve_assets("fonts", project, FONT_EXTS, ws)]
    configs = [wc.load_effective_config(project, unit.edit_dir, workspace=ws) for unit in units]
    _ensure_identity()
    created: list[dict] = []
    for unit, (config, sources, warnings) in zip(units, configs):
        for w in warnings:
            wc.warn(w)
        try:
            path = create_job(unit.title or unit.edit, brief, inputs=unit.inputs, config=config, project=project,
                              edit=unit.edit, variant=wc.slugify(variant) if variant else None,
                              edit_dir=unit.edit_dir, config_sources=sources, font_files=fonts,
                              footage=bool(unit.inputs), workspace=ws)
        except (OSError, wc.WorkflowError) as exc:
            done = ", ".join(c["ref"] for c in created) or "none"
            raise wc.WorkflowError(f"job for edit '{unit.edit}' not created: {exc}. Jobs created before the "
                                   f"failure (valid, do not create them again): {done}") from exc
        job = _summary(path, ws)
        created.append(job)
        say(f"Created job {job['path']}  ({len(unit.inputs)} input(s), config: {' < '.join(sources)})")
        ref = f"{project}/{job['uid']}"
        say(f"  uid {job['uid']}, agent {job['agent']} — use {ref} in every command")
        say(f"  pending questions: {job['pending_questions']} → python scripts/wf.py questions {ref}")
    return created


def run(args: argparse.Namespace) -> int:
    try:
        parse_duration(args.duration)
    except ValueError as exc:
        raise wc.WorkflowError(str(exc)) from exc
    ws = wc.current_workspace()
    with locks.workspace(ws):  # discover → plan → create sees a workspace no other `new` is changing
        return _run_locked(args, ws)


def _run_locked(args: argparse.Namespace, ws: wc.Workspace) -> int:
    if args.no_footage and not args.project:
        raise wc.WorkflowError("--no-footage needs --project: without inputs nothing tells which project it is")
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
        units = plan_units(project, args.edit, args.each, args.combine, inputs, args.title, args.variant, language,
                           args.no_footage)
    except NeedsAnswers as exc:
        return _ask(exc.questions, args.json,
                    "Ask the user, then rerun with --edit <id> (repeatable) and/or --each | --combine.")
    variant = wc.slugify(args.variant) if args.variant else None
    existing = {unit.edit: pj.active_jobs(project, unit.edit, unit.file, variant) for unit in units}
    if not args.again and any(existing.values()):
        return _ask([pj.existing_job_question(edit, jobs, language) for edit, jobs in existing.items() if jobs],
                    args.json, "Nothing was created. Ask the user, then rerun with --variant <name> or --again, or "
                               "work on the existing job (wf.py claim <job> --take-over if it is another agent's).")
    platforms = [p.strip() for p in args.platforms.split(",") if p.strip()] if args.platforms else None
    brief = {"niche": args.niche, "preset": args.preset, "platforms": platforms,
             "duration": args.duration, "engine": args.engine, "music": args.music}
    say = wc.log if args.json else print
    say(f"Project {det.project} ({det.reason})")
    created = _create_units(units, det.project, brief, args.variant, ws, say)
    try:
        hint = training.summary(det.project, ws)
    except (OSError, wc.WorkflowError) as exc:  # the jobs exist already: never report them as failed
        wc.warn(f"training data not readable: {exc}")
    else:
        if hint:
            say(hint)
    if args.json:
        print(json.dumps({"project": det.project, "agent": wc.current_agent().id, "jobs": created},
                         ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "new"))
