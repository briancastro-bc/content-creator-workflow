"""Shared core of the video workflow CLI: paths, config, ffmpeg discovery, probing,
naming/versioning, job storage and the resolution ladder.

Standard library only. Optional tools (ffmpeg, ffprobe, imageio-ffmpeg) are discovered at
runtime; every helper returns ``None`` or raises :class:`MissingDependency` with an install
hint instead of crashing.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from fnmatch import fnmatch
from pathlib import Path
from typing import Any, Callable, Iterable

# ----------------------------------------------------------------------------- paths

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
IN_DIR = ROOT / "in"
OUT_DIR = ROOT / "out"
JOBS_DIR = ROOT / "jobs"
SFX_DIR = ROOT / "sfx"
FONTS_DIR = ROOT / "fonts"
VIDEO_REFS_DIR = ROOT / "video-references"
FRAME_REFS_DIR = ROOT / "frame-references"
SKILLS_DIR = ROOT / ".agents" / "skills"
CONFIG_PATH = ROOT / "workflow.config.json"
SKILL_RENDER = SKILLS_DIR / "content-creator-video-editor" / "scripts" / "render.py"

VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts", ".m2ts", ".3gp"}
AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".aiff", ".aif"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic"}
MEDIA_EXTS = VIDEO_EXTS | AUDIO_EXTS | IMAGE_EXTS

MIN_WIDTH, MIN_HEIGHT = 1080, 1920

UV_HINT = "uv venv .venv && uv pip install --python .venv -r requirements.txt"
FFMPEG_HINT = (
    "Install ffmpeg (sudo apt install ffmpeg | brew install ffmpeg | winget install ffmpeg) "
    f"or the static build via imageio-ffmpeg ({UV_HINT})."
)

DEFAULT_CONFIG: dict[str, Any] = {
    "version": 1,
    "language": "es",
    "default_preset": "random-facts",
    "canvas": {"width": 1080, "height": 1920, "aspect": "9:16", "fps": 30},
    "resolution_ladder": [
        {"name": "4k", "width": 2160, "height": 3840},
        {"name": "2k", "width": 1440, "height": 2560},
        {"name": "1080p", "width": 1080, "height": 1920},
    ],
    "delivery": {
        "container": "mp4", "video_codec": "libx264", "profile": "high", "pix_fmt": "yuv420p",
        "crf": 16, "preset": "slow", "color": "bt709", "audio_codec": "aac",
        "audio_bitrate": "320k", "audio_rate": 48000, "faststart": True,
    },
    "preview": {"width": 540, "height": 960, "crf": 28, "preset": "veryfast"},
    "loudness": {"integrated_lufs": -14, "true_peak_dbtp": -1, "tolerance_lu": 1.5},
    "safe_zone": {"reference_width": 1080, "reference_height": 1920,
                  "top": 250, "bottom": 480, "left": 60, "right": 140},
    "watermark": {"allowed": False},
    "render": {"timeout_seconds": 7200, "min_free_disk_gb": 5},
}


# ---------------------------------------------------------------------------- errors


class WorkflowError(RuntimeError):
    """A user-facing error: the CLI prints it and exits non-zero."""


class MissingDependency(WorkflowError):
    """An optional tool is not installed; ``hint`` tells how to get it."""

    def __init__(self, what: str, hint: str) -> None:
        super().__init__(f"{what} not found. {hint}")
        self.what = what
        self.hint = hint


# --------------------------------------------------------------------------- logging


def eprint(*args: Any) -> None:
    """Print to stderr (progress and diagnostics never pollute JSON on stdout)."""
    print(*args, file=sys.stderr)


def log(msg: str) -> None:
    eprint(f"· {msg}")


def warn(msg: str) -> None:
    eprint(f"! {msg}")


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------- config


def deep_merge(base: dict, override: dict) -> dict:
    """Return a new dict: ``override`` merged recursively over ``base`` (lists replace)."""
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_config(path: Path | None = None) -> dict:
    """Load ``workflow.config.json`` merged over :data:`DEFAULT_CONFIG`.

    Watermarks are a non-negotiable rule, so ``watermark.allowed`` is always forced to False.
    """
    path = Path(path) if path else CONFIG_PATH
    data: dict = {}
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
    cfg = deep_merge(DEFAULT_CONFIG, data)
    cfg["watermark"] = {**cfg.get("watermark", {}), "allowed": False}
    return cfg


# ------------------------------------------------------------------------ json / fs


def read_json(path: Path, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json_atomic(path: Path, data: Any) -> None:
    """Write JSON through a temp file + ``os.replace`` so readers never see half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def rel(path: Path, root: Path | None = None) -> str:
    """Path relative to ``root`` (default: the current workspace) when possible, else absolute."""
    path = Path(path).resolve()
    root = Path(root) if root is not None else current_workspace().root
    try:
        return path.relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def list_media(folder: Path, exts: Iterable[str] = MEDIA_EXTS, recursive: bool = False) -> list[Path]:
    """Sorted media files in ``folder`` (hidden files skipped)."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    exts = {e.lower() for e in exts}
    it = folder.rglob("*") if recursive else folder.iterdir()
    return sorted(p for p in it if p.is_file() and p.suffix.lower() in exts
                  and not any(part.startswith(".") for part in p.relative_to(folder).parts))


def disk_free_gb(path: Path) -> float:
    path = Path(path)
    while not path.exists() and path != path.parent:
        path = path.parent
    return shutil.disk_usage(path).free / 1024**3


# ------------------------------------------------------------------- naming/versions


def slugify(text: str, max_len: int = 60) -> str:
    """ASCII slug safe for Spanish titles: 'Prueba Ñandú' -> 'prueba-nandu'."""
    norm = unicodedata.normalize("NFKD", text)
    ascii_text = "".join(c for c in norm if not unicodedata.combining(c))
    ascii_text = ascii_text.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    slug = slug[:max_len].strip("-")
    return slug or "video"


def next_version(out_dir: Path, slug: str) -> str:
    """Next free version tag (``v01``, ``v02``…) for ``slug`` in ``out_dir``; never reuses one."""
    out_dir = Path(out_dir)
    pattern = re.compile(rf"^{re.escape(slug)}_v(\d+)(?:_|\.|$)")
    highest = 0
    if out_dir.is_dir():
        for p in out_dir.iterdir():
            m = pattern.match(p.name)
            if m:
                highest = max(highest, int(m.group(1)))
    return f"v{highest + 1:02d}"


def output_name(slug: str, version: str, width: int, height: int, suffix: str = "") -> str:
    """Deliverable file name, e.g. ``clip_v01_2160x3840.mp4``."""
    return f"{slug}_{version}_{int(width)}x{int(height)}{suffix}.mp4"


def preview_name(slug: str, version: str) -> str:
    return f"{slug}_{version}_preview.mp4"


def unique_path(path: Path) -> Path:
    """``path`` if free, else ``<stem>_v02<ext>``, ``_v03``… (never overwrite)."""
    path = Path(path)
    if not path.exists():
        return path
    n = 2
    while True:
        candidate = path.with_name(f"{path.stem}_v{n:02d}{path.suffix}")
        if not candidate.exists():
            return candidate
        n += 1


# ------------------------------------------------------------------------ workspace

CATEGORIES = ("in", "out", "jobs", "fonts", "sfx", "video-references", "frame-references")
ASSET_CATEGORIES = ("fonts", "sfx", "video-references", "frame-references")
SHARED = "_shared"
CONFIG_NAME = "workflow.config.json"
# Folders the tools themselves created before projects existed; never a project.
LEGACY_NON_PROJECT = {"sfx": {"generated"}}


def is_reserved(name: str) -> bool:
    """Names starting with ``_`` or ``.`` are reserved (``_shared``, ``.contact``…), never projects."""
    return name.startswith(("_", "."))


@dataclass(frozen=True)
class Workspace:
    """The workflow folders under one root (injectable: tests and ``--root``/``WF_ROOT``)."""

    root: Path

    def dir(self, category: str) -> Path:
        if category not in CATEGORIES:
            raise ValueError(f"unknown category '{category}' ({', '.join(CATEGORIES)})")
        return self.root / category

    @property
    def config_path(self) -> Path:
        return self.root / CONFIG_NAME

    def project_folders(self, category: str, project: str) -> list[Path]:
        """Existing ``<category>/<raw>/`` folders whose slug is ``project`` (spellings may differ)."""
        base = self.dir(category)
        if not base.is_dir():
            return []
        return sorted(p for p in base.iterdir() if p.is_dir() and not is_reserved(p.name)
                      and slugify(p.name) == project)

    def project_dir(self, category: str, project: str) -> Path:
        """Where ``project`` lives in ``category``: an existing spelling (exact slug first) or the slug."""
        found = self.project_folders(category, project)
        exact = [p for p in found if p.name == project]
        return (exact or found or [self.dir(category) / project])[0]


def current_workspace() -> Workspace:
    """Workspace at ``$WF_ROOT`` when set (``wf.py --root`` sets it), else the repository root."""
    env = os.environ.get("WF_ROOT")
    return Workspace(Path(env).expanduser().resolve()) if env else Workspace(ROOT)


def _ws(workspace: Workspace | None) -> Workspace:
    return workspace or current_workspace()


def project_from_path(path: str | Path, workspace: Workspace | None = None) -> str | None:
    """Project slug of a path inside ``<category>/<project>/…``; None for root/reserved/outside paths."""
    ws = _ws(workspace)
    p = Path(path).expanduser()
    p = p if p.is_absolute() else ws.root / p
    try:
        parts = p.resolve().relative_to(ws.root.resolve()).parts
    except ValueError:
        return None
    if len(parts) < 3 or parts[0] not in CATEGORIES or is_reserved(parts[1]):
        return None
    return slugify(parts[1])


def edit_id(name: str, variant: str | None = None) -> str:
    """Edit id: slug of the edit folder / video stem / title, plus ``-<variant>``."""
    base = slugify(name)
    return f"{base}-{slugify(variant)}" if variant else base


def find_edit_dir(project: str, edit: str | None, workspace: Workspace | None = None) -> Path | None:
    """The ``in/<project>/<edit>/`` folder of an edit (by path, folder name or slug)."""
    if not edit:
        return None
    ws = _ws(workspace)
    as_path = Path(edit).expanduser()
    if as_path.is_absolute() or len(as_path.parts) > 1:  # a path such as in/app1/promo
        candidate = as_path if as_path.is_absolute() else ws.root / as_path
        parts = Path(rel(candidate, ws.root)).parts
        if candidate.is_dir() and len(parts) == 3 and parts[0] == "in" \
                and project_from_path(candidate, ws) == project:
            return candidate
        return None
    wanted = slugify(Path(edit).name)
    for folder in ws.project_folders("in", project):
        for sub in sorted(folder.iterdir()):
            if sub.is_dir() and not is_reserved(sub.name) and slugify(sub.name) == wanted:
                return sub
    return None


def asset_dirs(category: str, project: str | None = None,
               workspace: Workspace | None = None) -> list[tuple[str, Path]]:
    """Lookup chain ``[(scope, dir)]``: ``<cat>/<project>/`` → ``<cat>/_shared/`` → ``<cat>/`` root."""
    if category not in ASSET_CATEGORIES:
        raise ValueError(f"'{category}' has no asset chain ({', '.join(ASSET_CATEGORIES)})")
    ws = _ws(workspace)
    chain = [("project", d) for d in ws.project_folders(category, project)] if project else []
    if project and not chain:
        chain = [("project", ws.project_dir(category, project))]
    return chain + [("shared", ws.dir(category) / SHARED), ("root", ws.dir(category))]


def _matches(path: Path, patterns: Iterable[str]) -> bool:
    name = path.name.lower()
    return any(name.endswith(p.lower()) if p.startswith(".") else fnmatch(name, p.lower()) for p in patterns)


def resolve_assets(category: str, project: str | None, patterns: Iterable[str],
                   workspace: Workspace | None = None) -> list[dict]:
    """Assets visible to ``project``: ``[{name, path, scope}]``; project files win on name conflicts.

    ``patterns`` are extensions (``.ttf``) or globs (``*.wav``). Project and ``_shared`` folders are
    read recursively; the category root only for loose files (its sub-folders are other projects).
    """
    patterns = list(patterns)
    seen: dict[str, dict] = {}
    for scope, folder in asset_dirs(category, project, workspace):
        if not folder.is_dir():
            continue
        it = folder.iterdir() if scope == "root" else folder.rglob("*")
        for p in sorted(it):
            parts = p.relative_to(folder).parts
            if not p.is_file() or any(x.startswith(".") for x in parts) or not _matches(p, patterns):
                continue
            seen.setdefault(p.name, {"name": p.name, "path": p, "scope": scope})
    return sorted(seen.values(), key=lambda a: a["name"].lower())


# -------------------------------------------------------------------- layered config


def _unknown_keys(data: dict, reference: dict, prefix: str = "") -> list[str]:
    out: list[str] = []
    for key, value in data.items():
        if key.startswith(("_", "$")):
            continue
        dotted = f"{prefix}{key}"
        if key not in reference:
            out.append(dotted)
        elif isinstance(value, dict) and isinstance(reference[key], dict) and key != "watermark":
            out += _unknown_keys(value, reference[key], dotted + ".")
    return out


def _is_vertical(width: Any, height: Any) -> bool:
    try:
        return int(width) * 16 == int(height) * 9
    except (TypeError, ValueError):
        return False


def guardrail_errors(cfg: dict) -> list[str]:
    """Rules no override may break: 9:16 canvas, every rung 9:16 and >= 1080x1920 (pure)."""
    errors: list[str] = []
    canvas = cfg.get("canvas") or {}
    if canvas.get("aspect") != "9:16" or not _is_vertical(canvas.get("width"), canvas.get("height")):
        errors.append(f"canvas must stay 9:16 vertical (got {canvas.get('width')}x{canvas.get('height')}, "
                      f"aspect {canvas.get('aspect')})")
    rungs = cfg.get("resolution_ladder")
    if not isinstance(rungs, list) or not rungs:
        errors.append("resolution_ladder must be a non-empty list")
        return errors
    for r in rungs:
        if not isinstance(r, dict) or not {"name", "width", "height"} <= set(r):
            errors.append(f"ladder rung {r!r} needs name, width and height")
        elif not _is_vertical(r["width"], r["height"]):
            errors.append(f"ladder rung '{r['name']}' {r['width']}x{r['height']} is not 9:16")
        elif int(r["width"]) < MIN_WIDTH or int(r["height"]) < MIN_HEIGHT:
            errors.append(f"ladder rung '{r['name']}' {r['width']}x{r['height']} is below {MIN_WIDTH}x{MIN_HEIGHT}")
    return errors


def config_layers(project: str | None = None, edit: str | None = None,
                  workspace: Workspace | None = None) -> list[Path]:
    """Config files that may apply, lowest precedence first: global, project, edit."""
    ws = _ws(workspace)
    files = [ws.config_path]
    if project:
        files.append(ws.project_dir("in", project) / CONFIG_NAME)
        edit_dir = find_edit_dir(project, edit, ws)
        if edit_dir is not None:
            files.append(edit_dir / CONFIG_NAME)
    return files


def _read_layer(path: Path, where: str) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise WorkflowError(f"{where}: invalid JSON ({exc})") from exc
    if not isinstance(data, dict):
        raise WorkflowError(f"{where}: must be a JSON object")
    return data


def load_effective_config(project: str | None = None, edit: str | None = None,
                          cli_overrides: dict | None = None,
                          workspace: Workspace | None = None) -> tuple[dict, list[str], list[str]]:
    """``(config, sources, warnings)``: defaults < global < project < edit < CLI (deep merge, lists replace).

    Guardrails: ``watermark.allowed`` is always False (an override trying True only warns);
    a layer that breaks the 9:16 canvas or the ladder raises WorkflowError naming that layer.
    Unknown keys warn (typos).
    """
    ws = _ws(workspace)
    cfg, sources, warnings = copy.deepcopy(DEFAULT_CONFIG), ["defaults"], []
    layers = [(rel(f, ws.root), _read_layer(f, rel(f, ws.root)))
              for f in config_layers(project, edit, ws) if f.is_file()]
    if cli_overrides:
        layers.append(("cli", cli_overrides))
    for where, data in layers:
        warnings += [f"{where}: unknown key '{k}' (typo?)" for k in _unknown_keys(data, DEFAULT_CONFIG)]
        if (data.get("watermark") or {}).get("allowed") is True:
            warnings.append(f"{where}: watermark.allowed=true ignored — watermarks are never allowed")
        cfg = deep_merge(cfg, data)
        cfg["watermark"] = {**(cfg.get("watermark") or {}), "allowed": False}
        errors = guardrail_errors(cfg)
        if errors:
            raise WorkflowError(f"{where} breaks a guardrail: " + "; ".join(errors))
        sources.append(where)
    return cfg, sources, warnings


# ----------------------------------------------------------------------------- jobs


def job_dir(name: str, jobs_dir: Path | None = None) -> Path:
    return Path(jobs_dir or current_workspace().dir("jobs")) / name


def new_job_dir(project: str, edit: str, today: str, workspace: Workspace | None = None) -> Path:
    """Free ``jobs/<project>/<YYYYMMDD>-<edit>[-N]/`` path (not created)."""
    base_dir = _ws(workspace).project_dir("jobs", project)
    candidate, n = base_dir / f"{today}-{edit}", 2
    while candidate.exists():
        candidate = base_dir / f"{today}-{edit}-{n}"
        n += 1
    return candidate


def deliverable_slug(job: dict) -> str:
    """File-name stem of the deliverables: the edit id (project jobs) or the legacy slug."""
    return job.get("edit") or job.get("slug") or job.get("id", "video")


def deliverable_dir(job: dict, workspace: Workspace | None = None) -> Path:
    """``out/<project>/<edit>/`` for project jobs, ``out/<job id>/`` for legacy flat jobs."""
    ws = _ws(workspace)
    if job.get("project"):
        return ws.project_dir("out", job["project"]) / deliverable_slug(job)
    return ws.dir("out") / job["id"]


def list_job_dirs(jobs_dir: Path | None = None) -> list[Path]:
    """Every job folder: ``jobs/<project>/<job>/`` and legacy ``jobs/<job>/`` (reserved names skipped)."""
    jobs_dir = Path(jobs_dir or current_workspace().dir("jobs"))
    found: list[Path] = []
    if not jobs_dir.is_dir():
        return found
    for child in sorted(jobs_dir.iterdir()):
        if not child.is_dir() or is_reserved(child.name):
            continue
        if (child / "job.json").exists():
            found.append(child)
            continue
        found += [g for g in sorted(child.iterdir()) if g.is_dir() and (g / "job.json").exists()]
    return found


def job_ref(job_path: Path, jobs_dir: Path | None = None) -> str:
    """Short reference of a job: ``<project>/<job>`` or the legacy ``<job>``."""
    jobs_dir = Path(jobs_dir or current_workspace().dir("jobs")).resolve()
    path = Path(job_path).resolve()
    if path.parent == jobs_dir:
        return path.name
    if path.parent.parent == jobs_dir:
        return f"{slugify(path.parent.name)}/{path.name}"
    return rel(path)


def _job_keys(path: Path, jobs_dir: Path) -> set[str]:
    """Names a job answers to: ``<job>``, ``<project>/<job>`` (raw and slug) and ``<project>/<edit…>``."""
    if path.parent.resolve() == Path(jobs_dir).resolve():
        return {path.name}
    short = path.name.split("-", 1)[-1]  # drop the YYYYMMDD- prefix
    return {path.name} | {f"{p}/{n}" for p in (path.parent.name, slugify(path.parent.name))
                          for n in (path.name, short)}


def resolve_job(ref: str, jobs_dir: Path | None = None) -> Path:
    """Find a job from a path, ``project/job``, a legacy name, or a unique suffix across projects."""
    jobs_dir = Path(jobs_dir or current_workspace().dir("jobs"))
    as_path = Path(ref).expanduser()
    if (as_path / "job.json").exists():
        return as_path.resolve() if not as_path.is_absolute() else as_path
    direct = jobs_dir / ref
    if (direct / "job.json").exists():
        return direct
    matches = [path for path in list_job_dirs(jobs_dir) if any(k.endswith(ref) for k in _job_keys(path, jobs_dir))]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        refs = ", ".join(job_ref(p, jobs_dir) for p in matches)
        raise WorkflowError(f"Job '{ref}' is ambiguous: {refs} (use <project>/<job>)")
    raise WorkflowError(f"Job '{ref}' not found in {jobs_dir} (list them with: wf.py status)")


def job_config(job: dict, workspace: Workspace | None = None,
               cli_overrides: dict | None = None) -> tuple[dict, list[str], list[str]]:
    """Effective config of a job, recomputed now: layered for project jobs, global for legacy ones."""
    return load_effective_config(job.get("project"), job.get("edit_dir"), cli_overrides, workspace)


def load_job(path: Path) -> dict:
    return read_json(Path(path) / "job.json", default=None) or {}


def save_job(path: Path, job: dict) -> None:
    write_json_atomic(Path(path) / "job.json", job)


def add_history(job: dict, event: str, **data: Any) -> dict:
    """Append a timestamped event to ``job['history']`` (mutates and returns ``job``)."""
    job.setdefault("history", []).append({"at": now_iso(), "event": event, **data})
    return job


# --------------------------------------------------------------------------- ladder


def ladder(config: dict, max_rung: str | None = None, min_rung: str | None = None) -> list[dict]:
    """Resolution rungs, highest first, clipped to ``[min_rung, max_rung]``.

    Rungs below 1080x1920 are never returned; asking for one raises ``ValueError``.
    """
    all_rungs = sorted((dict(r) for r in config.get("resolution_ladder", [])),
                       key=lambda r: int(r["width"]) * int(r["height"]), reverse=True)
    names = {r["name"] for r in all_rungs}
    for wanted in (max_rung, min_rung):
        if wanted is not None and wanted not in names:
            raise ValueError(f"Unknown rung '{wanted}'. Known: {', '.join(r['name'] for r in all_rungs)}")
    valid = [r for r in all_rungs if int(r["width"]) >= MIN_WIDTH and int(r["height"]) >= MIN_HEIGHT]
    valid_names = [r["name"] for r in valid]
    if min_rung is not None and min_rung not in valid_names:
        raise ValueError(f"Rung '{min_rung}' is below the {MIN_WIDTH}x{MIN_HEIGHT} minimum")
    start = valid_names.index(max_rung) if max_rung in valid_names else 0
    if max_rung is not None and max_rung not in valid_names:
        raise ValueError(f"Rung '{max_rung}' is below the {MIN_WIDTH}x{MIN_HEIGHT} minimum")
    end = valid_names.index(min_rung) + 1 if min_rung is not None else len(valid)
    rungs = valid[start:end]
    if not rungs:
        raise ValueError(f"Empty ladder: max rung '{max_rung}' is lower than min rung '{min_rung}'")
    return rungs


# ------------------------------------------------------------------- ffmpeg / probe


def find_ffmpeg() -> str | None:
    """System ffmpeg, else the static binary from imageio-ffmpeg, else None."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001 - any failure means "not available"
        return None


