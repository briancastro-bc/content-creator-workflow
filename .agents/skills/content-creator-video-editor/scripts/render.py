#!/usr/bin/env python3
"""Render an edit plan (edit.json) into a finished vertical video with ffmpeg.

Usage:
  python scripts/render.py edit.json --timeline       # output-timeline words with indices (plan with them)
  python scripts/render.py edit.json --captions-only  # write render/captions.ass + .srt (CapCut / DaVinci)
  python scripts/render.py edit.json --preview        # fast half-resolution render to check timing
  python scripts/render.py edit.json                  # final render + QA (contact sheet + loudness)

What it does, in order: cuts the segments (jump cuts), converts HDR phone footage to SDR, frames each
one to 9:16 from its native resolution (cover / blur / contain) with static or eased zooms, corrects and
matches color per clip, applies effects (zoom pulse, shake, whip, flash, dip, light, spotlight, invert,
rgb split, black & white, blur), B-roll, the global look (color, LUT, bloom, vignette, grain), overlays
(images, alpha videos, light textures), word-by-word captions with highlighted keywords, cleans the
voice, mixes ducked music + SFX, and normalizes loudness (-14 LUFS, true peak -1 dBTP).

Fonts, colors, LUTs, SFX and music come from the project (edit.json); the skill ships none.

The edit.json schema is documented in references/automation.md.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grade  # noqa: E402
from captions import build_ass, build_srt, caption_style, used_fonts  # noqa: E402
from common import (eprint, find_ffmpeg, find_font, is_hdr, kit_fonts, load_json, map_words, probe,  # noqa: E402
                    resolve, resolve_time, run, segment_offsets, system_fonts, total_duration)

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
EFFECTS = ("zoom", "shake", "whip", "flash", "dip", "light", "spotlight", "invert", "rgb_split", "bw", "blur")
BLENDS = {"screen": "screen", "add": "addition", "multiply": "multiply", "overlay": "overlay",
          "softlight": "softlight"}
EASES = {"linear": "{p}", "in": "{p}*{p}", "out": "(1-(1-{p})*(1-{p}))", "in_out": "{p}*{p}*(3-2*{p})"}
# JPG viewers expect BT.601 full range: without this the QA images show shifted colors
JPG = "in_color_matrix=bt709:out_color_matrix=bt601:out_range=pc"
VOICE = {
    "light": "highpass=f=80,afftdn=nr=8:nf=-45,deesser=i=0.2,"
             "acompressor=threshold=-21dB:ratio=2.5:attack=8:release=160:makeup=1.6,"
             "equalizer=f=3800:t=q:w=1:g=2",
    "strong": "highpass=f=95,afftdn=nr=18:nf=-38,equalizer=f=280:t=q:w=1.1:g=-2.5,deesser=i=0.35,"
              "acompressor=threshold=-25dB:ratio=4:attack=5:release=140:makeup=2.2,"
              "equalizer=f=3800:t=q:w=1:g=3.5",
}


class Graph:
    def __init__(self) -> None:
        self.inputs: list[list[str]] = []
        self.parts: list[str] = []
        self.n = 0

    def input(self, path: Path, pre: list[str] | None = None) -> int:
        self.inputs.append((pre or []) + ["-i", str(path)])
        return len(self.inputs) - 1

    def label(self, prefix: str = "x") -> str:
        self.n += 1
        return f"{prefix}{self.n}"

    def add(self, chain: str) -> None:
        self.parts.append(chain)


def flat_fonts(dest: Path, fonts: list[dict]) -> None:
    """libass reads one flat folder: gather the project's fonts there (fresh on every render)."""
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    for f in fonts:
        shutil.copy2(f["path"], dest / Path(f["path"]).name)


def check_fonts(names: list[str], declared: bool, kit: list[dict], final: bool) -> dict[str, str]:
    """libass replaces an unknown font SILENTLY, so check the names first. Returns name -> file."""
    if not declared:
        eprint("WARNING: no caption font declared (style.fonts.caption). Using a system sans font: ask for "
               "the project's font before the final render.")
    system = system_fonts()
    files, missing = {}, []
    for n in names:
        font = find_font(n, kit) or find_font(n, system)
        if font:
            files[n] = font["path"]
            if font["variable"]:
                eprint(f"WARNING: {n!r} is a variable font; only its default weight is rendered. "
                       "Use a static file for the weight you need.")
        elif declared or n != names[0]:
            missing.append(n)
    if missing:
        have = ", ".join(sorted({f["use"] for f in kit})) or "none (is style.fonts_dir set?)"
        msg = f"font not available: {', '.join(missing)}. Fonts in the project's folder: {have}"
        if final:
            raise SystemExit(f"Stopped: {msg}")
        eprint(f"WARNING: {msg}. The preview uses a default font instead.")
    return files


def has_filter(name: str) -> bool:
    return re.search(rf"\s{name}\s", run([find_ffmpeg(), "-hide_banner", "-filters"], check=False).stdout) is not None


def in_matrix(info: dict) -> str:
    """Untagged footage is BT.709 in practice; ffmpeg would otherwise guess BT.601 and shift the hues."""
    return {"smpte170m": "bt601", "bt470bg": "bt601", "bt2020nc": "bt2020"}.get(info.get("matrix") or "", "bt709")


