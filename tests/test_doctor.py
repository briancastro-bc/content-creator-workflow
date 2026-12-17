"""Tests for doctor's pure capability parsing and ladder estimate."""

from __future__ import annotations

import doctor

RUNGS = [{"name": "4k"}, {"name": "2k"}, {"name": "1080p"}]


def test_parse_ffmpeg_caps():
    encoders = " V....D libx264              libx264 H.264\n V....D h264_nvenc   NVIDIA\n A....D aac   AAC\n"
    filters = " ... ass               V->V       Render ASS subtitles\n ... ebur128  A->N  EBU R128\n"
    caps = doctor.parse_ffmpeg_caps(encoders, filters, "ffmpeg version 7.1 Copyright (c) 2000")
    assert caps["libx264"] and caps["aac"] and caps["libass"] and caps["ebur128"]
    assert not caps["libx265"]
    assert caps["hw_encoders"] == ["h264_nvenc"]
    assert caps["version"] == "7.1"


def test_estimate_rung():
    assert doctor.estimate_rung({"ffmpeg": None}, RUNGS, 5)["rung"] is None
    base = {"ffmpeg": "/x", "libx264": True, "disk_free_gb": 100}
    assert doctor.estimate_rung({**base, "ram_gb": 15}, RUNGS, 5)["rung"] == "4k"
    assert doctor.estimate_rung({**base, "ram_gb": 8}, RUNGS, 5)["rung"] == "2k"
    assert doctor.estimate_rung({**base, "ram_gb": 4}, RUNGS, 5)["rung"] == "1080p"
    assert doctor.estimate_rung({**base, "ram_gb": 15, "disk_free_gb": 1}, RUNGS, 5)["rung"] is None
