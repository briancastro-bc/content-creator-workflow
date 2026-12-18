# Automation: edit.json and the render pipeline

The scripts turn the edit plan into a video. `edit.json` is the single source of truth: change it and render again. Paths in it are relative to the folder that contains `edit.json`.

## Contents

1. Pipeline
2. Time references
3. Schema and segments
4. Style: fonts and colors
5. Color and look
6. Effects
7. Overlays
8. Captions
9. Sound
10. From script marks to edit.json
11. What the automation cannot do
12. Troubleshooting

---

## 1. Pipeline

```bash
python scripts/kit.py refs/ raw/ --out work/kit.json --sheets      # what the project supplies + contact sheets
python scripts/transcribe.py raw/take1.mp4 --out work --language es --prompt "Tokio, NASA"
python scripts/auto_cut.py work/take1.words.json --src-file raw/take1.mp4 --preset general \
       --drop 15-22            # retake removed (SOURCE word indices from the transcript)
python scripts/render.py edit.json --timeline       # OUTPUT word indices → plan with them
# … edit edit.json: style, zooms, keywords, color, effects, overlays, sfx, music …
python scripts/render.py edit.json --preview        # 540×960; check rhythm and look with the user
python scripts/render.py edit.json                  # 1080×1920 + QA images + loudness
python scripts/render.py edit.json --captions-only  # only render/captions.ass + captions.srt
```

`auto_cut.py` rewrites `segments`, `sources` and `words` for that clip and keeps the rest of `edit.json`. Re-running it after you have placed effects by word index can shift the indices: finish the cut first, then plan effects.

Outputs go to `render/`: the video, `captions.ass`, `captions.srt`, `qa_sheet_NN.jpg`, `qa_tightest.jpg`, `qa_pair.jpg` (with stacked pairs), `filtergraph.txt` (for debugging).

## 2. Time references

Every `at`, `start` and `end` accepts:

- seconds on the **output** timeline (`3.2`);
- `"w12"`: start of output word 12; `"w12e"`: its end;
- with an offset: `"w12+0.2"`, `"w12e-0.05"`.

Prefer word references: they stay correct when the cut changes (as long as the word survives). `render.py --timeline` lists the output words with their indices.

## 3. Schema and segments

```json
{
  "preset": "general",
  "output": {"path": "render/final.mp4", "width": 1080, "height": 1920, "fps": 30, "lufs": -14},
  "style": {
    "fonts_dir": "refs/fonts",
    "fonts": {"caption": "<name from kit.py>", "keyword": "<name from kit.py>"},
    "colors": {"text": "#FFFFFF", "accent": "#RRGGBB", "highlight": "#RRGGBB", "outline": "#RRGGBB"}
  },
  "sources": {"A": "raw/take1.mp4", "B": "raw/take2.mp4"},
  "words":   {"A": "work/take1.words.json", "B": "work/take2.words.json"},
  "segments": [
    {"src": "A", "in": 0.42, "out": 2.31, "zoom": 1.0},
    {"src": "A", "in": 3.05, "out": 5.30, "zoom": 1.2, "focus_y": 0.4},
    {"src": "B", "in": 1.10, "out": 4.00, "zoom": 1.0, "zoom_to": 1.1, "ease": "in_out"},
    {"src": "B", "in": 6.00, "out": 7.00, "speed": 1.5, "fit": "blur", "mute": false}
  ],
  "color": {"B": {"exposure": 0.3, "temperature": -0.15}},
  "look":  {"contrast": 0.15, "vignette": 0.2, "grain": 0.1},
  "captions": {
    "enabled": true,
    "keywords": [{"w": 5, "treatment": "pop"}, {"w": 9, "treatment": "slam", "text": "3.000"}],
    "pairs": [[8, 9]],
    "hide": [14],
    "fixes": {"3": "Tokio"}
  },
  "effects":  [{"type": "zoom", "at": "w5", "end": "w5e+0.2", "scale": 1.12},
               {"type": "flash", "at": "w9", "decay": true},
               {"type": "whip", "at": 4.14, "dir": "left"}],
  "overlays": [{"file": "refs/icons/like.png", "start": "w11", "end": "w13e", "x": 0.74, "y": 0.36, "w": 0.24, "anim": "pop"},
               {"file": "broll/city.mp4", "start": "w15", "end": "w18e", "full": true, "in": 2.0}],
  "voice": "light",
  "sfx":   [{"file": "refs/sfx/pop.wav", "at": "w5"}, {"file": "refs/sfx/whoosh.wav", "at": 4.14, "offset": -0.4, "under_voice": 9}],
  "music": {"file": "refs/music/bed.mp3", "under_voice": 20, "in": 0}
}
```

