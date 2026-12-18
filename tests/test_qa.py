"""Tests for QA rules: format checks, loudness tolerance and the watermark guard."""

from __future__ import annotations

from pathlib import Path

import pytest

import qa
import wf_common as wc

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
