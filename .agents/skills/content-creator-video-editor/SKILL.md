---
name: content-creator-video-editor
description: "Trigger: edit video, editing, reel, TikTok, Shorts, captions, subtitles, keywords, jump cuts, zoom, transitions, SFX, sound effects, B-roll, motion graphics, VFX, visual effects, color grading, color correction, lighting, LUT, CapCut, DaVinci, Remotion, render, 'make it look professional', 'make it more dynamic', 'use these references'. Plans and executes professional short-form video edits for any niche, in the style of the references the project supplies (fonts, colors, SFX, music, visual references): cuts, motivated zooms, transitions, effects, color and light, word-by-word captions with highlighted keywords, icons, music and SFX. Renders the user's footage automatically with ffmpeg, builds motion graphics or fully animated videos with Remotion, and gives step-by-step CapCut / DaVinci recipes. Use it whenever the user has footage, a script, references or an idea to turn into a polished vertical video, or asks how to edit, grade, light, subtitle, sound or finish one, even if they never say 'edit'."
license: MIT
metadata:
  author: "briancastro-bc"
  version: "2.0"
---

# Content Creator Video Editor

The professional editor for vertical short-form video (Reels, TikTok, Shorts). It takes raw footage, a script or just an idea, plus the **references the project supplies**, and delivers a video that looks directed: tight cuts, camera moves with a reason, matched color and intentional light, effects used as punctuation, legible captions, and clean sound.

**The craft lives here; the style comes from the project.** The skill ships no fonts, palettes, sounds or reference videos. The content workflow adds them for each video, and the skill reads them, turns them into decisions and applies them. That is why the same skill can serve very different brands.

It works in three ways, and usually combines them:

1. **Edit plan**: a timed, scene-by-scene plan the user can follow in CapCut or DaVinci Resolve.
2. **Automatic render**: the scripts cut, frame, grade, light, caption, add effects, overlays, music and SFX with ffmpeg, and export the final video.
3. **Motion graphics**: Remotion builds animated pieces as transparent overlays, or a fully animated video when there is no footage.

## Output language

These instructions are in English, but **every deliverable follows the user's language**: the plan, on-screen text, captions, questions and explanations. Tool, effect and font names stay as they are.

## Hard Rules

- **Read the kit before designing.** Inventory and look at the references first; a style invented over the one the user already chose means redoing the work. Precedence: what the user asks for → workflow kit → preset → baseline.
- **Never invent resources.** Fonts, colors, logos, footage, music and SFX come from the project or from a licensed source the user approves. When something is missing, ask for everything in one message, with a proposal for each item. Logos are used as they are, never redrawn.
- **Take the mechanics of a reference, not its content.** Pace, light and type can inspire; footage, text and music belong to someone else.
- **Every effect has a reason.** Zooms, flashes and lights point at something: a word, an emotion, a change. If you cannot name it, remove it. 2–3 effects with a fixed meaning look designed; ten look like a template.
- **Correct before styling.** Matched exposure and white balance and natural skin come before any look or effect; a filter on top of badly corrected footage only makes the problem bigger.
- **Captions are design.** Synced to the voice, inside the safe zone, never on the face (check at the tightest zoom), 1–2 keywords per sentence.
- **What moves, sounds**, under the voice; or it is a planned silence.
- **Music only from licensed sources.** Never a commercial song in a rendered file.
- **Don't change the meaning of what was said.** Removing silences, fillers and retakes is editing; making the speaker say something else is not. Verify names and numbers.
- **Show before you finish.** Preview (or plan) and the user's OK on rhythm and look before the final render or long Remotion work.
- **Look at the result.** After every render open the QA images and check the loudness; fix what is wrong before delivering, and say what could not be fixed.

## Decision Gates

| Situation | Action |
| --- | --- |
| Raw footage + "edit it" | Full automatic flow (steps 1–8). |
| Footage + the user edits it themselves | Steps 1–5, deliver the plan + recipes for their tool (`references/editing-tools.md`), plus `captions.srt` and any motion graphics as files. |
| No footage or transcript yet, the user wants the plan | Steps 1–3 and 5. Place everything by phrase or story beat, mark times as estimates ("≈"), rescale the preset's blocks to the target length, and say that cuts, keywords and `captions.srt` need the footage. Ask for the automatic transcript of their editor: it is enough to make the plan exact. |
| The request comes from a workflow with a brief or a reference folder | That is the kit: step 2 before any decision. Don't ask for what it already answers. |
| No references at all | Ask once whether there are fonts, colors or examples. If not, propose a look in two lines and validate it on the preview. |
| A script with marks (`**keyword**`, `⟂`, `[vfx: …]`, `de / **3.000**`, SFX cue sheet) | Respect them and convert them with the table in `references/automation.md`, section 10. |
| Only an idea, no script | Write a short script with the preset's structure first; if it is a random fact and `content-creator-script-writer` is available, hand off to it. |
| No footage and the video can be fully animated | Remotion video (`references/remotion.md`). |
| A reference video to imitate | If `content-creator-video-viewer` is available, use its replication recipe; otherwise make a contact sheet with `kit.py --sheets` and read it with `references/reference-kit.md`. |
| Effect that ffmpeg cannot do well (text behind the subject, relighting a person, tracking, 3D, glass) | Remotion piece, or a manual step in CapCut / DaVinci, flagged clearly in the plan. |
| Footage that cannot be saved (burned, out of focus, echo) | Say so with the reason, offer the best possible version, and explain how to shoot it next time. |
| No Python / ffmpeg and installing is not possible | Plan + recipes only; say what could not be automated. |

