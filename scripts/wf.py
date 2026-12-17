#!/usr/bin/env python3
"""Video workflow CLI — vertical short-form edits (Reels / TikTok / Shorts).

    python scripts/wf.py <command> [options]
    python scripts/wf.py <command> --help

Typical flow:
    doctor → new → ingest → questions → (edit with the skills) → render → qa

AGENTS.md is the source of truth for AI agents; `sync-agents` copies it to CLAUDE.md.

No command ever adds a watermark, logo or "made with" text to a video.
"""

from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wf_common as wc  # noqa: E402

# Module per subcommand, in the order they appear in --help.
MODULES = ["doctor", "new_job", "ingest", "questions", "sfx", "fonts", "refs", "fetch", "render", "qa",
           "sync_agents"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wf.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")
    for name in MODULES:
        importlib.import_module(name).add_parser(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return wc.dispatch(args)


if __name__ == "__main__":
    sys.exit(main())
