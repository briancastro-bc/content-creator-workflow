"""Tests for QA rules: format checks, loudness tolerance, the watermark guard and the project of a file."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import frames
import hyperframes
import levels
import qa
import wf
import wf_common as wc
from conftest import touch, write_json
from frames import Gap

CONFIG = wc.deep_merge(wc.DEFAULT_CONFIG, {})
RUNGS = wc.ladder(CONFIG)


def _status(check):
    return check["status"]


@pytest.mark.parametrize("w,h,ok", [(1080, 1920, True), (2160, 3840, True), (1920, 1080, False), (1080, 1350, False)])
def test_check_aspect(w, h, ok):
    assert _status(qa.check_aspect(w, h)) == ("pass" if ok else "fail")


def test_check_ladder_and_expect():
    assert _status(qa.check_ladder(1440, 2560, RUNGS)) == "pass"
    assert _status(qa.check_ladder(720, 1280, RUNGS)) == "fail"
    assert _status(qa.check_ladder(540, 960, RUNGS, preview=True)) == "warn"
    assert _status(qa.check_expect(2160, 3840, RUNGS, "4k")) == "pass"
    assert _status(qa.check_expect(1440, 2560, RUNGS, "4k")) == "fail"


def test_format_checks():
    assert _status(qa.check_fps(30.0, 30)) == "pass"
    assert _status(qa.check_fps(29.97, 30)) == "fail"
    assert _status(qa.check_codec("h264")) == "pass" and _status(qa.check_codec("hevc")) == "pass"
    assert _status(qa.check_codec("vp9")) == "fail"
    assert _status(qa.check_pix_fmt("yuv420p")) == "pass"
    assert _status(qa.check_pix_fmt("yuv444p")) == "fail"
    assert _status(qa.check_audio(True, 48000)) == "pass"
    assert _status(qa.check_audio(True, 44100)) == "fail"
    assert _status(qa.check_audio(False, None)) == "fail"


EBUR = """
[Parsed_ebur128_0 @ 0x55] t: 1.0  TARGET:-23 LUFS    M: -20.0 S:-120.7     I: -20.0 LUFS
[Parsed_ebur128_0 @ 0x55] Summary:

  Integrated loudness:
    I:         -14.6 LUFS
    Threshold: -24.8 LUFS

  Loudness range:
    LRA:         4.1 LU
    Threshold: -34.6 LUFS
    LRA low:   -17.0 LUFS
    LRA high:  -12.9 LUFS

  True peak:
    Peak:       -1.4 dBFS