**Segments** play back to back; together they are the main track (picture + voice).

| Field | Meaning |
| --- | --- |
| `src`, `in`, `out` | Source id and source seconds |
| `zoom` | Static zoom (1.0 = framed to 9:16, the minimum); change it between consecutive cuts |
| `zoom_to` | Animated zoom from `zoom` to this value (push-in / pull-out), without pixel stepping |
| `ease` | `in_out` (default), `in`, `out`, `linear` |
| `zoom_dur`, `zoom_delay` | Length and start of the move in seconds; then it holds. By default it lasts the whole segment |
| `focus_x`, `focus_y` | What stays in frame (0–1), also when cropping horizontal footage without zoom; default 0.5 / 0.42 keeps the eyes in the upper third |
| `fit` | `cover` (crop to 9:16, default), `blur` (blurred background, whole frame visible), `contain` (black bars) |
| `speed` | 0.5–2.0; changes duration and voice tempo (pitch preserved) |
| `mute` | Silence this segment's audio |
| `color` | Correction only for this segment (section 5) |

Frames are scaled once, from the native resolution, so 4K footage keeps its detail when zoomed. HDR clips (HLG or PQ, the default on many phones) are converted to SDR; if this ffmpeg cannot do it, the render warns.

## 4. Style: fonts and colors

The skill ships no fonts and no palette. `style` comes from the project's kit (`reference-kit.md`):

- **Fonts**: use the exact name printed by `kit.py` (`use=`). The render looks for it in `fonts_dir` and then among the installed fonts. If it is missing, the preview warns and the final render **stops** and lists the available names, because the caption engine would otherwise replace it silently.
- **No font declared**: system sans font with a warning. Good for a first preview, not for delivery.
- **No accent declared**: keywords stay in the text color and are told apart by size; in chunk mode the words not being spoken are dimmed.
- Static files only: variable fonts render at their default weight.

Any value inside `captions` (`font`, `key_font`, `color`, `accent`, `highlight`) wins over `style`.

## 5. Color and look

