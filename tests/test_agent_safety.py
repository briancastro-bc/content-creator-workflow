"""Gaps between agents found by the independent verification of multi-agent-jobs (D1–D7)."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

import delivery
import fetch
import locks
import new_job
import projects
import questions
import wf
import wf_common as wc
from conftest import SCRIPTS, cli, spawn, touch, wait_for, write_json

NO_FFMPEG = "wc.find_ffmpeg = lambda: None; wc.find_ffprobe = lambda: None\n"
posix = pytest.mark.skipif(os.name == "nt", reason="POSIX process groups and inherited locks")


@pytest.fixture
def ws_root(two_projects, monkeypatch):
    """One render slot, no free-disk requirement, a machine without ffmpeg, agent-0 in the test process."""
    write_json(two_projects / "workflow.config.json",
               {"render": {"min_free_disk_gb": 0}, "parallel": {"max_renders": 1}})
    monkeypatch.setattr(wc, "find_ffmpeg", lambda: None)
    monkeypatch.setattr(wc, "find_ffprobe", lambda: None)
    monkeypatch.setenv("WF_AGENT_ID", "agent-0")
    return two_projects


@pytest.fixture
def job(ws_root):
    assert wf.main(["new", "--project", "app1", "--edit", "promo"]) == 0
    (path,) = wc.list_job_dirs(ws_root / "jobs")
    return path


def _close(job_path, **changes):
    wc.save_job(job_path, {**wc.load_job(job_path), "status": "delivered", **changes})


def _tree(root):
    """Every file of the workspace with its content, except the lock files."""
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file() and ".wf" not in p.parts}


def _engine(tmp_path, name: str, script: str) -> str:
    path = tmp_path / f"{name}.py"
    path.write_text("import os, sys, time\nfrom pathlib import Path\nout = Path(sys.argv[1])\n"
                    "def mark(path):\n Path(path + '.tmp').write_text(str(os.getpid()))\n"
                    " os.replace(path + '.tmp', path)\n"
                    + script)
    return f"{sys.executable} {path} {{output}}"


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    stat = Path(f"/proc/{pid}/stat")  # a zombie waiting for init is dead
    return not (stat.exists() and stat.read_text().rsplit(")", 1)[1].split()[0] == "Z")


def _kill(*pids: int) -> None:
    for pid in pids:
        if _alive(pid):
            os.kill(pid, signal.SIGKILL)


# -------------------------------------------------------------- D1: engines of interrupted renders


@posix
def test_orphaned_engine_keeps_the_job_busy_and_never_reaches_a_later_delivery(job, ws_root, tmp_path, capsys):
    started, finish = tmp_path / "started", tmp_path / "finish"
    stale = _engine(tmp_path, "stale", f"mark({str(started)!r})\n"
                                       f"while not Path({str(finish)!r}).exists(): time.sleep(0.005)\n"
                                       "out.write_bytes(b'STALE')\n")
    fresh = _engine(tmp_path, "fresh", "out.write_bytes(b'FRESH')\n")
    ref = wc.job_ref(job)
    proc = spawn(NO_FFMPEG + cli("render", ref, "--engine", "custom", "--cmd", stale), tmp_path / "r", tmp_path)
    try:
        wait_for(lambda: started.exists() or proc.poll() is not None, "engine")
        proc.kill()
        proc.communicate()
        assert _alive(int(started.read_text()))  # nothing could stop it
        capsys.readouterr()
        assert wf.main(["render", ref, "--engine", "custom", "--cmd", fresh]) == 3
        assert "engine of an interrupted render may still be running" in capsys.readouterr().err
        with locks._hold([locks.lock_path("render-slot-1")], "probe", 0) as slot:
            assert slot is None  # its slot is taken as well
        finish.touch()
        wait_for(lambda: locks.operation_holder(job) is None, "the engine to exit")
    finally:
        finish.touch()
        if proc.poll() is None:
            proc.kill()
            proc.communicate()
        if started.exists():
            wait_for(lambda: not _alive(int(started.read_text())), "the engine to exit")
    assert wf.main(["render", ref, "--engine", "custom", "--cmd", fresh]) == 0
    (delivered,) = (ws_root / "out" / "app1" / "promo").iterdir()
    assert delivered.read_bytes() == b"FRESH"
    outputs = sorted(p.read_bytes() for p in (job / "renders").glob("*.mp4"))
    assert outputs == [b"FRESH", b"STALE"]


def test_every_attempt_renders_to_its_own_file(job, ws_root):
    """Even an engine that nothing can see any more must not share a path with a later attempt."""
    assert wf.main(["render", wc.job_ref(job), "--engine", "custom", "--cmd", "false {output}"]) == 1
    assert wf.main(["render", wc.job_ref(job), "--engine", "custom", "--cmd", "false {output}"]) == 1
    outputs = [h["output"] for h in wc.load_job(job)["history"] if h["event"] == "render_attempt"]
    assert len(outputs) == 6 and len(set(outputs)) == 6


@posix
@pytest.mark.parametrize("sig, code", [(signal.SIGTERM, 143), (signal.SIGHUP, 129)])
def test_terminated_render_leaves_no_grandchild(job, tmp_path, sig, code):
    started = tmp_path / "started"
    engine = _engine(tmp_path, "slow", f"mark({str(started)!r})\ntime.sleep(60)\n")
    proc = subprocess.Popen([sys.executable, str(SCRIPTS / "wf.py"), "render", wc.job_ref(job), "--engine", "custom",
                             "--cmd", f'sh -c "{engine}; true"'],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        wait_for(lambda: started.exists() or proc.poll() is not None, "engine")
        proc.send_signal(sig)
        _, err = proc.communicate(timeout=30)
        assert proc.returncode == code, err
        wait_for(lambda: not _alive(int(started.read_text())), "the engine to be stopped", timeout=2)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()
        if started.exists():
            _kill(int(started.read_text()))
    assert wc.load_job(job)["status"] == "render_failed" and locks.operation_holder(job) is None


@posix
@pytest.mark.parametrize("trap", ["", "trap '' TERM; "])
def test_timeout_stops_the_whole_process_group(tmp_path, monkeypatch, trap):
    monkeypatch.setattr(wc, "STOP_GRACE", 0.2)
    pids = tmp_path / "pids"
    script = f"{trap}sleep 60 & echo $! > {pids}; wait; sleep 60; true"
    with pytest.raises(subprocess.TimeoutExpired):
        wc.run(["sh", "-c", script], timeout=0.5)
    pid = int(pids.read_text())
    try:
        wait_for(lambda: not _alive(pid), "the grandchild to be stopped", timeout=2)
    finally:
        _kill(pid)


@posix
def test_second_signal_during_the_grace_period_still_kills_the_group(tmp_path, monkeypatch):
    from types import SimpleNamespace

    def interrupted(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(wc, "time", SimpleNamespace(monotonic=lambda: 0.0, sleep=interrupted))
    pids = tmp_path / "pids"
    with pytest.raises(KeyboardInterrupt):
        wc.run(["sh", "-c", f"trap '' TERM; sleep 60 & echo $! > {pids}; wait; true"], timeout=0.5)
    pid = int(pids.read_text())
    try:
        wait_for(lambda: not _alive(pid), "the grandchild to be stopped", timeout=2)
    finally:
        _kill(pid)


@posix
def test_delivery_encode_also_holds_the_locks(job, tmp_path, monkeypatch):
    from types import SimpleNamespace

    seen = []
    monkeypatch.setattr(wc, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(wc, "run", lambda cmd, timeout=None, pass_fds=(), **kw: seen.append(tuple(pass_fds))
                        or SimpleNamespace(returncode=0, stderr=""))
    with locks.job_operation(job, "render"), locks.render_slot(1):
        delivery.encode_delivery(touch(tmp_path / "s.mp4"), tmp_path / "d.mp4", 1080, 1920, wc.DEFAULT_CONFIG)
    assert len(seen) == 1 and len(seen[0]) == 2 and locks.held_fds() == ()


# ------------------------------------------------------------------------ D2: skipped ownership


@pytest.mark.parametrize("mode", ["answer", "add"])
def test_another_agent_cannot_write_questions(job, ws_root, tmp_path, monkeypatch, capsys, mode):
    question = {"id": "x", "header": "X", "question": "?", "options": [], "multi_select": False,
                "allow_free_text": True, "required": True}
    extra = ["--answer", "preset=2"] if mode == "answer" else ["--add", str(write_json(tmp_path / "q.json", question))]
    argv = ["questions", "app1/promo", *extra]
    before = _tree(ws_root)
    assert wf.main(["--agent", "agent-1", *argv]) == 3
    assert "agent-0" in capsys.readouterr().err and _tree(ws_root) == before
    monkeypatch.delenv("WF_AGENT_ID")
    assert wf.main(argv) == 0  # the user, in a terminal
    assert wc.job_ref(job) in capsys.readouterr().out
    assert _tree(ws_root) != before


def test_interactive_answers_stay_open_to_everybody_and_name_the_job(job, monkeypatch, capsys):
    monkeypatch.setenv("WF_AGENT_ID", "agent-1")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    ask = questions.ask_interactively
    monkeypatch.setattr(questions, "ask_interactively", lambda path: ask(path, lambda _prompt: "1"))
    assert wf.main(["questions", "app1/promo"]) == 0
    assert wc.job_ref(job) in capsys.readouterr().out
    assert wc.load_job(job)["brief"]["preset"]


@pytest.mark.parametrize("command", [
    ["fonts", "--project", "app1", "--css", "{job}/work/new/fonts.css"], ["fonts", "--flat", "{job}/work/fonts"],
    ["fonts", "--fonts-dir", "{job}/assets"], ["sfx", "--name", "pop", "--out-dir", "{job}/assets"],
    ["sync-agents", "--target", "{job}/notes.md"]])
def test_free_output_paths_respect_the_owner_of_the_job(job, ws_root, command, monkeypatch, capsys):
    argv = [a.format(job=job) for a in command]
    before = _tree(ws_root)
    assert wf.main(["--agent", "agent-1", *argv]) == 3
    assert "agent-0" in capsys.readouterr().err and _tree(ws_root) == before
    monkeypatch.chdir(job)  # relative paths too
    assert wf.main(["--agent", "agent-1", *(a.replace(str(job), ".") for a in argv)]) == 3
    assert _tree(ws_root) == before
    if command[0] == "fonts":
        assert wf.main(["--agent", "agent-0", *argv]) == 0


def test_free_output_paths_outside_jobs_stay_free(job, tmp_path):
    assert wf.main(["--agent", "agent-1", "fonts", "--css", str(tmp_path / "web" / "fonts.css")]) == 0


def test_qa_without_job_writes_nothing_next_to_a_foreign_deliverable(job, ws_root, tmp_path, capsys):
    assert wf.main(["render", wc.job_ref(job), "--engine", "custom", "--cmd",
                    _engine(tmp_path, "e", "out.write_bytes(b'v')\n")]) == 0
    (video,) = (ws_root / "out" / "app1" / "promo").iterdir()
    before = _tree(ws_root)
    capsys.readouterr()
    assert wf.main(["--agent", "agent-1", "qa", str(video)]) == 2  # incomplete without ffmpeg, like any other
    out = capsys.readouterr().out
    assert "[" in out and "agent-0" in out and "not written" in out and _tree(ws_root) == before
    assert wf.main(["--agent", "agent-0", "qa", str(video)]) == 2
    assert video.with_name(f"{video.stem}.qa.json").is_file()


# ------------------------------------------------------------------ D3: one `new`, distinct edits


def _edits(root):
    return sorted(wc.load_job(p)["edit"] for p in wc.list_job_dirs(root / "jobs"))


def test_repeated_edit_option_creates_one_job(ws_root):
    assert wf.main(["new", "--project", "app1", "--edit", "promo", "--edit", "promo", "--edit", "in/app1/promo"]) == 0
    assert _edits(ws_root) == ["promo"]


def test_each_gives_distinct_ids_to_files_with_the_same_name(ws_root, capsys):
    touch(ws_root / "in" / "app1" / "c.mov")  # next to c.mp4 and d.mov
    assert wf.main(["new", "--project", "app1", "--each"]) == 0
    assert _edits(ws_root) == ["c-mov", "c-mp4", "d"]
    for argv in (["--each"], ["--inputs", "in/app1/c.mp4"]):
        assert wf.main(["new", "--project", "app1", *argv]) == 2, argv
    assert _edits(ws_root) == ["c-mov", "c-mp4", "d"]
    assert projects.discover()["projects"]["app1"]["pending_inputs"] == \
        ["in/app1/promo/a.mp4", "in/app1/promo/b.mp4"]
    assert wf.main(["new", "--project", "app1", "--inputs", "in/app1/c.mp4", "--variant", "B"]) == 0
    assert "c-mp4-b" in _edits(ws_root)


def test_a_file_whose_id_changed_is_still_recognised(ws_root):
    """c.mp4 was edited as `c` before c.mov arrived: its active job must still be found."""
    assert wf.main(["new", "--project", "app1", "--inputs", "in/app1/c.mp4"]) == 0
    touch(ws_root / "in" / "app1" / "c.mov")
    assert wf.main(["new", "--project", "app1", "--inputs", "in/app1/c.mp4"]) == 2
    assert wf.main(["new", "--project", "app1", "--inputs", "in/app1/c.mov"]) == 0
    assert _edits(ws_root) == ["c", "c-mov"]


def test_loose_ids_are_unique_and_do_not_depend_on_the_order():
    loose = ["in/p/clip.mp4", "in/p/clip.mov", "in/p/clip-mp4.mov", "in/p/Clip.mp4", "in/p/promo.mp4", "in/p/x.mp4"]
    ids = new_job.loose_ids({"edits": [{"id": "promo"}], "loose_inputs": loose})
    assert len(set(ids.values())) == len(loose)
    assert ids["in/p/clip.mov"] == "clip-mov" and ids["in/p/promo.mp4"] == "promo-mp4" and ids["in/p/x.mp4"] == "x"
    assert ids == new_job.loose_ids({"edits": [{"id": "promo"}], "loose_inputs": loose[::-1]})


# ------------------------------------------------------------------- D4 + minor: hand-edited files


@pytest.mark.parametrize("bad", ["two", 3, [1], True, None])
def test_parallel_that_is_not_an_object_is_a_clean_error(ws_root, bad):
    write_json(ws_root / "workflow.config.json", {"parallel": bad})
    with pytest.raises(wc.WorkflowError, match="parallel"):
        wc.max_renders()


@pytest.mark.parametrize("value, shown", [("agent-9", "agent-9"), (7, "(invalid)"), (["x"], "(invalid)"),
                                          ({"id": 7}, "(invalid)"), ({}, None), (None, None), ("", None)])
def test_hand_edited_agent_does_not_crash_status(job, value, shown, capsys):
    wc.save_job(job, {**wc.load_job(job), "agent": value})
    capsys.readouterr()
    assert wf.main(["status", "--json"]) == 0
    (summary,) = json.loads(capsys.readouterr().out)["projects"]["app1"]["jobs"]
    assert summary["agent"] == shown
    assert wf.main(["status"]) == 0 and wf.main(["projects"]) == 0 and wf.main(["whoami"]) == 0
    # An unreadable owner is still an owner: nobody claims the job by accident.
    assert wf.main(["ingest", wc.job_ref(job)]) == (3 if shown else 0)


@pytest.mark.parametrize("text", ["{nope", "[1]", "\"x\""])
def test_broken_edit_json_is_a_clean_error_before_queueing(job, text, capsys):
    (job / "edit.json").write_text(text)
    with locks.render_slot(1):  # a render that reached the queue would never come back
        assert wf.main(["render", wc.job_ref(job), "--engine", "ffmpeg-skill"]) == 1
    assert "edit.json" in capsys.readouterr().err
    assert wf.main(["qa", str(job.parents[2] / "in/app1/c.mp4"), "--job", wc.job_ref(job)]) == 1


# ------------------------------------------------------------------------------ D5: closed jobs


@pytest.mark.parametrize("command", [
    ["ingest", "{job}"], ["refs", "--job", "{job}"], ["qa", "{video}", "--job", "{job}"],
    ["fetch", "https://example.invalid/v", "--job", "{job}"], ["questions", "{job}", "--answer", "preset=2"],
    ["questions", "{job}", "--add", "{question}"], ["fonts", "--css", "{path}/fonts.css"],
    ["render", "{job}", "--engine", "custom", "--cmd", "false {output}"]])
@pytest.mark.parametrize("owner", [None, {"id": "agent-0"}])  # closed with release --done / by hand
def test_a_closed_job_is_not_reopened_silently(job, ws_root, tmp_path, command, owner, monkeypatch, capsys):
    monkeypatch.setattr(fetch, "download", lambda *a: pytest.fail("downloaded for a closed job"))
    _close(job, agent=owner)
    question = write_json(tmp_path / "q.json", [])
    argv = [a.format(job=wc.job_ref(job), path=job, video=ws_root / "in/app1/c.mp4", question=question,
                     output="{output}") for a in command]
    before = _tree(ws_root)
    assert wf.main(argv) == 3
    err = capsys.readouterr().err
    assert "closed" in err and f"claim {wc.job_ref(job)}" in err and "user" in err
    monkeypatch.delenv("WF_AGENT_ID")
    assert wf.main(argv) == 3 and _tree(ws_root) == before


@pytest.mark.parametrize("owner", [None, {"id": "agent-0"}])
def test_claim_reopens_a_closed_job(job, owner):
    _close(job, agent=owner)
    assert wf.main(["claim", wc.job_ref(job)]) == 0
    data = wc.load_job(job)
    assert data["status"] == "rendered" and data["agent"]["id"] == "agent-0"
    assert data["history"][-1]["event"] == "reopened"
    assert wf.main(["ingest", wc.job_ref(job)]) == 0
    assert wf.main(["claim", wc.job_ref(job)]) == 0  # an open job of mine: nothing to do
    assert [h["event"] for h in wc.load_job(job)["history"]].count("reopened") == 1


def test_a_closed_job_of_another_agent_still_needs_the_take_over(job):
    _close(job)
    assert wf.main(["--agent", "agent-1", "claim", wc.job_ref(job)]) == 3
    assert wc.load_job(job)["status"] == "delivered"
    assert wf.main(["--agent", "agent-1", "claim", wc.job_ref(job), "--take-over"]) == 0
    assert wc.load_job(job)["status"] == "rendered"


def test_closing_twice_changes_nothing(job, capsys):
    _close(job, agent=None)
    before = (job / "job.json").read_bytes()
    assert wf.main(["release", wc.job_ref(job), "--done"]) == 0
    assert "already closed" in capsys.readouterr().out and (job / "job.json").read_bytes() == before


# ---------------------------------------------------------------------- D6: interrupted creation


def test_interruption_right_after_the_folder_claim_leaves_no_folder(ws_root, monkeypatch):
    def interrupted(*_args, **_kwargs):
        raise SystemExit(143)

    monkeypatch.setattr(wc, "add_history", interrupted)
    with pytest.raises(SystemExit):
        wf.main(["new", "--project", "app1", "--edit", "promo"])
    assert not any((ws_root / "jobs" / "app1").iterdir())


def test_interruption_inside_the_folder_claim_leaves_no_folder(ws_root, monkeypatch):
    real = Path.mkdir

    def mkdir(self, *args, **kwargs):
        real(self, *args, **kwargs)
        if "-promo-" in self.name:
            raise SystemExit(143)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    with pytest.raises(SystemExit):
        wf.main(["new", "--project", "app1", "--edit", "promo"])
    assert not any((ws_root / "jobs" / "app1").iterdir())


# --------------------------------------------------------------------------- D7: queued renders


def test_queued_render_is_shown_as_queued_and_uses_the_latest_edit(job, ws_root, tmp_path, capsys):
    write_json(job / "edit.json", {"title": "old"})
    engine = tmp_path / "copy.py"
    engine.write_text("import shutil, sys\nshutil.copyfile(sys.argv[1], sys.argv[2])\n")
    fake = (f"render.build_engine_cmd = lambda *a, edit_copy=None, **k: "
            f"[sys.executable, {str(engine)!r}, str(edit_copy), str(a[2])]\n")
    ref = wc.job_ref(job)

    def running():
        capsys.readouterr()
        assert wf.main(["status", "--json"]) == 0
        return json.loads(capsys.readouterr().out)["projects"]["app1"]["jobs"][0]["running"] or {}

    with locks.render_slot(1):
        proc = spawn(NO_FFMPEG + fake + cli("render", ref, "--engine", "ffmpeg-skill"), tmp_path / "r", tmp_path)
        try:
            wait_for(lambda: running().get("queued") or proc.poll() is not None, "the render to queue")
            assert wf.main(["status"]) == 0
            text = capsys.readouterr().out
            assert "queued render" in text and "running render" not in text
            write_json(job / "edit.json", {"title": "new"})
        except BaseException:
            proc.kill()
            proc.communicate()
            raise
    _, err = proc.communicate(timeout=60)
    assert proc.returncode == 0, err
    (delivered,) = (ws_root / "out" / "app1" / "promo").iterdir()
    assert json.loads(delivered.read_text())["title"] == "new"
