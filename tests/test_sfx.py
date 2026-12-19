"""Tests for the procedural SFX recipes (pure filtergraph builders; no ffmpeg needed)."""

from __future__ import annotations

import re

import pytest

import sfx

REQUIRED = {"whoosh", "swoosh", "pop", "click", "ding", "impact", "boom", "riser", "downlifter",
            "glitch", "typewriter", "camera_shutter", "notification", "swipe", "bass_drop"}


def test_registry_has_required_recipes():
    assert REQUIRED <= set(sfx.RECIPES)
    for recipe in sfx.RECIPES.values():
        assert recipe.default_duration > 0 and recipe.description and recipe.tags


@pytest.mark.parametrize("name", sorted(REQUIRED))
def test_recipe_builds_valid_graph(name):
    graph = sfx.build_graph(name, duration=0.7, pitch=1.1, seed=3)
    assert graph.sources and all(re.match(r"^(anoisesrc|sine|aevalsrc)=", s) for s in graph.sources)
    assert graph.filter.endswith("[out]")
    # every declared input is consumed by the graph
    for i in range(len(graph.sources)):
        assert f"[{i}:a]" in graph.filter
    # duration respected: sources long enough and output trimmed/padded to the exact length
    for src in graph.sources:
        d = float(re.search(r"[=:]d=([\d.]+)", src).group(1))
        assert d >= 0.7
    assert "atrim=end=0.7," in graph.filter and "apad=whole_dur=0.7" in graph.filter
    assert "sample_rates=48000" in graph.filter and "channel_layouts=stereo" in graph.filter
    for forbidden in ("drawtext", "overlay", "movie="):
        assert forbidden not in graph.filter


@pytest.mark.parametrize("name", sorted(REQUIRED))
def test_recipe_is_deterministic_with_seed(name):
    a = sfx.build_graph(name, duration=0.5, pitch=1.0, seed=7)
    b = sfx.build_graph(name, duration=0.5, pitch=1.0, seed=7)
    c = sfx.build_graph(name, duration=0.5, pitch=1.0, seed=8)
    assert a == b
    assert a != c


def test_default_duration_and_pitch_changes_graph():
    graph = sfx.build_graph("ding")
    assert f"atrim=end={sfx.fmt(sfx.RECIPES['ding'].default_duration)}," in graph.filter
    assert sfx.build_graph("ding", pitch=1.0, seed=1) != sfx.build_graph("ding", pitch=2.0, seed=1)


@pytest.mark.parametrize("kwargs", [{"duration": 0}, {"duration": 120}, {"pitch": 0.1}, {"pitch": 9}])
def test_invalid_parameters_rejected(kwargs):
    with pytest.raises(ValueError):
        sfx.build_graph("pop", **kwargs)


def test_unknown_recipe_rejected():
    with pytest.raises(KeyError):
        sfx.build_graph("airhorn-9000")


def test_commands_never_overwrite_and_target_wav_48k_stereo_24bit(tmp_path):
    graph = sfx.build_graph("pop", seed=1)
    synth = sfx.synth_cmd("ffmpeg", graph, tmp_path / "raw.wav")
    assert "-n" in synth and "-y" not in synth
    assert synth.count("-f") == len(graph.sources) and "lavfi" in synth
    norm = sfx.normalize_cmd("ffmpeg", tmp_path / "raw.wav", tmp_path / "pop.wav", gain_db=2.5)
    joined = " ".join(norm)
    assert "volume=2.5dB" in joined and "pcm_s24le" in joined
    assert norm[norm.index("-ar") + 1] == "48000" and norm[norm.index("-ac") + 1] == "2"
    assert "-n" in norm and "-map_metadata" in norm


def test_peak_normalization_gain():
    stderr = "[Parsed_volumedetect_0 @ 0x1] mean_volume: -20.1 dB\n[Parsed_volumedetect_0 @ 0x1] max_volume: -6.4 dB\n"
    peak = sfx.parse_max_volume(stderr)
    assert peak == -6.4
    assert sfx.normalization_gain(peak, target_db=-1.0) == pytest.approx(5.4)
    assert sfx.parse_max_volume("nothing") is None


def test_output_path_is_versioned(tmp_path):
    first = sfx.output_path(tmp_path, "whoosh")
    assert first.name == "whoosh.wav"
    first.write_bytes(b"x")
    assert sfx.output_path(tmp_path, "whoosh").name == "whoosh_v02.wav"


def test_tags_from_name():
    assert sfx.tags_from_name("Whoosh_Fast-01.wav", ["transitions"]) == ["whoosh", "fast", "transitions"]
    assert sfx.tags_from_name("pop_v03.wav", []) == ["pop"]


def test_build_catalog_indexes_user_and_generated(tmp_path):
    (tmp_path / "generated").mkdir()
    (tmp_path / "generated" / "pop.wav").write_bytes(b"x")
    (tmp_path / "hits").mkdir()
    (tmp_path / "hits" / "big_boom.mp3").write_bytes(b"x")
    (tmp_path / "readme.txt").write_text("not audio")
    catalog = sfx.build_catalog(tmp_path, probe_fn=lambda p: {"duration": 1.25})
    by_file = {e["file"]: e for e in catalog["items"]}
    assert set(by_file) == {"generated/pop.wav", "hits/big_boom.mp3"}
    assert by_file["generated/pop.wav"]["origin"] == "generated"
    assert by_file["hits/big_boom.mp3"]["origin"] == "user"
    assert by_file["hits/big_boom.mp3"]["tags"] == ["big", "boom", "hits"]
    assert by_file["hits/big_boom.mp3"]["duration"] == 1.25


def test_calm_recipes_registered():
    for name in ("sea_wash", "soft_swell"):
        assert name in sfx.RECIPES
        g = sfx.build_graph(name, duration=2.0, seed=3)
        assert g.filter.endswith("[out]") and "[0:a]" in g.filter
        assert g == sfx.build_graph(name, duration=2.0, seed=3)
