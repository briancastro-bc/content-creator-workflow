#!/usr/bin/env python3
"""Turn a short-form video into evidence an agent can read: cuts, frames, contact
sheets, word-level transcript and sound-design measurements.

Usage:
  python scripts/analyze_video.py <url|path> [--out video-analysis] [options]

Output folder (<out>/<slug>/):
  source.json        platform metadata (URLs) or file info
  analysis.json      every measurement, machine-readable
  timeline.md        human/agent-readable timeline: shots + words + silences + transients
  hook_sheet.jpg     first seconds at 4 fps (row-major), the hook in detail
  sheets/            contact sheets at 1 fps (cell k of sheet n = second (n-1)*24 + k)
  shots/             one frame per shot (shot_001.jpg = middle of shot 1)
  shots_sheet_*.jpg  every shot's frame tiled, to see the edit at a glance
  audio.wav          16 kHz mono track (input for transcription)
  transcript.json/.srt/.txt   word-level transcript (if a whisper backend exists)

Only ffmpeg is required. Transcription needs faster-whisper (or openai-whisper);
tempo/beats/onsets need librosa. Missing parts are skipped and listed under
"skipped" in analysis.json.
"""

from __future__ import annotations

import argparse
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import MissingDependency, eprint, find_ffmpeg, fmt_ts, probe, run, write_json  # noqa: E402
from fetch_video import fetch  # noqa: E402

SHEET_COLS, SHEET_ROWS = 6, 4
HOOK_FPS, HOOK_COLS = 4, 4


# ---------------------------------------------------------------- visual

def detect_cuts(ffmpeg: str, video: Path, threshold: float, duration: float) -> list[float]:
    vf = f"scale=320:-2,select='gt(scene\\,{threshold})',showinfo"
    proc = run([ffmpeg, "-hide_banner", "-nostats", "-i", str(video), "-an", "-vf", vf, "-f", "null", "-"])
    times = sorted(float(t) for t in re.findall(r"Parsed_showinfo.*?pts_time:\s*([\d.]+)", proc.stderr))
    cuts: list[float] = []
    for t in times:
        # Ignore cuts at the very edges and merge detections closer than 0.12 s (one cut, two frames).
        if t < 0.05 or t > duration - 0.05:
            continue
        if cuts and t - cuts[-1] < 0.12:
            continue
        cuts.append(round(t, 3))
    return cuts


def extract_frame(ffmpeg: str, video: Path, t: float, out: Path, width: int = 540) -> None:
    run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.3f}", "-i", str(video),
         "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "3", str(out)])


def contact_sheets(ffmpeg: str, video: Path, work: Path, fps: float) -> list[str]:
    sheets = work / "sheets"
    sheets.mkdir(exist_ok=True)
    for old in sheets.glob("sheet_*.jpg"):
        old.unlink()
    vf = f"fps={fps},scale=270:-2,tile={SHEET_COLS}x{SHEET_ROWS}:padding=4:margin=4:color=white"
    run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-an", "-vf", vf,
         "-q:v", "3", str(sheets / "sheet_%02d.jpg")])
    return sorted(str(p.relative_to(work)) for p in sheets.glob("sheet_*.jpg"))


def hook_sheet(ffmpeg: str, video: Path, work: Path, seconds: float) -> str:
    rows = max(1, int(round(seconds * HOOK_FPS / HOOK_COLS)))
    vf = f"fps={HOOK_FPS},scale=270:-2,tile={HOOK_COLS}x{rows}:padding=4:margin=4:color=white"
    out = work / "hook_sheet.jpg"
    run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-t", f"{seconds}", "-i", str(video), "-an",
         "-vf", vf, "-frames:v", "1", "-q:v", "3", str(out)])
    return out.name


