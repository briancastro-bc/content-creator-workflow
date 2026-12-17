"""Make `scripts/` importable and keep tests away from the real workflow folders."""

from __future__ import annotations

import json
import sys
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
