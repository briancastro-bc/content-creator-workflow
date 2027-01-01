# Feature: business-space

Locator: `odd/tasks/business-space.md` · Branch: `feat/business-space` · Delivery strategy:
`exception-ok` (agents never commit: the user reviews and commits).

## Objective / Why

The workflow starts from footage. A business also publishes videos made from scratch, and all of them
have to share its brand, voice and offer. `training/<p>/negocio/` keeps that, and `new --no-footage`
opens the job of a video that has no inputs.

## User decisions

2026-12-30:

1. The repository gets a space for businesses, besides editing existing footage.
2. Contents: brand, voice, audience and offer, motion, sound, script template and results.
3. The data of each business stays on the user's machine.
4. The script template uses the question chain: every scene closes a question and opens another.

2026-12-31:

5. The space is for products too, and it is proposed in a pull request of its own.

## Design

- The space is a folder of `training/<p>/`: `wf.py training` already lists it and git already ignores it.
- `wf.py business --create` copies the files of `templates/business/` that are missing, under the assets
  lock. It never changes an existing file. A new project also gets `in/<p>/`, so it is not an orphan. A name
  that is almost the one of another project is refused: a typo must not create folders.
- `piezas.md` and `resultados.md` grow with every video, so agents add their rows with `--add`, under the
  same lock: parallel agents do not lose each other's.
- A section is still to define while it has the mark `(por definir)`. `wf.py business` lists them. The
  agent proposes each one from what the business already has, or asks; it writes only what was approved.
- Agents may edit these files, unlike the rest of `training/`, only with what the user said or approved.
- `new --no-footage` needs a title and `--project`: without inputs nothing else identifies the edit. It
  does not ask for an editing preset and does not offer ffmpeg or the original audio. It refuses the name
  of an edit that has footage.
- `--cmd` gets `{resolution}`, the HyperFrames preset of each rung. Without it, every rung comes at the size
  of the composition and the ladder rejects the bigger ones after rendering them.
- The guide gives the order of a video made from scratch: script, voice, picture on the times of that
  voice, preview, final render. Each step sets the times of the next one.

## What the first ten videos changed

One product published nothing but videos made from scratch with the first version of this space. Ten are
finished. What they showed, and what changed here:

| What happened | Change |
| --- | --- |
| More than half of the corrections were about the voice: flat, overacted, or still sad after the problem was solved | `voz.md`: how each part of the story feels, and the exact model of a synthetic voice; `guion.md`: how each phrase is said |
| What the videos share (logo ending, character, sounds) lived inside the job of the first one | `piezas.md`: where each piece is and how it is used |
| People assume things the product does not do; screens need invented data | `publico-y-oferta.md`: «Qué no hace» and «Datos de ejemplo» |
| A date on screen may be in the past when the video is published | `guion.md`: «Publicar antes de» |
| Effects covered the voice | `sonidos.md`: «Volúmenes», and how many times each sound plays |
| The rhythm and the camera were decided again in every video | `movimiento.md`: «Ritmo y cámara» |
| `new --no-footage` asked which captions preset to use | `initial_questions(..., footage=False)` |
| Every HyperFrames preview failed: it comes at 1080x1920 and 540x960 was required | `render.py`: a preview may be bigger in the same shape; the delivery encode scales it. Final renders stay exact |
| The ladder rendered the same 1080x1920 three times with HyperFrames and delivered only 1080p | `render.py`: `{resolution}` |

## Tasks

- [x] T1 `scripts/business.py`, `templates/business/`, tests.
- [x] T2 `new --no-footage` (`scripts/new_job.py`), the messages of `ingest` and `status`, tests.
- [x] T3 `AGENTS.md` (synced to `CLAUDE.md`) and `README.md`.
- [x] T4 What the ten videos showed: templates, questions of a job without footage, HyperFrames preview.
- [x] T5 A video from start to end for an invented business.
- [x] T6 What an independent review found: a check that failed while another agent was creating the space,
      lost rows, project names, other documents that still said agents never write in `training/`, and
      words of the templates that the owner of a shop would not understand.

## Checks

`uv run --with pytest pytest -q`; `wf.py sync-agents --check`; a scratch workspace with `business`,
`training`, `new --no-footage`, `render` and `qa`.

## Evidence

- Baseline: 360 passed. RED: `tests/test_business.py` failed to import `business`; the tests of the
  questions and of the preview failed before their fix, and so did the 17 that the review added. Final:
  395 passed; `sync-agents --check` in sync.
- These counts come from a checkout whose path has no spaces. With a space in the path of the Python
  interpreter, 10 tests of `tests/test_parallel.py` and `tests/test_agent_safety.py` fail, also on `main`:
  they put `sys.executable` unquoted in `--cmd`. Not changed here.
- From start to end, real CLI, scratch `--root`, invented business: `business --create` (8 files, 33
  sections to define) → filled → `new --no-footage` → `render --engine hyperframes --preview` (540x960) →
  final at 4K, 2K and 1080p with the same `--cmd` → `qa` PASS on the three. When 4K fails, it delivers 2K.
  HyperFrames 0.10.85, 8 s video, Apple M2: 26 s at 4K, 16 s at 2K and 10 s at 1080p.
- 72 checks of a space while another process creates it: none failed.
- Jobs with footage: the output of 18 commands on `main` and on this branch is the same, except for a label
  of `status` and the number of inputs of each job in its `--json`.

## Known limits

- Only `ffmpeg-skill` normalizes the loudness. In the first try of the test video `qa` failed at −15.8
  LUFS; it passed after the mix was raised by hand.
- The templates are only in Spanish; `AGENTS.md` tells the agent to translate them for another language.
- Nothing checks that a script follows the space: the agent reads it and the user approves.

Next step: human review and commit.
