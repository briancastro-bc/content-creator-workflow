"""Tests for the interactive question session schema and answer validation."""

from __future__ import annotations

import json

import pytest

import questions as q


def _question(**overrides):
    base = {
        "id": "duration",
        "header": "Duration",
        "question": "How long?",
        "options": [
            {"label": "15-30", "description": "Short"},
            {"label": "30-45", "description": "Medium"},
        ],
        "multi_select": False,
        "allow_free_text": False,
        "required": True,
    }
    base.update(overrides)
    return base


def test_validate_questions_accepts_valid_schema():
    assert q.validate_questions([_question()]) == []


@pytest.mark.parametrize(
    "bad, fragment",
    [
        ({"header": "A header way too long"}, "header"),
        ({"id": ""}, "id"),
        ({"options": []}, "options"),
        ({"options": [{"label": "x"}]}, "description"),
        ({"multi_select": "yes"}, "multi_select"),
        ({"question": ""}, "question"),
    ],
)
def test_validate_questions_reports_schema_errors(bad, fragment):
    errors = q.validate_questions([_question(**bad)])
    assert errors and any(fragment in e for e in errors)


def test_validate_questions_rejects_duplicate_ids_and_labels():
    dup = [_question(), _question()]
    assert any("duplicate" in e for e in q.validate_questions(dup))
    same_labels = _question(options=[{"label": "A", "description": "1"}, {"label": "a", "description": "2"}])
    assert any("duplicate" in e for e in q.validate_questions([same_labels]))


def test_free_text_question_may_have_no_options():
    assert q.validate_questions([_question(options=[], allow_free_text=True)]) == []


def test_validate_answer_by_number_and_label():
    question = _question()
    assert q.validate_answer(question, "2") == "30-45"
    assert q.validate_answer(question, "  15-30 ") == "15-30"
    assert q.validate_answer(question, "30-45".upper()) == "30-45"


@pytest.mark.parametrize("raw", ["", "3", "0", "forty", "1,2"])
def test_validate_answer_rejects_out_of_domain(raw):
    with pytest.raises(ValueError):
        q.validate_answer(_question(), raw)


def test_validate_answer_free_text_only_when_allowed():
    question = _question(allow_free_text=True)
    assert q.validate_answer(question, "about 50 seconds") == "about 50 seconds"


def test_validate_answer_multi_select():
    question = _question(
        id="platforms",
        multi_select=True,
        options=[
            {"label": "reels", "description": "Instagram"},
            {"label": "tiktok", "description": "TikTok"},
            {"label": "shorts", "description": "YouTube"},
        ],
    )
    assert q.validate_answer(question, "1, shorts") == ["reels", "shorts"]
    assert q.validate_answer(question, "2,2") == ["tiktok"]
    with pytest.raises(ValueError):
        q.validate_answer(question, "1,9")


def test_pending_skips_answered():
    questions = [_question(), _question(id="music", header="Music")]
    answers = {"duration": {"answer": "15-30", "answered_at": "now"}}
    assert [p["id"] for p in q.pending(questions, answers)] == ["music"]


def test_record_answers_from_cli_pairs(tmp_path):
    job = tmp_path / "job"
    job.mkdir()
    (job / "questions.json").write_text(json.dumps([_question()]))
    (job / "answers.json").write_text("{}")
    (job / "job.json").write_text(json.dumps({"brief": {}, "history": []}))
    q.record_answers(job, ["duration=2"])
    answers = json.loads((job / "answers.json").read_text())
    assert answers["duration"]["answer"] == "30-45"
    brief = json.loads((job / "job.json").read_text())["brief"]
    assert brief["duration"] == "30-45"
    assert brief["duration_range"] == {"min": 30, "max": 45}
    with pytest.raises(ValueError):
        q.record_answers(job, ["duration=9"])
    with pytest.raises(ValueError):
        q.record_answers(job, ["unknown=1"])
