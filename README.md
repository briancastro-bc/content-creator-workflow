# Video workflow — vertical short-form editing (Reels · TikTok · Shorts)

An agent-driven, file-based workflow to edit videos into vertical short-form deliverables for
Instagram Reels, TikTok and YouTube Shorts, for any niche: motion graphics, random facts (*datos
curiosos*), vlogs, marketing, education, product/UGC, podcasts.

One workspace holds many projects and many edits per project: you drop footage in `in/<project>/`,
references in `video-references/<project>/` and `frame-references/<project>/`, fonts in
`fonts/<project>/` and sound effects in `sfx/<project>/` (or in `_shared/` for every project); an AI agent (Claude Code, Codex, OpenCode…) follows
[`AGENTS.md`](AGENTS.md), uses the project skills (Remotion and/or HyperFrames, plus the
content-creator skills) and the Python tools in `scripts/`, asks you whenever something is unclear,
and writes versioned videos to `out/<project>/<edit>/`.

**Language.** Code and docs are in English. Everything you see as a user — on-screen text, captions,
questions, plan documents — follows your language: Spanish by default (`workflow.config.json` →
`"language": "es"`).

## Requirements and setup

| Need | Why | Notes |
| --- | --- | --- |
| Python ≥ 3.10 + [uv](https://docs.astral.sh/uv/) | `scripts/` CLI and tests | The CLI core is stdlib-only |
| ffmpeg + ffprobe (system install recommended) | probing, SFX synthesis, rendering, QA | `sudo apt install ffmpeg` / `brew install ffmpeg` / `winget install ffmpeg` |
| `imageio-ffmpeg` (fallback) | static ffmpeg when none is installed | **has no ffprobe**: some probes and checks degrade |
| Node.js + npx | Remotion and HyperFrames renders | only for motion-graphics engines |
| Optional Python packages | `faster-whisper` (captions), `fonttools` (font metadata), `yt-dlp` (fetch by URL) | see `requirements.txt` |

```bash
uv venv .venv && uv pip install --python .venv -r requirements.txt   # optional tooling
python3 scripts/wf.py doctor                                         # what this machine can do
```

`doctor` installs nothing: it reports ffmpeg features (libass, libx264/libx265, hardware encoders,
ebur128), ffprobe, Node, optional packages, CPU/RAM/disk/GPU, the project skills, and estimates the
highest feasible rung of the resolution ladder.

## Folder layout

| Path | Contents |
| --- | --- |
| `in/<project>/` | Input footage of one project. Each sub-folder `in/<project>/<edit>/` is one edit; media directly in `in/<project>/` are loose inputs. Optional override `workflow.config.json` in the project or edit folder. **Read-only**: never modified, moved or renamed. |
| `out/<project>/<edit>/` | Deliverables, versioned and never overwritten: `<edit>_vNN_<W>x<H>.mp4` and previews `<edit>_vNN_preview.mp4`. |
| `scripts/` | Python CLI `wf.py` + one module per workflow function. |
| `video-references/<project>/` · `_shared/` | Reference videos (hooks, editing style). Inspiration only, never footage unless cleared. `index.json` from `wf.py refs`. |
| `frame-references/<project>/` · `_shared/` | Reference images (look, layout, typography). `index.json` from `wf.py refs`. |
| `fonts/<project>/` · `_shared/` | Your fonts for captions and keywords. `fonts.json` from `wf.py fonts`. |
| `sfx/<project>/` · `_shared/` | Your sound effects; `generated/` inside them holds synthesized ones; `catalog.json` indexes them. |
| `training/<project>/` · `_shared/` | What the agents learn from you: `LESSONS.md` (your corrections) plus any document or resource you add. Only `_shared/` is versioned in git. |
| `jobs/<project>/<YYYYMMDD>-<edit>-<uid>/` | Working folder of one edit: `job.json` (uid, owner agent, project, edit, brief, inputs, effective config + its sources, history), `questions.json`, `answers.json`, `inventory.json`, `references.json`, `edit.json`, `notes.md`, `work/`, `renders/`, `assets/`. |
| `.wf/locks/` | Locks that keep parallel agents apart. Created on demand, git-ignored; nothing to edit. |
| `odd/tasks/` | Feature/task documents of the workflow's own development. |
| `.agents/skills/` (+ `.claude/skills/` symlinks) | Project skills used by the agents. |
| `workflow.config.json` | Global configuration: canvas, ladder, encode, preview, loudness, safe zones, render limits, simultaneous renders. Projects and edits may override it (see below). |
| `AGENTS.md` / `CLAUDE.md` | Agent instructions (`CLAUDE.md` is a synced copy of `AGENTS.md`). |

## Projects and edits (multi-project workspace)

```text
in/
  app1/                         # project "app1"
    workflow.config.json        # optional project override
    promo/                      # edit "promo" (its media = the edit's inputs)
      take1.mp4  take2.mp4
      workflow.config.json      # optional edit override
    clip-a.mp4  clip-b.mp4      # loose inputs: --each or --combine
  marca-x/
    teaser/t.mp4
out/app1/promo/promo_v01_2160x3840.mp4      out/marca-x/teaser/teaser_v01_1440x2560.mp4
jobs/app1/20261217-promo-k7m2xq/            jobs/marca-x/20261217-teaser-c3d4f5/
fonts/app1/  fonts/marca-x/  fonts/_shared/
sfx/app1/  sfx/_shared/generated/           video-references/app1/  frame-references/_shared/
training/app1/  training/_shared/
```

- **Project = the sub-folder name**, the same in every category (`in/ out/ jobs/ fonts/ sfx/
  video-references/ frame-references/ training/`). Names are compared by slug, so `App 1`, `app-1` and `APP-1`
  are one project (the mismatch is reported). Names starting with `_` or `.` are reserved
  (`_shared/`, `.contact/`) and never projects. Folders the tools create use the slug
  (`out/marca-x/` for `in/Marca X/`), or reuse an existing spelling.
- **Edits.** Every sub-folder `in/<project>/<edit>/` with media is one edit (edit id = slug of the
  folder name). Media loose in `in/<project>/` need a decision: `--each` (one edit per video, id =
  file stem) or `--combine` (one edit with all of them, id = slug of the title). Files that share a
  name get the extension too: `clip.mp4` and `clip.mov` → `clip-mp4` and `clip-mov`.
- **Variants.** Another edit of the same input: `--variant B` → edit id `promo-b`, its own job and
  `out/app1/promo-b/`.
- **Same edit twice.** If an edit already has an active job, `wf.py new` creates nothing and asks you
  (exit 2): a variant, continue the existing job, or one more job for the same edit (`--again`; its
  deliverables continue the version numbers of `out/app1/promo/`).
- **Project detection** (agents and `wf.py new`): explicit `--project` → a path you named
  (`in/app1/...`) → the only project with inputs not yet used by any job → otherwise **you are
  asked** (exit 2 with a question). Media loose at the `in/` root belong to no project: you decide
  where they go; agents never move or rename your folders.
- **Asset lookup chain** (fonts, sfx, video-references, frame-references, training): `<category>/<project>/`
  → `<category>/_shared/` → loose files at `<category>/` root (legacy, shared). Project files win
  on file-name conflicts; another project's assets are never visible.

### Training data

`training/` is where the agents learn from their mistakes. When you correct something, the agent
records it automatically in `LESSONS.md` and tells you; before working on a project, every agent reads
the project's lessons and the shared ones.

```bash
python3 scripts/wf.py training --project app1     # what an agent reads before working on app1
python3 scripts/wf.py training --project app1 \
    --add "Captions above the lower third" --said "sube los subtítulos"    # training/app1/LESSONS.md
python3 scripts/wf.py training --shared \
    --add "Never use emojis in captions" --said "en ningún proyecto uses emojis"   # training/_shared/LESSONS.md
```

- **Scope.** Lessons go to the current project. They go to `_shared/` only when you say that they apply to
  every project.
- **What is recorded.** The date, your indication, the rule, the job (project lessons only) and, if you
  said it, what went wrong. Agents never add lessons of their own.
- **Conflicts.** Every `LESSONS.md` applies: the project wins over `_shared/`, and a newer lesson over an
  older one. Other files follow the lookup chain, compared by their path inside the folder.
- **Your files.** Put guides, examples or any other resource in `training/<project>/` or
  `training/_shared/`; agents never modify them. Edit or delete lessons by hand whenever you want.
- **Git.** Only `training/_shared/` is versioned, with everything you put in it (mind large files and
  private data). The training data of each project stays on your machine.

### Layered configuration

`workflow.config.json` at the root is the **global** configuration. A project or a single edit may
override it with its own partial `workflow.config.json` (only the keys to change), which takes
precedence:

```text
built-in defaults < workflow.config.json < in/<project>/workflow.config.json
                  < in/<project>/<edit>/workflow.config.json < CLI flags
```

Dictionaries are deep-merged, lists replace. Example `in/app1/workflow.config.json`:

```json
{
  "default_preset": "product-ugc",
  "delivery": { "crf": 14 },
  "canvas": { "fps": 60 }
}
```

app1's jobs then render at 60 fps with CRF 14 and the `product-ugc` preset; every other key (and
every other project) keeps the global values. Guardrails no override can break:

- `watermark.allowed` is always `false` (an override setting `true` is ignored with a warning);
- every `resolution_ladder` rung must be 9:16 and at least 1080x1920 (otherwise an error names the file);
- the `canvas` stays 9:16 vertical (`aspect` `"9:16"`);
- `parallel` applies to the whole workspace: only the global file counts, overrides are ignored with a
  warning;
- unknown keys produce a warning (typo detection); keys starting with `_` (e.g. `"_comment"`) are ignored.

An override file is never treated as media input. `job.json` stores the effective config snapshot
and `config_sources` (which files applied); `render`, `ingest` and `qa` recompute the effective
config at run time and record its sources.

### Seeing the workspace

```bash
python3 scripts/wf.py projects [--json]                 # projects, categories, edits, loose inputs, jobs, warnings
python3 scripts/wf.py status [--project app1] [--json]  # projects → edits → jobs: owner, running operation, status, last deliverable, rung, QA
python3 scripts/wf.py --root /path/to/workspace status  # another workspace (also: WF_ROOT=/path)
```

`projects` warns about spelling mismatches, orphan folders (an asset/out folder without
`in/<project>/`), empty edit folders, unreadable `job.json` files and unassigned media at the `in/` root.

Every job has a random **uid** (the last part of its folder name), and the uid alone identifies it:
`wf.py ingest k7m2xq`. Job references also accept `<project>/<uid>`, `<project>/<job>`
(`app1/20261217-promo-k7m2xq`), `<project>/<edit>` (`app1/promo`), a job path, or a suffix made of
whole words (`promo`, not `mo`). If several jobs match, the calling agent gets its own when it has
exactly one among them; otherwise the command lists the matches and their owners.