"""


def test_parse_ebur128_summary():
    m = qa.parse_ebur128(EBUR)
    assert m == {"integrated": -14.6, "lra": 4.1, "true_peak": -1.4}
    assert qa.parse_ebur128("garbage") is None


@pytest.mark.parametrize(
    "integrated, peak, expect",
    [(-14.6, -1.4, ("pass", "pass")), (-16.0, -1.4, ("fail", "pass")), (-12.4, -1.4, ("fail", "pass")),
     (-14.0, -0.5, ("pass", "fail")), (-15.5, -1.0, ("pass", "pass"))],
)
def test_check_loudness_tolerance(integrated, peak, expect):
    checks = qa.check_loudness({"integrated": integrated, "true_peak": peak, "lra": 3}, CONFIG["loudness"])
    assert tuple(c["status"] for c in checks) == expect


# --------------------------------------------------------------- watermark guard


def test_watermark_guard_flags_overlays_and_tool_branding():
    edit = {"overlays": [{"file": "assets/capcut_end.png"}, {"file": "assets/icons/like.png"},
                         {"file": "assets/brand_logo.png"}],
            "captions": {"fixes": {"3": "Tokio"}, "keywords": [{"w": 1, "text": "Made with InShot"}]}}
    findings = qa.watermark_findings(edit, {"watermark": False})
    joined = " ".join(findings)
    assert "capcut_end.png" in joined and "brand_logo.png" in joined and "Made with InShot" in joined
    assert "like.png" not in joined


def test_watermark_guard_respects_approved_overlays_and_platform_mentions():
    edit = {"overlays": [{"file": "assets/brand_logo.png"}],
            "captions": {"keywords": [{"w": 1, "text": "Sígueme en TikTok"}]}}
    job = {"watermark": False, "approved_overlays": ["assets/brand_logo.png"],
           "brief": {"platforms": ["tiktok", "reels"]}}
    assert qa.watermark_findings(edit, job) == []


def test_watermark_guard_flags_enabled_watermark_keys():
    assert qa.watermark_findings({}, {"watermark": True})
    assert qa.watermark_findings({"effects": [{"type": "flash", "watermark": {"text": "x"}}]}, {})
    assert qa.watermark_findings({"marca_de_agua": "yo"}, {})


def test_watermark_guard_accepts_the_disabled_config_snapshot_of_every_job():
    assert qa.watermark_findings({}, {"watermark": False, "effective_config": wc.load_effective_config()[0]}) == []


@pytest.mark.parametrize("value", [{"allowed": True}, {"allowed": 0}, {"allowed": False, "text": "x"},
                                   {"file": "logo.png"}, {"enabled": False}, "yo", True, ["x"]])
def test_watermark_guard_accepts_nothing_but_the_exact_disabled_flag(value):
    assert qa.watermark_findings({}, {"effective_config": {"watermark": value}})
    assert qa.watermark_findings({}, {"watermark": value})
    assert qa.watermark_findings({"watermark": value}, {})


def test_reference_footage_guard(tmp_path):
    root = tmp_path
    base = root / "jobs" / "j"
    edit = {"sources": {"A": "../../in/a.mp4", "B": str(root / "video-references" / "viral.mp4")},
            "overlays": [{"file": "../../frame-references/look.png"}]}
    fails, warns = qa.reference_findings(edit, {}, base, root)
    assert len(fails) == 1 and "video-references/viral.mp4" in fails[0]
    assert len(warns) == 1 and "frame-references/look.png" in warns[0]
    cleared = {"cleared_references": ["video-references/viral.mp4", "frame-references/look.png"]}
    assert qa.reference_findings(edit, cleared, base, root) == ([], [])


def test_metadata_findings_warn_on_editor_tags():
    assert qa.metadata_findings({"encoder": "CapCut 12.1", "comment": "vid:abc"})
    assert qa.metadata_findings({"encoder": "Lavf61.7.100"}) == []


def test_overall_status():
    assert qa.overall([{"status": "pass"}, {"status": "warn"}]) == "pass"
    assert qa.overall([{"status": "pass"}, {"status": "skip"}]) == "incomplete"
    assert qa.overall([{"status": "fail"}, {"status": "skip"}]) == "fail"


def test_evaluate_media_builds_all_checks():
    info = {"width": 2160, "height": 3840, "fps": 30.0, "video_codec": "h264", "pix_fmt": "yuv420p",
            "has_audio": True, "sample_rate": 48000, "duration": 40.0, "tags": {}}
    checks = qa.evaluate_media(info, CONFIG, expect="4k", loudness={"integrated": -14, "true_peak": -1.2},
                               preview=False, duration_range={"min": 30, "max": 45})
    assert qa.overall(checks) == "pass"
    ids = {c["id"] for c in checks}
    assert {"aspect", "ladder", "expect", "fps", "codec", "pix_fmt", "audio", "loudness_integrated",
            "true_peak", "duration"} <= ids
    skipped = qa.evaluate_media(None, CONFIG)
    assert qa.overall(skipped) == "incomplete"


def test_watermark_guard_ignores_disabled_config_guard():
    job = {"effective_config": {"watermark": {"allowed": False}}}
    assert qa.watermark_findings({}, job) == []
    assert qa.watermark_findings({}, {"effective_config": {"watermark": {"allowed": True}}})


# ------------------------------------------------------- the file against its HyperFrames project


def test_check_same_version():
    delivery = {"project": "jobs/a/film", "digest": "1"}
    assert _status(qa.check_same_version(delivery, "jobs/a/film", "1")) == "pass"
    assert _status(qa.check_same_version(delivery, "jobs/a/copy", "1")) == "pass"  # equal, in another folder
    changed = qa.check_same_version(delivery, "jobs/a/film", "2")
    assert _status(changed) == "fail" and "render it again" in changed["detail"]
    other = qa.check_same_version(delivery, "jobs/a/copy", "2")
    assert _status(other) == "fail" and "rendered from jobs/a/film, and jobs/a/copy" in other["detail"]
    assert _status(qa.check_same_version({}, "jobs/a/film", "1")) == "warn"  # nobody wrote it down


def _gap(second, percent):
    return Gap(second, percent, 480, 520)


def test_check_same_picture():
    good = qa.check_same_picture([_gap(0.0, 0.4), _gap(0.5, 5.0)], "v.jpg")
    assert _status(good) == "pass" and good["detail"] == (
        "2 moments like the project (the most different, 5.0 % at 0.50 s, around x 480 y 520 of 1080x1920)")
    bad = qa.check_same_picture([_gap(0.0, 0.4), _gap(0.5, 5.1), _gap(1.5, 80.0)], "v.jpg")
    assert _status(bad) == "fail" and "at 0.50, 1.50 s" in bad["detail"] and "80.0 % at 1.50 s" in bad["detail"]
    assert bad["detail"].endswith("Look at v.jpg: above, the file; below, the project")
    assert qa.check_same_picture([_gap(float(t), 50.0) for t in range(10)])["detail"].count("and 2 more") == 1


def test_check_same_sound_and_duration():
    assert _status(qa.check_same_sound([])) == "pass"
    bad = qa.check_same_sound([(1.0, 1.25)] * 8)
    assert _status(bad) == "fail" and "1.00-1.25" in bad["detail"] and "and 2 more" in bad["detail"]
    assert _status(qa.check_same_duration(8.3, 8.33)) == "pass"  # one frame
    assert _status(qa.check_same_duration(8.3, 9.0)) == "fail"
    declared = qa.check_same_duration(8.3, 9.0, measured=False)  # a silent film: only its page says how long it is
    assert _status(declared) == "warn" and "its page declares" in declared["detail"]


INFO = {"width": 1080, "height": 1920, "fps": 30.0, "video_codec": "h264", "pix_fmt": "yuv420p", "has_audio": True,
        "sample_rate": 48000, "duration": 2.0, "tags": {}}


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A HyperFrames project of 2 s, and a file that is equal to it until a test changes ``world``."""
    film = touch(tmp_path / "film" / "index.html").parent

    class World:
        folder, gap, heard, mix, length = film, 0.5, [], True, 2.0

    def photos(copy, seconds, folder):
        assert copy != film and seconds == [0.0, 0.5, 1.0, 1.5, 1.9333]
        return folder / "%04d.png"

    def export_mix(copy, out):
        assert copy != film
        return touch(out) if World.mix else None

    monkeypatch.setattr(frames, "changes", lambda video: [(round(i / 30, 4), 0.0) for i in range(59)])
    monkeypatch.setattr(frames, "gaps", lambda video, chosen, seconds, photos: [_gap(t, World.gap * (t == 1.5)) for t in seconds])
    monkeypatch.setattr(frames, "sheet", lambda video, chosen, worst, photos, out: touch(out, str(worst).encode()))
    monkeypatch.setattr(hyperframes, "photos", photos)
    monkeypatch.setattr(hyperframes, "duration", lambda copy: World.length)
    monkeypatch.setattr(hyperframes, "export_mix", export_mix)
    monkeypatch.setattr(levels, "compare", lambda plan, video: World.heard)
    monkeypatch.setattr(wc, "probe", lambda path: {"duration": World.length} if path.name == "mix.m4a" else INFO)
    return World


