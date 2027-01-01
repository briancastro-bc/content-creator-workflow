"""Business space (training/<project>/negocio/) and jobs of videos made from scratch."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import cli, run_together, touch

import business
import wf
import wf_common as wc

NAMES = sorted(p.name for p in business.TEMPLATES.glob("*.md"))


def space(root: Path, project: str = "app1") -> Path:
    return root / "training" / project / "negocio"


def create(project: str = "app1") -> int:
    return wf.main(["business", "--project", project, "--create"])


def state(capsys, project: str = "app1") -> dict:
    capsys.readouterr()
    assert wf.main(["business", "--project", project, "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def test_create_copies_the_templates_and_training_lists_them(two_projects, capsys):
    assert create() == 0
    assert NAMES and sorted(p.name for p in space(two_projects).iterdir()) == NAMES
    capsys.readouterr()
    assert wf.main(["training", "--project", "app1"]) == 0
    listed = capsys.readouterr().out
    assert all(f"training/app1/negocio/{name}" in listed for name in NAMES)


def test_create_keeps_existing_files_and_restores_a_missing_one(two_projects, capsys):
    create()
    (space(two_projects) / "voz.md").write_text("# Mi voz\n", encoding="utf-8")
    (space(two_projects) / "marca.md").unlink()
    assert state(capsys)["missing"] == ["marca.md"]
    assert create() == 0
    assert (space(two_projects) / "voz.md").read_text(encoding="utf-8") == "# Mi voz\n"
    assert state(capsys)["missing"] == []


def test_new_business_is_a_project_without_warnings(two_projects, capsys):
    assert create("Salón Ñandú") == 0
    assert (two_projects / "in" / "salon-nandu").is_dir()
    capsys.readouterr()
    assert wf.main(["projects", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert "salon-nandu" in data["projects"]
    assert not [w for w in data["warnings"] if w.get("project") == "salon-nandu"]


def test_existing_spelling_of_the_folders_is_reused(two_projects):
    (two_projects / "training" / "Marca X").mkdir(parents=True)
    assert create("marca-x") == 0
    assert (space(two_projects, "Marca X") / "voz.md").exists()
    assert not (two_projects / "in" / "marca-x").exists()  # in/Marca X/ is that project


def test_unknown_project_without_create_changes_nothing(two_projects, capsys):
    assert wf.main(["business", "--project", "ap1"]) == 1
    error = capsys.readouterr().err
    assert "app1" in error and "--create" in error
    assert not (two_projects / "training").exists() and not (two_projects / "in" / "ap1").exists()


def test_project_without_space_says_how_to_create_it(two_projects, capsys):
    assert wf.main(["business", "--project", "app1"]) == 0
    assert "--create" in capsys.readouterr().out


def test_sections_to_define_names_each_section_once():
    text = "# Voz\n\n## Trato\n\n(por definir)\n\n## Tono\n\nserena\n\n### Detalle\n(por definir)\n(por definir)\n"
    assert business.sections_to_define(text) == ["Trato", "Detalle"]


def test_state_drops_what_the_user_defined(two_projects, capsys):
    create()
    before = {Path(f["path"]).name: f["to_define"] for f in state(capsys)["files"]}
    logs = {"piezas.md", "resultados.md"}  # they grow with the videos: nothing to define
    assert {name for name in NAMES if not before[name]} == logs
    voz = space(two_projects) / "voz.md"
    voz.write_text(voz.read_text(encoding="utf-8").replace(business.TO_DEFINE, "listo"), encoding="utf-8")
    after = {Path(f["path"]).name: f["to_define"] for f in state(capsys)["files"]}
    assert after == {**before, "voz.md": []}
    assert wf.main(["business", "--project", "app1"]) == 0
    out = capsys.readouterr().out
    rows = [line.split() for line in out.splitlines()]
    assert ["voz.md", "nothing", "to", "define"] in rows and "ask the user" in out


def test_hidden_files_are_not_part_of_the_space(two_projects, capsys):
    create()
    for name in (".voz.97fc54562167.tmp.md", "._marca.md"):  # a write in progress, metadata of macOS
        (space(two_projects) / name).write_text(business.TO_DEFINE, encoding="utf-8")
    assert [Path(f["path"]).name for f in state(capsys)["files"]] == NAMES


def test_colours_hashtags_and_code_are_not_titles():
    text = ("# Marca\n\n## Fondos\n\n#FFFFFF y #F5F0E8\n(por definir)\n\n## Texto\n\n#salon #cali\n(por definir)\n\n"
            "## Plantilla\n\n```markdown\n# <título>\n```\n\n(por definir)\n")
    assert business.sections_to_define(text) == ["Fondos", "Texto", "Plantilla"]


@pytest.mark.parametrize("name", ["", "_shared", ".oculto", "in/salon", "日本", "ap1"])
def test_create_refuses_what_is_not_a_new_project(two_projects, capsys, name):
    before = sorted(two_projects.rglob("*"))
    assert create(name) == 1
    assert sorted(two_projects.rglob("*")) == before
    assert name != "ap1" or "app1" in capsys.readouterr().err  # a typo: it says which one it may be


def test_space_in_another_spelling_of_the_folder_is_the_one_used(two_projects, capsys):
    (two_projects / "training" / "salon-nandu").mkdir(parents=True)
    touch(two_projects / "training" / "Salón Ñandú" / "negocio" / "voz.md", "# Mi voz\n".encode())
    assert [Path(f["path"]).name for f in state(capsys, "salon-nandu")["files"]] == ["voz.md"]
    assert create("salon-nandu") == 0
    assert not (two_projects / "training" / "salon-nandu" / "negocio").exists()


def test_row_goes_at_the_end_of_the_table(two_projects, capsys):
    def add(name: str, *cells: str) -> int:
        return wf.main(["business", "--project", "app1", "--add", name, *cells])

    assert add("piezas", "a", "b", "c", "d") == 1 and "--create" in capsys.readouterr().err
    create()
    assert add("resultados.md", "12 ene", "El cupo", "Reels", "¿Otra vez?", "3", "1200", "410", "33", "12", "5 | 2 dudas") == 0
    table, rest = (space(two_projects) / "resultados.md").read_text(encoding="utf-8").split("\n\n## ")
    assert table.endswith("| 12 | 5 \\| 2 dudas |") and rest.startswith("Qué aprendimos")
    capsys.readouterr()
    assert add("resultados", "12 ene", "El cupo") == 1 and "Alcance" in capsys.readouterr().err  # names the columns
    assert add("voz", "serena") == 1  # only the files that grow with the videos


def test_rows_of_parallel_agents_are_all_kept(two_projects, tmp_path):
    create()
    bodies = [cli("business", "--project", "app1", "--add", "piezas", f"Pieza {i}", "jobs/x", "Se copia", "Promo")
              for i in range(4)]
    assert [code for code, _, _ in run_together(tmp_path, bodies)] == [0] * 4
    text = (space(two_projects) / "piezas.md").read_text(encoding="utf-8")
    assert all(f"| Pieza {i} | jobs/x | Se copia | Promo |" in text for i in range(4))


def test_parallel_agents_create_one_space(two_projects, tmp_path):
    results = run_together(tmp_path, [cli("business", "--project", "nuevo", "--create")] * 4)
    assert [code for code, _, _ in results] == [0] * 4
    created = [line for _, _, err in results for line in err.splitlines() if "Created" in line]
    assert len(created) == len(NAMES) == len(list(space(two_projects, "nuevo").iterdir()))


def test_agents_are_told_about_every_file_of_the_space():
    guide = (wc.ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert [name for name in NAMES if f"`{name}`" not in guide] == []


# ---------------------------------------------------------------- videos without footage


def test_job_without_footage(two_projects, capsys):
    create("salon")
    capsys.readouterr()
    argv = ["--agent", "a1", "new", "El cupo", "--project", "salon", "--no-footage", "--variant", "B", "--json"]
    assert wf.main(argv) == 0
    job = json.loads(capsys.readouterr().out)["jobs"][0]
    assert job["edit"] == "el-cupo-b"
    assert wc.load_job(two_projects / job["path"])["inputs"] == []
    assert wf.main(argv) == 2  # same edit twice: the user decides
    assert wf.main(["--agent", "a1", "ingest", job["uid"]]) == 1
    assert "--no-footage" in capsys.readouterr().err


def test_job_without_footage_asks_nothing_about_a_recording(two_projects, capsys):
    def asked(*argv: str) -> tuple[dict, str]:
        capsys.readouterr()
        assert wf.main(["--agent", "a1", "new", *argv, "--project", "app1", "--json"]) == 0
        job = two_projects / json.loads(capsys.readouterr().out)["jobs"][0]["path"]
        questions = json.loads((job / "questions.json").read_text(encoding="utf-8"))
        return ({q["id"]: [o["label"] for o in q["options"]] for q in questions},
                (job / "notes.md").read_text(encoding="utf-8"))

    edited, notes = asked("--edit", "promo")
    assert "ffmpeg" in edited["engine"] and "original-audio" in edited["music"] and "- preset: (pending" in notes
    scratch, notes = asked("Idea", "--no-footage")
    assert set(edited) - set(scratch) == {"preset"} and "preset" not in notes
    assert "ffmpeg" not in scratch["engine"] and "original-audio" not in scratch["music"]
    _, notes = asked("Otra", "--no-footage", "--preset", "product-ugc")
    assert "- preset: product-ugc" in notes  # what the user did say stays


@pytest.mark.parametrize("title", ["Promo", "c"])  # in/app1/promo/ and in/app1/c.mp4
def test_job_without_footage_does_not_take_the_name_of_one_with_footage(two_projects, capsys, title):
    assert wf.main(["--agent", "a1", "new", title, "--project", "app1", "--no-footage"]) == 1
    assert "another title" in capsys.readouterr().err


def test_job_without_footage_is_not_listed_as_a_variant_of_an_edit(two_projects, capsys):
    assert wf.main(["--agent", "a1", "new", "Promo de verano", "--project", "app1", "--no-footage"]) == 0
    capsys.readouterr()
    assert wf.main(["status", "--project", "app1"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "promo-de-verano" in lines[lines.index("  other jobs (loose inputs or no footage)") + 1]
    assert wf.main(["projects"]) == 0
    assert "edit promo: 2 input(s), 0 job(s)" in capsys.readouterr().out


def test_project_without_media_is_told_about_videos_from_scratch(two_projects, capsys):
    create("salon")
    assert wf.main(["--agent", "a1", "new", "Idea", "--project", "salon"]) == 1
    assert "--no-footage" in capsys.readouterr().err


def test_job_without_footage_ignores_pending_media(two_projects, capsys):
    assert wf.main(["--agent", "a1", "new", "Idea", "--project", "app1", "--no-footage", "--json"]) == 0
    job = json.loads(capsys.readouterr().out)["jobs"][0]
    assert wc.load_job(two_projects / job["path"])["inputs"] == []


@pytest.mark.parametrize("argv", [["--project", "app1"], ["Idea"], ["Idea", "--project", "app1", "--edit", "promo"],
                                  ["Idea", "--project", "app1", "--inputs", "in/app1/c.mp4"]])
def test_job_without_footage_needs_title_and_project_only(two_projects, argv):
    assert wf.main(["--agent", "a1", "new", "--no-footage", *argv]) == 1
    assert not list((two_projects / "jobs").rglob("job.json"))


def test_hand_written_file_in_another_encoding_does_not_break_the_check(two_projects, capsys):
    create()
    touch(space(two_projects) / "voz.md", "# Voz\n\n## Trato\n\ntú\n".encode("latin-1"))
    assert next(f for f in state(capsys)["files"] if f["path"].endswith("voz.md"))["to_define"] == []