**Legacy flat jobs.** Jobs created before projects (`jobs/<YYYYMMDD>-<slug>/`, no `project` in
`job.json`) still resolve, render to `out/<job>/` and use the global config only. The legacy
`sfx/generated/` folder is not a project. Jobs created before uids (`jobs/app1/20261217-promo/`) keep
working too; the first identified agent that works on one becomes its owner.

### Proposals (not implemented)

- `wf.py batch <project>`: run ingest → render → qa for every job of a project.
- A horizontal / 1:1 canvas as a future, explicit opt-in (today the canvas is always 9:16).

## Several agents in parallel

Start as many agents as you want, of the same or different providers, in this same folder: each one
works on its own job. `wf.py` gives every job a uid and an owner, and refuses (exit code 3) to change
a job that belongs to another agent.

```bash
# Agent 1 (its own terminal or session)
python3 scripts/wf.py --agent editor-1 new --project app1 --edit promo      # → uid k7m2xq
python3 scripts/wf.py --agent editor-1 ingest k7m2xq

# Agent 2, at the same time
python3 scripts/wf.py --agent editor-2 new --project marca-x --edit teaser  # → uid c3d4f5
python3 scripts/wf.py --agent editor-2 ingest k7m2xq                        # exit 3: belongs to 'editor-1'
python3 scripts/wf.py status                                                # every job, its owner, what is running
```

