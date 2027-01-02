"""Checks of a HyperFrames project before its render (no browser, no ffmpeg: both are replaced)."""

from __future__ import annotations

import json
from array import array

import pytest

import hyperframes
import levels
import qa
import scene
import wf
import wf_common as wc
from conftest import touch, write_json
from hyperframes import Sound

F = scene.FRAME


def _statuses(checks):
    return {c["id"]: c["status"] for c in checks}


def _only(checks, status):
    """The detail of the only check, which has this status."""
    assert [c["status"] for c in checks] == [status], checks
    return checks[0]["detail"]


# ---------------------------------------------------------------------------- picture

PAGE = {"every": 0.1, "texts": 2, "boxed": [], "covered": [], "unseen": [], "repeated": [], "sounds": []}


def _covered(word="cadena", seconds=1.3, visible=2.0, **data):
    return {"word": word, "text": "Se te salió la cadena", "shape": "#arm > path", "drawing": "#mono", "file": "index.html",
            "marked": False, "seconds": seconds, "visible": visible, "from": 1.2, "to": 2.4, **data}


def _unseen(text="Precio", **data):
    return {"text": text, "drawing": "#sky", "file": "index.html", "marked": False, "from": 1.0, "to": 3.0, **data}


def _look(**told):
    return scene.check_covered({**PAGE, **told})


def test_a_title_under_a_drawing_fails_and_says_where():
    detail = _only(_look(covered=[_covered("salió", 0.8), _covered()]), "fail")
    assert detail.startswith("#mono (mostly #arm > path) covers 'cadena', 'salió' of 'Se te salió la cadena' "
                             "(1.3 of its 2.0 s on screen, 1.2-2.4 s)")
    assert "data-layout-allow-occlusion" in detail
    checks = _look(covered=[_covered(), _covered("Hoy", text="Hoy", drawing="#ball", file="compositions/two.html")])
    assert len(checks) == 2 and "#ball of compositions/two.html" in checks[1]["detail"]
    assert "covers 'Hoy' (1.3" in checks[1]["detail"]  # a word that is the whole text is not told twice


@pytest.mark.parametrize("seconds, visible, status", [(0.6, 2.0, "pass"), (0.7, 2.0, "fail"), (0.2, 0.2, "pass"),
                                                      (0.3, 0.4, "fail")])
def test_a_drawing_may_pass_in_front_of_a_title(seconds, visible, status):
    _only(_look(covered=[_covered(seconds=seconds, visible=visible)]), status)


def test_a_text_that_nobody_sees_fails():
    detail = _only(_look(unseen=[_unseen(), _unseen(), _unseen("Hoy")]), "fail")
    assert "#sky fills the frame and nobody sees 'Precio' (1.0-3.0 s); 'Hoy' (1.0-3.0 s)" in detail


def test_what_is_hidden_on_purpose_or_by_a_box_is_told_and_passes():
    detail = _only(_look(covered=[_covered(marked=True)], unseen=[_unseen(marked=True)], boxed=["Gratis"]), "pass")
    assert "on purpose (it is marked): #mono; #sky" in detail and "behind a box or a picture" in detail and "'Gratis'" in detail
    assert _only(_look(), "pass").endswith("none under a drawing for a third of its time")


def test_a_film_without_a_text_to_look_at_is_not_a_pass():
    assert "inside an SVG or a canvas is not read" in _only(_look(texts=0), "warn")


def test_a_slow_page_says_how_often_it_was_looked_at():
    assert _only(_look(every=0.4), "pass").endswith("the page is slow, so it was only looked at every: 0.4 s")


def _repeated(**data):
    return {"id": "sky", "file": "index.html", "tag": "linearGradient", "count": 2, "equal": False, "painted": False, **data}


@pytest.mark.parametrize("data, code, status", [
    ({}, "document.getElementById('sky')", "fail"),
    ({"equal": True}, 'document.querySelector("#sky path")', "fail"),  # it only finds the first one
    ({"painted": True}, "", "fail"),
    ({}, "a { fill: url('#sky') }", "fail"),
    ({"equal": True, "painted": True}, "", "warn"),  # seven equal medals with their own gradient
    ({"equal": True}, "a { fill: url(#sky) }", "warn"),
    ({}, "gsap.to('#sky', {x: 1}); document.querySelectorAll('#sky'); #sky { color: red }", "pass"),  # they reach all
    ({}, "document.querySelector('#sky-2'); document.getElementById('skyline')", "pass"),
    ({}, "cards.map(card => card.querySelector('#sky'))", "warn"),  # fine: each card has its own
    ({}, "", "pass"),
])
def test_a_repeated_id_matters_when_only_the_first_one_answers(data, code, status):
    (check,) = scene.check_repeated([_repeated(**data)], {"app.js": code})
    assert check["status"] == status, check
    assert "#sky names 2 <linearGradient> in index.html" in check["detail"]