def _compare(project, tmp_path, sheet=None, **info):
    checks = qa.compare_with_project(Path("v.mp4"), project.folder, {**INFO, **info}, tmp_path / "work", sheet)
    assert not list((tmp_path / "work").iterdir())
    return {c["id"]: c["status"] for c in checks}


SAME = {"same_picture": "pass", "same_duration": "pass", "same_sound": "pass"}


def test_compare_with_project(project, tmp_path):
    assert _compare(project, tmp_path) == SAME
    project.gap = 12.0
    assert _compare(project, tmp_path) == {**SAME, "same_picture": "fail"}
    project.gap, project.heard = 0.5, [(0.0, 0.5)]
    assert _compare(project, tmp_path, duration=1.5) == {**SAME, "same_duration": "fail", "same_sound": "fail"}


@pytest.mark.parametrize("film, file, status", [(True, False, "fail"), (False, True, "fail"), (False, False, None)])
def test_a_sound_that_only_one_of_them_has(project, tmp_path, film, file, status):
    project.mix = film
    assert _compare(project, tmp_path, has_audio=file).get("same_sound") == status


def test_the_length_of_a_silent_film_is_the_one_of_its_page(project, tmp_path):
    project.mix, project.length = False, 9.0
    assert _compare(project, tmp_path, has_audio=False) == {"same_picture": "pass", "same_duration": "warn"}