- **Who is who.** `--agent <id>` or `WF_AGENT_ID` set the identity. Without them, separate Claude Code
  and Codex sessions are told apart automatically (only a hash of the session id is stored). With any
  other tool `wf.py new` creates an id and prints it. Sub-agents of one session share its id, so each
  one needs its own `--agent`, and so does an agent launched from inside another agent's session.
- **You can always answer.** `wf.py questions <job>` works from any terminal, also during a render. An
  agent can only record answers (`--answer`, `--add`) in its own job.
- **Renders queue.** At most `parallel.max_renders` (2, in the global `workflow.config.json`) run at the
  same time; the others wait for their turn (`queued render` in `wf.py status`) and then use the
  `edit.json` of that moment.
- **An agent's session ended?** Its jobs keep their owner. Tell the new agent to take the job over:
  `python3 scripts/wf.py claim k7m2xq --take-over`. It is refused while an operation is still
  running on the job. An agent that finishes its part can leave the job free with
  `wf.py release k7m2xq`, and closes it with `wf.py release k7m2xq --done` once you accept the final video.
- **A closed job stays closed.** Every command that would change it is refused (exit 3). If you want
  another change, `wf.py claim k7m2xq` reopens it.
- **A render was killed?** A job that says `rendering` in `wf.py status` without `running render` next to
  it was interrupted: render it again. If `wf.py` was killed by force (`kill -9`), its render engine may
  survive: the job stays busy, and its render slot taken, until that engine ends. If it hangs, stop the
  engine process yourself.

**Limits.** The protection is advisory: it covers what goes through `wf.py`. A tool or agent that
writes files directly (skill scripts included) can still touch another job, so `AGENTS.md` tells
every agent to write only inside its own job folder. It works between processes of one machine, not
between computers that share the folder.

## Pipeline

All commands are `python3 scripts/wf.py <command>`; add `--help` to any of them.

| # | Stage | Command / skill |
| --- | --- | --- |
| 0 | Check the machine | `wf.py doctor` |
| 1 | Find the project and its edits | `wf.py projects` |
| 1b | Read the lessons and training resources | `wf.py training --project app1` |
| 2 | New job(s) with the brief | `wf.py new ["<title>"] [--project app1] [--edit promo ...] [--each\|--combine] [--variant B] [--again] [--inputs in/app1/a.mp4 ...] [--niche ...] [--preset ...] [--platforms reels,tiktok,shorts] [--duration 30-45] [--engine auto\|ffmpeg\|remotion\|hyperframes] [--music none]` — undefined brief fields become questions; an ambiguous project/edit, or an edit with an active job, exits 2 with a question. Prints the job's uid (`--json` for agents) |
| 2b | Ingest inputs, index references and fonts | `wf.py ingest <job>` (probe → `inventory.json` + contact sheets; flags VFR, rotation, HDR, low resolution, no audio, horizontal sources) · `wf.py refs --job <job>` · `wf.py fonts --project app1` |
| 3 | Analyze references | `content-creator-video-viewer` skill (hook, structure, pacing, effects, sound design) |
| 4 | Resolve doubts | Interactive session answered by you: the agent's native question UI, or `wf.py questions <job>` in a terminal |
| 5 | Plan the edit | `content-creator-video-editor` presets (`random-facts`, `educational-tech`, `storytelling-lifestyle`, `product-ugc`, `entertainment`, `podcast`) → `jobs/<job>/edit.json` + plan document, timings referenced to words |
| 6 | Assets | Captions with the project's fonts (`render --engine ffmpeg-skill` flattens them into `jobs/<P>/<job>/work/fonts/` for libass; `wf.py fonts --project P --css <file>` for Remotion/HyperFrames); SFX from the project chain or `wf.py sfx --project P`; motion graphics with Remotion and/or HyperFrames |
| 6b | Check a film made in HyperFrames before rendering it | `wf.py scene <job> --project-dir <dir>` |
| 7 | Preview + your approval | `wf.py render <job> --engine <engine> --preview` |
| 8 | Final render on the ladder | `wf.py render <job> --engine ffmpeg-skill\|remotion\|hyperframes\|custom` |
| 9 | QA | `wf.py qa out/<project>/<edit>/<file>.mp4 --job <project>/<job> [--expect 4k\|2k\|1080p] [--project-dir <dir>]` |
| 10 | Deliver + human review | `wf.py status --project P`; video path, plan, `captions.srt`, pending manual steps. You review and commit. |