def test_no_repeated_id():
    assert _only(scene.check_repeated([], {}), "pass") == "no id names two elements"


def test_a_repeated_id_is_looked_for_in_the_code_of_its_own_composition():
    code = {"index.html": "document.getElementById('sky')", "compositions/two.html": ""}
    assert _statuses(scene.check_repeated([_repeated(file="compositions/two.html")], code)) == {"repeated_id": "pass"}
    assert _statuses(scene.check_repeated([_repeated()], code)) == {"repeated_id": "fail"}


def _answer(text):
    return {"runtime": {"findings": [{"message": "another warning"}, {"message": text}]}}


def test_parse_page():
    assert scene.parse_page(_answer('console.warn: [wf-scene] {"texts": 3, "covered": []}')) == {"texts": 3, "covered": []}
    with pytest.raises(wc.WorkflowError, match="hyperframes check"):
        scene.parse_page({"ok": True})
    with pytest.raises(wc.WorkflowError, match="not ready"):
        scene.parse_page(_answer('[wf-scene] {"error": "the composition was not ready"}'))
    with pytest.raises(wc.WorkflowError, match="cannot be read"):
        scene.parse_page(_answer('[wf-scene] {"texts": 3, "cov}'))


def test_a_page_with_errors_is_not_the_film():
    """It stopped, or its animation was never made: what it shows is no reason to pass."""
    told = _answer('[wf-scene] {"texts": 1, "covered": []}')["runtime"]["findings"]
    lost = {"severity": "error", "message": "Failed to load gsap.js. Serve it from the project."}
    for findings in ([lost], [lost, *told], [*told, lost]):
        with pytest.raises(wc.WorkflowError, match=r"the page has errors: Failed to load gsap\.js.*project\. Run `hyperframes"):
            scene.parse_page({"runtime": {"findings": findings}})


# ------------------------------------------------------------------------------ voices


def _sound(name="#vo", file="vo.wav", start=0.0, end=2.0, first=0.0, last=None, **data):
    return Sound(name, file, start, end, first, first + end - start if last is None else last, **data)


def _named(**groups):
    """Sounds by id, each one with its data-audio-group."""
    return [_sound(f"#{name}", f"{name}.wav", group=group) for name, group in groups.items()]


def test_the_voices_are_the_marked_ones_or_the_ones_that_the_caller_names():
    film = a1, a2, b = _named(a1="", a2="sfx", b="voiceover")
    assert scene.find_voices(film, ["#b"], []) == [b]
    assert scene.find_voices(film, ["#b"], ["a*"]) == [a1, a2]
    assert scene.find_voices(film, ["#b"], ["#a1", "b"]) == [a1, b]
    assert scene.find_voices(film, ["#b"], ["none"]) == []
    with pytest.raises(wc.WorkflowError, match=r"--voice c\*: no such sound.*#a1, #a2, #b"):
        scene.find_voices(film, ["#b"], ["a1", "c*"])


@pytest.mark.parametrize("groups, asked", [
    ({"voz": "", "music": ""}, "#voz, #music"), ({"voz": "", "music": "music"}, "#voz"),
    ({"host": "host", "guest": "guest", "music": "music"}, r"#host \(host\), #guest \(guest\)")])
def test_nobody_guesses_which_sounds_are_voices(groups, asked):
    with pytest.raises(wc.WorkflowError, match=rf"which of these sounds are voices\? {asked}\. .*--voice"):
        scene.find_voices(_named(**groups), [], [])


def test_a_film_whose_sounds_say_that_they_are_not_voices():
    assert scene.find_voices(_named(a="music", b="sfx"), [], []) == []


def test_another_clip_that_speaks_with_the_recording_of_a_voice_is_a_voice():
    said = {"take.mp4": _said((2, 1.0), (2, 0.0))}
    voice, again = _sound("#a", "take.mp4", group="voiceover"), _sound("#video", "take.mp4")
    others = [_sound("#clap", "take.mp4", group="sfx"), _sound("#room", "take.mp4", first=2), _sound("#music", "m.mp3")]
    assert scene.same_voice([voice, again, *others], [voice], said) == [again]


