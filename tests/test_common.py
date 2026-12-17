"""Tests for the shared core helpers in scripts/wf_common.py."""

from __future__ import annotations

import json

import pytest

import wf_common as wc


def test_deep_merge_overrides_nested_values_without_mutating_inputs():
    base = {"canvas": {"width": 1080, "fps": 30}, "list": [1, 2]}
    override = {"canvas": {"fps": 60}, "list": [3]}
    merged = wc.deep_merge(base, override)
    assert merged == {"canvas": {"width": 1080, "fps": 60}, "list": [3]}
    assert base["canvas"]["fps"] == 30


def test_load_config_merges_file_over_defaults(tmp_path):
    cfg_path = tmp_path / "workflow.config.json"
    cfg_path.write_text(json.dumps({"canvas": {"fps": 60}, "render": {"timeout_seconds": 10}}))
    cfg = wc.load_config(cfg_path)
    assert cfg["canvas"]["fps"] == 60
    assert cfg["canvas"]["width"] == 1080  # default kept
    assert cfg["render"]["timeout_seconds"] == 10
    assert cfg["watermark"]["allowed"] is False


def test_load_config_missing_file_returns_defaults(tmp_path):
    cfg = wc.load_config(tmp_path / "nope.json")
    assert cfg == wc.DEFAULT_CONFIG
    assert cfg is not wc.DEFAULT_CONFIG


def test_load_config_never_allows_watermarks(tmp_path):
    cfg_path = tmp_path / "c.json"
    cfg_path.write_text(json.dumps({"watermark": {"allowed": True}}))
    assert wc.load_config(cfg_path)["watermark"]["allowed"] is False


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Prueba Ñandú", "prueba-nandu"),
        ("¿Sabías qué? Datos  curiosos!!", "sabias-que-datos-curiosos"),
        ("Canción del Año — 2026", "cancion-del-ano-2026"),
        ("   ", "video"),
        ("pingüino_feliz", "pinguino-feliz"),
    ],
)
def test_slugify_strips_accents_and_punctuation(text, expected):
    assert wc.slugify(text) == expected


def test_slugify_respects_max_len():
    assert len(wc.slugify("a" * 200, max_len=20)) <= 20


def test_next_version_starts_at_v01_and_never_reuses(tmp_path):
    assert wc.next_version(tmp_path, "clip") == "v01"
    (tmp_path / "clip_v01_2160x3840.mp4").write_bytes(b"x")
    (tmp_path / "clip_v03_preview.mp4").write_bytes(b"x")
    (tmp_path / "other_v09_1080x1920.mp4").write_bytes(b"x")
    assert wc.next_version(tmp_path, "clip") == "v04"


def test_next_version_missing_dir(tmp_path):
    assert wc.next_version(tmp_path / "missing", "clip") == "v01"


def test_output_name_formats_resolution_and_suffix():
    assert wc.output_name("clip", "v01", 2160, 3840) == "clip_v01_2160x3840.mp4"
    assert wc.output_name("clip", "v02", 1080, 1920, suffix="_alt") == "clip_v02_1080x1920_alt.mp4"


def test_unique_path_appends_version_instead_of_overwriting(tmp_path):
    p = tmp_path / "whoosh.wav"
    assert wc.unique_path(p) == p
    p.write_bytes(b"x")
    assert wc.unique_path(p).name == "whoosh_v02.wav"
    (tmp_path / "whoosh_v02.wav").write_bytes(b"x")
    assert wc.unique_path(p).name == "whoosh_v03.wav"


CFG = {
    "resolution_ladder": [
        {"name": "1080p", "width": 1080, "height": 1920},
        {"name": "4k", "width": 2160, "height": 3840},
        {"name": "2k", "width": 1440, "height": 2560},
    ]
}


def test_ladder_orders_highest_first():
    assert [r["name"] for r in wc.ladder(CFG)] == ["4k", "2k", "1080p"]


def test_ladder_max_and_min_rung():
    assert [r["name"] for r in wc.ladder(CFG, max_rung="2k")] == ["2k", "1080p"]
    assert [r["name"] for r in wc.ladder(CFG, min_rung="2k")] == ["4k", "2k"]
    assert [r["name"] for r in wc.ladder(CFG, max_rung="2k", min_rung="2k")] == ["2k"]


