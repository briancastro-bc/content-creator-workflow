"""Keep the agent instructions in sync: ``AGENTS.md`` (source of truth) → ``CLAUDE.md``.

    wf.py sync-agents            # copy AGENTS.md to CLAUDE.md byte for byte
    wf.py sync-agents --check    # exit 0 when identical, 1 (with a diff) when not
    python scripts/sync_agents.py [--check] [--source FILE] [--target FILE]

Edit only ``AGENTS.md``; never edit ``CLAUDE.md`` by hand. ``--check`` never writes.
"""

from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import agents  # noqa: E402
import wf_common as wc  # noqa: E402

SOURCE = wc.ROOT / "AGENTS.md"
TARGET = wc.ROOT / "CLAUDE.md"
MAX_DIFF_LINES = 60


def diff_summary(source: bytes, target: bytes, max_lines: int = MAX_DIFF_LINES) -> str:
    """Pure: unified diff turning ``target`` into ``source`` ('' when identical), truncated."""
    if source == target:
        return ""
    lines = list(difflib.unified_diff(
        target.decode("utf-8", "replace").splitlines(),
        source.decode("utf-8", "replace").splitlines(),
        fromfile="target", tofile="source", lineterm=""))
    if not lines:  # same text, different bytes (line endings, trailing newline, BOM)
        return "files differ only in bytes (line endings / trailing newline / encoding)"
    if len(lines) > max_lines:
        lines = lines[:max_lines] + [f"... ({len(lines) - max_lines} more diff lines)"]
    return "\n".join(lines)


def _read_source(source: Path) -> bytes:
    if not source.is_file():
        raise wc.WorkflowError(f"{source} not found: AGENTS.md is the source of truth, create it first")
    return source.read_bytes()


def sync(source: Path = SOURCE, target: Path = TARGET) -> bool:
    """Copy ``source`` over ``target`` byte for byte. Returns True when ``target`` changed."""
    data = _read_source(Path(source))
    target = Path(target)
    if target.is_file() and target.read_bytes() == data:
        return False
    wc.write_bytes_atomic(target, data)
    return True


def check(source: Path = SOURCE, target: Path = TARGET) -> str:
    """'' when ``target`` is identical to ``source``, else a human-readable diff summary."""
    data = _read_source(Path(source))
    target = Path(target)
    if not target.is_file():
        return f"{target} is missing"
    return diff_summary(data, target.read_bytes())


# ---------------------------------------------------------------------------- CLI


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("sync-agents", help="copy AGENTS.md to CLAUDE.md (or --check)",
                              description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true", help="only verify they are identical (exit 0/1)")
    p.add_argument("--source", type=Path, default=SOURCE, help="source of truth (default AGENTS.md)")
    p.add_argument("--target", type=Path, default=TARGET, help="synced copy (default CLAUDE.md)")
    p.set_defaults(func=run)
    return p


def run(args: argparse.Namespace) -> int:
    if args.check:
        problem = check(args.source, args.target)
        if problem:
            wc.eprint(f"out of sync: {wc.rel(args.target)} != {wc.rel(args.source)}")
            print(problem)
            wc.eprint("fix: python3 scripts/sync_agents.py")
            return 1
        print(f"in sync: {wc.rel(args.target)} == {wc.rel(args.source)}")
        return 0
    agents.authorize_output(args.target)
    changed = sync(args.source, args.target)
    print(f"{'updated' if changed else 'already in sync'}: {wc.rel(args.target)} ← {wc.rel(args.source)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    return wc.standalone_main(add_parser, "sync-agents", argv)


if __name__ == "__main__":
    sys.exit(main())
