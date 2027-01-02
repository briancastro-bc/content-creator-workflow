"""Bridge to the HyperFrames CLI, for the commands that check a project (``scene``, ``qa --project-dir``).

It starts the CLI as the ``hyperframes`` skill does, through its launcher, or the Node script named by
``HYPERFRAMES_CLI_ENTRY`` (the variable that the helpers of the skills read). Every command runs in a throwaway
copy of the project (``clone``), because HyperFrames writes in the folder that it looks at.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator
from urllib.parse import unquote

import wf_common as wc

LAUNCHER = wc.SKILLS_DIR / "hyperframes" / "scripts" / "plugin-cli.mjs"
NODE_HINT = "Remotion and HyperFrames need Node.js (see: wf.py doctor)."
TIMEOUT = 900  # seconds, per command
CLONE_PREFIX = "wf-clone-"
NOT_COPIED = (".git", "node_modules", ".hyperframes")
WRITTEN_THERE = ("renders", "snapshots")  # by HyperFrames, in the folder of a project: only copied if the film plays them
CODE_EXTS = {".html", ".js", ".mjs", ".css", ".svg", ".json"}
MIN_FREE = 2 << 30  # bytes: a copy never leaves the disk with less
MAX_VOLUME = 3.98  # a data-volume over this one sounds the same


@dataclass(frozen=True)
class Sound:
    """One clip of the film. ``start`` and ``end`` are seconds of the film; ``first`` and ``last``, of the file."""

    name: str  # "#id"
    file: str  # from the folder of the project
    start: float
    end: float
    first: float
    last: float
    rate: float = 1.0
    volume: float = 1.0
    group: str = ""  # its data-audio-group
    ramp: bool = False  # its speed changes on the way, and nothing says where each part of it falls

    @property
    def id(self) -> str:
        return self.name.lstrip("#")


# --------------------------------------------------------------------- the files of a project


def project_dir(path: Path) -> Path:
    """The folder of a project, from it or from its index.html."""
    folder = Path(path).resolve()
    folder = folder.parent if folder.name == "index.html" else folder
    if not (folder / "index.html").is_file():
        raise wc.WorkflowError(f"not a HyperFrames project, it has no index.html: {folder}")
    return folder


def _files(project: Path) -> dict[str, Path]:
    """Files of the project by their path in it, also the ones behind links."""
    found: dict[str, Path] = {}

    def walk(folder: Path, above: tuple[str, ...]) -> None:
        real = os.path.realpath(folder)
        if real in above:  # a link to a folder that contains it
            return
        for path in sorted(folder.iterdir()):
            if path.name in NOT_COPIED or path.name.startswith(CLONE_PREFIX):
                continue
            if path.is_dir():
                walk(path, (*above, real))
            elif path.is_file():
                found[path.relative_to(project).as_posix()] = path

    walk(project, ())
    return found


def _plain(text: str) -> str:
    """To look for names in the code: HTML, a URL and some disks write the same one in their own way."""
    return unicodedata.normalize("NFC", html.unescape(unquote(text))).casefold()


def _says(text: str, name: str) -> bool:
    return name in text and re.search(r"(?<![\w.-])" + re.escape(name), text) is not None


def film_files(project: Path) -> dict[str, Path]:
    """index.html and the files that it names, one after the other, by their path in the project.

    A note, a backup or a render in the folder of the project is not part of the film. A name that the code puts
    together (``frame-${i}.png``) is not found.
    """
    files = {**_files(project), "index.html": project / "index.html"}
    called: dict[str, list[str]] = {}
    for name in files:
        called.setdefault(_plain(Path(name).name), []).append(name)
    film, pending = {}, ["index.html"]
    while pending:
        name = pending.pop()
        if name in film:
            continue
        film[name] = files[name]
        if files[name].suffix.lower() in CODE_EXTS:
            text, folder = _plain(files[name].read_text(encoding="utf-8", errors="replace")), Path(name).parent
            for same in (names for short, names in called.items() if _says(text, short)):
                here = [n for n in same if _says(text, _plain(n)) or _says(text, _plain(os.path.relpath(n, folder)))]
                pending += here or same  # without its path, it may be any of them
    return film


def _link(src: Path, dst: Path) -> None:
    try:
        os.link(os.path.realpath(src), dst)
    except OSError:  # another disk, or a file system without hard links
        if shutil.disk_usage(dst.parent).free - src.stat().st_size < MIN_FREE:
            raise OSError(f"there is no room for {src}") from None
        shutil.copyfile(src, dst)


@contextmanager
def clone(project: Path, parent: Path) -> Iterator[Path]:
    """A throwaway copy of the project inside ``parent``: to run commands in it, and to change it.

    Its pictures, videos and sounds are hard links to the ones of the project: replace a file (``os.replace``), never
    write into it.
    """
    parent.mkdir(parents=True, exist_ok=True)
    for stale in parent.glob(f"{CLONE_PREFIX}*"):  # of a killed run: the caller holds the lock of the job
        shutil.rmtree(stale, ignore_errors=True)
    with tempfile.TemporaryDirectory(prefix=CLONE_PREFIX, dir=parent, ignore_cleanup_errors=True) as tmp:
        copy, modules = Path(tmp) / project.name, project / "node_modules"
        try:
            film = film_files(project)
            for name, path in _files(project).items():
                if name.split("/")[0] in WRITTEN_THERE and name not in film:
                    continue
                (copy / name).parent.mkdir(parents=True, exist_ok=True)
                (shutil.copyfile if path.suffix.lower() in CODE_EXTS else _link)(path, copy / name)
            if modules.is_dir():
                (copy / "node_modules").symlink_to(modules.resolve(), target_is_directory=True)
        except OSError as exc:
            raise wc.WorkflowError(f"the project cannot be copied to look at it: {exc}") from exc
        yield copy


def sources(project: Path) -> dict[str, str]:
    """The code of the project: text of every file by its path."""
    return {name: path.read_text(encoding="utf-8", errors="replace") for name, path in _files(project).items()
            if path.suffix.lower() in CODE_EXTS}


def digest(project: Path) -> str:
    """Changes when index.html does, or one of the files that it names (see ``film_files``)."""
    total = hashlib.sha256()
    for name, path in sorted(film_files(project).items()):
        total.update(os.fsencode(f"{name}\0{path.stat().st_size}\0"))
        with open(path, "rb") as fh:
            for piece in iter(lambda: fh.read(1 << 20), b""):
                total.update(piece)
    return total.hexdigest()


# --------------------------------------------------------------------------- commands, in a copy


def run(copy: Path, *args: str) -> subprocess.CompletedProcess:
    """A command of HyperFrames in a clone.

    The history that it keeps of each project goes away with the clone. It does not leave a browser waiting for the
    next command either: that one will run in another clone.
    """
    node = shutil.which("node")
    if not node:
        raise wc.MissingDependency("node", NODE_HINT)
    entry = os.environ.get("HYPERFRAMES_CLI_ENTRY") or str(LAUNCHER)
    try:
        return wc.run([node, entry, *args], cwd=copy, timeout=TIMEOUT,
                      env={"HYPERFRAMES_HISTORY_ROOT": str(copy.parent / "history"), "HYPERFRAMES_NO_WARM_CHECK": "1"})
    except subprocess.TimeoutExpired as exc:
        raise wc.WorkflowError(f"hyperframes {args[0]} did not finish in {TIMEOUT} s") from exc


def _failure(command: str, proc: subprocess.CompletedProcess) -> wc.WorkflowError:
    lines = (proc.stderr.strip() or proc.stdout.strip()).splitlines()
    said = [line for line in lines if "Error" in line][:1] or lines[-3:]
    return wc.WorkflowError(f"hyperframes {command} failed (exit {proc.returncode}): {' | '.join(said)[:400]}")


def query(copy: Path, *args: str) -> dict:
    """The JSON answer of a command; one that finds problems exits 1 and answers all the same."""
    proc = run(copy, *args, "--json")
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise _failure(args[0], proc)
    if data.get("error"):  # it could not run
        raise wc.WorkflowError(f"hyperframes {args[0]}: {data['error']} ({data.get('fix') or 'no fix given'})")
    return data


def duration(copy: Path) -> float:
    """Seconds that the page declares. They are not the ones of the film when its root has no data-duration."""
    return float(query(copy, "info")["duration"])


def photos(copy: Path, seconds: list[float], folder: Path) -> Path:
    """A picture of the film at each moment, numbered from 0 in ``folder``. Returns the pattern of their names."""
    at = ",".join(f"{t:.6f}" for t in seconds)
    taken = query(copy, "snapshot", ".", "--at", at, "--no-end", "--keep", "-o", str(folder)).get("frames") or []
    if len(taken) != len(seconds):
        raise wc.WorkflowError(f"hyperframes snapshot took {len(taken)} pictures of {len(seconds)}")
    for i, frame in enumerate(taken):
        os.replace(frame["path"], folder / f"{i:04d}.png")
    return folder / "%04d.png"


def export_mix(copy: Path, out: Path) -> Path | None:
    """The sound of the film as the render will mix it, without rendering a frame; None when nothing sounds in it."""
    proc = run(copy, "audio", "--dir", ".", "--export-mix", str(out))
    if "No audio tracks" in proc.stdout + proc.stderr:
        return None
    if proc.returncode or not out.is_file():
        raise _failure("audio --export-mix", proc)
    return out


def parse_sounds(data: dict, page: list[dict]) -> list[Sound]:
    """The sounds of the mix (pure): their times, from ``hyperframes audio --json``; the rest, from what ``page`` tells.

    ``page``: ``{id, file, group, off, ramp}`` of each sound, by scene_page.js. That command also lists what the mix
    leaves out (``off``) and videos without sound. It does not list what plays at volume 0.
    """
    out = []
    for item in data.get("items") or []:
        name, problem = str(item.get("ref")), item.get("error") or ""
        known = [sound for sound in page if f"#{sound['id']}" == name]
        if any(sound != known[0] for sound in known):
            raise wc.WorkflowError(f"several sounds are called {name}: give each one its own id")
        if "no audio stream" in problem or (known and known[0]["off"]):
            continue
        if problem:
            raise wc.WorkflowError(f"{name} does not sound ({item['file']}): {problem[:200]}")
        if not known:
            raise wc.WorkflowError(f"the sound of {item['file']} has no id: give it one, as `hyperframes check` asks")
        clip, part = item["placement"], item["window"]
        out.append(Sound(name, known[0]["file"], clip["start"], clip["end"], part["from"], part["to"],
                         clip.get("playbackRate") or 1.0, clip.get("volume", 1.0), known[0]["group"], known[0]["ramp"]))
    return out


def sounds(copy: Path, page: list[dict]) -> list[Sound]:
    """Every sound of the mix, also the ones of mounted compositions and of videos. ``page``: see ``parse_sounds``."""
    found = parse_sounds(query(copy, "audio", "--dir", ".", "--range", "0,99999", "--only", "kind"), page)
    for sound in found:
        if not _inside(copy, sound.file).is_file():
            raise wc.WorkflowError(f"{sound.name} plays a file that is not in the project, and the render will not play it: copy "
                                   f"it inside (…{sound.file[-60:]})")
    return found


def _inside(copy: Path, file: str) -> Path:
    """A file of the clone, never one out of it: those are the recordings of the user."""
    path = copy / file
    if not path.resolve().is_relative_to(copy.resolve()):
        raise wc.WorkflowError(f"{file} is out of the project: copy it inside")
    return path


def silence(copy: Path, file: str) -> None:
    """Replace a file of the clone with itself without sound: its clips keep their length and their place.

    Only the first track of sound stays, the one that plays: a phone adds another one that ffmpeg cannot read.
    """
    path = _inside(copy, file)
    tmp = wc.temp_sibling(path)
    try:
        wc.run([wc.require_ffmpeg(), "-v", "error", "-i", str(path), "-map", "0:v?", "-map", "0:a:0", "-c:v", "copy",
                "-af", "volume=0", str(tmp)], check=True)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
