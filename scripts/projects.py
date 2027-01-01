"""Projects of the workspace: discovery, project detection and the ``projects`` command.

    wf.py projects            # projects → categories, edits, loose inputs, jobs + warnings
    wf.py projects --json     # the same as JSON (for agents)

A project is a sub-folder name repeated across ``in/ out/ jobs/ fonts/ sfx/ video-references/
frame-references/ training/``, grouped by its slug (``App 1`` and ``app-1`` are the same project; the
spelling mismatch is reported). Names starting with ``_`` or ``.`` are reserved. Inside
``in/<project>/`` every sub-folder with media is one edit; media directly in ``in/<project>/``
are loose inputs. Nothing here moves, renames or writes user files.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import locks
import wf_common as wc

INPUT_EXTS = wc.VIDEO_EXTS | wc.AUDIO_EXTS | wc.IMAGE_EXTS


# ------------------------------------------------------------------------- discovery


def _project_folders(ws: wc.Workspace) -> dict[str, dict[str, list[Path]]]:
    """``{slug: {category: [raw folders]}}`` across every category (reserved/legacy skipped)."""
    found: dict[str, dict[str, list[Path]]] = {}
    jobs = ws.dir("jobs")
    legacy = {p.name for p in jobs.iterdir() if (p / "job.json").exists()} if jobs.is_dir() else set()
    for category in wc.CATEGORIES:
        base = ws.dir(category)
        if not base.is_dir():
            continue
        for child in sorted(base.iterdir()):
            if not child.is_dir() or wc.is_reserved(child.name) \
                    or child.name in wc.LEGACY_NON_PROJECT.get(category, set()):
                continue
            if category in ("jobs", "out") and child.name in legacy:
                continue  # legacy flat job (jobs/<job>/, out/<job>/), not a project
            found.setdefault(wc.slugify(child.name), {}).setdefault(category, []).append(child)
    return found


def _job_summary(path: Path, ws: wc.Workspace) -> dict:
    job = wc.peek_job(path)
    return {"ref": wc.job_ref(path, ws.dir("jobs")), "path": wc.rel(path, ws.root), "uid": job.get("uid"),
            "agent": wc.job_owner(job), "running": locks.operation_holder(path),
            "edit": job.get("edit"), "variant": job.get("variant"), "status": job.get("status"),
            "inputs": job.get("inputs") or []}


def _edits(in_folders: list[Path], ws: wc.Workspace) -> tuple[list[dict], list[str], list[dict]]:
    edits, loose, warnings = [], [], []
    for folder in in_folders:
        loose += [wc.rel(p, ws.root) for p in wc.list_media(folder, INPUT_EXTS)]
        for sub in sorted(p for p in folder.iterdir() if p.is_dir() and not wc.is_reserved(p.name)):
            media = [wc.rel(p, ws.root) for p in wc.list_media(sub, INPUT_EXTS, recursive=True)]
            if not media:
                warnings.append({"code": "empty_edit", "message": f"{wc.rel(sub, ws.root)}/ has no media"})
                continue
            cfg = sub / wc.CONFIG_NAME
            edits.append({"id": wc.edit_id(sub.name), "folder": wc.rel(sub, ws.root), "inputs": media,
                          "config": wc.rel(cfg, ws.root) if cfg.is_file() else None})
    return edits, loose, warnings


def discover(ws: wc.Workspace | None = None) -> dict:
    """Read-only scan of the workspace (paths relative to its root)."""
    ws = ws or wc.current_workspace()
    folders = _project_folders(ws)
    all_jobs = wc.list_job_dirs(ws.dir("jobs"))
    jobs_by_project: dict[str, list[dict]] = {}
    legacy_jobs, used_inputs, broken = [], set(), []
    for path in all_jobs:
        summary = _job_summary(path, ws)
        if not wc.peek_job(path):
            broken.append(summary["ref"])
        used_inputs.update(summary["inputs"])
        if path.parent.resolve() == ws.dir("jobs").resolve():
            legacy_jobs.append(summary)
        else:
            jobs_by_project.setdefault(wc.slugify(path.parent.name), []).append(summary)
    projects, warnings = {}, []
    for slug, cats in sorted(folders.items()):
        edits, loose, edit_warnings = _edits(cats.get("in", []), ws)
        warnings += [{**w, "project": slug} for w in edit_warnings]
        inputs = loose + [i for e in edits for i in e["inputs"]]
        cfg = ws.project_dir("in", slug) / wc.CONFIG_NAME
        projects[slug] = {
            "name": slug, "categories": sorted(cats),
            "folders": {c: [wc.rel(p, ws.root) for p in ps] for c, ps in sorted(cats.items())},
            "edits": edits, "loose_inputs": loose,
            "pending_inputs": [i for i in inputs if i not in used_inputs],
            "config": wc.rel(cfg, ws.root) if "in" in cats and cfg.is_file() else None,
            "jobs": jobs_by_project.get(slug, []),
        }
        warnings += _folder_warnings(slug, cats, ws)
    warnings += [{"code": "broken_job", "message": f"{ref}: job.json is empty or not valid JSON; its owner must fix it"}
                 for ref in broken]
    unassigned = [wc.rel(p, ws.root) for p in wc.list_media(ws.dir("in"), INPUT_EXTS)]
    if unassigned:
        warnings.append({"code": "unassigned_inputs",
                         "message": f"{len(unassigned)} media file(s) loose at in/ root belong to no project: "
                                    "ask the user which project (in/<project>/) they are for"})
    return {"root": str(ws.root), "projects": projects, "unassigned_inputs": unassigned,
            "legacy_jobs": legacy_jobs, "warnings": warnings}


def _folder_warnings(slug: str, cats: dict[str, list[Path]], ws: wc.Workspace) -> list[dict]:
    out = []
    names = sorted({p.name for ps in cats.values() for p in ps})
    if len(names) > 1:
        spelled = ", ".join(wc.rel(p, ws.root) for ps in cats.values() for p in ps)
        out.append({"code": "spelling_mismatch", "project": slug,
                    "message": f"'{slug}' is spelled differently ({spelled}); treated as one project. "
                               "Ask the user before renaming anything"})
    if "in" not in cats:
        where = ", ".join(sorted(cats))
        out.append({"code": "orphan", "project": slug,
                    "message": f"'{slug}' exists in {where} but has no in/{slug}/ folder"})
    return out


# ------------------------------------------------------------------------- detection


@dataclass
class Detection:
    project: str | None
    reason: str
    candidates: list[str] = field(default_factory=list)


def detect_project(discovery: dict, explicit: str | None = None, paths: list[str] | tuple = (),
                   workspace: wc.Workspace | None = None) -> Detection:
    """explicit ``--project`` → a path inside ``<cat>/<project>/`` → the only project with pending
    inputs → otherwise ambiguous (``project`` None: the caller asks the user, never guesses)."""
    projects = discovery["projects"]
    if explicit:
        slug = wc.slugify(explicit)
        if slug not in projects:
            raise wc.WorkflowError(f"unknown project '{explicit}' (known: {', '.join(projects) or 'none'}); "
                                   f"the user must create in/{slug}/ first")
        return Detection(slug, "explicit", [slug])
    from_paths = {wc.project_from_path(p, workspace) for p in paths}
    if len(from_paths) == 1 and None not in from_paths:
        return Detection(from_paths.pop(), "path", [])
    candidates = sorted(name for name, p in projects.items() if p["pending_inputs"])
    if len(candidates) == 1:
        return Detection(candidates[0], "only-pending", candidates)
    return Detection(None, "ambiguous", candidates or sorted(projects))


TEXT = {
    "es": {"project": ("Proyecto", "¿Para qué proyecto es esta edición?",
                       "Carpetas de in/: el agente no adivina el proyecto."),
           "edit": ("Edición", "¿Qué edición(es) quieres crear?", "Sub-carpetas de in/<proyecto>/"),
           "split": ("Sueltos", "Hay vídeos sueltos en in/<proyecto>/: ¿cómo se editan?", None),
           "each": "Una edición por vídeo (--each)", "combine": "Una sola edición con todos (--combine)",
           "existing": ("Ya existe", "La edición «{edit}» ya tiene un trabajo activo: ¿qué hacemos?",
                        "Trabajos activos:"),
           "variant": ("variante", "Otra versión de la misma edición, con su propia carpeta (--variant <nombre>)"),
           "continue": ("continuar", "Seguir en el trabajo existente; si es de otro agente, solo si confirmas que "
                                     "ya no trabaja en él (claim --take-over)"),
           "again": ("nuevo", "Crear igualmente otro trabajo para la misma edición (--again)"),
           "no_owner": "sin agente"},
    "en": {"project": ("Project", "Which project is this edit for?",
                       "Folders of in/: the agent never guesses the project."),
           "edit": ("Edit", "Which edit(s) should be created?", "Sub-folders of in/<project>/"),
           "split": ("Loose media", "There are loose videos in in/<project>/: how should they be edited?", None),
           "each": "One edit per video (--each)", "combine": "One edit with all of them (--combine)",
           "existing": ("Exists", "The edit '{edit}' already has an active job: what should be done?",
                        "Active jobs:"),
           "variant": ("variant", "Another version of the same edit, in its own folder (--variant <name>)"),
           "continue": ("continue", "Keep working on the existing job; if it belongs to another agent, only when you "
                                    "confirm that agent no longer works on it (claim --take-over)"),
           "again": ("new", "Create one more job for the same edit anyway (--again)"),
           "no_owner": "no agent"},
}


def _text(language: str | None) -> dict:
    return TEXT.get((language or "es")[:2], TEXT["en"])


def _question(qid: str, t: dict, options: list[tuple[str, str]], multi: bool = False,
              context_extra: str = "") -> dict:
    header, question, context = t[qid]
    q = {"id": qid, "header": header, "question": question,
         "options": [{"label": label, "description": desc} for label, desc in options],
         "multi_select": multi, "allow_free_text": False, "required": True}
    if context or context_extra:
        q["context"] = " ".join(x for x in (context, context_extra) if x)
    return q


def project_question(candidates: list[str], language: str | None = "es",
                     descriptions: dict[str, str] | None = None) -> dict:
    descriptions = descriptions or {}
    return _question("project", _text(language),
                     [(c, descriptions.get(c, f"in/{c}/")) for c in candidates])


def edit_question(edits: list[dict], language: str | None = "es") -> dict:
    return _question("edit", _text(language),
                     [(e["id"], f"{e['folder']}/ ({len(e['inputs'])} input(s))") for e in edits], multi=True)


def split_question(loose: list[str], language: str | None = "es") -> dict:
    t = _text(language)
    return _question("split", t, [("each", t["each"]), ("combine", t["combine"])],
                     context_extra=", ".join(loose[:10]))


def active_jobs(project: dict, edit: str, file: str | None = None, variant: str | None = None) -> list[dict]:
    """Open jobs of ``edit`` (a ``discover`` project entry), whoever owns them.

    ``file``: the single loose input of the edit. Its id depends on the other loose files (see
    ``new_job.loose_ids``), so the jobs of exactly that input and ``variant`` count too.
    """
    return [j for j in project["jobs"] if not wc.is_closed(j)
            and (j["edit"] == edit or (file and j["inputs"] == [file] and j["variant"] == variant))]


def edits_footage_of(job: dict, edit: str) -> bool:
    """Whether ``job`` (a summary) works on the footage of ``edit``, as that edit or as a variant of it."""
    return bool(job["inputs"]) and (job["edit"] == edit or (job["edit"] or "").startswith(f"{edit}-"))


def existing_job_question(edit: str, jobs: list[dict], language: str | None = "es") -> dict:
    t = _text(language)
    described = "; ".join(f"{j['ref']} ({j['agent'] or t['no_owner']}, {j['status']})" for j in jobs)
    q = _question("existing", t, [t["variant"], t["continue"], t["again"]], context_extra=described)
    return {**q, "id": f"existing-{edit}", "question": q["question"].format(edit=edit)}


# ------------------------------------------------------------------------------ CLI


def job_label(job: dict) -> str:
    """`` [owner, running render]`` or ``[owner, queued render]`` for the text listings ('' for an idle job without owner)."""
    running = job.get("running")
    state = "queued" if running and running.get("queued") else "running"
    notes = [job.get("agent"), f"{state} {running['command'] or 'an operation'}" if running else None]
    notes = [n for n in notes if n]
    return f" [{', '.join(notes)}]" if notes else ""


def format_discovery(data: dict) -> str:
    lines = [f"Workspace: {data['root']}"]
    if not data["projects"]:
        lines.append("  no projects yet: create in/<project>/ (one folder per project)")
    for name, p in data["projects"].items():
        lines.append(f"\n{name}  [{', '.join(p['categories'])}]"
                     + (f"  override: {p['config']}" if p["config"] else ""))
        for e in p["edits"]:
            used = sum(edits_footage_of(j, e["id"]) for j in p["jobs"])
            lines.append(f"  edit {e['id']}: {len(e['inputs'])} input(s), {used} job(s)"
                         + (f", override {e['config']}" if e["config"] else ""))
        if p["loose_inputs"]:
            lines.append(f"  loose inputs: {len(p['loose_inputs'])} → wf.py new --project {name} --each|--combine")
        for j in p["jobs"]:
            lines.append(f"  job {j['ref']}: {j['status']}{job_label(j)}")
    for j in data["legacy_jobs"]:
        lines.append(f"\nlegacy job (no project) {j['ref']}: {j['status']}{job_label(j)}")
    if data["unassigned_inputs"]:
        lines.append(f"\nUnassigned media at in/ root: {', '.join(data['unassigned_inputs'])}")
    if data["warnings"]:
        lines.append("\nWarnings:")
        lines += [f"  ! {w['code']}: {w['message']}" for w in data["warnings"]]
    return "\n".join(lines)


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("projects", help="list projects, edits, jobs and folder warnings",
                              description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--json", action="store_true", help="print the discovery as JSON")
    p.set_defaults(func=run)
    return p


def run(args: argparse.Namespace) -> int:
    data = discover()
    print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else format_discovery(data))
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "projects"))
