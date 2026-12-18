# The reference kit: taking in what the workflow supplies

This skill brings the craft, not the style. Fonts, colors, SFX, music, LUTs, logos and visual references belong to the project: they arrive through the content workflow (a folder, a brief, a script package, links or images in the chat). Two videos edited with this skill should look like their own brands, not like each other.

## 1. Find it and inventory it

Look for the kit in this order: paths named in the request or the brief → a folder next to the footage (`refs/`, `references/`, `assets/`, `brand/`, `kit/`…) → the script package → images and links in the conversation. Then:

```bash
python <skill>/scripts/kit.py refs/ raw/ --out work/kit.json --sheets
```

| It tells you | What to do with it |
| --- | --- |
| Exact name of each font (`use=`) | Copy it literally into `style.fonts`. A wrong name stops the final render |
| `variable=True` | Only the default weight renders: ask for the static file of the weight you need |
| `peak_at` / `silence_before` of each sound | Offset SFX so the hit lands on the frame (`sound-design.md`) |
| Image size and `alpha` | Small or opaque logos: ask for a better file before enlarging or cutting it out |
| `luma_avg`, `luma_low`, `luma_high` per clip | Which shots need exposure matching (`color-and-light.md`) |
| `hdr=True` | The render converts it; check skin and highlights in the preview |
| A contact sheet per video | **Look at it**: references and raw footage |
| Documents | Read them: briefs and brand guides usually hold the answers you were about to ask for |

## 2. Turn visual references into decisions

"Make it like this" is not an instruction you can edit with; a list of measurable decisions is. Look at the images and contact sheets and write down, for each aspect, what you saw and the value you will use:

| Aspect | What to observe | Where it ends up |
| --- | --- | --- |
| Rhythm | Average shot length, where it speeds up, held shots | Segments, change interval |
| Framing | Shot size, eye line, headroom, where the text has room | `zoom`, `focus_x/y`, `captions.y` |
| Camera | Punch-ins or slow pushes, handheld or locked, how moves start and stop | `zoom_to`, `ease`, `zoom` effects |
| Light | Direction, soft or hard, colored practicals, background separation | `light`, `spotlight`, `look.vignette`, shooting notes |
| Color | Black level, warmth, saturation, dominant hue, skin | `color`, `look`, LUT |
| Type | Weight, width, case, size ratio between normal text and keyword, position | `style.fonts`, `captions.*` |
| Motion | How text and graphics enter and leave, bounce or smooth | `treatment`, `anim`, Remotion |
| Texture | Grain, glow, light leaks, paper, glass | `look.grain`, `look.bloom`, `overlays.blend` |
| Sound | Dense or sparse SFX, music role, silences | `sfx`, `music` |

Put the table in the plan so the user can correct a reading before the render. When `content-creator-video-viewer` is available and the reference is a video, use its breakdown: it measures cuts and sound, which a contact sheet cannot show.

**Take the mechanics, not the content.** A reference teaches pace, light and type; its footage, text, logo, characters and music belong to someone else.

## 3. Fill `style` in `edit.json`

```json
"style": {
  "fonts_dir": "refs/fonts",
  "fonts":  {"caption": "<heavy, legible face>", "keyword": "<display face>"},
  "colors": {"text": "#FFFFFF", "accent": "#……", "highlight": "#……", "outline": "#……"}
}
```

Assign fonts by **role**, judging them by how they read at phone size:

- **Caption**: heavy weight, open shapes, readable in under half a second. Thin, script or very condensed faces fail here even if the brand loves them; use those for titles.
- **Keyword**: must contrast with the caption face (width, weight or genre). Condensed display faces allow big sizes in a narrow frame. One font in the kit? Use it for both and let size and color carry the emphasis.
- **Graphics** (labels, small print, code): a neutral face, set in the Remotion pieces.
- At most three families per video.

Assign colors by role too: **accent** (keywords, key graphics), **highlight** (the word being spoken), optional **positive** and **negative** for right/wrong graphics, **panel** (dark or light surface). If the brand gives five colors, pick one accent for the video; the rest are for graphics. Check the accent against what is really behind the text: contrast of at least 4.5:1, or rely on the outline.

## 4. Who wins when things disagree

1. What the user asks for explicitly in this conversation.
2. The workflow kit: brief, brand guide, script marks, reference files.
3. The preset of the format (`presets/`).
4. The baseline (`editing-principles.md` and its companions).

Legibility, safe zones, rights and not altering what was said are not style, so a reference does not override them: adapt it and say how. Two references that contradict each other (a calm one and a frantic one): assign each to an aspect ("color from A, rhythm from B") and confirm it in the plan. If the brief asks for something the footage cannot give, say so early.

## 5. When something is missing

A gap changes what you do; it never allows you to invent a brand.

| Missing | What to do |
| --- | --- |
| Caption font | Ask. Meanwhile a preview works with a system sans font, with a warning |
| Accent color | Propose 2–3 taken from the footage, logo or references, or keep white keywords: size carries the emphasis |
| SFX | List the cues with the kind of sound needed, ask for a library folder, and leave the cue sheet ready. Never claim a video is sound-designed with empty cues |
| Music | Ask for the track, or leave the bed free for the platform's sound and say so |
| Visual references | Describe the look you propose in two lines and get an OK on the preview |
| Logo, product shot, screenshot | Ask for the official file; never redraw it |

Ask for everything missing in **one** message, with your proposal for each item, so the user can answer "go ahead".

## 6. Rights

Ask or check where each font, track, sound, stock clip and image comes from and note it in the plan's resources table. A file in the folder is not proof of a licence: commercial songs, clips from other creators and fonts without a commercial licence are the usual problems. Don't render a commercial song into a file.
