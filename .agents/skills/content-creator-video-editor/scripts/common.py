"""Shared helpers: locate ffmpeg/ffprobe, run commands, probe media, read fonts, map the edit timeline.

Works with a system ffmpeg or, as a fallback, the static binary shipped by the
`imageio-ffmpeg` Python package (which has no ffprobe, so probing falls back to
parsing `ffmpeg -i` output).
"""

from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path


class MissingDependency(RuntimeError):
    pass


def find_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # noqa: BLE001
        raise MissingDependency(
            "ffmpeg not found. Install it (apt install ffmpeg | brew install ffmpeg | "
            "winget install ffmpeg) or `pip install imageio-ffmpeg`. "
            "Run scripts/check_deps.py for details."
        ) from exc


def find_ffprobe() -> str | None:
    return shutil.which("ffprobe")


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    """Run a command, capturing text output (ffmpeg writes its logs to stderr)."""
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if check and proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-15:])
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd[:6])}...\n{tail}")
    return proc


# Phones record HDR by default (HLG); untouched, it looks grey and washed out in an SDR edit.
HDR_TRANSFERS = ("arib-std-b67", "smpte2084")


def is_hdr(info: dict) -> bool:
    return info.get("transfer") in HDR_TRANSFERS


def _parse_rate(value: str | None) -> float | None:
    if not value or value in ("0/0", "N/A"):
        return None
    if "/" in value:
        num, den = value.split("/", 1)
        try:
            return round(float(num) / float(den), 3) if float(den) else None
        except ValueError:
            return None
    try:
        return float(value)
    except ValueError:
        return None


