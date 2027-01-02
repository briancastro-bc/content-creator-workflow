"""Render a job down the resolution ladder: 4K → 2K → 1080p (never lower).

    wf.py render <job> --engine ffmpeg-skill|remotion|hyperframes|custom
                 [--edit jobs/<job>/edit.json] [--composition ID] [--project-dir DIR]
                 [--cmd "template with {width} {height} {fps} {output} {scale}"]
                 [--preview] [--max-rung 4k] [--min-rung 1080p] [--dry-run]

For each rung (highest first): check free disk, build the engine command, run it with a
timeout, verify the output exists and has the rung's dimensions; on failure log the reason
in job.json and step down. The first success is delivery-encoded into
``out/<project>/<edit>/<edit>_vNN_<W>x<H>.mp4`` (versioned, never overwritten; legacy jobs
without a project keep ``out/<job>/<slug>_vNN_…``). ``--preview`` renders once at the config
preview size into ``…/<edit>_vNN_preview.mp4``. The config is the job's effective config
(global < project < edit), recomputed at render time; its sources are recorded in job.json.
Only the owner of the job renders it, one operation at a time (exit 3 otherwise), and at most
``parallel.max_renders`` (global config) renders run in the workspace: the others queue. The encode
goes to a hidden partial file and gets its version number when it is complete. A queued render
reads edit.json and the config when its turn comes. Every attempt writes to its own file in
renders/, and a timeout, SIGTERM or Ctrl-C stops the engine with everything it started.
For project jobs the ffmpeg-skill engine gets the project's fonts (edit fonts_dir, then
fonts/<project>/, fonts/_shared/, loose fonts/*) flattened into ``jobs/<P>/<job>/work/fonts/``.

Engines:
  ffmpeg-skill  content-creator-video-editor ``render.py`` on a per-rung copy of edit.json
  remotion      ``npx remotion render <composition> <output> --scale <width/1080>``
  hyperframes   ``--cmd`` template (e.g. the HyperFrames render command of the skill)
  custom        ``--cmd`` template
"""

from __future__ import annotations

import argparse
import copy
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

import agents
import delivery
import fonts as fonts_mod
import hyperframes
import identity
import locks
import wf_common as wc

ENGINES = ["ffmpeg-skill", "remotion", "hyperframes", "custom"]
PATH_KEYS_LIST = ("overlays", "sfx")  # lists of {"file": ...}


# ------------------------------------------------------------------- pure planning


def plan_targets(config: dict, max_rung: str | None = None, min_rung: str | None = None,
                 preview: bool = False) -> list[dict]:
    fps = config["canvas"]["fps"]
    if preview:
        p = config["preview"]
        return [{"name": "preview", "width": p["width"], "height": p["height"], "fps": fps, "preview": True}]
    return [{"name": r["name"], "width": r["width"], "height": r["height"], "fps": fps, "preview": False}
            for r in wc.ladder(config, max_rung=max_rung, min_rung=min_rung)]


def _scale_str(width: int, canvas_width: int) -> str:
    s = f"{width / canvas_width:.6f}".rstrip("0").rstrip(".")
    return s or "1"


def build_engine_cmd(engine: str, target: dict, output: Path, *, edit_copy: Path | None = None,
                     composition: str | None = None, template: str | None = None,
                     entry: str | None = None, python: str = sys.executable,
                     skill_render: Path = wc.SKILL_RENDER, canvas_width: int = 1080) -> list[str]:
    """Pure: the command that renders ``target`` with ``engine`` into ``output``."""
    scale = _scale_str(target["width"], canvas_width)
    if engine == "ffmpeg-skill":
        if edit_copy is None:
            raise wc.WorkflowError("ffmpeg-skill needs an edit.json")
        return [python, str(skill_render), str(edit_copy), "--out", str(output), "--no-qa"]
    if engine == "remotion":
        if not composition:
            raise wc.WorkflowError("remotion needs --composition <ID>")
        return ["npx", "remotion", "render", *([entry] if entry else []), composition, str(output),
                "--scale", scale]
    if engine in ("hyperframes", "custom"):
        if not template:
            raise wc.WorkflowError(f"{engine} needs --cmd \"... {{width}} {{height}} {{fps}} {{output}} {{scale}}\"")
        values = {"width": target["width"], "height": target["height"], "fps": target["fps"],
                  "output": str(output), "scale": scale}
        try:
            return [token.format(**values) for token in shlex.split(template)]
        except (KeyError, IndexError, ValueError) as exc:
            raise wc.WorkflowError(f"bad --cmd template placeholder: {exc}") from exc
    raise wc.WorkflowError(f"unknown engine '{engine}' ({', '.join(ENGINES)})")


