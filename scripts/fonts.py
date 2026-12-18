"""User fonts: manifest, @font-face CSS and a flat folder for libass.

    wf.py fonts --project P              # fonts/P/ + fonts/_shared/ + loose fonts/* → fonts/P/fonts.json
    wf.py fonts                          # fonts/_shared/ + loose fonts/* → fonts/_shared/fonts.json
    wf.py fonts --project P --css web/fonts.css    # also emit @font-face rules (HyperFrames / Remotion)
    wf.py fonts --project P --flat jobs/P/<job>/work/fonts   # copy ttf/otf into one folder (libass)
    wf.py fonts --fonts-dir DIR          # legacy: index one folder recursively → DIR/fonts.json

Lookup chain: project files win over _shared on the same file name; other projects never mix.

Metadata comes from fontTools when installed, else ``fc-scan``, else the file name.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Callable

import agents
import locks
import wf_common as wc

FONT_EXTS = {".ttf", ".otf", ".woff", ".woff2"}
CSS_FORMATS = {".ttf": "truetype", ".otf": "opentype", ".woff": "woff", ".woff2": "woff2"}
# Longest names first so "extrabold" wins over "bold".
WEIGHTS = [("extralight", 200), ("ultralight", 200), ("extrabold", 800), ("ultrabold", 800),
           ("semibold", 600), ("demibold", 600), ("hairline", 100), ("regular", 400), ("medium", 500),
           ("normal", 400), ("light", 300), ("heavy", 900), ("black", 900), ("thin", 100),
           ("bold", 700), ("book", 400)]
STYLE_CASE = {"extralight": "ExtraLight", "ultralight": "UltraLight", "extrabold": "ExtraBold",
              "ultrabold": "UltraBold", "semibold": "SemiBold", "demibold": "DemiBold"}
FC_WEIGHTS = [(0, 100), (40, 200), (50, 300), (80, 400), (100, 500), (180, 600), (200, 700),
              (205, 800), (210, 900)]
Reader = Callable[[Path], "dict | None"]


# ------------------------------------------------------------------ pure parsing


def _split_camel(text: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text).strip()


def _parse_style(style: str) -> tuple[str, int, bool]:
    """'ExtraBoldItalic' -> ('ExtraBold Italic', 800, True)."""
    low = style.lower()
    italic = "italic" in low or "oblique" in low
    low = low.replace("italic", "").replace("oblique", "")
    weight, wname = 400, ""
    for name, value in WEIGHTS:
        if name in low:
            weight, wname = value, name
            break
    parts = [STYLE_CASE.get(wname, wname.capitalize())] if wname and wname not in ("regular", "normal", "book") else []
    if italic:
        parts.append("Italic")
    return (" ".join(parts) or "Regular"), weight, italic


def font_from_filename(path: Path) -> dict:
    """Heuristic metadata from a file name such as ``Montserrat-ExtraBoldItalic.ttf``."""
    stem = re.sub(r"[-_ ]?(VariableFont|Variable)(_\w+)?$", "", Path(path).stem)
    styles = "|".join(n for n, _ in WEIGHTS) + "|italic|oblique"
    m = re.match(r"^(.+?)[-_ ]([A-Za-z]+)$", stem)
    if m and re.search(styles, m.group(2), re.I):
        family, style = m.group(1), m.group(2)
    else:
        m2 = re.match(rf"^(.+?)((?:{styles})+)$", stem, re.I)
        family, style = (m2.group(1), m2.group(2)) if m2 and m2.group(1) else (stem, "Regular")
    family = _split_camel(re.sub(r"[-_]+", " ", family))
    style_name, weight, italic = _parse_style(style)
    return {"family": family, "style": style_name, "weight": weight, "italic": italic,
            "postscript_name": f"{family.replace(' ', '')}-{style_name.replace(' ', '')}"}


def _fc_to_css_weight(value: int) -> int:
    return min(FC_WEIGHTS, key=lambda pair: abs(pair[0] - value))[1]


def parse_fc_scan(output: str) -> dict | None:
    """Parse ``family|style|weight|postscriptname|slant`` (first line) from fc-scan."""
    line = next((ln for ln in output.splitlines() if ln.strip()), "")
    parts = line.split("|")
    if len(parts) < 5 or not parts[0]:
        return None
    try:
        weight = _fc_to_css_weight(int(float(parts[2])))
        slant = int(float(parts[4] or 0))
    except ValueError:
        return None
    return {"family": parts[0].split(",")[0], "style": parts[1].split(",")[0], "weight": weight,
            "postscript_name": parts[3] or None, "italic": slant >= 100}


# ------------------------------------------------------------------ readers (I/O)


def read_with_fonttools(path: Path) -> dict | None:
    try:
        from fontTools.ttLib import TTFont  # type: ignore
    except ImportError:
        return None
    try:
        font = TTFont(str(path), lazy=True, fontNumber=0)
        name = font["name"]
        family = name.getDebugName(16) or name.getDebugName(1)
        style = name.getDebugName(17) or name.getDebugName(2) or "Regular"
        weight = font["OS/2"].usWeightClass if "OS/2" in font else _parse_style(style)[1]
        italic = bool(font["OS/2"].fsSelection & 1) if "OS/2" in font else "italic" in style.lower()
        return {"family": family, "style": style, "weight": int(weight), "italic": italic,
                "postscript_name": name.getDebugName(6)}
    except Exception:  # noqa: BLE001 - corrupt/unsupported fonts fall back to other readers
        return None


def read_with_fc_scan(path: Path) -> dict | None:
    exe = shutil.which("fc-scan")
    if not exe:
        return None
    proc = wc.run([exe, "--format", "%{family[0]}|%{style[0]}|%{weight}|%{postscriptname}|%{slant}\n", str(path)])
    return parse_fc_scan(proc.stdout) if proc.returncode == 0 else None


DEFAULT_READERS: list[tuple[str, Reader]] = [("fonttools", read_with_fonttools), ("fc-scan", read_with_fc_scan)]


# ---------------------------------------------------------------------- manifest


def list_fonts(fonts_dir: Path) -> list[Path]:
    return wc.list_media(fonts_dir, FONT_EXTS, recursive=True)


def build_manifest(fonts_dir: Path, readers: list[tuple[str, Reader]] | None = None) -> dict:
    return {"generated_at": wc.now_iso(), "fonts": manifest_entries(list_fonts(fonts_dir), fonts_dir, readers)}


def build_chain_manifest(project: str | None, workspace: wc.Workspace | None = None,
                         readers: list[tuple[str, Reader]] | None = None) -> dict:
    """Manifest of the fonts visible to ``project``; ``file`` is relative to ``fonts/``."""
    ws = workspace or wc.current_workspace()
    assets = wc.resolve_assets("fonts", project, FONT_EXTS, ws)
    entries = manifest_entries([a["path"] for a in assets], ws.dir("fonts"), readers)
    for entry, asset in zip(entries, assets):
        entry["scope"] = asset["scope"]
    return {"generated_at": wc.now_iso(), "project": project, "fonts": entries}


def manifest_path(project: str | None, workspace: wc.Workspace | None = None) -> Path:
    ws = workspace or wc.current_workspace()
    return (ws.project_dir("fonts", project) if project else ws.dir("fonts") / wc.SHARED) / "fonts.json"


def manifest_entries(paths: list[Path], base: Path, readers: list[tuple[str, Reader]] | None = None) -> list[dict]:
    readers = DEFAULT_READERS if readers is None else readers
    entries = []
    for path in paths:
        meta, source = None, "filename"
        for name, reader in readers:
            meta = reader(path)
            if meta and meta.get("family"):
                source = name
                break
        meta = meta if source != "filename" else font_from_filename(path)
        entries.append({"file": path.relative_to(base).as_posix(), **meta,
                        "format": CSS_FORMATS[path.suffix.lower()], "source": source})
    return entries


def build_css(entries: list[dict], fonts_dir: Path, css_path: Path) -> str:
    """``@font-face`` rules whose URLs are relative to ``css_path``."""
    rules = []
    for e in entries:
        url = os.path.relpath(Path(fonts_dir) / e["file"], Path(css_path).parent).replace(os.sep, "/")
        rules.append(
            "@font-face {\n"
            f"  font-family: '{e['family']}';\n"
            f"  src: url('{url}') format('{e['format']}');\n"
            f"  font-weight: {e.get('weight', 400)};\n"
            f"  font-style: {'italic' if e.get('italic') else 'normal'};\n"
            "  font-display: block;\n"
            "}\n")
    return "\n".join(rules)


def flatten(fonts_dir: Path, dest: Path) -> tuple[list[Path], list[str]]:
    """Copy the ttf/otf of ``fonts_dir`` into ``dest`` (libass needs one flat folder); never overwrite."""
    return flatten_files(list_fonts(fonts_dir), dest)


def flatten_files(paths: list[Path], dest: Path) -> tuple[list[Path], list[str]]:
    """Copy ttf/otf ``paths`` into ``dest``; identical files are skipped, others never overwritten."""
    dest.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []
    skipped: list[str] = []
    with locks.assets(dest):
        for path in paths:
            if path.suffix.lower() not in (".ttf", ".otf"):
                skipped.append(f"{path.name} (libass reads only ttf/otf)")
                continue
            target = dest / path.name
            if target.exists() and target.read_bytes() == path.read_bytes():
                skipped.append(f"{path.name} (already present)")
                continue
            partial = wc.temp_sibling(target)
            try:
                shutil.copy2(path, partial)
                copied.append(wc.publish_unique(partial, target))
            finally:
                partial.unlink(missing_ok=True)
    return copied, skipped


# --------------------------------------------------------------------------- CLI


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("fonts", help="index fonts/ (manifest, CSS, flat folder)", description=__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--css", type=Path, help="write @font-face CSS to this file")
    p.add_argument("--flat", type=Path, help="copy ttf/otf into this folder")
    p.add_argument("--project", help="index fonts/<project>/ + fonts/_shared/ + loose fonts/*")
    p.add_argument("--fonts-dir", type=Path, help="legacy: index this single folder instead of the chain")
    p.set_defaults(func=run)
    return p


def run(args: argparse.Namespace) -> int:
    ws = wc.current_workspace()
    project = wc.slugify(args.project) if args.project else None
    for output in filter(None, (args.css, args.flat, args.fonts_dir)):
        agents.authorize_output(output)
    base = args.fonts_dir or ws.dir("fonts")
    target = args.fonts_dir / "fonts.json" if args.fonts_dir else manifest_path(project, ws)
    with locks.assets(target):  # scan + write: a slower, older scan never replaces a newer one
        manifest = build_manifest(base) if args.fonts_dir else build_chain_manifest(project, ws)
        wc.write_json_atomic(target, manifest)
    files = [base / e["file"] for e in manifest["fonts"]]
    print(f"{len(manifest['fonts'])} font(s) → {wc.rel(target)}")
    for e in manifest["fonts"]:
        print(f"  {e['family']} {e['style']} ({e['weight']}) — {e['file']} [{e['source']}]")
    if not manifest["fonts"]:
        print("  no fonts: add .ttf/.otf files to fonts/<project>/ or fonts/_shared/.")
    if args.css:
        wc.write_bytes_atomic(args.css, build_css(manifest["fonts"], base, args.css).encode("utf-8"))
        print(f"Wrote {wc.rel(args.css)}")
    if args.flat:
        copied, skipped = flatten_files(files, args.flat)
        print(f"Copied {len(copied)} font(s) into {wc.rel(args.flat)}")
        for s in skipped:
            print(f"  skipped {s}")
    return 0


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "fonts"))