def to_sdr(info: dict, name: str) -> tuple[str, str]:
    """(scale options, filters after scaling) that bring a clip to 8-bit BT.709 SDR."""
    if is_hdr(info):
        if has_filter("zscale") and has_filter("tonemap"):
            return "", (",format=yuv420p10le,zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,"
                        f"tonemap=mobius:param=0.6:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,{grade.TAG}")
        eprint(f"WARNING: {name} is HDR and this ffmpeg has no zscale/tonemap: it will look grey. Convert it to "
               "SDR first, or install an ffmpeg build with zimg (pip install imageio-ffmpeg).")
    return f":in_color_matrix={in_matrix(info)}:out_color_matrix=bt709:out_range=tv", f",format=yuv420p,{grade.TAG}"


def zoom_window(z: str, fx: str, fy: str, dx: str = "0", dy: str = "0") -> str:
    """Sub-pixel crop of 1/z of the frame: `perspective` interpolates between pixels, so slow moves
    glide instead of stepping the way crop + scale do."""
    x, y = f"(W-W/{z})*{fx}+{dx}", f"(H-H/{z})*{fy}+{dy}"
    return (f"perspective=interpolation=cubic:eval=frame:x0='{x}':y0='{y}':x1='{x}+W/{z}':y1='{y}'"
            f":x2='{x}':y2='{y}+H/{z}':x3='{x}+W/{z}':y3='{y}+H/{z}'")


def framing(s: dict, W: int, H: int, fps: int, d: float, opts: str, post: str) -> str:
    """One scale from the native resolution straight to the zoomed size, so 4K stays sharp when zoomed."""
    z0 = float(s.get("zoom", 1.0))
    z1 = float(s["zoom_to"]) if s.get("zoom_to") is not None else z0
    if min(z0, z1) < 1:
        raise SystemExit("zoom and zoom_to must be >= 1.0 (1.0 fills the frame)")
    fx, fy = float(s.get("focus_x", 0.5)), float(s.get("focus_y", 0.42))
    hi, lo = max(z0, z1), min(z0, z1)
    at = f"x='(in_w-out_w)*{fx}':y='(in_h-out_h)*{fy}'"
    cw, ch = round(W * hi / lo / 2) * 2, round(H * hi / lo / 2) * 2
    chain = (f"scale=w={round(W * hi / 2) * 2}:h={round(H * hi / 2) * 2}:force_original_aspect_ratio=increase"
             f":force_divisible_by=2:flags=lanczos{opts},crop={cw}:{ch}:{at}{post}")
    if hi - lo < 1e-3:
        return chain
    ease = s.get("ease", "in_out")
    if ease not in EASES:
        raise SystemExit(f"Unknown ease {ease!r}. Use: {', '.join(EASES)}")
    n0 = float(s.get("zoom_delay", 0)) * fps
    n = max(1.0, min(float(s.get("zoom_dur", d)), d) * fps - 1)
    e = EASES[ease].format(p=f"clip((on-1-{n0:.2f})/{n:.2f},0,1)")
    z = f"(({z0}+({z1 - z0:.5f})*{e})/{lo})"
    return f"{chain},{zoom_window(z, str(fx), str(fy))},scale={W}:{H}:flags=lanczos"


def env(t0: float, t1: float, a: float, r: float, fps: int) -> str:
    """Eased 0 -> 1 -> 0 envelope between t0 and t1, as an expression of the output frame number."""
    a, r = max(a, 1 / fps), max(r, 1 / fps)
    up, down = f"((on-1)/{fps}-{t0:.4f})/{a:.4f}", f"({t1:.4f}-(on-1)/{fps})/{r:.4f}"
    p = f"clip(min({up},{down}),0,1)"
    return EASES["in_out"].format(p=p)


