"""Multi-project workspace core: discovery, detection, asset chain, layered config, job paths."""

from __future__ import annotations

import json

import pytest

import projects
import questions as q
import wf_common as wc
from conftest import touch, write_json


# --------------------------------------------------------------------------- workspace


def test_current_workspace_follows_wf_root(two_projects):
    ws = wc.current_workspace()
    assert ws.root == two_projects.resolve()
    assert ws.dir("in") == two_projects.resolve() / "in"
    assert ws.config_path == two_projects.resolve() / "workflow.config.json"
    with pytest.raises(ValueError):
        ws.dir("music")


def test_default_workspace_is_repo_root(monkeypatch):
    monkeypatch.delenv("WF_ROOT", raising=False)
    assert wc.current_workspace().root == wc.ROOT
    assert wc.current_workspace().dir("jobs") == wc.JOBS_DIR


def test_reserved_names():
    assert wc.is_reserved("_shared") and wc.is_reserved(".contact") and wc.is_reserved("_pending")
    assert not wc.is_reserved("app1")


def test_project_dir_reuses_existing_spelling_else_slug(two_projects):
    ws = wc.current_workspace()
    assert ws.project_dir("in", "marca-x") == ws.root / "in" / "Marca X"
    assert ws.project_dir("out", "marca-x") == ws.root / "out" / "marca-x"
    assert ws.project_folders("in", "marca-x") == [ws.root / "in" / "Marca X"]


def test_project_from_path(two_projects):
    ws = wc.current_workspace()
    assert wc.project_from_path("in/app1/promo/a.mp4", ws) == "app1"
    assert wc.project_from_path(ws.root / "in" / "Marca X" / "teaser", ws) == "marca-x"
    assert wc.project_from_path("in/x.mp4", ws) is None
    assert wc.project_from_path("fonts/_shared/A.ttf", ws) is None
    assert wc.project_from_path("/elsewhere/a.mp4", ws) is None


# --------------------------------------------------------------------------- discovery


def test_discover_groups_by_slug_and_reports_edits_and_loose(two_projects):
    touch(two_projects / "in" / "_inbox" / "z.mp4")          # reserved: never a project
    touch(two_projects / "in" / ".hidden" / "z.mp4")
    touch(two_projects / "in" / "stray.mp4")                  # loose at in/ root
    (two_projects / "in" / "notes.txt").write_text("x")
    data = projects.discover(wc.current_workspace())
    assert sorted(data["projects"]) == ["app1", "marca-x"]
    app1 = data["projects"]["app1"]
    assert [e["id"] for e in app1["edits"]] == ["promo"]
    assert app1["edits"][0]["inputs"] == ["in/app1/promo/a.mp4", "in/app1/promo/b.mp4"]
    assert app1["loose_inputs"] == ["in/app1/c.mp4", "in/app1/d.mov"]
    assert set(app1["categories"]) == {"in", "fonts"}
    assert data["unassigned_inputs"] == ["in/stray.mp4"]
    assert any(w["code"] == "unassigned_inputs" for w in data["warnings"])


def test_discover_warns_spelling_mismatch_and_orphans(two_projects):
    (two_projects / "out" / "App1").mkdir()
    (two_projects / "sfx" / "old-brand").mkdir()
    data = projects.discover(wc.current_workspace())
    codes = {(w["code"], w.get("project")) for w in data["warnings"]}
    assert ("spelling_mismatch", "app1") in codes
    assert ("orphan", "old-brand") in codes
    assert ("orphan", "marca-x") not in codes  # in/Marca X exists
    assert data["projects"]["app1"]["folders"]["out"] == ["out/App1"]


