"""Procedural sound effects synthesised with ffmpeg lavfi (no samples needed).

    wf.py sfx --list
    wf.py sfx --name whoosh [--duration 0.6] [--pitch 1.2] [--seed 0] [--variants 3]
    wf.py sfx --all [--project P]
    wf.py sfx --catalog [--project P]   # index the project's sfx chain into sfx/<P>/catalog.json

Output: ``sfx/<project>/generated/<name>[_vNN].wav`` (``sfx/_shared/generated/`` without
``--project``) — 48 kHz, stereo, 24-bit PCM, peak-normalized to
-1 dBFS, never overwriting an existing file. Each recipe is a pure function
``(duration, pitch, seed) -> SfxGraph`` so it can be tested without ffmpeg.
"""

from __future__ import annotations

import argparse
import math
import random
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import agents
import locks
import wf_common as wc

SR = 48000
PEAK_TARGET_DB = -1.0
# volumedetect measures in s16, so the raw render keeps -12 dB headroom (summed partials and
# mixes can exceed full scale); the normalization pass then sets the peak to -1 dBFS.
HEADROOM = 0.25
GENERATED_DIR = wc.SFX_DIR / wc.SHARED / "generated"  # default without --project
MIN_DURATION, MAX_DURATION = 0.02, 30.0
MIN_PITCH, MAX_PITCH = 0.25, 4.0


@dataclass(frozen=True)
class SfxGraph:
    """lavfi sources (one ``-f lavfi -i`` each) and a filter_complex ending in ``[out]``."""

    sources: tuple[str, ...]
    filter: str


@dataclass(frozen=True)
class Recipe:
    name: str
    build: Callable[[float, float, int], SfxGraph]
    default_duration: float
    description: str
    tags: tuple[str, ...]


# --------------------------------------------------------------------- primitives


def fmt(x: float) -> str:
    """Compact, deterministic number formatting for filter arguments."""
    s = f"{x:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def _jit(rng: random.Random, x: float, amount: float = 0.04) -> float:
    return x * (1 + rng.uniform(-amount, amount))


def _noise(d: float, color: str, seed: int, amp: float = 0.8) -> str:
    return f"anoisesrc=d={fmt(d)}:c={color}:r={SR}:a={fmt(amp)}:seed={seed}"


def _eval(expr: str, d: float) -> str:
    return f"aevalsrc=exprs='{expr}':d={fmt(d)}:s={SR}"


def _chirp(f0: float, f1: float, rate: float) -> str:
    """Phase expression of a sine gliding exponentially from f0 towards f1 (rate 1/s)."""
    return f"2*PI*({fmt(f1)}*t+({fmt(f0 - f1)})*(1-exp(-{fmt(rate)}*t))/{fmt(rate)})"


def _glide(f0: float, f1: float, d: float) -> str:
    """Phase of an exponential sweep that reaches f1 exactly at t=d (up or down)."""
    k = math.log(f1 / f0) / d
    return f"2*PI*{fmt(f0)}*(exp({fmt(k)}*t)-1)/{fmt(k)}"


def _finish(label: str, d: float, fade_in: float, fade_out: float, curve_in: str = "tri",
            curve_out: str = "exp") -> str:
    """Envelope + exact length + 48 kHz stereo float output, labelled [out]."""
    fade_out = min(fade_out, d)
    return (f"[{label}]afade=t=in:st=0:d={fmt(min(fade_in, d))}:curve={curve_in},"
            f"afade=t=out:st={fmt(d - fade_out)}:d={fmt(fade_out)}:curve={curve_out},"
            f"atrim=end={fmt(d)},apad=whole_dur={fmt(d)},volume={HEADROOM},"
            f"aformat=sample_fmts=fltp:sample_rates={SR}:channel_layouts=stereo[out]")


def _single(chain: str, d: float, fade_in: float, fade_out: float, **curves: str) -> str:
    return f"[0:a]{chain}[m];" + _finish("m", d, fade_in, fade_out, **curves)