def _abs(base: Path, value: str) -> str:
    p = Path(value).expanduser()
    return str(p if p.is_absolute() else Path(base) / p)


FLAT_FONT_EXTS = (".ttf", ".otf")


def font_flatten_plan(edit_fonts_dir: Path | None, chain: list[Path]) -> list[Path]:
    """Pure-ish: ttf/otf files to flatten for libass, the edit's own fonts first; one per file name."""
    sources = sorted(p for p in Path(edit_fonts_dir).rglob("*") if p.is_file()) \
        if edit_fonts_dir and Path(edit_fonts_dir).is_dir() else []
    seen: dict[str, Path] = {}
    for path in [*sources, *chain]:
        if path.suffix.lower() in FLAT_FONT_EXTS:
            seen.setdefault(path.name, path)
    return list(seen.values())


def prepare_edit_copy(edit: dict, base: Path, target: dict, output: Path, fonts_dir: Path | None = None) -> dict:
    """Pure: copy of edit.json with absolute paths (it moves to renders/) and the rung output.

    ``fonts_dir`` (the job's flattened project fonts) replaces the edit's own ``fonts_dir``.
    """
    out = copy.deepcopy(edit)
    for key in ("sources", "words"):
        if isinstance(out.get(key), dict):
            out[key] = {k: _abs(base, v) for k, v in out[key].items()}
    for key in PATH_KEYS_LIST:
        for item in out.get(key) or []:
            if isinstance(item, dict) and item.get("file"):
                item["file"] = _abs(base, item["file"])
    if isinstance(out.get("music"), dict) and out["music"].get("file"):
        out["music"]["file"] = _abs(base, out["music"]["file"])
    if fonts_dir is not None:
        out["fonts_dir"] = str(fonts_dir)
    elif out.get("fonts_dir"):
        out["fonts_dir"] = _abs(base, out["fonts_dir"])
    out["output"] = {**(out.get("output") or {}), "path": str(output), "width": target["width"],
                     "height": target["height"], "fps": target["fps"]}
    return out


# --------------------------------------------------------------- ladder execution


class RenderEnv:
    """Side-effect boundary (injected in tests): command runner, prober, disk space."""

    def runner(self, cmd: list[str], timeout: float | None = None, cwd: Path | None = None) -> Any:
        # The engine inherits the locks: the job stays busy while it lives, even if wf.py is killed.
        return wc.run(cmd, timeout=timeout, cwd=cwd, pass_fds=locks.held_fds())

    def prober(self, path: Path) -> dict | None:
        return wc.probe(path)

    def disk_free(self, path: Path) -> float:
        return wc.disk_free_gb(path)


def attempt_rung(target: dict, cmd: list[str], output: Path, env: Any, config: dict,
                 cwd: Path | None = None) -> dict:
    """Run one rung and verify it; never raises for render failures (returns ok=False)."""
    result = {"rung": target["name"], "width": target["width"], "height": target["height"],
              "cmd": cmd, "output": str(output), "ok": False, "verified": False, "reason": None, "seconds": 0.0}
    need = config["render"]["min_free_disk_gb"]
    free = env.disk_free(Path(output).parent)
    if free < need:
        result["reason"] = f"low disk: {free:.1f} GB free < {need} GB"
        return result
    start = time.monotonic()
    try:
        proc = env.runner(cmd, timeout=config["render"]["timeout_seconds"], cwd=cwd)
    except subprocess.TimeoutExpired:
        result["reason"] = f"timeout after {config['render']['timeout_seconds']} s"
        return result
    except (FileNotFoundError, PermissionError) as exc:
        result["reason"] = f"engine not runnable: {exc}"
        return result
    finally:
        result["seconds"] = round(time.monotonic() - start, 2)
    if proc.returncode != 0:
        tail = " | ".join((proc.stderr or "").strip().splitlines()[-5:])
        result["reason"] = f"exit {proc.returncode}: {tail}"[:800]
        return result
    if not Path(output).exists():
        result["reason"] = "engine finished but produced no output file"
        return result
    info = env.prober(Path(output))
    if info is None:
        result.update(ok=True, reason="dimensions not verified (ffprobe/ffmpeg missing)")
        return result
    if (info.get("width"), info.get("height")) != (target["width"], target["height"]):
        result["reason"] = f"dimension mismatch: got {info.get('width')}x{info.get('height')}"
        return result
    result.update(ok=True, verified=True, info=info)
    return result


