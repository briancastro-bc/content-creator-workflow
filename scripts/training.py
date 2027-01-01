"""Training data for the agents: the user's corrections (LESSONS.md) and training resources.

    wf.py training --project P [--json]    # what to read before working on P (P + _shared + loose)
    wf.py training                         # only _shared + loose files
    wf.py training --job <job> --add "<rule>" --said "<the user's words>" [--wrong "<what failed>"]
    wf.py training --project P --add ...   # same, without a job
    wf.py training --shared --add ...      # only when the user said it applies to every project

Lessons are appended to ``training/<P>/LESSONS.md`` or ``training/_shared/LESSONS.md``. Record only
what the user said; omit ``--wrong`` when they did not say it. Every LESSONS.md of the chain
applies: the project's wins over the shared one, and a newer lesson over an older one. This command
writes nothing else in ``training/``.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import locks
import projects as pj
import wf_common as wc

CATEGORY = "training"
LESSONS = "LESSONS.md"

LABELS = {
    "es": {"title": "Lecciones", "said": "Indicación del usuario", "wrong": "Qué falló", "rule": "Regla",
           "job": "Trabajo"},
    "en": {"title": "Lessons", "said": "User's indication", "wrong": "What went wrong", "rule": "Rule",
           "job": "Job"},
}


def _labels(language: str | None) -> dict[str, str]:
    return LABELS.get((language or "es")[:2], LABELS["en"])


def _one_line(text: str | None) -> str:
    """User text on one line, so that it cannot open a new Markdown block."""
    return " ".join((text or "").split())


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise wc.WorkflowError(f"{wc.rel(path)}: not UTF-8 text ({exc})") from exc


def collect(project: str | None, workspace: wc.Workspace | None = None) -> dict:
    """What ``project`` must read: every LESSONS.md of the chain, and the other resources.

    Lessons never hide each other. A resource of the project hides the one with the same path
    inside ``_shared/`` or the category root.
    """
    ws = workspace or wc.current_workspace()
    lessons: list[dict] = []
    resources: dict[str, dict] = {}
    for scope, folder in wc.asset_dirs(CATEGORY, project, ws):
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir() if scope == "root" else folder.rglob("*")):
            name = path.relative_to(folder)
            if not path.is_file() or any(part.startswith(".") for part in name.parts):
                continue
            entry = {"scope": scope, "path": wc.rel(path, ws.root)}
            if name.as_posix() == LESSONS:
                text = _read(path)
                count = sum(line.startswith("## ") for line in text.splitlines())
                lessons.append({**entry, "count": count, "text": text})
            else:
                resources.setdefault(name.as_posix(), entry)
    return {"project": project, "lessons": lessons, "resources": list(resources.values())}


def format_lesson(rule: str, said: str, wrong: str | None, job: str | None, day: str, labels: dict) -> str:
    """One Markdown entry (pure)."""
    fields = [("said", said), ("wrong", wrong), ("rule", rule), ("job", job)]
    return "\n".join([f"## {day}", "", *(f"- **{labels[key]}:** {value}" for key, value in fields if value)]) + "\n"


def add_lesson(project: str | None, rule: str, said: str, wrong: str | None = None, job: str | None = None,
               workspace: wc.Workspace | None = None, today: str | None = None) -> tuple[Path, bool]:
    """Append a lesson (``project=None``: shared); returns its file and whether it was added.

    A rule that the file already has is not repeated.
    """
    ws = workspace or wc.current_workspace()
    rule, said = _one_line(rule), _one_line(said)
    if not rule or not said:
        raise wc.WorkflowError("a lesson needs the rule (--add) and the user's own words (--said)")
    labels = _labels(wc.load_effective_config(project, workspace=ws)[0].get("language"))
    folder = ws.project_dir(CATEGORY, project) if project else ws.dir(CATEGORY) / wc.SHARED
    path = folder / LESSONS
    with locks.assets(path):
        text = _read(path) if path.exists() else f"# {labels['title']} — {project or wc.SHARED}\n"
        if any(line.endswith(f":** {rule}") for line in text.splitlines()):
            return path, False
        entry = format_lesson(rule, said, _one_line(wrong), job, today or date.today().isoformat(), labels)
        wc.write_bytes_atomic(path, f"{text.rstrip()}\n\n{entry}".encode("utf-8"))
    return path, True


def summary(project: str, workspace: wc.Workspace | None = None) -> str | None:
    """One line that points to the training of ``project``; None when there is none."""
    data = collect(project, workspace)
    if not data["lessons"] and not data["resources"]:
        return None
    return (f"training: {sum(x['count'] for x in data['lessons'])} lesson(s), {len(data['resources'])} resource(s) "
            f"→ read them first: python scripts/wf.py training --project {project}")


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("training", help="read or record lessons from the user's corrections",
                              description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--project", help="training/<project>/ (+ _shared and loose files when reading)")
    p.add_argument("--job", help="take the project from this job and name it in the lesson")
    p.add_argument("--shared", action="store_true", help="with --add: the user said it applies to every project")
    p.add_argument("--add", metavar="RULE", help="record a lesson: what to do from now on")
    p.add_argument("--said", metavar="WORDS", help="what the user said (required with --add)")
    p.add_argument("--wrong", metavar="TEXT", help="what went wrong, only if the user said it")
    p.add_argument("--json", action="store_true", help="print the listing as JSON")
    p.set_defaults(func=run)
    return p


def _project(args: argparse.Namespace, ws: wc.Workspace) -> tuple[str | None, str | None]:
    """``(project, job reference)`` of the arguments; a project nobody created is an error."""
    job = wc.resolve_job(args.job) if args.job else None
    project = wc.slugify(args.project) if args.project else wc.load_job(job).get("project") if job else None
    if args.project:
        known = pj.discover(ws)["projects"]
        if project not in known:
            raise wc.WorkflowError(f"project '{args.project}' not found (projects: {', '.join(known) or 'none'})")
    return project, wc.job_ref(job) if job else None


def run(args: argparse.Namespace) -> int:
    ws = wc.current_workspace()
    project, job = _project(args, ws)
    if args.add is None:
        if args.said or args.wrong or args.shared:
            raise wc.WorkflowError("--said, --wrong and --shared need --add")
        return _print(collect(project, ws), args.json)
    if args.json:
        raise wc.WorkflowError("--json only applies to the listing, not to --add")
    if args.shared:
        project = job = None  # _shared/ is versioned: it never names projects or jobs
    elif project is None:
        raise wc.WorkflowError("whose lesson is this? Pass --project or --job; ask the user when it is not clear "
                               "(--shared only if they said it applies to every project)")
    path, added = add_lesson(project, args.add, args.said or "", args.wrong, job, ws)
    print(f"Lesson recorded in {wc.rel(path)}: tell the user" if added else f"{wc.rel(path)} already has that rule")
    return 0


def _print(data: dict, as_json: bool) -> int:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    for item in data["lessons"]:
        print(f"=== {item['path']} ({item['scope']}, {item['count']} lesson(s))\n{item['text'].rstrip()}\n")
    if data["resources"]:
        print("Resources (read the ones that apply):")
        for item in data["resources"]:
            print(f"  {item['path']} ({item['scope']})")
    if not data["lessons"] and not data["resources"]:
        print("No training data yet.")
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "training"))