def test_a_sound_that_the_mix_leaves_out_is_not_a_marked_voice():
    page = [{"id": name, "group": group, "off": off} for name, group, off in
            (("a", "voiceover", False), ("a", "voiceover", False), ("b", "voiceover", True), ("c", "music", False))]
    assert scene.marked_voices(page) == ["#a"]


def _loud(*parts):
    """Energy per frame of a file, from (seconds, energy)."""
    return [energy for seconds, energy in parts for _ in range(round(seconds / F))]


def _said(*parts):
    """The same, in dB over or under its loud moments."""
    return scene.speech_levels(_loud(*parts))


def test_speech_is_placed_on_the_film():
    said = _said((1, 1.0), (1, 0.0), (1, 0.5))
    at = lambda sound, film=60: scene.speech_of(sound, said, film)  # noqa: E731
    assert set(at(_sound(start=10, end=13))) == {*range(500, 550), *range(600, 650)}
    assert set(at(_sound(start=10, end=11, first=2))) == set(range(500, 550))  # starts later in the file
    assert set(at(_sound(start=0, end=1.5, rate=2, last=3))) == {*range(0, 25), *range(50, 75)}  # twice as fast
    assert set(at(_sound(start=10, end=13), film=10.5)) == set(range(500, 525))  # the film ends before
    assert at(_sound(start=10, end=13))[600] == pytest.approx(-3.01, abs=0.01)
    assert scene.speech_of(_sound(), _said((2, 0.0)), 60) == {}


def test_a_clap_in_the_recording_does_not_hide_the_voice():
    said = _said((0.04, 1000.0), (2, 1.0), (2, 0.005))  # the clap is 30 dB over the voice
    assert said[:3] == pytest.approx([30, 30, 0])
    assert set(scene.speech_of(_sound(end=5), said, 60)) == set(range(202))  # and the noise, 23 dB under it, is the end of it


def test_the_noise_of_the_room_is_not_the_voice():
    said = _said((3, 1.0), (57, 10 ** -3.5))  # 35 dB under it, and much longer
    assert said[0] == 0 and said[-1] == pytest.approx(-35)
    assert set(scene.speech_of(_sound(end=60), said, 60)) == set(range(150))
    assert _said((0.2, 1.0), (20, 0.0))[0] == 0  # one short word in a silent file
    assert scene.speech_levels([]) == []


def test_half_an_hour_of_recording_does_not_take_hours():
    assert set(_said((1800, 1.0))) == {0.0}


def _faint(*clips, voice):
    return scene.check_heard([_sound(name) for name, _ in clips], [dict.fromkeys(frames, 0.0) for _, frames in clips], voice)


def test_a_clip_that_says_nothing_is_told_by_its_name():
    voice, told = [1.0] * 100 + [0.0] * 100, "#b is a voice and nobody hears a word of it"
    assert told in _only(_faint(("#a", range(100)), ("#b", ()), voice=voice), "fail")
    assert told in _only(_faint(("#b", range(0, 90, 9)), voice=voice), "fail")  # clicks, 20 ms each
    assert told in _only(scene.check_heard([_sound("#b")], [dict.fromkeys(range(50), -20.0)], voice), "fail")  # a breath
    assert _faint(("#a", range(100)), ("#b", range(50, 56)), voice=voice) == []


@pytest.mark.parametrize("under, heard", [(14, True), (16, False)])
def test_a_clip_that_nobody_hears_next_to_the_others(under, heard):
    voice = [1.0] * 100 + [10 ** (-under / 10)] * 100
    checks = _faint(("#a", range(100)), ("#b", range(100, 200)), voice=voice)
    assert checks == [] if heard else f"#b sounds {under} dB under #a" in _only(checks, "fail")


def _level(voice, rest, *speeches, others=()):
    return scene.check_voice_level([dict.fromkeys(s, 0.0) for s in speeches], voice, rest, list(others))


def test_a_voice_over_the_music_passes():
    assert "10.0 dB" in _only(_level([1.0] * 300, [0.1] * 300, range(300)), "pass")


def test_an_effect_that_hides_two_seconds_of_a_long_phrase():
    rest = [0.05] * 600
    rest[200:300] = [0.5] * 100  # from 4 to 6 s; the phrase, as a whole, is 9 dB over
    music, ding = _sound("#music", start=0, end=12), _sound("#ding", start=4, end=6)
    detail = _only(_level([1.0] * 600, rest, range(600), others=[music, ding, _sound("#late", start=9, end=10)]), "fail")
    assert detail.startswith("from 3.8 to 6.2 s the voice is 3.0 dB over everything else")
    assert "Lower #music, #ding by 3 dB (data-volume x 0.71), or raise the voice" in detail


