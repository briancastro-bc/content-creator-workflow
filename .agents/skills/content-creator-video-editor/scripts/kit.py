#!/usr/bin/env python3
"""Inventory the reference kit the workflow supplies: fonts, SFX, music, images, videos, LUTs, notes.

Usage:
  python scripts/kit.py refs/ [raw/ ...] [--out work/kit.json] [--sheets]

Prints what there is and the values the edit needs: the exact font names the render accepts, where each
SFX peaks (to land the hit on the frame), image sizes and transparency, and the brightness of each clip.
--sheets writes a contact sheet per video next to --out, so you can LOOK at references and raw footage.
"""

from __future__ import annotations

import argparse
import array
import math
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import eprint, find_ffmpeg, is_hdr, probe, read_font, run, write_json  # noqa: E402

AUDIO = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac", ".aif", ".aiff"}
IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
VIDEO = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
LUT = {".cube", ".3dl"}
DOC = {".md", ".txt", ".json", ".yml", ".yaml", ".pdf", ".docx", ".csv", ".html", ".css"}
SFX_MAX = 8.0   # seconds; longer audio is probably music
RATE = 8000


def audio_info(ff: str, p: Path) -> dict:
    raw = subprocess.run([ff, "-v", "error", "-i", str(p), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
                         capture_output=True).stdout
    pcm = array.array("h", raw[:len(raw) // 2 * 2])
    if sys.byteorder == "big":
        pcm.byteswap()
    if not pcm:
        return {"duration": 0.0}
    peak = max(1, max(pcm), -min(pcm))
    # loudest 20 ms window, not the loudest sample: that is where the ear places the hit
    win = RATE // 50
    energy = [sum(x * x for x in pcm[k:k + win]) for k in range(0, len(pcm), win)]
    floor = peak * 0.03
    lead = next((k for k, x in enumerate(pcm) if abs(x) > floor), 0) / RATE
    dur = len(pcm) / RATE
    return {"duration": round(dur, 2), "guess": "sfx" if dur <= SFX_MAX else "music",
            "peak_db": round(20 * math.log10(peak / 32768), 1), "silence_before": round(lead, 3),
            "peak_at": round((energy.index(max(energy)) + 0.5) * win / RATE, 2)}


def image_info(ff: str, p: Path) -> dict:
    err = run([ff, "-hide_banner", "-i", str(p)], check=False).stderr
    m = re.search(r"Video: \w+.*?, (\w+)[(,].*?(\d{2,5})x(\d{2,5})", err)
    if not m:
        return {}
    fmt = m.group(1)
    return {"width": int(m.group(2)), "height": int(m.group(3)),
            "alpha": fmt in ("rgba", "bgra", "argb", "ya8", "pal8", "rgba64be", "yuva420p")}


def video_info(ff: str, p: Path) -> dict:
    info = probe(p)
    out = {k: info.get(k) for k in ("width", "height", "fps", "duration", "has_audio")}
    out["hdr"] = is_hdr(info)
    log = run([ff, "-hide_banner", "-i", str(p), "-vf",
               "fps=1,scale=320:-2,format=yuv420p,signalstats,metadata=print:file=-", "-an", "-f", "null", "-"],
              check=False).stdout
    for key, name in (("YAVG", "luma_avg"), ("YLOW", "luma_low"), ("YHIGH", "luma_high")):
        vals = [float(v) for v in re.findall(rf"signalstats\.{key}=([\d.]+)", log)]
        if vals:
            out[name] = round(max(0, (sum(vals) / len(vals) - 16) / 219 * 100))
    return out


def sheet(ff: str, p: Path, dest: Path, dur: float) -> None:
    n = max(1, min(24, math.ceil(dur)))
    run([ff, "-v", "error", "-y", "-i", str(p), "-an", "-vf",
         f"fps={n / max(dur, 0.1):.5f},scale=240:-2:out_color_matrix=bt601:out_range=pc,tile=8x{math.ceil(n / 8)}:padding=3:margin=3:color=white",
         "-frames:v", "1", "-q:v", "3", str(dest)])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--out", default="work/kit.json")
    ap.add_argument("--sheets", action="store_true", help="contact sheet per video")
    args = ap.parse_args()
    ff = find_ffmpeg()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    kit: dict[str, list[dict]] = {k: [] for k in ("fonts", "audio", "images", "videos", "luts", "documents", "other")}
    files: list[Path] = []
    for root in map(Path, args.folders):
        if not root.exists():
            raise SystemExit(f"Not found: {root}")
        files += [root] if root.is_file() else sorted(
            f for f in root.rglob("*") if f.is_file() and not any(x.startswith(".") for x in f.relative_to(root).parts))
    for f in files:
        ext, item = f.suffix.lower(), {"file": str(f)}
        try:
            if ext in (".ttf", ".otf"):
                font = read_font(f)
                kit["fonts"].append({**item, **({k: font[k] for k in ("use", "family", "style", "variable")}
                                                if font else {"error": "unreadable font"})})
            elif ext in AUDIO:
                kit["audio"].append({**item, **audio_info(ff, f)})
            elif ext in IMAGE:
                kit["images"].append({**item, **image_info(ff, f)})
            elif ext in VIDEO:
                v = {**item, **video_info(ff, f)}
                if args.sheets and v.get("duration"):
                    dest = out.parent / f"{f.stem}_sheet.jpg"
                    sheet(ff, f, dest, v["duration"])
                    v["sheet"] = str(dest)
                kit["videos"].append(v)
            else:
                kit["luts" if ext in LUT else "documents" if ext in DOC else "other"].append(item)
        except RuntimeError as exc:
            eprint(f"{f}: could not read it ({str(exc).splitlines()[-1][:120]})")
            kit["other"].append(item)
    write_json(out, kit)
    for group, items in kit.items():
        if not items:
            continue
        print(f"\n{group.upper()} ({len(items)})")
        for it in items:
            rest = "  ".join(f"{k}={v}" for k, v in it.items() if k != "file")
            print(f"  {it['file']}" + (f"  {rest}" if rest else ""))
    if any(f.get("variable") for f in kit["fonts"]):
        print("\nNOTE: variable fonts render only at their default weight. Ask for the static file of the weight you need.")
    if any(v.get("hdr") for v in kit["videos"]):
        print("\nNOTE: HDR clips are converted to SDR by render.py.")
    missing = [n for n, ok in (("fonts", kit["fonts"]), ("SFX", [a for a in kit["audio"] if a.get("guess") == "sfx"]),
                               ("music", [a for a in kit["audio"] if a.get("guess") == "music"]),
                               ("visual references", kit["images"] + kit["videos"])) if not ok]
    if missing:
        print(f"\nNot in the kit: {', '.join(missing)}. Ask for them or propose options; don't invent them.")
    print(f"\nSaved to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
