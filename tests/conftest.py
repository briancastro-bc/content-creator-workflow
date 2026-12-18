"""Make `scripts/` importable and keep tests away from the real workflow folders."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def touch(path: Path, data: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def write_json(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


# Set by the agents that run this suite (Claude Code, Codex…): they would give every test an identity.
AGENT_VARS = ("WF_AGENT_ID", "CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "CODEX_THREAD_ID", "GEMINI_CLI", "OPENCODE",
              "CURSOR_AGENT", "AI_AGENT")


@pytest.fixture(autouse=True)
def hermetic(tmp_path_factory, monkeypatch):
    """No agent identity and a scratch workspace: locks never land in the real ``.wf/``."""
    for name in (*AGENT_VARS, "WF_ROOT"):
        monkeypatch.setenv(name, "x")  # recorded, so values set by wf.main() are undone too
        monkeypatch.delenv(name)
    monkeypatch.setenv("WF_ROOT", str(tmp_path_factory.mktemp("default-ws")))


# --------------------------------------------------------------- real concurrent processes

_WORKER = """
import os, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import agents, delivery, locks, render, wf
import wf_common as wc
Path(sys.argv[2]).touch()
while not Path(sys.argv[3]).exists():
    time.sleep(0.002)
exec(sys.argv[4])
"""


def spawn(body: str, ready: Path, go: Path, **env: str) -> subprocess.Popen:
    """A Python process that imports the CLI, touches ``ready``, waits for ``go`` and runs ``body``."""
    return subprocess.Popen([sys.executable, "-c", _WORKER, str(SCRIPTS), str(ready), str(go), body],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            env={**os.environ, **env})


def wait_for(condition, what: str, timeout: float = 60.0) -> None:
    """Synchronise on an observable condition; the timeout only turns a hang into a failure."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.005)


def run_together(tmp_path: Path, bodies: list[str], envs: list[dict] | None = None) -> list[tuple[int, str, str]]:
    """Run ``bodies`` in real processes released at the same time; ``[(exit code, stdout, stderr)]``."""
    gate = tmp_path / f"gate-{time.monotonic_ns()}"
    gate.mkdir()
    procs = [spawn(body, gate / f"ready-{i}", gate / "go", **(envs[i] if envs else {}))
             for i, body in enumerate(bodies)]
    try:
        wait_for(lambda: len(list(gate.glob("ready-*"))) == len(procs) or any(p.poll() is not None for p in procs),
                 "workers")
        (gate / "go").touch()
        outputs = [p.communicate(timeout=60) for p in procs]
        return [(p.returncode, out, err) for p, (out, err) in zip(procs, outputs)]
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
                p.wait()


def cli(*argv: str) -> str:
    """Worker body that runs one real CLI command."""
    return f"sys.exit(wf.main({list(argv)!r}))"


@pytest.fixture
def two_projects(tmp_path, monkeypatch):
    """A scratch workspace with two projects (app1, marca-x) selected through WF_ROOT.

    app1:    in/app1/promo/{a.mp4,b.mp4} (edit), in/app1/{c.mp4,d.mov} (loose), override files
    marca-x: in/Marca X/teaser/t.mp4 (edit)
    """
    root = tmp_path / "ws"
    for cat in ("in", "out", "jobs", "fonts", "sfx", "video-references", "frame-references"):
        (root / cat).mkdir(parents=True)
    touch(root / "in" / "app1" / "promo" / "a.mp4")
    touch(root / "in" / "app1" / "promo" / "b.mp4")
    touch(root / "in" / "app1" / "c.mp4")
    touch(root / "in" / "app1" / "d.mov")
    touch(root / "in" / "Marca X" / "teaser" / "t.mp4")
    touch(root / "fonts" / "app1" / "Brand-Bold.ttf", b"app1")
    touch(root / "fonts" / "_shared" / "Brand-Bold.ttf", b"shared")
    touch(root / "fonts" / "_shared" / "Anton-Regular.ttf", b"anton")
    touch(root / "fonts" / "Loose-Regular.otf", b"loose")
    touch(root / "fonts" / "marca-x" / "Marca-Black.ttf", b"marca")
    monkeypatch.setenv("WF_ROOT", str(root))
    return root
