# Feature: training-data

Locator: `odd/tasks/training-data.md` · Engram mirror: `odd/training-data/tasks`
Branch: `feat/training` · Delivery strategy: `exception-ok` (agents never commit: the user reviews
and commits, so there are no work-unit commits).

## Objective / Why

Models that work in this repository repeat mistakes the user already corrected. `training/` keeps
the user's corrections (and any training resource the user adds) so every agent reads them first.

## User decisions (2026-12-19)

1. **Recording:** automatic; the agent records the correction and tells the user in one line.
2. **Scope:** the current project by default; `_shared/` only when the user says it applies to all.
3. **Format:** one `LESSONS.md` per folder, one entry per lesson.
4. **Git:** only `training/_shared/` is versioned.

## Design

- `training` is a category and an asset category: same names, slugs and lookup chain as the others
  (`training/<p>/` → `training/_shared/` → loose files).
- `LESSONS.md` files of the chain are all read (never shadowed). Other resources follow "project
  wins", compared by path inside the folder, so same-named files in different sub-folders all show.
- `wf.py training` lists; `--add RULE --said WORDS [--wrong TEXT]` appends under the assets lock.
  Nothing is guessed: `--said` is required, `--wrong` is omitted when the user did not say it.
- Entries in `_shared/` do not name the job: that file is versioned and would leak project names.
- An unknown project is an error (a typo must not create a folder).
- `wf.py new` points to the project's training when there is any.

## Tasks

- [x] T1 `scripts/training.py`, category registration, `new` hint, tests. Route: inline (one
      non-trivial module, context already loaded).
- [x] T2 `training/.gitignore`: version only `_shared/`.
- [x] T3 `AGENTS.md` (synced to `CLAUDE.md`) and `README.md`.

## Checks

`uv run --with pytest pytest -q`; `wf.py sync-agents --check`; `git check-ignore` on both scopes.

## Evidence

Baseline: 343 passed. RED: `tests/test_training.py` failed to import `training`. Final: 360 passed;
`sync-agents --check` in sync; CLI smoke run in a scratch workspace (new, add, list, `--json`).
Git scope checked by a test (`ls-files --exclude-standard`). Native review (RDD): unavailable,
`gentle-ai` is not on PATH.

Next step: human review and commit.
