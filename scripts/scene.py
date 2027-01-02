"""Checks of a HyperFrames project before it is rendered: covered titles, repeated ids, voice, loudness.

    wf.py scene <job> --project-dir <dir> [--voice <id>] [--voice <id>] ...

Run it once ``hyperframes check`` passes and before each preview: it takes seconds, a render minutes. A page
with errors is not the film, so it is not checked (exit 2).
It looks for what ``hyperframes check`` does not see and ``qa`` would find too late, or never:

  covered_text    a drawing (SVG) covers a title or a caption during a third of its time or more, or all the
                  frame while a text is on screen, so that nobody sees it
  repeated_id     the film uses an id that several elements have, and only the first one answers
  voice_level     the voice is less than 5 dB over everything else, on average of 2 s: words are lost
                  (a warning when it is less than 3 dB during half a second); or one of its clips says
                  nothing, or is 15 dB under another one
  voice_cut       a clip, or the film, stops in the middle of what the voice says (a warning when a whole
                  phrase of a file is never heard: it may be another take)
  voice_overlap   two phrases speak at the same time
  loudness_integrated, true_peak   of the mix that the render will carry, against the config

The voices are the sounds with ``data-audio-group="voiceover"``; ``music`` and ``sfx`` are the others. ``--voice``
names the voices instead, by id or by pattern (``--voice 'vo-*'``); ``--voice none`` says that there are none. It
does not guess.

The project is not touched: it works on a copy inside jobs/<job>/work/. Writes
jobs/<job>/work/qa/<project folder>.scene.json. Exit codes: 0 pass, 1 any failure, 2 incomplete (a check
could not run), 3 refused (the job belongs to another agent or is busy).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from fnmatch import fnmatchcase
from itertools import combinations
from pathlib import Path
from typing import Any, Iterable, NamedTuple

import agents
import hyperframes
import levels
import qa
import wf_common as wc
from hyperframes import Sound

PAGE_SCRIPT = wc.SCRIPTS_DIR / "scene_page.js"
MARK = "[wf-scene]"

COVERED_SHARE, COVERED_SECONDS = 1 / 3, 0.3  # of the time a word is on screen
SLOW = 0.15  # seconds between looks at the page: it takes more only when the page is slow
# Ways to use an id that reach only the first element that has it; a CSS rule or gsap.to("#id") reach all of them.
FINDS_ONE = r"document\s*\.\s*(?:getElementById\(\s*[\"'`]{0}[\"'`]|querySelector\(\s*[\"'`]#{0}(?![\w-]))"
FINDS_ONE_INSIDE = r"querySelector\(\s*[\"'`]#{0}(?![\w-])"  # the first one in an element, and each element may have its own
PAINTS_WITH = r"url\(\s*[\"']?#{0}[\"']?\s*\)"

VOICEOVER, OTHERS = "voiceover", ("music", "sfx")  # the data-audio-group of the voices, and of what is not one
FRAME = 0.02  # seconds
SPEAKING_DB = 28  # under the loud moments of its file, the voice is still speaking
WORD_DB = 16  # … and this close to them, a word is being said: what is under it may be the noise of a street
FAINT_DB = 15  # under the loudest voice clip, another one is not heard


class Rule(NamedTuple):
    """The voice has to be ``over`` dB above the rest in every ``window`` with at least ``speech`` seconds of it."""

    window: float
    speech: float
    over: float


PHRASE, WORD = Rule(2.0, 0.5, 5.0), Rule(0.5, 0.25, 3.0)
STEP = 0.04  # seconds between windows
LOST_WORD = 0.1  # seconds: less speech than this is not a word
JOIN = 0.05  # seconds: two clips this close follow each other
REACH, EDGE = 0.15, 0.06  # seconds next to a cut: speech there is the same phrase, or the same word
MAX_OVERLAP = 0.1  # seconds

Speech = dict[int, float]  # frame of the film → dB over or under the loud moments of its file
Spot = tuple[float, float, float]  # from, to (seconds of the film) and dB of the voice over everything else


def _check(cid: str, status: str, detail: str) -> dict:
    return {"id": cid, "status": status, "detail": detail}


def _some(parts: Iterable[str], limit: int = 3) -> str:
    parts = list(parts)
    return "; ".join(parts[:limit]) + (f"; and {len(parts) - limit} more" if len(parts) > limit else "")


# ----------------------------------------------------------------------- picture (pure)


def _by_drawing(found: Iterable[dict]) -> dict[str, list[dict]]:
    drawings: dict[str, list[dict]] = {}
    for item in found:
        where = "" if item["file"] == "index.html" else f" of {item['file']}"
        drawings.setdefault(item["drawing"] + where, []).append(item)
    return drawings


def _covers(items: list[dict]) -> str:
    """The words that a drawing covers, by text, the worst first."""
    texts: dict[str, list[dict]] = {}
    for item in sorted(items, key=lambda i: -i["seconds"]):
        texts.setdefault(item["text"], []).append(item)
    return _some(", ".join(dict.fromkeys(f"'{i['word']}'" for i in words)) + ("" if words[0]["word"] == text else f" of '{text}'")
                 + " ({seconds:.1f} of its {visible:.1f} s on screen, {from:.1f}-{to:.1f} s)".format(**words[0])
                 for text, words in texts.items())


def check_covered(told: dict) -> list[dict]:
    """One failure per drawing that hides text, from what the page saw."""
    covered = [c for c in told["covered"] if c["seconds"] >= max(COVERED_SECONDS, c["visible"] * COVERED_SHARE)]
    out = [_check("covered_text", "fail",
                  f"{drawing} (mostly {items[0]['shape']}) covers {_covers(items)}. Move one of them, or mark the "
                  "drawing with data-layout-allow-occlusion if it is meant to")
           for drawing, items in _by_drawing(c for c in covered if not c["marked"]).items()]
    for drawing, items in _by_drawing(u for u in told["unseen"] if not u["marked"]).items():
        texts = dict.fromkeys("'{text}' ({from:.1f}-{to:.1f} s)".format(**i) for i in items)
        out.append(_check("covered_text", "fail", f"{drawing} fills the frame and nobody sees {_some(texts)}. Take it away "
                                                  "in time, or put it under them"))
    if out:
        return out
    if not told["texts"]:
        return [_check("covered_text", "warn", "no text of 39 px or more (in a frame 1080 px wide) to look at: what is written "
                                               "inside an SVG or a canvas is not read, so look at it in the preview")]
    notes = {"covers text on purpose (it is marked)": _by_drawing(i for i in (*covered, *told["unseen"]) if i["marked"]),
             "always behind a box or a picture (see `hyperframes check`)": [f"'{text}'" for text in told["boxed"]],
             "the page is slow, so it was only looked at every": [f"{told['every']:.1f} s"] if told["every"] > SLOW else []}
    return [_check("covered_text", "pass", "; ".join([
        f"{told['texts']} pieces of text (39 px or more, in a frame 1080 px wide), none under a drawing for a third "
        "of its time",
        *(f"{note}: {_some(which)}" for note, which in notes.items() if which)]))]


def check_repeated(repeated: list[dict], code: dict[str, str]) -> list[dict]:
    """Ids that several elements have, when the film uses them in a way that reaches only the first one.

    ``code``: text of each file of the project. An id that nobody uses is harmless.
    """
    out, unused = [], []
    for r in repeated:
        text = "\n".join(t for name, t in code.items() if name == r["file"] or not name.endswith(".html"))
        uses = lambda way: re.search(way.format(re.escape(r["id"])), text)  # noqa: B023, E731
        names = f"#{r['id']} names {r['count']} <{r['tag']}> in {r['file']}"
        if uses(FINDS_ONE):
            out.append(_check("repeated_id", "fail", f"{names}, and document.getElementById or querySelector only finds the "
                                                     "first one. Select them by class, or give each one its own id"))
        elif (r["painted"] or uses(PAINTS_WITH)) and not r["equal"]:
            out.append(_check("repeated_id", "fail", f"{names} that are not equal, and url(#{r['id']}) or href paint always "
                                                     "with the first one. Give each one its own id"))
        elif r["painted"] or uses(PAINTS_WITH):
            out.append(_check("repeated_id", "warn", f"{names}: fine while they are equal and the first one is in the page"))
        elif uses(FINDS_ONE_INSIDE):
            out.append(_check("repeated_id", "warn", f"{names}, and querySelector only finds the first one in an element: fine "
                                                     "if each one is looked for in its own"))
        else:
            unused.append(names)
    told = f"{_some(unused)}: nothing was found that reaches only the first one" if unused else "no id names two elements"
    return out or [_check("repeated_id", "pass", told)]


def parse_page(data: dict) -> dict:
    """What scene_page.js told, from the answer of ``hyperframes check --json``. A page with errors is not the film."""
    findings = (data.get("runtime") or {}).get("findings") or []
    errors = [str(f.get("message")) for f in findings if f.get("severity") == "error"]
    if errors:
        said = _some(errors, 2)[:500].rstrip(".")
        raise wc.WorkflowError(f"the page has errors: {said}. Run `hyperframes check` and fix them first")
    for finding in findings:
        message = str(finding.get("message"))
        if MARK in message:
            try:
                told = json.loads(message[message.index("{"):message.rindex("}") + 1])
            except ValueError as exc:
                raise wc.WorkflowError(f"the page sent an answer that cannot be read: {exc}") from exc
            if "error" in told:
                raise wc.WorkflowError(f"the page could not be checked: {told['error']}")
            return told
    raise wc.WorkflowError("the page did not answer: run `hyperframes check` and fix its errors first")


# ------------------------------------------------------------------------- voice (pure)


def marked_voices(page: list[dict]) -> list[str]:
    """Names of the sounds that the page marks as voices and does not mute. ``page``: see ``hyperframes.parse_sounds``."""
    return list(dict.fromkeys(f"#{s['id']}" for s in page if s["group"] == VOICEOVER and not s["off"]))


def without_role(sounds: list[Sound]) -> str:
    """The sounds that do not say what they are, each one with its group if it has one."""
    return ", ".join(s.name + (f" ({s.group})" if s.group else "") for s in sounds if s.group not in (VOICEOVER, *OTHERS))


def find_voices(sounds: list[Sound], marked: list[str], named: list[str]) -> list[Sound]:
    """The sounds that ``--voice`` names or, without it, the ones marked as voiceover; an error when nobody says."""
    names = ", ".join(s.name for s in sounds)
    if named:
        patterns = [name.lstrip("#") for name in named if name != "none"]
        lost = [p for p in patterns if not any(fnmatchcase(s.id, p) for s in sounds)]
        if lost:
            raise wc.WorkflowError(f"--voice {', '.join(lost)}: no such sound in the film, or its volume is 0 (it has {names})")
        return [s for s in sounds if any(fnmatchcase(s.id, p) for p in patterns)]
    if not marked and without_role(sounds):
        raise wc.WorkflowError(f"which of these sounds are voices? {without_role(sounds)}. Put data-audio-group=\"{VOICEOVER}\" "
                               f"on them, and {' or '.join(OTHERS)} on the others, or pass --voice <id or pattern> "
                               "(--voice none: there are none)")
    return [s for s in sounds if s.group == VOICEOVER]


def same_voice(sounds: list[Sound], voices: list[Sound], said: dict[str, list[float]]) -> list[Sound]:
    """Other clips that speak with the file of a voice, and do not say that they are something else: a voice too."""
    return [s for s in sounds if s.file in said and s not in voices and s.group not in OTHERS
            and _heard(said[s.file], s.first, s.last) > LOST_WORD]


def speech_levels(energies: list[float]) -> list[float]:
    """dB of each frame of a voice file over or under its loud moments, from their energies.

    The loudest 5 %, up to 0.2 s, does not count: it may be a click or a clap.
    """
    least = max(energies, default=0.0) * 1e-4
    sounding = sorted(e for e in energies if e > least)
    top = sounding[-1 - min(10, len(sounding) // 20)] if sounding else 1.0
    return [levels.db(e / top) for e in energies]


def speech_of(sound: Sound, said: list[float], film: float) -> Speech:
    """Frames of the film in which a clip speaks; ``said``: the ``speech_levels`` of its file."""
    out = {}
    for frame in range(round(sound.start / FRAME), round(min(sound.end, film) / FRAME)):
        at = sound.first + max(0.0, frame * FRAME - sound.start) * sound.rate
        index = int(at / FRAME + 1e-6)
        if index < len(said) and said[index] > -SPEAKING_DB:
            out[frame] = said[index]
    return out


def _words(speech: Speech) -> list[list[int]]:
    """The frames in which a clip says something clearly, by words or by phrases without a pause."""
    out: list[list[int]] = []
    for frame in (f for f, level in speech.items() if level > -WORD_DB):
        if out and (frame - out[-1][-1]) * FRAME < REACH:
            out[-1].append(frame)
        else:
            out.append([frame])
    return [word for word in out if len(word) * FRAME > LOST_WORD]


def check_heard(voices: list[Sound], speeches: list[Speech], voice: list[float]) -> list[dict]:
    """The voice clips that nobody hears: they say nothing, or they are far under the loudest one."""
    out, heard = [], []
    for sound, speech in zip(voices, speeches):
        frames = [f for word in _words(speech) for f in word if f < len(voice)]
        if frames:
            heard.append((levels.db(sum(voice[f] for f in frames) / len(frames)), sound.name))
        else:
            out.append(_check("voice_level", "fail", f"{sound.name} is a voice and nobody hears a word of it: look at its file, "
                                                     "and at the part of it that plays"))
    top, loudest = max(heard, default=(0.0, ""))
    return out + [_check("voice_level", "fail", f"{name} sounds {top - level:.0f} dB under {loudest}, and is not heard at the "
                                                "volume of the other one: raise its data-volume, or its recording")
                  for level, name in heard if top - level > FAINT_DB]


def voice_margins(frames: Iterable[int], voice: list[float], rest: list[float], rule: Rule) -> list[Spot]:
    """How much the voice is over everything else in each window of the film that has enough speech."""
    size = min(len(voice), len(rest))
    sums = [(0.0, 0.0, 0)]
    speaking = set(frames)
    for i in range(size):
        v, r, n = sums[-1]
        sums.append((v + voice[i], r + rest[i], n + 1) if i in speaking else (v, r, n))
    width, step = min(size, round(rule.window / FRAME)), round(STEP / FRAME)
    out = []
    for a in range(0, size - width + 1, step):
        (v0, r0, n0), (v1, r1, n1) = sums[a], sums[a + width]
        if (n1 - n0) * FRAME >= rule.speech:
            out.append((a * FRAME, (a + width) * FRAME, levels.db((v1 - v0) / max(r1 - r0, 1e-12))))
    return out


def phrase_margins(speeches: list[Speech], voice: list[float], rest: list[float]) -> list[Spot]:
    """How much the voice is over everything else in each phrase: by windows, and as a whole what does not fill one."""
    size = min(len(voice), len(rest))
    out = voice_margins({f for speech in speeches for f in speech}, voice, rest, PHRASE)
    judged = {f for start, end, _ in _merge(out) for f in range(round(start / FRAME), round(end / FRAME))}
    for speech in speeches:
        if speech and (max(speech) - min(speech)) * FRAME < PHRASE.window:
            alone = [list(speech)]
        else:
            alone = [word for word in _words(speech) if not judged.issuperset(word)]  # far from any other one
        for frames in ([f for f in phrase if f < size] for phrase in alone):
            if frames:
                over = levels.db(sum(voice[f] for f in frames) / max(sum(rest[f] for f in frames), 1e-12))
                out.append((frames[0] * FRAME, (frames[-1] + 1) * FRAME, over))
    return out


def _merge(spots: Iterable[Spot]) -> list[Spot]:
    """Overlapping spots as one, with its worst margin."""
    out: list[Spot] = []
    for start, end, margin in sorted(spots):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]), min(margin, out[-1][2]))
        else:
            out.append((start, end, margin))
    return out


def _inside(spots: list[Spot], start: float, end: float) -> list[Spot]:
    return [s for s in spots if s[0] < end and s[1] > start]


def check_voice_level(speeches: list[Speech], voice: list[float], rest: list[float],
                      others: list[Sound]) -> list[dict]:
    """The voice against the rest of the mix, by phrases (a failure) and by words (a warning)."""
    def told(status: str, start: float, end: float, margin: float, advice: str) -> dict:
        playing = ", ".join(s.name for s in others if s.start < end and s.end > start) or "the rest"
        return _check("voice_level", status, f"from {start:.1f} to {end:.1f} s the voice is {abs(margin):.1f} dB "
                                             f"{'over' if margin > -0.05 else 'under'} everything else"
                                             f"{advice.format(playing)}")

    phrases = phrase_margins(speeches, voice, rest)
    if not phrases:  # nobody hears a word: ``check_heard`` says it
        return []
    clear = {frame for speech in speeches for frame, level in speech.items() if level > -WORD_DB}
    words = voice_margins(clear, voice, rest, WORD)
    lost = _merge(s for s in phrases if s[2] < PHRASE.over)
    out = []
    for start, end, margin in lost:
        low = [s for s in _inside(words, start, end) if s[2] < PHRASE.over] or [(start, end, margin)]
        less = math.ceil(PHRASE.over - margin + 0.1)
        out.append(told("fail", max(start, min(s[0] for s in low)), min(end, max(s[1] for s in low)), margin,
                        f", and words are lost: it needs {PHRASE.over:g} dB over. Lower {{}} by {less} dB (data-volume x "
                        f"{10 ** (-less / 20):.2f}), or raise the voice"))
    weak = _merge(s for s in words if s[2] < WORD.over and not _inside(lost, s[0], s[1]))
    out += [told("warn", *spot, ": listen to that word against {}") for spot in weak]
    return out or [_check("voice_level", "pass", f"at least {min(s[2] for s in phrases):.1f} dB over everything else, on "
                                                 f"average of {PHRASE.window:g} s")]


def _heard(said: list[float], start: float, end: float) -> float:
    """Seconds of clear speech that a file has between two of its moments."""
    return sum(level > -WORD_DB for level in said[max(0, round(start / FRAME)):max(0, round(end / FRAME))]) * FRAME


def _last(sound: Sound, film: float) -> float:
    """Where a clip stops in its file: the film may end before the clip."""
    return min(sound.last, sound.first + (film - sound.start) * sound.rate)


def unheard(clips: list[Sound], length: float, film: float) -> list[tuple[float, float, Sound | None, Sound | None]]:
    """Parts of a file that no clip plays: from, to, the clip that stops there and the one that goes on."""
    out, at, stops = [], 0.0, None
    for clip in sorted(clips, key=lambda c: c.first):
        if clip.first > at + JOIN:
            out.append((at, clip.first, stops, clip))
        if _last(clip, film) > at:
            at, stops = _last(clip, film), clip
    return out + [(at, length, stops, None)] if length > at + JOIN else out


def _cuts(clips: list[Sound], said: list[float], film: float) -> list[dict]:
    """What the clips of one file leave half said, or unsaid."""
    def speaks(at: float, reach: float) -> bool:
        return min(_heard(said, at - reach, at), _heard(said, at, at + reach)) > EDGE / 2

    file, out = clips[0].file, []
    for start, end, before, after in unheard(clips, len(said) * FRAME, film):
        missing = _heard(said, start, end)
        if missing <= LOST_WORD:
            continue
        reach = EDGE if before and after else REACH  # between two clips a part is left out on purpose, but not half a word
        if before and (speaks(start, reach) or _heard(said, start, before.last) > LOST_WORD):  # or the film is over before it
            out.append(_check("voice_cut", "fail", f"{before.name} stops at {min(before.end, film):.2f} s"
                                                   f"{' with the film' if before.end > film else ''} in the middle of what it "
                                                   f"says: {end - start:.2f} s of {file} are left out"))
        elif after and speaks(end, reach):
            out.append(_check("voice_cut", "fail", f"{after.name} starts at {after.start:.2f} s in the middle of what it says: "
                                                   f"it skips {end - start:.2f} s of {file}"))
        else:
            place = ", ".join(f"{side} {clip.name}" for side, clip in (("after", before), ("before", after)) if clip)
            out.append(_check("voice_cut", "warn", f"{missing:.1f} s of speech of {file} are not heard, from {start:.2f} to "
                                                   f"{end:.2f} s of the file ({place}): fine if it is another take, or a part "
                                                   "left out on purpose"))
    for a, b in combinations(sorted(clips, key=lambda c: c.first), 2):
        if abs(b.first - a.last) < JOIN < b.start - a.end and speaks(a.last, EDGE):
            out.append(_check("voice_cut", "fail", f"{a.name} and {b.name} split a word: it stops at {a.end:.2f} s and goes on "
                                                   f"at {b.start:.2f} s"))
    return out


def check_voice_cut(voices: list[Sound], said: dict[str, list[float]], film: float) -> list[dict]:
    """Words of a voice file that the film does not play, and words split between two clips."""
    out = [_check("voice_cut", "fail", f"{v.name} starts at {v.start:.2f} s, when the film is over ({film:.2f} s)")
           for v in voices if v.start >= film]
    files: dict[str, list[Sound]] = {}
    for v in voices:
        if v.start < film:
            files.setdefault(v.file, []).append(v)
    out += [cut for file, clips in files.items() for cut in _cuts(clips, said[file], film)]
    return out or [_check("voice_cut", "pass", f"no words are left out by {len(voices)} voice clip(s): "
                                               f"{_some((v.name for v in voices), 8)}")]


def check_voice_overlap(voices: list[Sound], speeches: list[Speech]) -> list[dict]:
    out = []
    for (a, in_a), (b, in_b) in combinations(zip(voices, speeches), 2):
        both = [f for f in in_a.keys() & in_b.keys() if min(in_a[f], in_b[f]) > -WORD_DB]
        if len(both) * FRAME > MAX_OVERLAP:
            out.append(_check("voice_overlap", "fail", f"{a.name} and {b.name} speak at the same time from "
                                                       f"{min(both) * FRAME:.2f} to {(max(both) + 1) * FRAME:.2f} s"))
    return out or [_check("voice_overlap", "pass", "one voice at a time")]


def correct_loudness(checks: list[dict], gain: float, loudest: float, voice_fails: bool) -> list[dict]:
    """What to do about a mix off the target. ``gain``: dB to add; ``loudest``: the highest data-volume of the film."""
    factor = 10 ** (gain / 20)
    advice = f"multiply every data-volume by {factor:.2f}"
    if voice_fails:
        advice = "correct the voice first, it changes the mix"
    elif loudest * factor > hyperframes.MAX_VOLUME:
        advice = (f"it needs {gain:+.1f} dB, and a data-volume over {hyperframes.MAX_VOLUME} does not sound louder: raise the "
                  "recordings themselves")
    return [{**c, "detail": f"{c['detail']}: {advice}"} if c["id"] == "loudness_integrated" and c["status"] == "fail" else c
            for c in checks]


# ------------------------------------------------------------------------- I/O + CLI


def look_at_page(copy: Path) -> dict:
    """Open the clone in HyperFrames with scene_page.js inside, and read what it tells."""
    page = (copy / "index.html").read_bytes() + b"\n<script>\n" + PAGE_SCRIPT.read_bytes() + b"</script>\n"
    wc.write_bytes_atomic(copy / "wf-scene.html", page)
    return parse_page(hyperframes.query(
        copy, "check", "wf-scene.html", "--no-cache", "--samples", "1", "--no-contrast", "--no-craft", "--no-faces",
        "--max-issues", "9999"))


def check_voices(copy: Path, mix: Path, sounds: list[Sound], voices: list[Sound]) -> list[dict]:
    """The voices of a film against the rest of its mix, against their files and against each other."""
    full = levels.samples(mix, levels.WORDS)
    film = len(full) / levels.CHANNELS / levels.RATE
    said = {file: speech_levels(levels.energy(levels.samples(copy / file, levels.WORDS), FRAME))
            for file in sorted({v.file for v in voices})}
    for file in said:
        hyperframes.silence(copy, file)
    rest = levels.samples(hyperframes.export_mix(copy, copy.parent / "rest.m4a"), levels.WORDS)
    voices = voices + same_voice(sounds, voices, said)
    out = [_check("voice_level", "warn", f"{v.name} changes its speed on the way, and nothing says where each word falls: listen "
                                         "to it") for v in voices if v.ramp]
    steady = [v for v in voices if not v.ramp]
    if not steady:
        return out
    speeches = [speech_of(v, said[v.file], film) for v in steady]
    started = [(v, speech) for v, speech in zip(steady, speeches) if v.start < film]
    if started:
        voice = levels.energy(levels.subtract(full, rest), FRAME)
        out += check_heard(*map(list, zip(*started)), voice)
        out += check_voice_level(speeches, voice, levels.energy(rest, FRAME), [s for s in sounds if s not in voices])
    return [*out, *check_voice_cut(steady, said, film), *check_voice_overlap(steady, speeches)]


def check_voice(copy: Path, mix: Path, sounds: list[Sound], marked: list[str], named: list[str]) -> list[dict]:
    voices = find_voices(sounds, marked, named)
    mute = [] if named else [name for name in marked if name not in {s.name for s in sounds}]
    out = [_check("voice_level", "fail", f"{name} is marked as a voice and does not sound: look at its data-volume and its "
                                         "file") for name in mute]
    if not named and without_role(sounds):
        out.append(_check("voice", "warn", f"these sounds do not say what they are: {without_role(sounds)}. Put data-audio-group "
                                           f"on them ({VOICEOVER}, {' or '.join(OTHERS)}), so that no voice is left out"))
    if voices:
        out += check_voices(copy, mix, sounds, voices)
    failed = {c["id"] for c in out if c["status"] == "fail"}
    return [c for c in out if c["status"] != "pass" or c["id"] not in failed] or [
        _check("voice_level", "pass", "no voice in this film")]


def check_sound(copy: Path, page: list[dict] | None, named: list[str], config: dict) -> list[dict]:
    """``page``: what the page tells of each sound; None when it could not be read."""
    mix = hyperframes.export_mix(copy, copy.parent / "mix.m4a")
    marked = marked_voices(page or [])
    if mix is None:
        wanted = [name for name in named if name != "none"] or marked
        return [_check("voice_level", "fail", f"the film has no sound, and it has voices: {', '.join(wanted)}") if wanted else
                _check("sound", "warn", "the film has no sound: fine for an overlay, qa rejects a deliverable like this")]
    sounds: list[Sound] = []
    try:
        if page is None:
            raise wc.WorkflowError("the page could not be read, and it says which sounds are voices")
        sounds = hyperframes.sounds(copy, page)
        checks = check_voice(copy, mix, sounds, marked, named)
    except qa.CANNOT_RUN as exc:
        checks = [_check("voice", "skip", str(exc))]
    measured, target = qa.measure_loudness(mix), config["loudness"]
    voice_fails = any(c["status"] == "fail" for c in checks)
    return checks + correct_loudness(qa.check_loudness(measured, target),
                                     target["integrated_lufs"] - measured["integrated"] if measured else 0.0,
                                     max((s.volume for s in sounds), default=1.0), voice_fails)


def add_parser(subparsers: Any) -> argparse.ArgumentParser:
    p = subparsers.add_parser("scene", help="check a HyperFrames project before rendering it", description=__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("job")
    p.add_argument("--project-dir", type=Path, required=True, help="folder of the project (the one of index.html)")
    p.add_argument("--voice", action="append", default=[], metavar="ID",
                   help="id of a sound that is a voice, or a pattern such as 'vo-*' (repeat it for more); none: there is none")
    p.set_defaults(func=run)
    return p


def _report(job_path: Path, project: Path) -> Path:
    """One report for each project of the job, also when two have the same name in different folders."""
    place = project.relative_to(job_path) if project.is_relative_to(job_path) else Path(project.name)
    return job_path / "work" / "qa" / f"{'-'.join(place.parts) or project.name}.scene.json"


def check_film(copy: Path, named: list[str], config: dict) -> list[dict]:
    """Every check of a project. ``copy``: a clone of it. What cannot be checked is a skip, and the rest goes on."""
    page = None
    wc.log("looking at the page")
    try:
        told = look_at_page(copy)
        page = told["sounds"]
        checks = check_covered(told) + check_repeated(told["repeated"], hyperframes.sources(copy))
    except qa.CANNOT_RUN as exc:
        checks = [_check("covered_text", "skip", str(exc)), _check("repeated_id", "skip", str(exc))]
    wc.log("listening to the mix")
    try:
        return checks + check_sound(copy, page, named, config)
    except qa.CANNOT_RUN as exc:
        return [*checks, _check("sound", "skip", str(exc))]


def run(args: argparse.Namespace) -> int:
    job_path, project = wc.resolve_job(args.job), hyperframes.project_dir(args.project_dir)
    with agents.operation(job_path, "scene") as job:
        config, _, warnings = wc.job_config(job)
        for w in warnings:
            wc.warn(w)
        try:
            with hyperframes.clone(project, job_path / "work") as copy:
                checks = check_film(copy, args.voice, config)
        except qa.CANNOT_RUN as exc:
            checks = [_check("film", "skip", str(exc))]
        status, exit_code = qa.print_checks(checks)
        report = _report(job_path.resolve(), project)
        wc.write_json_atomic(report, {"project": wc.rel(project), "checked_at": wc.now_iso(), "status": status,
                                      "checks": checks})
        agents.update_job(job_path, lambda current: wc.add_history(
            current, "scene", project=wc.rel(project), status=status))
    print(f"\nSCENE {status.upper()} → {wc.rel(report)}")
    return exit_code


if __name__ == "__main__":
    sys.exit(wc.standalone_main(add_parser, "scene"))