def find_ffprobe() -> str | None:
    return shutil.which("ffprobe")


def require_ffmpeg() -> str:
    exe = find_ffmpeg()
    if not exe:
        raise MissingDependency("ffmpeg", FFMPEG_HINT)
    return exe


def run(cmd: list[str], timeout: float | None = None, check: bool = False,
        cwd: Path | None = None) -> subprocess.CompletedProcess:
    """Run a command capturing text output. With ``check`` a failure raises WorkflowError."""
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                          timeout=timeout, cwd=cwd)
    if check and proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-15:])
        raise WorkflowError(f"Command failed ({proc.returncode}): {' '.join(map(str, cmd[:6]))}…\n{tail}")
    return proc


def parse_rate(value: str | None) -> float | None:
    if not value or value in ("0/0", "N/A"):
        return None
    try:
        if "/" in value:
            num, den = value.split("/", 1)
            return round(float(num) / float(den), 3) if float(den) else None
        return float(value)
    except ValueError:
        return None


HDR_TRANSFERS = {"smpte2084", "arib-std-b67"}


def _empty_info() -> dict:
    return {"duration": None, "width": None, "height": None, "rotation": 0, "fps": None,
            "r_fps": None, "vfr": False, "video_codec": None, "pix_fmt": None, "hdr": False,
            "color_transfer": None, "has_audio": False, "audio_codec": None,
            "sample_rate": None, "channels": None, "tags": {}}


