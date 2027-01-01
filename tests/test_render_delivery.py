"""Tests for the resolution-ladder render runner and the delivery encode (no ffmpeg needed)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import delivery
import render
import wf_common as wc

CONFIG = wc.deep_merge(wc.DEFAULT_CONFIG, {})


# ---------------------------------------------------------------------------- plan


def test_plan_targets_ladder_and_preview():
    names = [t["name"] for t in render.plan_targets(CONFIG)]
    assert names == ["4k", "2k", "1080p"]
    assert all(t["fps"] == 30 for t in render.plan_targets(CONFIG))
    assert [t["name"] for t in render.plan_targets(CONFIG, max_rung="2k")] == ["2k", "1080p"]
    prev = render.plan_targets(CONFIG, preview=True)
    assert prev == [{"name": "preview", "width": 540, "height": 960, "fps": 30, "preview": True}]


# ------------------------------------------------------------------------ commands


T4K = {"name": "4k", "width": 2160, "height": 3840, "fps": 30, "preview": False}


def test_ffmpeg_skill_cmd_uses_same_python_and_edit_copy(tmp_path):
    cmd = render.build_engine_cmd("ffmpeg-skill", T4K, tmp_path / "o.mp4", edit_copy=tmp_path / "e.json",
                                  python="/usr/bin/python3")
    assert cmd[0] == "/usr/bin/python3" and cmd[1].endswith("render.py")
    assert str(tmp_path / "e.json") in cmd and "--out" in cmd and str(tmp_path / "o.mp4") in cmd


def test_remotion_cmd_scales_from_1080_canvas(tmp_path):
    cmd = render.build_engine_cmd("remotion", T4K, tmp_path / "o.mp4", composition="Main", canvas_width=1080)
    assert cmd[:3] == ["npx", "remotion", "render"]
    assert "Main" in cmd and cmd[cmd.index("--scale") + 1] == "2"
    with pytest.raises(wc.WorkflowError):
        render.build_engine_cmd("remotion", T4K, tmp_path / "o.mp4")


def test_template_cmd_fills_placeholders_per_token(tmp_path):
    out = tmp_path / "my out.mp4"
    cmd = render.build_engine_cmd("custom", T4K, out,
                                  template="npx hyperframes render --width {width} --height {height} "
                                           "--fps {fps} -o {output} --scale {scale}", canvas_width=1080)
    assert cmd == ["npx", "hyperframes", "render", "--width", "2160", "--height", "3840", "--fps", "30",
                   "-o", str(out), "--scale", "2"]
    with pytest.raises(wc.WorkflowError):
        render.build_engine_cmd("hyperframes", T4K, out)
    with pytest.raises(wc.WorkflowError):
        render.build_engine_cmd("custom", T4K, out, template="run {nope}")


def test_prepare_edit_copy_absolutizes_paths_and_sets_output(tmp_path):
    edit = {"output": {"path": "render/final.mp4", "width": 1080, "height": 1920, "fps": 30, "lufs": -14},
            "sources": {"A": "raw/a.mp4", "B": "/abs/b.mp4"}, "words": {"A": "work/a.words.json"},
            "overlays": [{"file": "assets/x.png"}], "sfx": [{"file": "sfx/pop.wav"}],
            "music": {"file": "music/bed.mp3"}, "fonts_dir": "fonts"}
    out = tmp_path / "renders" / "clip_4k.mp4"
    copy = render.prepare_edit_copy(edit, tmp_path, T4K, out)
    assert copy["output"] == {"path": str(out), "width": 2160, "height": 3840, "fps": 30, "lufs": -14}
    assert copy["sources"] == {"A": str(tmp_path / "raw/a.mp4"), "B": "/abs/b.mp4"}
    assert copy["words"]["A"] == str(tmp_path / "work/a.words.json")
    assert copy["overlays"][0]["file"] == str(tmp_path / "assets/x.png")
    assert copy["sfx"][0]["file"] == str(tmp_path / "sfx/pop.wav")
    assert copy["music"]["file"] == str(tmp_path / "music/bed.mp3")
    assert copy["fonts_dir"] == str(tmp_path / "fonts")
    assert edit["sources"]["A"] == "raw/a.mp4"  # original untouched


# --------------------------------------------------------------------- ladder runs


class FakeEnv:
    """Runner/prober/disk fakes: rungs listed in ``fail`` crash, others write a file."""

    def __init__(self, fail=(), wrong_size=(), disk_gb=100.0, timeout=()):
        self.fail, self.wrong_size, self.timeout = set(fail), set(wrong_size), set(timeout)
        self.disk_gb = disk_gb
        self.calls: list[list[str]] = []

    def runner(self, cmd, timeout=None, cwd=None):
        self.calls.append(cmd)
        out = Path(cmd[-1])
        rung = out.stem.rsplit("_", 1)[-1]
        if rung in self.timeout:
            raise subprocess.TimeoutExpired(cmd, timeout)
        if rung in self.fail:
            return SimpleNamespace(returncode=1, stderr="Killed (out of memory)")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"video")
        return SimpleNamespace(returncode=0, stderr="")

    def prober(self, path):
        rung = Path(path).stem.rsplit("_", 1)[-1]
        sizes = {"4k": (2160, 3840), "2k": (1440, 2560), "1080p": (1080, 1920)}
        w, h = sizes[rung]
        if rung in self.wrong_size:
            w, h = 1080, 1080
        return {"width": w, "height": h, "duration": 3.0}

    def disk_free(self, path):
        return self.disk_gb


def _run(env, tmp_path, targets=None):
    targets = targets or render.plan_targets(CONFIG)

    def attempt(t):
        out = tmp_path / f"clip_{t['name']}.mp4"
        return render.attempt_rung(t, ["engine", str(out)], out, env, CONFIG)

    return render.run_ladder(targets, attempt)


def test_ladder_picks_highest_rung_that_renders(tmp_path):
    env = FakeEnv()
    target, attempts = _run(env, tmp_path)
    assert target["name"] == "4k" and len(attempts) == 1 and attempts[0]["ok"]


def test_template_gets_the_hyperframes_preset_of_every_rung():
    targets = [*render.plan_targets(CONFIG), *render.plan_targets(CONFIG, preview=True)]
    template = "hyperframes render --resolution {resolution} --output {output}"
    asked = [render.build_engine_cmd("hyperframes", t, Path("o.mp4"), template=template)[3] for t in targets]
    assert asked == ["portrait-4k", "portrait-1440p", "portrait", "portrait"]


def test_preview_may_come_bigger_than_asked_in_the_same_shape(tmp_path):
    def accepted(target, width, height):
        env = FakeEnv()
        env.prober = lambda path: {"width": width, "height": height, "duration": 3.0}
        out = tmp_path / "clip_any.mp4"
        return render.attempt_rung(target, ["engine", str(out)], out, env, CONFIG)["ok"]

    preview = render.plan_targets(CONFIG, preview=True)[0]  # 540x960; HyperFrames renders at 1080x1920
    assert accepted(preview, 540, 960) and accepted(preview, 1080, 1920)
    assert accepted({**preview, "width": 480, "height": 854}, 1080, 1920)  # 9:16 rounded to even numbers
    assert not accepted(preview, 270, 480) and not accepted(preview, 1080, 1080)
    full_hd = render.plan_targets(CONFIG, max_rung="1080p")[0]
    assert accepted(full_hd, 1080, 1920) and not accepted(full_hd, 2160, 3840)  # a final render stays exact


def test_ladder_steps_down_on_failure_timeout_and_wrong_size(tmp_path):
    env = FakeEnv(fail={"4k"})
    target, attempts = _run(env, tmp_path)
    assert target["name"] == "2k"
    assert [a["ok"] for a in attempts] == [False, True]
    assert "out of memory" in attempts[0]["reason"]

    target, attempts = _run(FakeEnv(timeout={"4k"}, wrong_size={"2k"}), tmp_path / "b")
    assert target["name"] == "1080p"
    assert "timeout" in attempts[0]["reason"] and "dimension" in attempts[1]["reason"]


def test_ladder_never_goes_below_1080p_and_reports_all_failures(tmp_path):
    env = FakeEnv(fail={"4k", "2k", "1080p"})
    target, attempts = _run(env, tmp_path)
    assert target is None and len(attempts) == 3
    assert all(Path(c[-1]).stem.rsplit("_", 1)[-1] in {"4k", "2k", "1080p"} for c in env.calls)


def test_low_disk_skips_rung_without_running(tmp_path):
    env = FakeEnv(disk_gb=1.0)
    target, attempts = _run(env, tmp_path)
    assert target is None and env.calls == []
    assert "disk" in attempts[0]["reason"]


def test_unverifiable_output_is_accepted_but_flagged(tmp_path):
    env = FakeEnv()
    env.prober = lambda p: None
    target, attempts = _run(env, tmp_path)
    assert target["name"] == "4k" and attempts[0]["verified"] is False


# ------------------------------------------------------------------------ delivery


def test_delivery_cmd_contents():
    cmd = delivery.build_delivery_cmd("ffmpeg", "src.mp4", "dst.mp4", 2160, 3840, CONFIG,
                                      src_info={"width": 1080, "height": 1920, "video_codec": "h264"})
    joined = " ".join(cmd)
    assert "drawtext" not in joined and "overlay" not in joined and "movie=" not in joined
    assert cmd[cmd.index("-map_metadata") + 1] == "-1"
    assert "+faststart" in joined
    assert "scale=2160:3840:flags=lanczos" in joined
    assert cmd[cmd.index("-c:v") + 1] == "libx264" and cmd[cmd.index("-profile:v") + 1] == "high"
    assert cmd[cmd.index("-crf") + 1] == "16" and cmd[cmd.index("-pix_fmt") + 1] == "yuv420p"
    assert cmd[cmd.index("-b:a") + 1] == "320k" and cmd[cmd.index("-ar") + 1] == "48000"
    assert cmd[cmd.index("-colorspace") + 1] == "bt709"
    assert "-n" in cmd and "-y" not in cmd and cmd[-1] == "dst.mp4"


def test_delivery_cmd_skips_scaling_when_size_matches():
    cmd = delivery.build_delivery_cmd("ffmpeg", "s.mp4", "d.mp4", 1080, 1920, CONFIG,
                                      src_info={"width": 1080, "height": 1920})
    assert "lanczos" not in " ".join(cmd)


def test_delivery_preview_uses_preview_quality():
    cmd = delivery.build_delivery_cmd("ffmpeg", "s.mp4", "d.mp4", 540, 960, CONFIG, preview=True)
    assert cmd[cmd.index("-crf") + 1] == "28" and cmd[cmd.index("-preset") + 1] == "veryfast"