def test_override_config_file_is_never_an_input(two_projects):
    write_json(two_projects / "in" / "app1" / "workflow.config.json", {"canvas": {"fps": 60}})
    write_json(two_projects / "in" / "app1" / "promo" / "workflow.config.json", {"delivery": {"crf": 14}})
    data = projects.discover(wc.current_workspace())
    app1 = data["projects"]["app1"]
    every = app1["loose_inputs"] + [i for e in app1["edits"] for i in e["inputs"]]
    assert not any(p.endswith(".json") for p in every)
    assert app1["config"] == "in/app1/workflow.config.json"
    assert app1["edits"][0]["config"] == "in/app1/promo/workflow.config.json"


def test_discover_lists_project_and_legacy_jobs(two_projects):
    write_json(two_projects / "jobs" / "app1" / "20261217-promo" / "job.json",
               {"id": "20261217-promo", "project": "app1", "edit": "promo", "status": "rendered",
                "inputs": ["in/app1/promo/a.mp4", "in/app1/promo/b.mp4"]})
    write_json(two_projects / "jobs" / "20261201-old" / "job.json", {"id": "20261201-old", "status": "created"})
    (two_projects / "out" / "20261201-old").mkdir()  # legacy deliverables folder: not a project
    data = projects.discover(wc.current_workspace())
    assert [j["ref"] for j in data["projects"]["app1"]["jobs"]] == ["app1/20261217-promo"]
    assert [j["ref"] for j in data["legacy_jobs"]] == ["20261201-old"]
    assert "app1" in data["projects"] and "20261201-old" not in data["projects"]
    assert data["projects"]["app1"]["pending_inputs"] == ["in/app1/c.mp4", "in/app1/d.mov"]


# --------------------------------------------------------------------------- detection


def test_detect_explicit_and_path(two_projects):
    ws = wc.current_workspace()
    data = projects.discover(ws)
    assert projects.detect_project(data, explicit="App1").project == "app1"
    det = projects.detect_project(data, paths=["in/Marca X/teaser/t.mp4"], workspace=ws)
    assert det.project == "marca-x" and det.reason == "path"


def test_detect_single_candidate_with_pending_inputs(two_projects):
    write_json(two_projects / "jobs" / "marca-x" / "20261217-teaser" / "job.json",
               {"id": "20261217-teaser", "project": "marca-x", "inputs": ["in/Marca X/teaser/t.mp4"]})
    det = projects.detect_project(projects.discover(wc.current_workspace()))
    assert det.project == "app1" and det.reason == "only-pending"


def test_detect_ambiguous_returns_valid_question(two_projects):
    det = projects.detect_project(projects.discover(wc.current_workspace()))
    assert det.project is None and det.candidates == ["app1", "marca-x"]
    question = projects.project_question(det.candidates, language="es")
    assert q.validate_questions([question]) == []
    assert len(question["header"]) <= 12
    assert [o["label"] for o in question["options"]] == ["app1", "marca-x"]


def test_detect_unknown_explicit_project_is_an_error(two_projects):
    with pytest.raises(wc.WorkflowError):
        projects.detect_project(projects.discover(wc.current_workspace()), explicit="nope")


# ---------------------------------------------------------------------------- assets


def test_asset_dirs_chain_order(two_projects):
    ws = wc.current_workspace()
    chain = wc.asset_dirs("fonts", "app1", ws)
    assert chain == [("project", ws.root / "fonts" / "app1"), ("shared", ws.root / "fonts" / "_shared"),
                     ("root", ws.root / "fonts")]
    assert [s for s, _ in wc.asset_dirs("fonts", None, ws)] == ["shared", "root"]
    with pytest.raises(ValueError):
        wc.asset_dirs("in", "app1", ws)


