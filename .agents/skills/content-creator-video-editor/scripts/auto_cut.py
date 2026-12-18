#!/usr/bin/env python3
"""Rough cut: keep the speech, drop silences and long pauses (jump cuts), and write an
edit.json skeleton to refine.

Usage:
  python scripts/auto_cut.py work/take1.words.json --src-file raw/take1.mp4
         [--edit edit.json] [--preset general] [--max-gap 0.35] [--pad-in 0.06] [--pad-out 0.12]
         [--drop 12-18,40-41]   # word index ranges to remove (retakes, fillers, mistakes)

Each run rebuilds "segments" (and "sources"/"words" for this clip) and keeps everything else
already in edit.json. The kept speech is printed with OUTPUT word indices, the ones edit.json uses.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load_json, map_words, probe, total_duration, write_json  # noqa: E402

DEFAULT_EDIT = {
    "preset": "general",
    "output": {"path": "render/final.mp4", "width": 1080, "height": 1920, "fps": 30, "lufs": -14},
    "style": {"fonts_dir": None, "fonts": {"caption": None, "keyword": None},
              "colors": {"text": None, "accent": None, "highlight": None, "outline": None}},
    "sources": {}, "words": {}, "segments": [],
    "color": {}, "look": {}, "voice": "off",
    "captions": {"enabled": True, "keywords": [], "pairs": [], "hide": [], "fixes": {}},
    "effects": [], "overlays": [], "sfx": [], "music": None,
}


def parse_drop(spec: str | None) -> set[int]:
    out: set[int] = set()
    for part in filter(None, (spec or "").split(",")):
        a, _, b = part.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("words_json")
    ap.add_argument("--src-file", required=True, help="the clip the words belong to")
    ap.add_argument("--src-id", default="A")
    ap.add_argument("--edit", default="edit.json")
    ap.add_argument("--preset", default=None)
    ap.add_argument("--max-gap", type=float, default=0.35, help="pauses longer than this are cut (s)")
    ap.add_argument("--pad-in", type=float, default=0.06)
    ap.add_argument("--pad-out", type=float, default=0.12)
    ap.add_argument("--min-seg", type=float, default=0.25)
    ap.add_argument("--drop", default=None, help="SOURCE word index ranges to remove, e.g. 12-18,40")
    args = ap.parse_args()

    edit_path = Path(args.edit)
    base = edit_path.resolve().parent
    edit = load_json(edit_path) if edit_path.exists() else json.loads(json.dumps(DEFAULT_EDIT))
    if args.preset:
        edit["preset"] = args.preset
    data = load_json(Path(args.words_json))
    words = [w for i, w in enumerate(data["words"]) if i not in parse_drop(args.drop)]
    dur = probe(Path(args.src_file))["duration"] or (words[-1]["end"] if words else 0)

    runs: list[list[float]] = []
    for w in words:
        if runs and w["start"] - runs[-1][1] <= args.max_gap:
            runs[-1][1] = max(runs[-1][1], w["end"])
        else:
            runs.append([w["start"], w["end"]])
    segs = []
    for a, b in runs:
        a, b = max(0.0, a - args.pad_in), min(dur, b + args.pad_out)
        if segs and a <= segs[-1]["out"]:
            segs[-1]["out"] = round(b, 3)
        elif b - a >= args.min_seg:
            segs.append({"src": args.src_id, "in": round(a, 3), "out": round(b, 3), "zoom": 1.0})

    def rel(p: str) -> str:
        try:
            return str(Path(p).resolve().relative_to(base))
        except ValueError:
            return str(Path(p).resolve())

    edit["sources"][args.src_id] = rel(args.src_file)
    edit["words"][args.src_id] = rel(args.words_json)
    edit["segments"] = [s for s in edit.get("segments", []) if s["src"] != args.src_id] + segs
    write_json(edit_path, edit)

    out_words = map_words(edit, base)
    print(f"{edit_path}: {len(segs)} segments, {dur:.1f}s → {total_duration(edit['segments']):.1f}s "
          f"({len(out_words)} words kept)\n")
    print("Output timeline (index|time word) — edit.json refers to these indices:")
    line = []
    for w in out_words:
        line.append(f"[{w['i']}|{w['start']:.2f}]{w['word']}")
        if len(line) == 10:
            print(" ".join(line))
            line = []
    if line:
        print(" ".join(line))
    return 0


if __name__ == "__main__":
    sys.exit(main())
