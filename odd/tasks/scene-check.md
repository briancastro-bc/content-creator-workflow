# Feature: scene-check

Locator: `odd/tasks/scene-check.md` · Branch: `feat/scene-check` · Delivery strategy:
`exception-ok` (agents never commit: the user reviews and commits).

## Objective / Why

An agent cannot see or hear the film that it makes. `hyperframes check` covers most of the layout and `qa`
covers the format of the file, but a title under a drawing, a phrase without its last word or a render
with frozen frames passed both. `wf.py scene` looks for the first two before the render, and
`qa --project-dir` for the third one after it.

## User decisions

2026-12-31:

1. What the agent needs to see and hear its own videos is a contribution of its own, in this pull request.
2. Only what serves any video goes in. The rules of one brand stay in its project.

## Design

- **Nothing twice.** `hyperframes check` 0.10.85 already reports text under boxes and pictures, strokes that
  cross a text, safe zones, contrast and overflow. It does not see a filled SVG shape over a text, an id that
  several elements have, nor anything about a voice.
- **The project is never touched.** HyperFrames writes in the folder that it looks at, so both commands work in
  a copy inside `jobs/<job>/work/` (a temporary folder for a `qa` without `--job`). Code is copied; pictures and
  sounds are hard links. It is deleted at the end, and the next run on the job deletes the one of a killed run.
- **Covered text.** `scene_page.js` goes at the end of the page of the copy and `hyperframes check` opens it, so
  no browser of our own is needed. It walks the timeline every 0.1 s and answers with one console message;
  Python decides what is a failure, in pure functions. A long film or a slow page gets fewer looks, and the
  result says so. A word is covered when a drawing has something solid over three rows in a row of its letters.
  What tints (a blend mode), has holes (a mask, transparent pixels), is noise (the grain of a film) or is less
  than half opaque lets it be seen. When only the fill of a shape is solid, or only its stroke, the browser says
  which of them is at each point: a ring around a word does not cover it. A word that is also behind a box or a
  picture is left to `hyperframes check`.
- **Curtains.** A drawing that paints 90 % of the frame is the next scene, or a transition: what is behind it is
  not on screen at that moment. It only fails when it hides a text during all its time.
- **Repeated ids** fail when the film uses them in a way that reaches only the first element:
  `document.getElementById`, `document.querySelector`, `url(#id)`, `href`. Inside another element,
  `card.querySelector("#id")` is a warning: each card may have its own. A CSS rule and `gsap.to("#id")` reach all
  the copies, and an id that nobody uses is harmless.
- **Which sounds are voices.** The ones of the group `voiceover`, or the ones that `--voice` names. The `media-use`
  skill asks for one role per group, `voiceover`, `music` or `sfx`, and a sound outside them does not say what it
  is: a question when nobody is a voice, a warning when somebody is. It does not guess by the name of the file:
  after a wrong guess the result is a pass of something that nobody checked. Only one thing is understood without a
  mark: another clip that speaks with the file of a voice is that voice again.
- **Voice level.** `audio --export-mix` gives the mix without rendering a frame. A second mix, with the voice
  files silenced in the copy, gives everything else; the difference is the voice as it will sound, with its
  volumes, fades and effects. Both are compared between 300 and 4000 Hz and only while somebody speaks: in every
  2 s, in every short phrase and in every word far from the others (a failure); in every 0.5 s (a warning).
  Without music under it a faint voice passes that, so each clip is also compared with the loudest one.
- **Who speaks.** A file speaks while it is less than 28 dB under its loud moments, and says a word while it is
  less than 16 dB under them: what is in between may be the noise of a street. Its loudest 5 % (0.2 s at most)
  does not count, because it may be a click.
- **Cut phrases.** Each clip says which part of its file it plays. It fails when there is speech on both sides
  of a cut, within 0.15 s. Between two clips of one file it looks at 0.06 s: to leave a part out is normal, to
  leave half a word is not. It also fails when the film ends and its last clip still has something to say. Any
  other speech that nobody hears is a warning: it may be another take.
- **Same picture.** HyperFrames takes a picture of the project at each moment to compare (`snapshot`) and ffmpeg
  subtracts them, in 27x48 cells of 4x4 samples, where grain and compression average out. It looks every 0.5 s
  (120 times in a film of more than a minute) and on both sides of the 20 biggest changes: a wrong picture comes
  and goes with a change. A file that does not say its colours is read as bt709, as the players do. `hyperframes
  diff` was tried first. It gives one score for the whole frame, and a render where the shadow of a phone came out
  broken got 0.986.
- **Same sound.** Both sounds every 0.05 s, in three bands and in each ear. The volume of the whole file may be
  up to 12 dB away, because a delivery may be normalized.
- **Same version.** `render --engine hyperframes` writes a digest of `index.html` and the files that it names in
  the history of the job. It finds what is too small for the cells: an accent, a colour a little different.
- **One door.** `hyperframes.py` is the only module that starts the CLI, through the launcher of the skill. It
  passes `--no-faces`: without it, the first `check` of a page with a `<video>` downloads OpenCV (12 MB). The
  history that HyperFrames keeps of each folder goes into the copy, and away with it. Nothing stays open either:
  by default, a browser would wait five minutes for the next command, which runs in another copy.
- A check that cannot run is a `skip` and the result is incomplete (exit 2): it never passes. Neither does a page
  with errors, such as a library that does not load: without its animation, what the page shows is not the film.

