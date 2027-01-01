"""Commands on a multi-project workspace (scratch root through WF_ROOT, never the real folders)."""

from __future__ import annotations

import json

import pytest

import fetch
import ingest as ingest_mod
import fonts
import new_job
import projects
import qa
import refs
import render
import sfx
import status
import wf
import wf_common as wc
from conftest import touch, write_json


def _jobs(root, project):
    folder = root / "jobs" / project
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


def _load(path):
    return json.loads((path / "job.json").read_text())


# -------------------------------------------------------------------------------- new


def test_new_without_project_is_ambiguous_and_asks(two_projects, capsys):
    assert wf.main(["new", "--json"]) == 2
    out = json.loads(capsys.readouterr().out)
    assert out[0]["id"] == "project" and [o["label"] for o in out[0]["options"]] == ["app1", "marca-x"]
    assert not any((two_projects / "jobs").iterdir())


def test_new_loose_inputs_need_each_or_combine(two_projects, capsys):
    assert wf.main(["new", "--project", "app1", "--json"]) == 2
    ids = [x["id"] for x in json.loads(capsys.readouterr().out)]
    assert "split" in ids and "edit" in ids  # pending edit folder + loose inputs → ask both


def test_new_each_creates_one_job_per_loose_video(two_projects):
    assert wf.main(["new", "--project", "app1", "--each", "--niche", "vlog"]) == 0
    names = _jobs(two_projects, "app1")
    assert len(names) == 2 and [n.split("-")[1] for n in names] == ["c", "d"]
    job = _load(two_projects / "jobs" / "app1" / names[0])
    assert names[0].endswith(f"-c-{job['uid']}") and job["id"] == names[0]
    assert job["project"] == "app1" and job["edit"] == "c" and job["variant"] is None
    assert job["inputs"] == ["in/app1/c.mp4"]
    assert job["config_sources"] == ["defaults"]
    assert job["effective_config"]["watermark"]["allowed"] is False
    assert job["brief"]["niche"] == "vlog"


def test_new_combine_creates_one_job_with_every_loose_input(two_projects):
    assert wf.main(["new", "Teaser largo", "--project", "app1", "--combine"]) == 0
    (name,) = _jobs(two_projects, "app1")
    job = _load(two_projects / "jobs" / "app1" / name)
    assert job["edit"] == "teaser-largo" and job["inputs"] == ["in/app1/c.mp4", "in/app1/d.mov"]


def test_new_edit_folder_with_variant_and_override(two_projects):
    write_json(two_projects / "in" / "app1" / "promo" / "workflow.config.json", {"canvas": {"fps": 60}})
    assert wf.main(["new", "--project", "app1", "--edit", "promo", "--variant", "B"]) == 0
    (name,) = _jobs(two_projects, "app1")
    job = _load(two_projects / "jobs" / "app1" / name)
    assert job["edit"] == "promo-b" and job["variant"] == "b" and job["edit_dir"] == "in/app1/promo"
    assert job["inputs"] == ["in/app1/promo/a.mp4", "in/app1/promo/b.mp4"]
    assert job["config_sources"] == ["defaults", "in/app1/promo/workflow.config.json"]
    assert job["canvas"]["fps"] == 60
    fonts_q = next(x for x in json.loads((two_projects / "jobs" / "app1" / name / "questions.json").read_text())
                   if x["id"] == "fonts")
    labels = {o["label"] for o in fonts_q["options"]}
    assert "Brand-Bold.ttf" in labels and "Marca-Black.ttf" not in labels


def test_new_single_pending_edit_is_detected_from_path(two_projects):
    assert wf.main(["new", "--inputs", "in/Marca X/teaser/t.mp4"]) == 0
    (name,) = _jobs(two_projects, "marca-x")  # tool-created folders use the slug
    job = _load(two_projects / "jobs" / "marca-x" / name)
    assert job["project"] == "marca-x" and job["edit"] == "teaser" and job["edit_dir"] == "in/Marca X/teaser"


def test_new_unknown_edit_is_an_error(two_projects):
    assert wf.main(["new", "--project", "app1", "--edit", "nope"]) == 1


def test_plan_units_is_pure(two_projects):
    data = projects.discover(wc.current_workspace())
    units = new_job.plan_units(data["projects"]["app1"], edits=["promo"])
    assert [(u.edit, u.inputs) for u in units] == [("promo", ["in/app1/promo/a.mp4", "in/app1/promo/b.mp4"])]
    with pytest.raises(new_job.NeedsAnswers) as exc:
        new_job.plan_units(data["projects"]["app1"])
    assert {x["id"] for x in exc.value.questions} == {"split", "edit"}