def _is_vfr(avg: float | None, real: float | None) -> bool:
    return bool(avg and real and abs(avg - real) / real > 0.0005)


def _apply_rotation(info: dict) -> None:
    if info["width"] and int(info["rotation"]) % 180 != 0:
        info["width"], info["height"] = info["height"], info["width"]


def parse_ffprobe_json(data: dict) -> dict:
    """Normalize ``ffprobe -show_format -show_streams`` JSON (pure)."""
    info = _empty_info()
    fmt = data.get("format") or {}
    if fmt.get("duration"):
        info["duration"] = round(float(fmt["duration"]), 3)
    info["tags"] = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    for st in data.get("streams") or []:
        if st.get("codec_type") == "video" and info["width"] is None:
            avg, real = parse_rate(st.get("avg_frame_rate")), parse_rate(st.get("r_frame_rate"))
            info.update(width=st.get("width"), height=st.get("height"), fps=avg or real, r_fps=real,
                        vfr=_is_vfr(avg, real), video_codec=st.get("codec_name"),
                        pix_fmt=st.get("pix_fmt"), color_transfer=st.get("color_transfer"))
            info["rotation"] = _rotation_from_stream(st)
            info["hdr"] = st.get("color_transfer") in HDR_TRANSFERS
            for k, v in (st.get("tags") or {}).items():
                info["tags"].setdefault(k.lower(), v)
        elif st.get("codec_type") == "audio" and not info["has_audio"]:
            info.update(has_audio=True, audio_codec=st.get("codec_name"), channels=st.get("channels"),
                        sample_rate=int(st["sample_rate"]) if st.get("sample_rate") else None)
    _apply_rotation(info)
    return info


