"""Color, light and finishing filters for render.py (ffmpeg filter strings).

  color   per source or per segment: corrects the footage and matches shots
  look    global: one finish over the whole picture, below icons, graphics and captions

All color math runs in 10-bit RGB in a single pass so a soft gradient (a wall, the sky) does not band.
Every RGB <-> YUV step names the BT.709 matrix: left to its defaults ffmpeg may pick BT.601 and shift hues.
"""

from __future__ import annotations

# key: (min, max). Neutral is always 0 (or absent).
COLOR_KEYS = {"exposure": (-3, 3), "contrast": (-1, 1), "saturation": (-1, 1), "vibrance": (-1, 1),
              "temperature": (-1, 1), "tint": (-1, 1), "blacks": (-1, 1), "whites": (-1, 1),
              "lut_strength": (0, 1), "denoise": (0, 1), "sharpen": (0, 1)}
LOOK_KEYS = {**COLOR_KEYS, "vignette": (0, 1), "bloom": (0, 1), "grain": (0, 1)}

TO_RGB = "scale=in_color_matrix=bt709:in_range=tv:out_range=pc,format=gbrp10le"
TAG = "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"
TO_YUV = f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,{TAG}"


def check(cfg: dict, allowed: dict, where: str) -> dict:
    """Stop on typos and out-of-range values: a silently ignored correction is worse than an error."""
    for k, v in cfg.items():
        if k == "lut":
            continue
        if k not in allowed:
            raise SystemExit(f"{where}: unknown key {k!r}. Allowed: lut, {', '.join(allowed)}")
        lo, hi = allowed[k]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
            raise SystemExit(f"{where}.{k} = {v!r}: expected a number between {lo} and {hi} (0 = unchanged)")
    return cfg


def _tone(cfg: dict) -> str | None:
    """Exposure, white balance, contrast, blacks and whites as one lookup table per channel."""
    ev, con = float(cfg.get("exposure", 0)), float(cfg.get("contrast", 0))
    temp, tint = float(cfg.get("temperature", 0)), float(cfg.get("tint", 0))
    blk, wht = float(cfg.get("blacks", 0)), float(cfg.get("whites", 0))
    if not any((ev, con, temp, tint, blk, wht)):
        return None
    gain = {"r": 1 + 0.16 * temp + 0.05 * tint, "g": 1 - 0.10 * tint, "b": 1 - 0.22 * temp + 0.05 * tint}
    luma = 0.2126 * gain["r"] + 0.7152 * gain["g"] + 0.0722 * gain["b"]   # keep brightness while shifting hue
    out = []
    for ch, g in gain.items():
        k = g / luma * 2 ** (ev / 2.2)
        e = f"st(0,val/maxval*{k:.5f});"
        if ev > 0:   # soft shoulder: highlights roll off instead of clipping (all channels, or whites tint)
            e += "st(0,if(gt(ld(0),0.8),0.8+0.2*(1-exp(-(ld(0)-0.8)/0.2)),ld(0)));"
        if con:
            e += f"st(0,ld(0)+{con:.4f}*(ld(0)*ld(0)*(3-2*ld(0))-ld(0)));"
        if blk:
            e += f"st(0,ld(0)+{0.15 * blk:.4f}*pow(1-ld(0),3));"
        if wht:
            e += f"st(0,ld(0)+{0.15 * wht:.4f}*pow(ld(0),3));"
        out.append(f"{ch}='{e}clip(ld(0),0,1)*maxval'")
    return "lutrgb=" + ":".join(out)


def _filter_path(path) -> str:
    return str(path).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def apply_color(g, cur: str, cfg: dict, lut_path) -> str:
    """Denoise -> tone and white balance -> saturation -> LUT -> sharpen. YUV in, YUV out."""
    pre = []
    if cfg.get("denoise"):
        n = float(cfg["denoise"])
        pre.append(f"hqdn3d={1 + 5 * n:.2f}:{1 + 4 * n:.2f}:{2 + 7 * n:.2f}:{2 + 7 * n:.2f}")
    rgb = []
    tone = _tone(cfg)
    if tone:
        rgb.append(tone)
    if cfg.get("saturation"):
        s = 1 + float(cfg["saturation"])
        lr, lg, lb = (w * (1 - s) for w in (0.2126, 0.7152, 0.0722))
        rgb.append(f"colorchannelmixer=rr={lr + s:.4f}:rg={lg:.4f}:rb={lb:.4f}:gr={lr:.4f}:gg={lg + s:.4f}"
                   f":gb={lb:.4f}:br={lr:.4f}:bg={lg:.4f}:bb={lb + s:.4f}")
    if cfg.get("vibrance"):
        rgb.append(f"vibrance=intensity={0.5 * float(cfg['vibrance']):.3f}")
    post = [f"unsharp=5:5:{0.9 * float(cfg['sharpen']):.3f}:5:5:0"] if cfg.get("sharpen") else []
    if lut_path:
        a, b, c, out = g.label("g"), g.label("g"), g.label("g"), g.label("g")
        g.add(f"[{cur}]{','.join(pre + [TO_RGB] + rgb)},split[{a}][{b}]")
        g.add(f"[{b}]lut3d=file='{_filter_path(lut_path)}'[{c}]")
        g.add(f"[{a}][{c}]blend=all_mode=normal:all_opacity={1 - float(cfg.get('lut_strength', 1)):.3f},"
              f"{','.join([TO_YUV] + post)}[{out}]")
        return out
    if rgb:
        pre += [TO_RGB] + rgb + [TO_YUV]
    if not pre + post:
        return cur
    out = g.label("g")
    g.add(f"[{cur}]{','.join(pre + post)}[{out}]")
    return out