`color` corrects each source by its id (a segment's `color` replaces it key by key). `look` applies to the whole picture, including B-roll, and below icons, graphics and captions, which keep their exact colors. 0 or absent = unchanged; a misspelled key or a value out of range stops the render.

| Key | Range | Effect |
| --- | --- | --- |
| `exposure` | −3…3 stops | Brightness, with soft highlights |
| `contrast` | −1…1 | S-curve that does not clip |
| `blacks`, `whites` | −1…1 | Lifts or lowers shadows / highlights |
| `temperature` | −1 (cool)…1 (warm) | White balance without changing the brightness |
| `tint` | −1 (green)…1 (magenta) | Corrects LED and fluorescent light |
| `saturation` | −1 (black and white)…1 | All colors equally |
| `vibrance` | −1…1 | Mostly the dull colors |
| `lut`, `lut_strength` | `.cube` file, 0…1 | LUT mixed with the corrected image |
| `denoise`, `sharpen` | 0…1 | Cleans noise / recovers edge definition |
| `vignette`, `bloom`, `grain` | 0…1, only in `look` | Darker edges / glow on real highlights / film texture |

Which values to choose and in what order: `color-and-light.md`.

## 6. Effects

On the output timeline, over the main track; B-roll, overlays and captions go above. Duration: `end`, or `dur` in seconds, or `frames`.

| `type` | Look | Options |
| --- | --- | --- |
| `zoom` | Eased pulse without a cut | `scale` (1.15), `attack` (0.12 s), `release` (0.15 s), `focus_x`, `focus_y` |
| `shake` | Impact that fades out, without showing borders | `amount` px (16), 10 frames by default |
| `whip` | Whip pan over a cut; `at` = the cut | `dir` (`left`, `right`, `up`, `down`), `dur` (0.27) |
| `dip` | Dip to a color over a cut; `at` = the cut | `color` (black), `dur` (0.4) |
| `flash` | Full-frame color flash | `color` (white or hex), `opacity` (0.85), `decay: true` to fade it out (8 frames); without it, constant (3 frames) |
| `light` | Soft colored light from a point | `color`, `x`, `y` (they can be outside 0–1), `radius` (0.8 of the width), `intensity` (0.3), `fade` (0.25 s) |
| `spotlight` | Darkens around a point | `x`, `y` (0.5 / 0.4), `radius` (0.45), `intensity` (0.5), `fade` (0.25 s) |
| `rgb_split` | Chromatic aberration / glitch | `amount` px (14) |
| `invert` | Inverted colors | — |
| `bw` | Black and white | — |
| `blur` | Blur (behind a panel) | `amount` (12) |

`whip` and `dip` do not change the duration, so word times stay valid. For a "permanent" `light` use `at: 0` and `end` at the end of the video.

## 7. Overlays

Drawn above the main track in list order (later = on top), below the captions.

| Field | Meaning |
| --- | --- |
| `file` | PNG/JPG/WebP (image), MP4 (B-roll), MOV ProRes 4444 or WebM VP9 with alpha (Remotion pieces) |
| `start`, `end` / `dur` | When it is visible |
| `full` | Full frame (B-roll, full-screen motion graphic); ignores x/y/w |
| `x`, `y` | Center position as a fraction of the frame |
| `w` | Width as a fraction of the frame width (height keeps the aspect) |
| `anim` | `none`, `pop` (scale 0 → 115 → 100 %), `fade`, `drop` (falls from the top with overshoot and lifts at the end: drop-down panel) |
| `opacity` | 0–1 (1) |
| `blend` | `normal`, `screen`, `add`, `multiply`, `overlay`, `softlight`. For light leaks, dust and textures; requires `full: true` |
| `look` | Whether it goes under the global look. Default: yes for full-frame `.mp4` and `.jpg` (B-roll), no for the rest. Set `false` for screen recordings. Overlays under the look are drawn before the others |
| `in` | Start point inside a video overlay (seconds) |

Video overlays play without their own audio; put their sound in `sfx` if needed.

## 8. Captions

Behavior comes from the preset (`scripts/captions.py`, `CAPTION_PRESETS`); any key can be overridden inside `captions`:
`mode` (`word` | `chunk`), `size` (letter px at 1080×1920, the same for any font), `uppercase`, `key_scale`, `y`, `chunk_words`, `chunk_chars`, `treatment`, `soft_shadow`, plus the fonts and colors of section 4.

| Field | Meaning |
| --- | --- |
| `keywords` | `{"w": index, "treatment": pop|slam|rise|type|none, "color", "font", "scale", "text"}`; `text` replaces the displayed word (e.g. `"3.000"`). In chunk mode only `color` and `text` apply |
| `pairs` | `[[top_word, keyword]]`: the first word stays stacked above the keyword (word mode) |
| `hide` | Word indices not shown. The word before them stays on screen meanwhile |
| `fixes` | `{"index": "Correct spelling"}` for misheard words. Adding a period ends the phrase there (it is not shown). To join several words in a figure, fix the first and hide the rest: "cuarenta y cinco grados" → `"fixes": {"20": "45°"}`, `"hide": [21, 22, 23]` |

- In word mode, a word spoken while a keyword is still on screen (keywords hold ≥ 0.6 s) goes to the slot above it, so the keyword is never interrupted.
- In chunk mode a phrase ends at punctuation, at a pause, or where the cut removed a pause longer than 0.35 s.
- Texts that would leave the frame are shrunk to 84 % of the width.
- **`y` is fixed while the face grows with the zoom.** Check `qa_tightest.jpg`, the moment of greatest zoom with text on screen, and raise `y` (lower on screen, up to about 0.75) if the text touches the chin.
- `captions.srt` has the same grouping, with keywords in UPPERCASE so they are easy to find and restyle in CapCut / DaVinci.

## 9. Sound

- **Voice** = the segments' audio, with micro-fades on every cut (no clicks). `voice`: `off` (default), `light` or `strong` adds high-pass, noise reduction, de-esser, compression and presence. It does not remove room echo.
- **Levels are relative to the voice.** Files arrive at very different volumes, so the render measures the voice and each file and applies the gain that leaves it `under_voice` dB below: 20 by default for music (loudness), 6 for SFX (peak). It prints the gain it used. `gain_db` is the manual alternative: a fixed gain that ignores the level of the file.
- **Music**: looped to the video length, faded in/out. `duck: true` also lowers it while there is voice (sidechain); it adds to `under_voice`, so use it with a smaller value (about 12–14) when you want the music to rise in the gaps. With `gain_db`, ducking is on by default.
- **SFX**: `at` is when the visual event happens; `offset` (default −0.03 s) moves the sound so it is perceived in sync. For whooshes and risers use `offset: -peak_at` (from `kit.py`). Usual `under_voice`: 3–10.
- **Loudness**: the final mix is normalized to `output.lufs` (−14) with a true peak target of −1 dBTP. The preview skips this pass, so its loudness is not final.

## 10. From script marks to edit.json

| Mark or element in the script | In edit.json |
| --- | --- |
| `**keyword**` | `captions.keywords` `{"w", "treatment"}` + `sfx` on the same word |
| `de / **3.000**` | `captions.pairs: [[i, j]]` |
| `⟂` impact word | Cut at its end + `zoom`, `flash` or `shake` + `sfx`; max one every 4–5 s |
| `(…)` pause | Keep it: edit the segment limits after `auto_cut.py` |
| `[vfx: echo]` | Manual step in the editor, listed in the plan |
| Punch-in / push-in / punch-out / reveal | `zoom` / `zoom_to` of the segment |
| Whip zoom, whip pan | `whip` on the cut |
| Typewriter, big title | `treatment: "type"` / `"slam"` with `text`, or Remotion |
| Behind the silhouette, 3D spin, curved ring, glass | Remotion or manual step |
| Icon | `overlays` with `anim: "pop"`, `w` 0.17–0.3 |
| Drop-down panel | `overlays` with `anim: "drop"` |
| Mixed B-roll | `overlays` with `full: true` |
| SFX cue sheet | `sfx`, one entry per row, with the kit's files |

## 11. What the automation cannot do

Do these with Remotion (as an overlay) or by hand in CapCut / DaVinci, and list them in the plan as manual steps:

- Text **behind the subject** and any mask of a person (CapCut Remove background / DaVinci Magic Mask).
- Relighting that follows the subject: `light` and `spotlight` are fixed points on the frame.
- Tracked, 3D or curved text; glass panels with real background blur.
- Voice effects on single words, and room echo removal.
- Continuous speed ramps (approximate them with several segments of different `speed`).

## 12. Troubleshooting

- **Render failed**: read the last lines printed and `render/filtergraph.txt`; most errors are a missing file, a word index out of range, or `end` before `start`.
- **"Font not available"**: copy the name exactly from `kit.py`, and check `style.fonts_dir`.
- **Captions late or early**: the transcript timings; re-transcribe with a bigger model (`--model medium`) or fix by shifting words in the `.words.json`.
- **Black or frozen frames at the end of a segment**: `out` beyond the clip's duration.
- **Soft image**: too much zoom for the footage's resolution (`camera-and-effects.md`, section 2).
- **Slow render**: use `--preview` while iterating. The edit alone takes about the length of the video or less on a modern CPU; look, lights and blends can multiply it by 2–4.