def test_every_place_where_the_voice_is_lost_is_told_once():
    rest = [0.01] * 1000
    rest[100:200] = rest[700:800] = [2.0] * 100
    checks = _level([1.0] * 1000, rest, range(1000))
    assert [c["status"] for c in checks] == ["fail"] * 2 and all("3.0 dB under" in c["detail"] for c in checks)


def test_a_word_under_an_effect_is_a_warning():
    rest = [0.01] * 600
    rest[300:325] = [1.0] * 25  # half a second as loud as the voice: 5.9 dB over on average of 2 s
    detail = _only(_level([1.0] * 600, rest, range(600), others=[_sound("#ding", start=6, end=6.5)]), "warn")
    assert "the voice is 0.0 dB over everything else: listen to that word against #ding" in detail
    speech = {**dict.fromkeys(range(300), 0.0), **dict.fromkeys(range(300, 600), -25.0)}  # only the breath after the phrase
    assert _only(scene.check_voice_level([speech], [1.0] * 600, rest, []), "pass")


def test_a_phrase_shorter_than_a_window():
    voice, rest = [0.0] * 300, [0.1] * 300
    voice[100:115] = [0.1] * 15  # 0.3 s as loud as the music
    assert _only(_level(voice, rest, range(100, 115)), "fail").startswith("from 2.0 to 2.3 s")
    voice[100:115] = [1.0] * 15
    _only(_level(voice, rest, range(100, 115)), "pass")


def test_a_word_alone_in_a_long_clip():
    voice, rest = [1.0] * 30 + [0.0] * 270, [0.1] * 300
    voice[150:180] = [0.1] * 30  # 0.6 s, three seconds after the first one
    assert _only(_level(voice, rest, [*range(30), *range(150, 180)]), "fail").startswith("from 2.8 to 3.8 s the voice is 0.0 dB")


def test_short_words_far_from_each_other():
    voice, rest, words = [0.0] * 600, [0.1] * 600, [*range(50, 65), *range(250, 265), *range(450, 465)]  # 0.3 s each
    for i in words:
        voice[i] = 1.0
    assert "10.0 dB" in _only(_level(voice, rest, words), "pass")
    voice[250:265] = [0.1] * 15
    assert _only(_level(voice, rest, words), "fail").startswith("from 5.0 to 5.3 s the voice is 0.0 dB")
    breath = {**dict.fromkeys(range(50, 65), 0.0), **dict.fromkeys(range(250, 265), -20.0)}
    _only(scene.check_voice_level([breath], voice, rest, []), "pass")  # after the word, and it is not one


def test_a_short_phrase_next_to_another_one():
    voice, rest = [1.0] * 300, [0.1] * 300
    voice[100:115] = [0.1] * 15  # 0.3 s as loud as the music: every window has enough of the phrase that follows
    told = _only(_level(voice, rest, range(100, 115), range(120, 200)), "fail")
    assert told.startswith("from 2.0 to 2.3 s the voice is 0.0 dB")


def test_a_voice_that_the_mix_does_not_carry():
    _only(_level([0.0] * 200, [0.0] * 200, range(50, 150)), "fail")
    assert _level([0.0] * 200, [0.1] * 200, []) == []  # nobody speaks: ``check_heard`` tells it


def test_speech_that_goes_on_after_the_end_of_the_mix():
    _only(_level([1.0] * 100, [0.1] * 98, range(60, 103)), "pass")


PHRASE = _loud((0.6, 1.0), (0.1, 0.0), (0.6, 1.0), (0.7, 0.0))  # two words and a silent end
TAKES = _loud((0.6, 1.0), (0.6, 0.0), (0.6, 1.0), (0.6, 0.0), (0.6, 1.0))  # the same word three times


def _cuts(*voices, film=60.0, loud=PHRASE):
    return scene.check_voice_cut(list(voices), {v.file: scene.speech_levels(loud) for v in voices}, film)


@pytest.mark.parametrize("end", [2.0, 1.35, 1.25], ids=["whole", "without its silence", "50 ms are not a word"])
def test_a_whole_phrase_is_not_cut(end):
    _only(_cuts(_sound(end=end)), "pass")