def _mix2(chain0: str, chain1: str, weights: str) -> str:
    return (f"[0:a]{chain0}[a];[1:a]{chain1}[b];"
            f"[a][b]amix=inputs=2:duration=longest:weights='{weights}'[m];")


# ------------------------------------------------------------------------ recipes


def whoosh(d: float, p: float, seed: int) -> SfxGraph:
    f = _jit(random.Random(seed), 1100 * p)
    chain = (f"highpass=f={fmt(f * 0.25)},bandpass=f={fmt(f)}:width_type=o:w=1.8,"
             f"lowpass=f={fmt(f * 3)},aecho=0.7:0.3:35:0.25")
    return SfxGraph((_noise(d, "pink", seed),),
                    _single(chain, d, d * 0.55, d * 0.45, curve_in="qsin", curve_out="qsin"))


def swoosh(d: float, p: float, seed: int) -> SfxGraph:
    f = _jit(random.Random(seed), 4800 * p)
    chain = f"highpass=f={fmt(f * 0.5)},bandpass=f={fmt(f)}:width_type=o:w=2"
    return SfxGraph((_noise(d, "white", seed),), _single(chain, d, d * 0.25, d * 0.75, curve_in="qsin"))


def pop(d: float, p: float, seed: int) -> SfxGraph:
    f0 = _jit(random.Random(seed), 900 * p)
    expr = f"sin({_chirp(f0, f0 * 0.35, 25)})*exp(-30*t)"
    return SfxGraph((_eval(expr, d),), _single("lowpass=f=6000", d, 0.002, d * 0.4))


def click(d: float, p: float, seed: int) -> SfxGraph:
    f = _jit(random.Random(seed), 2500 * p)
    chain = f"highpass=f={fmt(f)},lowpass=f={fmt(min(f * 4, 20000))}"
    return SfxGraph((_noise(d, "white", seed),), _single(chain, d, 0.001, d * 0.9))


def ding(d: float, p: float, seed: int) -> SfxGraph:
    f = _jit(random.Random(seed), 1320 * p, 0.01)
    expr = (f"(sin(2*PI*{fmt(f)}*t)+0.5*sin(2*PI*{fmt(f * 2.76)}*t)"
            f"+0.25*sin(2*PI*{fmt(f * 5.4)}*t))*exp(-3.2*t)")
    return SfxGraph((_eval(expr, d),), _single("highpass=f=200", d, 0.003, d * 0.3))


def impact(d: float, p: float, seed: int) -> SfxGraph:
    f0 = _jit(random.Random(seed), 120 * p)
    thump = _eval(f"sin({_chirp(f0, f0 * 0.38, 9)})*exp(-5*t)", d)
    body = _mix2("lowpass=f=400", f"lowpass=f={fmt(900 * p)},afade=t=out:st=0:d={fmt(d * 0.3)}", "1 0.5")
    return SfxGraph((thump, _noise(d, "brown", seed)), body + _finish("m", d, 0.002, d * 0.6))


def boom(d: float, p: float, seed: int) -> SfxGraph:
    f0 = _jit(random.Random(seed), 90 * p)
    sub = _eval(f"sin({_chirp(f0, f0 * 0.4, 3)})*exp(-1.8*t)", d)
    body = _mix2("aecho=0.8:0.5:60|120:0.35|0.2",
                 f"lowpass=f={fmt(250 * p)},afade=t=out:st=0:d={fmt(d * 0.5)}", "1 0.6")
    return SfxGraph((sub, _noise(d, "brown", seed)), body + _finish("m", d, 0.004, d * 0.7))


def riser(d: float, p: float, seed: int) -> SfxGraph:
    f0 = _jit(random.Random(seed), 200 * p)
    tone = _eval(f"sin({_glide(f0, f0 * 8, d)})*(t/{fmt(d)})", d)
    body = _mix2("lowpass=f=8000", f"highpass=f={fmt(1200 * p)},afade=t=in:st=0:d={fmt(d)}:curve=exp", "1 0.5")
    return SfxGraph((tone, _noise(d, "white", seed)), body + _finish("m", d, d * 0.2, 0.03, curve_out="tri"))


