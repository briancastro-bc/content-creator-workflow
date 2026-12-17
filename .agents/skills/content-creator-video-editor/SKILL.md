---
name: content-creator-video-editor
description: "Trigger: edit video, editing, reel, TikTok, Shorts, captions, subtitles, keywords, jump cuts, zoom, transitions, SFX, sound effects, B-roll, motion graphics, CapCut, DaVinci, Remotion, render, 'make it look professional', 'make it more dynamic'. Plans and executes professional short-form video edits for any niche (random facts by default, education/tech, storytelling/vlog, product/UGC, entertainment/podcast): cuts, zooms, word-by-word captions with highlighted keywords, effects, transitions, icons, music and SFX. Renders the user's footage automatically with ffmpeg, builds motion graphics or fully animated videos with Remotion, and gives step-by-step CapCut / DaVinci recipes. Use it whenever the user has footage, a script or an idea to turn into a polished vertical video, or asks how to edit, subtitle, sound or finish one, even if they never say 'edit'."
license: MIT
metadata:
  author: "briancastro-bc"
  version: "1.0"
---

# Content Creator Video Editor

The editing base for vertical short-form video (Reels, TikTok, Shorts). It takes raw footage, a script or just an idea and delivers a video that looks professional and holds attention: tight cuts, purposeful zooms, word-by-word captions where the keywords explode, effects and transitions with their own sound, clean voice, music under it, and a finish that survives the platforms' compression.

It works in three ways, and usually combines them:

1. **Edit plan**: a timed, scene-by-scene plan the user can follow in CapCut or DaVinci Resolve.
2. **Automatic render**: the bundled scripts cut, caption, add effects, overlays, music and SFX to the user's footage with ffmpeg, and export the final video.
3. **Motion graphics**: Remotion builds animated pieces (counters, maps, cards, kinetic text, drop-down panels) as transparent overlays, or a fully animated video when there is no footage.

## Output language

These instructions are in English, but **every deliverable follows the user's language** (normally Spanish): the plan, on-screen text, captions, questions and explanations. Tool, effect and font names stay as they are (CapCut, punch-in, Bebas Neue, whoosh).

## Hard Rules