def test_what_cannot_be_compared_is_incomplete_and_does_not_stop_the_rest(project, tmp_path, monkeypatch):
    def broken(*args):
        raise wc.WorkflowError("no browser")
    with monkeypatch.context() as patch:
        patch.setattr(hyperframes, "photos", broken)
        assert _compare(project, tmp_path) == {**SAME, "same_picture": "skip"}
    monkeypatch.setattr(hyperframes, "export_mix", broken)
    assert _compare(project, tmp_path) == {"same_picture": "pass", "same_sound": "skip"}
    for info in ({}, {"duration": None, "has_audio": False}):  # no ffprobe; half a file, or something else
        checks = qa.compare_with_project(Path("v.mp4"), project.folder, info, tmp_path)
        assert [c["status"] for c in checks] == ["skip"] * 3


def test_a_project_that_cannot_be_copied_does_not_stop_the_rest(project, tmp_path, good_video, monkeypatch, capsys):
    monkeypatch.setattr(hyperframes.shutil, "copyfile", lambda *a: (_ for _ in ()).throw(OSError(28, "No space left")))
    assert wf.main(["qa", str(touch(tmp_path / "v.mp4")), "--project-dir", str(project.folder)]) == 2
    checks = {c["id"]: c["status"] for c in json.loads((tmp_path / "v.qa.json").read_text())["checks"]}
    assert checks["same_picture"] == checks["same_sound"] == "skip" and checks["watermark_guard"] == "pass"


def test_a_project_that_cannot_be_read_does_not_stop_the_rest(project, tmp_path, good_video, monkeypatch, capsys):
    monkeypatch.setattr(hyperframes, "digest", lambda folder: (_ for _ in ()).throw(PermissionError("scene.js")))
    assert wf.main(["qa", str(touch(tmp_path / "v.mp4")), "--project-dir", str(project.folder)]) == 2
    checks = {c["id"]: c["status"] for c in json.loads((tmp_path / "v.qa.json").read_text())["checks"]}
    assert checks["same_version"] == "skip" and checks["same_picture"] == "pass"


def test_the_worst_moments_are_drawn_only_when_the_picture_fails(project, tmp_path):
    sheet = tmp_path / "qa" / "v_vs_project.jpg"
    project.gap = 12.0
    _compare(project, tmp_path, sheet)
    assert sheet.read_bytes() == b"[3, 0, 1, 2, 4]"  # the worst first
    project.gap = 0.5
    _compare(project, tmp_path, sheet)
    assert not sheet.exists()  # it was of another render


@pytest.fixture
def good_video(monkeypatch):
    """Every video passes the checks that do not need its project."""
    monkeypatch.setattr(wc, "make_contact_sheet", lambda *a, **k: None)
    monkeypatch.setattr(qa, "measure_loudness", lambda path: {"integrated": -14.0, "true_peak": -2.0, "lra": 3})


