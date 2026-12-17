"""Caption builder: output-timeline words -> styled ASS (burned in by ffmpeg/libass) or SRT
(for importing into CapCut / DaVinci).

Two modes:
  word   one word at a time; keywords bigger, in the accent color and their own font, with a
         treatment (pop, slam, rise, type); a word spoken while a keyword is still on screen,
         or a declared pair [i, j], sits stacked ABOVE the keyword.
  chunk  2-4 words at a time with the spoken word highlighted (karaoke style).

Every caption style value can be overridden from edit.json "captions".
"""

from __future__ import annotations

import re

from common import hex_to_ass

# Sizes are in px for a 1080x1920 canvas; they scale with the output height.
CAPTION_PRESETS: dict[str, dict] = {
    "random-facts": {
        "mode": "word", "font": "Poppins ExtraBold", "size": 70, "color": "#FFFFFF", "uppercase": False,
        "key_font": "Bebas Neue", "key_scale": 2.3, "accent": "#FFB938", "y": 0.58,
        "treatment": "pop", "soft_shadow": True,
    },
    "educational-tech": {
        "mode": "chunk", "font": "Montserrat ExtraBold", "size": 66, "color": "#FFFFFF", "uppercase": False,
        "key_font": "Montserrat Black", "key_scale": 1.35, "accent": "#6CB8FF", "highlight": "#6CB8FF",
        "y": 0.62, "chunk_words": 3, "chunk_chars": 18, "treatment": "pop", "soft_shadow": True,
    },
    "storytelling-lifestyle": {
        "mode": "chunk", "font": "Montserrat Bold", "size": 60, "color": "#FFFFFF", "uppercase": False,
        "key_font": "Copse", "key_scale": 1.3, "accent": "#FFD36B", "highlight": "#FFD36B",
        "y": 0.66, "chunk_words": 4, "chunk_chars": 24, "treatment": "rise", "soft_shadow": True,
    },
    "product-ugc": {
        "mode": "chunk", "font": "Poppins Black", "size": 68, "color": "#FFFFFF", "uppercase": True,
        "key_font": "Poppins Black", "key_scale": 1.5, "accent": "#5EE0A8", "highlight": "#5EE0A8",
        "y": 0.60, "chunk_words": 2, "chunk_chars": 14, "treatment": "pop", "soft_shadow": False,
    },
    "entertainment": {
        "mode": "word", "font": "Poppins Black", "size": 84, "color": "#FFFFFF", "uppercase": True,
        "key_font": "Poppins Black", "key_scale": 1.9, "accent": "#FFE14D", "y": 0.56,
        "treatment": "slam", "soft_shadow": False,
    },
    "podcast": {
        "mode": "chunk", "font": "Montserrat ExtraBold", "size": 62, "color": "#FFFFFF", "uppercase": True,
        "key_font": "Montserrat Black", "key_scale": 1.3, "accent": "#5EE0A8", "highlight": "#5EE0A8",
        "y": 0.70, "chunk_words": 3, "chunk_chars": 20, "treatment": "pop", "soft_shadow": False,
    },
}
PRESET_ALIASES = {"humor": "entertainment", "comedy": "entertainment", "ugc": "product-ugc",
                  "storytelling": "storytelling-lifestyle", "vlog": "storytelling-lifestyle",
                  "educational": "educational-tech", "tech": "educational-tech", "datos": "random-facts"}


def caption_style(preset: str, overrides: dict | None) -> dict:
    name = PRESET_ALIASES.get(preset, preset)
    style = dict(CAPTION_PRESETS.get(name, CAPTION_PRESETS["random-facts"]))
    for k, v in (overrides or {}).items():
        if k not in ("keywords", "pairs", "hide", "fixes", "enabled"):
            style[k] = v
    return style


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
    return [w for w in words if w["i"] not in hide and w["word"].strip()]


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


def build_ass(words: list[dict], cfg: dict, keywords: list[dict], pairs: list[list[int]],
              hide: list[int], width: int, height: int) -> str:
    k = height / 1920
    size = round(cfg["size"] * k)
    key_size = round(size * cfg["key_scale"])
    x, y = width // 2, round(height * cfg["y"])
    y_top = round(y - key_size * 0.72 - size * 0.3)
    shadow = r"\blur6" if cfg.get("soft_shadow") else r"\blur1"
    out_col = "&H70000000" if cfg.get("soft_shadow") else "&H00000000"
    outline = max(2, round((4 if cfg.get("soft_shadow") else 6) * k))
    spacing = round(-0.02 * size, 1)
    head = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Normal,{cfg['font']},{size},{hex_to_ass(cfg['color'])},&H000000FF,{out_col},&H80000000,"
        f"0,0,0,0,100,100,{spacing},0,1,{outline},0,5,60,60,0,1",
        f"Style: Key,{cfg['key_font']},{key_size},{hex_to_ass(cfg['accent'])},&H000000FF,&H330F1114,"
        f"&H80000000,0,0,0,0,100,100,0,0,1,{max(3, round(5 * k))},0,5,40,40,0,1",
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
                if d.get("scale"):
                    over += rf"\fs{round(size * float(d['scale']))}"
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
        chunks: list[list[dict]] = []
        for w in vis:
            cur = chunks[-1] if chunks else None
            if (cur is None or len(cur) >= cfg.get("chunk_words", 3)
                    or len(" ".join(x_["word"] for x_ in cur)) + len(w["word"]) > cfg.get("chunk_chars", 20)
                    or w["start"] - cur[-1]["end"] > 0.35 or re.search(r"[.!?;:,]$", cur[-1]["word"])):
                chunks.append([w])
            else:
                cur.append(w)
        hl = hex_to_ass(cfg.get("highlight", cfg["accent"]))
        acc = hex_to_ass(cfg["accent"])
        for c in chunks:
            for n, w in enumerate(c):
                a = w["start"] if n else c[0]["start"]
                b = c[n + 1]["start"] if n + 1 < len(c) else ends[c[-1]["i"]]
                parts = []
                for v in c:
                    t = _esc(_clean(kw[v["i"]].get("text") or v["word"], up) if v["i"] in kw else _clean(v["word"], up))
                    if v["i"] in kw:
                        parts.append(rf"{{\c{acc}\fn{cfg['key_font']}\fscx{int(cfg['key_scale'] * 100)}"
                                     rf"\fscy{int(cfg['key_scale'] * 100)}}}{t}{{\r}}")
                    elif v is w:
                        parts.append(rf"{{\c{hl}}}{t}{{\r}}")
                    else:
                        parts.append(t)
                anim = r"\fscx85\fscy85\t(0,70,\fscx100\fscy100)" if n == 0 else ""
                if n == 0 and cfg.get("treatment") == "rise":
                    head_tag = rf"{{\move({x},{y + 40},{x},{y},0,120)\fad(80,0){shadow}}}"
                else:
                    head_tag = rf"{{\pos({x},{y}){shadow}{anim}}}"
                add(a, b, "Normal", head_tag + " ".join(parts).replace(r"{\r}", "{\\r" + shadow + "}"))
    return "\n".join(head + ev) + "\n"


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
        group: list[dict] = []
        for w in vis + [None]:  # type: ignore[list-item]
            if w is None or (group and (len(group) >= cfg.get("chunk_words", 3)
                                        or w["start"] - group[-1]["end"] > 0.35)):
                if group:
                    cues.append((group[0]["start"], ends[group[-1]["i"]],
                                 " ".join(_clean(g["word"], up).upper() if g["i"] in kw else _clean(g["word"], up)
                                          for g in group)))
                group = []
            if w is not None:
                group.append(w)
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
