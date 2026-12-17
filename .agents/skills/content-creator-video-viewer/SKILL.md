---
name: content-creator-video-viewer
description: "Trigger: analyze video, reverse engineer, reference video, viral video, TikTok/Reels/Shorts link, how was this edited, replicate effect, transition, sound design, hook, why it went viral, ideas like this one. Reverse-engineers short-form videos from a URL or file (hook, structure, pacing, cuts, effects, on-screen text, audio and sound design), explains why they work with timestamped evidence, and turns them into new original concepts and scripts with viral potential for TikTok, Reels and Shorts. Use it whenever the user shares a video or link, or asks how a video, effect or sound was made, or wants videos 'like this one', even without the word 'analyze'."
license: MIT
metadata:
  author: "briancastro-bc"
  version: "1.0"
---

# Content Creator Video Viewer

Watches short-form videos the way an editor, a content strategist and a sound engineer would: it takes the video apart (hook, structure, cuts, effects, text, sound), explains which levers make it work, and rebuilds those levers into **new, original** videos for the user's niche.

Most agents cannot watch video directly. The bundled scripts turn a video into evidence any agent can read: cut timestamps, one frame per shot, contact sheets, a word-level transcript and sound measurements. Agents that can watch video natively (Gemini, for example) also watch it, and use the scripts to make their observations precise.

## Output language

These instructions are in English, but **every deliverable follows the user's language** (normally Spanish): the analysis, concepts, scripts, on-screen text, captions and the questions you ask. Tool, effect and technique names stay as they are (CapCut, speed ramp, whoosh, LUFS).

## Hard Rules

- **Look before you claim.** Every observation cites its evidence: a timestamp plus a frame, the transcript, a measurement or the metadata. Label each one **Observed** (seen in frames or heard in the transcript), **Measured** (from `analysis.json`) or **Inferred** (your reading of why). Never describe a moment you did not extract or watch. If a detail is not visible in the frames, say so, or extract a closer frame.
- **Never invent metrics.** Views, likes and comments come only from the metadata or the user. Retention, watch time and reach are private to the creator: never state them as facts. "Viral" is relative to the account: compare views with followers or with the creator's usual numbers, when you have them.
- **Measurements are evidence, not verdicts.** Scene detection misses dissolves and whip pans and counts flashes as cuts. Whisper mishears names and slang. Beat tracking is unreliable under voice. Cross-check against the frames before you build a conclusion on a number.
- **Replicate mechanics, never content.** Copy the structure, pacing, hook type, editing grammar and sound design. Never copy the footage, the script word for word, the creator's identity, catchphrases or branding, or copyrighted music from outside the platform's library. Every new concept must pass the transformation test in `references/ideation.md`. Short quotes for analysis are fine.
- **Download only for analysis**, and only content the user is allowed to view. Never bypass logins or private settings, and never suggest re-uploading someone else's video.
- **Verify the facts in new concepts.** If a concept states facts, numbers or claims, check them before they go into a script.
- **Ask, don't guess**, when the answer changes the result: the user's niche, audience, format (to camera, voice-over, faceless), tools, available footage and sounds. Use the defaults below when it does not.
- **Viral potential, never a promise.** Score concepts with the scorecard and explain the score. Never guarantee results.

## Decision Gates

| Situation | Action |
| --- | --- |
| A URL | `analyze_video.py <url>` downloads it with yt-dlp and keeps its public metadata. If the download fails (private, login, region), ask for the file. |
| A local file | `analyze_video.py <path>`. Ask the user for the views and the account size if they want a "why it went viral" reading. |
| The agent can watch video natively | Watch it **and** run the scripts. Use the measurements for the exact timestamps, cut counts and loudness that native viewing estimates poorly. |
| No Python or ffmpeg, and installing is not possible | Ask for screenshots of the key moments (or a screen recording) and the caption, analyse what you can, and label the gaps. |
| Only "how is this effect / transition / sound made?" | **Short path:** extract only the moment, break the effect down (`references/effects-catalog.md`, `references/audio-engineering.md`) and give a step-by-step recipe for the user's tool. Skip the full report. |
| "Why did this go viral?" / "analyse this" | Full reverse engineering (steps 1–5). Offer concepts at the end. |
| "Make me videos like this" / ideas | Full flow (steps 1–7). |
| Several reference videos | Analyse each one, then synthesize the pattern: what they all share is the format, and what differs is where the user has room to move. |
| The user wants to edit their footage like the reference, and the `content-creator-video-editor` skill is available | Hand it the replication recipe (edit rules, text rules, sound rules, effects, SFX cue sheet) to plan and render the edit. |
| A concept is a fact or curiosity told to camera and the `content-creator-script-writer` skill is available | Hand the chosen concept off to it for the final script, passing along the mechanics to keep. |

Defaults when the user does not say: platform TikTok + Reels + Shorts (9:16, 1080×1920), duration close to the reference, edit in CapCut, the user records alone with a phone.

