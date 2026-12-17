#!/usr/bin/env python3
"""Word-level transcript of one or more clips (source timeline).

Usage:
  python scripts/transcribe.py raw/take1.mp4 [raw/take2.mp4 ...] [--out work] [--language es]
                               [--model small] [--prompt "Names: Tokio, NASA"]

Writes <out>/<clip-stem>.words.json  {"source", "duration", "language", "words": [{start, end, word}]}
and prints a readable transcript with word indices and times, to spot retakes, fillers and errors.
Use --prompt with names, brands and jargon: it greatly reduces misspellings.
"""

from __future__ import annotations

import argparse
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import eprint, find_ffmpeg, probe, run, write_json  # noqa: E402


def load_audio(ffmpeg: str, video: Path, tmp: Path):
    import numpy as np  # type: ignore

    run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vn", "-ac", "1",
         "-ar", "16000", "-c:a", "pcm_s16le", str(tmp)])
    with wave.open(str(tmp), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe(audio, model_name: str, language: str | None, prompt: str | None) -> tuple[list[dict], str]:
    try:
        from faster_whisper import WhisperModel  # type: ignore

        model = WhisperModel(model_name, device="auto", compute_type="int8")
        segs, info = model.transcribe(audio, language=language, word_timestamps=True, vad_filter=True,
                                      initial_prompt=prompt)
        words = [{"start": round(w.start, 3), "end": round(w.end, 3), "word": w.word.strip()}
                 for s in segs for w in (s.words or [])]
        return words, info.language
    except ImportError:
        import whisper  # type: ignore

        res = whisper.load_model(model_name).transcribe(audio, language=language, word_timestamps=True,
                                                        initial_prompt=prompt)
        words = [{"start": round(w["start"], 3), "end": round(w["end"], 3), "word": w["word"].strip()}
                 for s in res["segments"] for w in s.get("words", [])]
        return words, res.get("language")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clips", nargs="+")
    ap.add_argument("--out", default="work")
    ap.add_argument("--language", default=None, help="e.g. es, en (auto-detect if omitted)")
    ap.add_argument("--model", default="small", help="tiny|base|small|medium|large-v3")
    ap.add_argument("--prompt", default=None, help="names, brands and jargon the speaker says")
    args = ap.parse_args()

    ffmpeg = find_ffmpeg()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for clip in map(Path, args.clips):
        info = probe(clip)
        if not info.get("has_audio"):
            eprint(f"{clip}: no audio track, skipped")
            continue
        eprint(f"· transcribing {clip.name} ({args.model}); first run downloads the model")
        tmp = out / f".{clip.stem}.16k.wav"
        try:
            words, lang = transcribe(load_audio(ffmpeg, clip, tmp), args.model, args.language, args.prompt)
        except ImportError:
            eprint("No whisper backend. Install faster-whisper (see scripts/check_deps.py).")
            return 2
        finally:
            tmp.unlink(missing_ok=True)
        target = out / f"{clip.stem}.words.json"
        write_json(target, {"source": str(clip.resolve()), "duration": info.get("duration"),
                            "language": lang, "words": words})
        print(f"\n## {clip.name} → {target}  ({len(words)} words, language {lang})\n")
        line = []
        for i, w in enumerate(words):
            line.append(f"[{i}|{w['start']:.2f}]{w['word']}")
            gap = words[i + 1]["start"] - w["end"] if i + 1 < len(words) else 0
            if len(line) >= 10 or gap > 0.6:
                print(" ".join(line) + (f"   ⏸ {gap:.2f}s" if gap > 0.6 else ""))
                line = []
        if line:
            print(" ".join(line))
    return 0


if __name__ == "__main__":
    sys.exit(main())