def downlifter(d: float, p: float, seed: int) -> SfxGraph:
    f0 = _jit(random.Random(seed), 1400 * p)
    tone = _eval(f"sin({_glide(f0, f0 / 11, d)})*(1-t/{fmt(d)})", d)
    body = _mix2("lowpass=f=6000", f"lowpass=f={fmt(3000 * p)},afade=t=out:st=0:d={fmt(d)}", "1 0.4")
    return SfxGraph((tone, _noise(d, "pink", seed)), body + _finish("m", d, 0.01, d * 0.5))


def glitch(d: float, p: float, seed: int) -> SfxGraph:
    rng = random.Random(seed)
    f, r, ph = rng.uniform(180, 420) * p, rng.uniform(14, 26), rng.uniform(0, math.pi)
    expr = f"0.6*sgn(sin(2*PI*{fmt(f)}*t))*gt(sin(2*PI*{fmt(r)}*t+{fmt(ph)}),0)"
    return SfxGraph((_eval(expr, d),), _single("acrusher=bits=6:samples=8:mix=0.7", d, 0.002, 0.02))


def typewriter(d: float, p: float, seed: int) -> SfxGraph:
    rng = random.Random(seed)
    period = rng.uniform(0.09, 0.13)
    env = _eval(f"exp(-mod(t,{fmt(period)})*120)*lt(mod(t,{fmt(period)}),0.03)", d)
    body = (f"[0:a]highpass=f={fmt(1500 * p)},bandpass=f={fmt(3500 * p)}:width_type=o:w=1.2[n];"
            f"[n][1:a]amultiply[m];")
    return SfxGraph((_noise(d, "white", seed), env), body + _finish("m", d, 0.001, 0.02))


def camera_shutter(d: float, p: float, seed: int) -> SfxGraph:
    t2 = _jit(random.Random(seed), 0.11, 0.1)
    env = _eval(f"exp(-t*90)+0.8*gte(t,{fmt(t2)})*exp(-(t-{fmt(t2)})*70)", d)
    body = f"[0:a]highpass=f={fmt(1200 * p)},lowpass=f={fmt(9000 * p)}[n];[n][1:a]amultiply[m];"
    return SfxGraph((_noise(d, "white", seed), env), body + _finish("m", d, 0.001, d * 0.3))


def notification(d: float, p: float, seed: int) -> SfxGraph:
    f = _jit(random.Random(seed), 880 * p, 0.02)
    t2 = min(0.14, d / 3)
    expr = (f"sin(2*PI*{fmt(f)}*t)*exp(-9*t)*lt(t,{fmt(t2)})"
            f"+sin(2*PI*{fmt(f * 1.5)}*t)*exp(-7*(t-{fmt(t2)}))*gte(t,{fmt(t2)})")
    return SfxGraph((_eval(expr, d),), _single("highpass=f=150", d, 0.003, d * 0.3))


def swipe(d: float, p: float, seed: int) -> SfxGraph:
    f = _jit(random.Random(seed), 3000 * p)
    chain = f"highpass=f={fmt(800 * p)},bandpass=f={fmt(f)}:width_type=o:w=1.5"
    return SfxGraph((_noise(d, "white", seed),),
                    _single(chain, d, d * 0.4, d * 0.6, curve_in="qsin", curve_out="qsin"))


def bass_drop(d: float, p: float, seed: int) -> SfxGraph:
    f0 = _jit(random.Random(seed), 160 * p)
    expr = f"sin({_chirp(f0, f0 * 0.2, 2.2)})*min(1,t*20)*exp(-0.6*t)"
    return SfxGraph((_eval(expr, d),), _single("lowpass=f=400", d, 0.005, d * 0.4))


