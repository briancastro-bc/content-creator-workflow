"""Caption builder: output-timeline words -> styled ASS (burned in by ffmpeg/libass) or SRT
(for importing into CapCut / DaVinci).

Two modes:
  word   one word at a time; keywords bigger, in the accent color and their own font, with a
         treatment (pop, slam, rise, type); a word spoken while a keyword is still on screen,
         or a declared pair [i, j], sits stacked ABOVE the keyword.
  chunk  2-4 words at a time with the spoken word highlighted (karaoke style).

Presets only describe BEHAVIOR (mode, scale, position, case, animation). Fonts and colors belong to
the project: they come from edit.json "style", and any value can be overridden in "captions".
"""

from __future__ import annotations

import re

from common import font_metrics, hex_to_ass

# Sizes are real letter px (em) on a 1080x1920 canvas, the same for any font; they scale with the output. "y" is the caption
# center; the platform UI starts at ~0.79, so every default leaves room to move down.
CAPTION_PRESETS: dict[str, dict] = {
    "general": {
        "mode": "chunk", "size": 66, "uppercase": False, "key_scale": 1.4, "y": 0.68,
        "chunk_words": 3, "chunk_chars": 20, "treatment": "pop", "soft_shadow": True,
    },
    "random-facts": {
        "mode": "word", "size": 70, "uppercase": False, "key_scale": 2.3, "y": 0.71,
        "treatment": "pop", "soft_shadow": True,
    },
    "educational-tech": {
        "mode": "chunk", "size": 66, "uppercase": False, "key_scale": 1.35, "y": 0.68,
        "chunk_words": 3, "chunk_chars": 18, "treatment": "pop", "soft_shadow": True,
    },
    "storytelling-lifestyle": {
        "mode": "chunk", "size": 60, "uppercase": False, "key_scale": 1.3, "y": 0.70,
        "chunk_words": 4, "chunk_chars": 24, "treatment": "rise", "soft_shadow": True,
    },
    "product-ugc": {
        "mode": "chunk", "size": 68, "uppercase": True, "key_scale": 1.5, "y": 0.67,
        "chunk_words": 2, "chunk_chars": 14, "treatment": "pop", "soft_shadow": False,
    },
    "entertainment": {
        "mode": "word", "size": 84, "uppercase": True, "key_scale": 1.9, "y": 0.71,
        "treatment": "slam", "soft_shadow": False,
    },
    "podcast": {
        "mode": "chunk", "size": 62, "uppercase": True, "key_scale": 1.3, "y": 0.71,
        "chunk_words": 3, "chunk_chars": 20, "treatment": "pop", "soft_shadow": False,
    },
}
DEFAULT_PRESET = "general"
PRESET_ALIASES = {"humor": "entertainment", "comedy": "entertainment", "ugc": "product-ugc",
                  "storytelling": "storytelling-lifestyle", "vlog": "storytelling-lifestyle",
                  "educational": "educational-tech", "tech": "educational-tech", "datos": "random-facts"}
FALLBACK_FONT = "Sans"
PHRASE_GAP = 0.35   # a pause longer than this in the raw clip ends a phrase (same as auto_cut --max-gap)


def caption_style(preset: str, overrides: dict | None, style: dict | None = None) -> dict:
    """Preset behavior <- project style <- captions overrides (the last one wins)."""
    name = PRESET_ALIASES.get(preset, preset)
    cfg = dict(CAPTION_PRESETS.get(name, CAPTION_PRESETS[DEFAULT_PRESET]))
    style = style or {}
    fonts, colors = style.get("fonts") or {}, style.get("colors") or {}
    for key, value in (("font", fonts.get("caption")), ("key_font", fonts.get("keyword")),
                       ("color", colors.get("text")), ("accent", colors.get("accent")),
                       ("highlight", colors.get("highlight")), ("outline_color", colors.get("outline"))):
        if value:
            cfg[key] = value
    for k, v in (overrides or {}).items():
        if k not in ("keywords", "pairs", "hide", "fixes", "enabled"):
            cfg[k] = v
    cfg["font_declared"] = bool(cfg.get("font"))
    cfg.setdefault("font", cfg.get("key_font") or FALLBACK_FONT)
    cfg.setdefault("key_font", cfg["font"])
    cfg.setdefault("color", "#FFFFFF")
    cfg.setdefault("accent", cfg["color"])        # no accent declared: size alone carries the emphasis
    cfg.setdefault("highlight", cfg["accent"])
    cfg.setdefault("outline_color", "#101010")
    return cfg