# ---------------------------------------------------------------------- projects/status


def test_projects_command_json(two_projects, capsys):
    assert wf.main(["projects", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert sorted(data["projects"]) == ["app1", "marca-x"]


def test_status_lists_projects_edits_jobs_and_last_results(two_projects, capsys):
    job = {"id": "20261217-promo", "project": "app1", "edit": "promo", "status": "qa_pass",
           "inputs": ["in/app1/promo/a.mp4"],
           "history": [{"event": "delivered", "rung": "2k", "file": "out/app1/promo/promo_v01_1440x2560.mp4"},
                       {"event": "qa", "video": "out/app1/promo/promo_v01_1440x2560.mp4", "status": "pass"}]}
    write_json(two_projects / "jobs" / "app1" / "20261217-promo" / "job.json", job)
    assert wf.main(["status", "--project", "app1", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert list(data["projects"]) == ["app1"]
    (summary,) = data["projects"]["app1"]["jobs"]
    assert summary == {"ref": "app1/20261217-promo", "uid": None, "agent": None, "running": None,
                       "edit": "promo", "inputs": 1, "status": "qa_pass",
                       "deliverable": "out/app1/promo/promo_v01_1440x2560.mp4", "rung": "2k", "qa": "pass"}
    assert wf.main(["status"]) == 0
    text = capsys.readouterr().out
    assert "app1" in text and "marca-x" in text and "promo_v01_1440x2560.mp4" in text


def test_root_option_overrides_workspace(two_projects, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("WF_ROOT")
    assert wf.main(["--root", str(two_projects), "projects", "--json"]) == 0
    assert sorted(json.loads(capsys.readouterr().out)["projects"]) == ["app1", "marca-x"]


# ------------------------------------------------------------------------------ render


def test_render_dry_run_uses_project_paths_and_fonts_plan(two_projects, capsys):
    assert wf.main(["new", "--project", "app1", "--edit", "promo"]) == 0
    capsys.readouterr()
    (name,) = _jobs(two_projects, "app1")
    assert wf.main(["render", f"app1/{name}", "--engine", "ffmpeg-skill", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "out/app1/promo/promo_v01_2160x3840.mp4" in out
    assert f"jobs/app1/{name}/work/fonts" in out
    assert not (two_projects / "jobs" / "app1" / name / "work" / "fonts").exists()  # dry run writes nothing


def test_font_flatten_plan_orders_edit_then_chain_and_dedupes(two_projects):
    ws = wc.current_workspace()
    chain = [a["path"] for a in wc.resolve_assets("fonts", "app1", [".ttf", ".otf"], ws)]
    edit_fonts = touch(two_projects / "jobs" / "x" / "fonts" / "Brand-Bold.ttf", b"edit").parent
    plan = render.font_flatten_plan(edit_fonts, chain)
    names = [p.name for p in plan]
    assert names.count("Brand-Bold.ttf") == 1 and plan[0].read_bytes() == b"edit"
    assert {"Anton-Regular.ttf", "Loose-Regular.otf"} <= set(names)
    assert "Marca-Black.ttf" not in names


def test_prepare_edit_copy_points_fonts_dir_to_flat_folder(tmp_path):
    target = {"name": "4k", "width": 2160, "height": 3840, "fps": 30}
    copy = render.prepare_edit_copy({"fonts_dir": "../../fonts"}, tmp_path, target, tmp_path / "o.mp4",
                                    fonts_dir=tmp_path / "work" / "fonts")
    assert copy["fonts_dir"] == str(tmp_path / "work" / "fonts")


# --------------------------------------------------------------------- asset commands


def test_sfx_generated_dir_per_project(two_projects):
    ws = wc.current_workspace()
    assert sfx.generated_dir("app1", ws) == ws.root / "sfx" / "app1" / "generated"
    assert sfx.generated_dir(None, ws) == ws.root / "sfx" / "_shared" / "generated"


def test_sfx_chain_catalog(two_projects):
    touch(two_projects / "sfx" / "app1" / "pop.wav")
    touch(two_projects / "sfx" / "_shared" / "whoosh.wav")
    touch(two_projects / "sfx" / "marca-x" / "boom.wav")
    ws = wc.current_workspace()
    catalog = sfx.build_chain_catalog("app1", ws, probe_fn=lambda p: {"duration": 1.0})
    files = {i["file"]: i["scope"] for i in catalog["items"]}
    assert files == {"sfx/app1/pop.wav": "project", "sfx/_shared/whoosh.wav": "shared"}
    assert sfx.catalog_path("app1", ws) == ws.root / "sfx" / "app1" / "catalog.json"


def test_fonts_manifest_path_and_chain_manifest(two_projects):
    ws = wc.current_workspace()
    assert fonts.manifest_path("app1", ws) == ws.root / "fonts" / "app1" / "fonts.json"
    assert fonts.manifest_path(None, ws) == ws.root / "fonts" / "_shared" / "fonts.json"
    manifest = fonts.build_chain_manifest("app1", ws, readers=[])
    files = {e["file"]: e["scope"] for e in manifest["fonts"]}
    assert files == {"app1/Brand-Bold.ttf": "project", "_shared/Anton-Regular.ttf": "shared",
                     "Loose-Regular.otf": "root"}


def test_refs_index_paths_per_project(two_projects):
    touch(two_projects / "video-references" / "app1" / "hook.mp4")
    touch(two_projects / "video-references" / "_shared" / "generic.mp4")
    touch(two_projects / "video-references" / "marca-x" / "other.mp4")
    ws = wc.current_workspace()
    assert refs.index_path("video-references", "app1", ws) == ws.root / "video-references" / "app1" / "index.json"
    items = refs.index_chain("video-references", "app1", ws, probe_fn=lambda p: None, contact_fn=None)
    assert sorted(i["file"] for i in items) == ["_shared/generic.mp4", "app1/hook.mp4"]
    assert all(i["usable_as_footage"] is False for i in items)


def test_fetch_destinations_per_project(two_projects):
    ws = wc.current_workspace()
    assert fetch.resolve_destination("references", False, "app1", ws) == ws.root / "video-references" / "app1"
    assert fetch.resolve_destination("in", True, "marca-x", ws) == ws.root / "in" / "Marca X"
    with pytest.raises(wc.WorkflowError):
        fetch.resolve_destination("in", True, None, ws)  # loose files at in/ root are unassigned
    with pytest.raises(wc.WorkflowError):
        fetch.resolve_destination("in", False, "app1", ws)


def test_qa_reference_guard_with_project_subfolders(tmp_path):
    edit = {"sources": {"A": str(tmp_path / "video-references" / "app1" / "viral.mp4")}}
    fails, _ = qa.reference_findings(edit, {}, tmp_path / "jobs" / "app1" / "j", tmp_path)
    assert len(fails) == 1 and "video-references/app1/viral.mp4" in fails[0]


# ------------------------------------------------------------------ ingest/questions


def test_ingest_and_questions_resolve_project_jobs(two_projects, capsys):
    assert wf.main(["new", "--project", "app1", "--edit", "promo", "--niche", "vlog"]) == 0
    (name,) = _jobs(two_projects, "app1")
    job_path = two_projects / "jobs" / "app1" / name
    inv = ingest_mod.build_inventory(job_path, _load(job_path), wc.DEFAULT_CONFIG,
                                     probe_fn=lambda p: None, contact_fn=lambda *a: None)
    assert [i["exists"] for i in inv["inputs"]] == [True, True]  # paths resolved in the workspace
    assert wf.main(["questions", "app1/promo", "--answer", "preset=2"]) == 0
    assert _load(job_path)["brief"]["preset"] == "educational-tech"


def test_status_unknown_project_is_an_error(two_projects):
    assert wf.main(["status", "--project", "nope"]) == 1


def test_render_plan_build_flattens_fonts_and_sets_edit_copy_fonts_dir(two_projects):
    import argparse

    assert wf.main(["new", "--project", "app1", "--edit", "promo"]) == 0
    (name,) = _jobs(two_projects, "app1")
    job_path = two_projects / "jobs" / "app1" / name
    write_json(job_path / "edit.json", {"sources": {"A": "../../../in/app1/promo/a.mp4"}})
    args = argparse.Namespace(engine="ffmpeg-skill", template=None, composition=None, edit=None,
                              project_dir=None, entry=None, dry_run=False)
    job = _load(job_path)
    plan = render._Plan(args, job_path, job, wc.job_config(job)[0])
    _, output = plan.build({"name": "4k", "width": 2160, "height": 3840, "fps": 30}, write=True)
    flat = job_path / "work" / "fonts"
    assert sorted(p.name for p in flat.iterdir()) == ["Anton-Regular.ttf", "Brand-Bold.ttf", "Loose-Regular.otf"]
    assert (flat / "Brand-Bold.ttf").read_bytes() == b"app1"  # project beats _shared
    copy = json.loads((job_path / "renders" / "edit.4k.json").read_text())
    assert copy["fonts_dir"] == str(flat) and copy["output"]["path"] == str(output)