@pytest.mark.parametrize("end", [0.3, 0.65, 0.9], ids=["in a word", "between words", "in the last word"])
def test_a_clip_that_leaves_words_out(end):
    assert (f"#vo stops at {5 + end:.2f} s in the middle of what it says: {2 - end:.2f} s of vo.wav are left out"
            in _only(_cuts(_sound(start=5, end=5 + end)), "fail"))


def test_a_word_said_softly_is_a_word():
    softly = _loud((0.6, 1.0), (0.1, 0.0), (0.6, 10 ** -1.2), (0.7, 0.0))
    _only(_cuts(_sound(end=0.9), loud=softly), "fail")
    _only(_cuts(_sound(end=0.9), loud=[e + 10 ** -1.8 for e in softly]), "fail")  # also in a noisy street
    _only(_cuts(_sound(end=2.0), loud=[e + 10 ** -1.8 for e in softly + softly[-35:] * 2]), "pass")  # the street is not a word


def test_a_film_that_ends_before_the_voice():
    assert "stops at 5.50 s with the film in the middle" in _only(_cuts(_sound(start=5, end=7), film=5.5), "fail")
    pause = _loud((1, 1.0), (0.6, 0.0), (1, 1.0), (0.4, 0.0))  # the clip has another phrase to say: it is not another take
    assert "stops at 6.30 s with the film" in _only(_cuts(_sound(start=5, end=8), film=6.3, loud=pause), "fail")
    _only(_cuts(_sound(start=5, end=6.65), film=6.3, loud=pause), "warn")  # 50 ms of that phrase are not a word
    _only(_cuts(_sound(start=5, end=8), film=7.7, loud=pause), "pass")  # its silent end
    late = _cuts(_sound(), _sound("#late", "late.wav", start=6, end=8), film=5.5)
    assert "#late starts at 6.00 s, when the film is over (5.50 s)" in _only(late, "fail")


def test_a_clip_that_skips_the_first_words():
    assert "#vo starts at 5.00 s in the middle of what it says: it skips 0.65 s of vo.wav" in _only(
        _cuts(_sound(start=5, end=6.35, first=0.65)), "fail")


@pytest.mark.parametrize("pause, status", [(0.2, "fail"), (0.4, "warn")], ids=["a breath", "a pause"])
def test_a_cut_in_the_middle_of_a_pause(pause, status):
    loud = _loud((1, 1.0), (pause, 0.0), (1, 1.0))
    _only(_cuts(_sound(end=1 + pause / 2), loud=loud), status)
    _only(_cuts(_sound(end=1 + pause / 2, first=1 + pause / 2), loud=loud), status)


def test_another_take_of_the_same_file_is_a_warning():
    first, last = _sound("#first", end=0.9), _sound("#last", start=0.9, end=1.8, first=2.1)
    assert "1.2 s of speech of vo.wav are not heard, from 0.90 to 3.00 s of the file (after #first)" in _only(
        _cuts(first, loud=TAKES), "warn")
    assert "from 0.00 to 2.10 s of the file (before #last)" in _only(_cuts(last, loud=TAKES), "warn")
    assert "0.6 s of speech of vo.wav are not heard, from 0.90 to 2.10 s of the file (after #first, before #last)" in _only(
        _cuts(first, last, loud=TAKES), "warn")


def test_a_short_word_left_out_between_two_clips():
    loud = _loud((0.6, 1.0), (0.1, 0.0), (0.2, 1.0), (0.1, 0.0), (0.6, 1.0))
    a, b = _sound("#a", end=0.7), _sound("#b", start=0.7, end=1.4, first=0.9)
    assert "0.2 s of speech of vo.wav are not heard, from 0.70 to 0.90 s" in _only(_cuts(a, b, loud=loud), "warn")


def test_a_recording_edited_in_several_clips():
    a, b = _sound("#a", end=0.65), _sound("#b", start=1.5, end=2.85, first=0.65)
    _only(_cuts(a, b), "pass")  # a longer pause between the two words
    _only(_cuts(b, a), "pass")
    other = _sound("#b", "other.wav", start=1.5, end=2.85, first=0.65)
    assert [c["status"] for c in _cuts(a, other)] == ["fail", "fail"]  # the rest of another file is not the rest


