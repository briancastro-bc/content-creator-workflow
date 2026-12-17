#!/usr/bin/env python3
"""Report which analysis capabilities are available and how to enable the rest.

Usage: python scripts/check_deps.py [--json]

Exit code 0 when the core (ffmpeg) is available, 1 otherwise.
"""

from __future__ import annotations

import importlib.util
import json
import platform
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import MissingDependency, find_ffmpeg  # noqa: E402


def has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def main() -> int:
    as_json = "--json" in sys.argv
    try:
        ffmpeg = find_ffmpeg()
    except MissingDependency:
        ffmpeg = None

    caps = {
        "ffmpeg (core: cuts, frames, contact sheets, loudness, silences)": bool(ffmpeg),
        "ffprobe (exact metadata; optional, ffmpeg parsing is the fallback)": bool(shutil.which("ffprobe")),
        "yt-dlp (download from URLs)": has_module("yt_dlp") or bool(shutil.which("yt-dlp")),
        "faster-whisper or openai-whisper (word-level transcript)": has_module("faster_whisper") or has_module("whisper"),
        "librosa + numpy (tempo, beats, onsets, cut-to-beat sync)": has_module("librosa") and has_module("numpy"),
    }

    system = platform.system()
    ffmpeg_hint = {
        "Linux": "sudo apt install ffmpeg   (or: pip install imageio-ffmpeg)",
        "Darwin": "brew install ffmpeg      (or: pip install imageio-ffmpeg)",
        "Windows": "winget install ffmpeg    (or: pip install imageio-ffmpeg)",
    }.get(system, "pip install imageio-ffmpeg")

    hints = {
        "one_shot_venv": (
            "uv venv .venv-video && uv pip install --python .venv-video "
            "-r <skill>/scripts/requirements.txt   # then run scripts with .venv-video/bin/python"
        ),
        "pip": "python -m pip install -r <skill>/scripts/requirements.txt",
        "ffmpeg": ffmpeg_hint,
    }

    if as_json:
        print(json.dumps({"ffmpeg": ffmpeg, "capabilities": caps, "install": hints}, indent=2))
    else:
        print(f"Python {platform.python_version()} on {system}")
        print(f"ffmpeg binary: {ffmpeg or 'NOT FOUND'}\n")
        for name, ok in caps.items():
            print(f"  [{'x' if ok else ' '}] {name}")
        missing = [n for n, ok in caps.items() if not ok]
        if missing:
            print("\nTo enable what is missing:")
            for key, cmd in hints.items():
                print(f"  {key}: {cmd}")
            print("\nThe analysis still runs with whatever is available; missing parts are skipped and noted.")
    return 0 if ffmpeg else 1


if __name__ == "__main__":
    sys.exit(main())
