# Feature: multi-agent-jobs

Locator: `odd/tasks/multi-agent-jobs.md` · Engram mirror: `odd/multi-agent-jobs/tasks`
Branch: `feat/multi-agent` (from 59e6d18) · Delivery strategy: `exception-ok` (the user commits after
human review — agents never commit, so there are no work-unit commits).

## Objective

Several AI agents (also several of the same provider, also sub-agents of one session) work in
parallel in this single working tree, each on its own edit, and never overwrite each other's work.
Every job gets a unique identifier when it is created, and has one owner agent.

## Problem / Why

Today nothing identifies an agent or locks anything. Verified hazards: (A) two encoders with the
same `out/` name: the loser deletes the winner's file; (B) `app1/promo` silently resolves to one of
several jobs; (C) two agents can open the same edit without noticing; (D) `render` writes back a
`job.json` loaded up to hours earlier and drops everything written meanwhile; (E) two renders of one
job share `renders/` work files.

## Design

1. **Job uid.** `new` mints a random 6-char uid (`secrets`; alphabet without vowels or look-alikes;
   first char a letter). Folder/id: `<YYYYMMDD>-<edit>-<uid>`; the folder is claimed atomically
   (`mkdir` without `exist_ok`, retry with a new uid). `job.json` gains `uid` and `agent`. The uid
   alone, `<p>/<uid>`, the full id and `<p>/<edit>` all resolve.
2. **Agent identity.** Order: `wf.py --agent ID` (global flag, sets `WF_AGENT_ID`) → `WF_AGENT_ID` →
   session variable of the provider (`CLAUDE_CODE_SESSION_ID` → `claude-code-<hash8>`,
   `CODEX_THREAD_ID` → `codex-<hash8>`; only a hash is stored, never the raw session id) → none.
   Provider markers without a session id (`GEMINI_CLI`, `OPENCODE`, `CURSOR_AGENT`) only give the
   provider name. With no identity, `new` mints `<provider|agent>-<random>` and prints that it must
   be passed with `--agent` from then on.
   Sub-agents inherit the session of their parent: the orchestrator gives each one its own `--agent`.
3. **Ownership.** `job.json.agent = {id, provider, claimed_at}`. Commands that change a job
   (`ingest`, `refs --job`, `fetch --job`, `render`, `qa --job`) refuse (exit 3) when the job belongs
   to another agent or the caller has no identity; the message names the owner and the options.
   Jobs without owner (legacy/released): an identified caller claims them automatically; an
   unidentified caller is allowed. `questions` is exempt (the user answers from any terminal) but
   its writes are locked. Read-only commands and `render --dry-run` are never blocked.
   New commands: `whoami`, `claim <job> [--take-over]`, `release <job>`. `--take-over` refuses while
   the job has a running operation; agents ask the user before using it.
4. **Same edit twice.** `new` runs discover → plan → create under a workspace lock. If an edit to
   create already has an active job (status not `delivered`), by any agent (also the same identity:
   sub-agents share it), it exits 2 with a question (variant / continue that job / new job anyway).
   `--again` = the user's "create another one anyway".
5. **Locks.** `fcntl.flock` (kernel releases them if the process dies; `msvcrt` fallback). Files in
   `<root>/.wf/locks/` (git-ignored), never deleted while in use. Kinds: `workspace` (new), `job
   state` (short, every job.json / questions.json / answers.json read-modify-write), `job operation`
   (long: render, ingest, qa, non-blocking: a second one is refused with exit 3), `out dir` (short,
   version + publication), `assets` (short, index/catalog/fonts manifests), `render slots`.
6. **No stale saves.** `update_job(path, mutate)`: lock → re-read → mutate → atomic write. No command
   saves a job dict loaded before long work. History events carry `agent`.
7. **Deliverables.** Encode to a hidden temp in the out dir (`.<slug>.<uid>.partial.mp4`), then under
   the out-dir lock compute the next version and publish with a rename that never overwrites. A
   failure removes only its own temp. Names stay `<edit>_vNN_<W>x<H>.mp4`.