def test_a_word_split_between_two_clips():
    a = _sound("#a", end=0.3)
    assert "#a and #b split a word: it stops at 0.30 s and goes on at 1.00 s" in _only(
        _cuts(a, _sound("#b", start=1, end=2.7, first=0.3)), "fail")
    _only(_cuts(a, _sound("#b", start=0.3, end=2.0, first=0.3)), "pass")
    skips = _sound("#b", start=0.3, end=1.5, first=0.8)  # half of the first word and the start of the second are missing
    assert "#a stops at 0.30 s in the middle" in _only(_cuts(a, skips), "fail")


def test_two_phrases_at_the_same_time():
    a, b = _sound("#a", "a.wav", 0, 2), _sound("#b", "b.wav", 1, 3)
    said = _said((1.3, 1.0), (0.7, 0.0))

    def check(second):
        return scene.check_voice_overlap([a, second], [scene.speech_of(v, said, 60) for v in (a, second)])

    assert "#a and #b speak at the same time from 1.00 to 1.30 s" in _only(check(b), "fail")
    _only(check(_sound("#b", "b.wav", 1.25, 3.25)), "pass")  # only the end of a tail


# --------------------------------------------------------------------------------- mix


@pytest.mark.parametrize("gain, loudest, voice_fails, advice", [
    (6.0, 1.0, False, "multiply every data-volume by 2.00"),
    (-3.0, 1.0, False, "multiply every data-volume by 0.71"),
    (6.0, 2.5, False, "it needs +6.0 dB, and a data-volume over 3.98 does not sound louder: raise the recordings themselves"),
    (6.0, 1.0, True, "correct the voice first, it changes the mix"),
])
def test_the_loudness_of_the_mix_says_what_to_change(gain, loudest, voice_fails, advice):
    checks = [{"id": "loudness_integrated", "status": "fail", "detail": "off"},
              {"id": "true_peak", "status": "fail", "detail": "high"}]
    assert [c["detail"] for c in scene.correct_loudness(checks, gain, loudest, voice_fails)] == [f"off: {advice}", "high"]
    good = [{"id": "loudness_integrated", "status": "pass", "detail": "fine"}]
    assert scene.correct_loudness(good, 0.3, loudest, voice_fails) == good


# ----------------------------------------------------------------------------- command

PROJECT = "jobs/app1/20261217-promo-k7m2xq/film"
SOUND_CHECKS = ("voice_level", "voice_cut", "voice_overlap", "loudness_integrated", "true_peak")


@pytest.fixture
def film(two_projects, monkeypatch):
    """A job with a 4 s film (a phrase over music) in a HyperFrames that answers what the test wants."""
    job = two_projects / "jobs" / "app1" / "20261217-promo-k7m2xq"
    write_json(job / "job.json", {"id": job.name, "uid": "k7m2xq", "project": "app1", "history": [],
                                  "agent": {"id": "me"}, "status": "brief"})
    touch(two_projects / PROJECT / "index.html", b"<body></body>")
    touch(two_projects / PROJECT / "vo.wav", b"voice")
    touch(two_projects / PROJECT / "vo2.wav", b"voice")
    monkeypatch.setenv("WF_AGENT_ID", "me")

    class Film:
        root, folder = two_projects, job
        sounds = [_sound("#voz", "vo.wav", 1, 3, group="voiceover"), _sound("#music", "m.mp3", 0, 4, group="music")]
        page: dict = {**PAGE, "sounds": [{"id": s.id, "group": s.group, "off": False} for s in sounds]}
        music, loudness = 0.1, {"integrated": -14.0, "true_peak": -2.0, "lra": 3}
        silenced: set = set()

        def run(self, *args):
            self.silenced.clear()
            return wf.main(["scene", "k7m2xq", "--project-dir", str(two_projects / PROJECT), *args])

        def checks(self):
            return _statuses(json.loads((job / "work" / "qa" / "film.scene.json").read_text())["checks"])

    world = Film()

    def samples(path, band):
        second = levels.RATE * levels.CHANNELS
        if path.parent.name == "film":  # a voice
            return array("f", [0.0 if path.name == "silent.wav" else 0.5] * 2 * second)
        voices = {s.file for s in world.sounds if s.file.startswith("vo")}
        voice = 0.5 if voices - world.silenced else 0.0
        return array("f", [world.music] * second + [world.music + voice] * 2 * second + [world.music] * second)

    def query(cwd, *args):
        assert cwd != two_projects / PROJECT and (cwd / "wf-scene.html").read_bytes().startswith(b"<body>")
        assert args[args.index("--max-issues") + 1] == "9999"  # the answer comes among the problems of the page
        return _answer("[wf-scene] " + json.dumps(world.page))

    def silence(copy, file):
        assert copy != two_projects / PROJECT
        world.silenced.add(file)

    monkeypatch.setattr(hyperframes, "query", query)
    monkeypatch.setattr(hyperframes, "sounds", lambda copy, page: world.sounds)
    monkeypatch.setattr(hyperframes, "export_mix", lambda copy, out: out if world.sounds else None)
    monkeypatch.setattr(hyperframes, "silence", silence)
    monkeypatch.setattr(levels, "samples", samples)
    monkeypatch.setattr(qa, "measure_loudness", lambda mix: world.loudness)
    return world