def _still(g, W: int, H: int, fps: int, total: float, fmt: str, geq: str) -> str:
    """A light or shadow map computed ONCE at quarter size, scaled up and held for the whole video."""
    lab = g.label("mask")
    g.add(f"color=c=black:s={W // 4}x{H // 4}:r={fps}:d={1 / fps:.5f},format={fmt},geq={geq},"
          f"scale={W}:{H}:flags=bicubic,loop=loop=-1:size=1:start=0,trim=duration={total:.3f},"
          f"setpts=N/{fps}/TB[{lab}]")
    return lab


def _dist(x: float, y: float, radius: float) -> str:
    """Distance to (x, y) in units of `radius` (fraction of the frame WIDTH, so it stays round)."""
    return f"hypot((X/W-{x:.4f}),(Y/H-{y:.4f})*H/W)/{max(radius, 0.01):.4f}"


def shade(g, cur: str, alpha: str, W: int, H: int, fps: int, total: float, en: str = "", fade: str = "") -> str:
    """Darken with a soft mask (vignette, spotlight). `alpha` is a geq expression, 0-1."""
    m = _still(g, W, H, fps, total, "yuva444p", f"lum=16:cb=128:cr=128:a='255*({alpha})'")
    if fade:
        f = g.label("mask")
        g.add(f"[{m}]{fade}[{f}]")
        m = f
    out = g.label("v")
    g.add(f"[{cur}][{m}]overlay=0:0:format=yuv420{':' + en if en else ''}[{out}]")
    return out


def spotlight(g, cur: str, e: dict, t0: float, t1: float, W: int, H: int, fps: int, total: float, en: str) -> str:
    d = _dist(float(e.get("x", 0.5)), float(e.get("y", 0.4)), float(e.get("radius", 0.45)))
    f = min(float(e.get("fade", 0.25)), (t1 - t0) / 2)
    fade = (f"fade=t=in:st={t0:.3f}:d={f:.3f}:alpha=1,fade=t=out:st={t1 - f:.3f}:d={f:.3f}:alpha=1" if f > 0 else "")
    amt = float(e.get("intensity", 0.5))
    # full light inside half the radius, smooth fall-off to 1.5 x radius
    p = f"clip({d}-0.5,0,1)"
    return shade(g, cur, f"{amt:.3f}*{p}*{p}*(3-2*{p})", W, H, fps, total, en, fade)


def light(g, cur: str, e: dict, t0: float, t1: float, W: int, H: int, fps: int, total: float, en: str) -> str:
    """Soft colored light from a point (can sit outside the frame), screen-blended like a real spill."""
    col = str(e.get("color", "#FFFFFF")).lstrip("#")
    amt = float(e.get("intensity", 0.3))
    d = _dist(float(e.get("x", 0.0)), float(e.get("y", 0.3)), float(e.get("radius", 0.8)))
    chan = [int(col[i:i + 2], 16) / 255 * amt for i in (0, 2, 4)]
    m = _still(g, W, H, fps, total, "gbrp10le",
               ":".join(f"{n}='1023*{c:.4f}*exp(-2*{d}*{d})'" for n, c in zip("rgb", chan)))
    f = min(float(e.get("fade", 0.25)), (t1 - t0) / 2)
    if f > 0:
        fl = g.label("mask")
        g.add(f"[{m}]fade=t=in:st={t0:.3f}:d={f:.3f},fade=t=out:st={t1 - f:.3f}:d={f:.3f}[{fl}]")
        m = fl
    a, out = g.label("g"), g.label("v")
    g.add(f"[{cur}]{TO_RGB}[{a}]")
    g.add(f"[{a}][{m}]blend=all_mode=screen:{en},{TO_YUV}[{out}]")
    return out


def finish(g, cur: str, look: dict, W: int, H: int, fps: int, total: float) -> str:
    """Bloom -> vignette -> grain, after the global color."""
    if look.get("bloom"):
        a, b, c, out = g.label("g"), g.label("g"), g.label("g"), g.label("v")
        # only real highlights glow (lamps, windows, reflections), half-neutral so skin does not turn orange
        hot = "'clip((val/maxval-0.78)/0.2,0,1)*val'"
        half = ":".join(f"{o}{i}={w / 2 + (0.5 if o == i else 0):.4f}"
                        for o in "rgb" for i, w in zip("rgb", (0.2126, 0.7152, 0.0722)))
        g.add(f"[{cur}]{TO_RGB},split[{a}][{b}]")
        g.add(f"[{b}]scale={W // 4}:{H // 4},colorchannelmixer={half},lutrgb=r={hot}:g={hot}:b={hot},gblur=sigma={W / 90:.1f},"
              f"scale={W}:{H}:flags=bicubic[{c}]")
        g.add(f"[{a}][{c}]blend=all_mode=screen:all_opacity={0.8 * float(look['bloom']):.3f},{TO_YUV}[{out}]")
        cur = out
    if look.get("vignette"):
        p = f"clip(({_dist(0.5, 0.45, 1.0)}-0.35)/0.75,0,1)"
        cur = shade(g, cur, f"{0.75 * float(look['vignette']):.3f}*{p}*{p}*(3-2*{p})", W, H, fps, total)
    if look.get("grain"):
        out = g.label("v")
        g.add(f"[{cur}]noise=c0s={max(1, round(22 * float(look['grain'])))}:c0f=t[{out}]")
        cur = out
    return cur