def used_fonts(cfg: dict, keywords: list[dict]) -> list[str]:
    names = [cfg["font"], cfg["key_font"]] + [d["font"] for d in keywords if d.get("font")]
    return list(dict.fromkeys(names))


def _ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    cs = int(round((s - int(s)) * 100))
    if cs == 100:
        s, cs = s + 1, 0
    return f"{int(h)}:{int(m):02d}:{int(s):02d}.{cs:02d}"


def _esc(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")")


def _clean(word: str, upper: bool) -> str:
    w = word.strip()
    w = re.sub(r"^[¿¡\"'“”«»(]+|[\"'“”«»),.;:!?…]+$", "", w) or w
    return w.upper() if upper else w


def _visible(words: list[dict], hide: set[int]) -> list[dict]:
    """Words to show. A hidden word gives its time to the one before it, so "45°" (with "y cinco grados"
    hidden) stays on screen while the rest is spoken."""
    out: list[dict] = []
    for w in words:
        if w["i"] not in hide and w["word"].strip():
            out.append(dict(w))
        elif out and w["start"] - out[-1]["end"] < PHRASE_GAP and (w.get("src_gap") or 0) <= PHRASE_GAP:
            out[-1]["end"] = max(out[-1]["end"], w["end"])
    return out


def _ends(vis: list[dict]) -> dict[int, float]:
    """Each word stays until the next one starts (short gaps) or a beat after it ends."""
    out = {}
    for k, w in enumerate(vis):
        nxt = vis[k + 1]["start"] if k + 1 < len(vis) else None
        end = nxt if (nxt is not None and nxt - w["end"] < 0.6) else w["end"] + 0.25
        out[w["i"]] = max(end, w["start"] + 0.12)
    return out


def _treatment(name: str, text: str, x: int, y: int, dur_ms: int) -> str:
    if name == "slam":
        return rf"{{\pos({x},{y})\fscx260\fscy260\alpha&HFF&\t(0,110,\fscx100\fscy100\alpha&H00&)}}" + text
    if name == "rise":
        return rf"{{\move({x},{y + 70},{x},{y},0,140)\fad(90,0)}}" + text
    if name == "type":
        step = max(25, min(70, int(dur_ms * 0.5 / max(1, len(text)))))
        letters = "".join(rf"{{\alpha&HFF&\t({i * step},{i * step + 1},\alpha&H00&)}}" + _esc(c)
                          for i, c in enumerate(text))
        return rf"{{\pos({x},{y})}}" + letters
    if name == "none":
        return rf"{{\pos({x},{y})}}" + text
    # pop (default): scale 0 -> 115 -> 100 %
    return rf"{{\pos({x},{y})\fscx10\fscy10\t(0,80,\fscx115\fscy115)\t(80,160,\fscx100\fscy100)}}" + text


def _chunks(vis: list[dict], cfg: dict) -> list[list[dict]]:
    """Group words into on-screen phrases. A phrase never crosses a sentence end, a pause, or a pause
    that the cut removed (src_gap), so the last words of one sentence don't join the next."""
    out: list[list[dict]] = []
    soft: set[int] = set()      # chunks split only for length, not by the phrase
    for w in vis:
        cur = out[-1] if out else None
        src_gap = w.get("src_gap", 0.0)
        if (cur is None or w["start"] - cur[-1]["end"] > PHRASE_GAP
                or src_gap is None or src_gap > PHRASE_GAP
                or re.search(r"[.!?;:,…]$", cur[-1]["word"])):
            out.append([w])
        elif (len(cur) >= cfg.get("chunk_words", 3)
                or len(" ".join(v["word"] for v in cur)) + len(w["word"]) > cfg.get("chunk_chars", 20)):
            soft.add(len(out))
            out.append([w])
        else:
            cur.append(w)
    for k in soft:              # a phrase should not end in a lone word: borrow one from the chunk before
        if len(out[k]) == 1 and len(out[k - 1]) > 2 and (
                len(out[k - 1][-1]["word"]) + len(out[k][0]["word"]) < cfg.get("chunk_chars", 20)):
            out[k].insert(0, out[k - 1].pop())
    return out


