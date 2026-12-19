"""training/: the user's corrections and training resources, per project and shared."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import cli, run_together, touch

import training
import wf
import wf_common as wc

REPO = Path(__file__).resolve().parent.parent


def lessons(root: Path, scope: str) -> str:
    path = root / "training" / scope / "LESSONS.md"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def add(*extra: str, rule: str = "Captions above the lower third", said: str = "súbelos más") -> int:
    return wf.main(["training", "--add", rule, "--said", said, *extra])


def test_lesson_goes_to_the_project_folder(two_projects):
    assert add("--project", "app1") == 0
    text = lessons(two_projects, "app1")
    assert "Captions above the lower third" in text and "súbelos más" in text
    assert not (two_projects / "training" / "_shared").exists()


def test_existing_spelling_of_the_folder_is_reused(two_projects):
    (two_projects / "training" / "Marca X").mkdir(parents=True)
    assert add("--project", "marca-x") == 0
    assert lessons(two_projects, "Marca X")


def test_job_gives_the_project_and_is_named_only_in_project_lessons(two_projects, capsys):
    assert wf.main(["--agent", "a1", "new", "--project", "app1", "--edit", "promo", "--json"]) == 0
    uid = json.loads(capsys.readouterr().out)["jobs"][0]["uid"]
    assert add("--job", uid) == 0
    assert uid in lessons(two_projects, "app1")
    assert add("--job", uid, "--shared") == 0
    shared = lessons(two_projects, "_shared")
    assert "lower third" in shared and uid not in shared and "app1" not in shared


def test_scope_is_never_guessed(two_projects, capsys):
    assert add() == 1
    assert "ask the user" in capsys.readouterr().err
    assert not (two_projects / "training").exists()


def test_unknown_project_is_an_error_and_creates_nothing(two_projects, capsys):
    assert add("--project", "ap1") == 1
    assert "app1" in capsys.readouterr().err
    assert not (two_projects / "training").exists()


@pytest.mark.parametrize("argv", [["--add", "r", "--project", "app1"], ["--add", " ", "--said", "x", "--shared"],
                                  ["--said", "x", "--project", "app1"]])
def test_incomplete_lessons_are_refused(two_projects, argv):
    assert wf.main(["training", *argv]) == 1
    assert not (two_projects / "training").exists()


def test_what_went_wrong_is_only_written_when_given(two_projects):
    add("--shared", rule="one")
    assert "Qué falló" not in lessons(two_projects, "_shared")
    add("--shared", "--wrong", "tapaban la cara", rule="two")
    assert "tapaban la cara" in lessons(two_projects, "_shared")


def test_appending_keeps_hand_edits_and_skips_a_repeated_rule(two_projects, capsys):
    path = touch(two_projects / "training" / "app1" / "LESSONS.md", "# Mis notas\n\ntexto mío".encode())
    assert add("--project", "app1") == 0
    once = path.read_text(encoding="utf-8")
    assert once.startswith("# Mis notas\n\ntexto mío\n\n## ")
    assert add("--project", "app1") == 0
    assert path.read_text(encoding="utf-8") == once
    assert "already" in capsys.readouterr().out


def test_multiline_text_cannot_break_the_entry(two_projects):
    add("--shared", rule="line one\n## fake heading", said="a\nb")
    headings = [line for line in lessons(two_projects, "_shared").splitlines() if line.startswith("## ")]
    assert len(headings) == 1


def test_collect_reads_every_lessons_file_and_hides_other_projects(two_projects):
    base = two_projects / "training"
    for scope in ("app1", "_shared", "marca-x"):
        touch(base / scope / "LESSONS.md", f"## {scope}\n".encode())
    touch(base / "app1" / "style.md")
    touch(base / "_shared" / "style.md")
    touch(base / "_shared" / "a" / "README.md")
    touch(base / "_shared" / "b" / "README.md")
    touch(base / "_shared" / ".hidden")
    touch(base / "loose.pdf")
    data = training.collect("app1", wc.Workspace(two_projects))
    assert [x["scope"] for x in data["lessons"]] == ["project", "shared"]
    assert [r["path"] for r in data["resources"]] == [
        "training/app1/style.md", "training/_shared/a/README.md", "training/_shared/b/README.md",
        "training/loose.pdf"]


def test_listing_prints_lessons_and_json(two_projects, capsys):
    add("--project", "app1")
    capsys.readouterr()
    assert wf.main(["training", "--project", "app1"]) == 0
    assert "Captions above the lower third" in capsys.readouterr().out
    assert wf.main(["training", "--project", "app1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["lessons"][0]["count"] == 1


def test_new_points_to_the_training_of_the_project(two_projects, capsys):
    add("--project", "app1")
    capsys.readouterr()
    assert wf.main(["--agent", "a1", "new", "--project", "app1", "--edit", "promo"]) == 0
    assert "wf.py training --project app1" in capsys.readouterr().out
    assert wf.main(["--agent", "a1", "new", "--project", "marca-x"]) == 0
    assert "wf.py training" not in capsys.readouterr().out


def test_unreadable_lessons_do_not_fail_a_created_job(two_projects, capsys):
    touch(two_projects / "training" / "app1" / "LESSONS.md", b"\xff\xfe")
    assert wf.main(["--agent", "a1", "new", "--project", "app1", "--edit", "promo"]) == 0
    assert "not readable" in capsys.readouterr().err


def test_parallel_agents_do_not_lose_lessons(two_projects, tmp_path):
    bodies = [cli("training", "--project", "app1", "--add", f"rule {i}", "--said", "x") for i in range(6)]
    assert [code for code, _, _ in run_together(tmp_path, bodies)] == [0] * 6
    text = lessons(two_projects, "app1")
    assert all(f"rule {i}" in text for i in range(6))


@pytest.mark.skipif(not shutil.which("git"), reason="git not installed")
def test_only_shared_training_is_versioned(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    shutil.copy(REPO / ".gitignore", tmp_path)
    (tmp_path / "training").mkdir()
    shutil.copy(REPO / "training" / ".gitignore", tmp_path / "training")
    for name in ("_shared/LESSONS.md", "_shared/docs/a.pdf", "_shared/.env", "app1/LESSONS.md", "loose.md"):
        touch(tmp_path / "training" / name)
    out = subprocess.run(["git", "-C", str(tmp_path), "ls-files", "-o", "--exclude-standard", "training"],
                         check=True, capture_output=True, text=True).stdout.split()
    assert sorted(out) == ["training/.gitignore", "training/_shared/LESSONS.md", "training/_shared/docs/a.pdf"]