## Output specification

- **Canvas**: 1080x1920, 9:16, 30 fps (layout, safe zones and captions are designed on this canvas).
- **Resolution ladder**: 2160x3840 (4K) → 1440x2560 (2K) → 1080x1920 (minimum; never lower).
  `wf.py render` tries each rung from the highest (`--max-rung` / `--min-rung` narrow the range) and
  steps down when:
  - free disk is below `render.min_free_disk_gb` (5 GB);
  - the engine is not runnable, exits non-zero, or exceeds `render.timeout_seconds` (7200 s);
  - it finishes without an output file;
  - the output's dimensions do not match the rung.

  Each failed rung's reason is logged in `job.json` history. When ffprobe/ffmpeg are missing the
  dimensions cannot be verified: the rung is accepted but reported as unverified. If every rung fails
  the command errors out instead of going below 1080x1920.
- **Delivery encode** (`workflow.config.json` → `delivery`): MP4, H.264 High profile, CRF 16, preset
  `slow`, yuv420p, BT.709 colour tags, AAC 320 kbps 48 kHz stereo, `+faststart`, metadata and
  chapters stripped, Lanczos scaling only when the render size differs. Nothing is ever drawn on the
  picture by the delivery step.
- **Preview**: 540x960, CRF 28, `veryfast`.
- **Loudness**: −14 LUFS integrated (±1.5 LU tolerance), true peak ≤ −1 dBTP. The
  `content-creator-video-editor` render normalizes the mix; `wf.py qa` verifies it.
- **Safe zones** (on the 1080x1920 canvas): keep text and key graphics out of the top 250 px,
  bottom 480 px, left 60 px and right 140 px (platform UI).

> **Honest note on 4K.** Upscaling 1080p footage to 4K adds no real detail. It is still the default
> because text, captions and motion graphics are rendered at the target size and stay sharper, and
> platforms re-encode everything anyway — a higher-resolution master survives that better. Native
> 4K footage benefits fully.

## Render engines

| `--engine` | What runs | Use for |
| --- | --- | --- |
| `ffmpeg-skill` | `content-creator-video-editor` `render.py` on a per-rung copy of `edit.json` | Footage edits: jump cuts, captions, keywords, zooms, overlays, SFX, music ducking |
| `remotion` | `npx remotion render <composition> <output> --scale <width/1080>` (`--composition`, `--project-dir`, `--entry`) | React-based motion graphics, data-driven templates, animated captions |
| `hyperframes` | your `--cmd` template (the HyperFrames render command from its skill) | HTML-to-video motion graphics, titles, charts, ~450 registry blocks |
| `custom` | your `--cmd` template | Anything else |