def shot_frames(ffmpeg: str, video: Path, work: Path, shots: list[dict]) -> list[str]:
    folder = work / "shots"
    folder.mkdir(exist_ok=True)
    for old in folder.glob("*.jpg"):
        old.unlink()
    for shot in shots:
        out = folder / f"shot_{shot['index']:03d}.jpg"
        extract_frame(ffmpeg, video, (shot["start"] + shot["end"]) / 2, out)
        shot["frame"] = str(out.relative_to(work))
    for old in work.glob("shots_sheet_*.jpg"):
        old.unlink()
    rows = min(SHEET_ROWS, -(-len(shots) // SHEET_COLS))
    cols = min(SHEET_COLS, len(shots))
    run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-start_number", "1", "-i",
         str(folder / "shot_%03d.jpg"), "-vf",
         f"scale=270:-2,tile={cols}x{rows}:padding=4:margin=4:color=white",
         "-q:v", "3", str(work / "shots_sheet_%02d.jpg")])
    return sorted(p.name for p in work.glob("shots_sheet_*.jpg"))


# ---------------------------------------------------------------- audio

def extract_audio(ffmpeg: str, video: Path, work: Path) -> Path:
    out = work / "audio.wav"
    run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vn", "-ac", "1",
         "-ar", "16000", str(out)])
    return out


def loudness(ffmpeg: str, video: Path) -> dict:
    """EBU R128: integrated loudness, range, true peak and a 0.5 s momentary curve."""
    proc = run([ffmpeg, "-hide_banner", "-nostats", "-i", str(video), "-vn",
                "-af", "ebur128=peak=true", "-f", "null", "-"])
    err = proc.stderr
    result: dict = {}
    summary = err[err.rfind("Summary:"):] if "Summary:" in err else ""
    for key, pat in (("integrated_lufs", r"I:\s*(-?[\d.]+) LUFS"), ("loudness_range_lu", r"LRA:\s*(-?[\d.]+) LU"),
                     ("true_peak_dbfs", r"Peak:\s*(-?[\d.]+) dBFS")):
        m = re.search(pat, summary)
        if m:
            result[key] = float(m.group(1))
    curve, bucket = [], -1
    for t, mom in re.findall(r"t:\s*([\d.]+)\s+TARGET.*?M:\s*(-?[\d.]+|-inf)", err):
        b = int(float(t) * 2)
        if b != bucket and mom != "-inf":
            bucket = b
            curve.append([round(b / 2, 1), float(mom)])
    result["momentary_lufs_curve"] = curve
    return result