def probe(path: Path) -> dict:
    """Return duration, resolution, fps, codecs, transfer curve and whether there is audio."""
    ffprobe = find_ffprobe()
    if ffprobe:
        proc = run([ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
        data = json.loads(proc.stdout or "{}")
        info: dict = {"duration": None, "width": None, "height": None, "fps": None,
                      "video_codec": None, "transfer": None, "matrix": None, "has_audio": False, "audio_codec": None,
                      "sample_rate": None}
        fmt = data.get("format", {})
        if fmt.get("duration"):
            info["duration"] = round(float(fmt["duration"]), 3)
        for st in data.get("streams", []):
            if st.get("codec_type") == "video" and info["width"] is None:
                info.update(width=st.get("width"), height=st.get("height"),
                            fps=_parse_rate(st.get("avg_frame_rate")) or _parse_rate(st.get("r_frame_rate")),
                            video_codec=st.get("codec_name"), transfer=st.get("color_transfer"),
                            matrix=st.get("color_space"))
                rotation = _rotation_from_stream(st)
                if rotation in (90, 270, -90, -270):
                    info["width"], info["height"] = info["height"], info["width"]
            elif st.get("codec_type") == "audio" and not info["has_audio"]:
                info.update(has_audio=True, audio_codec=st.get("codec_name"),
                            sample_rate=int(st["sample_rate"]) if st.get("sample_rate") else None)
        return info
    return _probe_with_ffmpeg(path)


def _rotation_from_stream(st: dict) -> int:
    tags = st.get("tags") or {}
    if "rotate" in tags:
        try:
            return int(tags["rotate"])
        except ValueError:
            return 0
    for side in st.get("side_data_list") or []:
        if "rotation" in side:
            try:
                return int(side["rotation"])
            except (TypeError, ValueError):
                return 0
    return 0


def _probe_with_ffmpeg(path: Path) -> dict:
    proc = run([find_ffmpeg(), "-hide_banner", "-i", str(path)], check=False)
    err = proc.stderr
    info: dict = {"duration": None, "width": None, "height": None, "fps": None,
                  "video_codec": None, "transfer": None, "matrix": None, "has_audio": False, "audio_codec": None,
                  "sample_rate": None}
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if m:
        h, mi, s = m.groups()
        info["duration"] = round(int(h) * 3600 + int(mi) * 60 + float(s), 3)
    m = re.search(r"Stream #\S+.*?Video: (\w+).*?, (\d{2,5})x(\d{2,5})", err)
    if m:
        info["video_codec"], info["width"], info["height"] = m.group(1), int(m.group(2)), int(m.group(3))
        line = err[m.start():].splitlines()[0]
        info["transfer"] = next((t for t in HDR_TRANSFERS if t in line), None)
        info["matrix"] = next((m_ for m_ in ("bt2020nc", "bt470bg", "smpte170m", "bt709") if m_ in line), None)
    m = re.search(r"(\d+(?:\.\d+)?) fps", err)
    if m:
        info["fps"] = float(m.group(1))
    m = re.search(r"rotate\s*:\s*(-?\d+)|rotation of (-?\d+(?:\.\d+)?)", err)
    if m and info["width"]:
        rot = int(float(m.group(1) or m.group(2)))
        if rot % 180 != 0:
            info["width"], info["height"] = info["height"], info["width"]
    m = re.search(r"Stream #\S+.*?Audio: (\w+).*?, (\d+) Hz", err)
    if m:
        info.update(has_audio=True, audio_codec=m.group(1), sample_rate=int(m.group(2)))
    return info


def fmt_ts(seconds: float) -> str:
    """12.345 -> '00:12.35' (mm:ss.cc), compact for short-form timelines."""
    seconds = max(0.0, seconds)
    m, s = divmod(seconds, 60)
    return f"{int(m):02d}:{s:05.2f}"


def is_url(value: str) -> bool:
    return bool(re.match(r"^https?://", value.strip(), re.I))


def slugify(text: str, max_len: int = 60) -> str:
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE).strip().lower()
    text = re.sub(r"[\s_-]+", "-", text)
    return (text[:max_len].strip("-")) or "video"


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def eprint(*args) -> None:
    print(*args, file=sys.stderr)


# ------------------------------------------------------------------------ fonts

def read_font(path: Path) -> dict | None:
    """Names, weights and glyph widths of a TTF/OTF, read from its tables (stdlib only).

    "names" are the strings libass accepts as a font name; "variable" fonts are flagged because
    libass renders only their default weight.
    """
    try:
        data = path.read_bytes()
        n_tables = struct.unpack(">H", data[4:6])[0]
        tables = {}
        for k in range(n_tables):
            tag, _, off, length = struct.unpack(">4sLLL", data[12 + 16 * k:28 + 16 * k])
            tables[tag.decode("latin-1")] = (off, length)
        base = tables["name"][0]
        _, count, str_off = struct.unpack(">HHH", data[base:base + 6])
        ids: dict[int, list[str]] = {}
        for k in range(count):
            plat, _, _, nid, length, off = struct.unpack(">6H", data[base + 6 + 12 * k:base + 18 + 12 * k])
            if nid in (1, 2, 4, 6, 16, 17):
                raw = data[base + str_off + off:base + str_off + off + length]
                text = raw.decode("utf-16-be" if plat in (0, 3) else "latin-1", "ignore").strip("\x00 ")
                if text and text not in ids.setdefault(nid, []):
                    ids[nid].append(text)
    except (OSError, struct.error, KeyError):
        return None
    names = list(dict.fromkeys(ids.get(4, []) + ids.get(1, []) + ids.get(6, []) + ids.get(16, [])))
    return {"path": str(path), "use": (ids.get(4) or ids.get(1) or [path.stem])[0], "names": names,
            "family": (ids.get(16) or ids.get(1) or [path.stem])[0],
            "style": (ids.get(17) or ids.get(2) or [""])[0], "variable": "fvar" in tables}


def font_metrics(path: str, text: str) -> tuple[float, float] | None:
    """(width of `text`, line height) in em units. libass sizes fonts by line height, so the same ASS size
    gives very different letters per font; with the line height a size in px means the same for all."""
    try:
        data = Path(path).read_bytes()
        t = {data[12 + 16 * k:16 + 16 * k].decode("latin-1"): struct.unpack(">L", data[20 + 16 * k:24 + 16 * k])[0]
             for k in range(struct.unpack(">H", data[4:6])[0])}
        upem = struct.unpack(">H", data[t["head"] + 18:t["head"] + 20])[0]
        asc, desc = struct.unpack(">hh", data[t["hhea"] + 4:t["hhea"] + 8])
        n_hm = struct.unpack(">H", data[t["hhea"] + 34:t["hhea"] + 36])[0]
        if "OS/2" in t:
            win = struct.unpack(">HH", data[t["OS/2"] + 74:t["OS/2"] + 78])
            if sum(win):
                asc, desc = win[0], -win[1]
        cmap = t["cmap"]
        sub = None
        for k in range(struct.unpack(">H", data[cmap + 2:cmap + 4])[0]):
            off = cmap + struct.unpack(">L", data[cmap + 8 + 8 * k:cmap + 12 + 8 * k])[0]
            if struct.unpack(">H", data[off:off + 2])[0] == 4:
                sub = off
        if sub is None:
            return None
        seg = struct.unpack(">H", data[sub + 6:sub + 8])[0] // 2
        ends = struct.unpack(f">{seg}H", data[sub + 14:sub + 14 + 2 * seg])
        p = sub + 16 + 2 * seg
        starts = struct.unpack(f">{seg}H", data[p:p + 2 * seg])
        deltas = struct.unpack(f">{seg}h", data[p + 2 * seg:p + 4 * seg])
        ro_pos = p + 4 * seg
        ranges = struct.unpack(f">{seg}H", data[ro_pos:ro_pos + 2 * seg])
        units = 0
        for ch in map(ord, text):
            gid = 0
            for k in range(seg):
                if starts[k] <= ch <= ends[k]:
                    if ranges[k]:
                        q = ro_pos + 2 * k + ranges[k] + 2 * (ch - starts[k])
                        gid = struct.unpack(">H", data[q:q + 2])[0]
                        gid = (gid + deltas[k]) & 0xFFFF if gid else 0
                    else:
                        gid = (ch + deltas[k]) & 0xFFFF
                    break
            hm = t["hmtx"] + 4 * min(gid, n_hm - 1)
            units += struct.unpack(">H", data[hm:hm + 2])[0]
        return units / upem, (asc - desc) / upem
    except (OSError, struct.error, KeyError, ZeroDivisionError):
        return None


def kit_fonts(folder: Path | None) -> list[dict]:
    """Fonts in a folder (recursive). A variable file is skipped when static weights sit beside it."""
    if not folder or not Path(folder).is_dir():
        return []
    out = []
    for f in sorted(Path(folder).rglob("*")):
        if f.suffix.lower() not in (".ttf", ".otf"):
            continue
        font = read_font(f)
        if font and not (font["variable"] and (f.parent / "static").is_dir()):
            out.append(font)
    return out


def system_fonts() -> list[dict]:
    """Installed fonts through fontconfig, when the machine has it."""
    if not shutil.which("fc-list"):
        return []
    out = []
    for line in run(["fc-list", "--format", "%{file}\t%{family}\t%{fullname}\n"], check=False).stdout.splitlines():
        path, family, full = (line.split("\t") + ["", ""])[:3]
        names = [n.strip() for n in (full + "," + family).split(",") if n.strip()]
        if names:
            out.append({"path": path, "use": names[0], "names": names, "variable": False})
    return out


def find_font(name: str, fonts: list[dict]) -> dict | None:
    return next((f for f in fonts if name.lower() in (n.lower() for n in f["names"])), None)


# ---------------------------------------------------------------- edit timeline

def load_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def segment_offsets(segments: list[dict]) -> list[float]:
    """Output start time of each segment (segments play back to back)."""
    offs, t = [], 0.0
    for s in segments:
        offs.append(round(t, 4))
        t += seg_len(s)
    return offs


def seg_len(s: dict) -> float:
    """Output length of a segment (speed 2 = twice as fast = half as long)."""
    return (float(s["out"]) - float(s["in"])) / float(s.get("speed", 1.0))


def total_duration(segments: list[dict]) -> float:
    return round(sum(seg_len(s) for s in segments), 4)


def load_words(edit: dict, base: Path) -> dict[str, list[dict]]:
    """edit['words'] is {source_id: path-to-words.json}; returns source-time words per source."""
    out: dict[str, list[dict]] = {}
    for src, rel in (edit.get("words") or {}).items():
        data = load_json(resolve(base, rel))
        out[src] = data["words"] if isinstance(data, dict) else data
    return out


def map_words(edit: dict, base: Path) -> list[dict]:
    """Words on the OUTPUT timeline, in order, with a stable index used by edit.json
    ("w12" = start of word 12, "w12e" = its end). Words cut out of the edit disappear."""
    words_by_src = load_words(edit, base)
    fixes = {int(k): v for k, v in ((edit.get("captions") or {}).get("fixes") or {}).items()}
    mapped = []
    prev: tuple[str, float] | None = None
    for seg, off in zip(edit["segments"], segment_offsets(edit["segments"])):
        a, b, sp = float(seg["in"]), float(seg["out"]), float(seg.get("speed", 1.0))
        for w in words_by_src.get(seg["src"], []):
            if a <= w["start"] < b:
                # Pause before this word in the RAW clip: the cut removes it from the timeline, but it
                # still marks where a phrase ended. None = other clip, or jumped back (a new phrase).
                gap = w["start"] - prev[1] if prev and prev[0] == seg["src"] else None
                prev = (seg["src"], w["end"])
                mapped.append({"start": round(off + (w["start"] - a) / sp, 3),
                               "end": round(off + (min(w["end"], b) - a) / sp, 3),
                               "word": w["word"], "src_start": w["start"],
                               "src_gap": None if gap is None or gap < -0.05 else round(gap, 3)})
    for i, w in enumerate(mapped):
        w["i"] = i
        if i in fixes:
            w["word"] = fixes[i]
    return mapped


def resolve_time(spec, words: list[dict]) -> float:
    """A time is seconds on the output timeline, or 'wN' (start of word N), 'wNe' (end),
    optionally with an offset: 'w12+0.2', 'w12e-0.05'."""
    if isinstance(spec, (int, float)):
        return float(spec)
    m = re.fullmatch(r"w(\d+)(e?)([+-][\d.]+)?", str(spec).strip())
    if not m:
        raise SystemExit(f"Bad time spec: {spec!r} (use seconds, 'w12', 'w12e' or 'w12+0.2')")
    idx = int(m.group(1))
    if idx >= len(words):
        raise SystemExit(f"Word index {idx} out of range (0-{len(words) - 1}); run render.py --timeline")
    w = words[idx]
    return (w["end"] if m.group(2) else w["start"]) + float(m.group(3) or 0)


def resolve(base: Path, rel: str) -> Path:
    p = Path(rel).expanduser()
    return p if p.is_absolute() else (base / p)


def hex_to_ass(hex_color: str, alpha: int = 0) -> str:
    """'#FFB938' -> '&H0038B9FF' (ASS is &HAABBGGRR, alpha 0 = opaque)."""
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()
