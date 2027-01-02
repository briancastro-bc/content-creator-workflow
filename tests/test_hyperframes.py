"""Bridge to the HyperFrames CLI, with a fake one (no Node, no ffmpeg)."""

from __future__ import annotations

import json
import os
import sys
import textwrap
import unicodedata
from types import SimpleNamespace

import pytest

import hyperframes
import wf_common as wc
from conftest import touch
from hyperframes import Sound

FAKE_CLI = """
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
history = Path(os.environ["HYPERFRAMES_HISTORY_ROOT"])
Path(os.environ["CALLS"]).open("a").write(json.dumps(
    {"args": args, "cwd": os.getcwd(), "history": str(history),
     "no_warm": os.environ.get("HYPERFRAMES_NO_WARM_CHECK")}) + "\\n")
if args[0] == "check":
    print(json.dumps({"ok": False}))
    sys.exit(1)
if args[0] == "info":
    if os.environ.get("LASTS"):
        print(json.dumps({"ok": True, "duration": float(os.environ["LASTS"]), "elements": 3}))
        sys.exit(0)
    print(json.dumps({"ok": False, "error": "No composition found", "fix": "Run it in a project"}))
    sys.exit(1)
if args[0] == "broken":
    print("line 1\\nline 2\\nline 3\\nCannot find the film", file=sys.stderr)
    sys.exit(1)
if args[0] == "crash":
    print("node:internal\\n  throw err\\nError: Cannot find module x\\n    at a\\n    at b\\n}\\n\\nNode.js v22", file=sys.stderr)
    sys.exit(1)
if "--export-mix" in args:
    if os.environ.get("MUTE"):
        sys.exit(os.environ["MUTE"])
    Path(args[args.index("--export-mix") + 1]).write_bytes(b"mix")
if args[0] == "snapshot":
    out = Path(args[args.index("-o") + 1])
    out.mkdir(parents=True, exist_ok=True)
    frames = []
    for at in args[args.index("--at") + 1].split(","):
        (out / f"at-{at}s.png").write_text(at)
        frames.append({"path": str(out / f"at-{at}s.png"), "time": float(at)})
    print(json.dumps({"frames": frames[:int(os.environ.get("TAKES", 99))]}))
"""


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """The calls that the fake CLI received; ``node`` is this Python."""
    script, calls = tmp_path / "cli.py", tmp_path / "calls.jsonl"
    script.write_text(textwrap.dedent(FAKE_CLI), encoding="utf-8")
    monkeypatch.setattr(hyperframes.shutil, "which", lambda name: sys.executable)
    monkeypatch.setenv("HYPERFRAMES_CLI_ENTRY", str(script))
    monkeypatch.setenv("CALLS", str(calls))
    return lambda: [json.loads(line) for line in calls.read_text().splitlines()]


def test_project_dir_needs_an_index(tmp_path):
    with pytest.raises(wc.WorkflowError, match="index.html"):
        hyperframes.project_dir(tmp_path)
    page = touch(tmp_path / "index.html")
    assert hyperframes.project_dir(tmp_path) == hyperframes.project_dir(page) == tmp_path.resolve()


def test_query_runs_in_the_project_and_reads_the_answer_of_a_failed_check(tmp_path, cli):
    copy = tmp_path / "clone" / "film"
    copy.mkdir(parents=True)
    assert hyperframes.query(copy, "check", "a.html") == {"ok": False}
    assert cli() == [{"args": ["check", "a.html", "--json"], "cwd": str(copy.resolve()),
                      "history": str(tmp_path / "clone" / "history"),  # it goes away with the clone
                      "no_warm": "1"}]  # and no browser waits for the next command


def test_a_command_without_an_answer_says_why(tmp_path, cli):
    with pytest.raises(wc.WorkflowError, match=r"broken failed \(exit 1\): .*Cannot find the film"):
        hyperframes.query(tmp_path, "broken")
    with pytest.raises(wc.WorkflowError, match=r"crash failed \(exit 1\): Error: Cannot find module x$"):
        hyperframes.query(tmp_path, "crash")
    with pytest.raises(wc.WorkflowError, match=r"info: No composition found \(Run it in a project\)"):
        hyperframes.duration(tmp_path)


