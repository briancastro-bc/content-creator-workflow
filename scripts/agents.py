"""Job ownership and lossless job writes: which agent may change a job, and how.

    wf.py whoami [--json]                # the identity used by the other commands + its jobs
    wf.py claim <job> [--take-over]      # become the owner of a job; reopens a closed one
    wf.py release <job> [--done]         # hand a job off (no owner); --done: the user accepted it

Every job has at most one owner (``job.json`` → ``agent``). Commands that change a job are refused
with exit code 3 when it belongs to another agent or the caller has no identity. A job without
owner is claimed by the first identified agent that works on it. ``--take-over`` replaces the owner
(agents ask the user first) and is refused while the job has a running operation.

A closed job (status ``delivered``) is refused as well, whoever asks: ``claim`` reopens it, after
asking the user.

Pass ``--agent ID`` (or WF_AGENT_ID) to choose the identity: every sub-agent of one session needs
its own, because they all inherit the same session id.
"""

from __future__ import annotations

import argparse
import json
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

import locks
import wf_common as wc
from identity import Agent

NO_IDENTITY = "this caller has no identity: pass --agent <id> (the same one in every command)"


# ------------------------------------------------------------------------------- writes


def update_job(job_path: Path, mutate: Callable[[dict], Any]) -> dict:
    """Lock → re-read → ``mutate(job)`` in place → atomic write. Returns the saved job.

    The only way commands change ``job.json``: a dict loaded before long work is never written back.
    """
    with locks.job_state(job_path):
        job = wc.load_job(job_path)
        if not job:
            raise wc.WorkflowError(f"{wc.rel(job_path)}/job.json is missing or empty")
        mutate(job)
        wc.save_job(job_path, job)
        return job


# ---------------------------------------------------------------------------- ownership


def access(job: dict, agent: Agent) -> str:
    """Pure: ``own`` | ``claim`` (no owner yet) | ``allow`` (no owner, no identity) | ``refuse``."""
    owner = wc.job_owner(job)
    if owner is None:
        return "claim" if agent.id else "allow"
    return "own" if owner == agent.id else "refuse"


def _refuse(job_path: Path, job: dict, agent: Agent) -> None:
    owner, ref = wc.job_owner(job), wc.job_ref(job_path)
    who = f"you are '{agent.id}'" if agent.id else NO_IDENTITY
    raise wc.JobRefused(
        f"job {ref} belongs to agent '{owner}' ({who}). Work on your own job (wf.py whoami, wf.py new), or, only "
        f"if the user confirms that '{owner}' no longer works on it: wf.py claim {ref} --take-over")


def _check(job_path: Path, job: dict) -> str:
    agent = wc.current_agent()
    decision = access(job, agent)
    if decision == "refuse":
        _refuse(job_path, job, agent)
    return decision


def _check_open(job_path: Path, job: dict) -> None:
    if wc.is_closed(job):
        ref = wc.job_ref(job_path)
        raise wc.JobRefused(f"job {ref} is closed: the user accepted its final render. Only if the user wants to "
                            f"change it, reopen it with: wf.py claim {ref}")


def _check_change(job_path: Path, job: dict) -> str:
    _check_open(job_path, job)
    return _check(job_path, job)


def _set_owner(job: dict, agent: Agent, **data: Any) -> None:
    job["agent"] = {"id": agent.id, "provider": agent.provider, "claimed_at": wc.now_iso()}
    wc.add_history(job, "claimed", **data)


def authorize(job_path: Path) -> dict:
    """The job, if the caller may change it; claims it when it has no owner (check + claim are atomic)."""
    job = wc.load_job(job_path)
    if _check_change(job_path, job) != "claim":
        return job

    def claim(job: dict) -> None:
        if _check_change(job_path, job) == "claim":
            _set_owner(job, wc.current_agent())

    return update_job(job_path, claim)


def update_own_job(job_path: Path, mutate: Callable[[dict], Any]) -> dict:
    """``update_job`` that re-checks the owner: for commands that worked without the operation lock."""
    def checked(job: dict) -> None:
        _check_change(job_path, job)
        mutate(job)

    return update_job(job_path, checked)


def check_answers(job_path: Path) -> None:
    """May the caller record questions or answers? The user, who has no identity, always may in an open job."""
    job = wc.load_job(job_path)
    _check_open(job_path, job)
    if wc.current_agent().id:
        _check(job_path, job)


