"""Render a job down the resolution ladder: 4K → 2K → 1080p (never lower).

    wf.py render <job> --engine ffmpeg-skill|remotion|hyperframes|custom
                 [--edit jobs/<job>/edit.json] [--composition ID] [--project-dir DIR]
                 [--cmd "template with {width} {height} {fps} {output} {scale}"]
                 [--preview] [--max-rung 4k] [--min-rung 1080p] [--dry-run]

For each rung (highest first): check free disk, build the engine command, run it with a
timeout, verify the output exists and has the rung's dimensions; on failure log the reason
in job.json and step down. The first success is delivery-encoded into
``out/<job>/<slug>_vNN_<W>x<H>.mp4`` (versioned, never overwritten). ``--preview`` renders
once at the config preview size into ``out/<job>/<slug>_vNN_preview.mp4``.

Engines:
  ffmpeg-skill  content-creator-video-editor ``render.py`` on a per-rung copy of edit.json
  remotion      ``npx remotion render <composition> <output> --scale <width/1080>``
  hyperframes   ``--cmd`` template (e.g. the HyperFrames render command of the skill)
  custom        ``--cmd`` template
"""

from __future__ import annotations

import argparse
import copy
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

import delivery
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


def prepare_edit_copy(edit: dict, base: Path, target: dict, output: Path) -> dict:
    """Pure: copy of edit.json with absolute paths (it moves to renders/) and the rung output."""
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
    if out.get("fonts_dir"):
        out["fonts_dir"] = _abs(base, out["fonts_dir"])
    out["output"] = {**(out.get("output") or {}), "path": str(output), "width": target["width"],
                     "height": target["height"], "fps": target["fps"]}
    return out


# --------------------------------------------------------------- ladder execution


class RenderEnv:
    """Side-effect boundary (injected in tests): command runner, prober, disk space."""

    def runner(self, cmd: list[str], timeout: float | None = None, cwd: Path | None = None) -> Any:
        return wc.run(cmd, timeout=timeout, cwd=cwd)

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
        self.edit = wc.read_json(self.edit_path) if self.edit_path.exists() else None
        if args.engine == "ffmpeg-skill" and self.edit is None and not args.dry_run:
            raise wc.WorkflowError(f"edit.json not found: {wc.rel(self.edit_path)} (write the edit first)")
        self.cwd = args.project_dir or (job_path / "remotion" if args.engine == "remotion" else None)
        if self.cwd and not Path(self.cwd).is_dir() and not args.dry_run:
            raise wc.WorkflowError(f"engine project dir not found: {self.cwd} (use --project-dir)")

    def build(self, target: dict, write: bool) -> tuple[list[str], Path]:
        renders = self.job_path / "renders"
        output = wc.unique_path(renders / f"{self.job['slug']}_{target['name']}.mp4")
        edit_copy = None
        if self.args.engine == "ffmpeg-skill":
            edit_copy = wc.unique_path(renders / f"edit.{target['name']}.json")
            if write:
                wc.write_json_atomic(edit_copy, prepare_edit_copy(self.edit, self.edit_path.parent, target, output))
        cmd = build_engine_cmd(self.args.engine, target, output, edit_copy=edit_copy,
                               composition=self.args.composition, template=self.args.template,
                               entry=self.args.entry, canvas_width=self.config["canvas"]["width"])
        return cmd, output


def _deliver(job_path: Path, job: dict, target: dict, attempt: dict, config: dict, preview: bool) -> Path:
    out_dir = wc.OUT_DIR / job["id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    version = wc.next_version(out_dir, job["slug"])
    name = wc.preview_name(job["slug"], version) if preview else \
        wc.output_name(job["slug"], version, target["width"], target["height"])
    dst = out_dir / name
    src = Path(attempt["output"])
    if wc.find_ffmpeg():
        return delivery.encode_delivery(src, dst, target["width"], target["height"], config,
                                        src_info=attempt.get("info"), preview=preview)
    wc.warn(f"ffmpeg missing: delivery encode skipped, copying the engine output as is. {wc.FFMPEG_HINT}")
    shutil.copy2(src, dst)
    return dst


def run(args: argparse.Namespace) -> int:
    config = wc.load_config()
    job_path = wc.resolve_job(args.job)
    job = wc.load_job(job_path)
    try:
        targets = plan_targets(config, args.max_rung, args.min_rung, args.preview)
    except ValueError as exc:
        raise wc.WorkflowError(str(exc)) from exc
    plan = _Plan(args, job_path, job, config)
    if args.dry_run:
        return _print_plan(plan, targets, config)
    env = RenderEnv()

    def attempt(target: dict) -> dict:
        cmd, output = plan.build(target, write=True)
        wc.log(f"rendering {target['name']} ({target['width']}x{target['height']}) with {args.engine}")
        res = attempt_rung(target, cmd, output, env, config, cwd=plan.cwd)
        wc.add_history(job, "render_attempt", **{k: v for k, v in res.items() if k != "info"})
        wc.save_job(job_path, job)
        return res

    job["status"] = "rendering"
    target, attempts = run_ladder(targets, attempt)
    if target is None:
        job["status"] = "render_failed"
        wc.add_history(job, "render_failed", rungs=[a["rung"] for a in attempts])
        wc.save_job(job_path, job)
        reasons = "\n".join(f"  {a['rung']}: {a['reason']}" for a in attempts)
        raise wc.WorkflowError(f"every rung failed (never rendering below 1080x1920):\n{reasons}")
    final = _deliver(job_path, job, target, attempts[-1], config, args.preview)
    job["status"] = "previewed" if args.preview else "rendered"
    wc.add_history(job, "delivered", rung=target["name"], file=wc.rel(final),
                   verified=attempts[-1]["verified"], seconds=sum(a["seconds"] for a in attempts),
                   engine=args.engine, cmd=attempts[-1]["cmd"])
    wc.save_job(job_path, job)
    print(f"Delivered {wc.rel(final)} ({target['width']}x{target['height']}, rung {target['name']})")
    print(f"Next: python scripts/wf.py qa {wc.rel(final)} --job {job['id']}")
    return 0


def _print_plan(plan: _Plan, targets: list[dict], config: dict) -> int:
    print(f"Dry run — engine {plan.args.engine}, job {plan.job['id']}")
    if plan.args.engine == "ffmpeg-skill" and plan.edit is None:
        print(f"  note: {wc.rel(plan.edit_path)} does not exist yet (required for a real render)")
        plan.edit = {}
    for t in targets:
        cmd, output = plan.build(t, write=False)
        print(f"\n[{t['name']}] {t['width']}x{t['height']} @ {t['fps']} fps"
              f"{' (edit copy: renders/edit.' + t['name'] + '.json)' if plan.args.engine == 'ffmpeg-skill' else ''}")
        print("  " + shlex.join(cmd))
    out_dir = wc.OUT_DIR / plan.job["id"]
    version = wc.next_version(out_dir, plan.job["slug"])
    t = targets[0]
    dst = out_dir / (wc.preview_name(plan.job["slug"], version) if t.get("preview")
                     else wc.output_name(plan.job["slug"], version, t["width"], t["height"]))
    print("\nOn the first verified rung, delivery encode (example for the top rung):")
    print("  " + shlex.join(delivery.build_delivery_cmd(wc.find_ffmpeg() or "ffmpeg", "<render>", wc.rel(dst),
                                                        t["width"], t["height"], config, preview=t.get("preview", False))))
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "render"))