def camera(effects: list[tuple[dict, float, float]], W: int, fps: int) -> str | None:
    """All zoom pulses, shakes and whips as one virtual camera (a single resample)."""
    z, fx, fy, dx, dy, sx, sy, on = ["1"], ["0.5"], ["0.42"], ["0"], ["0"], ["0"], ["0"], []
    for e, t0, t1 in effects:
        kind, live = e["type"], f"between((on-1)/{fps},{t0:.4f},{t1:.4f})"
        on.append(f"between(t,{t0:.3f},{t1:.3f})")
        if kind == "zoom":
            a = min(float(e.get("attack", 0.12)), (t1 - t0) / 2)
            r = min(float(e.get("release", 0.15)), (t1 - t0) / 2)
            z.append(f"{float(e.get('scale', 1.15)) - 1:.4f}*{env(t0, t1, a, r, fps)}")
            fx.append(f"{live}*{float(e.get('focus_x', 0.5)) - 0.5:.3f}")
            fy.append(f"{live}*{float(e.get('focus_y', 0.42)) - 0.42:.3f}")
        elif kind == "shake":
            amp = float(e.get("amount", 16)) * W / 1080
            fall = f"{live}*exp(-3*((on-1)/{fps}-{t0:.4f})/{t1 - t0:.4f})"
            z.append(f"{2.4 * amp / W:.4f}*{fall}")      # zoom in just enough to hide the borders
            dx.append(f"{amp:.2f}*{fall}*sin(((on-1)/{fps}-{t0:.4f})*71+1)")
            dy.append(f"{amp:.2f}*{fall}*cos(((on-1)/{fps}-{t0:.4f})*93)")
        else:
            T, h = (t0 + t1) / 2, (t1 - t0) / 2
            q = f"(1-abs((on-1)/{fps}-{T:.4f})/{h:.4f})"
            way = {"left": 1, "right": -1, "up": 1, "down": -1}[e.get("dir", "left")]
            slide = f"{live}*{0.2 * way}*{q}*{q}*if(lt((on-1)/{fps},{T:.4f}),1,-1)"
            (sy if e.get("dir") in ("up", "down") else sx).append(slide)
    if not on:
        return None
    zz = f"({'+'.join(z)})"
    x = f"clip((W-W/{zz})*({'+'.join(fx)})+{'+'.join(dx)},0,W-W/{zz})+W*({'+'.join(sx)})"
    y = f"clip((H-H/{zz})*({'+'.join(fy)})+{'+'.join(dy)},0,H-H/{zz})+H*({'+'.join(sy)})"
    return (f"perspective=interpolation=cubic:eval=frame:x0='{x}':y0='{y}':x1='{x}+W/{zz}':y1='{y}'"
            f":x2='{x}':y2='{y}+H/{zz}':x3='{x}+W/{zz}':y3='{y}+H/{zz}':enable='{'+'.join(on)}'")


def fill(color: str, a: float, en: str) -> str:
    """Mix the frame towards a flat color. (drawbox would blend chroma several times per pixel and tint it.)"""
    h = {"white": "ffffff", "black": "000000"}.get(color.lower(), color.lstrip("#").removeprefix("0x"))
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        raise SystemExit(f"Unknown color {color!r}. Use white, black or a hex value like #FFB938")
    r, g_, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    y = 0.2126 * r + 0.7152 * g_ + 0.0722 * b
    yuv = 16 + 219 * y, 128 + 224 * (b - y) / 1.8556, 128 + 224 * (r - y) / 1.5748
    return "lutyuv=" + ":".join(f"{c}='val*{1 - a:.4f}+{v * a:.3f}'" for c, v in zip("yuv", yuv)) + f":{en}"


def color_steps(color: str, t0: float, n: int, level, fps: int) -> str:
    """A color fill whose opacity changes frame by frame: level(0..1) -> 0..1."""
    out = []
    for k in range(n):
        a = level(k / max(1, n - 1))
        if a > 0.01:
            f0 = round(t0 * fps) + k
            out.append(fill(color, a, f"enable='between(t,{(f0 - 0.5) / fps:.4f},{(f0 + 0.5) / fps:.4f})'"))
    return ",".join(out) or "null"


def pop_curve(start: float) -> str:
    """0 -> 1.15 -> 1.0 over 0.16 s, as an ffmpeg expression of t."""
    p = f"(t-{start:.3f})"
    return f"if(lt({p},0.1),max(0.05,{p}/0.1*1.15),if(lt({p},0.16),1.15-({p}-0.1)/0.06*0.15,1))"