def authorize_output(path: Path) -> None:
    """``authorize`` the job whose folder contains ``path``, if any: for commands with a free output path."""
    jobs_dir, path = wc.current_workspace().dir("jobs").resolve(), Path(path).resolve()
    for folder in (path, *path.parents):
        if jobs_dir in folder.parents and (folder / "job.json").exists():
            authorize(folder)
            return


@contextmanager
def operation(job_path: Path, command: str) -> Iterator[dict]:
    """Run a long command on a job: one at a time, only by its owner; yields the current job.

    The owner cannot change while it is held (claim --take-over and release need the same lock).
    """
    _check_change(job_path, wc.load_job(job_path))  # a foreign caller never touches the owner's lock
    with locks.job_operation(job_path, command):
        yield authorize(job_path)


# --------------------------------------------------------------------------------- CLI


def add_parser(subparsers: Any) -> None:
    def command(name: str, help_text: str, func: Callable[[argparse.Namespace], int]) -> argparse.ArgumentParser:
        p = subparsers.add_parser(name, help=help_text, description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
        p.set_defaults(func=func)
        return p

    p = command("whoami", "identity of this agent and the jobs it owns", run_whoami)
    p.add_argument("--json", action="store_true")
    p = command("claim", "become the owner of a job; reopens a closed one", run_claim)
    p.add_argument("job")
    p.add_argument("--take-over", action="store_true",
                   help="replace another owner; only after the user confirmed it")
    p = command("release", "give up a job so another agent can claim it", run_release)
    p.add_argument("job")
    p.add_argument("--done", action="store_true",
                   help="also close it (status 'delivered'): only after the user accepted the final render")


def run_whoami(args: argparse.Namespace) -> int:
    agent = wc.current_agent()
    mine = [wc.job_ref(p) for p in wc.list_job_dirs() if agent.id and wc.job_owner(wc.peek_job(p)) == agent.id]
    if args.json:
        print(json.dumps({"id": agent.id, "provider": agent.provider, "source": agent.source, "jobs": mine},
                         ensure_ascii=False, indent=2))
        return 0
    if agent.id is None:
        print(f"no identity (provider: {agent.provider or 'unknown'}) — {NO_IDENTITY}")
        return 0
    print(f"{agent.id} (from {agent.source})")
    for ref in mine:
        print(f"  job {ref}")
    return 0


def run_claim(args: argparse.Namespace) -> int:
    job_path, agent = wc.resolve_job(args.job), wc.current_agent()
    ref = wc.job_ref(job_path)
    if agent.id is None:
        raise wc.WorkflowError(NO_IDENTITY)
    job = wc.load_job(job_path)
    if access(job, agent) == "own" and not wc.is_closed(job):
        print(f"{ref} is already yours ({agent.id})")
        return 0
    if not args.take_over:
        _check(job_path, job)
    with locks.job_operation(job_path, "claim"):
        def claim(current: dict) -> None:
            if not args.take_over:
                _check(job_path, current)
            previous = wc.job_owner(current)
            if previous != agent.id:
                _set_owner(current, agent, **({"previous": previous} if previous else {}))
            if wc.is_closed(current):
                current["status"] = "rendered"
                wc.add_history(current, "reopened")

        update_job(job_path, claim)
    print(f"{ref} now belongs to {agent.id}" + (" and is open again" if wc.is_closed(job) else ""))
    return 0


def _has_final_render(job: dict) -> bool:
    """Previews are recorded as ``delivered`` events too, with the rung ``preview``."""
    return any(h.get("event") == "delivered" and h.get("rung") != "preview" for h in job.get("history") or [])


def run_release(args: argparse.Namespace) -> int:
    job_path = wc.resolve_job(args.job)
    ref, job = wc.job_ref(job_path), wc.load_job(job_path)
    if wc.job_owner(job) is None and (wc.is_closed(job) or not args.done):
        print(f"{ref} is already closed" if wc.is_closed(job) else f"{ref} has no owner")
        return 0
    _check(job_path, job)
    with locks.job_operation(job_path, "release"):
        def release(current: dict) -> None:
            _check(job_path, current)
            if args.done:
                if not _has_final_render(current):
                    raise wc.WorkflowError(f"{ref} has no final render to deliver yet; "
                                           "use release without --done to hand it off")
                current["status"] = wc.CLOSED
            current["agent"] = None
            wc.add_history(current, "released", **({"done": True} if args.done else {}))

        update_job(job_path, release)
    print(f"{ref} closed as delivered" if args.done else f"{ref} released: any agent can claim it")
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, sys.argv[1] if len(sys.argv) > 1 else "whoami", sys.argv[2:]))