## How the limits were chosen

With ten finished films of one product, made from scratch and approved by their owner (75 recorded phrases),
with eighty small invented films, healthy or with one error put in on purpose, and with damaged copies of the
renders.

| Check | Healthy films | With an error | Limit |
| --- | --- | --- | --- |
| `covered_text` | no failure in the ten films | 200 words under a shape put there at random: 198 found. The other two were covered for less than a third of their time | a third of its time on screen, 0.3 s at least |
| `voice_level` | the lowest moment, 5.6 dB over | 3.4 dB, a word under a hit; 1.9 dB, music that comes back 1 s before the phrase ends | 5 dB |
| `voice_level`, between clips | 4.5 dB at most between the loudest and the faintest clip of a film | 33 dB, a clip at volume 0.02 | 15 dB |
| `voice_cut` | no failure in 89 phrases of 17 films | 712 clips that stop or start at a random point: 552 fail, 154 are a warning, 6 pass. 356 films that end before the voice: 344 fail, the others lose 0.1 s of speech or less | speech on both sides of the cut |
| `same_picture` | the most different cell, 0.4-3.5 % in 12 renders (540x960 to 4K, paper, camera) | 5.1-80.8 % in 10 damaged files of 11 | 5 % |
| `same_sound` | equal in the ten films; also in mono, in MP3, at 96 kbit/s or 9 dB quieter | 12 damaged files of 14; `loudness_integrated` finds another one. A click that is missing under a word passes | 6 dB during 0.1 s, or 18 dB |

`qa` without `--project-dir` approved the 11 files with a damaged picture. The one that `same_picture` lets pass is
a copy of 360x640 enlarged to 1080x1920.

A cut that falls in a pause between two words is a warning, not a failure: the words that are left out may be
another take.

## Tasks

- [x] T1 `scripts/hyperframes.py`, `scripts/levels.py`, `scripts/frames.py`, tests with a fake CLI.
- [x] T2 `scripts/scene.py` and `scripts/scene_page.js`, tests.
- [x] T3 `qa --project-dir`; `render --engine hyperframes` writes the version down and names it in its next step.
- [x] T4 `tests/test_real_hyperframes.py`: both commands with a real HyperFrames. `tests/test_real_ffmpeg.py`: the
  comparisons with a real ffmpeg.
- [x] T5 Three independent reviews of the code. What they found was fixed, or is one of the known limits.
- [x] T6 `AGENTS.md` (synced to `CLAUDE.md`) and `README.md`.

## Checks

`uv run --with pytest pytest -q` (`tests/test_real_ffmpeg.py` is skipped without ffmpeg); the same with
`HYPERFRAMES_CLI_ENTRY` set, for `tests/test_real_hyperframes.py`;
`wf.py sync-agents --check`; `scene` and `qa --project-dir` on real films.

## Evidence

- **Tests.** 360 passed before this change. Now 582 pass and 14 are skipped; with `HYPERFRAMES_CLI_ENTRY` set
  (HyperFrames 0.10.85) the 596 pass.
- **Mutations.** The code was broken on purpose in 213 ways, one at a time, to see if the tests notice: at least one
  fails for each.
- **A whole video.** `new`, `scene`, `render --preview`, `qa`, `render` and `qa` with an 8 s film and a real
  HyperFrames, on top of the pull request of the space for a business, which fixes the preview: all of them pass.
- **Merge with that pull request**, in both orders: one conflict, the list `MODULES` of `scripts/wf.py`, which needs
  both names. 617 tests pass.
- **The launcher of the skill.** Both commands also ran through it, with a stand-in for `npx` that starts the installed
  0.10.85: the same results, and nothing left open.
- **Time** on a MacBook with M2 and 8 GB, for films of 8 to 28 s: `scene` 7-31 s, `qa --project-dir` 7-25 s. For a
  simpler one of 75 s, 25 and 39 s.
- **A real defect.** One of the ten films, rendered again, came out with the shadow of a phone broken at 30 of the
  moments compared (8.6 % in the worst cell). Rendered once more, it was healthy.

## Known limits

- Letters drawn inside an SVG or a canvas are part of the drawing: nobody checks what covers them, and a film
  without any other text gets a warning. Neither does it see a drawing inside the element of the title itself,
  nor a shape filled with a `<pattern>`.
- The time that a word spends under two different drawings is not added up.
- `repeated_id` reads the code as text: `getElementById(name)` with a variable is not found, and a line that is
  commented out is.
- Noise less than 16 dB under the voice counts as speech.
- `same_picture` does not see a mild blur, a small picture that was enlarged or a little more compression. It may
  reject a healthy file whose colours were converted to bt601 after the render (6 % in one of them). `same_sound`
  does not hear a click under a word, a distortion at the same volume, nor a sound that is less than 0.1 s late.
- It does not judge how a voice sounds, nor whether the words on screen are the ones that are said.
- `same_version` does not know a file whose name the code puts together (`frame-${i}.png`); its picture is compared
  all the same.
- Pictures and sounds on another disk cannot be linked, so they are copied. It stops before leaving less than 2 GB free.
- A film that gets something after its render (motion blur, grain) differs from its project on purpose: leave
  `--project-dir` out. If its volume is corrected there, `scene` fails on the loudness of the project, as it did
  with five of the ten films (-15.6 to -20.5 LUFS).
- Only tested with HyperFrames 0.10.85 on macOS.

Next step: human review and commit.
