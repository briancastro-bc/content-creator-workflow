# Automation: edit.json and the render pipeline

The scripts turn the edit plan into a video. `edit.json` is the single source of truth: change it and render again. Paths in it are relative to the folder that contains `edit.json`.

## Contents

1. Pipeline
2. Time references
3. Schema
4. Effects
5. Overlays
6. Captions
7. Sound
8. Fonts in the render
9. What the automation cannot do
10. Troubleshooting

---

## 1. Pipeline

```bash
python scripts/transcribe.py raw/take1.mp4 --out work --language es --prompt "Tokio, NASA"
python scripts/auto_cut.py work/take1.words.json --src-file raw/take1.mp4 --preset random-facts \
       --drop 15-22            # retake removed (SOURCE word indices from the transcript)
python scripts/render.py edit.json --timeline       # OUTPUT word indices → plan with them
# … edit edit.json: zooms, keywords, effects, overlays, sfx, music …
python scripts/render.py edit.json --preview        # 540×960, fast; check rhythm with the user
python scripts/render.py edit.json                  # 1080×1920 + QA sheet + loudness
python scripts/render.py edit.json --captions-only  # only render/captions.ass + captions.srt
```

`auto_cut.py` rewrites `segments`, `sources` and `words` for that clip and keeps the rest of `edit.json`. Re-running it after you have placed effects by word index can shift the indices: finish the cut first, then plan effects.

Outputs go to `render/`: the video, `captions.ass`, `captions.srt`, `qa_sheet_NN.jpg`, `filtergraph.txt` (for debugging).

## 2. Time references

Every `at`, `start` and `end` accepts:

- seconds on the **output** timeline (`3.2`);
- `"w12"`: start of output word 12; `"w12e"`: its end;
- with an offset: `"w12+0.2"`, `"w12e-0.05"`.

Prefer word references: they stay correct when the cut changes (as long as the word survives). `render.py --timeline` lists the output words with their indices.

## 3. Schema

```json
{
  "preset": "random-facts",
  "output": {"path": "render/final.mp4", "width": 1080, "height": 1920, "fps": 30, "lufs": -14},
  "fonts_dir": "my-fonts",
  "sources": {"A": "raw/take1.mp4", "B": "raw/take2.mp4"},
  "words":   {"A": "work/take1.words.json", "B": "work/take2.words.json"},
  "segments": [
    {"src": "A", "in": 0.42, "out": 2.31, "zoom": 1.0},
    {"src": "A", "in": 3.05, "out": 5.30, "zoom": 1.2, "focus_y": 0.4},
    {"src": "B", "in": 1.10, "out": 4.00, "zoom": 1.0, "zoom_to": 1.12},
    {"src": "B", "in": 6.00, "out": 7.00, "speed": 1.5, "fit": "blur", "mute": false}
  ],
  "captions": {
    "enabled": true,
    "keywords": [{"w": 5, "treatment": "pop"}, {"w": 9, "treatment": "slam", "color": "#FF7A6B", "text": "3.000"}],
    "pairs": [[8, 9]],
    "hide": [14],
    "fixes": {"3": "Tokio"},
    "y": 0.58
  },
  "effects":  [{"type": "flash", "at": "w9", "frames": 2}, {"type": "zoom", "at": "w5", "end": "w5e", "scale": 1.15}],
  "overlays": [{"file": "assets/icons/like.png", "start": "w11", "end": "w13e", "x": 0.74, "y": 0.36, "w": 0.24, "anim": "pop"},
               {"file": "broll/tokyo.mp4", "start": "w15", "end": "w18e", "full": true, "in": 2.0}],
  "sfx":      [{"file": "sfx/pop.wav", "at": "w5", "gain_db": -10}, {"file": "sfx/boom.wav", "at": "w9", "gain_db": -6}],
  "music":    {"file": "music/bed.mp3", "gain_db": -20, "duck": true, "in": 0}
}
```

**Segments** play back to back; together they are the main track (picture + voice).

| Field | Meaning |
| --- | --- |
| `src`, `in`, `out` | Source id and source seconds |
| `zoom` | Static zoom (1.0 = framed to 9:16); change it between consecutive cuts |
| `zoom_to` | Animated zoom from `zoom` to this value over the segment (push-in / pull-out) |
| `focus_x`, `focus_y` | Zoom anchor (0–1); default 0.5 / 0.42 keeps eyes in the upper third |
| `fit` | `cover` (crop to 9:16, default), `blur` (blurred background, whole frame visible), `contain` (black bars) |
| `speed` | 0.5–2.0; changes duration and voice tempo (pitch preserved) |
| `mute` | Silence this segment's audio |

## 4. Effects

On the output timeline, over everything except overlays and captions. Duration: `end`, or `dur` in seconds, or `frames` (default 3).

