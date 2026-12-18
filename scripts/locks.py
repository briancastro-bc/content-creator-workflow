"""Advisory locks between the processes of one workspace (one machine).

Files live in ``<root>/.wf/locks/`` and are never deleted. The kernel lock (``fcntl.flock``, or
``msvcrt`` on Windows) is the truth: it disappears with its process, so a crash never leaves a
stale lock. The JSON inside the file only describes the holder for messages.

Order (always acquire from left to right, release before going back)::

    workspace → job operation → render slot → one of {job state, out dir, assets, download}

The last group are leaves: never hold two of them at once. A ``flock`` belongs to the open file,
so taking the same lock twice in one process would deadlock; that raises RuntimeError instead.

========== ======================================================== ==========================
kind        protects                                                 when busy
========== ======================================================== ==========================
workspace   ``new``: discover → plan → create                        waits, then error
operation   one long command per job (render, ingest, qa, refs…)     refused (exit 3)
slot        simultaneous renders in the workspace                    queues
state       read-modify-write of job/questions/answers.json          waits, then error
out dir     version choice + publication of a deliverable            waits, then error
assets      shared manifests and generated files                     waits, then error
download    one ``fetch`` per URL and destination                    waits, then error
========== ======================================================== ==========================

A render engine inherits the open locks of its render (:func:`held_fds`, POSIX). If ``wf.py`` is
killed and the engine survives, the job stays busy and the slot taken until the engine exits.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import threading
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Callable, Iterator

import wf_common as wc

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None  # type: ignore[assignment]
    import msvcrt

SHORT_TIMEOUT = 30.0  # job state, out dir: held for milliseconds
WORKSPACE_TIMEOUT = 120.0
ASSETS_TIMEOUT = 900.0  # indexing probes every file of the folder
DOWNLOAD_TIMEOUT = 3600.0
# A status probe holds the lock for an instant; retrying this long hides it from a real acquirer.
PROBE_GRACE = 0.5

_WINDOWS_LOCK_OFFSET = 1 << 30  # beyond the holder info: Windows locks are mandatory
_held: dict[tuple[int, str], tuple[int, dict]] = {}  # (thread, path) → (descriptor, holder info)


# --------------------------------------------------------------------- kernel primitive


def _try_lock(fd: int, shared: bool = False) -> bool:
    """One non-blocking attempt; False when somebody else holds the lock."""
    try:
        if fcntl is not None:
            fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        else:
            os.lseek(fd, _WINDOWS_LOCK_OFFSET, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        return True
    except (BlockingIOError, PermissionError):
        return False
    except OSError as exc:
        raise wc.WorkflowError(f"this filesystem does not support file locks ({exc}); "
                               "agents cannot work in parallel here") from exc


def _unlock(fd: int) -> None:
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_UN)
    else:
        os.lseek(fd, _WINDOWS_LOCK_OFFSET, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


def _write_info(fd: int, info: dict | None) -> None:
    with suppress(OSError):  # e.g. disk full: the kernel lock is what counts
        os.ftruncate(fd, 0)
        if info:
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, json.dumps(info).encode())


def _read_info(path: Path) -> dict:
    """Holder description; ``{}`` when it is not written yet (informational only)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _is_gone(pid: object) -> bool:
    """The recorded holder no longer exists (unknown on Windows, where ``os.kill`` is not a probe)."""
    if fcntl is None or not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        pass
    return False


def describe(info: dict) -> str:
    queued = "queued, " if info.get("queued") else ""
    text = (f"{info.get('command') or 'an operation'} by agent '{info.get('agent') or 'unidentified'}' "
            f"({queued}pid {info.get('pid') or '?'}, since {info.get('since') or '?'})")
    if _is_gone(info.get("pid")):
        text += "; that process no longer exists: the engine of an interrupted render may still be running"
    return text


def held_fds() -> tuple[int, ...]:
    """Descriptors of the locks this thread holds, for ``wc.run(pass_fds=…)``.

    A ``flock`` lasts until every process that inherited the open file closes it or one of them
    unlocks it: the normal path unlocks, a SIGKILL leaves the lock to the surviving engine.
    """
    if fcntl is None:
        return ()
    me = threading.get_ident()
    return tuple(fd for (thread, _), (fd, _) in _held.items() if thread == me)


# -------------------------------------------------------------------------- acquisition


def lock_path(kind: str, key: str | Path = "", ws: wc.Workspace | None = None) -> Path:
    """Lock file of ``key`` (a path is resolved first): readable slug + short hash."""
    ws = ws or wc.current_workspace()
    folder = ws.root / ".wf" / "locks"
    if not key:
        return folder / f"{kind}.lock"
    text = str(key.resolve()) if isinstance(key, Path) else key
    return folder / f"{kind}-{wc.slugify(text[-40:])}-{hashlib.sha256(text.encode()).hexdigest()[:12]}.lock"