def overlay(g: Graph, cur: str, o: dict, base: Path, words: list[dict], W: int, H: int, fps: int) -> str:
    """One overlay: image, alpha video, B-roll, or a full-frame light texture with a blend mode."""
    p = resolve(base, o["file"])
    if not p.exists():
        raise SystemExit(f"Overlay not found: {p}")
    S = resolve_time(o["start"], words)
    E = resolve_time(o["end"], words) if "end" in o else S + float(o.get("dur", 2))
    mode, op = o.get("blend", "normal"), float(o.get("opacity", 1))
    if mode != "normal" and mode not in BLENDS:
        raise SystemExit(f"Unknown blend {mode!r}. Use: normal, {', '.join(BLENDS)}")
    if mode != "normal" and not o.get("full"):
        raise SystemExit(f"Overlay {p.name}: blend {mode!r} needs \"full\": true (it is meant for light leaks, "
                         "dust and textures that cover the frame)")
    opts, post = ":out_color_matrix=bt709:out_range=tv", ""
    if p.suffix.lower() in IMAGE_EXT:
        i = g.input(p, ["-loop", "1", "-framerate", str(fps), "-t", f"{E + 0.5:.3f}"])
        src = f"[{i}:v]format=rgba"
    else:
        pre = ["-c:v", "libvpx-vp9"] if p.suffix.lower() == ".webm" else []
        i = g.input(p, pre)
        src = (f"[{i}:v]trim=start={float(o.get('in', 0))}:duration={E - S:.3f},"
               f"setpts=PTS-STARTPTS+{S:.3f}/TB,fps={fps}")
        if p.suffix.lower() not in (".webm", ".mov") or is_hdr(probe(p)):
            opts, post = to_sdr(probe(p), p.name)
    cover = f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos{opts},crop={W}:{H}{post}"
    en = f"enable='between(t,{S:.3f},{E:.3f})'"
    ol, nxt = g.label("ov"), g.label("v")
    if mode != "normal":
        b = g.label("g")
        fade = f",fade=t=in:st={S:.3f}:d=0.2,fade=t=out:st={E - 0.2:.3f}:d=0.2" if o.get("anim") == "fade" else ""
        if fade and mode not in ("screen", "add"):
            raise SystemExit(f"Overlay {p.name}: anim fade works with screen and add, not with {mode}")
        g.add(f"{src},{cover},format=yuv444p,{grade.TO_RGB}{fade}[{ol}]")
        g.add(f"[{cur}]{grade.TO_RGB}[{b}]")
        g.add(f"[{b}][{ol}]blend=all_mode={BLENDS[mode]}:all_opacity={op:.3f}:eof_action=pass:{en},"
              f"{grade.TO_YUV}[{nxt}]")
        return nxt
    tail = ",format=yuva444p" + (f",colorchannelmixer=aa={op:.3f}" if op < 1 else "")
    anim = o.get("anim", "none")
    if o.get("full"):
        g.add(f"{src},{cover}{tail}[{ol}]")
        x_expr, y_expr = "0", "0"
    else:
        w0 = int(W * float(o.get("w", 0.3)))
        if anim == "pop":
            # color first: any filter after a per-frame scale would keep the size of its first frame
            g.add(f"{src},scale={w0 // 2 * 2}:-2:flags=lanczos{opts}{post}{tail},"
                  f"scale=w='max(2,trunc({w0}*({pop_curve(S)})/2)*2)':h=-2:eval=frame[{ol}]")
        else:
            g.add(f"{src},scale={w0 // 2 * 2}:-2:flags=lanczos{opts}{post}{tail}[{ol}]")
        x_expr = f"{float(o.get('x', 0.5))}*main_w-overlay_w/2"
        ty = float(o.get("y", 0.4))
        if anim == "drop":
            # falls from above in 0.25 s with a small overshoot, lifts back up in the last 0.2 s
            y_expr = (f"if(lt(t,{S + 0.25:.3f}),-overlay_h+({ty}*main_h-overlay_h/2+overlay_h)*"
                      f"min(1.06,(t-{S:.3f})/0.25*1.06),if(gt(t,{E - 0.2:.3f}),"
                      f"({ty}*main_h-overlay_h/2)-(t-{E - 0.2:.3f})/0.2*({ty}*main_h+overlay_h/2),"
                      f"{ty}*main_h-overlay_h/2))")
        else:
            y_expr = f"{ty}*main_h-overlay_h/2"
    if anim == "fade":
        fl = g.label("ov")
        g.add(f"[{ol}]fade=t=in:st={S:.3f}:d=0.2:alpha=1,fade=t=out:st={E - 0.2:.3f}:d=0.2:alpha=1[{fl}]")
        ol = fl
    g.add(f"[{cur}][{ol}]overlay=x='{x_expr}':y='{y_expr}':format=yuv420:eof_action=pass:{en}[{nxt}]")
    return nxt


def levels(inputs: list[list[str]], graph: str | None = None) -> tuple[float, float]:
    """(loudness in LUFS, peak in dB) of a file, or of the [m] output of an audio graph."""
    cmd = [find_ffmpeg(), "-hide_banner", "-nostats"]
    for inp in inputs:
        cmd += inp
    meter = "ebur128,volumedetect"
    cmd += ["-filter_complex", f"{graph};[m]{meter}[o]", "-map", "[o]"] if graph else ["-vn", "-af", meter]
    err = run(cmd + ["-f", "null", "-"]).stderr
    loud = re.search(r"I:\s*(-?[\d.]+) LUFS", err[err.rfind("Summary:"):])
    peak = re.search(r"max_volume: (-?[\d.]+) dB", err)
    return (float(loud.group(1)) if loud else -70.0, float(peak.group(1)) if peak else -91.0)


