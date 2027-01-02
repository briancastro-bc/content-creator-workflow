"""``scene`` and ``qa --project-dir`` with the real HyperFrames and ffmpeg: what the other tests replace.

They also need Node.js and the browser of HyperFrames, so these tests only run when you name its CLI:

    HYPERFRAMES_CLI_ENTRY=<…/node_modules/hyperframes/dist/cli.js> uv run --with pytest pytest -q tests/test_real_hyperframes.py
"""

from __future__ import annotations

import json
import math
import os
import wave
from array import array

import pytest

import hyperframes
import qa
import wf
import wf_common as wc
from conftest import touch, write_json

pytestmark = pytest.mark.skipif("HYPERFRAMES_CLI_ENTRY" not in os.environ, reason="set HYPERFRAMES_CLI_ENTRY to run it")

TIMELINE = """<script>{ const line = { duration: () => 3, seek(t) { window.move?.(t); return line }, pause() { return line },
  play() { return line }, time: () => 0 }; (window.__timelines ||= {})["%s"] = line; }</script>"""
PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
html, body, #root { margin: 0; width: 1080px; height: 1920px; overflow: hidden; background: #123 }
.title { position: absolute; left: 90px; top: 400px; font: 700 130px sans-serif; color: #fff }
svg, canvas { position: absolute; left: 0; top: 0 }
</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="3" data-width="1080" data-height="1920">
<div class="title">Hello <b>world</b></div>
""" + "%s</div>" + TIMELINE % "main" + "</body></html>"
GRADIENT = '<defs><linearGradient id="%s"><stop stop-color="%s"/></linearGradient></defs>'
SUN = '<circle cx="600" cy="%d" r="170" fill="url(#sky)"/>'
TALK = ('<audio id="a" data-audio-group="voiceover" src="talk.wav" data-start="0.5" data-duration="%s" '
        'data-track-index="1"></audio>')
SYMBOL = '<defs><symbol id="%s"><rect width="1080" height="1920" fill="#012" fill-opacity="%s"/></symbol></defs><use href="#%s"/>'


def _svg(content, **attributes):
    names = " ".join(f'{name}="{value}"' for name, value in attributes.items())
    return f'<svg width="1080" height="1920" {names}>{content}</svg>\n'


def _talk(path):
    """Two words of 0.6 s, 0.1 s apart."""
    rate = 24000
    words = [0.5 * math.sin(2 * math.pi * 900 * i / rate) * (not 0.6 <= i / rate < 0.7) for i in range(int(1.3 * rate))]
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, rate, 0, "NONE", ""))
        out.writeframes(array("h", (round(32767 * w) for w in words)).tobytes())


def _film(folder, content):
    film = touch(folder / "index.html", (PAGE % content).encode()).parent
    _talk(film / "talk.wav")
    return film


class Found(dict):
    """Status and detail by check, the last of each; ``all`` of them in a list."""


@pytest.fixture
def check(two_projects, monkeypatch):
    """``scene`` of a film with a title and ``content``."""
    monkeypatch.setenv("WF_AGENT_ID", "me")
    job = two_projects / "jobs" / "app1" / "20261217-promo-k7m2xq"
    write_json(job / "job.json", {"id": job.name, "uid": "k7m2xq", "project": "app1", "agent": {"id": "me"}, "history": []})

    def run(content, media=None, **files):
        film = _film(job / "film", content)
        if media:
            media(film)
        for name, page in files.items():
            touch(film / "compositions" / f"{name}.html", page.encode())
        wf.main(["scene", "k7m2xq", "--project-dir", str(film)])
        checks = json.loads((job / "work" / "qa" / "film.scene.json").read_text())["checks"]
        found = Found({c["id"]: (c["status"], c["detail"]) for c in checks})
        found.all = [(c["id"], c["status"], c["detail"]) for c in checks]
        return found
    return run


def test_a_good_film(check):
    found = check(_svg(GRADIENT % ("sky", "#fa0") + GRADIENT % ("sea", "#00f") + SUN % 1200, id="sun") + TALK % 1.3)
    for cid in ("covered_text", "repeated_id", "voice_level", "voice_cut", "voice_overlap"):
        assert found[cid][0] == "pass", found
    assert "2 pieces of text" in found["covered_text"][1]


def test_a_broken_film(check):
    sun = _svg(GRADIENT % ("sky", "#fa0") + GRADIENT % ("sky", "#00f") + SUN % 475, id="sun", style="pointer-events: none")
    on_the_h = '<div style="position: absolute; left: 90px; top: 400px; width: 100px; height: 160px; background: #fff"></div>'
    found = check(sun + on_the_h + TALK % 0.9)
    assert {cid for cid, (status, _) in found.items() if status == "fail"} >= {"covered_text", "repeated_id", "voice_cut"}
    assert found["covered_text"][1].startswith("#sun (mostly #sun > circle) covers 'world' of 'Hello world' (3.0 of its 3.0 s")
    assert "#sky names 2 <linearGradient> in index.html that are not equal" in found["repeated_id"][1]


def test_a_film_that_does_not_work_is_not_approved(check):
    found = check("<script>missing.to('.title', { y: 900 })</script>" + TALK % 1.3)
    assert {found[cid][0] for cid in ("covered_text", "repeated_id", "voice")} == {"skip"}, found
    assert "missing is not defined" in found["covered_text"][1]


def test_a_drawing_that_fills_the_frame(check):
    status, detail = check(_svg('<rect width="1080" height="1920" fill="#012"/>', id="night"))["covered_text"]
    assert status == "fail" and "#night fills the frame and nobody sees 'Hello world'" in detail


def test_what_lets_the_title_be_seen(check):
    drawings = [
        "<canvas width='1080' height='1920'></canvas>",  # nothing is painted in it
        _svg('<rect width="1080" height="1920" fill="#012" fill-opacity="0.3"/>'),
        _svg('<rect width="1080" height="1920" fill="oklch(0.3 0.1 200 / 0.3)"/>'),
        "<div style='position: absolute; inset: 0; background: oklch(0.3 0.1 200 / 0.3)'></div>",
        "<div style='position: absolute; inset: 0; background: linear-gradient(transparent, #000)'></div>",
        _svg(SYMBOL % ("veil", "0.3", "veil")),
        _svg('<path d="M90 475 H900" stroke="#f00" stroke-width="14"/>'),  # a strikethrough
        _svg('<rect width="1080" height="1920" fill="#fc0"/>', style="mix-blend-mode: multiply"),
        _svg('<defs><linearGradient id="fade"><stop stop-color="#000"/><stop offset="1" stop-color="#000" stop-opacity="0"/>'
             '</linearGradient></defs><rect width="1080" height="1920" fill="url(#fade)"/>'),
        _svg('<defs><linearGradient id="haze"><stop stop-color="#000" stop-opacity="0.2"/></linearGradient>'
             '<linearGradient id="dusk" href="#haze"/></defs><rect width="1080" height="1920" fill="url(#dusk)"/>'),
        _svg('<rect width="1080" height="1920" fill="#012" fill-opacity="0.2" stroke="#fff" stroke-width="40"/>'),
        _svg('<ellipse cx="540" cy="475" rx="500" ry="180" fill="transparent" stroke="#f00" stroke-width="20"/>'),
        _svg('<filter id="grain"><feTurbulence baseFrequency="0.8"/><feComponentTransfer><feFuncA type="linear" slope="0.1"/>'
             '</feComponentTransfer></filter><rect width="1080" height="1920" filter="url(#grain)"/>'),
    ]
    status, detail = check("".join(drawings))["covered_text"]
    assert status == "pass" and "box" not in detail, detail


def test_what_hides_a_title(check):
    """Each drawing is over a title of its own, with the part of it that is solid."""
    over = '<rect x="60" width="960" height="170" %s/>'
    drawings = {
        "edge": over % 'y="690" fill="#a00" stroke="#fff" stroke-opacity="0.1" stroke-width="20"',
        "ring": '<g transform="scale(2)"><rect x="-10" y="537" width="560" height="440" fill="transparent" stroke="#f00" '
                'stroke-width="85"/></g>',
        "rough": '<filter id="wobble"><feTurbulence baseFrequency="0.02"/><feDisplacementMap in="SourceGraphic" scale="6"/>'
                 '</filter>' + over % 'y="1290" fill="#a00" filter="url(#wobble)"',
        "named": GRADIENT % ("red", "#a00") + '<defs><linearGradient id="again" href="#red"/></defs>'
                 + over % 'y="1590" fill="url(#again)"',
    }
    titles = (f'<div class="title" style="top: {top}px">Number {i}</div>' for i, top in enumerate((700, 1000, 1300, 1600)))
    svgs = [_svg(content, id=name) for name, content in drawings.items()]
    svgs[1] = f'<div style="transform: perspective(4000px) rotateY(5deg)">{svgs[1]}</div>'  # a camera turns it
    found = check("".join([*titles, *svgs]))
    told = {detail.split()[0] for cid, status, detail in found.all if (cid, status) == ("covered_text", "fail")}
    assert told == {f"#{name}" for name in drawings}, found.all


def test_what_the_timeline_moves_and_writes(check):
    """A drawing comes over the title in the last second, and a text that was not in the page is under another one."""
    found = check('<div id="price" class="title" style="top: 900px"></div>'
                  + _svg(SYMBOL % ("wall", "1", "wall"), id="wave", style="left: -1080px; height: 800px")
                  + _svg('<rect y="880" width="1080" height="200" fill="#a00"/>', id="tape")
                  + """<script>window.move = (t) => {
                    document.getElementById("wave").style.left = t < 2 ? "-1080px" : "0";
                    document.getElementById("price").textContent = Math.round(1000 * t) + " km";
                  }</script>""")
    details = [detail for cid, status, detail in found.all if cid == "covered_text" and status == "fail"]
    assert len(details) == 2, found.all
    first, second = details
    assert first.startswith("#tape (mostly #tape > rect) covers '") and " km' (3.0 of its 3.0 s on screen, 0.0-3.0 s)" in first
    assert second.startswith("#wave (mostly #wave > use) covers 'Hello world', 'world' (1.0 of its 3.0 s on screen, 2.0-3.0 s)")


def test_a_ring_that_fills_up(check):
    """Around the title at first, with only its stroke solid; then its fill is solid too, and covers it."""
    found = check(_svg('<ellipse cx="540" cy="475" rx="500" ry="180" fill="transparent" stroke="#f00" stroke-width="20"/>',
                       id="ring")
                  + """<script>window.move = (t) => {
                    document.querySelector("#ring ellipse").style.fill = t < 1.5 ? "transparent" : "#a00";
                  }</script>""")
    status, detail = found["covered_text"]
    assert status == "fail" and "#ring > ellipse) covers 'Hello world', 'world' (1.5 of its 3.0 s on screen, 1.5-3.0 s)" in detail


def test_what_nobody_has_to_read(check):
    """Small print, a text that is almost gone, and a drawing that is over the title on purpose."""
    below = "<div class='title' style='top: 900px; %s'>Terms</div>"
    found = check(below % "font-size: 30px" + below % "opacity: 0.3; top: 1000px"
                  + _svg('<rect y="880" width="1080" height="400" fill="#a00"/>', id="band")
                  + _svg('<rect y="380" width="1080" height="200" fill="#0a0"/>', id="brush",
                         **{"data-layout-allow-occlusion": ""}))
    status, detail = found["covered_text"]
    assert status == "pass" and detail.startswith("2 pieces of text") and "on purpose (it is marked): #brush" in detail, detail


def test_many_texts_under_a_drawing_on_purpose_do_not_hide_the_one_that_is_not(check):
    words = (f'<div class="title" style="top: {700 + 90 * (i // 7)}px; left: {20 + 150 * (i % 7)}px; font-size: 50px">w{i}</div>'
             for i in range(70))
    found = check("".join(words) + _svg('<rect y="680" width="1080" height="940" fill="#a00"/>', **{"data-layout-ignore": ""})
                  + _svg('<rect y="380" width="1080" height="200" fill="#a00"/>', id="tape")
                  + """<script>window.move = (t) => {
                    document.getElementById("tape").style.display = t < 1.5 ? "none" : "block";
                  }</script>""")
    status, detail = found["covered_text"]
    assert status == "fail" and detail.startswith("#tape (mostly #tape > rect) covers 'Hello world', 'world' (1.5 of its 3.0 s")


def test_the_voice_of_a_video(check, tmp_path):
    """Marked or not: it speaks with the same file as a voice."""
    def take(folder):
        _talk(folder / "talk.wav")
        wc.run([wc.require_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=320x180:r=30:d=1.3", "-i",
                str(folder / "talk.wav"), "-pix_fmt", "yuv420p", "-c:a", "aac", str(folder / "take.mp4")], check=True)
    clip = ('<%s id="%s" %s src="take.mp4" data-start="0.5" data-duration="%s" data-track-index="%d"></%s>')
    video = ("video", "person", 'data-has-audio="true" playsinline style="width: 320px"')
    marked = check(clip % (video[0], video[1], video[2] + ' data-audio-group="voiceover"', 0.9, 1, "video"), media=take)
    assert marked["voice_level"][0] == "pass", marked
    assert marked["voice_cut"][0] == "fail" and "#person stops at 1.40 s in the middle" in marked["voice_cut"][1], marked
    twice = check(clip % (*video, 1.3, 1, "video")
                  + clip % ("audio", "a", 'data-audio-group="voiceover"', 1.3, 2, "audio"), media=take)
    assert twice["voice_overlap"][0] == "fail" and "#person" in twice["voice_overlap"][1], twice
    assert twice["voice"][0] == "warn" and "do not say what they are: #person." in twice["voice"][1], twice


def test_each_sound_as_the_page_plays_it(check):
    """What the mix leaves out is not a voice; the voice of a mounted composition is, and its path is its own."""
    voice = ('<audio id="%s" data-audio-group="voiceover" src="%s" data-start="%s" data-duration="1.3" '
             'data-track-index="%d" %s></audio>')
    lane = """data-automation='{"version": 1, "lanes": [{"target": "rate", "points": [{"t": 0, "v": 1}, {"t": 1, "v": 1.2}]}]}'"""
    two = ('<template><div data-composition-id="two" data-width="1080" data-height="1920">'
           + voice % ("b", "../talk.wav", "0", 3, "") + "</div>" + TIMELINE % "two" + "</template>")
    found = check(TALK.replace("talk.wav", "/talk.wav?v=2") % 0.9
                  + "<div data-hidden>" + voice % ("gone", "talk.wav", "0.5", 2, "") + "</div>"
                  + voice % ("c", "talk.wav", "0.1", 4, lane)
                  + '<div id="host" data-composition-id="two" data-composition-src="compositions/two.html" data-start="1" '
                  'data-duration="2" data-track-index="5" data-width="1080" data-height="1920"></div>', two=two)
    told = [(cid, status, detail) for cid, status, detail in found.all if cid.startswith("voice")]
    assert ("voice_level", "warn") in [(cid, status) for cid, status, _ in told] and "#c changes its speed" in str(told), told
    (overlap,) = [detail for cid, _, detail in told if cid == "voice_overlap"]
    assert overlap.startswith("#a and #b speak at the same time from 1.0"), told
    assert "gone" not in str(told)


def test_a_mounted_composition_is_told_by_its_file(check):
    two = ('<template><div data-composition-id="two" data-width="1080" data-height="1920">'
           '<div style="position: absolute; left: 90px; top: 900px; font: 700 130px sans-serif; color: #fff">Bye</div>'
           + _svg(GRADIENT % ("sky", "#fa0") + GRADIENT % ("sky", "#00f")
                  + '<rect y="880" width="1080" height="200" fill="url(#sky)"/>', id="sea")
           + "</div>" + TIMELINE % "two" + "</template>")
    found = check('<div id="host" data-composition-id="two" data-composition-src="compositions/two.html" data-start="0" '
                  'data-duration="3" data-track-index="1" data-width="1080" data-height="1920"></div>', two=two)
    assert found["covered_text"][0] == "fail" and "#sea of compositions/two.html" in found["covered_text"][1], found
    status, detail = found["repeated_id"]
    assert status == "fail" and "#sky names 2 <linearGradient> in compositions/two.html" in detail


def test_a_render_against_its_project(tmp_path):
    film = _film(tmp_path / "film", _svg(GRADIENT % ("sky", "#fa0") + SUN % 1200, id="sun") + TALK % 1.3)
    good, bad, sheet = tmp_path / "good.mp4", tmp_path / "bad.mp4", tmp_path / "bad.jpg"
    with hyperframes.clone(film, tmp_path) as copy:
        rendered = hyperframes.run(copy, "render", ".", "-o", str(good), "--quality", "draft", "--workers", "1")
    assert good.is_file(), rendered.stderr
    wc.run([wc.require_ffmpeg(), "-v", "error", "-i", str(good),
            "-vf", "drawbox=x=560:y=1160:w=80:h=80:color=black:t=fill:enable='gte(t,1)'",
            "-af", "volume=0:enable='gte(t,1)'", str(bad)], check=True)

    def compare(video):
        checks = qa.compare_with_project(video, film, wc.probe(video), tmp_path, sheet)
        return {c["id"]: (c["status"], c["detail"]) for c in checks}

    found = compare(good)
    assert {status for status, _ in found.values()} == {"pass"} and len(found) == 3 and not sheet.exists(), found
    found = compare(bad)
    assert {cid: status for cid, (status, _) in found.items()} == {
        "same_picture": "fail", "same_duration": "pass", "same_sound": "fail"}
    assert "at 1.00, 1.50, 2.00" in found["same_picture"][1] and "the project at 1." in found["same_sound"][1], found
    assert sheet.is_file()
