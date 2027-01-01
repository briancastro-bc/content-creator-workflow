"""Business space: brand, voice, offer, motion, sound, script, reusable pieces and results of one business.

    wf.py business --project P [--json]    # files of the space and what is still to define
    wf.py business --project P --create    # create the space, or only the files it lacks
    wf.py business --project P --add piezas|resultados "<cell>" "<cell>" ...    # one more row in its table

The space is ``training/<P>/negocio/``: agents read it with ``wf.py training --project P`` and git
never shares it. Its files are copied from ``templates/business/``, and ``--create`` never changes an
existing one. It also accepts a new project, which gets an empty ``in/<P>/``; a name that is almost the
one of another project is refused. A section is still to define while it contains ``(por definir)``.
``piezas.md`` and ``resultados.md`` grow with every video: ``--add`` is safe with parallel agents.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

import locks
import projects as pj
import wf_common as wc

TEMPLATES = wc.ROOT / "templates" / "business"
FOLDER = "negocio"
TO_DEFINE = "(por definir)"
LOGS = ("piezas", "resultados")


def sections_to_define(text: str) -> list[str]:
    """Titles of the Markdown sections that still have the mark (pure)."""
    found: list[str] = []
    title, code = "", False
    for line in text.splitlines():
        if line.startswith("```"):
            code = not code
        elif not code and re.match(r"#{1,6}\s", line):  # a colour (#FFFFFF) or a hashtag is not a title
            title = line.lstrip("#").strip()
        if TO_DEFINE in line and title not in found:
            found.append(title)
    return found


def with_row(text: str, cells: list[str]) -> str:
    """``text`` with one more row at the end of its first table (pure)."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("|")), None)
    if start is None:
        raise wc.WorkflowError("the file has no table")
    end = next((i for i in range(start, len(lines)) if not lines[i].startswith("|")), len(lines))
    columns = [name.strip() for name in lines[start].strip().strip("|").split("|")]
    if len(cells) != len(columns):
        raise wc.WorkflowError(f"a row has {len(columns)} cells: {' | '.join(columns)}")
    row = " | ".join(" ".join(cell.split()).replace("|", "\\|") for cell in cells)
    return "\n".join([*lines[:end], f"| {row} |", *lines[end:]]) + "\n"


def _templates() -> list[Path]:
    return sorted(TEMPLATES.glob("*.md"))


def _folder(project: str, ws: wc.Workspace) -> Path:
    """The space of ``project``, in the spelling of the folder that already has one."""
    spaces = [folder / FOLDER for folder in ws.project_folders("training", project)]
    return next((path for path in spaces if path.is_dir()), ws.project_dir("training", project) / FOLDER)


def create(project: str, workspace: wc.Workspace | None = None) -> list[Path]:
    """Copy the template files that the space lacks; returns the new ones."""
    ws = workspace or wc.current_workspace()
    folder = _folder(project, ws)
    ws.project_dir("in", project).mkdir(parents=True, exist_ok=True)
    created = []
    with locks.assets(folder):
        for template in _templates():
            target = folder / template.name
            if not target.exists():
                wc.write_bytes_atomic(target, template.read_bytes())
                created.append(target)
    return created


def add_row(project: str, name: str, cells: list[str], workspace: wc.Workspace | None = None) -> Path:
    """Add a row to ``piezas.md`` or ``resultados.md`` under the lock of the space; returns the file."""
    ws, name = workspace or wc.current_workspace(), name.removesuffix(".md")
    if name not in LOGS:
        raise wc.WorkflowError(f"--add takes {' or '.join(LOGS)}, and then the cells of the row")
    folder = _folder(project, ws)
    path = folder / f"{name}.md"
    with locks.assets(folder):
        if not path.exists():
            raise wc.WorkflowError(f"{wc.rel(path, ws.root)} does not exist: --create adds it")
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise wc.WorkflowError(f"{wc.rel(path, ws.root)}: not UTF-8 text ({exc})") from exc
        wc.write_bytes_atomic(path, with_row(text, cells).encode("utf-8"))
    return path


def state(project: str, workspace: wc.Workspace | None = None) -> dict:
    """The files of the space with their sections to define, and the template files it lacks."""
    ws = workspace or wc.current_workspace()
    folder = _folder(project, ws)
    files = [{"path": wc.rel(path, ws.root),
              "to_define": sections_to_define(path.read_text(encoding="utf-8", errors="replace"))}
             for path in sorted(folder.glob("*.md")) if not path.name.startswith(".")]
    return {"project": project, "folder": wc.rel(folder, ws.root), "files": files,
            "missing": [t.name for t in _templates() if not (folder / t.name).exists()]}


def format_state(data: dict) -> str:
    if not data["files"]:
        return f"{data['project']} has no business space: create it with --create"
    rows = [(Path(item["path"]).name, "to define: " + ", ".join(item["to_define"]) if item["to_define"]
             else "nothing to define") for item in data["files"]]
    rows += [(name, "missing, --create adds it") for name in data["missing"]]
    width = max(len(name) for name, _ in rows)
    lines = [f"Business space of {data['project']}: {data['folder']}/"]
    lines += [f"  {name:<{width}}  {text}" for name, text in rows]
    if any(item["to_define"] for item in data["files"]):
        lines.append("Propose each section from what the business already has, or ask the user; never guess it.")
    return "\n".join(lines)


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("business", help="create or check the space of a business (brand, voice, offer…)",
                              description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--project", required=True, help="the business: its project name")
    action = p.add_mutually_exclusive_group()
    action.add_argument("--create", action="store_true", help="add the files that the space lacks")
    action.add_argument("--add", nargs="+", metavar=("FILE", "CELL"),
                        help=f"add a row to {' or '.join(LOGS)}, one value per column")
    p.add_argument("--json", action="store_true", help="print the state as JSON")
    p.set_defaults(func=run)
    return p


def _project(name: str, may_be_new: bool, ws: wc.Workspace) -> str:
    """The project called ``name``; what cannot be one, or looks like a typo of another, is an error."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    if wc.is_reserved(name) or re.search(r"[/\\]", name) or not re.search(r"[A-Za-z0-9]", plain):
        raise wc.WorkflowError(f"'{name}' cannot name a project: it needs letters or numbers, no / and no _ or . "
                               "at the start")
    project, known = wc.slugify(name), pj.discover(ws)["projects"]
    if project in known:
        return project
    if not may_be_new:
        raise wc.WorkflowError(f"project '{name}' not found (projects: {', '.join(known) or 'none'}); "
                               "--create starts a new one")
    similar = difflib.get_close_matches(project, known, 1, 0.8)
    if similar:
        raise wc.WorkflowError(f"project '{name}' not found: is it '{similar[0]}'? Ask the user; if it is a new one, "
                               f"they create in/{project}/ first")
    wc.log(f"New project {project}")
    return project


def run(args: argparse.Namespace) -> int:
    ws = wc.current_workspace()
    project = _project(args.project, args.create, ws)
    if args.add:
        print(f"Row added to {wc.rel(add_row(project, args.add[0], args.add[1:], ws), ws.root)}")
        return 0
    if args.create:
        for path in create(project, ws):
            wc.log(f"Created {wc.rel(path, ws.root)}")
    data = state(project, ws)
    print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else format_state(data))
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "business"))