def test_resolve_assets_project_wins_and_projects_never_mix(two_projects):
    ws = wc.current_workspace()
    found = wc.resolve_assets("fonts", "app1", [".ttf", ".otf"], ws)
    by_name = {a["name"]: a for a in found}
    assert sorted(by_name) == ["Anton-Regular.ttf", "Brand-Bold.ttf", "Loose-Regular.otf"]
    assert by_name["Brand-Bold.ttf"]["scope"] == "project"
    assert by_name["Brand-Bold.ttf"]["path"].read_bytes() == b"app1"
    assert by_name["Loose-Regular.otf"]["scope"] == "root"
    assert "Marca-Black.ttf" not in by_name  # other project's font never leaks
    marca = {a["name"] for a in wc.resolve_assets("fonts", "marca-x", ["*.ttf"], ws)}
    assert marca == {"Marca-Black.ttf", "Brand-Bold.ttf", "Anton-Regular.ttf"}
    shared_only = {a["name"]: a["scope"] for a in wc.resolve_assets("fonts", None, [".ttf"], ws)}
    assert shared_only == {"Brand-Bold.ttf": "shared", "Anton-Regular.ttf": "shared"}


# ----------------------------------------------------------------------- layered config


def test_layered_config_precedence_and_sources(two_projects):
    write_json(two_projects / "workflow.config.json", {"default_preset": "podcast", "delivery": {"crf": 18}})
    write_json(two_projects / "in" / "app1" / "workflow.config.json",
               {"default_preset": "product-ugc", "canvas": {"fps": 60}, "delivery": {"preset": "medium"}})
    write_json(two_projects / "in" / "app1" / "promo" / "workflow.config.json", {"delivery": {"crf": 14}})
    cfg, sources, warnings = wc.load_effective_config("app1", "promo", {"canvas": {"fps": 50}})
    assert sources == ["defaults", "workflow.config.json", "in/app1/workflow.config.json",
                       "in/app1/promo/workflow.config.json", "cli"]
    assert cfg["default_preset"] == "product-ugc"
    assert cfg["delivery"]["crf"] == 14 and cfg["delivery"]["preset"] == "medium"
    assert cfg["delivery"]["video_codec"] == "libx264"  # deep merge keeps siblings
    assert cfg["canvas"]["fps"] == 50 and cfg["canvas"]["width"] == 1080
    assert warnings == []
    other, other_sources, _ = wc.load_effective_config("marca-x")
    assert other["default_preset"] == "podcast" and other["canvas"]["fps"] == 30
    assert other_sources == ["defaults", "workflow.config.json"]


def test_layered_config_lists_replace(two_projects):
    write_json(two_projects / "in" / "app1" / "workflow.config.json",
               {"resolution_ladder": [{"name": "1080p", "width": 1080, "height": 1920}]})
    cfg, _, _ = wc.load_effective_config("app1")
    assert cfg["resolution_ladder"] == [{"name": "1080p", "width": 1080, "height": 1920}]


def test_layered_config_watermark_is_always_off(two_projects):
    write_json(two_projects / "in" / "app1" / "workflow.config.json", {"watermark": {"allowed": True}})
    cfg, _, warnings = wc.load_effective_config("app1")
    assert cfg["watermark"]["allowed"] is False
    assert any("watermark" in w for w in warnings)


@pytest.mark.parametrize("override, fragment", [
    ({"resolution_ladder": [{"name": "720p", "width": 720, "height": 1280}]}, "1080x1920"),
    ({"resolution_ladder": [{"name": "sq", "width": 2160, "height": 2160}]}, "9:16"),
    ({"canvas": {"width": 1920, "height": 1080}}, "9:16"),
    ({"canvas": {"aspect": "16:9"}}, "9:16"),
])
def test_layered_config_guardrails_reject_overrides(two_projects, override, fragment):
    write_json(two_projects / "in" / "app1" / "workflow.config.json", override)
    with pytest.raises(wc.WorkflowError) as exc:
        wc.load_effective_config("app1")
    assert fragment in str(exc.value) and "in/app1/workflow.config.json" in str(exc.value)