## Workflow

### 0. Set up (once per machine)

Run `python <skill>/scripts/check_deps.py`. It reports which capabilities are available: ffmpeg is the only hard requirement. If something is missing, show the install options it prints and **ask before installing**. The cleanest route is an isolated environment:

```bash
uv venv .venv-video && uv pip install --python .venv-video -r <skill>/scripts/requirements.txt
```

This includes `imageio-ffmpeg`, a static ffmpeg, so no system install is needed. The first transcription downloads the Whisper model (≈ 500 MB for `small`).

### 1. Understand the request

Get the reference video(s), the goal (understand, replicate one effect, generate ideas) and, for new concepts, the user's **niche, audience, format, tools and resources**. Read everything the user shares about their own channel.

### 2. Extract the evidence

```bash
python <skill>/scripts/analyze_video.py "<url|path>" --out video-analysis
```

Useful options: `--language es` (forces the transcript language), `--whisper-model medium` (better with music, accents or slang, but slower), `--scene-threshold 0.2` (soft cuts) or `0.4` (busy footage that over-detects), `--hook-seconds 5`. For a single moment, extract frames yourself: `ffmpeg -ss 12.4 -i source.mp4 -frames:v 1 -vf scale=720:-2 f.jpg`, or several in a row with `-t 1 -vf fps=10` for fast effects.

The output folder holds `timeline.md`, `analysis.json`, `hook_sheet.jpg`, `shots_sheet_NN.jpg`, `sheets/`, `shots/` and the transcript. `timeline.md` explains how to map each image cell to a timestamp.

### 3. Look at it

Read the files in this order, because each step narrows where to look next:

1. `timeline.md`: the metrics, the caption and the shot list, with the words spoken in each shot.
2. `hook_sheet.jpg`: the first seconds at 4 fps. This is where most of the video's success is decided.
3. `shots_sheet_NN.jpg`: the whole edit at a glance (framing changes, B-roll, text style, color).
4. `sheets/sheet_NN.jpg`: continuity at 1 fps, including zooms and motion inside long shots.
5. Individual `shots/` frames or new frames, wherever detail matters: on-screen text, effects, transitions.

Transcribe the on-screen text exactly as it appears in the frames, with its timestamps, and note its style (font family type, size, color, position, animation). Then read the transcript against the cuts: where the cuts land relative to the words is the editing rhythm.

### 4. Reverse-engineer

Analyse the eight layers in `references/reverse-engineering.md`: **hook, structure and retention, pacing and editing, visuals and effects, on-screen text, audio and sound design, performance, packaging**. Read `references/audio-engineering.md` for the sound layer and `references/effects-catalog.md` to name and break down each effect. Then:

- **Why it works**: the 3–5 levers that carry the video, ranked, each one with its evidence. Distinguish what is replicable (structure, edit, sound) from what is not (the creator's audience, timing, an unrepeatable event).
- **Replication recipe**: the format written as a reusable template (blocks with timings, edit rules, text rules, sound rules), independent of the original topic.

### 5. Synthesize (several videos)

Build a comparison table with one column per video and one row per layer and key metric. The common denominators are the format; the outliers explain why one performed better than another, when there are metrics.

### 6. Generate new concepts

Follow `references/ideation.md`: produce **3 concepts**, each from a different transfer method, adapted to the user's niche and real resources. Each concept includes: the mechanic it takes from the reference, 3 hook variants (visual, text, spoken), a timed structure, a scene-by-scene script, an effects recipe for the user's tool, an SFX cue sheet with music guidance, on-screen text, a caption with hashtags, the virality scorecard, and its risks. Then ask which one to develop further, or hand it off (see Decision Gates).

### 7. Deliver

Deliver an editable document (a Docs-type document if the session offers one, otherwise Markdown) with the structure in `references/report-template.md`, in the user's language. Link or attach the key frames you cite. End in chat with 1–2 lines, without repeating the document.

## Scripts

- `scripts/check_deps.py`: lists the available capabilities and how to install the missing ones.
- `scripts/analyze_video.py`: the full extraction (downloads the video if given a URL). Run it with `--help` for every option.
- `scripts/fetch_video.py`: download only, plus metadata (views, likes, comments, caption, hashtags, music).
- `scripts/requirements.txt`: optional Python dependencies.

## References

- `references/reverse-engineering.md`: the eight-layer framework, what to look for in each, typical short-form ranges, hook and structure taxonomies. Read it for every analysis.
- `references/effects-catalog.md`: how to recognize common short-form effects and transitions in frames, and how to replicate them in CapCut, DaVinci Resolve and Remotion.
- `references/audio-engineering.md`: how to read the audio measurements, identify the sound layers, and replicate the mix, voice chain, SFX and beat sync.
- `references/ideation.md`: transfer methods, the transformation test, the virality scorecard and platform specs.
- `references/report-template.md`: the exact structure of the delivered document.
