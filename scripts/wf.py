#!/usr/bin/env python3
"""Video workflow CLI — vertical short-form edits (Reels / TikTok / Shorts).

    python scripts/wf.py <command> [options]
    python scripts/wf.py <command> --help

Typical flow:
    doctor → projects → new → ingest → questions → (edit with the skills) → render → qa → status

Multi-project workspace: in/<project>/[<edit>/], out/<project>/<edit>/, jobs/<project>/<job>/,
fonts|sfx|video-references|frame-references/<project>/ (+ _shared/). `--root DIR` (or WF_ROOT)
points the CLI at another workspace (scratch copies, tests).

AGENTS.md is the source of truth for AI agents; `sync-agents` copies it to CLAUDE.md.

No command ever adds a watermark, logo or "made with" text to a video.
"""

from __future__ import annotations

import argparse
import importlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wf_common as wc  # noqa: E402

# Module per subcommand, in the order they appear in --help.
MODULES = ["doctor", "projects", "status", "new_job", "ingest", "questions", "sfx", "fonts", "refs", "fetch", "render", "qa",
           "sync_agents"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wf.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, help="workspace root (default: $WF_ROOT or the repository)")
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")
    for name in MODULES:
        importlib.import_module(name).add_parser(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.root:
        if not args.root.is_dir():
            wc.eprint(f"error: --root {args.root} is not a directory")
            return 1
        os.environ["WF_ROOT"] = str(args.root.expanduser().resolve())
    return wc.dispatch(args)


if __name__ == "__main__":
    sys.exit(main())