8. **Shared assets.** Generated SFX, contact sheets and manifests: unique temp + atomic publish;
   versions chosen under lock. `fetch`: one download per URL+destination at a time.
9. **Render slots.** Global config `parallel.max_renders` (default 2) caps simultaneous renders in
   the workspace; the rest queue and say so. Only the global file counts (not project overrides).
10. **Machine output.** `new --json` prints the created jobs (`ref`, `uid`, `path`, `agent`) on
    success. `status` / `projects` show uid, owner and whether an operation is running.

## Scope (authorized)

`scripts/*.py`, `tests/**`, `workflow.config.json` (`parallel`), `.gitignore`, `README.md`,
`AGENTS.md`, `CLAUDE.md` (via sync), this document. Not: `.agents/skills`, user media folders.

## Tasks

- [x] T1 — Core: identity, uid, locks, `update_job`, `resolve_job`, ownership; `whoami` / `claim` /
      `release` + tests (route: delegated writer; 2+ non-trivial files).
- [x] T2 — Commands: `new`, `ingest`, `questions`, `refs`, `fetch`, `render` + delivery, `qa`, `sfx`,
      `fonts`, `status`, `projects`, `sync_agents` + tests with real concurrent processes
      (route: delegated writer).
- [x] T3 — Docs: AGENTS.md (parallel-agents rules), README, sync CLAUDE.md (route: delegated writer).
- [x] T4 — Independent verification (route: fresh verifier; native risk assessment unavailable).

## Acceptance criteria

- N simultaneous `new` processes create N jobs with distinct folders and uids, or a question; never a
  traceback or a shared folder.
- N simultaneous publications to one out dir give N distinct versions and no file is lost.
- Answers/history written during a render survive it.
- An agent cannot change another agent's job without an explicit take-over.
- Jobs created before this change still work. All tests pass; `AGENTS.md` == `CLAUDE.md`.

## Checks

- `uv run --with pytest pytest -q` (baseline: 197 passed)
- `python3 scripts/sync_agents.py --check`
- Smoke in a scratch `WF_ROOT` with parallel processes.

## Progress / evidence

RDD: unavailable (`gentle-ai` not installed). Commits: none — pending human review.

### T1–T3 (delegated writer)

- Baseline: 197 passed. RED: `tests/test_agents.py` did not import (`agents` missing); on the old commands
  33 tests failed (30 new in `tests/test_parallel.py`, 3 existing assertions changed on purpose: folder
  names with uid, `status` fields). Part of the multi-process REDs came from the missing module, so the
  races were proven separately: with the kernel lock disabled in a scratch copy, 14 tests fail.
- GREEN: `uv run --with pytest pytest -q` → 271 passed, 3 consecutive runs.
- `python3 scripts/sync_agents.py --check` → in sync.
- Smoke (scratch `--root`, real CLI): 4 simultaneous `new` → 4 jobs, exit 0; same edit again → exit 2 with
  the question; foreign `ingest` → exit 3; `claim` → 3, `claim --take-over` → 0; `status --json` shows
  uid/agent/running. Real encode (imageio-ffmpeg, `max_renders: 1`): two jobs of one edit rendered together,
  the second queued, `edit3_v01` and `edit3_v02` published, no partial left; foreign `qa --job` → exit 3.

Modules: `scripts/identity.py` (pure), `scripts/locks.py`, `scripts/agents.py` (ownership, `update_job`,
`whoami`/`claim`/`release`).

Deviations and additions, with the reason:

- `refs --job` also holds the operation lock (it writes files in the job for a long time). `fetch --job` does
  not: it checks the owner before the download and again before recording it.
- `release` is refused while an operation runs, like `--take-over`: otherwise the job could change hands
  in the middle of a render.