def run_ladder(targets: list[dict], attempt: Callable[[dict], dict]) -> tuple[dict | None, list[dict]]:
    """Try targets in order; stop at the first success. Returns (target or None, attempts)."""
    attempts: list[dict] = []
    for target in targets:
        res = attempt(target)
        attempts.append(res)
        if res["ok"]:
            return target, attempts
        wc.warn(f"rung {target['name']} failed: {res['reason']} → stepping down")
    return None, attempts


# ---------------------------------------------------------------------------- CLI


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("render", help="render a job down the 4K→2K→1080p ladder", description=__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("job")
    p.add_argument("--engine", choices=ENGINES, required=True)
    p.add_argument("--edit", type=Path, help="edit.json (default jobs/<job>/edit.json)")
    p.add_argument("--composition", help="Remotion composition id")
    p.add_argument("--project-dir", type=Path, help="working dir of the engine (Remotion/HyperFrames project)")
    p.add_argument("--entry", help="Remotion entry point (optional)")
    p.add_argument("--cmd", dest="template", help="command template for hyperframes/custom")
    p.add_argument("--preview", action="store_true", help="single fast render at the preview size")
    p.add_argument("--max-rung", help="highest rung to try (e.g. 2k)")
    p.add_argument("--min-rung", help="lowest rung allowed (never below 1080p)")
    p.add_argument("--dry-run", action="store_true", help="print the plan without running anything")
    p.set_defaults(func=run)
    return p


class _Plan:
    """Per-job context that turns a target into (cmd, output, cwd)."""

    def __init__(self, args: argparse.Namespace, job_path: Path, job: dict, config: dict) -> None:
        self.args, self.job_path, self.job, self.config = args, job_path, job, config
        if args.engine in ("hyperframes", "custom") and not args.template:
            raise wc.WorkflowError(f"{args.engine} needs --cmd \"... {{width}} {{height}} {{fps}} {{output}} {{scale}}\"")
        if args.engine == "remotion" and not args.composition:
            raise wc.WorkflowError("remotion needs --composition <ID>")
        self.edit_path = (args.edit or job_path / "edit.json").resolve()
        self.edit = wc.read_json_object(self.edit_path)
        if args.engine == "ffmpeg-skill" and self.edit is None and not args.dry_run:
            raise wc.WorkflowError(f"edit.json not found: {wc.rel(self.edit_path)} (write the edit first)")
        self.cwd = args.project_dir or (job_path / "remotion" if args.engine == "remotion" else None)
        if self.cwd and not Path(self.cwd).is_dir() and not args.dry_run:
            raise wc.WorkflowError(f"engine project dir not found: {self.cwd} (use --project-dir)")
        self.fonts_dir: Path | None = None
        self.font_sources: list[Path] = []
        self._fonts_ready = False
        if args.engine == "ffmpeg-skill" and job.get("project"):
            edit_fonts = (self.edit or {}).get("fonts_dir")
            chain = [a["path"] for a in wc.resolve_assets("fonts", job["project"], FLAT_FONT_EXTS)]
            self.font_sources = font_flatten_plan(
                Path(_abs(self.edit_path.parent, edit_fonts)) if edit_fonts else None, chain)
            self.fonts_dir = job_path / "work" / "fonts"

    def flatten_fonts(self) -> None:
        if self.fonts_dir is not None and not self._fonts_ready:
            copied, _ = fonts_mod.flatten_files(self.font_sources, self.fonts_dir)
            wc.log(f"fonts: {len(self.font_sources)} project/shared font(s) in {wc.rel(self.fonts_dir)} "
                   f"({len(copied)} copied)")
            self._fonts_ready = True

    def build(self, target: dict, write: bool) -> tuple[list[str], Path]:
        renders = self.job_path / "renders"
        # Random, so that the engine of an interrupted render can never write the file of this attempt.
        output = renders / f"{self.job['slug']}_{target['name']}_{identity.new_uid()}.mp4"
        edit_copy = None
        if self.args.engine == "ffmpeg-skill":
            edit_copy = wc.unique_path(renders / f"edit.{target['name']}.json")
            if write:
                self.flatten_fonts()
                wc.write_json_atomic(edit_copy, prepare_edit_copy(self.edit, self.edit_path.parent, target, output,
                                                                  fonts_dir=self.fonts_dir))
        cmd = build_engine_cmd(self.args.engine, target, output, edit_copy=edit_copy,
                               composition=self.args.composition, template=self.args.template,
                               entry=self.args.entry, canvas_width=self.config["canvas"]["width"])
        return cmd, output


def _deliver(job: dict, target: dict, attempt: dict, config: dict, preview: bool) -> Path:
    """Encode into this job's hidden partial, then publish it as the next version."""
    out_dir = wc.deliverable_dir(job)
    out_dir.mkdir(parents=True, exist_ok=True)
    slug, width, height = wc.deliverable_slug(job), target["width"], target["height"]
    partial = out_dir / delivery.partial_name(slug, job.get("uid") or job["id"])
    partial.unlink(missing_ok=True)  # left by a killed render of this job: we hold its operation lock
    src = Path(attempt["output"])
    try:
        if wc.find_ffmpeg():
            delivery.encode_delivery(src, partial, width, height, config, src_info=attempt.get("info"),
                                     preview=preview)
        else:
            wc.warn(f"ffmpeg missing: delivery encode skipped, copying the engine output as is. {wc.FFMPEG_HINT}")
            shutil.copy2(src, partial)
        return delivery.publish(partial, out_dir, slug, lambda version: wc.preview_name(slug, version) if preview
                                else wc.output_name(slug, version, width, height))
    finally:
        partial.unlink(missing_ok=True)


def run(args: argparse.Namespace) -> int:
    job_path = wc.resolve_job(args.job)
    if args.dry_run:
        plan, targets, config, sources = _prepare(args, job_path, wc.load_job(job_path))
        return _print_plan(plan, targets, config, sources)
    with agents.operation(job_path, "render") as job:
        _prepare(args, job_path, job, quiet=True)  # fail before queueing

        def queued(message: str) -> None:
            wc.log(message)
            locks.mark_queued(job_path, True)

        with locks.render_slot(wc.max_renders(), queued, command=f"render {wc.job_ref(job_path)}"):
            locks.mark_queued(job_path, False)
            job = wc.load_job(job_path)  # the edit, its answers and the config may have changed meanwhile
            return _render(args, job_path, job, *_prepare(args, job_path, job))


def _prepare(args: argparse.Namespace, job_path: Path, job: dict,
             quiet: bool = False) -> tuple[_Plan, list[dict], dict, list[str]]:
    config, sources, warnings = wc.job_config(job)
    for w in [] if quiet else warnings:
        wc.warn(w)
    try:
        targets = plan_targets(config, args.max_rung, args.min_rung, args.preview)
    except ValueError as exc:
        raise wc.WorkflowError(str(exc)) from exc
    return _Plan(args, job_path, job, config), targets, config, sources


def _set_status(job_path: Path, status: str, event: str | None = None, changes: dict | None = None,
                **data: Any) -> None:
    def mutate(job: dict) -> None:
        job.update(changes or {}, status=status)
        if event:
            wc.add_history(job, event, **data)

    agents.update_job(job_path, mutate)


# Options of `hyperframes render` for a file that is not the whole project as it is.
PART_OF_A_FILM = {"-c", "--composition", "--variables", "--variables-file", "--batch", "--start", "--end"}


def film_of(args: argparse.Namespace) -> Path | None:
    """The HyperFrames project that this render is, whole and with nothing added: ``qa`` can compare the file with it."""
    if args.engine != "hyperframes" or not args.project_dir or not (args.project_dir / "index.html").is_file():
        return None
    # In a shell script, other commands may add something to the file.
    writers = [part.split() for part in re.split(r"&&|\|\||[;|]", args.template) if "{output}" in part]
    if len(writers) != 1 or "render" not in writers[0]:
        return None
    options = writers[0][writers[0].index("render") + 1:]
    return None if PART_OF_A_FILM & {option.split("=")[0] for option in options} else args.project_dir


def version_of(film: Path | None) -> dict:
    """What ``qa`` has to know about the project of this render."""
    if not film:
        return {}
    try:
        return {"project": wc.rel(film), "digest": hyperframes.digest(film)}
    except OSError as exc:
        wc.warn(f"qa will not know if the project changes after this render: {exc}")
        return {"project": wc.rel(film)}


def _render(args: argparse.Namespace, job_path: Path, job: dict, plan: _Plan, targets: list[dict], config: dict,
            sources: list[str]) -> int:
    env = RenderEnv()
    attempts: list[dict] = []
    film = film_of(args)

    def attempt(target: dict) -> dict:
        cmd, output = plan.build(target, write=True)
        wc.log(f"rendering {target['name']} ({target['width']}x{target['height']}) with {args.engine}")
        res = attempt_rung(target, cmd, output, env, config, cwd=plan.cwd)
        logged = {k: v for k, v in res.items() if k != "info"}
        agents.update_job(job_path, lambda current: wc.add_history(current, "render_attempt", **logged))
        return res

    _set_status(job_path, "rendering", changes={"config_sources": sources, "effective_config": config})
    try:
        version = version_of(film)  # before it can change
        target, attempts = run_ladder(targets, attempt)
        if target is None:
            reasons = "\n".join(f"  {a['rung']}: {a['reason']}" for a in attempts)
            raise wc.WorkflowError(f"every rung failed (never rendering below 1080x1920):\n{reasons}")
        final = _deliver(job, target, attempts[-1], config, args.preview)
    except BaseException as exc:  # also Ctrl-C / SIGTERM: the job must not stay "rendering"
        _set_status(job_path, "render_failed", "render_failed", rungs=[a["rung"] for a in attempts],
                    reason=str(exc) if isinstance(exc, Exception) else "interrupted")
        raise
    _set_status(job_path, "previewed" if args.preview else "rendered", "delivered", rung=target["name"],
                file=wc.rel(final), verified=attempts[-1]["verified"], seconds=sum(a["seconds"] for a in attempts),
                engine=args.engine, cmd=attempts[-1]["cmd"], config_sources=sources, **version)
    print(f"Delivered {wc.rel(final)} ({target['width']}x{target['height']}, rung {target['name']})")
    compare = ["--project-dir", str(film)] if film else []
    print("Next: python3 scripts/wf.py " + shlex.join(["qa", wc.rel(final), "--job", wc.job_ref(job_path), *compare]))
    return 0


def _print_plan(plan: _Plan, targets: list[dict], config: dict, sources: list[str]) -> int:
    print(f"Dry run — engine {plan.args.engine}, job {wc.job_ref(plan.job_path)}")
    print(f"  config: {' < '.join(sources)}")
    if plan.args.engine == "ffmpeg-skill" and plan.edit is None:
        print(f"  note: {wc.rel(plan.edit_path)} does not exist yet (required for a real render)")
        plan.edit = {}
    if plan.fonts_dir is not None:
        print(f"  fonts: {len(plan.font_sources)} font(s) flattened into {wc.rel(plan.fonts_dir)} "
              f"(edit fonts_dir → fonts/{plan.job['project']}/ → fonts/_shared/ → loose fonts/*)")
        for src in plan.font_sources:
            print(f"    {wc.rel(src)}")
    for t in targets:
        cmd, output = plan.build(t, write=False)
        print(f"\n[{t['name']}] {t['width']}x{t['height']} @ {t['fps']} fps"
              f"{' (edit copy: renders/edit.' + t['name'] + '.json)' if plan.args.engine == 'ffmpeg-skill' else ''}")
        print("  " + shlex.join(cmd))
    out_dir = wc.deliverable_dir(plan.job)
    slug = wc.deliverable_slug(plan.job)
    version = wc.next_version(out_dir, slug)
    t = targets[0]
    dst = out_dir / (wc.preview_name(slug, version) if t.get("preview")
                     else wc.output_name(slug, version, t["width"], t["height"]))
    print("\nOn the first verified rung, delivery encode (example for the top rung):")
    print("  " + shlex.join(delivery.build_delivery_cmd(wc.find_ffmpeg() or "ffmpeg", "<render>", wc.rel(dst),
                                                        t["width"], t["height"], config, preview=t.get("preview", False))))
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "render"))