def test_duration_is_the_one_that_the_page_declares(tmp_path, cli, monkeypatch):
    monkeypatch.setenv("LASTS", "12.5")
    assert hyperframes.duration(tmp_path) == 12.5


def test_without_node_the_error_says_what_to_install(tmp_path, monkeypatch):
    monkeypatch.setattr(hyperframes.shutil, "which", lambda name: None)
    with pytest.raises(wc.MissingDependency, match="Node"):
        hyperframes.run(tmp_path, "info")


def test_the_launcher_of_the_skill_is_the_default(tmp_path, monkeypatch):
    monkeypatch.delenv("HYPERFRAMES_CLI_ENTRY", raising=False)
    monkeypatch.setattr(hyperframes.shutil, "which", lambda name: "node")
    ran = []
    monkeypatch.setattr(wc, "run", lambda cmd, **kwargs: ran.append(cmd))
    hyperframes.run(tmp_path, "info")
    assert ran == [["node", str(hyperframes.LAUNCHER), "info"]] and hyperframes.LAUNCHER.is_file()


def test_a_command_that_never_ends(tmp_path, cli, monkeypatch):
    monkeypatch.setattr(hyperframes, "TIMEOUT", 0.001)
    with pytest.raises(wc.WorkflowError, match="info did not finish"):
        hyperframes.duration(tmp_path)


def test_export_mix(tmp_path, cli, monkeypatch):
    assert hyperframes.export_mix(tmp_path, tmp_path / "a.m4a").read_bytes() == b"mix"
    monkeypatch.setenv("MUTE", "No audio tracks in this composition")
    assert hyperframes.export_mix(tmp_path, tmp_path / "b.m4a") is None
    monkeypatch.setenv("MUTE", "Source not found for audio element a")
    with pytest.raises(wc.WorkflowError, match="Source not found"):
        hyperframes.export_mix(tmp_path, tmp_path / "b.m4a")


def test_photos_are_numbered_in_the_order_of_the_moments(tmp_path, cli, monkeypatch):
    pattern = hyperframes.photos(tmp_path, [0.0, 1 / 3], tmp_path / "photos")
    assert pattern == tmp_path / "photos" / "%04d.png"
    assert [(tmp_path / "photos" / f"000{i}.png").read_text() for i in (0, 1)] == ["0.000000", "0.333333"]
    monkeypatch.setenv("TAKES", "1")
    with pytest.raises(wc.WorkflowError, match="1 pictures of 2"):
        hyperframes.photos(tmp_path, [0.0, 1.0], tmp_path / "more")


def _item(ref="#vo", file="../assets/vo.wav", **data):
    return {"ref": ref, "file": file, "error": None, "placement": {"start": 1, "end": 3, "playbackRate": 2, "volume": 0.5},
            "window": {"from": 0.5, "to": 4.5}, **data}


def _seen(name="vo", file="assets/vo.wav", group="", off=False, ramp=False):
    return {"id": name, "file": file, "group": group, "off": off, "ramp": ramp}


def test_parse_sounds_takes_the_times_from_the_command_and_the_file_from_the_page():
    page = [_seen("music"), _seen(file="compositions/assets/vo.wav", group="voiceover", ramp=True)]
    (sound,) = hyperframes.parse_sounds({"items": [_item()]}, page)
    assert sound == Sound("#vo", "compositions/assets/vo.wav", 1, 3, 0.5, 4.5, 2, 0.5, "voiceover", True) and sound.id == "vo"
    (plain,) = hyperframes.parse_sounds({"items": [_item(placement={"start": 0, "end": 9})]}, [_seen()])
    assert (plain.rate, plain.volume) == (1.0, 1.0)
    assert hyperframes.parse_sounds({}, []) == []


def test_what_the_mix_leaves_out_is_not_a_sound_of_the_film():
    broken = {"error": "file not found", "window": None}
    items = [_item("#muted"), _item("#take", error="no audio stream", window=None), _item("#hidden", **broken)]
    assert hyperframes.parse_sounds({"items": items}, [_seen("muted", off=True), _seen("take"), _seen("hidden", off=True)]) == []