- `--agent` is also accepted after the command: argparse errors exit 2, which agents read as "ask the user".
- `new --json` prints an object (`project`, `agent`, `jobs`), to tell it apart from the exit-2 question list.
- SIGTERM unwinds `wf.py` (engine stopped, partial removed) and a failed or interrupted render is stored as
  `render_failed`, so a job does not stay `rendering`.
- An unreadable `job.json` no longer blocks the other jobs (`broken_job` warning).
- Reference contact sheets are named `<file name>.jpg` (were `<stem>.jpg`): old sheets stay, unused.

Open points:

- No command sets the status `delivered`, so an edit that has a job always asks before getting another one.
- Found, not fixed (exists in 59e6d18): `qa --job` always fails `watermark_guard` for jobs made with `new`,
  because `effective_config.watermark = {"allowed": false}` counts as an enabled watermark.
- The Windows lock fallback (`msvcrt`) was not run.

Next: human review and commit.

### Follow-up after the parent spot check

- Added `release <job> --done` (status `delivered`, needs a final render, not a preview): nothing closed
  a job before, so `new` would have asked forever for an edit already made. Test written first (RED:
  unrecognized argument), then GREEN.
- `qa.watermark_findings` fixed (approved by the user): the config snapshot `{"allowed": false}` of every
  `new` job was read as an enabled watermark, so no job could pass QA; only that exact value is accepted.
  The same function ignored an enabled top-level `watermark` in `edit.json`; it is flagged now. Tests
  written first (RED: 9 failed), then GREEN.

### T4 — independent verification and its fixes

Verdict of the verifier: 281 tests passed in 3 runs; 12 simultaneous `new` and 24 renders with mixed rungs
without any overwrite between agents. It found the defects below. Tests first in
`tests/test_agent_safety.py` (RED: 53 failed, 5 passed on the previous code), then GREEN.

- **D1 — an orphaned engine could deliver a stale video.** Each attempt has a random output name; commands
  run in their own process group, which is stopped (TERM, 5 s, KILL) on timeout, SIGTERM, SIGHUP, Ctrl-C
  or any exception; engine and delivery encode inherit the operation and slot locks. Observed with the
  real CLI: `wf.py` killed with SIGKILL → new render exits 3 ("engine of an interrupted render may still be
  running") → engine ends (STALE stays in its own file) → next render delivers FRESH. SIGTERM with
  `sh -c "…; true"` → exit 143, no grandchild left.
- **D2 — writes that skipped the owner.** `questions --add/--answer` from another identified agent → exit 3,
  nothing written (the user and the interactive session stay free; the job ref is printed). This replaces
  the full exemption of Design 3. `fonts --css/--flat/--fonts-dir`, `sfx --out-dir` and
  `sync-agents --target` inside a job check its owner (`refs` and `fetch` take no free path). `qa` without
  `--job` on a deliverable of a job that the caller may not change only prints.
- **D3 — one `new`, distinct edits.** A repeated `--edit` creates one job; loose files with the same name get
  the extension (`clip-mp4`, `clip-mov`), also with `--inputs`; the active-job check also matches the same
  single file, so an older id (`clip`) is still found.
- **D4** — a config section that must be an object and is not → clean error.
- **D5** — a closed job is refused (exit 3) by every command that changes it; `claim` reopens it
  (`rendered`, event `reopened`).
- **D6** — an interruption during or right after the folder claim of `new` removes the empty folder.
- **D7** — `edit.json` and the config are checked before queueing and read again when the slot is acquired.
- **Minor** — `status` shows `queued render` (`running.queued` in JSON); a hand-edited `agent` never crashes: a
  string is the owner, anything unreadable is `(invalid)` and is refused until a take-over; broken or
  non-object JSON files give a clean error.

Checks: `uv run --with pytest pytest -q` → 341 passed, 3 consecutive runs; `sync_agents.py --check` → in sync;
one real delivery encode through the new runner (imageio-ffmpeg, 1080p) → delivered.

Not tested: Windows (locks, `taskkill`), filesystems without `flock`, real Remotion / HyperFrames / yt-dlp, a
complete ffmpeg-skill render.
