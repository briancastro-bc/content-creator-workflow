#!/usr/bin/env python3
"""Video workflow CLI — vertical short-form edits (Reels / TikTok / Shorts).

    python scripts/wf.py <command> [options]
    python scripts/wf.py <command> --help

Typical flow:
    doctor → projects → new → ingest → questions → (edit with the skills) → scene → render → qa → status

Several agents can work in parallel: each one has an identity (`whoami`, `--agent ID`) and owns its
jobs; commands on somebody else's job, or on a closed one, are refused (exit 3). `claim` / `release`
change the owner.

Multi-project workspace: in/<project>/[<edit>/], out/<project>/<edit>/, jobs/<project>/<job>/,
fonts|sfx|video-references|frame-references|training/<project>/ (+ _shared/). `--root DIR` (or WF_ROOT)
points the CLI at another workspace (scratch copies, tests).

AGENTS.md is the source of truth for AI agents; `sync-agents` copies it to CLAUDE.md.

No command ever adds a watermark, logo or "made with" text to a video.
"""

from __future__ import annotations

import argparse
import importlib
import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import identity  # noqa: E402
import wf_common as wc  # noqa: E402

# Module per subcommand, in the order they appear in --help.
MODULES = ["doctor", "projects", "status", "agents", "new_job", "ingest", "questions", "sfx", "fonts", "refs", "training",
           "fetch", "scene", "render", "qa", "sync_agents"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wf.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, help="workspace root (default: $WF_ROOT or the repository)")
    agent_help = "identity of the calling agent (default: $WF_AGENT_ID or the session of the provider)"
    parser.add_argument("--agent", metavar="ID", help=agent_help)
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")
    for name in MODULES:
        importlib.import_module(name).add_parser(sub)
    for command in sub.choices.values():  # also accepted after the command
        command.add_argument("--agent", metavar="ID", default=argparse.SUPPRESS, help=agent_help)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.root:
        if not args.root.is_dir():
            wc.eprint(f"error: --root {args.root} is not a directory")
            return 1
        os.environ["WF_ROOT"] = str(args.root.expanduser().resolve())
    if args.agent is not None:
        try:
            os.environ["WF_AGENT_ID"] = identity.normalize_agent_id(args.agent)
        except ValueError as exc:
            wc.eprint(f"error: --agent: {exc}")
            return 1
    return wc.dispatch(args)


def _terminated(signum: int, _frame: object) -> None:
    """SIGTERM (e.g. an agent harness timeout) unwinds like an error: engines stopped, partials removed."""
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _terminated)
    # Closing the terminal: engines lead their own session, so nothing else would stop them (nohup still works).
    if hasattr(signal, "SIGHUP") and signal.getsignal(signal.SIGHUP) != signal.SIG_IGN:
        signal.signal(signal.SIGHUP, _terminated)
    sys.exit(main())