def test_a_good_film_passes_and_leaves_a_report(film, capsys):
    assert film.run() == 0
    assert "SCENE PASS → jobs/app1/20261217-promo-k7m2xq/work/qa/film.scene.json" in capsys.readouterr().out
    report = json.loads((film.folder / "work" / "qa" / "film.scene.json").read_text())
    assert report["status"] == "pass" and report["project"] == PROJECT
    assert film.checks() == dict.fromkeys(("covered_text", "repeated_id", *SOUND_CHECKS), "pass")
    job = json.loads((film.folder / "job.json").read_text())
    assert job["status"] == "brief"  # it is not a step of the delivery
    assert {k: job["history"][-1][k] for k in ("event", "project", "status", "agent")} == {
        "event": "scene", "project": PROJECT, "status": "pass", "agent": "me"}


def test_the_project_is_not_touched_and_nothing_is_left_behind(film):
    before = {p: p.read_bytes() for p in (film.root / PROJECT).rglob("*") if p.is_file()}
    assert film.run() == 0
    assert {p: p.read_bytes() for p in (film.root / PROJECT).rglob("*") if p.is_file()} == before
    assert [p.name for p in (film.folder / "work").iterdir()] == ["qa"]


def test_what_is_wrong_fails(film, capsys):
    film.page = {**film.page, "covered": [_covered()], "repeated": [_repeated()]}
    touch(film.root / PROJECT / "index.html", b"<body><script>document.getElementById('sky')</script></body>")
    film.music, film.loudness = 0.4, {"integrated": -17.0, "true_peak": -0.5, "lra": 3}
    assert film.run() == 1
    assert film.checks() == {"covered_text": "fail", "repeated_id": "fail", "loudness_integrated": "fail", "true_peak": "fail",
                             "voice_level": "fail", "voice_cut": "pass", "voice_overlap": "pass"}
    out = capsys.readouterr().out
    assert "Lower #music by" in out and "correct the voice first" in out


def test_a_page_that_does_not_answer_is_incomplete_and_the_sound_is_checked(film):
    film.page = {"error": "the composition was not ready"}
    assert film.run() == 2
    assert film.checks() == {"covered_text": "skip", "repeated_id": "skip", "voice": "skip",  # the page has the marks
                             "loudness_integrated": "pass", "true_peak": "pass"}


def test_a_full_disk_is_incomplete(film, monkeypatch):
    def broken(copy):
        raise OSError("No space left on device")
    monkeypatch.setattr(hyperframes, "sources", broken)
    assert film.run() == 2 and film.checks()["covered_text"] == "skip"


def test_a_project_that_cannot_be_copied_is_incomplete(film, monkeypatch):
    monkeypatch.setattr(hyperframes.shutil, "copyfile", lambda *a: (_ for _ in ()).throw(OSError(28, "No space left")))
    assert film.run() == 2 and film.checks() == {"film": "skip"}


def test_a_page_in_another_encoding(film):
    touch(film.root / PROJECT / "index.html", "<body>español</body>".encode("latin-1"))
    assert film.run() == 0


def test_a_mix_that_cannot_be_made_is_incomplete(film, monkeypatch):
    def broken(copy, out):
        raise wc.WorkflowError("hyperframes audio --export-mix failed")
    monkeypatch.setattr(hyperframes, "export_mix", broken)
    assert film.run() == 2
    assert film.checks() == {"covered_text": "pass", "repeated_id": "pass", "sound": "skip"}


def test_a_film_without_marks_is_incomplete_until_someone_says_which_are_the_voices(film, capsys):
    film.sounds, film.page = [_sound("#voz", "vo.wav", 1, 3), _sound("#music", "m.mp3", 0, 4)], PAGE
    assert film.run() == 2
    assert "which of these sounds are voices? #voz, #music" in capsys.readouterr().out
    assert film.checks()["loudness_integrated"] == "pass"  # the rest is checked all the same
    assert film.run("--voice", "v*") == 0 and film.checks()["voice_cut"] == "pass"
    assert film.run("--voice", "none") == 0 and "voice_cut" not in film.checks()