def sea_wash(d: float, p: float, seed: int) -> SfxGraph:
    """Distant wave: brown/pink noise that swells and recedes, low-passed (no tonal content)."""
    f = _jit(random.Random(seed), 900 * p)
    chain = (f"lowpass=f={fmt(f)},highpass=f=60,"
             f"volume='0.25+0.75*sin(PI*t/{fmt(d)})':eval=frame")
    return SfxGraph((_noise(d, "pink", seed),),
                    _single(chain, d, d * 0.45, d * 0.5, curve_in="qsin", curve_out="qsin"))


def soft_swell(d: float, p: float, seed: int) -> SfxGraph:
    """Gentle airy swell (soft reverse-cymbal feel) for calm transitions and title reveals."""
    f = _jit(random.Random(seed), 2200 * p)
    chain = (f"highpass=f={fmt(f * 0.3)},bandpass=f={fmt(f)}:width_type=o:w=2.5,"
             f"aecho=0.8:0.6:60|110:0.3|0.2")
    return SfxGraph((_noise(d, "pink", seed),),
                    _single(chain, d, d * 0.8, d * 0.2, curve_in="exp", curve_out="qsin"))


RECIPES: dict[str, Recipe] = {r.name: r for r in [
    Recipe("whoosh", whoosh, 0.6, "Air whoosh for cuts and fast moves", ("transition", "air")),
    Recipe("swoosh", swoosh, 0.35, "Bright short swoosh for text slides", ("transition", "air", "bright")),
    Recipe("pop", pop, 0.12, "Bubble pop for keyword / sticker entrances", ("ui", "accent")),
    Recipe("click", click, 0.04, "Mouse/UI click", ("ui",)),
    Recipe("ding", ding, 1.2, "Bell ding for reveals and correct answers", ("accent", "bell")),
    Recipe("impact", impact, 0.8, "Punchy hit for slams and hard cuts", ("hit", "low")),
    Recipe("boom", boom, 2.0, "Cinematic boom with tail", ("hit", "low", "cinematic")),
    Recipe("riser", riser, 2.0, "Tension riser before a reveal", ("build", "transition")),
    Recipe("downlifter", downlifter, 1.5, "Falling sweep after a drop", ("release", "transition")),
    Recipe("glitch", glitch, 0.5, "Digital glitch stutter", ("digital", "transition")),
    Recipe("typewriter", typewriter, 1.5, "Typewriter key clicks for typing text", ("ui", "text")),
    Recipe("camera_shutter", camera_shutter, 0.35, "Photo camera shutter", ("ui", "photo")),
    Recipe("notification", notification, 0.6, "Two-tone phone notification", ("ui", "phone")),
    Recipe("swipe", swipe, 0.25, "Quick phone swipe", ("ui", "transition")),
    Recipe("bass_drop", bass_drop, 2.5, "Sub bass drop for beat drops", ("hit", "low", "music")),
    Recipe("sea_wash", sea_wash, 3.0, "Distant wave wash for beach and calm moments", ("ambience", "nature", "calm")),
    Recipe("soft_swell", soft_swell, 1.6, "Gentle airy swell for calm transitions and titles", ("transition", "air", "calm")),
]}


def build_graph(name: str, duration: float | None = None, pitch: float = 1.0, seed: int = 0) -> SfxGraph:
    """Validated recipe call. Raises KeyError (unknown recipe) or ValueError (bad params)."""
    recipe = RECIPES[name]
    d = recipe.default_duration if duration is None else float(duration)
    if not MIN_DURATION <= d <= MAX_DURATION:
        raise ValueError(f"duration must be within {MIN_DURATION}-{MAX_DURATION} s")
    if not MIN_PITCH <= pitch <= MAX_PITCH:
        raise ValueError(f"pitch must be within {MIN_PITCH}-{MAX_PITCH}")
    return recipe.build(round(d, 4), float(pitch), int(seed))