- **Pick a preset before designing anything**, and read its file. The default is `random-facts` (the creator's own style). Each preset sets the rhythm, caption system, fonts, palette, effects and sound of its niche; mixing presets randomly is what makes edits look amateur.
- **Captions are a design element, not an afterthought.** They are synced word by word to the voice, sit inside the safe zone, never cover the face, and highlight only 1–2 keywords per sentence. If everything is highlighted, nothing is.
- **Sound everything that moves.** Every cut with a zoom, transition, keyword, icon and motion graphic has its SFX, under the voice. A visual event without sound feels unfinished, unless it is a planned silence.
- **Never invent resources.** Footage, B-roll, logos, music and SFX come from the user, from licensed or royalty-free libraries, or from what the skill generates (captions, motion graphics). When it is unclear which image, logo, track or sound to use, ask. Brand logos are used as they are, never redrawn.
- **Music only from licensed sources**: the platform's library inside the app, or royalty-free tracks for rendered files. Never a commercial song in a rendered file.
- **Don't change the meaning of what was said.** Cutting silences, fillers and retakes is editing; cutting words so the speaker says something they did not mean is not. Correct transcription errors in names and numbers, and ask when unsure.
- **Show before you finish.** Render a preview (or show the plan) and get the user's OK on the rhythm and the look before the final render or the long Remotion work.
- **Check the result.** After every render, look at the QA contact sheet and the loudness, and fix what is wrong before delivering.

## Decision Gates

| Situation | Action |
| --- | --- |
| Raw footage + "edit it" | Full automatic flow (steps 1–7). |
| Footage + the user edits it themselves | Steps 1–4, deliver the plan + recipes for their tool (`references/editing-tools.md`), plus `captions.srt` and any motion graphics as files. |
| A script from `content-creator-script-writer` | Respect its marks (`**keyword**`, `⟂` impact word, `[vfx: …]`, `de / **3.000**` pairs, SFX cue sheet) and turn them into the edit. |
| Only an idea, no script | Write a short script with the preset's structure first; if the topic is a random fact and `content-creator-script-writer` is available, hand off to it. |
| No footage and the video can be fully animated (explainer, list, quote, data) | Remotion video (`references/remotion.md`). |
| A reference video to imitate | If `content-creator-video-viewer` is available, use its replication recipe; otherwise ask for screenshots and describe the style before editing. |
| Effect that ffmpeg cannot do well (text behind the subject, tracked text, 3D, liquid glass) | Remotion piece, or a manual step in CapCut / DaVinci, flagged clearly in the plan. |
| No Python / ffmpeg and installing is not possible | Plan + recipes only; say what could not be automated. |

## Workflow

### 0. Set up (once per machine)

Run `python <skill>/scripts/check_deps.py`. ffmpeg is required for rendering; faster-whisper for captions and auto-cut; Node.js for Remotion. **Ask before installing anything.** The clean route is an isolated environment that includes a static ffmpeg with caption support:

```bash
uv venv .venv-video && uv pip install --python .venv-video -r <skill>/scripts/requirements.txt
```

### 1. Brief

Get, or deduce from the conversation: footage (paths, which take is which), script or idea, **niche → preset**, platform(s), target length, the creator's tool (CapCut / DaVinci / "render it for me"), resources they have (B-roll, logos, music, SFX folder), and any reference. Ask only what changes the result; use the defaults otherwise: 9:16 1080×1920 30 fps, `random-facts`, 30–45 s, CapCut, render with the scripts.

### 2. Read the style

Read `references/editing-principles.md` (the professional baseline for any niche) and the preset file in `references/presets/`. The preset wins where they differ.

### 3. Ingest the footage

```bash
python <skill>/scripts/transcribe.py raw/*.mp4 --out work --language es --prompt "names, brands, jargon"
python <skill>/scripts/auto_cut.py work/take1.words.json --src-file raw/take1.mp4 --preset random-facts
```

Read the transcript with word indices. Find retakes (a sentence said twice: keep the better, usually the last one), fillers ("eh", "o sea"), false starts and mistakes, and remove them with `--drop` (source word indices). Fix misheard names and numbers in `captions.fixes`. Several clips → one `auto_cut.py` run per clip, each with its own `--src-id`, then order the segments.

### 4. Plan the edit

Fill `edit.json` (schema and examples in `references/automation.md`) following the preset, scene by scene, and list it in the plan document (`references/edit-plan-template.md`):

- **Structure and pacing**: the hook in the first 1–2 s, a change every 1–3 s (cut, zoom, B-roll, text, graphic), payoff and close.
- **Zooms** per segment (`zoom`, `zoom_to`) and zoom pulses on keywords (`effects` type `zoom`).
- **Captions**: keywords (`captions.keywords` with treatment), stacked pairs, hidden words, fixes.
- **Effects and transitions** on impact words (`flash`, `shake`, `invert`, `rgb_split`…).
- **Overlays**: B-roll (`full`), icons (`pop`), panels (`drop`), Remotion pieces.
- **Sound**: SFX per event, music with ducking, planned silences.

Use `render.py edit.json --timeline` to see output times and word indices; plan with word references (`"w12"`), not seconds, so timings follow the words when the cut changes.

### 5. Motion graphics (when the plan has them)

Build them with Remotion following `references/remotion.md` (use the Remotion skills if available), render with transparency, and add them as overlays.

### 6. Preview, then render

```bash
python <skill>/scripts/render.py edit.json --preview   # half resolution, fast
python <skill>/scripts/render.py edit.json             # final 1080×1920 + QA
```

Show the preview to the user and adjust. After the final render, **look at `render/qa_sheet_NN.jpg`**: captions readable and inside the safe zone, keywords visibly bigger, zooms and overlays where planned, nothing covering the face. Check the reported loudness (≈ −14 LUFS, true peak ≤ −1 dBFS).

### 7. Deliver

The final video path, the plan document (editable doc if the session offers one, otherwise Markdown), `render/captions.srt` for manual editing, the motion graphics files, and a short list of anything left to do by hand (e.g. text behind the subject in CapCut). End in chat with 1–2 lines.

## Scripts

- `scripts/check_deps.py`: available capabilities and install hints.
- `scripts/transcribe.py`: word-level transcript per clip (`*.words.json`) with indices to spot retakes.
- `scripts/auto_cut.py`: jump-cut rough cut (silences, pauses, dropped words) → `edit.json` segments.
- `scripts/render.py`: `--timeline`, `--captions-only` (ASS + SRT), `--preview`, final render + QA.
- `scripts/captions.py`: caption styles per preset (word / chunk modes, keyword treatments); imported by `render.py`.

## References

- `references/editing-principles.md`: the professional baseline: canvas and safe zones, hook editing, pacing, cuts, zooms, captions and keywords, transitions, B-roll and icons, color, sound, export, QA checklist. Read it always.
- `references/presets/`: one file per niche. `random-facts.md` (default, the creator's full style guide), `educational-tech.md`, `storytelling-lifestyle.md`, `product-ugc.md`, `entertainment.md` (humor, podcast clips, gaming, fitness, food). Read the one in use.
- `references/automation.md`: the `edit.json` schema, time references, effects, overlays, sound, and what the automation cannot do.
- `references/remotion.md`: motion graphics and fully animated videos with Remotion; transparent export and compositing.
- `references/editing-tools.md`: how to do each element by hand in CapCut and DaVinci Resolve.
- `references/edit-plan-template.md`: structure of the delivered plan.

## Assets

- `assets/fonts/`: Poppins, Copse, Bebas Neue, Inter, Montserrat (SIL Open Font License). The render uses them automatically; install them on the editing computer for manual editing.
- `assets/images/video-edition-1.jpg` … `-4.jpg`: contact sheets (one frame per second) of the 4 reference videos behind the `random-facts` style.
