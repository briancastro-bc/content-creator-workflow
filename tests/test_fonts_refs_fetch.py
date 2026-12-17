"""Tests for fonts manifest heuristics, reference indexing and fetch planning (no network)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import fetch
import fonts
import refs
import wf_common as wc


# ------------------------------------------------------------------------------ fonts


@pytest.mark.parametrize(
    "name, family, style, weight, italic",
    [
        ("Montserrat-ExtraBoldItalic.ttf", "Montserrat", "ExtraBold Italic", 800, True),
        ("BebasNeue-Regular.otf", "Bebas Neue", "Regular", 400, False),
        ("Poppins_SemiBold.ttf", "Poppins", "SemiBold", 600, False),
        ("Inter-VariableFont_wght.ttf", "Inter", "Regular", 400, False),
        ("Anton.ttf", "Anton", "Regular", 400, False),
        ("RobotoBlack.woff2", "Roboto", "Black", 900, False),
        ("Lato-LightItalic.woff", "Lato", "Light Italic", 300, True),
    ],
)
def test_font_from_filename(name, family, style, weight, italic):
    info = fonts.font_from_filename(Path(name))
    assert (info["family"], info["style"], info["weight"], info["italic"]) == (family, style, weight, italic)


def test_parse_fc_scan_maps_weights():
    out = "Bebas Neue|Regular|80|BebasNeue-Regular|0\n"
    info = fonts.parse_fc_scan(out)
    assert info == {"family": "Bebas Neue", "style": "Regular", "weight": 400,
                    "postscript_name": "BebasNeue-Regular", "italic": False}
    assert fonts.parse_fc_scan("X|Bold Italic|200|X-BoldItalic|100\n")["weight"] == 700
    assert fonts.parse_fc_scan("X|Bold Italic|200|X-BoldItalic|100\n")["italic"] is True
    assert fonts.parse_fc_scan("") is None


def test_manifest_falls_back_to_filename(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "Anton-Regular.ttf").write_bytes(b"not a real font")
    (tmp_path / "notes.txt").write_text("x")
    manifest = fonts.build_manifest(tmp_path, readers=[])
    assert len(manifest["fonts"]) == 1
    entry = manifest["fonts"][0]
    assert entry["file"] == "sub/Anton-Regular.ttf"
    assert entry["family"] == "Anton" and entry["source"] == "filename" and entry["format"] == "truetype"


def test_build_css_uses_relative_urls(tmp_path):
    entries = [{"file": "sub/Anton-Regular.ttf", "family": "Anton", "weight": 400, "italic": False,
                "format": "truetype"}]
    css = fonts.build_css(entries, fonts_dir=tmp_path, css_path=tmp_path / "web" / "fonts.css")
    assert "@font-face" in css and "font-family: 'Anton'" in css
    assert "url('../sub/Anton-Regular.ttf') format('truetype')" in css
    assert "font-style: normal" in css and "font-weight: 400" in css


def test_flatten_copies_only_ttf_otf_without_overwrite(tmp_path):
    src = tmp_path / "fonts"
    (src / "a").mkdir(parents=True)
    (src / "a" / "X.ttf").write_bytes(b"1")
    (src / "Y.woff2").write_bytes(b"2")
    dest = tmp_path / "flat"
    dest.mkdir()
    (dest / "X.ttf").write_bytes(b"different")
    copied, skipped = fonts.flatten(src, dest)
    assert (dest / "X.ttf").read_bytes() == b"different"
    assert [p.name for p in copied] == ["X_v02.ttf"]
    assert any("Y.woff2" in s for s in skipped)


# ------------------------------------------------------------------------------- refs


def test_build_ref_entry_is_never_usable_as_footage(tmp_path):
    video = tmp_path / "hook.mp4"
    video.write_bytes(b"x")
    (tmp_path / "hook.mp4.source.json").write_text(json.dumps({"url": "https://example.com/v"}))
    (tmp_path / "hook.analysis.md").write_text("# analysis")
    entry = refs.build_ref_entry(video, tmp_path, info={"duration": 3.0, "width": 1080, "height": 1920})
    assert entry["usable_as_footage"] is False
    assert entry["kind"] == "video"
    assert entry["source"]["url"] == "https://example.com/v"
    assert entry["analysis"] == "hook.analysis.md"
    assert entry["duration"] == 3.0


def test_index_folder_skips_sidecars_and_hidden(tmp_path):
    (tmp_path / "a.mp4").write_bytes(b"x")
    (tmp_path / "a.mp4.source.json").write_text("{}")
    (tmp_path / "frame.png").write_bytes(b"x")
    (tmp_path / ".contact").mkdir()
    (tmp_path / ".contact" / "a.jpg").write_bytes(b"x")
    items = refs.index_folder(tmp_path, probe_fn=lambda p: None, contact_fn=None)
    assert sorted(i["file"] for i in items) == ["a.mp4", "frame.png"]


# ------------------------------------------------------------------------------ fetch


def test_destination_requires_rights_and_project_for_in(tmp_path, monkeypatch):
    monkeypatch.delenv("WF_ROOT", raising=False)
    assert fetch.resolve_destination("references", False) == wc.VIDEO_REFS_DIR
    with pytest.raises(wc.WorkflowError):
        fetch.resolve_destination("in", False)
    with pytest.raises(wc.WorkflowError):  # multi-project: loose files at in/ root are unassigned
        fetch.resolve_destination("in", True)
    assert fetch.resolve_destination("in", True, "app1") == wc.IN_DIR / "app1"


def test_ytdlp_options_and_cli_args(tmp_path):
    opts = fetch.ytdlp_options(tmp_path, ffmpeg=None)
    assert opts["merge_output_format"] == "mp4" and opts["noplaylist"] is True
    assert opts["overwrites"] is False and "mp4" in opts["format"]
    assert str(tmp_path) in opts["outtmpl"]
    args = fetch.ytdlp_cli_args("yt-dlp", "https://example.com/v", tmp_path, ffmpeg="/usr/bin/ffmpeg")
    assert args[0] == "yt-dlp" and args[-1] == "https://example.com/v"
    assert "--no-overwrites" in args and "--ffmpeg-location" in args


def test_build_sidecar_flags_platform_watermark():
    info = {"title": "T", "uploader": "U", "upload_date": "20260101", "id": "abc", "extractor": "tiktok"}
    side = fetch.build_sidecar(info, "https://x/v", "references", fetched_at="2026-12-17T00:00:00")
    assert side["may_contain_platform_watermark"] is True
    assert side["url"] == "https://x/v" and side["title"] == "T" and side["destination"] == "references"
    assert side["usable_as_footage"] is False
    side_in = fetch.build_sidecar(info, "https://x/v", "in", fetched_at="t", rights_confirmed=True)
    assert side_in["rights_confirmed_by_user"] is True