def test_qa_with_a_project(project, tmp_path, good_video, monkeypatch, capsys):
    video = touch(tmp_path / "v.mp4")
    assert wf.main(["qa", str(video), "--project-dir", str(project.folder)]) == 0
    assert "same_picture" in capsys.readouterr().out
    project.length = 3.0
    assert wf.main(["qa", str(video), "--project-dir", str(project.folder)]) == 1
    checks = json.loads((tmp_path / "v.qa.json").read_text())["checks"]
    assert {c["id"]: c["status"] for c in checks}["same_duration"] == "fail"
    assert wf.main(["qa", str(video)]) == 0  # without --project-dir nothing is compared
    assert "same_picture" not in (tmp_path / "v.qa.json").read_text()
    assert wf.main(["qa", str(video), "--project-dir", str(tmp_path)]) == 1  # not a project
    assert "no index.html" in capsys.readouterr().err


def test_qa_of_a_delivery_knows_its_project_and_its_version(project, two_projects, good_video, monkeypatch, capsys):
    monkeypatch.setenv("WF_AGENT_ID", "me")
    job = two_projects / "jobs" / "app1" / "20261217-promo-k7m2xq"
    video = touch(two_projects / "out" / "app1" / "promo" / "v.mp4")
    delivered = {"event": "delivered", "file": "out/app1/promo/v.mp4", "project": wc.rel(project.folder),
                 "digest": hyperframes.digest(project.folder)}
    older = {**delivered, "project": "old", "digest": "0"}  # the user deleted it, and its name was free
    write_json(job / "job.json", {"id": job.name, "uid": "k7m2xq", "project": "app1", "agent": {"id": "me"},
                                  "history": [older, delivered]})

    def check(*args, code):
        assert wf.main(["qa", str(video), *args]) == code
        report = json.loads((job / "work" / "qa" if "--job" in args else video.parent).joinpath("v.qa.json").read_text())
        return {c["id"]: c for c in report["checks"]}["same_version"], report["project"]

    forgotten, compared = check("--job", "k7m2xq", code=0)
    assert forgotten["status"] == "warn" and f"--project-dir {project.folder}" in forgotten["detail"] and compared is None
    for args in (["--job", "k7m2xq"], []):  # the job is known by the file, too
        same, compared = check(*args, "--project-dir", str(project.folder), code=0)
        assert same["status"] == "pass" and compared == wc.rel(project.folder)
    touch(project.folder / "index.html", b"another colour")
    assert check("--job", "k7m2xq", "--project-dir", str(project.folder), code=1)[0]["status"] == "fail"
    history = json.loads((job / "job.json").read_text())["history"]
    assert [(h["status"], h.get("project")) for h in history if h["event"] == "qa"] == [
        ("pass", None), ("pass", wc.rel(project.folder)), ("fail", wc.rel(project.folder))]


def test_a_name_that_two_jobs_used_is_of_the_last_one(two_projects):
    """The user emptied out/, and the second job started again from v01."""
    name = "out/app1/promo/v01.mp4"
    for uid, at, digest in (("aaaaaa", "2027-01-01T10:00:00", "1"), ("bbbbbb", "2027-01-02T10:00:00", "2"),
                            ("cccccc", "2027-01-01T12:00:00", "3")):
        write_json(two_projects / "jobs" / "app1" / f"20270101-promo-{uid}" / "job.json", {
            "id": f"20270101-promo-{uid}", "uid": uid, "project": "app1",
            "history": [{"at": at, "event": "delivered", "file": name, "project": "film", "digest": digest}]})
    assert qa.delivery_of(two_projects / name)["digest"] == "2"
    assert qa.delivery_of(two_projects / "out" / "other.mp4") == {}


def test_the_differences_of_a_delivery_of_another_agent_are_not_written(project, two_projects, good_video, monkeypatch, capsys):
    monkeypatch.setenv("WF_AGENT_ID", "other")
    job = two_projects / "jobs" / "app1" / "20261217-promo-k7m2xq"
    video = touch(two_projects / "out" / "app1" / "promo" / "v.mp4")
    write_json(job / "job.json", {"id": job.name, "uid": "k7m2xq", "project": "app1", "agent": {"id": "me"},
                                  "history": [{"event": "delivered", "file": "out/app1/promo/v.mp4"}]})
    project.gap = 50.0
    assert wf.main(["qa", str(video), "--project-dir", str(project.folder)]) == 1
    assert "report not written" in capsys.readouterr().out
    assert [p.name for p in video.parent.iterdir()] == ["v.mp4"]
