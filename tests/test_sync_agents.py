"""AGENTS.md is the source of truth; CLAUDE.md must be a byte-identical copy."""

from __future__ import annotations

from pathlib import Path

import pytest

import sync_agents
import wf


def _write(path: Path, text: str) -> Path:
    path.write_bytes(text.encode("utf-8"))
    return path


def test_sync_creates_identical_copy(tmp_path):
    src = _write(tmp_path / "AGENTS.md", "# Rules\n\n- Never commit. Ñandú ✓\n")
    dst = tmp_path / "CLAUDE.md"

    assert sync_agents.main(["--source", str(src), "--target", str(dst)]) == 0
    assert dst.read_bytes() == src.read_bytes()


def test_sync_overwrites_stale_target(tmp_path):
    src = _write(tmp_path / "AGENTS.md", "new\n")
    dst = _write(tmp_path / "CLAUDE.md", "old\n")

    assert sync_agents.sync(src, dst) is True
    assert dst.read_bytes() == b"new\n"
    assert sync_agents.sync(src, dst) is False  # already in sync: nothing written


def test_check_passes_when_identical(tmp_path):
    src = _write(tmp_path / "AGENTS.md", "same\n")
    dst = _write(tmp_path / "CLAUDE.md", "same\n")

    assert sync_agents.main(["--check", "--source", str(src), "--target", str(dst)]) == 0


def test_check_fails_with_diff_when_different(tmp_path, capsys):
    src = _write(tmp_path / "AGENTS.md", "line one\nline two\n")
    dst = _write(tmp_path / "CLAUDE.md", "line one\nline 2\n")

    assert sync_agents.main(["--check", "--source", str(src), "--target", str(dst)]) == 1
    out = capsys.readouterr()
    text = out.out + out.err
    assert "-line 2" in text and "+line two" in text
    assert dst.read_bytes() == b"line one\nline 2\n"  # --check never writes


def test_check_fails_when_target_missing(tmp_path):
    src = _write(tmp_path / "AGENTS.md", "x\n")

    assert sync_agents.main(["--check", "--source", str(src), "--target", str(tmp_path / "CLAUDE.md")]) == 1
    assert not (tmp_path / "CLAUDE.md").exists()


def test_missing_source_is_an_error(tmp_path, capsys):
    dst = tmp_path / "CLAUDE.md"

    assert sync_agents.main(["--source", str(tmp_path / "AGENTS.md"), "--target", str(dst)]) == 1
    assert "not found" in capsys.readouterr().err
    assert not dst.exists()


def test_diff_summary_is_pure():
    assert sync_agents.diff_summary(b"a\n", b"a\n") == ""
    summary = sync_agents.diff_summary(b"a\nb\n", b"a\nc\n")
    assert "-c" in summary and "+b" in summary


def test_registered_in_wf_cli():
    args = wf.build_parser().parse_args(["sync-agents", "--check"])
    assert args.check is True
    assert args.func is sync_agents.run
