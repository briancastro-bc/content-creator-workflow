# Feature: video-workflow-scaffold

Locator: `odd/tasks/video-workflow-scaffold.md` · Engram mirror: `odd/video-workflow-scaffold/tasks`
Branch: `feat/video-workflow-scaffold` · Delivery strategy: `exception-ok` (initial scaffold of an
unborn repository with no remote; a single local branch, no PR chain to slice).

## Objective

Scaffold a structured, agent-driven workflow that edits the user's videos for Reels / TikTok / Shorts
(any niche: motion graphics, random facts, vlogs, marketing…), from the inputs in `in/` to versioned
deliverables in `out/`, using the project skills (Remotion and/or HyperFrames) and Python tools in
`scripts/`.

## Problem / Why

The folders exist but there is no tooling, no conventions and no agent instructions: every edit would
be improvised. The workflow must be repeatable, ask the user when in doubt, never add watermarks, and
deliver 1080x1920-canvas vertical video at the highest feasible resolution (4K → 2K → 1080p).

## Scope (authorized)

- Root config: `.gitignore`, `.editorconfig`, `requirements.txt`, `workflow.config.json`, `jobs/`.
- `scripts/`: Python CLI (`wf.py`) + one module per workflow function, stdlib-first with graceful
  degradation for optional deps; tests in `tests/`.
- Docs: `README.md`, `AGENTS.md` (source of truth), `CLAUDE.md` (synced copy) + sync script.

Out of scope: editing a real video now, installing system packages, touching `.agents/skills`,
`skills-lock.json`, `LICENSE`.

## Constraints

- No watermarks in any output (hard rule, enforced by policy + QA/lint).
- Doubts → interactive question session answered by the user (never assume).
- Output: 9:16 canvas, ladder 2160x3840 → 1440x2560 → 1080x1920 (minimum).
- Inputs in `in/` and references are read-only; outputs are versioned, never overwritten.
- Machine facts (2026-12-17): no system ffmpeg/ffprobe (fallback `imageio-ffmpeg`, which has no
  ffprobe), Python 3.11, uv, Node 26, 12 CPU, 15 GB RAM, no NVIDIA GPU, `gentle-ai` absent (RDD
  review unavailable).
- Skill `content-creator-video-editor/scripts/render.py` honours `edit.json` `output.width/height`.

## Tasks

- [x] T1 — Root config + feature document (route: inline; mechanical files, no research).
- [x] T2 — Core: `scripts/wf_common.py`, `scripts/wf.py` CLI, `doctor`, `new_job`, `ingest`,
      `questions` + tests (route: delegated writer; 2+ non-trivial files).
- [x] T3 — Media tools: `sfx` (ffmpeg lavfi synthesis), `fonts`, `refs`, `fetch` + tests
      (route: delegated writer).
- [x] T4 — Render ladder (`render`), delivery encode, `qa` (incl. watermark guard) + tests
      (route: delegated writer).
- [x] T5 — Docs: `README.md`, `AGENTS.md`, `CLAUDE.md`, `scripts/sync_agents.py` + test
      (route: delegated writer).

## Acceptance criteria

- `python scripts/wf.py --help` lists every subcommand; each runs without optional deps installed and
  reports what is missing instead of crashing.
- `pytest` passes (`uv run --with pytest pytest -q`).
- Ladder logic picks the highest rung that renders and verifies, steps down on failure, never goes
  below 1080x1920.
- `AGENTS.md` and `CLAUDE.md` are byte-identical (`scripts/sync_agents.py --check` exits 0).

## Checks

- Unit tests (pytest) for pure logic: config, slug/versioning, ladder, question schema, SFX recipes,
  font manifest, QA rules, agents sync.
- Smoke: `wf.py doctor`, `wf.py new`, `wf.py questions --list`, `wf.py sfx --list`.

## Progress / evidence

- T1: files written; `workflow.config.json` parses. Commit: none — agents never commit; pending human review.
- T2 (delegated writer): `scripts/wf_common.py`, `wf.py`, `doctor.py`, `new_job.py`, `ingest.py`,
  `questions.py`; tests `tests/test_common.py`, `test_questions.py`, `test_new_job_ingest.py`,
  `test_doctor.py`. RED observed first (`ModuleNotFoundError` at collection), then GREEN.
  - `uv run --with pytest pytest -q`: 49 passed.
  - `python3 scripts/wf.py doctor`: report printed, "render unavailable (ffmpeg missing)" + install hints.
  - `python3 scripts/wf.py new "Prueba Ñandú" --niche datos-curiosos`: created `jobs/20261217-prueba-nandu`
    with 5 pending questions (niche omitted); `questions --list` exit 0; non-TTY session exit 2;
    `--answer duration=2 --answer platforms=1,3` recorded and mirrored into the brief. Test job deleted.
  - Commit: none — agents never commit; pending human review. RDD: unavailable.