def _fit(text: str, font: str, size: float, max_w: float, files: dict[str, str]) -> float:
    """Shrink a text that would leave the frame. Wide fonts make long keywords overflow."""
    width = _line_w(text, font, size, files)
    return size if width <= max_w else size * max_w / width


def build_ass(words: list[dict], cfg: dict, keywords: list[dict], pairs: list[list[int]],
              hide: list[int], width: int, height: int, files: dict[str, str] | None = None) -> str:
    files = files or {}
    k = height / 1920
    size = round(cfg["size"] * k)
    key_size = round(size * cfg["key_scale"])
    x, y = width // 2, round(height * cfg["y"])
    y_top = round(y - key_size * 0.72 - size * 0.3)
    shadow = r"\blur6" if cfg.get("soft_shadow") else r"\blur1"
    out_col = "&H70000000" if cfg.get("soft_shadow") else "&H00000000"
    max_w = width * 0.84
    bold = 0 if cfg["font_declared"] else -1
    outline = max(2, round((4 if cfg.get("soft_shadow") else 6) * k))
    spacing = round(-0.02 * size, 1)
    head = [
        # without the matrix, libass assumes BT.601 and shifts the project's colors
        "[Script Info]", "ScriptType: v4.00+", "YCbCr Matrix: TV.709", f"PlayResX: {width}", f"PlayResY: {height}",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Normal,{cfg['font']},{_ass_size(cfg['font'], size, files)},{hex_to_ass(cfg['color'])},&H000000FF,{out_col},&H80000000,"
        f"{bold},0,0,0,100,100,{spacing},0,1,{outline},0,5,60,60,0,1",
        f"Style: Key,{cfg['key_font']},{_ass_size(cfg['key_font'], key_size, files)},{hex_to_ass(cfg['accent'])},&H000000FF,"
        f"{hex_to_ass(cfg['outline_color'], 0x33)},&H80000000,{bold},0,0,0,100,100,0,0,1,{max(3, round(5 * k))},0,5,40,40,0,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    ev: list[str] = []
    up = bool(cfg.get("uppercase"))
    kw = {int(d["w"]): d for d in keywords}
    hidden = set(int(h) for h in hide)

    def add(a: float, b: float, style: str, text: str, layer: int = 0) -> None:
        if b - a >= 0.04:
            ev.append(f"Dialogue: {layer},{_ts(a)},{_ts(b)},{style},,0,0,0,,{text}")

    vis = _visible(words, hidden)
    ends = _ends(vis)

    if cfg["mode"] == "word":
        pair_top = {int(i): int(j) for i, j in pairs}
        holds: list[tuple[float, float]] = []
        for w in vis:
            if w["i"] in kw:
                ends[w["i"]] = max(ends[w["i"]], w["start"] + 0.6)
                holds.append((w["start"], ends[w["i"]]))
        for w in vis:
            a, b = w["start"], ends[w["i"]]
            text = _esc(_clean(w["word"], up))
            if w["i"] in kw:
                d = kw[w["i"]]
                if d.get("text"):
                    text = _esc(d["text"].upper() if up else d["text"])
                over = ""
                if d.get("color"):
                    over += rf"\c{hex_to_ass(d['color'])}"
                if d.get("font"):
                    over += rf"\fn{d['font']}"
                want = size * float(d.get("scale", cfg["key_scale"]))
                kf = d.get("font") or cfg["key_font"]
                over += rf"\fs{_ass_size(kf, _fit(text, kf, want, max_w, files), files)}"
                body = _treatment(d.get("treatment", cfg.get("treatment", "pop")), text, x, y,
                                  int((b - a) * 1000))
                add(a, b, "Key", body.replace("}", over + r"\blur1}", 1), layer=2)
            elif w["i"] in pair_top:
                j = pair_top[w["i"]]
                end = ends.get(j, b) if j in ends else b
                add(a, max(b, end), "Normal", rf"{{\pos({x},{y_top}){shadow}\fad(60,0)}}" + text, layer=1)
            else:
                in_hold = any(h0 < a < h1 for h0, h1 in holds)
                yy = y_top if in_hold else y
                if in_hold:
                    b = min(b, next(h1 for h0, h1 in holds if h0 < a < h1))
                add(a, b, "Normal", rf"{{\pos({x},{yy}){shadow}\fscx88\fscy88\t(0,60,\fscx100\fscy100)}}" + text)
    else:
        hl = hex_to_ass(cfg["highlight"])
        plain = cfg["highlight"].upper() == cfg["color"].upper()   # no accent: dim the words not being said
        acc = hex_to_ass(cfg["accent"])
        for c in _chunks(vis, cfg):
            est = sum(_line_w(_label(v, kw, up), cfg["key_font"] if v["i"] in kw else cfg["font"],
                              size * (cfg["key_scale"] if v["i"] in kw else 1), files) for v in c)
            est += size * 0.25 * (len(c) - 1)
            px = size * min(1, max_w / est)
            fs = rf"\fs{_ass_size(cfg['font'], px, files)}"
            key_fs = _ass_size(cfg["key_font"], px * cfg["key_scale"], files)
            for n, w in enumerate(c):
                a = w["start"] if n else c[0]["start"]
                b = c[n + 1]["start"] if n + 1 < len(c) else ends[c[-1]["i"]]
                parts = []
                for v in c:
                    t = _esc(_label(v, kw, up))
                    if v["i"] in kw:
                        col = hex_to_ass(kw[v["i"]]["color"]) if kw[v["i"]].get("color") else acc
                        parts.append(rf"{{\c{col}\fn{cfg['key_font']}\fs{key_fs}}}{t}{{\r}}")
                    elif v is w:
                        parts.append(rf"{{\c{hl}}}{t}{{\r}}")
                    else:
                        parts.append(rf"{{\alpha&H66&}}{t}{{\r}}" if plain else t)
                anim = r"\fscx85\fscy85\t(0,70,\fscx100\fscy100)" if n == 0 else ""
                if n == 0 and cfg.get("treatment") == "rise":
                    head_tag = rf"{{\move({x},{y + 40},{x},{y},0,120)\fad(80,0){shadow}{fs}}}"
                else:
                    head_tag = rf"{{\pos({x},{y}){shadow}{fs}{anim}}}"
                add(a, b, "Normal", head_tag + " ".join(parts).replace(r"{\r}", "{\\r" + shadow + fs + "}"))
    return "\n".join(head + ev) + "\n"


def _label(w: dict, kw: dict[int, dict], upper: bool) -> str:
    return _clean((kw[w["i"]].get("text") if w["i"] in kw else None) or w["word"], upper)


def _line_w(text: str, font: str, size: float, files: dict[str, str]) -> float:
    m = font_metrics(files[font], text) if font in files else None
    return m[0] * size if m else len(text) * size * 0.6


def _ass_size(font: str, size: float, files: dict[str, str]) -> int:
    """Letter size in px -> the ASS size that produces it in this font."""
    m = font_metrics(files[font], "") if font in files else None
    return round(size * (m[1] if m else 1.17))


def build_srt(words: list[dict], cfg: dict, keywords: list[dict], hide: list[int]) -> str:
    """One cue per word (word mode) or per chunk; keywords in UPPERCASE so they are easy to
    find and restyle in CapCut / DaVinci."""
    up = bool(cfg.get("uppercase"))
    kw = {int(d["w"]): d for d in keywords}
    vis = _visible(words, set(int(h) for h in hide))
    ends = _ends(vis)

    cues: list[tuple[float, float, str]] = []
    if cfg["mode"] == "word":
        for w in vis:
            t = kw[w["i"]].get("text") if w["i"] in kw else None
            t = (t or _clean(w["word"], up))
            cues.append((w["start"], ends[w["i"]], t.upper() if w["i"] in kw else t))
    else:
        for c in _chunks(vis, cfg):
            cues.append((c[0]["start"], ends[c[-1]["i"]],
                         " ".join(_label(g, kw, up).upper() if g["i"] in kw else _label(g, kw, up) for g in c)))
    lines = []
    for n, (a, b, t) in enumerate(cues, 1):
        lines += [str(n), f"{_srt(a)} --> {_srt(b)}", t, ""]
    return "\n".join(lines)


def _srt(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    ms = int(round((s - int(s)) * 1000))
    if ms == 1000:
        s, ms = s + 1, 0
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{ms:03d}"
