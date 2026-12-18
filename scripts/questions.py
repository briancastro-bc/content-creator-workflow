"""Interactive question session: the user (never the agent) resolves doubts about an edit.

``jobs/<job>/questions.json`` holds a list of questions::

    {"id", "header" (<= 12 chars), "question", "options": [{"label", "description"}],
     "multi_select": bool, "allow_free_text": bool, "required": bool, "context"?: str}

``jobs/<job>/answers.json`` maps ``id -> {"answer", "answered_at"}``.

The user answers from any terminal, whatever agent owns the job; ``--add`` and ``--answer`` are refused
(exit 3) when another agent runs them or the job is closed. Every write re-reads the files under the
job lock, so simultaneous answers are never lost.

Usage:
    wf.py questions <job>                 # ask pending questions in the terminal
    wf.py questions <job> --list          # print pending questions
    wf.py questions <job> --json          # pending questions as JSON (for agents)
    wf.py questions <job> --add q.json    # append questions (file or '-' for stdin)
    wf.py questions <job> --answer id=2   # record an answer relayed from the user
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable

import agents
import locks
import wf_common as wc

HEADER_MAX = 12
# Answers to these ids are mirrored into job.json["brief"].
BRIEF_FIELDS = {"niche", "preset", "platforms", "duration", "engine", "music", "fonts"}


# ------------------------------------------------------------------- pure functions


def validate_questions(questions: Any) -> list[str]:
    """Return schema errors (empty list = valid)."""
    if not isinstance(questions, list):
        return ["questions must be a list"]
    errors: list[str] = []
    seen: set[str] = set()
    for i, q in enumerate(questions):
        where = f"question[{i}]"
        if not isinstance(q, dict):
            errors.append(f"{where}: must be an object")
            continue
        qid = q.get("id")
        if not isinstance(qid, str) or not qid.strip():
            errors.append(f"{where}: id must be a non-empty string")
        elif qid in seen:
            errors.append(f"{where}: duplicate id '{qid}'")
        else:
            seen.add(qid)
            where = f"question '{qid}'"
        header = q.get("header")
        if not isinstance(header, str) or not header.strip() or len(header) > HEADER_MAX:
            errors.append(f"{where}: header must be 1-{HEADER_MAX} chars")
        if not isinstance(q.get("question"), str) or not q["question"].strip():
            errors.append(f"{where}: question must be a non-empty string")
        for flag in ("multi_select", "allow_free_text", "required"):
            if not isinstance(q.get(flag), bool):
                errors.append(f"{where}: {flag} must be a boolean")
        if "context" in q and not isinstance(q["context"], str):
            errors.append(f"{where}: context must be a string")
        errors.extend(_option_errors(q, where))
    return errors


def _option_errors(q: dict, where: str) -> list[str]:
    options = q.get("options")
    if not isinstance(options, list):
        return [f"{where}: options must be a list"]
    if not options and q.get("allow_free_text") is not True:
        return [f"{where}: options must not be empty unless allow_free_text is true"]
    errors: list[str] = []
    labels: set[str] = set()
    for j, opt in enumerate(options):
        if not isinstance(opt, dict) or not isinstance(opt.get("label"), str) or not opt["label"].strip():
            errors.append(f"{where}: option {j + 1} needs a non-empty label")
            continue
        if not isinstance(opt.get("description"), str):
            errors.append(f"{where}: option '{opt['label']}' needs a description")
        key = opt["label"].strip().lower()
        if key in labels:
            errors.append(f"{where}: duplicate option label '{opt['label']}'")
        labels.add(key)
    return errors


def _match_option(question: dict, token: str) -> str | None:
    """Map a 1-based number or a case-insensitive exact label to the canonical label."""
    options = question.get("options") or []
    token = token.strip()
    if token.isdigit():
        idx = int(token)
        return options[idx - 1]["label"] if 1 <= idx <= len(options) else None
    hits = [o["label"] for o in options if o["label"].strip().lower() == token.lower()]
    return hits[0] if len(hits) == 1 else None


def validate_answer(question: dict, raw: str) -> str | list[str]:
    """Validate ``raw`` against the question's answer domain; return the canonical answer.

    Raises ``ValueError`` with a user-facing message when the answer is out of domain.
    """
    raw = (raw or "").strip()
    if not raw:
        raise ValueError("an answer is required")
    if question.get("multi_select"):
        picked: list[str] = []
        for token in (t for t in raw.split(",") if t.strip()):
            label = _match_option(question, token)
            if label is None:
                raise ValueError(f"'{token.strip()}' is not one of the options")
            if label not in picked:
                picked.append(label)
        if not picked:
            raise ValueError("pick at least one option")
        return picked
    label = _match_option(question, raw)
    if label is not None:
        return label
    if question.get("allow_free_text"):
        return raw
    n = len(question.get("options") or [])
    raise ValueError(f"answer with a number 1-{n} or an exact option label")


def pending(questions: list[dict], answers: dict) -> list[dict]:
    return [q for q in questions if q["id"] not in answers]


def format_question(q: dict, index: int | None = None) -> str:
    """Human rendering of one question with numbered options."""
    head = f"[{q['header']}]" + (" (required)" if q.get("required") else " (optional)")
    lines = [f"{'' if index is None else f'{index}. '}{head} {q['question']}"]
    if q.get("context"):
        lines.append(f"   context: {q['context']}")
    for n, opt in enumerate(q.get("options") or [], 1):
        lines.append(f"   {n}) {opt['label']} — {opt.get('description', '')}")
    hints = []
    if q.get("multi_select"):
        hints.append("several allowed, comma-separated")
    if q.get("allow_free_text"):
        hints.append("free text allowed")
    if hints:
        lines.append(f"   ({'; '.join(hints)})")
    return "\n".join(lines)


# --------------------------------------------------------------------- job storage


def load(job: Path) -> tuple[list[dict], dict]:
    questions = wc.read_json(job / "questions.json", default=[]) or []
    answers = wc.read_json(job / "answers.json", default={}) or {}
    return questions, answers


def _store_answers(job: Path, new: list[tuple[dict, Any]]) -> dict:
    """Add ``(question, answer)`` pairs to the current answers.json and job.json; returns all answers."""
    with locks.job_state(job):
        data = wc.load_job(job)
        _, answers = load(job)
        for question, answer in new:
            answers[question["id"]] = {"answer": answer, "answered_at": wc.now_iso()}
            if data:
                _apply_to_job(data, question["id"], answer)
        wc.write_json_atomic(job / "answers.json", answers)
        if data:
            wc.save_job(job, data)
    return answers


def _apply_to_job(data: dict, qid: str, answer: Any) -> None:
    """Mirror a brief answer into job.json and log it."""
    if qid in BRIEF_FIELDS:
        data.setdefault("brief", {})[qid] = answer
    if qid == "duration":
        from new_job import parse_duration  # local import: new_job is a sibling CLI module

        try:
            data["brief"]["duration_range"] = parse_duration(str(answer))
        except ValueError:
            data["brief"]["duration_range"] = None  # free text: the agent interprets it
    wc.add_history(data, "answered", question=qid)


def record_answers(job: Path, pairs: list[str]) -> dict:
    """Record ``id=value`` answers (relayed from the user); validates every one first."""
    questions, _ = load(job)
    by_id = {q["id"]: q for q in questions}
    parsed: list[tuple[dict, Any]] = []
    for pair in pairs:
        qid, sep, value = pair.partition("=")
        if not sep or qid.strip() not in by_id:
            raise ValueError(f"unknown question in '{pair}' (use id=value)")
        question = by_id[qid.strip()]
        parsed.append((question, validate_answer(question, value)))
    return _store_answers(job, parsed)


def add_questions(job: Path, new: Any) -> int:
    """Append validated questions; ids must not clash with existing ones."""
    new = [new] if isinstance(new, dict) else new
    with locks.job_state(job):
        questions, _ = load(job)
        errors = validate_questions(questions + list(new or []))
        if errors:
            raise ValueError("; ".join(errors))
        wc.write_json_atomic(job / "questions.json", questions + list(new))
    return len(new)


def ask_interactively(job: Path, ask: Callable[[str], str] = input) -> int:
    """Prompt every pending question until each gets a valid answer; returns answered count."""
    questions, answers = load(job)
    todo = pending(questions, answers)
    for i, q in enumerate(todo, 1):
        print("\n" + format_question(q, i))
        while True:
            raw = ask("   > ").strip()
            if not raw and not q.get("required"):
                print("   skipped")
                break
            try:
                _store_answers(job, [(q, validate_answer(q, raw))])
                break
            except ValueError as exc:
                print(f"   invalid: {exc}")
    return len(todo)


# ------------------------------------------------------------------------------ CLI


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("questions", help="interactive question session for a job",
                              description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("job", help="job folder name, slug or path")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="print pending questions")
    mode.add_argument("--json", action="store_true", help="print pending questions as JSON")
    mode.add_argument("--add", metavar="FILE", help="append questions from a JSON file ('-' = stdin)")
    mode.add_argument("--answer", metavar="ID=VALUE", action="append",
                      help="record an answer given by the user (repeatable)")
    p.set_defaults(func=run)
    return p


def run(args: argparse.Namespace) -> int:
    job = wc.resolve_job(args.job)
    ref = wc.job_ref(job)
    if args.add or args.answer:
        agents.check_answers(job)
    if args.add:
        text = sys.stdin.read() if args.add == "-" else Path(args.add).read_text(encoding="utf-8")
        try:
            n = add_questions(job, json.loads(text))
        except (ValueError, json.JSONDecodeError) as exc:
            wc.eprint(f"error: invalid questions: {exc}")
            return 1
        print(f"Added {n} question(s) to {ref}")
        return 0
    if args.answer:
        try:
            record_answers(job, args.answer)
        except ValueError as exc:
            wc.eprint(f"error: {exc}")
            return 1
        print(f"Recorded {len(args.answer)} answer(s) in {ref}.")
        return 0
    questions, answers = load(job)
    todo = pending(questions, answers)
    if args.json:
        print(json.dumps(todo, ensure_ascii=False, indent=2))
        return 0
    if args.list or not todo:
        _print_pending(todo)
        return 0
    if not sys.stdin.isatty():
        _print_pending(todo)
        if any(q.get("required") for q in todo):
            wc.eprint("Pending required questions need the user's answers: run this command in a "
                      "terminal or relay them and record with --answer id=value.")
            return 2
        return 0
    print(f"Questions of {ref}")
    ask_interactively(job)
    left = [q for q in pending(*load(job)) if q.get("required")]
    print(f"\nAnswers recorded in {ref}. {len(left)} required question(s) still pending.")
    return 2 if left else 0


def _print_pending(todo: list[dict]) -> None:
    if not todo:
        print("No pending questions.")
        return
    print(f"{len(todo)} pending question(s):")
    for i, q in enumerate(todo, 1):
        print(format_question(q, i))


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "questions"))
