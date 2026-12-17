"""Capability report: what this machine can do for the workflow. Installs nothing.

    wf.py doctor [--json]

Checks python, ffmpeg (libass, libx264/libx265, hardware encoders, ebur128), ffprobe,
imageio-ffmpeg, node/npx, yt-dlp, faster-whisper, fontTools, CPU, RAM, free disk, GPU and
the project skills, then estimates the highest feasible rung of the resolution ladder.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import re
import shutil
import sys
from typing import Any

import wf_common as wc

HW_ENCODERS = ["h264_nvenc", "hevc_nvenc", "h264_qsv", "hevc_qsv", "h264_vaapi", "hevc_vaapi",
               "h264_amf", "hevc_amf", "h264_videotoolbox", "hevc_videotoolbox"]


def ram_gb() -> float | None:
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 1024**2, 1)
    except OSError:
        pass
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3, 1)
    except (ValueError, OSError, AttributeError):
        return None


def parse_ffmpeg_caps(encoders: str, filters: str, version: str) -> dict:
    """Capabilities from ``ffmpeg -encoders``/``-filters``/``-version`` output (pure)."""
    enc = set(re.findall(r"^\s*[VAS][\w.]{5}\s+(\S+)", encoders, re.M))
    flt = set(re.findall(r"^\s*[\w.|]{2,3}\s+(\S+)\s", filters, re.M))
    first = version.splitlines()[0] if version else ""
    return {
        "version": first.replace("ffmpeg version ", "").split(" Copyright")[0].strip() or None,
        "libx264": "libx264" in enc, "libx265": "libx265" in enc, "aac": "aac" in enc,
        "libass": "ass" in flt or "subtitles" in flt or "--enable-libass" in version,
        "ebur128": "ebur128" in flt, "drawbox": "drawbox" in flt,
        "hw_encoders": [e for e in HW_ENCODERS if e in enc],
    }


def ffmpeg_caps(exe: str) -> dict:
    return parse_ffmpeg_caps(wc.run([exe, "-hide_banner", "-encoders"]).stdout,
                             wc.run([exe, "-hide_banner", "-filters"]).stdout,
                             wc.run([exe, "-version"]).stdout)


def estimate_rung(caps: dict, rungs: list[dict], min_free_gb: float) -> dict:
    """Highest feasible rung from ffmpeg presence, RAM and free disk (pure heuristic)."""
    if not caps.get("ffmpeg"):
        return {"rung": None, "reason": "render unavailable: ffmpeg missing"}
    if not caps.get("libx264"):
        return {"rung": None, "reason": "render unavailable: ffmpeg lacks libx264"}
    if (caps.get("disk_free_gb") or 0) < min_free_gb:
        return {"rung": None, "reason": f"less than {min_free_gb} GB free disk"}
    ram = caps.get("ram_gb") or 0
    names = [r["name"] for r in rungs]
    if ram >= 12 or caps.get("hw_encoders"):
        pick = 0
    elif ram >= 6:
        pick = min(1, len(names) - 1)
    else:
        pick = len(names) - 1
    return {"rung": names[pick], "reason": f"{ram} GB RAM, ffmpeg with libx264"}


def gather() -> dict:
    """Collect every capability (side effects: subprocess calls)."""
    cfg = wc.load_config(wc.current_workspace().config_path)
    ffmpeg = wc.find_ffmpeg()
    report: dict[str, Any] = {
        "python": platform.python_version(),
        "ffmpeg": ffmpeg, "ffmpeg_source": None, "ffprobe": wc.find_ffprobe(),
        "imageio_ffmpeg": importlib.util.find_spec("imageio_ffmpeg") is not None,
        "node": shutil.which("node"), "npx": shutil.which("npx"),
        "yt_dlp": "module" if importlib.util.find_spec("yt_dlp") else shutil.which("yt-dlp"),
        "faster_whisper": importlib.util.find_spec("faster_whisper") is not None,
        "fonttools": importlib.util.find_spec("fontTools") is not None,
        "fc_scan": shutil.which("fc-scan"),
        "cpu_count": os.cpu_count(), "ram_gb": ram_gb(),
        "disk_free_gb": round(wc.disk_free_gb(wc.current_workspace().root), 1),
        "gpu": None,
        "skills": sorted(p.name for p in wc.SKILLS_DIR.iterdir() if (p / "SKILL.md").exists())
        if wc.SKILLS_DIR.is_dir() else [],
    }
    if ffmpeg:
        report["ffmpeg_source"] = "system" if shutil.which("ffmpeg") else "imageio-ffmpeg"
        report.update(ffmpeg_caps(ffmpeg))
    if report["node"]:
        report["node_version"] = wc.run([report["node"], "--version"]).stdout.strip()
    smi = shutil.which("nvidia-smi")
    if smi:
        proc = wc.run([smi, "--query-gpu=name,memory.total", "--format=csv,noheader"])
        report["gpu"] = proc.stdout.strip() or None
    report["estimate"] = estimate_rung(report, wc.ladder(cfg), cfg["render"]["min_free_disk_gb"])
    report["hints"] = hints(report)
    return report


def hints(r: dict) -> list[str]:
    out = []
    if not r["ffmpeg"]:
        out.append(f"ffmpeg: {wc.FFMPEG_HINT}")
    elif not r["ffprobe"]:
        out.append("ffprobe missing (probing falls back to `ffmpeg -i`): sudo apt install ffmpeg")
    if not r["fonttools"] or not r["faster_whisper"] or not r["yt_dlp"]:
        out.append(f"python extras (fontTools, faster-whisper, yt-dlp, imageio-ffmpeg): {wc.UV_HINT}")
    if not r["npx"]:
        out.append("node/npx missing: Remotion and HyperFrames need Node.js >= 18")
    return out


def _mark(value: Any) -> str:
    if value is True or (value and value is not False):
        return f"ok   {value if not isinstance(value, bool) else ''}".rstrip()
    return "--   missing"


def format_report(r: dict) -> str:
    rows = [("python", r["python"]), ("ffmpeg", r["ffmpeg"] and f"{r['ffmpeg_source']} {r.get('version') or ''}"),
            ("ffprobe", r["ffprobe"]), ("imageio-ffmpeg", r["imageio_ffmpeg"])]
    if r["ffmpeg"]:
        rows += [("  libx264", r.get("libx264")), ("  libx265", r.get("libx265")),
                 ("  libass", r.get("libass")), ("  ebur128", r.get("ebur128")),
                 ("  hw encoders", ", ".join(r.get("hw_encoders") or []) or False)]
    rows += [("node", r.get("node_version") or r["node"]), ("npx", r["npx"]), ("yt-dlp", r["yt_dlp"]),
             ("faster-whisper", r["faster_whisper"]), ("fontTools", r["fonttools"]), ("fc-scan", r["fc_scan"]),
             ("gpu (nvidia)", r["gpu"])]
    lines = ["Workflow doctor", "=" * 40]
    lines += [f"{name:<16} {_mark(val)}" for name, val in rows]
    lines += [f"{'cpu':<16} {r['cpu_count']}", f"{'ram':<16} {r['ram_gb']} GB",
              f"{'free disk':<16} {r['disk_free_gb']} GB",
              f"{'skills':<16} {len(r['skills'])}: {', '.join(r['skills'])}", "-" * 40]
    est = r["estimate"]
    lines.append(f"highest rung     {est['rung'] or 'render unavailable'} ({est['reason']})")
    if r["hints"]:
        lines.append("\nTo enable missing capabilities (nothing is installed automatically):")
        lines += [f"  - {h}" for h in r["hints"]]
    return "\n".join(lines)


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("doctor", help="report machine capabilities (installs nothing)",
                              description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=run)
    return p


def run(args: argparse.Namespace) -> int:
    report = gather()
    print(json.dumps(report, indent=2) if args.json else format_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "doctor"))