@pytest.mark.parametrize("item, page, says", [
    (_item(error="file not found", window=None), [_seen()], r"#vo does not sound \(../assets/vo.wav\): file not found"),
    (_item("audio/3"), [_seen("hf-audio-0")], "the sound of ../assets/vo.wav has no id"),
    (_item(), [_seen(), _seen(file="two/vo.wav")], "several sounds are called #vo"),
])
def test_a_sound_that_cannot_be_checked_says_why(item, page, says):
    with pytest.raises(wc.WorkflowError, match=says):
        hyperframes.parse_sounds({"items": [item]}, page)
    assert len(hyperframes.parse_sounds({"items": [_item(), _item()]}, [_seen(), _seen()])) == 2  # a composition used twice


def test_a_sound_out_of_the_project_is_told(tmp_path, monkeypatch):
    film = touch(tmp_path / "film" / "assets" / "vo.wav").parent.parent
    touch(tmp_path / "vo.wav")
    monkeypatch.setattr(hyperframes, "query", lambda *args: {"items": [_item()]})
    assert [s.file for s in hyperframes.sounds(film, [_seen()])] == ["assets/vo.wav"]
    for file in ("vo.wav", "../vo.wav", str(tmp_path / "vo.wav")):  # missing, or somewhere else
        with pytest.raises(wc.WorkflowError, match="copy it inside"):
            hyperframes.sounds(film, [_seen(file=file)])


# ------------------------------------------------------------------------------ clone


def _project(root):
    for name in ("index.html", "assets/vo.wav", "compositions/two.html", ".hyperframes/cache", "renders/old.mp4"):
        touch(root / name, name.encode())
    return root


def test_a_clone_can_change_without_touching_the_project(tmp_path):
    project = _project(tmp_path / "film")
    with hyperframes.clone(project, tmp_path / "work") as copy:
        assert sorted(p.relative_to(copy).as_posix() for p in copy.rglob("*") if p.is_file()) == [
            "assets/vo.wav", "compositions/two.html", "index.html"]
        wc.write_bytes_atomic(copy / "assets" / "vo.wav", b"silent")
        wc.write_bytes_atomic(copy / "index.html", b"changed")
        assert (copy / "assets" / "vo.wav").read_bytes() == b"silent"
    assert (project / "assets" / "vo.wav").read_bytes() == b"assets/vo.wav"
    assert (project / "index.html").read_bytes() == b"index.html"
    assert list((tmp_path / "work").iterdir()) == []


