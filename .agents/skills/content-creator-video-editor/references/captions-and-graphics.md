# Captions, keywords, icons and motion graphics

Type and graphics by **role**. Fonts and colors come from the project's kit (`reference-kit.md`); each preset sets mode and scale.

## 1. Normal captions

| Property | Value |
| --- | --- |
| Rhythm | One word at a time (`word`) or 2–4 words with the spoken one highlighted (`chunk`), synced to the voice |
| Size | 60–72 px in chunks, 70–84 px word by word (real letter size, the same with any font) |
| Legibility | Heavy weight, white or near-white, soft dark shadow (40–60 %) or outline. A box or glass backing only over very busy backgrounds |
| Position | 64–72 % of the height (chest), never on the face or in the bottom 400 px |
| Entry / exit | 2–4 frames. Captions are read, not admired |

Phrases must not cross sentences: the render starts a new caption at punctuation, at pauses, and where a cut removed a pause. If the transcript has no punctuation and a phrase still reads badly, fix the word in `captions.fixes` by adding the period (it is not shown).

## 2. Keywords

The keyword is what the viewer must remember: the number, the surprising noun, the punchline, the brand.

| Property | Value |
| --- | --- |
| Frequency | 1–2 per sentence, one on screen at a time. If everything stands out, nothing does |
| Size | 1.3–1.5× in chunks, 1.9–2.5× word by word. Recognizable at a glance |
| Contrast | Accent color **and** size or font change, so it survives in grayscale and for color-blind viewers |
| Length | Up to ~12 characters. Longer ones are shrunk to fit the frame: choose a shorter word instead |
| Legibility | Dark outline (4–6 px) on bright backgrounds; contrast of at least 4.5:1 with what is behind |
| Hold | At least 0.6 s, even if the voice moves on |

**Stacked pair**: when two words share the screen and one is the keyword, the weaker one goes on top in normal style and the keyword below: `de / **3.000**` → `captions.pairs`. The top word sits higher than the other captions, so check it against the chin in `render/qa_pair.jpg`.

**Treatments** (alternate 2–3 per video; save the most striking for the hook and the close):

| Treatment | Good for | How |
| --- | --- | --- |
| Pop (0 → 115 → 100 %) | The everyday keyword | `pop` |
| Slam (big → place) | Numbers, punchlines | `slam` |
| Rise | Calm, emotional lines | `rise` |
| Typewriter | Definitions, dates, "official" facts, code | `type` + typing SFX |
| Font mix in a sentence | Elegance, contrast | `chunk` with a different `key_font` |
| Behind the subject | Hook, close | Manual or Remotion with a cut-out |
| 3D spin, curved ring | Energy, wordplay | Remotion |
| Full-screen card | Dramatic pause before the twist | Remotion, or an image with `full: true` |

## 3. Icons

When the voice names something that can be shown (an app, brand, action, object, animal, country, emotion), an icon fixes it in memory.

- One icon family per video (all 3D, all flat or all line), in the kit's style. Brand logos: official file, unaltered.
- 180–320 px (`w` 0.17–0.3), at hand or shoulder height, never over the face or under the platform's buttons.
- They pop in on the exact word, with their sound, and leave when the idea ends. 1–2 at a time; a row of 3–5 small ones only for lists.

## 4. Motion graphics: choose by what is being said

One strong piece per scene. If the voice alone is clear, it needs no graphic.

| It says | Piece | How it looks |
| --- | --- | --- |
| A number, a record | Counter, metric plate | Counts up in 0.6–1 s and lands with the voice |
| A comparison | Before / after, two columns, scales | Side by side with short labels |
| A list or steps | Checklist, numbered badges, card cascade | Items enter one by one with the voice |
| A date, a process | Timeline | Dots light up, big year |
| A place | Map with a pin | The map moves in, the pin drops, the label appears |
| A quote, study, headline | Highlighted document | The document with the sentence being underlined |
| A screen, an app | Device or panel with the capture | Zoom to the area and a marker |
| The inside of something | Cutaway, X-ray, layers | Layers that separate |
| An abstract concept | Double exposure, metaphor object | Semi-transparent B-roll or a 3D object |
| A category, scale | Objects at several depths | Blurred near and far, sharp in the middle |

**Motion rules**: enter in 6–10 frames with a slight overshoot or a smooth brake (one personality per video), leave in 4–8. Offset the elements 2–4 frames from each other. Read time: 0.3 s + 0.25 s per word. Leave 60 px or more of margin and align to a simple grid.

### Drop-down panel

For a piece that needs the whole frame without leaving the speaker's shot:

1. **Drop**: a panel slides down in 6–10 frames with a slight bounce and covers the top 60–75 %, or everything.
2. **Play**: the graphic works while the voice continues.
3. **Lift**: it goes up in 6–8 frames and reveals the speaker, ideally on a punch-out.

`overlays` with `anim: "drop"`; 1–2 per video. Small pieces don't need a panel.

### Glass panels

If the kit's style uses glass: on objects and panels, not behind captions. Radius 28–48 px, background blur 25–40 px, white fill at 10–20 %, border 1.5–2 px of white at 40 % (brighter on top), a diagonal reflection at 15 % and a slow turn. It needs the footage inside the composition (`remotion.md`, section 7).

## 5. Checks

- Read every caption aloud from the QA sheet: spelling, accents, names, numbers.
- `render/qa_tightest.jpg`: text does not touch the chin or the mouth.
- Squint: does the keyword stand out first? If not, it needs more size or contrast.
- No text, icon and graphic competing at the same instant: one protagonist at a time.
