# Feature: multi-project-workspace

Locator: `odd/tasks/multi-project-workspace.md` · Engram mirror: `odd/multi-project-workspace/tasks`
Branch: `feat/multi-project-workspace` (from `feat/video-workflow-scaffold` @ befd91a) ·
Delivery strategy: `exception-ok` (local repo, no remote; the user commits after human review —
agents never commit).

## Objective

Let one workspace hold many projects and many edits per project. Every category folder can hold a
sub-folder per project (`in/<project>/`, `out/<project>/`, `fonts/<project>/`, `sfx/<project>/`,
`video-references/<project>/`, `frame-references/<project>/`, `jobs/<project>/`). Agents and scripts
detect that these folders belong together. The configuration is GLOBAL (`workflow.config.json`),
and a project or a single edit may override it with its own JSON file, which takes precedence.

## Problem / Why

The scaffold assumes one flat pool of inputs, assets and jobs: fonts, SFX and references of
different brands would mix, outputs of different projects would collide, and there is no way to give
one project its own settings without editing the global config.

## Design (decisions; proposals for the user are marked PROPOSAL)

1. **Project = top-level sub-folder name**, normalized with `slugify` (so `App1`, `app1`, `App 1`
   are the same project; mismatched spellings are reported). Names starting with `_` or `.` are
   reserved, never projects.
2. **Project detection** (`wf.py projects`): union of sub-folders of `in/ out/ jobs/ fonts/ sfx/
   video-references/ frame-references/`; per project it reports which categories exist, its edits,
   jobs, and warnings (asset folder without `in/<project>/`, spelling mismatches, loose files at
   the root of `in/`). Resolution order for the agent: explicit `--project` → a path the user named
   (`in/app1/...`) → the only project with inputs not yet in a job → otherwise ASK the user.
