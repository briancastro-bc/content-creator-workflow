"""Workspace status: projects → edits → jobs with owner, status, last deliverable, rung and QA result.

    wf.py status [--project P] [--json]

Read-only: everything comes from ``jobs/**/job.json`` (history events ``delivered`` and ``qa``)
and the operation locks (``running``: the command an agent is executing on the job right now;
``running.queued``: it is a render that waits for a free slot).
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

import projects as pj
import wf_common as wc


def job_status(job: dict, ref: str, running: dict | None = None) -> dict:
    """Pure: the status line of one job from its job.json and its running operation."""
    history = job.get("history") or []
    delivered = next((h for h in reversed(history) if h.get("event") == "delivered"), {})
    qa = next((h for h in reversed(history) if h.get("event") == "qa"), {})
    return {"ref": ref, "uid": job.get("uid"), "agent": wc.job_owner(job), "running": running,
            "edit": job.get("edit"), "status": job.get("status"),
            "deliverable": delivered.get("file"), "rung": delivered.get("rung"), "qa": qa.get("status")}


def build_status(discovery: dict, ws: wc.Workspace, project: str | None = None) -> dict:
    names = [wc.slugify(project)] if project else list(discovery["projects"])
    unknown = [n for n in names if n not in discovery["projects"]]
    if unknown:
        raise wc.WorkflowError(f"unknown project '{project}' (known: {', '.join(discovery['projects'])})")
    out: dict[str, Any] = {"projects": {}}
    for name in names:
        p = discovery["projects"][name]
        jobs = [job_status(wc.peek_job(ws.root / j["path"]), j["ref"], j["running"]) for j in p["jobs"]]
        out["projects"][name] = {
            "edits": [{"id": e["id"], "folder": e["folder"], "inputs": len(e["inputs"])} for e in p["edits"]],
            "loose_inputs": len(p["loose_inputs"]), "pending_inputs": len(p["pending_inputs"]),
            "config": p["config"], "jobs": jobs}
    if not project:
        out["legacy_jobs"] = [job_status(wc.peek_job(ws.root / j["path"]), j["ref"], j["running"])
                              for j in discovery["legacy_jobs"]]
        out["unassigned_inputs"] = discovery["unassigned_inputs"]
    out["warnings"] = [w for w in discovery["warnings"] if not project or w.get("project") in (None, names[0])]
    return out


def _job_line(j: dict) -> str:
    extra = ""
    if j["deliverable"]:
        extra = f" → {j['deliverable']} ({j['rung']})" + (f", QA {j['qa']}" if j["qa"] else "")
    return f"    {j['ref']}: {j['status']}{pj.job_label(j)}{extra}"


def format_status(data: dict) -> str:
    lines = []
    for name, p in data["projects"].items():
        lines.append(f"{name}" + (f"  (override {p['config']})" if p["config"] else ""))
        for e in p["edits"]:
            lines.append(f"  edit {e['id']} ({e['inputs']} input(s))")
            lines += [_job_line(j) for j in p["jobs"]
                      if j["edit"] == e["id"] or (j["edit"] or "").startswith(e["id"] + "-")]
        others = [j for j in p["jobs"] if not any(j["edit"] == e["id"] or (j["edit"] or "").startswith(e["id"] + "-")
                                                  for e in p["edits"])]
        if others:
            lines.append("  other jobs (loose inputs)")
            lines += [_job_line(j) for j in others]
        if p["pending_inputs"]:
            lines.append(f"  pending inputs without a job: {p['pending_inputs']}")
    if data.get("legacy_jobs"):
        lines.append("legacy jobs (no project)")
        lines += [_job_line(j) for j in data["legacy_jobs"]]
    if data.get("unassigned_inputs"):
        lines.append(f"unassigned media at in/ root: {', '.join(data['unassigned_inputs'])}")
    lines += [f"! {w['code']}: {w['message']}" for w in data["warnings"]]
    return "\n".join(lines) or "No projects yet: create in/<project>/."


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("status", help="projects → edits → jobs, last deliverable and QA",
                              description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--project", help="only this project")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=run)
    return p


def run(args: argparse.Namespace) -> int:
    ws = wc.current_workspace()
    data = build_status(pj.discover(ws), ws, args.project)
    print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else format_status(data))
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "status"))