- T3 (delegated writer): `scripts/sfx.py` (15 lavfi recipes), `fonts.py`, `refs.py`, `fetch.py`; tests
  `tests/test_sfx.py`, `tests/test_fonts_refs_fetch.py`. RED observed first (collection errors), then GREEN.
  - `uv run --with pytest pytest -q`: 107 passed.
  - `uv run --no-project --with imageio-ffmpeg python scripts/wf.py sfx --all --out-dir <scratch>` (ephemeral
    env, nothing installed in the project): 15 WAVs, pcm_s24le 48 kHz stereo, exact durations, every peak
    -1.0 dBFS (a first run exposed `ding` clipping because volumedetect measures in s16 → fixed with -12 dB
    synthesis headroom); `--variants 2` wrote `pop_v02.wav`, `pop_v03.wav` (no overwrite).
  - `wf.py fonts --fonts-dir <scratch> --css … --flat …` with 2 system fonts: metadata via fc-scan, CSS
    with relative URLs, flat copy OK.
  - Without optional deps: `wf.py fetch <url>` exit 1 with `uvx yt-dlp` hint; `--to in` without
    `--confirm-rights` exit 1; `wf.py sfx --name whoosh` exit 1 with ffmpeg hint; `refs`/`sfx --catalog`
    exit 0 with "skipped" warning. Smoke manifests deleted afterwards.
  - Commit: none — agents never commit; pending human review. RDD: unavailable.
- T4 (delegated writer): `scripts/render.py` (ladder runner, injected `RenderEnv`), `scripts/delivery.py`
  (`build_delivery_cmd`/`encode_delivery`), `scripts/qa.py` (format/loudness rules + watermark guard);
  tests `tests/test_render_delivery.py`, `tests/test_qa.py`. RED observed first, then GREEN.
  - `uv run --with pytest pytest -q`: 139 passed (also `uv run --python 3.11 …`: 139 passed).
  - `wf.py render <tmp-job> --engine ffmpeg-skill --dry-run`: 4k/2k/1080p skill commands + delivery cmd, exit 0.
  - Live E2E (ephemeral `uv run --no-project --with imageio-ffmpeg`, synthetic clip, temporary job): `new` →
    `ingest` (inventory + contact sheet) → `render --engine ffmpeg-skill` delivered `<slug>_v01_2160x3840.mp4`
    in 11 s → `qa --expect 4k` PASS (-14.0 LUFS, -11.3 dBTP) exit 0; `--preview` → `<slug>_v02_preview.mp4`;
    `custom` engine failing at 4K (exit 137) stepped down and delivered `<slug>_v03_1440x2560.mp4`;
    capcut overlay + `video-references/` source → QA FAIL exit 1. First live QA exposed loudness being skipped
    (`-map` + `-filter_complex` left ebur128 unconnected) → fixed with `-vn -af ebur128=peak=true`.
    Temporary job/out folders deleted.
  - Commit: none — agents never commit; pending human review. RDD: unavailable.
- T5 (delegated writer): `README.md` (humans), `AGENTS.md` (source of truth: purpose, 7 non-negotiable rules
  incl. "agents never commit", principles, decision table, cheat sheet, definition of done, maintenance),
  `CLAUDE.md` (synced copy), `scripts/sync_agents.py` registered as `wf.py sync-agents`,
  `tests/test_sync_agents.py`. RED observed first (`ModuleNotFoundError: sync_agents`), then GREEN.
  - `uv run --with pytest pytest -q`: 147 passed.
  - `python3 scripts/sync_agents.py --check`: "in sync", exit 0; `python3 scripts/wf.py sync-agents --check`: exit 0.
  - `cmp AGENTS.md CLAUDE.md`: identical.
  - Scratch files differing → `wf.py sync-agents --check` exit 1 with unified diff; missing source → exit 1
    "not found".
  - Every command/flag cited in README/AGENTS cross-checked against `wf.py <cmd> --help`.
  - Commit: none — agents never commit; pending human review. RDD: unavailable.
- RDD: unavailable (`gentle-ai` not installed) — recorded per task as `unavailable`.

## Next step

All tasks done. Human review of the working tree; commits are made by the user after human review (project rule: agents never commit).