3. **Edits inside a project**: each sub-folder `in/<project>/<edit>/` is one edit (its media = the
   edit's inputs). Media loose in `in/<project>/` are "loose inputs": `wf.py new` asks whether to make
   one edit per video (`--each`) or one combined edit (`--combine`). Several edits of the same input
   = variants: `--variant <name>` → edit id `<edit>-<variant>`.
4. **Paths**: jobs `jobs/<project>/<YYYYMMDD>-<edit>[-N]/`; deliverables
   `out/<project>/<edit>/<edit>_vNN_<W>x<H>.mp4` (versioned, never overwritten).
5. **Shared vs project assets** (fonts, sfx, video-references, frame-references): lookup chain
   `<category>/<project>/` → `<category>/_shared/` → loose files at `<category>/` root (legacy,
   still shared). Project files win on name conflicts. Generated SFX go to
   `sfx/<project>/generated/` (or `sfx/_shared/generated/` without a project).
6. **Layered config**: built-in defaults < `workflow.config.json` (global) <
   `in/<project>/workflow.config.json` (project) < `in/<project>/<edit>/workflow.config.json` (edit)
   < CLI flags. Override files are partial (only the keys to change), deep-merged; lists replace.
   Guardrails that no override can break: `watermark.allowed` is always false; every ladder rung must
   be 9:16 and ≥ 1080x1920; `canvas` aspect stays 9:16. Unknown keys → warning (typo detection).
   `job.json` stores the effective config snapshot and `config_sources` (which files applied).
7. **Status** (`wf.py status [--project]`): projects → edits → jobs with status, last deliverable,
   rung and QA result.
8. PROPOSAL (not implemented): `wf.py batch <project>` running ingest/render/qa for every job of a
   project; a horizontal/1:1 canvas as a future, explicit opt-in.

## Scope (authorized)

`scripts/*.py`, `tests/**`, `README.md`, `AGENTS.md`, `CLAUDE.md` (via sync), this document,
`workflow.config.json` only if a key must be added. Not: `.agents/skills`, user media folders' content.

## Tasks

- [x] T1 — Core model in `wf_common.py`: project discovery/normalization, reserved names, asset lookup
      chain, layered config with guardrails + sources, project-aware job/out paths and `resolve_job`;
      new commands `projects` and `status` + tests (route: delegated writer; 2+ non-trivial files).
- [x] T2 — Adapt commands to projects: `new` (`--project`, `--edit`, `--each`/`--combine`,
      `--variant`, auto-detection + questions when ambiguous), `ingest`, `questions`, `sfx`, `fonts`,
      `refs`, `fetch`, `render` (layered config, project fonts for the skill render, out paths),
      `qa` (effective config) + tests (route: delegated writer).
- [x] T3 — Docs: README (multi-project layout, override example, lookup chain), AGENTS.md (project
      detection rules for agents, ask when ambiguous), sync CLAUDE.md (route: delegated writer).

## Acceptance criteria

- Two projects side by side never share outputs, jobs, or project-specific fonts/SFX/references.
- A project or edit `workflow.config.json` overrides the global one; guarded keys cannot be broken.
- Ambiguous project/edit → the tool exits 2 with pending questions instead of guessing.
- All tests pass; `AGENTS.md` == `CLAUDE.md`.

## Checks

- `uv run --with pytest pytest -q`
- Smoke in a temp workspace (ROOT injectable): two projects, override files, `projects`, `status`,
  `new --each`, `render --dry-run` paths.

## Progress / evidence

Route for T1–T3: delegated writer (2+ non-trivial files). RDD: unavailable (gentle-ai not installed).
Commit: none — agents never commit; pending human review.

Test-first: `tests/test_workspace.py` and `tests/test_projects_cli.py` were written first; RED observed
(`uv run --with pytest pytest -q`: 2 collection errors, modules `projects`/`status` and new
`wf_common` API missing), then GREEN.

### T1 — core model (done)

- `scripts/wf_common.py`: `Workspace` (injectable root; `current_workspace()` reads `WF_ROOT`),
  `is_reserved`, `project_from_path`, `edit_id`, `find_edit_dir`, `asset_dirs` / `resolve_assets`
  (project → `_shared` → loose root; project wins), `load_effective_config` + `guardrail_errors` +
  `config_layers` + `job_config`, `new_job_dir`, `deliverable_dir` / `deliverable_slug`,
  `list_job_dirs`, `job_ref`, project-aware `resolve_job` (qualified, `<p>/<edit>`, suffix,
  legacy flat, ambiguous → error listing matches). `load_config()` unchanged. `rel()` defaults to
  the workspace root.
- `scripts/projects.py` (`wf.py projects [--json]`): discovery, warnings (spelling mismatch, orphan,
  empty edit, unassigned root media), `detect_project`, localized questions (es/en, headers ≤ 12).
- `scripts/status.py` (`wf.py status [--project] [--json]`).
- `scripts/wf.py`: `--root DIR` global option (sets `WF_ROOT`), new commands registered.

### T2 — commands (done)

- `new`: `--project`, `--edit` (repeatable), `--each`/`--combine`, `--variant`, `--json`, optional
  title; pure `plan_units` raising `NeedsAnswers`; ambiguous → questions + exit 2; job.json gains
  `project, edit, variant, edit_dir, config_sources, effective_config`.
- `ingest`, `questions`, `qa`: resolve jobs across projects, use the job's effective config
  (recomputed; sources recorded); qa without `--job` uses the project of `out/<p>/…`.
- `render`: effective config, `out/<p>/<edit>/<edit>_vNN_…`, ffmpeg-skill fonts flattened into
  `jobs/<p>/<job>/work/fonts/` (edit `fonts_dir` first, then chain) and `fonts_dir` set in the
  per-rung edit copy; dry-run prints the plan without writing.
- `sfx --project` (→ `sfx/<p>/generated/`, default `sfx/_shared/generated/`), `--catalog` per chain;
  `fonts --project` (manifest `fonts/<p>/fonts.json` or `fonts/_shared/fonts.json`; `--fonts-dir`
  keeps the legacy single-folder mode); `refs --project` / `--job` (chain index); `fetch --project`
  (`--to in` now needs a project).
- Intentional behavior changes (tests updated): `fetch.resolve_destination("in", True)` without a
  project now raises (`tests/test_fonts_refs_fetch.py::test_destination_requires_rights_and_project_for_in`).
  Not covered by old tests: `sfx` default output moved from `sfx/generated/` to `sfx/_shared/generated/`;
  `fonts`/`refs` without `--project` index `_shared` + loose root files into `_shared/`;
  `wf.py new` always needs a project (flat `in/*.mp4` → asks).

### T3 — docs (done)

- README: multi-project layout tree (`app1`, `marca-x`), edits/variants, detection, lookup chain and
  `_shared`, layered config with the `in/app1/workflow.config.json` example and guardrails,
  `projects`/`status`/`--root`, legacy flat jobs, PROPOSAL section; pipeline, SFX, QA, fetch updated.
- AGENTS.md: new section "3. Projects and edits" (detection order, ask when ambiguous, never move
  user folders, never mix assets, effective config/override files), decision table and cheat sheet
  updated; CLAUDE.md synced.

### Verification

- `uv run --with pytest pytest -q`: 197 passed (147 previous + 50 new).
- Smoke (scratch workspace via `--root`, two projects + project/edit override files):
  `wf.py projects` listed app1 (override, edit promo, 2 loose) and marca-x; `wf.py new` → exit 2 with
  the project question; `wf.py new --project app1` → exit 2 (split + edit questions);
  `wf.py new --project app1 --each` → 2 jobs `jobs/app1/20261217-{c,d}` with
  `config: defaults < workflow.config.json < in/app1/workflow.config.json`; `wf.py new` (auto) →
  marca-x (only-pending); `wf.py render promo --engine ffmpeg-skill --dry-run` → 60 fps, CRF 14,
  `out/app1/promo/promo_v01_2160x3840.mp4`, fonts plan into `jobs/app1/20261217-promo/work/fonts`;
  an edit override with a 720p rung → exit 1 naming the file; `wf.py status` listed edits/jobs.
- Real repo folders untouched (`git status` shows only scripts/tests/docs changes).
- `python3 scripts/sync_agents.py --check`: in sync (exit 0); `cmp AGENTS.md CLAUDE.md`: identical.

## Next step

Human review of the working tree, then the user commits. Open decisions: the PROPOSAL items
(`wf.py batch <project>`, non-9:16 canvas opt-in).
