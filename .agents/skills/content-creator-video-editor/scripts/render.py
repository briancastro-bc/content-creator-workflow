#!/usr/bin/env python3
"""Render an edit plan (edit.json) into a finished vertical video with ffmpeg.

Usage:
  python scripts/render.py edit.json --timeline       # output-timeline words with indices (plan with them)
  python scripts/render.py edit.json --captions-only  # write render/captions.ass + .srt (CapCut / DaVinci)
  python scripts/render.py edit.json --preview        # fast half-resolution render to check timing
  python scripts/render.py edit.json                  # final render + QA (contact sheet + loudness)

What it does, in order: cuts the segments (jump cuts), fits each to 9:16 (cover / blur / contain),
applies zooms (static punch-in or animated push-in), speed, visual effects (flash, invert, shake,
zoom pulse, rgb split, black & white, blur), overlays (images, alpha videos from Remotion, B-roll)
with pop / fade / drop animations, burns word-by-word captions with highlighted keywords, mixes
voice + ducked music + SFX, and normalizes loudness (-14 LUFS, true peak -1 dBTP).

The edit.json schema is documented in references/automation.md.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from captions import build_ass, build_srt, caption_style  # noqa: E402
from common import (FONTS_DIR, eprint, find_ffmpeg, load_json, map_words, probe, resolve,  # noqa: E402
                    resolve_time, run, segment_offsets, total_duration)

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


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


def flat_fonts(dest: Path, extra: Path | None) -> None:
    """libass reads one flat folder: gather the skill's static fonts (and the user's)."""
    dest.mkdir(parents=True, exist_ok=True)
    for root in filter(None, [FONTS_DIR, extra]):
        for f in Path(root).rglob("*.[ot]tf"):
            if "VariableFont" in f.name and (f.parent / "static").exists():
                continue
            target = dest / f.name
            if not target.exists():
                shutil.copy2(f, target)


def pop_curve(start: float) -> str:
    """0 -> 1.15 -> 1.0 over 0.16 s, as an ffmpeg expression of t."""
    p = f"(t-{start:.3f})"
    return f"if(lt({p},0.1),max(0.05,{p}/0.1*1.15),if(lt({p},0.16),1.15-({p}-0.1)/0.06*0.15,1))"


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

    # 1. segments → concat
    pairs = []
    for k, s in enumerate(segs):
        i, a, b = src_idx[s["src"]], float(s["in"]), float(s["out"])
        speed = float(s.get("speed", 1.0))
        d = (b - a) / speed
        v, au = f"v{k}", f"a{k}"
        fit = s.get("fit", "cover")
        chain = f"[{i}:v]trim=start={a}:end={b},setpts=(PTS-STARTPTS)/{speed},fps={fps}"
        if fit == "blur":
            bg, fg = g.label("bg"), g.label("fg")
            g.add(f"{chain},split[{bg}][{fg}]")
            bg2, fg2 = g.label("bg"), g.label("fg")
            g.add(f"[{bg}]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=28:2[{bg2}]")
            g.add(f"[{fg}]scale={W}:{H}:force_original_aspect_ratio=decrease[{fg2}]")
            fitted = g.label("fit")
            g.add(f"[{bg2}][{fg2}]overlay=(W-w)/2:(H-h)/2[{fitted}]")
            chain = f"[{fitted}]null"
        elif fit == "contain":
            chain += f",scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black"
        else:
            chain += f",scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
        z0, z1 = float(s.get("zoom", 1.0)), s.get("zoom_to")
        fx, fy = float(s.get("focus_x", 0.5)), float(s.get("focus_y", 0.42))
        if z1 is not None:
            z1 = float(z1)
            chain += (f",scale=w='trunc({W}*({z0}+({z1}-{z0})*min(t/{d:.3f},1))/2)*2':h=-2:eval=frame"
                      f",crop={W}:{H}:x='(in_w-out_w)*{fx}':y='(in_h-out_h)*{fy}'")
        elif abs(z0 - 1.0) > 1e-3:
            chain += f",scale=w={int(W * z0 // 2 * 2)}:h=-2,crop={W}:{H}:x='(in_w-out_w)*{fx}':y='(in_h-out_h)*{fy}'"
        g.add(f"{chain},format=yuv420p,setsar=1[{v}]")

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

    # 2. visual effects
    for e in edit.get("effects", []):
        t0 = resolve_time(e.get("at", e.get("start", 0)), words)
        t1 = resolve_time(e["end"], words) if "end" in e else t0 + float(e.get("dur", e.get("frames", 3) / fps))
        en = f"enable='between(t,{t0:.3f},{t1:.3f})'"
        nxt = g.label("fx")
        kind = e["type"]
        if kind == "flash":
            g.add(f"[{cur}]drawbox=x=0:y=0:w=iw:h=ih:color={e.get('color', 'white')}@{e.get('opacity', 0.85)}"
                  f":t=fill:{en}[{nxt}]")
        elif kind == "invert":
            g.add(f"[{cur}]negate={en}[{nxt}]")
        elif kind == "bw":
            g.add(f"[{cur}]hue=s=0:{en}[{nxt}]")
        elif kind == "blur":
            g.add(f"[{cur}]boxblur={e.get('amount', 12)}:2:{en}[{nxt}]")
        elif kind == "rgb_split":
            px = int(e.get("amount", 14))
            g.add(f"[{cur}]rgbashift=rh=-{px}:bh={px}:{en}[{nxt}]")
        elif kind in ("shake", "zoom"):
            m, sh, sh2 = g.label("m"), g.label("s"), g.label("s")
            g.add(f"[{cur}]split[{m}][{sh}]")
            if kind == "shake":
                amp = float(e.get("amount", 16)) * W / 1080
                g.add(f"[{sh}]scale={int(W * 1.08 // 2 * 2)}:-2,crop={W}:{H}:"
                      f"x='(in_w-out_w)/2+{amp:.1f}*sin(t*71)':y='(in_h-out_h)/2+{amp:.1f}*cos(t*93)'[{sh2}]")
            else:
                z = float(e.get("scale", 1.15))
                fy = float(e.get("focus_y", 0.42))
                g.add(f"[{sh}]scale={int(W * z // 2 * 2)}:-2,crop={W}:{H}:x='(in_w-out_w)/2':"
                      f"y='(in_h-out_h)*{fy}'[{sh2}]")
            g.add(f"[{m}][{sh2}]overlay=0:0:{en}[{nxt}]")
        else:
            raise SystemExit(f"Unknown effect type: {kind}")
        cur = nxt

    # 3. overlays (images, alpha videos, B-roll)
    for o in edit.get("overlays", []):
        p = resolve(base, o["file"])
        if not p.exists():
            raise SystemExit(f"Overlay not found: {p}")
        S = resolve_time(o["start"], words)
        E = resolve_time(o["end"], words) if "end" in o else S + float(o.get("dur", 2))
        if p.suffix.lower() in IMAGE_EXT:
            i = g.input(p, ["-loop", "1", "-framerate", str(fps), "-t", f"{E + 0.5:.3f}"])
            src = f"[{i}:v]format=rgba"
        else:
            pre = ["-c:v", "libvpx-vp9"] if p.suffix.lower() == ".webm" else []
            i = g.input(p, pre)
            src = (f"[{i}:v]trim=start={float(o.get('in', 0))}:duration={E - S:.3f},"
                   f"setpts=PTS-STARTPTS+{S:.3f}/TB,fps={fps},format=rgba")
        ol = g.label("ov")
        anim = o.get("anim", "none")
        if o.get("full"):
            g.add(f"{src},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}[{ol}]")
            x_expr, y_expr = "0", "0"
        else:
            w0 = int(W * float(o.get("w", 0.3)))
            if anim == "pop":
                g.add(f"{src},scale=w='max(2,trunc({w0}*({pop_curve(S)})/2)*2)':h=-2:eval=frame[{ol}]")
            else:
                g.add(f"{src},scale={w0 // 2 * 2}:-2[{ol}]")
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
        nxt = g.label("v")
        g.add(f"[{cur}][{ol}]overlay=x='{x_expr}':y='{y_expr}':eof_action=pass:"
              f"enable='between(t,{S:.3f},{E:.3f})'[{nxt}]")
        cur = nxt

    # 4. captions
    cap = edit.get("captions") or {}
    if cap.get("enabled", True) and words:
        nxt = g.label("v")
        g.add(f"[{cur}]ass=captions.ass:fontsdir=.fonts[{nxt}]")
        cur = nxt
    g.add(f"[{cur}]format=yuv420p[vout]")

    # 5. audio: voice + ducked music + SFX → loudness
    voice = "ac"
    mix = []
    mus = edit.get("music")
    if mus:
        mi = g.input(resolve(base, mus["file"]), ["-stream_loop", "-1"])
        ml = g.label("mu")
        g.add(f"[{mi}:a]atrim=start={float(mus.get('in', 0))}:duration={total:.3f},asetpts=PTS-STARTPTS,"
              f"aresample=48000,aformat=channel_layouts=stereo,volume={float(mus.get('gain_db', -20))}dB,"
              f"afade=t=in:d=0.3,afade=t=out:st={max(0, total - 1.2):.3f}:d=1.2[{ml}]")
        if mus.get("duck", True):
            vx, sc, md = g.label("vx"), g.label("sc"), g.label("md")
            g.add(f"[{voice}]asplit[{vx}][{sc}]")
            g.add(f"[{ml}][{sc}]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=350[{md}]")
            voice, ml = vx, md
        mix.append(ml)
    for s in edit.get("sfx", []):
        si = g.input(resolve(base, s["file"]))
        t = max(0.0, resolve_time(s["at"], words) + float(s.get("offset", -0.03)))
        sl = g.label("sfx")
        g.add(f"[{si}:a]aresample=48000,aformat=channel_layouts=stereo,volume={float(s.get('gain_db', -8))}dB,"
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


def qa(ffmpeg: str, out: Path, render_dir: Path) -> None:
    for old in render_dir.glob("qa_sheet*.jpg"):
        old.unlink()
    dur = probe(out).get("duration") or 0
    rows = max(1, min(6, -(-int(dur * 2 + 1) // 8)))
    run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(out), "-an", "-vf",
         f"fps=2,scale=216:-2,tile=8x{rows}:padding=3:margin=3:color=white", "-q:v", "3",
         str(render_dir / "qa_sheet_%02d.jpg")])
    sheet = render_dir / "qa_sheet_01.jpg"
    proc = run([ffmpeg, "-hide_banner", "-nostats", "-i", str(out), "-vn", "-af", "ebur128=peak=true",
                "-f", "null", "-"])
    summary = proc.stderr[proc.stderr.rfind("Summary:"):]
    import re

    i = re.search(r"I:\s*(-?[\d.]+) LUFS", summary)
    tp = re.search(r"Peak:\s*(-?[\d.]+) dBFS", summary)
    info = probe(out)
    print(f"QA · {out.name}: {info.get('width')}x{info.get('height')} @ {info.get('fps')} fps, "
          f"{info.get('duration')} s, loudness {i.group(1) if i else '?'} LUFS, true peak "
          f"{tp.group(1) if tp else '?'} dBFS")
    print(f"QA · look at {render_dir}/qa_sheet_NN.jpg (2 frames per second, 8 per row; sheet n starts at "
          f"{rows * 4}·(n-1) s) to check captions, zooms and overlays.")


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
    cfg = caption_style(edit.get("preset", "random-facts"), cap)
    (render_dir / "captions.ass").write_text(
        build_ass(words, cfg, cap.get("keywords", []), cap.get("pairs", []), cap.get("hide", []), W, H),
        encoding="utf-8")
    (render_dir / "captions.srt").write_text(build_srt(words, cfg, cap.get("keywords", []), cap.get("hide", [])),
                                             encoding="utf-8")
    if args.captions_only:
        print(f"Wrote {render_dir / 'captions.ass'} and {render_dir / 'captions.srt'}")
        return 0
    extra = resolve(base, edit["fonts_dir"]) if edit.get("fonts_dir") else None
    flat_fonts(render_dir / ".fonts", extra)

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
            "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-movflags", "+faststart",
            "-t", f"{total:.3f}", str(out)]
    if args.dry_run:
        print(" ".join(f"'{c}'" if " " in c or ";" in c else c for c in cmd))
        return 0
    eprint(f"· rendering {total:.1f}s at {W}x{H} → {out}")
    import subprocess

    proc = subprocess.run(cmd, cwd=render_dir, capture_output=True, text=True, errors="replace")
    if proc.returncode != 0:
        eprint("\n".join(proc.stderr.strip().splitlines()[-25:]))
        eprint(f"Render failed. The filter graph is in {render_dir / 'filtergraph.txt'}.")
        return 1
    print(f"Rendered {out}")
    if not args.no_qa:
        qa(ffmpeg, out, render_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