def _rotation_from_stream(st: dict) -> int:
    tags = st.get("tags") or {}
    try:
        if "rotate" in tags:
            return int(float(tags["rotate"]))
        for side in st.get("side_data_list") or []:
            if "rotation" in side:
                return int(float(side["rotation"]))
    except (TypeError, ValueError):
        return 0
    return 0


def parse_ffmpeg_stderr(text: str) -> dict:
    """Best-effort probe from ``ffmpeg -i`` stderr (used when ffprobe is absent; pure)."""
    info = _empty_info()
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if m:
        h, mi, s = m.groups()
        info["duration"] = round(int(h) * 3600 + int(mi) * 60 + float(s), 3)
    vline = re.search(r"Stream #\S+.*?Video: (.*)", text)
    if vline:
        line = vline.group(1)
        info["video_codec"] = line.split()[0].strip(",")
        pm = re.search(r"\), (\w+)[(,]", line) or re.search(r", (yuv\w+|rgb\w+|nv12|gray\w*)", line)
        if pm:
            info["pix_fmt"] = pm.group(1)
        dm = re.search(r", (\d{2,5})x(\d{2,5})", line)
        if dm:
            info["width"], info["height"] = int(dm.group(1)), int(dm.group(2))
        fm = re.search(r"(\d+(?:\.\d+)?) fps", line)
        tm = re.search(r"(\d+(?:\.\d+)?)k? tbr", line)
        fps = float(fm.group(1)) if fm else None
        tbr = float(tm.group(1)) if tm else None
        info.update(fps=fps, r_fps=tbr, vfr=_is_vfr(fps, tbr))
        info["hdr"] = any(t in line for t in HDR_TRANSFERS)
    rm = re.search(r"rotate\s*:\s*(-?\d+)|rotation of (-?\d+(?:\.\d+)?)", text)
    if rm:
        info["rotation"] = int(float(rm.group(1) or rm.group(2)))
    am = re.search(r"Stream #\S+.*?Audio: (\w+).*?, (\d+) Hz(?:, (\w+))?", text)
    if am:
        channels = {"mono": 1, "stereo": 2}.get(am.group(3) or "", None)
        info.update(has_audio=True, audio_codec=am.group(1), sample_rate=int(am.group(2)), channels=channels)
    for tm in re.finditer(r"^\s{4}(encoder|comment|handler_name|title)\s*:\s*(.+)$", text, re.M):
        info["tags"].setdefault(tm.group(1).lower(), tm.group(2).strip())
    _apply_rotation(info)
    return info