| `type` | Look | Options |
| --- | --- | --- |
| `flash` | Full-frame color flash | `color` (white), `opacity` (0.85) |
| `invert` | Inverted colors | — |
| `shake` | Camera shake | `amount` px (16) |
| `zoom` | Zoom pulse without a cut | `scale` (1.15), `focus_y` |
| `rgb_split` | Chromatic aberration / glitch | `amount` px (14) |
| `bw` | Black & white | — |
| `blur` | Blur (behind a panel, a censor) | `amount` (12) |

## 5. Overlays

Drawn above the main track in list order (later = on top), below the captions.

| Field | Meaning |
| --- | --- |
| `file` | PNG/JPG/WebP (image), MP4 (B-roll), MOV ProRes 4444 or WebM VP9 with alpha (Remotion pieces) |
| `start`, `end` / `dur` | When it is visible |
| `full` | Full frame (B-roll, full-screen motion graphic); ignores x/y/w |
| `x`, `y` | Center position as a fraction of the frame |
| `w` | Width as a fraction of the frame width (height keeps the aspect) |
| `anim` | `none`, `pop` (scale 0 → 115 → 100 %), `fade`, `drop` (falls from the top with overshoot and lifts at the end: drop-down panel) |
| `in` | Start point inside a video overlay (seconds) |

Video overlays play without their own audio; put their sound in `sfx` if needed.

## 6. Captions

The caption style comes from the preset (`scripts/captions.py`, `CAPTION_PRESETS`); any key can be overridden inside `captions`:
`mode` (`word` | `chunk`), `font`, `size` (px at 1080×1920), `color`, `uppercase`, `key_font`, `key_scale`, `accent`, `highlight`, `y`, `chunk_words`, `chunk_chars`, `treatment`, `soft_shadow`.

| Field | Meaning |
| --- | --- |
| `keywords` | `{"w": index, "treatment": pop|slam|rise|type|none, "color", "font", "scale", "text"}`; `text` replaces the displayed word (e.g. `"3.000"`) |
| `pairs` | `[[top_word, keyword]]`: the first word stays stacked above the keyword (word mode) |
| `hide` | Word indices not shown (fillers that stayed in the audio) |
| `fixes` | `{"index": "Correct spelling"}` for misheard words |

In word mode, a word spoken while a keyword is still on screen (keywords hold ≥ 0.6 s) goes to the slot above it, so the keyword is never interrupted. `captions.srt` uses one cue per word (or chunk) with keywords in UPPERCASE so they are easy to find and restyle in CapCut / DaVinci.

## 7. Sound

- **Voice** = the segments' audio, with micro-fades on every cut (no clicks).
- **Music**: looped to the video length, `gain_db` (−20 default), faded in/out, ducked under the voice with a sidechain compressor when `duck` is true.
- **SFX**: `at` is when the visual event happens; the render places the sound 30 ms earlier (`offset`, default −0.03) so it is perceived in sync. `gain_db` −12 to −4 (default −8).
- **Loudness**: the final mix is normalized to `output.lufs` (−14) with true peak −1 dBTP. Preview skips this pass, so preview loudness is not final.
- The render does not clean the voice (noise reduction, EQ, compression). For bad recordings, clean the audio first (CapCut "Enhance voice", DaVinci Voice Isolation, Adobe Podcast) and use the cleaned file as the source, or tell the user.

## 8. Fonts in the render

`render.py` copies the skill's fonts (and `fonts_dir`, if set) into `render/.fonts` for libass. Use family names: `Poppins ExtraBold`, `Poppins Black`, `Bebas Neue`, `Copse`, `Montserrat Bold`, `Montserrat ExtraBold`, `Montserrat Black`, `Inter 18pt Medium`, `Inter 24pt SemiBold`. Italic: use the family plus `{\i1}` (e.g. Poppins Black Italic). A wrong name silently falls back to a default font: check the QA sheet.

## 9. What the automation cannot do

Do these with Remotion (as an overlay) or by hand in CapCut / DaVinci, and list them in the plan as manual steps:

- Text **behind the subject** (needs person segmentation: CapCut Remove background / DaVinci Magic Mask).
- Tracked or 3D text, curved text, liquid-glass panels with real background blur → Remotion or editor.
- Voice effects on single words (echo, deep voice) → cut that piece of audio and process it in the editor, or pre-render it and use it as `sfx` while muting that bit (advanced).
- Color grading beyond simple effects; voice cleanup.
- Speed ramps inside a segment (use several segments with different `speed`).

## 10. Troubleshooting

- **Render failed**: read the last lines printed and `render/filtergraph.txt`; most errors are a missing file, a word index out of range, or `end` before `start`.
- **Captions in a default font**: wrong family name (section 8).
- **Captions late or early**: the transcript timings; re-transcribe with a bigger model (`--model medium`) or fix by shifting words in the `.words.json`.
- **Black or frozen frames at the end of a segment**: `out` beyond the clip's duration.
- **Slow render**: use `--preview` while iterating; 1080×1920 renders at about real time to 3× on a modern CPU.