def test_a_sound_that_does_not_say_what_it_is_next_to_a_marked_voice(film, capsys):
    film.sounds = [*film.sounds, _sound("#take", "take.mp4", 0, 4)]
    assert film.run() == 0 and film.checks()["voice"] == "warn"
    assert "these sounds do not say what they are: #take." in capsys.readouterr().out
    assert film.run("--voice", "voz") == 0 and "voice" not in film.checks()  # the caller knows


def test_a_voice_that_sounds_twice_when_only_one_clip_is_marked(film):
    film.sounds = [*film.sounds, _sound("#video", "vo.wav", 1.08, 3.08)]
    assert film.run() == 1 and film.checks()["voice_overlap"] == "fail"


def test_a_silent_clip_between_two_voices_fails(film, capsys):
    film.sounds = [*film.sounds, _sound("#mute", "silent.wav", 3, 4, group="voiceover")]
    assert film.run() == 1 and film.checks()["voice_level"] == "fail"
    assert "#mute is a voice and nobody hears a word of it" in capsys.readouterr().out


def test_a_voice_at_volume_0_fails(film, capsys):
    film.sounds = [film.sounds[1]]  # HyperFrames does not tell the sounds at volume 0
    assert film.run() == 1
    assert "#voz is marked as a voice and does not sound" in capsys.readouterr().out
    film.sounds = [_sound("#voz-2", "vo.wav", 1, 3, group="voiceover"), *film.sounds]
    assert film.run() == 1 and film.checks()["voice_level"] == "fail"  # the other ones are fine, and it does not say "pass"


def test_every_voice_is_taken_out_of_the_rest(film):
    first, second = (_sound(f"#voz-{i}", file, i, i + 1, group="voiceover") for i, file in ((1, "vo.wav"), (2, "vo2.wav")))
    film.sounds = [first, second, film.sounds[1]]
    film.page = {**film.page, "sounds": [{"id": s.id, "group": s.group, "off": False} for s in film.sounds]}
    film.run()
    assert film.silenced == {"vo.wav", "vo2.wav"} and film.checks()["voice_level"] == "pass"


def test_a_voice_that_changes_its_speed_is_for_someone_to_hear(film, capsys):
    film.sounds = [_sound("#voz", "vo.wav", 1, 2, group="voiceover", ramp=True), film.sounds[1]]
    assert film.run() == 0 and film.silenced == {"vo.wav"}  # alone it would be a cut voice
    assert film.checks()["voice_level"] == "warn" and "voice_cut" not in film.checks()
    assert "#voz changes its speed on the way" in capsys.readouterr().out


def test_a_voice_after_the_end_of_the_film_fails(film):
    film.sounds = [_sound("#voz", "vo.wav", 5, 7, group="voiceover"), film.sounds[1]]
    assert film.run() == 1
    assert film.checks()["voice_cut"] == "fail" and "voice_level" not in film.checks()


def test_a_film_without_sound_is_a_warning_unless_it_has_voices(film, capsys):
    film.sounds = []
    assert film.run() == 1
    assert "the film has no sound, and it has voices: #voz" in capsys.readouterr().out
    film.page = PAGE
    assert film.run("--voice", "vo-*") == 1
    for args in ((), ("--voice", "none")):
        assert film.run(*args) == 0
        assert film.checks()["sound"] == "warn"


def test_two_projects_with_the_same_name_have_their_own_report(film):
    for folder in ("intro/film", "outro/film"):
        touch(film.folder / folder / "index.html", b"<body></body>")
        film.silenced.clear()
        assert wf.main(["scene", "k7m2xq", "--project-dir", str(film.folder / folder)]) == 0
    assert sorted(p.name for p in (film.folder / "work" / "qa").iterdir()) == ["intro-film.scene.json", "outro-film.scene.json"]


def test_only_the_owner_of_the_job(film, monkeypatch):
    monkeypatch.setenv("WF_AGENT_ID", "other")
    assert film.run() == 3
    assert not (film.folder / "work").exists()


def test_a_folder_that_is_not_a_hyperframes_project(film, capsys):
    assert wf.main(["scene", "k7m2xq", "--project-dir", str(film.folder)]) == 1
    assert "no index.html" in capsys.readouterr().err
