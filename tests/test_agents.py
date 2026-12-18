"""Agent identity, job ownership, locks and lossless job writes (T1 of multi-agent-jobs)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

import pytest

import agents
import identity
import locks
import wf
import wf_common as wc
from conftest import SCRIPTS, run_together, spawn, wait_for, write_json


def _job(root, rel, **data):
    write_json(root / "jobs" / rel / "job.json", {"id": rel.split("/")[-1], "history": [], **data})
    return root / "jobs" / rel


def _load(path):
    return json.loads((path / "job.json").read_text())


# --------------------------------------------------------------------------- identity


def test_identity_order_flag_env_then_session_then_none():
    session = {"CLAUDE_CODE_SESSION_ID": "secret-session", "CODEX_THREAD_ID": "thread"}
    assert identity.detect({**session, "WF_AGENT_ID": "Editor A"}).id == "editor-a"
    claude = identity.detect(session)
    assert re.fullmatch(r"claude-code-[0-9a-f]{8}", claude.id) and claude.provider == "claude-code"
    assert "secret-session" not in repr(claude)  # only a hash is kept
    assert identity.detect(session) == claude  # stable across calls
    codex = identity.detect({"CODEX_THREAD_ID": "thread"})
    assert re.fullmatch(r"codex-[0-9a-f]{8}", codex.id) and codex.provider == "codex"
    assert identity.detect({}) == identity.Agent(None, None, None)


@pytest.mark.parametrize("var, provider", [("GEMINI_CLI", "gemini"), ("OPENCODE", "opencode"),
                                           ("CURSOR_AGENT", "cursor"), ("CLAUDECODE", "claude-code")])
def test_provider_marker_without_session_gives_no_identity(var, provider):
    agent = identity.detect({var: "1"})
    assert agent.id is None and agent.provider == provider
    assert identity.mint_agent_id(agent.provider).startswith(provider + "-")
    assert identity.detect({var: "1", "WF_AGENT_ID": "mine"}) == identity.Agent("mine", provider, "WF_AGENT_ID")


@pytest.mark.parametrize("bad", ["", "  ", "!!!", "x" * 65])
def test_agent_id_is_validated(bad):
    with pytest.raises(ValueError):
        identity.normalize_agent_id(bad)


def test_agent_ids_that_differ_stay_different():
    assert identity.normalize_agent_id("agent_1") != identity.normalize_agent_id("agent-1")


def test_uid_shape():
    uids = {identity.new_uid() for _ in range(500)}
    assert all(re.fullmatch(r"[bcdfghjkmnpqrstvwxz][bcdfghjkmnpqrstvwxz2-9]{5}", u) for u in uids)
    assert len(uids) > 490


def test_agent_flag_before_or_after_the_command(two_projects, capsys):
    assert wf.main(["--agent", "editor-a", "whoami", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["id"] == "editor-a"
    assert wf.main(["whoami", "--json", "--agent", "editor-b"]) == 0
    assert json.loads(capsys.readouterr().out)["id"] == "editor-b"
    assert wf.main(["--agent", "", "whoami"]) == 1
    assert "agent" in capsys.readouterr().err


def test_whoami_lists_my_jobs(two_projects, monkeypatch, capsys):
    _job(two_projects, "app1/20261217-promo-k7m2xq", uid="k7m2xq", agent={"id": "me"})
    _job(two_projects, "app1/20261217-teaser-b2c3d4", uid="b2c3d4", agent={"id": "other"})
    assert wf.main(["whoami"]) == 0
    assert "--agent" in capsys.readouterr().out  # no identity: says how to get one
    monkeypatch.setenv("WF_AGENT_ID", "me")
    assert wf.main(["whoami", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["jobs"] == ["app1/20261217-promo-k7m2xq"]


# ------------------------------------------------------------------------------ locks


def test_hold_is_exclusive_and_reports_the_holder(two_projects, monkeypatch):
    monkeypatch.setenv("WF_AGENT_ID", "holder")
    job = _job(two_projects, "app1/j")
    assert locks.operation_holder(job) is None
    with locks.job_operation(job, "render"):
        info = locks.operation_holder(job)
        assert info["command"] == "render" and info["agent"] == "holder" and info["pid"] == os.getpid()
    assert locks.operation_holder(job) is None


def test_probe_creates_nothing(two_projects):
    assert locks.operation_holder(_job(two_projects, "app1/j")) is None
    assert not (two_projects / ".wf").exists()


def test_nested_acquisition_fails_fast_instead_of_deadlocking(two_projects):
    job = _job(two_projects, "app1/j")
    with locks.job_state(job):
        with pytest.raises(RuntimeError):
            with locks.job_state(job):
                pass
    with locks.job_state(job):  # still usable afterwards
        pass


def test_short_lock_times_out_with_a_clear_message(two_projects, monkeypatch, tmp_path):
    job = _job(two_projects, "app1/j")
    holder = spawn(f"with locks.job_state(Path({str(job)!r})):\n Path({str(tmp_path / 'held')!r}).touch()\n"
                   " time.sleep(60)", tmp_path / "ready", tmp_path, WF_AGENT_ID="slow")
    try:
        wait_for((tmp_path / "held").exists, "holder")
        monkeypatch.setattr(locks, "SHORT_TIMEOUT", 0.05)
        with pytest.raises(wc.WorkflowError) as exc:
            with locks.job_state(job):
                pass
        assert "slow" in str(exc.value)
    finally:
        holder.kill()
        holder.communicate()


def test_operation_is_refused_while_running_and_released_when_the_holder_is_killed(two_projects, tmp_path,
                                                                                   monkeypatch):
    job = _job(two_projects, "app1/j", agent={"id": "me"})
    body = (f"with agents.operation(Path({str(job)!r}), 'render'):\n Path({str(tmp_path / 'held')!r}).touch()\n"
            " time.sleep(60)")
    holder = spawn(body, tmp_path / "ready", tmp_path, WF_AGENT_ID="me")  # go = tmp_path: exists already
    monkeypatch.setenv("WF_AGENT_ID", "me")
    try:
        wait_for((tmp_path / "held").exists, "holder")
        with pytest.raises(wc.JobRefused) as exc:
            with agents.operation(job, "qa"):
                pass
        assert exc.value.exit_code == 3 and "render" in str(exc.value)
    finally:
        holder.kill()
        holder.communicate()
    with agents.operation(job, "qa") as data:
        assert data["id"] == "j"


def test_probing_never_makes_an_acquisition_fail(two_projects, tmp_path):
    job = _job(two_projects, "app1/j")
    with locks.job_operation(job, "warm-up"):
        pass
    stop = tmp_path / "stop"
    prober = spawn(f"while not Path({str(stop)!r}).exists(): locks.operation_holder(Path({str(job)!r}))",
                   tmp_path / "ready", tmp_path)
    try:
        wait_for((tmp_path / "ready").exists, "prober")
        for _ in range(200):
            with locks.job_operation(job, "render"):
                pass
    finally:
        stop.touch()
        prober.communicate(timeout=30)


def test_concurrent_update_job_loses_nothing(two_projects, tmp_path):
    job = _job(two_projects, "app1/j", n=0)
    body = (f"def inc(j):\n j['n'] += 1\n wc.add_history(j, 'inc')\n"
            f"for _ in range(25): agents.update_job(Path({str(job)!r}), inc)")
    results = run_together(tmp_path, [body] * 4, [{"WF_AGENT_ID": f"w{i}"} for i in range(4)])
    assert [r[0] for r in results] == [0] * 4, results
    data = _load(job)
    assert data["n"] == 100 and len(data["history"]) == 100
    assert {h["agent"] for h in data["history"]} == {"w0", "w1", "w2", "w3"}


def test_render_slots_queue_and_say_so_once(two_projects, tmp_path):
    ws = wc.current_workspace()
    marks = tmp_path / "marks"
    marks.mkdir()
    body = (f"m = Path({str(marks)!r}); me = os.environ['WF_AGENT_ID']\n"
            "with locks.render_slot(2, wc.warn):\n"
            " (m / f'in-{me}').touch()\n"
            " peak = len(list(m.glob('in-*')))\n"
            " time.sleep(0.02)\n"
            " peak = max(peak, len(list(m.glob('in-*'))))\n"
            " (m / f'in-{me}').unlink()\n"
            "print(peak)")
    results = run_together(tmp_path, [body] * 5, [{"WF_AGENT_ID": f"r{i}"} for i in range(5)])
    assert [r[0] for r in results] == [0] * 5, results
    assert max(int(r[1]) for r in results) <= 2
    assert all(r[2].count("render slot") <= 1 for r in results)
    with locks.render_slot(1, ws=ws):
        pass


@pytest.mark.parametrize("bad", [0, -1, "2", 1.5, True, None])
def test_max_renders_is_validated(two_projects, bad):
    write_json(two_projects / "workflow.config.json", {"parallel": {"max_renders": bad}})
    with pytest.raises(wc.WorkflowError):
        wc.max_renders()


def test_max_renders_comes_only_from_the_global_config(two_projects):
    assert wc.max_renders() == 2
    write_json(two_projects / "workflow.config.json", {"parallel": {"max_renders": 3}})
    write_json(two_projects / "in" / "app1" / "workflow.config.json", {"parallel": {"max_renders": 9}})
    assert wc.max_renders() == 3
    cfg, _, warnings = wc.load_effective_config("app1")
    assert cfg["parallel"]["max_renders"] == 3 and any("parallel" in w for w in warnings)


# ------------------------------------------------------------------------- ownership


def test_ownership_decision_table():
    me, nobody = identity.Agent("me", None, "x"), identity.Agent(None, None, None)
    assert agents.access({"agent": {"id": "me"}}, me) == "own"
    assert agents.access({"agent": {"id": "other"}}, me) == "refuse"
    assert agents.access({"agent": {"id": "other"}}, nobody) == "refuse"
    assert agents.access({}, me) == "claim" and agents.access({"agent": None}, me) == "claim"
    assert agents.access({}, nobody) == "allow"


def test_operation_auto_claims_an_unowned_job(two_projects, monkeypatch):
    job = _job(two_projects, "app1/20261217-promo")
    with agents.operation(job, "ingest"):
        pass
    assert "agent" not in _load(job)  # unidentified callers are allowed but own nothing
    monkeypatch.setenv("WF_AGENT_ID", "me")
    with agents.operation(job, "ingest") as data:
        assert data["agent"]["id"] == "me"
    saved = _load(job)
    assert saved["agent"]["id"] == "me" and saved["agent"]["claimed_at"]
    assert saved["history"][-1]["event"] == "claimed"


def test_simultaneous_auto_claims_have_one_winner(two_projects, tmp_path):
    job = _job(two_projects, "app1/j")
    body = f"agents.authorize(Path({str(job)!r}))"
    results = run_together(tmp_path, [body] * 4, [{"WF_AGENT_ID": f"c{i}"} for i in range(4)])
    owner = _load(job)["agent"]["id"]
    winners = [i for i, r in enumerate(results) if r[0] == 0]
    assert winners == [int(owner[1:])], results
    assert all("JobRefused" in r[2] for i, r in enumerate(results) if i not in winners)


def test_claim_take_over_and_release(two_projects, monkeypatch, capsys):
    job = _job(two_projects, "app1/20261217-promo-k7m2xq", uid="k7m2xq", project="app1", edit="promo")
    assert wf.main(["claim", "k7m2xq"]) == 1  # no identity: nothing to claim as
    assert wf.main(["--agent", "a", "claim", "k7m2xq"]) == 0
    assert wf.main(["--agent", "a", "claim", "k7m2xq"]) == 0  # idempotent
    capsys.readouterr()
    assert wf.main(["--agent", "b", "claim", "k7m2xq"]) == 3
    err = capsys.readouterr().err
    assert "'a'" in err and "--take-over" in err and "user" in err
    assert wf.main(["--agent", "b", "release", "k7m2xq"]) == 3
    assert wf.main(["--agent", "b", "claim", "k7m2xq", "--take-over"]) == 0
    data = _load(job)
    assert data["agent"]["id"] == "b"
    assert data["history"][-1]["event"] == "claimed" and data["history"][-1]["previous"] == "a"
    assert wf.main(["--agent", "b", "release", "k7m2xq"]) == 0
    assert _load(job)["agent"] is None
    assert wf.main(["--agent", "a", "claim", "k7m2xq"]) == 0


def test_release_done_closes_the_job_so_its_edit_can_be_made_again(two_projects, capsys):
    import projects
    job = _job(two_projects, "app1/20261217-promo-k7m2xq", uid="k7m2xq", project="app1", edit="promo",
               status="qa_pass", agent={"id": "a"})
    assert wf.main(["--agent", "a", "release", "k7m2xq", "--done"]) == 1  # nothing was delivered yet
    assert "deliver" in capsys.readouterr().err
    assert _load(job)["agent"]["id"] == "a" and _load(job)["status"] == "qa_pass"
    agents.update_job(job, lambda j: wc.add_history(j, "delivered", rung="preview", file="preview.mp4"))
    assert wf.main(["--agent", "a", "release", "k7m2xq", "--done"]) == 1  # a preview is not a deliverable
    agents.update_job(job, lambda j: wc.add_history(j, "delivered", rung="4k", file="promo_v01_2160x3840.mp4"))
    assert wf.main(["--agent", "b", "release", "k7m2xq", "--done"]) == 3
    assert projects.active_jobs(projects.discover()["projects"]["app1"], "promo")
    assert wf.main(["--agent", "a", "release", "k7m2xq", "--done"]) == 0
    assert _load(job)["status"] == "delivered" and _load(job)["agent"] is None
    assert not projects.active_jobs(projects.discover()["projects"]["app1"], "promo")


def test_take_over_and_release_refused_while_an_operation_runs(two_projects, tmp_path):
    job = _job(two_projects, "app1/j", agent={"id": "a"})
    holder = spawn(f"with agents.operation(Path({str(job)!r}), 'render'):\n"
                   f" Path({str(tmp_path / 'held')!r}).touch()\n time.sleep(60)",
                   tmp_path / "ready", tmp_path, WF_AGENT_ID="a")
    try:
        wait_for((tmp_path / "held").exists, "holder")
        assert wf.main(["--agent", "b", "claim", "app1/j", "--take-over"]) == 3
        assert wf.main(["--agent", "a", "release", "app1/j"]) == 3
        assert _load(job)["agent"]["id"] == "a"
    finally:
        holder.kill()
        holder.communicate()
    assert wf.main(["--agent", "b", "claim", "app1/j", "--take-over"]) == 0


def test_standalone_script_reports_exit_3(two_projects):
    _job(two_projects, "app1/j", agent={"id": "a"}, inputs=["in/app1/c.mp4"])
    proc = subprocess.run([sys.executable, str(SCRIPTS / "ingest.py"), "app1/j"], capture_output=True, text=True,
                          env={**os.environ, "WF_AGENT_ID": "b"})
    assert proc.returncode == 3 and "Traceback" not in proc.stderr


# ----------------------------------------------------------------------- resolve_job


def test_resolve_job_by_uid_full_id_and_edit(two_projects):
    a = _job(two_projects, "app1/20261217-promo-k7m2xq", uid="k7m2xq", project="app1", edit="promo")
    b = _job(two_projects, "app1/20261218-big-promo-c3d4f5", uid="c3d4f5", project="app1", edit="big-promo")
    for ref in ("k7m2xq", "app1/k7m2xq", "app1/20261217-promo-k7m2xq", "20261217-promo-k7m2xq",
                "app1/20261217-promo", "20261217-promo", "app1/promo", "promo", "promo-k7m2xq"):
        assert wc.resolve_job(ref) == a, ref
    assert wc.resolve_job("app1/big-promo") == b


def test_resolve_job_matches_only_whole_tokens(two_projects):
    _job(two_projects, "app1/20261217-promo-k7m2xq", uid="k7m2xq", project="app1", edit="promo")
    for ref in ("mo", "omo", "7m2xq", "romo-k7m2xq", "", "/", "-"):
        with pytest.raises(wc.WorkflowError):
            wc.resolve_job(ref)


def test_resolve_job_uid_beats_suffix(two_projects):
    a = _job(two_projects, "app1/20261217-promo-k7m2xq", uid="k7m2xq", project="app1", edit="promo")
    _job(two_projects, "app1/20261217-x-k7m2xq-b2c3d4", uid="b2c3d4", project="app1", edit="x-k7m2xq")
    assert wc.resolve_job("k7m2xq") == a


def test_resolve_job_ambiguity_prefers_only_my_job(two_projects, monkeypatch, capsys):
    a = _job(two_projects, "app1/20261217-promo-k7m2xq", uid="k7m2xq", project="app1", edit="promo",
             agent={"id": "a"})
    _job(two_projects, "app1/20261218-promo-c3d4f5", uid="c3d4f5", project="app1", edit="promo", agent={"id": "b"})
    with pytest.raises(wc.WorkflowError) as exc:
        wc.resolve_job("app1/promo")
    assert "app1/20261217-promo-k7m2xq (a)" in str(exc.value) and "(b)" in str(exc.value)
    monkeypatch.setenv("WF_AGENT_ID", "a")
    assert wc.resolve_job("app1/promo") == a
    assert "app1/20261217-promo-k7m2xq" in capsys.readouterr().err
    _job(two_projects, "app1/20261219-promo-d4f5g6", uid="d4f5g6", project="app1", edit="promo", agent={"id": "a"})
    with pytest.raises(wc.WorkflowError):
        wc.resolve_job("app1/promo")  # two of mine: still ambiguous


def test_one_broken_job_json_does_not_block_the_other_agents(two_projects, capsys):
    a = _job(two_projects, "app1/20261217-promo-k7m2xq", uid="k7m2xq", project="app1", edit="promo")
    broken = two_projects / "jobs" / "app1" / "20261217-other-c3d4f5"
    broken.mkdir()
    (broken / "job.json").write_text("{nope")
    assert wc.resolve_job("k7m2xq") == a
    assert wf.main(["projects", "--json"]) == 0
    assert "broken_job" in {w["code"] for w in json.loads(capsys.readouterr().out)["warnings"]}
    assert wf.main(["status"]) == 0
    assert wf.main(["ingest", "app1/20261217-other-c3d4f5"]) == 1


# ------------------------------------------------------------------- safe publication


def test_publish_new_never_overwrites(tmp_path, monkeypatch):
    for hard_links in (True, False):
        if not hard_links:
            monkeypatch.setattr(os, "link", lambda *a, **k: (_ for _ in ()).throw(PermissionError(1, "no links")))
        tmp, dst = tmp_path / f"t{hard_links}", tmp_path / f"d{hard_links}"
        tmp.write_bytes(b"new")
        wc.publish_new(tmp, dst)
        assert dst.read_bytes() == b"new" and not tmp.exists()
        tmp.write_bytes(b"newer")
        with pytest.raises(FileExistsError):
            wc.publish_new(tmp, dst)
        assert dst.read_bytes() == b"new" and tmp.exists()
        assert wc.publish_unique(tmp, dst).name == f"{dst.stem}_v02"