@contextmanager
def _hold(paths: list[Path], command: str, timeout: float | None,
          on_wait: Callable[[list[dict]], None] | None = None) -> Iterator[Path | None]:
    """Hold the first free lock of ``paths``; yields None when ``timeout`` expires (None = no limit)."""
    me = threading.get_ident()
    if any((me, str(p)) in _held for p in paths):
        raise RuntimeError(f"lock already held by this process: {[p.name for p in paths]}")
    start, pause, waited = time.monotonic(), 0.005, False
    while True:
        for path in paths:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o666)
            except OSError as exc:
                raise wc.WorkflowError(f"cannot open the lock file {path}: {exc}") from exc
            try:
                if not _try_lock(fd):
                    continue
                info = {"agent": wc.current_agent().id, "pid": os.getpid(), "command": command, "since": wc.now_iso()}
                _held[me, str(path)] = (fd, info)
                try:
                    _write_info(fd, info)
                    yield path
                finally:
                    del _held[me, str(path)]
                    _write_info(fd, None)
                    _unlock(fd)
                return
            finally:
                os.close(fd)
        if timeout is not None and time.monotonic() - start >= timeout:
            yield None
            return
        if on_wait and not waited and time.monotonic() - start >= PROBE_GRACE:
            on_wait([_read_info(p) for p in paths])
            waited = True
        time.sleep(pause * random.uniform(0.5, 1.5))
        pause = min(pause * 1.5, 0.1 if timeout is not None else 1.0)


@contextmanager
def _wait(path: Path, what: str, timeout: float) -> Iterator[None]:
    with _hold([path], what, timeout) as got:
        if got is None:
            raise wc.WorkflowError(f"timed out after {timeout:g} s waiting for the {what} lock, "
                                   f"held by {describe(_read_info(path))}")
        yield


def workspace(ws: wc.Workspace | None = None):
    return _wait(lock_path("workspace", ws=ws), "workspace", WORKSPACE_TIMEOUT)


def job_state(job_path: Path):
    """Short lock around every read-modify-write of the job's JSON files."""
    return _wait(lock_path("job-state", Path(job_path)), "job state", SHORT_TIMEOUT)


def out_dir(folder: Path):
    return _wait(lock_path("out-dir", Path(folder)), "output folder", SHORT_TIMEOUT)


def assets(target: Path):
    """Around scan + write of a shared manifest, or writes into a shared folder."""
    return _wait(lock_path("assets", Path(target)), "shared assets", ASSETS_TIMEOUT)


def download(url: str, dest: Path):
    return _wait(lock_path("download", f"{Path(dest).resolve()} {url}"), "download", DOWNLOAD_TIMEOUT)


# ------------------------------------------------------------------------ job operation


def operation_holder(job_path: Path) -> dict | None:
    """Description of the running operation of a job, or None. Read-only; creates nothing."""
    path = lock_path("job-operation", Path(job_path))
    try:
        fd = os.open(path, os.O_RDWR)
    except OSError:  # never locked
        return None
    try:
        if _try_lock(fd, shared=True):
            _unlock(fd)
            return None
        info = _read_info(path)
        return {**{key: info.get(key) for key in ("command", "agent", "pid", "since")},
                "queued": bool(info.get("queued"))}
    finally:
        os.close(fd)


@contextmanager
def job_operation(job_path: Path, command: str) -> Iterator[None]:
    """The single long operation of a job; a second one is refused at once (exit 3)."""
    path = lock_path("job-operation", Path(job_path))
    with _hold([path], command, PROBE_GRACE) as got:
        if got is None:
            raise wc.JobRefused(f"job {wc.job_ref(job_path)} is busy: {describe(_read_info(path))}. "
                                "Wait until it finishes and run the command again.")
        yield


def mark_queued(job_path: Path, queued: bool) -> None:
    """Say in the operation lock (held by this thread) whether its command waits for a render slot."""
    fd, info = _held[threading.get_ident(), str(lock_path("job-operation", Path(job_path)))]
    _write_info(fd, {**info, "queued": True} if queued else info)


@contextmanager
def render_slot(limit: int, notify: Callable[[str], None] = wc.log, ws: wc.Workspace | None = None,
                command: str = "render") -> Iterator[None]:
    """One of ``limit`` render slots of the workspace; queues without limit and says so once."""
    def on_wait(holders: list[dict]) -> None:
        notify(f"queued: waiting for a render slot ({limit} in use: {'; '.join(map(describe, holders))})")

    with _hold([lock_path(f"render-slot-{n}", ws=ws) for n in range(1, limit + 1)], command, None, on_wait):
        yield
