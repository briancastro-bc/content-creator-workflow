"""Several agents in one workspace: real CLI processes released at the same time (T2 of multi-agent-jobs)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import delivery
import fetch
import fonts
import refs
import render
import sfx
import sync_agents
import wf
import wf_common as wc
from conftest import SCRIPTS, cli, run_together, spawn, touch, wait_for, write_json

NO_FFMPEG = "wc.find_ffmpeg = lambda: None; wc.find_ffprobe = lambda: None\n"


def _agents(n):
    return [{"WF_AGENT_ID": f"agent-{i}"} for i in range(n)]


def _jobs(root, project="app1"):
    return [wc.load_job(p) for p in wc.list_job_dirs(root / "jobs") if p.parent.name == project]


@pytest.fixture
def ws_root(two_projects, monkeypatch):
    """Workspace without a free-disk requirement, seen by a machine without ffmpeg."""
    write_json(two_projects / "workflow.config.json", {"render": {"min_free_disk_gb": 0}})
    monkeypatch.setattr(wc, "find_ffmpeg", lambda: None)
    monkeypatch.setattr(wc, "find_ffprobe", lambda: None)
    return two_projects


@pytest.fixture
def job(ws_root, monkeypatch):
    """A job of app1/promo owned by agent-0 (the identity of the test process)."""
    monkeypatch.setenv("WF_AGENT_ID", "agent-0")
    assert wf.main(["new", "--project", "app1", "--edit", "promo"]) == 0
    (path,) = wc.list_job_dirs(ws_root / "jobs")
    return path


def _custom_engine(tmp_path, script: str) -> list[str]:
    engine = tmp_path / "engine.py"
    engine.write_text("import sys, time\nfrom pathlib import Path\nout = Path(sys.argv[1])\n" + script)
    return ["--engine", "custom", "--cmd", f"{sys.executable} {engine} {{output}}"]


# -------------------------------------------------------------------------------- new


def test_simultaneous_new_for_different_edits(two_projects, tmp_path):
    for i in range(6):
        touch(two_projects / "in" / "app1" / f"edit{i}" / "a.mp4")
    results = run_together(tmp_path, [cli("new", "--project", "app1", "--edit", f"edit{i}", "--json")
                                      for i in range(6)], _agents(6))
    assert [r[0] for r in results] == [0] * 6, results
    created = [json.loads(r[1])["jobs"][0] for r in results]
    assert len({c["uid"] for c in created}) == 6 and len({c["path"] for c in created}) == 6
    jobs = {j["uid"]: j for j in _jobs(two_projects)}
    for i, c in enumerate(created):
        assert jobs[c["uid"]]["edit"] == f"edit{i}" and c["agent"] == f"agent-{i}"
        assert jobs[c["uid"]]["agent"]["id"] == f"agent-{i}"
        assert c["ref"] == f"app1/{jobs[c['uid']]['id']}" and (two_projects / c["path"] / "notes.md").is_file()


def test_simultaneous_new_for_the_same_edit_has_one_winner(two_projects, tmp_path):
    results = run_together(tmp_path, [cli("new", "--project", "app1", "--edit", "promo", "--json")] * 5, _agents(5))
    assert sorted(r[0] for r in results) == [0, 2, 2, 2, 2], results
    (job,) = _jobs(two_projects)
    for code, out, _ in results:
        if code == 2:
            (question,) = json.loads(out)
            assert job["id"] in question["context"] and len(question["options"]) == 3


def test_simultaneous_new_again_creates_distinct_jobs(two_projects, tmp_path):
    # One shared identity: the sub-agents of one session.
    results = run_together(tmp_path, [cli("new", "--project", "app1", "--edit", "promo", "--again")] * 5,
                           [{"CLAUDE_CODE_SESSION_ID": "one-session"}] * 5)
    assert [r[0] for r in results] == [0] * 5, results
    jobs = _jobs(two_projects)
    assert len({j["id"] for j in jobs}) == 5 and {j["edit"] for j in jobs} == {"promo"}
    assert len({j["agent"]["id"] for j in jobs}) == 1


def test_same_edit_again_asks_also_the_same_agent(two_projects, monkeypatch, capsys):
    import questions

    monkeypatch.setenv("WF_AGENT_ID", "me")
    assert wf.main(["new", "--project", "app1", "--edit", "promo"]) == 0
    capsys.readouterr()
    assert wf.main(["new", "--project", "app1", "--edit", "promo", "--json"]) == 2
    captured = capsys.readouterr()
    asked = json.loads(captured.out)
    assert questions.validate_questions(asked) == [] and "¿" in asked[0]["question"]
    assert "--again" in captured.err and "--variant" in captured.err
    assert wf.main(["new", "--project", "app1", "--edit", "promo", "--variant", "B"]) == 0
    assert wf.main(["new", "--project", "app1", "--edit", "promo", "--variant", "B"]) == 2
    (path,) = [p for p in wc.list_job_dirs(two_projects / "jobs") if wc.load_job(p)["edit"] == "promo"]
    wc.save_job(path, {**wc.load_job(path), "status": "delivered"})
    assert wf.main(["new", "--project", "app1", "--edit", "promo"]) == 0  # nothing active any more


def test_each_with_one_active_job_creates_nothing(two_projects):
    assert wf.main(["new", "--project", "app1", "--inputs", "in/app1/c.mp4"]) == 0
    assert wf.main(["new", "--project", "app1", "--each"]) == 2
    assert [j["edit"] for j in _jobs(two_projects)] == ["c"]


def test_new_without_identity_mints_one_and_says_so(two_projects, monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_CLI", "1")
    assert wf.main(["new", "--project", "app1", "--each", "--json"]) == 0
    out, err = capsys.readouterr()
    owners = {j["agent"] for j in json.loads(out)["jobs"]}
    (owner,) = owners  # one identity for the whole command
    assert owner.startswith("gemini-") and f"--agent {owner}" in err


def test_new_failure_in_the_middle_reports_what_was_created(two_projects, monkeypatch, capsys):
    import new_job

    real, calls = new_job.create_job, []

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise OSError("disk full")
        return real(*args, **kwargs)

    monkeypatch.setattr(new_job, "create_job", flaky)
    assert wf.main(["new", "--project", "app1", "--each"]) == 1
    err = capsys.readouterr().err
    (job,) = _jobs(two_projects)
    assert job["id"] in err and "disk full" in err


def test_failed_creation_leaves_no_folder_behind(two_projects, monkeypatch):
    real = wc.save_job
    monkeypatch.setattr(wc, "save_job", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    assert wf.main(["new", "--project", "app1", "--edit", "promo"]) == 1
    assert not any((two_projects / "jobs" / "app1").iterdir())
    monkeypatch.setattr(wc, "save_job", real)


# ------------------------------------------------------------------ foreign jobs (exit 3)


@pytest.mark.parametrize("command", [
    ["ingest", "{job}"], ["refs", "--job", "{job}"], ["qa", "{video}", "--job", "{job}"],
    ["fetch", "https://example.invalid/v", "--job", "{job}"],
    ["render", "{job}", "--engine", "custom", "--cmd", "false {output}"]])
def test_commands_refuse_a_foreign_job(job, ws_root, command, monkeypatch, capsys):
    monkeypatch.setattr(fetch, "download", lambda *a: pytest.fail("downloaded for a foreign job"))
    before = (job / "job.json").read_bytes()
    argv = [a.format(job=wc.job_ref(job), video=ws_root / "in/app1/c.mp4", output="{output}") for a in command]
    assert wf.main(["--agent", "agent-1", *argv]) == 3
    err = capsys.readouterr().err
    assert "agent-0" in err and "Traceback" not in err
    assert (job / "job.json").read_bytes() == before
    monkeypatch.delenv("WF_AGENT_ID")
    assert wf.main(argv) == 3  # no identity: refused as well


def test_read_only_commands_and_user_answers_are_never_blocked(job, monkeypatch, capsys):
    ref = wc.job_ref(job)
    assert wf.main(["--agent", "agent-1", "render", ref, "--engine", "ffmpeg-skill", "--dry-run"]) == 0
    assert wf.main(["status"]) == 0 and wf.main(["projects"]) == 0
    assert wf.main(["questions", ref, "--list"]) == 0
    monkeypatch.delenv("WF_AGENT_ID")  # the user, in a terminal
    assert wf.main(["questions", ref, "--answer", "preset=2"]) == 0


def test_legacy_job_without_owner_still_works(ws_root, monkeypatch):
    path = write_json(ws_root / "jobs" / "20261201-old" / "job.json",
                      {"id": "20261201-old", "slug": "old", "inputs": ["in/app1/c.mp4"], "history": []}).parent
    assert wf.main(["ingest", "old"]) == 0
    assert wc.load_job(path)["status"] == "ingested" and not wc.load_job(path).get("agent")
    assert wf.main(["--agent", "a", "ingest", "old"]) == 0
    assert wc.load_job(path)["agent"]["id"] == "a"
    assert wf.main(["--agent", "b", "ingest", "old"]) == 3


# --------------------------------------------------------------------- render/delivery


def test_answers_and_history_written_during_a_render_survive(job, tmp_path):
    started, finish = tmp_path / "started", tmp_path / "finish"
    engine = _custom_engine(tmp_path, f"Path({str(started)!r}).touch()\n"
                                      f"while not Path({str(finish)!r}).exists(): time.sleep(0.005)\n"
                                      "out.write_bytes(b'video')\n")
    proc = spawn(NO_FFMPEG + cli("render", wc.job_ref(job), *engine, "--preview"), tmp_path / "r", tmp_path)
    try:
        wait_for(lambda: started.exists() or proc.poll() is not None, "engine")
        assert wc.load_job(job)["status"] == "rendering"
        assert wf.main(["questions", wc.job_ref(job), "--answer", "preset=2", "--answer", "duration=30-45"]) == 0
        assert wf.main(["ingest", wc.job_ref(job)]) == 3  # same owner, but truly simultaneous
        finish.touch()
        out, err = proc.communicate(timeout=60)
        assert proc.returncode == 0, err
    finally:
        finish.touch()
        if proc.poll() is None:
            proc.kill()
            proc.communicate()
    data = wc.load_job(job)
    assert data["brief"]["preset"] == "educational-tech" and data["brief"]["duration_range"] == {"min": 30, "max": 45}
    events = [h["event"] for h in data["history"]]
    assert events == ["created", "answered", "answered", "render_attempt", "delivered"]
    assert data["status"] == "previewed"


def test_consecutive_renders_by_the_owner_make_new_versions(job, ws_root, tmp_path):
    engine = _custom_engine(tmp_path, "out.write_bytes(b'video')\n")
    for _ in range(2):
        assert wf.main(["render", wc.job_ref(job), *engine, "--preview"]) == 0
    out = ws_root / "out" / "app1" / "promo"
    assert sorted(p.name for p in out.iterdir()) == ["promo_v01_preview.mp4", "promo_v02_preview.mp4"]


def test_simultaneous_publications_get_distinct_versions(ws_root, tmp_path):
    out = ws_root / "out" / "app1" / "promo"
    out.mkdir(parents=True)
    body = ("import itertools\n"
            f"out = Path({str(out)!r}); me = os.environ['WF_AGENT_ID']\n"
            "for n in range(3):\n"
            " tmp = out / delivery.partial_name('promo', me); tmp.write_bytes(f'{me}:{n}'.encode())\n"
            " delivery.publish(tmp, out, 'promo', lambda v: wc.output_name('promo', v, 1080, 1920))")
    results = run_together(tmp_path, [body] * 6, _agents(6))
    assert [r[0] for r in results] == [0] * 6, results
    files = sorted(out.iterdir())
    assert [p.name for p in files] == [f"promo_v{i:02d}_1080x1920.mp4" for i in range(1, 19)]
    assert {p.read_text() for p in files} == {f"agent-{i}:{n}" for i in range(6) for n in range(3)}


def test_two_jobs_of_one_edit_render_at_once_into_one_out_dir(job, ws_root, tmp_path, monkeypatch):
    assert wf.main(["--agent", "agent-1", "new", "--project", "app1", "--edit", "promo", "--again"]) == 0
    mine = {wc.load_job(p)["agent"]["id"]: wc.job_ref(p) for p in wc.list_job_dirs(ws_root / "jobs")}
    engine = _custom_engine(tmp_path, "import os\nout.write_text(os.environ['WF_AGENT_ID'])\n")
    results = run_together(tmp_path, [NO_FFMPEG + cli("render", mine[f"agent-{i}"], *engine) for i in range(2)],
                           _agents(2))
    assert [r[0] for r in results] == [0, 0], results
    files = sorted((ws_root / "out" / "app1" / "promo").iterdir())
    assert [p.name for p in files] == ["promo_v01_2160x3840.mp4", "promo_v02_2160x3840.mp4"]
    assert {p.read_text() for p in files} == {"agent-0", "agent-1"}


def test_encode_goes_to_a_hidden_partial_and_a_failure_removes_only_its_own(job, ws_root, tmp_path, monkeypatch):
    from types import SimpleNamespace

    out = ws_root / "out" / "app1" / "promo"
    foreign = touch(out / ".promo.zzzzzz.partial.mp4", b"someone else")
    data, config = wc.load_job(job), wc.DEFAULT_CONFIG
    target = {"name": "1080p", "width": 1080, "height": 1920}
    src = touch(tmp_path / "engine.mp4")
    monkeypatch.setattr(wc, "find_ffmpeg", lambda: "ffmpeg")
    seen = []

    def encoder(result):
        def run(cmd, timeout=None, **kw):
            dst = Path(cmd[-1])
            seen.append(dst)
            dst.write_bytes(b"half")
            if isinstance(result, BaseException):
                raise result
            return SimpleNamespace(returncode=result, stderr="boom")
        return run

    for result, error in [(1, wc.WorkflowError), (subprocess.TimeoutExpired("ffmpeg", 1), wc.WorkflowError),
                          (KeyboardInterrupt(), KeyboardInterrupt)]:
        monkeypatch.setattr(wc, "run", encoder(result))
        with pytest.raises(error):
            render._deliver(data, target, {"output": str(src)}, config, False)
        assert list(out.iterdir()) == [foreign]
    assert all(p.name == f".promo.{data['uid']}.partial.mp4" for p in seen)
    monkeypatch.setattr(wc, "run", encoder(0))
    assert render._deliver(data, target, {"output": str(src)}, config, False).name == "promo_v01_1080x1920.mp4"
    assert foreign.read_bytes() == b"someone else"
    assert wc.next_version(out, "promo") == "v02" and len(wc.list_media(out)) == 1  # partials are invisible


def test_leftover_partial_of_a_killed_render_is_replaced(job, ws_root, tmp_path):
    uid = wc.load_job(job)["uid"]
    leftover = touch(ws_root / "out" / "app1" / "promo" / f".promo.{uid}.partial.mp4", b"half")
    assert wf.main(["render", wc.job_ref(job), *_custom_engine(tmp_path, "out.write_bytes(b'ok')\n")]) == 0
    assert not leftover.exists()


def test_failed_delivery_does_not_leave_the_job_rendering(job, tmp_path, monkeypatch):
    monkeypatch.setattr(render, "_deliver", lambda *a: (_ for _ in ()).throw(wc.WorkflowError("encode died")))
    assert wf.main(["render", wc.job_ref(job), *_custom_engine(tmp_path, "out.write_bytes(b'ok')\n")]) == 1
    data = wc.load_job(job)
    assert data["status"] == "render_failed" and "encode died" in data["history"][-1]["reason"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX signals")
def test_sigterm_stops_the_engine_and_unwinds(job, tmp_path):
    """The real script, terminated by an agent harness in the middle of a render."""
    pid_file = tmp_path / "engine.pid"
    engine = _custom_engine(tmp_path, f"import os\nPath({str(pid_file)!r} + '.tmp').write_text(str(os.getpid()))\n"
                                      f"os.replace({str(pid_file)!r} + '.tmp', {str(pid_file)!r})\ntime.sleep(60)\n")
    proc = subprocess.Popen([sys.executable, str(SCRIPTS / "wf.py"), "render", wc.job_ref(job), *engine],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        wait_for(lambda: pid_file.exists() or proc.poll() is not None, "engine")
        proc.terminate()
        _, err = proc.communicate(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()
    assert proc.returncode == 143, err
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text()), 0)
    assert wc.load_job(job)["status"] == "render_failed"
    assert wc.load_job(job)["history"][-1]["reason"] == "interrupted"


def test_encode_never_deletes_an_existing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(wc, "find_ffmpeg", lambda: "ffmpeg")
    dst = touch(tmp_path / "a.mp4", b"keep")
    with pytest.raises(wc.WorkflowError):
        delivery.encode_delivery(tmp_path / "s.mp4", dst, 1080, 1920, wc.DEFAULT_CONFIG)
    assert dst.read_bytes() == b"keep"


def test_dry_run_takes_no_lock_and_writes_nothing(job, ws_root):
    before = {p for p in ws_root.rglob("*")}
    state = (job / "job.json").read_bytes()
    assert wf.main(["render", wc.job_ref(job), "--engine", "ffmpeg-skill", "--dry-run"]) == 0
    assert {p for p in ws_root.rglob("*")} == before and (job / "job.json").read_bytes() == state


# --------------------------------------------------------------- questions, shared assets


def test_simultaneous_answers_and_questions_all_survive(job, tmp_path):
    ref = wc.job_ref(job)
    question = {"id": "", "header": "H", "question": "?", "options": [], "multi_select": False,
                "allow_free_text": True, "required": True}
    files = [write_json(tmp_path / f"q{i}.json", {**question, "id": f"extra{i}"}) for i in range(4)]
    bodies = [cli("questions", ref, "--add", str(f)) for f in files]
    bodies += [cli("questions", ref, "--answer", a) for a in ("preset=1", "duration=2", "engine=1", "music=1")]
    results = run_together(tmp_path, bodies)
    assert [r[0] for r in results] == [0] * 8, results
    assert {f"extra{i}" for i in range(4)} <= {q["id"] for q in json.loads((job / "questions.json").read_text())}
    assert set(json.loads((job / "answers.json").read_text())) == {"preset", "duration", "engine", "music"}
    brief = wc.load_job(job)["brief"]
    assert brief["preset"] and brief["duration_range"] and brief["engine"] and brief["music"]


def test_interactive_session_keeps_answers_recorded_meanwhile(job):
    import questions

    asked = []

    def ask(_prompt):
        if not asked:
            questions.record_answers(job, ["music=1"])
        asked.append(1)
        return "1"

    questions.ask_interactively(job, ask)
    answers = json.loads((job / "answers.json").read_text())
    assert {"music", "niche", "preset", "duration"} <= set(answers)


def test_contact_sheets_of_same_stem_references_do_not_collide(tmp_path):
    touch(tmp_path / "hook.mp4")
    touch(tmp_path / "hook.mov")
    made = []

    def sheet(src, dst, duration):
        made.append(dst)
        return touch(dst, src.name.encode())

    items = refs.index_folder(tmp_path, probe_fn=lambda p: {"duration": 1.0}, contact_fn=sheet)
    assert len({i["contact_sheet"] for i in items}) == 2 and len(made) == 2


def test_contact_sheet_is_published_complete_or_not_at_all(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(wc, "find_ffmpeg", lambda: "ffmpeg")
    dst = tmp_path / "sheet.jpg"

    def ffmpeg(code):
        def run(cmd, **kw):
            assert not dst.exists() or code == 0
            Path(cmd[-1]).write_bytes(b"jpg")
            return SimpleNamespace(returncode=code, stderr="")
        return run

    monkeypatch.setattr(wc, "run", ffmpeg(1))
    assert wc.make_contact_sheet(tmp_path / "v.mp4", dst, 1.0) is None and not any(tmp_path.iterdir())
    monkeypatch.setattr(wc, "run", ffmpeg(0))
    assert wc.make_contact_sheet(tmp_path / "v.mp4", dst, 1.0) == dst
    assert wc.make_contact_sheet(tmp_path / "v.mp4", dst, 1.0).name == "sheet_v02.jpg"


def test_simultaneous_sfx_generation_keeps_every_file(two_projects, tmp_path):
    body = ("from types import SimpleNamespace\nimport sfx\n"
            "def run(cmd, **kw):\n"
            " if cmd[-1] != '-': Path(cmd[-1]).write_text(os.environ['WF_AGENT_ID'])\n"
            " return SimpleNamespace(returncode=0, stderr='')\n"
            "sfx.generate('pop', None, 1.0, 0, sfx.generated_dir('app1'), 'ffmpeg', run)")
    results = run_together(tmp_path, [body] * 5, _agents(5))
    assert [r[0] for r in results] == [0] * 5, results
    files = sorted((two_projects / "sfx" / "app1" / "generated").iterdir())
    assert [p.name for p in files] == ["pop.wav", *(f"pop_v{i:02d}.wav" for i in range(2, 6))]
    assert {p.read_text() for p in files} == {f"agent-{i}" for i in range(5)}


def test_simultaneous_shared_manifests_stay_valid(two_projects, tmp_path):
    css = tmp_path / "web" / "fonts.css"
    flat = tmp_path / "flat"
    body = NO_FFMPEG + cli("fonts", "--project", "app1", "--css", str(css), "--flat", str(flat))
    bodies = [body] * 4 + [NO_FFMPEG + cli("sfx", "--catalog", "--project", "app1")] * 2 \
        + [NO_FFMPEG + cli("refs", "--project", "app1")] * 2
    results = run_together(tmp_path, bodies)
    assert [r[0] for r in results] == [0] * 8, results
    assert len(json.loads((two_projects / "fonts" / "app1" / "fonts.json").read_text())["fonts"]) == 3
    assert css.read_text().count("@font-face") == 3
    assert sorted(p.name for p in flat.iterdir()) == ["Anton-Regular.ttf", "Brand-Bold.ttf", "Loose-Regular.otf"]


def test_one_download_per_url_and_destination_at_a_time(two_projects, tmp_path):
    body = ("import fetch\n"
            "def download(url, dest):\n"
            " dest.mkdir(parents=True, exist_ok=True); busy = dest / '.busy'\n"
            " busy.touch(exist_ok=False); time.sleep(0.02); (dest / 'v.mp4').write_bytes(b'v'); busy.unlink()\n"
            " return {'filepath': str(dest / 'v.mp4')}\n"
            "fetch.download = download\n" + cli("fetch", "https://example.invalid/v", "--project", "app1"))
    results = run_together(tmp_path, [body] * 4)
    assert [r[0] for r in results] == [0] * 4, results


def test_sync_agents_uses_a_unique_temp_and_keeps_the_mode(tmp_path):
    src = touch(tmp_path / "AGENTS.md", b"new\n")
    fixed = touch(tmp_path / ".CLAUDE.md.tmp", b"another sync in progress")
    assert sync_agents.sync(src, tmp_path / "CLAUDE.md") is True
    assert fixed.read_bytes() == b"another sync in progress"
    assert os.stat(tmp_path / "CLAUDE.md").st_mode == os.stat(src).st_mode


# ----------------------------------------------------------------------------- status


def test_status_and_projects_show_uid_owner_and_running_operation(job, tmp_path, capsys):
    uid = wc.load_job(job)["uid"]
    assert wf.main(["status", "--json"]) == 0
    (summary,) = json.loads(capsys.readouterr().out)["projects"]["app1"]["jobs"]
    assert summary["uid"] == uid and summary["agent"] == "agent-0" and summary["running"] is None
    holder = spawn(f"with agents.operation(Path({str(job)!r}), 'render'):\n"
                   f" Path({str(tmp_path / 'held')!r}).touch()\n time.sleep(60)", tmp_path / "r", tmp_path)
    try:
        wait_for((tmp_path / "held").exists, "holder")
        assert wf.main(["projects", "--json"]) == 0
        (summary,) = json.loads(capsys.readouterr().out)["projects"]["app1"]["jobs"]
        assert summary["running"]["command"] == "render" and summary["uid"] == uid
        assert wf.main(["status"]) == 0
        assert "agent-0" in (text := capsys.readouterr().out) and "running render" in text
    finally:
        holder.kill()
        holder.communicate()
