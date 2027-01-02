"""Tests for the resolution-ladder render runner and the delivery encode (no ffmpeg needed)."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import delivery
import hyperframes
import render
import wf
import wf_common as wc
from conftest import touch, write_json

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


@pytest.mark.parametrize("engine, page, option, is_film", [
    ("hyperframes", "index.html", "--quality=delivery", True), ("custom", "index.html", "", False),
    ("hyperframes", "intro.html", "", False), ("hyperframes", "index.html", "--variables-file=v.json", False)])
def test_a_hyperframes_film_keeps_its_version_and_is_compared_with_it(two_projects, monkeypatch, capsys,
                                                                      engine, page, option, is_film):
    write_json(two_projects / "workflow.config.json", {"render": {"min_free_disk_gb": 0}})
    for tool in ("find_ffmpeg", "find_ffprobe"):
        monkeypatch.setattr(wc, tool, lambda: None)
    monkeypatch.setenv("WF_AGENT_ID", "me")
    film = touch(two_projects / "my film" / page, b"version 1").parent
    assert wf.main(["new", "--project", "app1", "--edit", "promo"]) == 0
    capsys.readouterr()
    version = {"project": "my film", "digest": hyperframes.digest(film)} if is_film else {}
    changes_it = f"import sys; open(sys.argv[2], 'w').write('x'); open({page!r}, 'w').write('version 2')"  # while it renders
    write = shlex.join([sys.executable, "-c", changes_it, "render", "{output}"]) + " " + option
    assert wf.main(["render", "promo", "--engine", engine, "--project-dir", str(film), "--cmd", write]) == 0
    (step,) = [line for line in capsys.readouterr().out.splitlines() if line.startswith("Next: ")]
    args = wf.build_parser().parse_args(shlex.split(step)[3:])
    assert args.project_dir == (film if is_film else None)
    assert args.video.suffix == ".mp4" and args.job
    (job,) = wc.list_job_dirs()
    (delivered,) = [h for h in json.loads((job / "job.json").read_text())["history"] if h["event"] == "delivered"]
    assert {key: delivered[key] for key in ("project", "digest") if key in delivered} == version


@pytest.mark.parametrize("command, whole", [
    ("npx hyperframes render . -o {output} --fps {fps}", True),
    ("node cli.js render\n  -o {output} --quality draft", True),
    ("sh -c 'npx hyperframes render -o {output}'", True),
    ("sh -c 'cd film && npx hyperframes render -o {output}'", True),
    *((f"npx hyperframes render -o {{output}} {option} x", False) for option in
      ("-c", "--composition", "--variables", "--variables-file", "--batch", "--start", "--end")),
    ("npx hyperframes render\n  --start 2 -o {output}", False),
    ("sh -c 'npx hyperframes render -o a.mp4 && ffmpeg -i a.mp4 -vf tmix=5 {output}'", False),
    ("sh -c 'npx hyperframes render -o {output} && blur {output}'", False),
    ("python3 my_render.py {output}", False),
])
def test_only_a_whole_film_with_nothing_added_is_compared_with_its_project(tmp_path, command, whole):
    film = touch(tmp_path / "index.html").parent
    args = SimpleNamespace(engine="hyperframes", project_dir=film, template=command)
    assert render.film_of(args) == (film if whole else None)


def test_a_project_that_cannot_be_read_does_not_stop_its_render(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(hyperframes, "digest", lambda film: (_ for _ in ()).throw(PermissionError(13, "denied")))
    assert render.version_of(tmp_path) == {"project": wc.rel(tmp_path)} and "denied" in capsys.readouterr().err
    assert render.version_of(None) == {}