def probe(path: Path) -> dict | None:
    """Probe a media file with ffprobe, else ``ffmpeg -i``; None when neither exists."""
    ffprobe = find_ffprobe()
    if ffprobe:
        proc = run([ffprobe, "-v", "error", "-print_format", "json", "-show_format",
                    "-show_streams", str(path)])
        if proc.returncode == 0:
            return parse_ffprobe_json(json.loads(proc.stdout or "{}"))
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return None
    return parse_ffmpeg_stderr(run([ffmpeg, "-hide_banner", "-i", str(path)]).stderr)


# -------------------------------------------------------------------- contact sheet


def _safe_zone_boxes(zone: dict, tile_w: int, tile_h: int) -> str:
    sx, sy = tile_w / zone["reference_width"], tile_h / zone["reference_height"]
    x, y = round(zone["left"] * sx), round(zone["top"] * sy)
    w = round((zone["reference_width"] - zone["left"] - zone["right"]) * sx)
    h = round((zone["reference_height"] - zone["top"] - zone["bottom"]) * sy)
    return f",drawbox=x={x}:y={y}:w={w}:h={h}:color=red@0.8:t=2"


def contact_sheet_cmd(ffmpeg: str, src: str | Path, dst: str | Path, duration: float | None,
                      cols: int = 4, rows: int = 3, tile_width: int = 270,
                      safe_zone: dict | None = None) -> list[str]:
    """ffmpeg command for a cols x rows thumbnail grid (optional safe-zone guide boxes).

    Diagnostic image only: never part of a deliverable.
    """
    count = cols * rows
    rate = f"{count}/{max(duration or count, 0.1):.3f}"
    tile_h = round(tile_width * 16 / 9)
    vf = f"fps={rate},scale={tile_width}:{tile_h}:force_original_aspect_ratio=decrease," \
         f"pad={tile_width}:{tile_h}:(ow-iw)/2:(oh-ih)/2"
    if safe_zone:
        vf += _safe_zone_boxes(safe_zone, tile_width, tile_h)
    vf += f",tile={cols}x{rows}:padding=4:margin=4"
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-n", "-i", str(src), "-vf", vf,
            "-frames:v", "1", "-q:v", "3", str(dst)]