`--cmd` templates accept `{width} {height} {fps} {output} {scale}`. `--dry-run` prints the plan.

**Remotion vs HyperFrames vs both.** Use **HyperFrames** by default for motion graphics, titles,
charts and named effects (its registry covers glitch, CRT, grain, kinetic type, transitions). Use
**Remotion** when the project already exists in Remotion or needs React/data-driven templates.
**Combine** them freely: cut the footage with `ffmpeg-skill` and render graphics from Remotion and/or
HyperFrames as transparent overlays placed in `edit.json`; or port Remotion work with the
`remotion-to-hyperframes` skill.

## Sound effects

Your files come first, through the lookup chain `sfx/<project>/` → `sfx/_shared/` → loose `sfx/*`
(`wf.py sfx --catalog --project P` indexes them into `sfx/P/catalog.json`; without `--project`,
into `sfx/_shared/catalog.json`). When an effect is missing and you want it, it is synthesized with
ffmpeg (no samples needed) into `sfx/<project>/generated/<name>[_vNN].wav` (`sfx/_shared/generated/`
without `--project`) — 48 kHz, stereo, 24-bit, peaked at −1 dBFS, never overwriting:

| Recipe | Default | Use |
| --- | --- | --- |
| `whoosh` | 0.60 s | Air whoosh for cuts and fast moves |
| `swoosh` | 0.35 s | Bright short swoosh for text slides |
| `pop` | 0.12 s | Bubble pop for keyword / sticker entrances |
| `click` | 0.04 s | Mouse/UI click |
| `ding` | 1.20 s | Bell ding for reveals and correct answers |
| `impact` | 0.80 s | Punchy hit for slams and hard cuts |
| `boom` | 2.00 s | Cinematic boom with tail |
| `riser` | 2.00 s | Tension riser before a reveal |
| `downlifter` | 1.50 s | Falling sweep after a drop |
| `glitch` | 0.50 s | Digital glitch stutter |
| `typewriter` | 1.50 s | Typewriter key clicks for typing text |
| `camera_shutter` | 0.35 s | Photo camera shutter |
| `notification` | 0.60 s | Two-tone phone notification |
| `swipe` | 0.25 s | Quick phone swipe |
| `bass_drop` | 2.50 s | Sub bass drop for beat drops |

```bash
python3 scripts/wf.py sfx --name whoosh --project app1 --duration 0.6 --pitch 1.2 --seed 0 --variants 3
python3 scripts/wf.py sfx --all            # into sfx/_shared/generated/
```

New recipes go in `scripts/sfx.py` as pure functions `(duration, pitch, seed) -> SfxGraph`, with a test.

## Checks of a HyperFrames film

A film made from scratch in HyperFrames is a project, and its own `hyperframes check` finds most layout problems.
Two more commands cover what that one does not see, and the render itself.

```bash
python3 scripts/wf.py scene k7m2xq --project-dir jobs/app1/<job>/film     # before rendering: under a minute
python3 scripts/wf.py qa out/app1/promo/promo_v01_1080x1920.mp4 --job k7m2xq --project-dir jobs/app1/<job>/film
```

Both work on a copy: the project is never changed. They need Node.js and ffmpeg, and start HyperFrames as its skill
does (or the CLI named by `HYPERFRAMES_CLI_ENTRY`). The exit codes are the ones of `qa`.

**Before the render**, once `hyperframes check` passes, `wf.py scene` walks the page every tenth of a second and listens
to its mix. A page with errors cannot be checked (exit 2). It fails when:

| Check | What is wrong |
| --- | --- |
| `covered_text` | A drawing (SVG) covers a word of a title or a caption during a third of its time or more, or fills the frame and nobody sees the text |
| `repeated_id` | Several elements have the same id, and the film uses it in a way that only reaches the first one: `getElementById`, `querySelector`, `url(#id)`, `href="#id"` |
| `voice_level` | The voice is less than 5 dB over everything else, on average of 2 seconds or of a short phrase: words are lost. Or one of its clips says nothing, or is 15 dB under another one |
| `voice_cut` | A voice clip, or the film, stops in the middle of what it says, or splits a word between two clips |
| `voice_overlap` | Two voices speak at the same time |
| `loudness_integrated`, `true_peak` | The mix is off the target of the config. It says by how much to multiply the volumes |

