"""Tests for job creation (questions only for undefined brief fields) and ingest warnings."""

from __future__ import annotations

import json

import new_job
import ingest
import questions as q
import wf_common as wc


def test_parse_duration_range():
    assert new_job.parse_duration("30-45") == {"min": 30, "max": 45}
    assert new_job.parse_duration("60") == {"min": 60, "max": 60}
    assert new_job.parse_duration(None) is None


def test_initial_questions_only_for_missing_fields():
    brief = {"niche": "datos-curiosos", "preset": None, "platforms": None, "duration": "30-45",
             "engine": None, "music": None, "fonts": None}
    questions = new_job.initial_questions(brief, font_files=[])
    ids = {x["id"] for x in questions}
    assert "niche" not in ids and "duration" not in ids
    assert {"preset", "platforms", "engine", "music"} <= ids
    assert "fonts" not in ids  # no fonts in fonts/
    assert q.validate_questions(questions) == []


def test_initial_questions_offer_user_fonts():
    brief = dict.fromkeys(["niche", "preset", "platforms", "duration", "engine", "music", "fonts"])
    questions = new_job.initial_questions(brief, font_files=["Bebas.ttf"])
    fonts_q = next(x for x in questions if x["id"] == "fonts")
    assert any(o["label"] == "Bebas.ttf" for o in fonts_q["options"])
    assert q.validate_questions(questions) == []


def test_create_job_never_overwrites(tmp_path):
    jobs = tmp_path / "jobs"
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    (in_dir / "a.mp4").write_bytes(b"x")
    (in_dir / "notes.txt").write_text("not media")
    kwargs = dict(title="Prueba Ñandú", jobs_dir=jobs, in_dir=in_dir, fonts_dir=tmp_path / "fonts",
                  root=tmp_path, config={"canvas": {"width": 1080}, "resolution_ladder": []}, today="20261217")
    first = new_job.create_job(brief={"niche": "datos-curiosos"}, **kwargs)
    second = new_job.create_job(brief={}, **kwargs)
    assert first != second
    job = json.loads((first / "job.json").read_text())
    assert first.name == job["id"] == f"20261217-prueba-nandu-{job['uid']}"
    assert second.name == f"20261217-prueba-nandu-{wc.load_job(second)['uid']}"
    assert job["inputs"] == ["in/a.mp4"]
    assert job["watermark"] is False
    assert job["status"] == "created"
    assert job["history"][0]["event"] == "created"
    for sub in ("work", "renders", "assets"):
        assert (first / sub).is_dir()
    assert json.loads((first / "answers.json").read_text()) == {}
    assert (first / "notes.md").exists()


def test_input_warnings():
    canvas = {"width": 1080, "height": 1920, "fps": 30}
    info = {"width": 1920, "height": 1080, "vfr": True, "rotation": 90, "hdr": True, "has_audio": False,
            "fps": 29.97}
    codes = {w["code"] for w in ingest.input_warnings(info, canvas)}
    assert {"vfr", "rotation", "hdr", "no_audio", "horizontal"} <= codes
    low = {"width": 720, "height": 1280, "vfr": False, "rotation": 0, "hdr": False, "has_audio": True}
    assert "low_resolution" in {w["code"] for w in ingest.input_warnings(low, canvas)}
    ok = {"width": 2160, "height": 3840, "vfr": False, "rotation": 0, "hdr": False, "has_audio": True, "fps": 30}
    assert ingest.input_warnings(ok, canvas) == []