def test_layered_config_unknown_keys_warn(two_projects):
    write_json(two_projects / "in" / "app1" / "workflow.config.json",
               {"delivry": {"crf": 1}, "delivery": {"crff": 2}, "_comment": "ok"})
    _, _, warnings = wc.load_effective_config("app1")
    assert any("delivry" in w for w in warnings) and any("delivery.crff" in w for w in warnings)
    assert not any("_comment" in w for w in warnings)


def test_layered_config_invalid_json_is_a_clear_error(two_projects):
    (two_projects / "in" / "app1" / "workflow.config.json").write_text("{nope")
    with pytest.raises(wc.WorkflowError) as exc:
        wc.load_effective_config("app1")
    assert "in/app1/workflow.config.json" in str(exc.value)


def test_load_config_stays_backward_compatible(tmp_path):
    cfg_path = tmp_path / "c.json"
    cfg_path.write_text(json.dumps({"canvas": {"fps": 60}}))
    assert wc.load_config(cfg_path)["canvas"]["fps"] == 60


# ----------------------------------------------------------------------- jobs / outputs


def test_project_job_dirs_and_outputs_never_collide(two_projects):
    ws = wc.current_workspace()
    a, uid_a = wc.claim_job_dir("app1", "promo", "20261217", ws)
    b, uid_b = wc.claim_job_dir("app1", "promo", "20261217", ws)
    c, uid_c = wc.claim_job_dir("marca-x", "promo", "20261217", ws)
    assert a == ws.root / "jobs" / "app1" / f"20261217-promo-{uid_a}" and a.is_dir()
    assert b.name == f"20261217-promo-{uid_b}" and c == ws.root / "jobs" / "marca-x" / f"20261217-promo-{uid_c}"
    assert len({uid_a, uid_b, uid_c}) == 3
    job_a = {"id": a.name, "project": "app1", "edit": "promo"}
    job_c = {"id": c.name, "project": "marca-x", "edit": "promo"}
    assert wc.deliverable_dir(job_a, ws) == ws.root / "out" / "app1" / "promo"
    assert wc.deliverable_dir(job_c, ws) == ws.root / "out" / "marca-x" / "promo"
    variant = {"id": "x", "project": "app1", "edit": wc.edit_id("Promo", "Version B")}
    assert variant["edit"] == "promo-version-b"
    assert wc.deliverable_dir(variant, ws) == ws.root / "out" / "app1" / "promo-version-b"
    legacy = {"id": "20261201-old", "slug": "old"}
    assert wc.deliverable_dir(legacy, ws) == ws.root / "out" / "20261201-old"
    assert wc.deliverable_slug(job_a) == "promo" and wc.deliverable_slug(legacy) == "old"


def _job(root, rel, **data):
    write_json(root / "jobs" / rel / "job.json", {"id": rel.split("/")[-1], **data})
    return root / "jobs" / rel


def test_resolve_job_qualified_suffix_path_and_legacy(two_projects):
    a = _job(two_projects, "app1/20261217-promo", project="app1")
    m = _job(two_projects, "Marca X/20261217-promo", project="marca-x")
    t = _job(two_projects, "marca-x/20261217-teaser", project="marca-x")
    legacy = _job(two_projects, "20261201-old")
    assert wc.resolve_job("app1/20261217-promo") == a
    assert wc.resolve_job("app1/promo") == a
    assert wc.resolve_job("marca-x/20261217-promo") == m  # slug of the folder name
    assert wc.resolve_job("teaser") == t
    assert wc.resolve_job("20261201-old") == legacy and wc.resolve_job("old") == legacy
    assert wc.resolve_job(str(a)) == a
    with pytest.raises(wc.WorkflowError) as exc:
        wc.resolve_job("promo")
    assert "app1/20261217-promo" in str(exc.value) and "marca-x/20261217-promo" in str(exc.value)
    with pytest.raises(wc.WorkflowError):
        wc.resolve_job("missing")
    assert wc.job_ref(a) == "app1/20261217-promo" and wc.job_ref(legacy) == "20261201-old"