- **A warning** does not stop the render. It asks somebody to listen to a moment (a word that the music almost covers, a
  phrase of a recording that the film never plays), names ids that are repeated and do no harm for now, or says that it
  found no text to look at: what is written inside an SVG or a canvas is not read.
- **Which sounds are voices.** The ones with `data-audio-group="voiceover"`. The others say `music` or `sfx`, as the
  `media-use` skill asks. A sound that says nothing gets a warning next to the voices; when no sound says that it is a
  voice, the command asks and ends incomplete (exit 2). `--voice <id>` names the voices instead (repeat it, or give a
  pattern: `--voice 'vo-*'`), and `--voice none` says that there are none.
- **A drawing that covers text on purpose** carries `data-layout-allow-occlusion`, as in `hyperframes check`.
- **The report** is `jobs/<job>/work/qa/<project folder>.scene.json` (`intro-film.scene.json` for `<job>/intro/film`).

**After the render**, `wf.py qa --project-dir <dir>` compares the file with the project. It adds four checks to the
ones of the next section:

| Check | What has to be equal |
| --- | --- |
| `same_version` | `index.html` and the files that it names, since this render: `render --engine hyperframes` writes them down |
| `same_picture` | The picture, cell by cell, every half second (120 times in a film of more than a minute) and on both sides of the biggest changes |
| `same_duration` | The length |
| `same_sound` | The sound, every 0.05 s, by bands and in each ear; the volume of the whole file may change |

They find an old version and a render that broke: frozen, black or foreign frames, something that was not drawn, a
sound missing, cut or late. When the picture is not the same, `<file>_vs_project.jpg`, next to the report of `qa`, shows
the worst moments: above, the file; below, the project.

Leave `--project-dir` out when the file is not the project as it is: something added after the render (motion blur,
film grain), other `--variables`, one composition (`-c`) or a part of the film (`--start`, `--end`).

## QA and the watermark guard

`wf.py qa <video> [--job <job>] [--expect 4k|2k|1080p] [--project-dir <dir>]` checks 9:16 aspect, size on the ladder
(≥ 1080x1920), fps, codec (h264/hevc), yuv420p, 48 kHz audio, loudness and duration against the
brief, and saves a contact sheet with safe-zone guides. It writes `<stem>.qa.json`
(`jobs/<job>/work/qa/` with `--job`). **Exit codes: 0 pass · 1 any failure · 2 incomplete** (a check
could not run, e.g. no ffmpeg) **· 3 refused** (the job belongs to another agent, is closed or is busy).
With neither `--job` nor the right to change the job that made the video, the result is only printed.

The watermark guard is rule-based (no ML) and runs on `job.json` / `edit.json`:

- **Fails** on overlays whose file, id, text or keys mention `watermark`, `marca de agua`, `capcut`,
  `tiktok`, `inshot`, `kinemaster`, `made with` / `hecho con` or `logo` — unless listed in
  `job.json` → `approved_overlays` (e.g. your own brand logo, approved by you).
- **Fails** on caption/text content with watermark or editing-tool text, and on any enabled
  `watermark` flag.
- **Fails** on media taken from `video-references/` or any of its project sub-folders (may carry
  platform watermarks or third-party copyright) unless listed in `job.json` → `cleared_references`.
- **Warns** on media from `frame-references/` and on editor metadata tags in the source.

## Fetching videos by URL