def silences(ffmpeg: str, video: Path, noise_db: int = -35, min_dur: float = 0.25) -> list[dict]:
    proc = run([ffmpeg, "-hide_banner", "-nostats", "-i", str(video), "-vn",
                "-af", f"silencedetect=noise={noise_db}dB:d={min_dur}", "-f", "null", "-"])
    starts = [float(x) for x in re.findall(r"silence_start:\s*(-?[\d.]+)", proc.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", proc.stderr)]
    out = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else None
        out.append({"start": round(max(0.0, s), 3), "end": round(e, 3) if e else None,
                    "duration": round(e - max(0.0, s), 3) if e else None})
    return out


def music_analysis(audio: Path, cuts: list[float]) -> dict:
    import librosa  # type: ignore
    import numpy as np  # type: ignore

    y, sr = librosa.load(str(audio), sr=None, mono=True)
    tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
    tempo = float(np.atleast_1d(tempo)[0])
    beats = librosa.frames_to_time(beat_frames, sr=sr).tolist()
    env = librosa.onset.onset_strength(y=y, sr=sr)
    onset_frames = librosa.onset.onset_detect(onset_envelope=env, sr=sr)
    onset_times = librosa.frames_to_time(onset_frames, sr=sr)
    strengths = env[onset_frames] if len(onset_frames) else np.array([])
    strong = []
    if len(strengths):
        cutoff = float(strengths.mean() + 1.5 * strengths.std())
        strong = [{"t": round(float(t), 3), "strength": round(float(s), 2)}
                  for t, s in zip(onset_times, strengths) if s >= cutoff]
    tol = 0.1
    on_beat = sum(1 for c in cuts if beats and min(abs(c - b) for b in beats) <= tol)
    chance = min(1.0, 2 * tol * tempo / 60) if tempo else None
    return {
        "tempo_bpm_estimate": round(tempo, 1),
        "beat_times": [round(b, 3) for b in beats],
        "strong_transients": strong,
        "cuts_on_beat": on_beat,
        "cuts_on_beat_ratio": round(on_beat / len(cuts), 2) if cuts else None,
        "cuts_on_beat_chance_ratio": round(chance, 2) if chance else None,
        "note": "Beat tracking runs on the full mix; with voice over quiet music it is an estimate. "
                "A cuts_on_beat_ratio clearly above the chance ratio suggests beat-synced editing.",
    }


# ---------------------------------------------------------------- speech

def _load_wav_16k(audio: Path):
    """Read our own 16 kHz mono PCM wav into float32, avoiding PyAV version issues."""
    import wave

    import numpy as np  # type: ignore

    with wave.open(str(audio), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe(audio: Path, model_name: str, language: str | None) -> dict:
    try:
        from faster_whisper import WhisperModel  # type: ignore

        model = WhisperModel(model_name, device="auto", compute_type="int8")
        segs, info = model.transcribe(_load_wav_16k(audio), language=language, word_timestamps=True,
                                      vad_filter=True)
        segments = []
        for s in segs:
            segments.append({"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip(),
                             "words": [{"start": round(w.start, 3), "end": round(w.end, 3), "word": w.word.strip()}
                                       for w in (s.words or [])]})
        return {"backend": f"faster-whisper/{model_name}", "language": info.language, "segments": segments}
    except ImportError:
        import whisper  # type: ignore

        model = whisper.load_model(model_name)
        res = model.transcribe(_load_wav_16k(audio), language=language, word_timestamps=True)
        segments = [{"start": round(s["start"], 3), "end": round(s["end"], 3), "text": s["text"].strip(),
                     "words": [{"start": round(w["start"], 3), "end": round(w["end"], 3), "word": w["word"].strip()}
                               for w in s.get("words", [])]} for s in res["segments"]]
        return {"backend": f"openai-whisper/{model_name}", "language": res.get("language"), "segments": segments}


def write_transcript_files(work: Path, tr: dict) -> None:
    def srt_ts(t: float) -> str:
        h, rem = divmod(t, 3600)
        m, s = divmod(rem, 60)
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s % 1) * 1000)):03d}"

    lines = []
    for i, s in enumerate(tr["segments"], 1):
        lines += [str(i), f"{srt_ts(s['start'])} --> {srt_ts(s['end'])}", s["text"], ""]
    (work / "transcript.srt").write_text("\n".join(lines), encoding="utf-8")
    (work / "transcript.txt").write_text("\n".join(s["text"] for s in tr["segments"]), encoding="utf-8")
    write_json(work / "transcript.json", tr)


# ---------------------------------------------------------------- report

def build_metrics(info: dict, shots: list[dict], cuts: list[float], words: list[dict],
                  sil: list[dict], hook_s: float) -> dict:
    dur = info["duration"] or 0
    lens = [s["duration"] for s in shots]
    m: dict = {
        "duration_s": dur,
        "resolution": f"{info.get('width')}x{info.get('height')}",
        "orientation": ("vertical" if (info.get("height") or 0) > (info.get("width") or 0) else "horizontal/square"),
        "fps": info.get("fps"),
        "shot_count": len(shots),
        "avg_shot_s": round(statistics.mean(lens), 2) if lens else None,
        "median_shot_s": round(statistics.median(lens), 2) if lens else None,
        "longest_shot_s": round(max(lens), 2) if lens else None,
        "cuts_per_minute": round(len(cuts) / dur * 60, 1) if dur else None,
        "first_cut_at_s": cuts[0] if cuts else None,
        f"cuts_in_first_{hook_s:g}s": sum(1 for c in cuts if c <= hook_s),
    }
    if words:
        speech = sum(w["end"] - w["start"] for w in words)
        m.update(word_count=len(words), time_to_first_word_s=words[0]["start"],
                 words_per_second_overall=round(len(words) / dur, 2) if dur else None,
                 words_per_second_while_speaking=round(len(words) / speech, 2) if speech else None,
                 words_in_hook=sum(1 for w in words if w["start"] <= hook_s))
    closed = [s for s in sil if s["duration"]]
    m["silence_count"] = len(closed)
    m["silence_total_s"] = round(sum(s["duration"] for s in closed), 2)
    return m