def build(edit: dict, base: Path, words: list[dict], W: int, H: int, fps: int, preview: bool,
          render_dir: Path) -> tuple[Graph, str, str, float]:
    g = Graph()
    segs = edit["segments"]
    if not segs:
        raise SystemExit("edit.json has no segments. Run auto_cut.py or add them by hand.")
    total = total_duration(segs)

    src_idx: dict[str, int] = {}
    src_info: dict[str, dict] = {}
    for sid, rel in edit["sources"].items():
        p = resolve(base, rel)
        if not p.exists():
            raise SystemExit(f"Source {sid} not found: {p}")
        src_idx[sid] = g.input(p)
        src_info[sid] = probe(p)

    src_color = {k: grade.check(v, grade.COLOR_KEYS, f"color.{k}") for k, v in (edit.get("color") or {}).items()}
    for k in src_color:
        if k not in edit["sources"]:
            raise SystemExit(f"color.{k}: no source with that id. Use the ids in \"sources\", or \"look\" for all.")

    def lut_file(cfg: dict) -> Path | None:
        if not cfg.get("lut"):
            return None
        p = resolve(base, cfg["lut"])
        if not p.exists():
            raise SystemExit(f"LUT not found: {p}")
        return p

    # 1. segments → concat
    pairs = []
    for k, s in enumerate(segs):
        i, a, b = src_idx[s["src"]], float(s["in"]), float(s["out"])
        speed = float(s.get("speed", 1.0))
        d = (b - a) / speed
        v, au = f"v{k}", f"a{k}"
        fit = s.get("fit", "cover")
        opts, post = to_sdr(src_info[s["src"]], s["src"])
        chain = f"[{i}:v]trim=start={a}:end={b},setpts=(PTS-STARTPTS)/{speed},fps={fps}"
        if fit == "blur":
            bg, fg, bg2, fg2, fitted = (g.label("fit") for _ in range(5))
            g.add(f"{chain},split[{bg}][{fg}]")
            g.add(f"[{bg}]scale={W}:{H}:force_original_aspect_ratio=increase{opts},crop={W}:{H}{post},"
                  f"boxblur=28:2[{bg2}]")
            g.add(f"[{fg}]scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos"
                  f"{opts}{post}[{fg2}]")
            g.add(f"[{bg2}][{fg2}]overlay=(W-w)/2:(H-h)/2[{fitted}]")
            chain, opts, post = f"[{fitted}]null", "", ""
        elif fit == "contain":
            chain += (f",scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos{opts}"
                      f"{post},pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black")
            opts, post = "", ""
        elif fit != "cover":
            raise SystemExit(f"Unknown fit {fit!r}. Use: cover, blur, contain")
        raw = g.label("seg")
        g.add(f"{chain},{framing(s, W, H, fps, d, opts, post)}[{raw}]")
        cfg = {**src_color.get(s["src"], {}), **grade.check(s.get("color") or {}, grade.COLOR_KEYS,
                                                            f"segments[{k}].color")}
        raw = grade.apply_color(g, raw, cfg, lut_file(cfg))
        g.add(f"[{raw}]format=yuv420p,setsar=1,{grade.TAG}[{v}]")

        if src_info[s["src"]].get("has_audio") and not s.get("mute"):
            tempo = f",atempo={speed}" if abs(speed - 1) > 1e-3 and 0.5 <= speed <= 2 else ""
            g.add(f"[{i}:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS{tempo},aresample=48000,"
                  f"aformat=channel_layouts=stereo,afade=t=in:d=0.008,"
                  f"afade=t=out:st={max(0, d - 0.012):.3f}:d=0.012[{au}]")
        else:
            g.add(f"anullsrc=r=48000:cl=stereo,atrim=duration={d:.3f}[{au}]")
        pairs.append(f"[{v}][{au}]")
    g.add(f"{''.join(pairs)}concat=n={len(segs)}:v=1:a=1[vc][ac]")
    cur = "vc"

    # 2. effects: one camera for every move, then light and color events
    timed = []
    for e in edit.get("effects", []):
        kind = e.get("type")
        if kind not in EFFECTS:
            raise SystemExit(f"Unknown effect type: {kind!r}. Use: {', '.join(EFFECTS)}")
        t0 = resolve_time(e.get("at", e.get("start", 0)), words)
        if kind in ("whip", "dip"):                      # "at" is the cut; the effect straddles it
            dur = float(e.get("dur", 0.27 if kind == "whip" else 0.4))
            timed.append((e, t0 - dur / 2, t0 + dur / 2))
            continue
        n = float(e.get("frames", 8 if kind == "flash" and e.get("decay") else
                        10 if kind == "shake" else 3))
        fallback = 1.0 if kind in ("light", "spotlight") else n / fps
        t1 = resolve_time(e["end"], words) if "end" in e else t0 + float(e.get("dur", fallback))
        if t1 <= t0:
            raise SystemExit(f"Effect {kind} at {e.get('at')}: it ends before it starts")
        timed.append((e, t0, t1))
    cam = camera([x for x in timed if x[0]["type"] in ("zoom", "shake", "whip")], W, fps)
    if cam:
        nxt = g.label("fx")
        g.add(f"[{cur}]{cam}[{nxt}]")
        cur = nxt
    for e, t0, t1 in timed:
        en = f"enable='between(t,{t0:.3f},{t1:.3f})'"
        kind, f = e["type"], None
        if kind == "whip":
            ang = 90 if e.get("dir") in ("up", "down") else 0
            T, h = (t0 + t1) / 2, (t1 - t0) / 2
            f = ",".join(f"dblur=angle={ang}:radius={r * W / 1080:.1f}:enable='between(abs(t-{T:.4f}),{lo:.4f},{hi:.4f})'"
                         for r, lo, hi in ((90, 0, h * 0.4), (40, h * 0.4001, h * 0.75), (14, h * 0.7501, h)))
        elif kind == "dip":
            n = max(3, round((t1 - t0) * fps))
            f = color_steps(e.get("color", "black"), t0, n, lambda p: min(1, 1.25 * (1 - abs(2 * p - 1))), fps)
        elif kind == "flash":
            op, col = float(e.get("opacity", 0.85)), str(e.get("color", "white"))
            if e.get("decay"):
                f = color_steps(col, t0, max(2, round((t1 - t0) * fps)), lambda p: op * (1 - p) ** 2, fps)
            else:
                f = fill(col, op, en)
        elif kind == "invert":
            f = f"negate={en}"
        elif kind == "bw":
            f = f"hue=s=0:{en}"
        elif kind == "blur":
            f = f"boxblur={e.get('amount', 12)}:2:{en}"
        elif kind == "rgb_split":
            px = int(e.get("amount", 14) * W / 1080) or 1
            f = f"{grade.TO_RGB.replace('gbrp10le', 'gbrp')},rgbashift=rh=-{px}:bh={px}:{en},{grade.TO_YUV}"
        elif kind == "light":
            cur = grade.light(g, cur, e, t0, t1, W, H, fps, total, en)
        elif kind == "spotlight":
            cur = grade.spotlight(g, cur, e, t0, t1, W, H, fps, total, en)
        if f:
            nxt = g.label("fx")
            g.add(f"[{cur}]{f}[{nxt}]")
            cur = nxt

    # 3. B-roll gets the same look as the footage; icons, graphics and captions stay clean above it
    look = grade.check(edit.get("look") or {}, grade.LOOK_KEYS, "look")
    overlays = edit.get("overlays", [])

    def under_look(o: dict) -> bool:
        broll = bool(o.get("full")) and Path(o["file"]).suffix.lower() in (".mp4", ".jpg", ".jpeg")
        return bool(o.get("look", broll))

    for o in (o for o in overlays if under_look(o)):
        cur = overlay(g, cur, o, base, words, W, H, fps)
    cur = grade.apply_color(g, cur, look, lut_file(look))
    cur = grade.finish(g, cur, look, W, H, fps, total)
    for o in (o for o in overlays if not under_look(o)):
        cur = overlay(g, cur, o, base, words, W, H, fps)

    # 4. captions
    cap = edit.get("captions") or {}
    if cap.get("enabled", True) and words:
        nxt = g.label("v")
        g.add(f"[{cur}]ass=captions.ass:fontsdir=.fonts[{nxt}]")
        cur = nxt
    g.add(f"[{cur}]format=yuv420p,{grade.TAG}[vout]")

    # 5. audio: voice + ducked music + SFX → loudness
    voice, voice_graph = "ac", [p for p in g.parts if "[ac]" not in p and re.search(r"\[a\d+\]$", p)]
    n_src = len(src_idx)
    voice_graph.append("".join(f"[a{k}]" for k in range(len(segs))) + f"concat=n={len(segs)}:v=0:a=1[va]")
    tail = "[va]anull"
    clean = edit.get("voice") or "off"
    if clean != "off":
        if clean not in VOICE:
            raise SystemExit(f"Unknown voice {clean!r}. Use: off, {', '.join(VOICE)}")
        voice = g.label("vo")
        tail = f"[va]{VOICE[clean]}"
        # afftdn delays the sound by 25 ms: trim it so the lips stay in sync
        g.add(f"[ac]{VOICE[clean]},atrim=start=0.025,asetpts=PTS-STARTPTS,apad=pad_dur=0.025,"
              f"aresample=48000,aformat=channel_layouts=stereo[{voice}]")
    mix = []
    mus = edit.get("music")
    sounds = [x for x in [mus, *edit.get("sfx", [])] if x and x.get("gain_db") is None]
    v_loud, v_peak = levels(g.inputs[:n_src], ";".join([*voice_graph, f"{tail}[m]"])) if sounds else (0.0, 0.0)
    spoken = v_loud > -60

    def gain(item: dict, default: float, raw: float, peak: bool) -> float:
        """dB to apply: gain_db as it is, or whatever leaves the file `under_voice` dB below the voice."""
        if item.get("gain_db") is not None:
            return float(item["gain_db"])
        if not spoken:
            return raw
        f = resolve(base, item["file"])
        if not f.exists():
            raise SystemExit(f"Sound not found: {f}")
        pre = [] if peak else ["-ss", str(float(item.get("in", 0))), "-t", f"{total:.2f}"]
        loud, top = levels([[*pre, "-i", str(f)]])
        want = float(item.get("under_voice", default))
        out = (v_peak - want - top) if peak else (v_loud - want - loud)
        if out > 24:
            eprint(f"WARNING: {f.name} is almost silent ({top} dB peak); boost limited to 24 dB.")
        out = min(24.0, out)
        eprint(f"· level {f.name}: {out:+.1f} dB → {want:g} dB under the voice")
        return out

    if mus:
        mi = g.input(resolve(base, mus["file"]), ["-stream_loop", "-1"])
        ml = g.label("mu")
        g.add(f"[{mi}:a]atrim=start={float(mus.get('in', 0))}:duration={total:.3f},asetpts=PTS-STARTPTS,"
              f"aresample=48000,aformat=channel_layouts=stereo,volume={gain(mus, 20, -20, peak=False):.2f}dB,"
              f"afade=t=in:d=0.3,afade=t=out:st={max(0, total - 1.2):.3f}:d=1.2[{ml}]")
        if mus.get("duck", mus.get("gain_db") is not None):
            vx, sc, md = g.label("vx"), g.label("sc"), g.label("md")
            g.add(f"[{voice}]asplit[{vx}][{sc}]")
            g.add(f"[{ml}][{sc}]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=350[{md}]")
            voice, ml = vx, md
        mix.append(ml)
    for s in edit.get("sfx", []):
        si = g.input(resolve(base, s["file"]))
        t = max(0.0, resolve_time(s["at"], words) + float(s.get("offset", -0.03)))
        sl = g.label("sfx")
        g.add(f"[{si}:a]aresample=48000,aformat=channel_layouts=stereo,volume={gain(s, 6, -8, peak=True):.2f}dB,"
              f"adelay={int(t * 1000)}:all=1[{sl}]")
        mix.append(sl)
    lufs = float(edit.get("output", {}).get("lufs", -14))
    norm = "" if preview else f",loudnorm=I={lufs}:TP=-1:LRA=11"
    if mix:
        g.add(f"[{voice}]{''.join(f'[{m}]' for m in mix)}amix=inputs={len(mix) + 1}:duration=first:"
              f"normalize=0:dropout_transition=0{norm},aresample=48000[aout]")
    else:
        g.add(f"[{voice}]anull{norm},aresample=48000[aout]")
    return g, "vout", "aout", total