`wf.py fetch <url> [--project P]` downloads with yt-dlp into `video-references/<P>/`
(`video-references/` without a project) by default (inspiration and analysis only), with a
`<file>.source.json` sidecar recording the origin and a possible platform watermark. `--to in`
stores it as footage in `in/<P>/` and **requires `--confirm-rights`** (you own it or are licensed to
use it) and a project (`--project` or the job's). `--job <job>` records the download in the job.

## Non-negotiable rules

1. No watermarks, logos, "made with" text or tool/platform branding in any output.
2. Any doubt during the edit becomes an interactive question session that you answer; the agent
   never assumes creative or content decisions.
3. AI agents never commit, push or merge: changes stay in the working tree for your review, and you
   commit.
4. `in/` and the reference folders are read-only (never modified, moved or renamed), and so are
   your files in `training/` (agents only append lessons to `LESSONS.md`); outputs are versioned and
   never overwritten. Projects never share outputs, jobs or project assets.
5. Vertical 9:16 on the 4K → 2K → 1080p ladder, never below 1080x1920.
6. Only your own, licensed or generated assets; never invent resources or change what was said.
7. The agent asks before installing anything.
8. One agent = one job: an agent never changes another agent's job unless you confirm the take-over.

The full agent rules and principles live in [`AGENTS.md`](AGENTS.md).

## Tests

```bash
uv run --with pytest pytest -q
```

Pure logic (config and its layers/guardrails, project discovery and detection, asset lookup chain,
naming/versioning, ladder, questions, SFX recipes, fonts, references, fetch policy, render planning,
delivery command, QA rules, checks of a HyperFrames film, agents sync, identity and ownership) is
unit-tested without ffmpeg. `tests/test_real_ffmpeg.py` compares small files when there is an ffmpeg, and
`tests/test_real_hyperframes.py` starts a real HyperFrames, only when `HYPERFRAMES_CLI_ENTRY` names its CLI.
Command tests run against a scratch workspace through `WF_ROOT`, never against the real folders, and
the parallel-agents tests start real processes at the same time.

## Contributing

- AI agents never run `git commit` (nor push/merge): they leave changes in the working tree and ask
  for human review. **The user reviews and commits.**
- Edit agent instructions only in `AGENTS.md`, then run `python3 scripts/sync_agents.py`
  (`--check` verifies `CLAUDE.md` is identical).
- New workflow functions: one module in `scripts/` (`add_parser` + `run`), stdlib-first with graceful
  degradation, registered in `scripts/wf.py`, with tests in `tests/`.

## Known limitations

- Without ffmpeg/ffprobe nothing can be rendered or verified; with only `imageio-ffmpeg` there is no
  ffprobe, so some probes are reduced and rendered dimensions may be reported as unverified.
- Remotion 2K uses `--scale 1.333333`; this path has not been tested end to end yet.
- `questions.json` texts generated by `wf.py new` are in English; the agent translates them when it
  asks you.
- Several pending edits are not processed in batch yet: `wf.py new` creates the jobs, then each job
  is ingested, rendered and checked on its own (see the `batch` proposal above).
- File locks are tested on Linux; the Windows fallbacks (`msvcrt` locks, `taskkill` to stop an engine)
  have not been run yet. On Windows an engine that survives a killed `wf.py` does not keep the job busy;
  it still cannot replace a later render, because every attempt writes its own file.
- A job counts as active until it is closed with `wf.py release <job> --done`; while it is active,
  `wf.py new` asks before creating another one for the same edit.
- Loudness is normalized by the `content-creator-video-editor` render; other engines must deliver a
  mixed track at −14 LUFS or QA will flag it (`wf.py scene` says it before a HyperFrames render).
- `wf.py scene` looks at HTML text of 39 px or more (in a frame 1080 px wide). It does not read text drawn inside an
  SVG or a canvas, nor judge how a voice sounds: that still needs ears.
- `wf.py qa --project-dir` compares two renders, so it does not see a file a little blurred or compressed. When
  `wf.py render` did not deliver the file, a change of colour or of something small can go unnoticed too: it says so.