def write_timeline(work: Path, source: dict, metrics: dict, shots: list[dict], words: list[dict],
                   sil: list[dict], music: dict | None, loud: dict | None, sheets: list[str],
                   sheet_fps: float, hook_s: float, skipped: list[str]) -> None:
    L = ["# Video timeline", ""]
    title = source.get("title") or source.get("video_path")
    L.append(f"**Source**: {title}")
    for k in ("uploader", "upload_date", "view_count", "like_count", "comment_count", "track", "artist",
              "like_to_view_ratio", "hashtags", "webpage_url"):
        if source.get(k) not in (None, [], ""):
            L.append(f"- {k}: {source[k]}")
    if source.get("description"):
        L += ["", "**Caption**:", "", "> " + source["description"].replace("\n", "\n> ")]
    L += ["", "## Metrics", "", "| metric | value |", "| --- | --- |"]
    L += [f"| {k} | {v} |" for k, v in metrics.items()]
    if loud:
        for k in ("integrated_lufs", "loudness_range_lu", "true_peak_dbfs"):
            if k in loud:
                L.append(f"| {k} | {loud[k]} |")
    if music:
        for k in ("tempo_bpm_estimate", "cuts_on_beat_ratio", "cuts_on_beat_chance_ratio"):
            L.append(f"| {k} | {music.get(k)} |")
    if skipped:
        L += ["", "**Skipped** (missing dependency or no audio): " + "; ".join(skipped)]

    per_sheet = SHEET_COLS * SHEET_ROWS
    step = 1 / sheet_fps
    L += ["", "## How to read the images", "",
          f"- `hook_sheet.jpg`: first {hook_s:g} s at {HOOK_FPS} fps, {HOOK_COLS} per row, row-major "
          f"(cell k → {1 / HOOK_FPS:g}·k s).",
          f"- `sheets/sheet_NN.jpg`: {SHEET_COLS}×{SHEET_ROWS} cells, one every {step:g} s, row-major; "
          f"cell k (from 0) of sheet n → t ≈ ((n-1)·{per_sheet} + k)·{step:g} s. Sheets: {', '.join(sheets)}.",
          "- `shots_sheet_NN.jpg`: one cell per shot in order (shot 1 first). `shots/shot_NNN.jpg`: middle frame of each shot.",
          "", "## Shots", ""]

    strong = (music or {}).get("strong_transients", [])
    beats = (music or {}).get("beat_times", [])
    for s in shots:
        a, b = s["start"], s["end"]
        L.append(f"### Shot {s['index']} · {fmt_ts(a)}–{fmt_ts(b)} ({s['duration']:.2f} s) · `{s.get('frame', '')}`")
        ws = [w for w in words if a <= w["start"] < b]
        if ws:
            L.append("- words: " + " ".join(f"{w['word']}`{w['start']:.2f}`" for w in ws))
        ss = [x for x in sil if x["end"] and x["start"] < b and x["end"] > a]
        if ss:
            L.append("- silences: " + ", ".join(f"{x['start']:.2f}–{x['end']:.2f}" for x in ss))
        tt = [x for x in strong if a <= x["t"] < b]
        if tt:
            L.append("- strong transients (possible SFX/hits): " + ", ".join(f"{x['t']:.2f}" for x in tt))
        if beats:
            L.append(f"- beats in shot: {sum(1 for x in beats if a <= x < b)}")
        L.append("")
    (work / "timeline.md").write_text("\n".join(L), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="URL or local video path")
    ap.add_argument("--out", default="video-analysis", help="root folder for analyses (default: video-analysis)")
    ap.add_argument("--scene-threshold", type=float, default=0.3,
                    help="cut sensitivity 0-1; lower finds more cuts (0.2 for soft cuts, 0.4 for busy footage)")
    ap.add_argument("--hook-seconds", type=float, default=3.0)
    ap.add_argument("--sheet-fps", type=float, default=None, help="contact sheet rate (default: 1, 0.5 if >2 min)")
    ap.add_argument("--whisper-model", default="small", help="tiny|base|small|medium|large-v3 (default small)")
    ap.add_argument("--language", default=None, help="force transcript language, e.g. es, en")
    ap.add_argument("--no-transcript", action="store_true")
    ap.add_argument("--no-music", action="store_true", help="skip librosa tempo/onset analysis")
    args = ap.parse_args()

    try:
        ffmpeg = find_ffmpeg()
    except MissingDependency as exc:
        eprint(exc)
        return 2

    work = fetch(args.source, Path(args.out))
    import json

    source = json.loads((work / "source.json").read_text(encoding="utf-8"))
    video = Path(source["video_path"])
    info = probe(video)
    if not info.get("duration"):
        eprint("Could not read the video duration; is it a valid video file?")
        return 3
    dur = info["duration"]
    hook_s = min(args.hook_seconds, dur)
    sheet_fps = args.sheet_fps or (1.0 if dur <= 120 else 0.5)
    skipped: list[str] = []

    eprint("· detecting cuts")
    cuts = detect_cuts(ffmpeg, video, args.scene_threshold, dur)
    bounds = [0.0] + cuts + [dur]
    shots = [{"index": i + 1, "start": round(bounds[i], 3), "end": round(bounds[i + 1], 3),
              "duration": round(bounds[i + 1] - bounds[i], 3)} for i in range(len(bounds) - 1)]

    eprint("· extracting frames and contact sheets")
    sheets = contact_sheets(ffmpeg, video, work, sheet_fps)
    hook_img = hook_sheet(ffmpeg, video, work, hook_s)
    shot_sheets = shot_frames(ffmpeg, video, work, shots)

    loud = sil = None
    words: list[dict] = []
    music = None
    transcript = None
    if info.get("has_audio"):
        eprint("· measuring loudness and silences")
        loud = loudness(ffmpeg, video)
        sil = silences(ffmpeg, video)
        audio = extract_audio(ffmpeg, video, work)
        if args.no_transcript:
            skipped.append("transcript (--no-transcript)")
        else:
            eprint(f"· transcribing ({args.whisper_model}); first run downloads the model")
            try:
                transcript = transcribe(audio, args.whisper_model, args.language)
                write_transcript_files(work, transcript)
                words = [w for s in transcript["segments"] for w in s["words"]]
            except ImportError:
                skipped.append("transcript (install faster-whisper)")
            except Exception as exc:  # noqa: BLE001
                skipped.append(f"transcript (error: {exc})")
        if args.no_music:
            skipped.append("music analysis (--no-music)")
        else:
            eprint("· analysing tempo, beats and transients")
            try:
                music = music_analysis(audio, cuts)
            except ImportError:
                skipped.append("tempo/beats/transients (install librosa)")
            except Exception as exc:  # noqa: BLE001
                skipped.append(f"tempo/beats/transients (error: {exc})")
    else:
        skipped.append("all audio analysis (video has no audio track)")

    metrics = build_metrics(info, shots, cuts, words, sil or [], hook_s)
    write_json(work / "analysis.json", {
        "source": source, "probe": info, "metrics": metrics, "cuts": cuts, "shots": shots,
        "loudness": loud, "silences": sil, "music": music,
        "transcript_backend": transcript and transcript["backend"],
        "transcript_language": transcript and transcript["language"],
        "images": {"hook_sheet": hook_img, "contact_sheets": sheets, "shots_sheets": shot_sheets,
                   "sheet_fps": sheet_fps},
        "params": {"scene_threshold": args.scene_threshold, "hook_seconds": hook_s},
        "skipped": skipped,
    })
    write_timeline(work, source, metrics, shots, words, sil or [], music, loud, sheets, sheet_fps, hook_s, skipped)
    eprint(f"Done: {len(shots)} shots, {len(words)} words. Read {work / 'timeline.md'} first.")
    if skipped:
        eprint("Skipped: " + "; ".join(skipped))
    print(work)
    return 0


if __name__ == "__main__":
    sys.exit(main())