def make_contact_sheet(src: Path, dst: Path, duration: float | None,
                       safe_zone: dict | None = None) -> Path | None:
    """Write a contact sheet (never overwriting); None when ffmpeg is missing or it fails."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return None
    dst = unique_path(Path(dst))
    dst.parent.mkdir(parents=True, exist_ok=True)
    proc = run(contact_sheet_cmd(ffmpeg, src, dst, duration, safe_zone=safe_zone))
    return dst if proc.returncode == 0 and dst.exists() else None


# ------------------------------------------------------------------------- CLI glue


def standalone_main(add_parser: Callable[[Any], Any], name: str, argv: list[str] | None = None) -> int:
    """Run one module as if it were ``wf.py <name> ...``."""
    parser = argparse.ArgumentParser(prog=f"wf.py {name}")
    sub = parser.add_subparsers(dest="command", required=True)
    add_parser(sub)
    args = parser.parse_args([name, *(sys.argv[1:] if argv is None else argv)])
    return dispatch(args)


def dispatch(args: argparse.Namespace) -> int:
    """Call ``args.func`` turning WorkflowError into a clean message + exit code 1."""
    try:
        return int(args.func(args) or 0)
    except WorkflowError as exc:
        eprint(f"error: {exc}")
        return 1
    except KeyboardInterrupt:
        eprint("interrupted")
        return 130