def test_ladder_drops_rungs_below_1080p():
    cfg = {"resolution_ladder": CFG["resolution_ladder"] + [{"name": "720p", "width": 720, "height": 1280}]}
    assert [r["name"] for r in wc.ladder(cfg)] == ["4k", "2k", "1080p"]
    with pytest.raises(ValueError):
        wc.ladder(cfg, min_rung="720p")


def test_ladder_rejects_unknown_or_inverted_rungs():
    with pytest.raises(ValueError):
        wc.ladder(CFG, max_rung="8k")
    with pytest.raises(ValueError):
        wc.ladder(CFG, max_rung="1080p", min_rung="4k")


def test_parse_ffprobe_json_detects_rotation_vfr_hdr_audio():
    data = {
        "format": {"duration": "12.5", "tags": {"encoder": "Lavf"}},
        "streams": [
            {"codec_type": "video", "codec_name": "hevc", "width": 3840, "height": 2160,
             "r_frame_rate": "30/1", "avg_frame_rate": "2997/100", "pix_fmt": "yuv420p10le",
             "color_transfer": "arib-std-b67", "side_data_list": [{"rotation": -90}]},
            {"codec_type": "audio", "codec_name": "aac", "sample_rate": "44100", "channels": 2},
        ],
    }
    info = wc.parse_ffprobe_json(data)
    assert info["duration"] == 12.5
    assert (info["width"], info["height"]) == (2160, 3840)  # rotation applied
    assert info["rotation"] == -90
    assert info["vfr"] is True
    assert info["hdr"] is True
    assert info["has_audio"] and info["sample_rate"] == 44100
    assert info["tags"]["encoder"] == "Lavf"


def test_parse_ffmpeg_stderr_fallback():
    text = (
        "Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'a.mp4':\n"
        "  Metadata:\n    encoder         : CapCut\n"
        "  Duration: 00:00:31.50, start: 0.000000, bitrate: 1000 kb/s\n"
        "  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(tv, bt709, progressive), "
        "1920x1080 [SAR 1:1 DAR 16:9], 900 kb/s, 29.97 fps, 30 tbr, 90k tbn (default)\n"
        "  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, stereo, fltp, 128 kb/s\n"
    )
    info = wc.parse_ffmpeg_stderr(text)
    assert info["duration"] == 31.5
    assert (info["width"], info["height"]) == (1920, 1080)
    assert info["video_codec"] == "h264"
    assert info["pix_fmt"] == "yuv420p"
    assert info["fps"] == 29.97
    assert info["vfr"] is True
    assert info["has_audio"] and info["sample_rate"] == 48000
    assert info["tags"]["encoder"] == "CapCut"


def test_save_job_is_atomic_and_roundtrips(tmp_path):
    job = tmp_path / "20261217-clip"
    job.mkdir()
    wc.save_job(job, {"id": "x", "history": []})
    assert wc.load_job(job)["id"] == "x"
    assert not list(job.glob("*.tmp"))


def test_resolve_job_by_name_suffix_and_path(tmp_path):
    jobs = tmp_path / "jobs"
    (jobs / "20261217-clip").mkdir(parents=True)
    (jobs / "20261217-clip" / "job.json").write_text("{}")
    assert wc.resolve_job("20261217-clip", jobs) == jobs / "20261217-clip"
    assert wc.resolve_job("clip", jobs) == jobs / "20261217-clip"
    assert wc.resolve_job(str(jobs / "20261217-clip"), jobs) == jobs / "20261217-clip"
    with pytest.raises(wc.WorkflowError):
        wc.resolve_job("missing", jobs)


def test_contact_sheet_cmd_has_tile_and_optional_safe_zone():
    cmd = wc.contact_sheet_cmd("ffmpeg", "in.mp4", "out.jpg", duration=10.0, cols=4, rows=3)
    graph = cmd[cmd.index("-vf") + 1]
    assert "tile=4x3" in graph and "drawbox" not in graph
    zone = {"reference_width": 1080, "reference_height": 1920, "top": 250, "bottom": 480, "left": 60, "right": 140}
    cmd = wc.contact_sheet_cmd("ffmpeg", "in.mp4", "out.jpg", duration=10.0, safe_zone=zone)
    assert "drawbox" in cmd[cmd.index("-vf") + 1]
    assert cmd[-1] == "out.jpg" and "-n" in cmd