def zoom_at(edit: dict, words: list[dict], t: float) -> float:
    """Approximate zoom of the picture at an output time (segment zoom x zoom effects)."""
    segs = edit["segments"]
    s, o = [(s, o) for s, o in zip(segs, segment_offsets(segs)) if o <= t + 1e-6][-1]
    z = z0 = float(s.get("zoom", 1))
    if s.get("zoom_to") is not None:
        length = (float(s["out"]) - float(s["in"])) / float(s.get("speed", 1))
        delay = float(s.get("zoom_delay", 0))
        dur = float(s.get("zoom_dur", max(0.1, length - delay)))
        z = z0 + (float(s["zoom_to"]) - z0) * min(1, max(0, (t - o - delay) / dur))
    for e in edit.get("effects", []):
        if e.get("type") == "zoom":
            e0 = resolve_time(e.get("at", e.get("start", 0)), words)
            e1 = resolve_time(e["end"], words) if "end" in e else e0 + float(e.get("dur", 0.3))
            if e0 <= t <= e1:
                z *= float(e.get("scale", 1.15))
    return z


def tightest(edit: dict, words: list[dict], only: list[int] | None = None) -> tuple[float, float] | None:
    """(time, zoom) where the face is biggest WHILE a caption is on screen. `only` limits it to some words."""
    cap = edit.get("captions") or {}
    hidden = {int(h) for h in cap.get("hide", [])}
    shown = [w for w in words if w["i"] not in hidden and (only is None or w["i"] in only)]
    if cap.get("enabled", True) and shown:
        times = [t for w in shown for t in (min(w["start"] + 0.2, w["end"]), w["end"] - 0.02)]
    elif only is not None:
        return None
    else:
        times = [k / 10 for k in range(int(total_duration(edit["segments"]) * 10))]
    return max(((t, zoom_at(edit, words, t)) for t in times), key=lambda x: x[1])