## Workflow

### 0. Set up (once per machine)

Run `python <skill>/scripts/check_deps.py`. ffmpeg is required for rendering; faster-whisper for captions and auto-cut; Node.js for Remotion. **Ask before installing anything.** The clean route is an isolated environment that includes a static ffmpeg with everything the render uses:

```bash
uv venv .venv-video && uv pip install --python .venv-video -r <skill>/scripts/requirements.txt
```

### 1. Brief

Get, or deduce from the conversation and the workflow's files: goal and audience, footage (which take is which), script or idea, platform(s), target length, who edits (the scripts, CapCut, DaVinci) and where the references are. Ask only what changes the result. Defaults: 9:16 1080×1920 30 fps, 30–45 s, render with the scripts.

### 2. Take in the kit

```bash
python <skill>/scripts/kit.py refs/ raw/ --out work/kit.json --sheets
```

Follow `references/reference-kit.md`: read the documents, **look at** the images and contact sheets, turn them into concrete decisions (rhythm, framing, camera, light, color, type, motion, sound), assign fonts and colors by role, and list the gaps.

### 3. Choose the base

Read `references/editing-principles.md` and the preset closest to the format in `references/presets/`: `general` (when none clearly fits), `educational-tech`, `storytelling-lifestyle`, `product-ugc`, `entertainment` (humor, podcast, gaming, fitness, food) or `random-facts`. Presets give structure, pace and behavior; the kit dresses them, and wins when they disagree.

### 4. Ingest the footage

```bash
python <skill>/scripts/transcribe.py raw/*.mp4 --out work --language es --prompt "names, brands, jargon"
python <skill>/scripts/auto_cut.py work/take1.words.json --src-file raw/take1.mp4 --preset <preset>
```

Read the transcript with word indices. Find retakes (keep the better, usually the last one), fillers, false starts and mistakes, and remove them with `--drop` (source word indices). Fix misheard names and numbers in `captions.fixes`. Several clips → one `auto_cut.py` run per clip, each with its own `--src-id`, then order the segments. Diagnose the image of each clip (exposure, white balance, light) with the sheets and the `luma_*` values.

### 5. Plan the edit

Fill `edit.json` (`references/automation.md`) and the plan document (`references/edit-plan-template.md`) in this order, because each layer depends on the previous one:

1. **Story**: the hook in the first 1–2 s, order of the segments, payoff and close.
2. **Camera**: zooms with their reason and easing, resets, transitions on the cuts → `references/camera-and-effects.md`.
3. **Color and light**: match the clips (`color`), then the look (`look`), then light events → `references/color-and-light.md`.
4. **Text and graphics**: `style`, keywords, icons, B-roll, Remotion pieces → `references/captions-and-graphics.md`.
5. **Effects** on 2–3 key moments, saving the strongest for the payoff.
6. **Sound**: `voice`, music, one SFX per event, silences → `references/sound-design.md`.

Use `render.py edit.json --timeline` to see output times and word indices; plan with word references (`"w12"`), so timings follow the words when the cut changes.

### 6. Motion graphics (when the plan has them)

Build them with Remotion following `references/remotion.md` (use the Remotion skills if available), with the kit's fonts and colors, render with transparency, and add them as overlays.

### 7. Preview, review, render

```bash
python <skill>/scripts/render.py edit.json --preview   # half resolution
python <skill>/scripts/render.py edit.json             # final 1080×1920 + QA
```

Open `render/qa_sheet_NN.jpg` and `render/qa_tightest.jpg` (the tightest zoom; also `qa_pair.jpg` when there are stacked words) and go through the checklist in `references/editing-principles.md`: captions off the chin, matched shots, natural skin, readable keywords, effects where they were planned. Correct your own mistakes before showing the preview, then adjust with the user and render. Check the loudness (≈ −14 LUFS, true peak ≤ −1 dBFS).

### 8. Deliver

The final video path, the plan document (editable doc if the session offers one, otherwise Markdown), `render/captions.srt`, the motion graphics files, and a short list of manual steps, missing resources and limits. End in chat with 1–2 lines.

## Scripts

- `scripts/check_deps.py`: available capabilities and install hints.
- `scripts/kit.py`: inventory of the references (exact font names, SFX timing, image and video data) and contact sheets.
- `scripts/transcribe.py`: word-level transcript per clip with indices to spot retakes.
- `scripts/auto_cut.py`: jump-cut rough cut (silences, pauses, dropped words) → `edit.json` segments.
- `scripts/render.py`: `--timeline`, `--captions-only` (ASS + SRT), `--preview`, final render + QA.
- `scripts/captions.py`, `scripts/grade.py`, `scripts/common.py`: captions, color and light, and shared helpers; imported by the others.