# ----------------------------------------------------------------------- commands


def synth_cmd(ffmpeg: str, graph: SfxGraph, dst: Path) -> list[str]:
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-n"]
    for src in graph.sources:
        cmd += ["-f", "lavfi", "-i", src]
    return cmd + ["-filter_complex", graph.filter, "-map", "[out]", "-c:a", "pcm_f32le", str(dst)]


def volumedetect_cmd(ffmpeg: str, src: Path) -> list[str]:
    return [ffmpeg, "-hide_banner", "-nostats", "-i", str(src), "-af", "volumedetect", "-f", "null", "-"]


def normalize_cmd(ffmpeg: str, src: Path, dst: Path, gain_db: float) -> list[str]:
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-n", "-i", str(src),
            "-af", f"volume={fmt(gain_db)}dB", "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s24le",
            "-map_metadata", "-1", "-fflags", "+bitexact", str(dst)]


def parse_max_volume(stderr: str) -> float | None:
    m = re.findall(r"max_volume:\s*(-?[\d.]+|-inf) dB", stderr)
    if not m or m[-1] == "-inf":
        return None
    return float(m[-1])


def normalization_gain(max_volume_db: float, target_db: float = PEAK_TARGET_DB) -> float:
    return round(target_db - max_volume_db, 2)


def output_path(out_dir: Path, name: str) -> Path:
    return wc.unique_path(Path(out_dir) / f"{name}.wav")