def qa(ffmpeg: str, out: Path, render_dir: Path, tight: tuple[float, float], pair: tuple[float, float] | None = None) -> None:
    for old in [*render_dir.glob("qa_sheet*.jpg"), *render_dir.glob("qa_pair.jpg")]:
        old.unlink()
    dur = probe(out).get("duration") or 0
    rows = max(1, min(6, -(-int(dur * 2 + 1) // 8)))
    run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(out), "-an", "-vf",
         f"fps=2,scale=216:-2:{JPG},tile=8x{rows}:padding=3:margin=3:color=white", "-q:v", "3",
         str(render_dir / "qa_sheet_%02d.jpg")])
    run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{tight[0]:.3f}", "-i", str(out),
         "-frames:v", "1", "-vf", f"scale={JPG}", "-q:v", "3", str(render_dir / "qa_tightest.jpg")])
    if pair is not None:
        run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{pair[0]:.3f}", "-i", str(out),
             "-frames:v", "1", "-vf", f"scale={JPG}", "-q:v", "3", str(render_dir / "qa_pair.jpg")])
    proc = run([ffmpeg, "-hide_banner", "-nostats", "-i", str(out), "-vn", "-af", "ebur128=peak=true",
                "-f", "null", "-"])
    summary = proc.stderr[proc.stderr.rfind("Summary:"):]
    i = re.search(r"I:\s*(-?[\d.]+) LUFS", summary)
    tp = re.search(r"Peak:\s*(-?[\d.]+) dBFS", summary)
    info = probe(out)
    print(f"QA · {out.name}: {info.get('width')}x{info.get('height')} @ {info.get('fps')} fps, "
          f"{info.get('duration')} s, loudness {i.group(1) if i else '?'} LUFS, true peak "
          f"{tp.group(1) if tp else '?'} dBFS")
    print(f"QA · look at {render_dir}/qa_sheet_NN.jpg (2 frames per second, 8 per row; sheet n starts at "
          f"{rows * 4}·(n-1) s) to check captions, zooms and overlays.")
    print(f"QA · look at {render_dir}/qa_tightest.jpg ({tight[0]:.2f} s, zoom {tight[1]:.2f}, the biggest face): "
          "captions must not touch the chin or mouth. If they do, raise captions.y (lower on screen, max ~0.75) "
          "or adjust that segment's focus_y.")
    if pair is not None:
        print(f"QA · look at {render_dir}/qa_pair.jpg ({pair[0]:.2f} s): the top word of a stacked pair sits higher "
              "than the rest of the captions; check it against the chin too.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("edit")
    ap.add_argument("--timeline", action="store_true", help="print output-timeline words and segments")
    ap.add_argument("--captions-only", action="store_true", help="write captions.ass/.srt and stop")
    ap.add_argument("--preview", action="store_true", help="half resolution, fast, no loudness pass")
    ap.add_argument("--out", default=None, help="override output path")
    ap.add_argument("--no-qa", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="print the ffmpeg command and stop")
    args = ap.parse_args()

    edit_path = Path(args.edit).resolve()
    base = edit_path.parent
    edit = load_json(edit_path)
    words = map_words(edit, base)

    if args.timeline:
        offs = segment_offsets(edit["segments"])
        print(f"Total {total_duration(edit['segments']):.2f}s · {len(edit['segments'])} segments")
        for k, (s, o) in enumerate(zip(edit["segments"], offs)):
            print(f"  seg {k}: out {o:.2f}s  ←  {s['src']} {s['in']}–{s['out']}  zoom {s.get('zoom', 1.0)}"
                  + (f"→{s['zoom_to']}" if s.get("zoom_to") is not None else ""))
        print("\nWords (index | out start–end | word):")
        for w in words:
            print(f"  {w['i']:>4} | {w['start']:6.2f}–{w['end']:6.2f} | {w['word']}")
        return 0

    out_cfg = edit.get("output", {})
    W, H, fps = int(out_cfg.get("width", 1080)), int(out_cfg.get("height", 1920)), int(out_cfg.get("fps", 30))
    if args.preview:
        W, H = W // 2 // 2 * 2, H // 2 // 2 * 2
    render_dir = base / "render"
    render_dir.mkdir(exist_ok=True)

    cap = edit.get("captions") or {}
    style = edit.get("style") or {}
    cfg = caption_style(edit.get("preset", "general"), cap, style)
    fonts_dir = edit.get("fonts_dir") or style.get("fonts_dir")
    kit = kit_fonts(resolve(base, fonts_dir)) if fonts_dir else []
    files: dict[str, str] = {}
    if cap.get("enabled", True) and words:
        files = check_fonts(used_fonts(cfg, cap.get("keywords", [])), cfg["font_declared"], kit,
                            final=not (args.preview or args.captions_only or args.dry_run))
    (render_dir / "captions.ass").write_text(
        build_ass(words, cfg, cap.get("keywords", []), cap.get("pairs", []), cap.get("hide", []), W, H, files),
        encoding="utf-8")
    (render_dir / "captions.srt").write_text(build_srt(words, cfg, cap.get("keywords", []), cap.get("hide", [])),
                                             encoding="utf-8")
    if args.captions_only:
        print(f"Wrote {render_dir / 'captions.ass'} and {render_dir / 'captions.srt'}")
        return 0
    flat_fonts(render_dir / ".fonts", kit)

    ffmpeg = find_ffmpeg()
    g, vout, aout, total = build(edit, base, words, W, H, fps, args.preview, render_dir)
    out = Path(args.out).resolve() if args.out else resolve(base, out_cfg.get("path", "render/final.mp4"))
    if args.preview:
        out = out.with_name(out.stem + "_preview.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)
    (render_dir / "filtergraph.txt").write_text(";\n".join(g.parts), encoding="utf-8")
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-stats", "-y"]
    for inp in g.inputs:
        cmd += inp
    cmd += ["-filter_complex", ";".join(g.parts), "-map", f"[{vout}]", "-map", f"[{aout}]",
            "-c:v", "libx264", "-preset", "ultrafast" if args.preview else "medium",
            "-crf", "23" if args.preview else "18", "-pix_fmt", "yuv420p", "-r", str(fps),
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
            "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-movflags", "+faststart",
            "-t", f"{total:.3f}", str(out)]
    if args.dry_run:
        print(" ".join(f"'{c}'" if " " in c or ";" in c else c for c in cmd))
        return 0
    eprint(f"· rendering {total:.1f}s at {W}x{H} → {out}")
    proc = subprocess.run(cmd, cwd=render_dir, capture_output=True, text=True, errors="replace")
    if proc.returncode != 0:
        eprint("\n".join(proc.stderr.strip().splitlines()[-25:]))
        eprint(f"Render failed. The filter graph is in {render_dir / 'filtergraph.txt'}.")
        return 1
    print(f"Rendered {out}")
    if not args.no_qa:
        pairs = cap.get("pairs", []) if cap.get("enabled", True) and cfg["mode"] == "word" else []
        qa(ffmpeg, out, render_dir, tightest(edit, words), tightest(edit, words, [int(j) for _, j in pairs]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