def test_silence_never_changes_a_recording(tmp_path, monkeypatch):
    """The clone is made of links to the recordings of the user: this runs the real functions on real files."""
    project, mine = _project(tmp_path / "film"), touch(tmp_path / "recordings" / "vo.wav", b"my voice")
    (project / "assets" / "linked.wav").symlink_to(mine)
    monkeypatch.setattr(wc, "require_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(wc, "run", lambda cmd, **kwargs: open(cmd[-1], "wb").write(b"silent"))
    with hyperframes.clone(project, tmp_path / "work") as copy:
        for name in ("assets/vo.wav", "assets/linked.wav"):
            hyperframes.silence(copy, name)
            assert (copy / name).read_bytes() == b"silent"
        for outside in ("../../../recordings/vo.wav", str(mine)):
            with pytest.raises(wc.WorkflowError, match="out of the project"):
                hyperframes.silence(copy, outside)
    assert mine.read_bytes() == b"my voice" and (project / "assets" / "vo.wav").read_bytes() == b"assets/vo.wav"


def test_the_code_is_copied_and_the_rest_is_linked(tmp_path):
    project = _project(tmp_path / "film")
    with hyperframes.clone(project, tmp_path / "work") as copy:
        assert (copy / "assets" / "vo.wav").samefile(project / "assets" / "vo.wav")
        assert not (copy / "index.html").samefile(project / "index.html")


def test_a_clone_of_a_folder_that_cannot_be_written(tmp_path):
    project = _project(tmp_path / "film")
    recording = project / "assets" / "vo.wav"
    recording.chmod(0o444)
    recording.parent.chmod(0o555)
    try:
        with hyperframes.clone(project, tmp_path / "work") as copy:
            wc.write_bytes_atomic(copy / "assets" / "vo.wav", b"silent")
        assert not list((tmp_path / "work").iterdir()) and recording.stat().st_mode & 0o777 == 0o444
    finally:
        recording.parent.chmod(0o755)


def test_a_clone_follows_links_but_not_in_circles(tmp_path):
    project, shared = _project(tmp_path / "film"), touch(tmp_path / "shared" / "logo.png").parent
    (project / "logos").symlink_to(shared)
    (project / "assets" / "logos").symlink_to(shared)
    (project / "assets" / "again").symlink_to(project)
    (project / "gone.png").symlink_to(tmp_path / "nowhere")
    with hyperframes.clone(project, tmp_path / "work") as copy:
        assert (copy / "logos" / "logo.png").is_file() and (copy / "assets" / "logos" / "logo.png").is_file()
        assert not (copy / "assets" / "again").exists() and not (copy / "gone.png").exists()


def test_the_packages_are_linked_and_only_the_renders_of_the_project_stay_out(tmp_path):
    project = _project(tmp_path / "film")
    for name in ("node_modules/gsap/gsap.js", "assets/renders/logo.png", "assets/node_modules/x.js", ".git/HEAD"):
        touch(project / name)
    with hyperframes.clone(project, tmp_path / "work") as copy:
        assert (copy / "node_modules").is_symlink() and (copy / "node_modules" / "gsap" / "gsap.js").is_file()
        assert (copy / "assets" / "renders" / "logo.png").is_file()
        assert not any((copy / name).exists() for name in ("renders", ".hyperframes", ".git", "assets/node_modules"))


def test_a_render_that_the_film_plays_is_part_of_it(tmp_path):
    project = _project(tmp_path / "film")
    touch(project / "index.html", b'<video src="renders/part%201.mp4">')
    touch(project / "renders" / "part 1.mp4")
    with hyperframes.clone(project, tmp_path / "work") as copy:
        assert [p.name for p in (copy / "renders").iterdir()] == ["part 1.mp4"]
    before = hyperframes.digest(project)
    touch(project / "renders" / "part 1.mp4", b"another render")
    assert hyperframes.digest(project) != before


def test_a_project_that_cannot_be_read_says_why(tmp_path, monkeypatch):
    monkeypatch.setattr(hyperframes.shutil, "copyfile", lambda *a: (_ for _ in ()).throw(PermissionError(13, "denied")))
    with pytest.raises(wc.WorkflowError, match="cannot be copied.*denied"):
        with hyperframes.clone(_project(tmp_path / "film"), tmp_path / "work"):
            pass


def test_a_clone_is_removed_after_an_error_and_after_a_killed_run(tmp_path):
    project, work = _project(tmp_path / "film"), tmp_path / "work"
    touch(work / f"{hyperframes.CLONE_PREFIX}dead" / "film" / "index.html")
    touch(work / "mine" / "index.html")
    with pytest.raises(SystemExit):
        with hyperframes.clone(project, work):
            raise SystemExit(143)
    assert [p.name for p in work.iterdir()] == ["mine"]


def test_a_project_that_contains_its_own_clone(tmp_path):
    project = _project(tmp_path / "film")
    with hyperframes.clone(project, project / "work") as copy:
        assert not list(copy.rglob(f"{hyperframes.CLONE_PREFIX}*"))


def test_a_clone_copies_when_the_disk_has_no_links(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "link", lambda *a, **k: (_ for _ in ()).throw(PermissionError(1, "no links")))
    with hyperframes.clone(_project(tmp_path / "film"), tmp_path / "work") as copy:
        assert (copy / "assets" / "vo.wav").read_bytes() == b"assets/vo.wav"


def test_a_copy_never_fills_the_disk(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "link", lambda *a, **k: (_ for _ in ()).throw(PermissionError(1, "no links")))
    monkeypatch.setattr(hyperframes.shutil, "disk_usage", lambda path: SimpleNamespace(free=hyperframes.MIN_FREE))
    with pytest.raises(wc.WorkflowError, match="cannot be copied.*no room"):
        with hyperframes.clone(_project(tmp_path / "film"), tmp_path / "work"):
            pass


def test_sources_are_the_code_of_the_project(tmp_path):
    project = _project(tmp_path / "film")
    touch(project / "css" / "a.css", "ñ {}".encode())
    touch(project / "node_modules" / "gsap" / "gsap.js")
    assert hyperframes.sources(project) == {"index.html": "index.html", "compositions/two.html": "compositions/two.html",
                                            "css/a.css": "ñ {}"}


@pytest.fixture
def linked(tmp_path):
    """A film that names a composition and a picture, and the composition names a sound and a font."""
    project = _project(tmp_path / "film")
    touch(project / "index.html", b'<div data-composition-src="compositions/two.html"></div><img src="my%20logo.png">')
    touch(project / "compositions" / "two.html", b"<audio src='../assets/vo.wav'><link href='../a.css'>")
    touch(project / "a.css", b"@font-face { src: url(font.woff2) }")
    for name in ("my logo.png", "font.woff2", "notes.md", "index-v1.html"):
        touch(project / name, name.encode())
    return project


@pytest.mark.parametrize("name", ["index.html", "compositions/two.html", "assets/vo.wav", "a.css", "font.woff2", "my logo.png"])
def test_the_digest_changes_with_every_file_that_the_film_names(linked, name):
    before = hyperframes.digest(linked)
    touch(linked / name, (linked / name).read_bytes() + b" ")
    assert hyperframes.digest(linked) != before


@pytest.mark.parametrize("file, written", [
    ("canción.png", "canción.png"), ("my logo (1).png", "my%20logo%20(1).png"), ("Rock & Roll.png", "Rock &amp; Roll.png"),
    ("Logo.PNG", "logo.png")], ids=["a disk that splits the accents", "a URL", "HTML", "another letter case"])
def test_a_name_may_be_written_in_another_way(tmp_path, file, written):
    project = touch(tmp_path / "film" / "index.html", f'<img src="assets/{written}">'.encode()).parent
    picture = touch(project / "assets" / unicodedata.normalize("NFD", file))
    before = hyperframes.digest(project)
    touch(picture, b"another picture")
    assert hyperframes.digest(project) != before


def test_the_digest_does_not_change_with_what_is_not_in_the_film(linked, tmp_path):
    before = hyperframes.digest(linked)
    for name in ("notes.md", "index-v1.html", "renders/new.mp4", ".hyperframes/cache", "snapshots/1.png",
                 "assets_backup/vo.wav", "backup/assets/vo.wav", "backup/a.css", "assets/novo.wav", "assets/o.wav"):
        touch(linked / name, b"other")
    assert hyperframes.digest(linked) == before
    touch(linked / "private.json").chmod(0o000)  # nobody has to read it
    assert hyperframes.digest(linked.rename(tmp_path / "moved")) == before


def test_the_digest_knows_where_each_file_ends(linked):
    before, sound, page = hyperframes.digest(linked), linked / "assets" / "vo.wav", linked / "compositions" / "two.html"
    text = page.read_bytes()
    touch(sound, sound.read_bytes() + text[:1])
    touch(page, text[1:])
    assert hyperframes.digest(linked) != before


@pytest.mark.parametrize("folder, written", [
    ("compositions", "moon.png"), ("assets", "assets/moon.png"), ("assets", "../assets/moon.png"),
], ids=["next to the file that names it", "from the project", "from that file"])
def test_a_path_says_which_of_two_files_with_the_same_name_it_is(tmp_path, folder, written):
    project = touch(tmp_path / "film" / "index.html", b'<div data-composition-src="compositions/two.html"></div>').parent
    touch(project / "compositions" / "two.html", f'<img src="{written}">'.encode())
    moon, other = touch(project / folder / "moon.png"), touch(project / "backup" / "moon.png")
    before = hyperframes.digest(project)
    touch(other, b"another moon")
    assert hyperframes.digest(project) == before
    touch(moon, b"another moon")
    assert hyperframes.digest(project) != before


def test_a_file_is_found_by_its_name_when_its_path_is_put_together_by_the_code(tmp_path):
    project = touch(tmp_path / "film" / "index.html", b"<script>img.src = folder + '/moon.png'</script>").parent
    for folder in ("day", "night"):
        before = hyperframes.digest(touch(project / folder / "moon.png").parent.parent)
        touch(project / folder / "moon.png", b"another moon")
        assert hyperframes.digest(project) != before