def generate(name: str, duration: float | None, pitch: float, seed: int, out_dir: Path,
             ffmpeg: str, runner: Callable[..., Any] = wc.run) -> Path:
    """Synthesize, peak-normalize and publish one effect; returns the new file."""
    graph = build_graph(name, duration, pitch, seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    partial = wc.temp_sibling(out_dir / f"{name}.wav")
    with tempfile.TemporaryDirectory(prefix="sfx-") as tmp:
        raw = Path(tmp) / "raw.wav"
        proc = runner(synth_cmd(ffmpeg, graph, raw))
        if proc.returncode != 0:
            raise wc.WorkflowError(f"ffmpeg failed for '{name}': {proc.stderr.strip()[-400:]}")
        peak = parse_max_volume(runner(volumedetect_cmd(ffmpeg, raw)).stderr)
        gain = normalization_gain(peak) if peak is not None else 0.0
        try:
            proc = runner(normalize_cmd(ffmpeg, raw, partial, gain))
            if proc.returncode != 0:
                raise wc.WorkflowError(f"normalization failed for '{name}': {proc.stderr.strip()[-400:]}")
            with locks.assets(out_dir):
                return wc.publish_new(partial, output_path(out_dir, name))
        finally:
            partial.unlink(missing_ok=True)


# ------------------------------------------------------------------------ catalog


def tags_from_name(file_name: str, folders: list[str]) -> list[str]:
    """Lowercase word tokens from a file name plus its folders; drops numbers and vNN."""
    stem = Path(file_name).stem
    tokens = re.split(r"[^a-zA-Z0-9]+", stem) + list(folders)
    out: list[str] = []
    for tok in (t.lower() for t in tokens):
        if tok and not tok.isdigit() and not re.fullmatch(r"v\d+", tok) and tok not in out:
            out.append(tok)
    return out


def generated_dir(project: str | None, workspace: wc.Workspace | None = None) -> Path:
    """Where synthesized effects go: ``sfx/<project>/generated/`` or ``sfx/_shared/generated/``."""
    ws = workspace or wc.current_workspace()
    base = ws.project_dir("sfx", project) if project else ws.dir("sfx") / wc.SHARED
    return base / "generated"


def catalog_path(project: str | None, workspace: wc.Workspace | None = None) -> Path:
    ws = workspace or wc.current_workspace()
    return (ws.project_dir("sfx", project) if project else ws.dir("sfx") / wc.SHARED) / "catalog.json"


def build_chain_catalog(project: str | None, workspace: wc.Workspace | None = None,
                        probe_fn: Callable[[Path], dict | None] = wc.probe) -> dict:
    """Catalog of the sfx visible to ``project`` (project → _shared → loose root files)."""
    ws = workspace or wc.current_workspace()
    items = []
    for asset in wc.resolve_assets("sfx", project, sorted(wc.AUDIO_EXTS), ws):
        folders = [f for f in asset["path"].parent.relative_to(ws.dir("sfx")).parts
                   if f not in ("generated", wc.SHARED) and wc.slugify(f) != project]
        info = probe_fn(asset["path"]) or {}
        items.append({"file": wc.rel(asset["path"], ws.root), "scope": asset["scope"],
                      "origin": "generated" if asset["path"].parent.name == "generated" else "user",
                      "duration": info.get("duration"), "tags": tags_from_name(asset["name"], folders)})
    return {"generated_at": wc.now_iso(), "project": project, "items": items}


def build_catalog(sfx_dir: Path, probe_fn: Callable[[Path], dict | None] = wc.probe) -> dict:
    items = []
    for path in wc.list_media(sfx_dir, wc.AUDIO_EXTS, recursive=True):
        relp = path.relative_to(sfx_dir)
        folders = list(relp.parent.parts)
        info = probe_fn(path) or {}
        items.append({
            "file": relp.as_posix(),
            "origin": "generated" if folders[:1] == ["generated"] else "user",
            "duration": info.get("duration"),
            "tags": tags_from_name(path.name, [f for f in folders if f != "generated"]),
        })
    return {"generated_at": wc.now_iso(), "root": wc.rel(sfx_dir), "items": items}


# ---------------------------------------------------------------------------- CLI


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("sfx", help="synthesize sound effects / index sfx/", description=__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list", action="store_true", help="list recipes")
    mode.add_argument("--name", choices=sorted(RECIPES), help="recipe to generate")
    mode.add_argument("--all", action="store_true", help="generate every recipe once")
    mode.add_argument("--catalog", action="store_true", help="write sfx/<project|_shared>/catalog.json")
    p.add_argument("--project", help="project: generate into sfx/<project>/generated/, catalog its chain")
    p.add_argument("--duration", type=float, help="seconds (default: recipe default)")
    p.add_argument("--pitch", type=float, default=1.0, help="frequency multiplier (0.25-4)")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--variants", type=int, default=1, help="number of seeded variants")
    p.add_argument("--out-dir", type=Path, help="explicit output folder (default: per project)")
    p.set_defaults(func=run)
    return p


def run(args: argparse.Namespace) -> int:
    if args.list:
        for r in RECIPES.values():
            print(f"{r.name:<15} {r.default_duration:>5.2f}s  {r.description}  [{', '.join(r.tags)}]")
        return 0
    ws = wc.current_workspace()
    project = wc.slugify(args.project) if args.project else None
    if args.catalog:
        if not wc.find_ffprobe() and not wc.find_ffmpeg():
            wc.warn("ffmpeg/ffprobe missing: durations left empty")
        target = catalog_path(project, ws)
        with locks.assets(target):  # scan + write: a slower, older scan never replaces a newer one
            catalog = build_chain_catalog(project, ws)
            wc.write_json_atomic(target, catalog)
        print(f"Indexed {len(catalog['items'])} file(s) → {wc.rel(target)}")
        return 0
    if args.out_dir:
        agents.authorize_output(args.out_dir)
    args.out_dir = args.out_dir or generated_dir(project, ws)
    ffmpeg = wc.require_ffmpeg()
    names = sorted(RECIPES) if args.all else [args.name]
    for name in names:
        for v in range(max(1, args.variants)):
            try:
                dst = generate(name, args.duration, args.pitch, args.seed + v, args.out_dir, ffmpeg)
            except ValueError as exc:
                raise wc.WorkflowError(str(exc)) from exc
            print(f"Wrote {wc.rel(dst)}")
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "sfx"))
