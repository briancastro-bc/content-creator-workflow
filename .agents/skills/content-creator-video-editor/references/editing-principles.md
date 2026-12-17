# Editing principles: the professional baseline

What separates a professional short-form edit from an amateur one, for any niche. The preset in use refines these values; where they differ, the preset wins.

## Contents

1. Canvas, safe zones and export
2. The first 2 seconds
3. Pacing and cuts
4. Zoom grammar
5. Captions and keywords
6. Transitions and effects
7. B-roll, icons and graphics
8. Color and image
9. Sound
10. Structure and ending
11. QA checklist

---

## 1. Canvas, safe zones and export

- **1080 × 1920 (9:16), 30 fps.** Shoot at 60 fps if there will be slow motion or speed ramps. Horizontal footage: crop it (`fit: cover`) when the subject is centered, or use a blurred background (`fit: blur`) when the whole frame matters.
- **Safe zone**: the platform UI covers about 220 px at the top, 400 px at the bottom and 140 px on the right. Faces, captions and key text live inside the central area. Captions usually sit at 55–70 % of the height (chest level), never in the bottom 400 px.
- **Export**: H.264, 1080×1920, 30 fps, CRF 18 or 15–20 Mbps, AAC 320 kbps 48 kHz, loudness ≈ −14 LUFS with true peak ≤ −1 dBTP. The scripts do this by default.

## 2. The first 2 seconds

Most viewers decide in the first second. The edit has to help the hook:

- **No dead start**: the first frame already moves or speaks. Cut the breath, the "hola", the reach for the camera. `time to first word` under 0.3 s.
- **Three channels at once**: a strong first image (close-up, movement, result shown first), a hook text on screen (readable in < 1.5 s, upper third or caption position), and the spoken hook.
- **A change inside the first second**: a punch-in, a cut, a pop of text or an SFX. Many hooks use a zoom pulse on the hook's keyword.
- If the hook has a payoff later ("wait for the end"), flash a glimpse of the payoff in the first 1–2 s.

## 3. Pacing and cuts

- **Jump cuts**: remove silences, breaths, fillers and retakes (`auto_cut.py`). Keep 60–120 ms of air before and after each phrase so the speech does not sound chopped. Keep deliberate pauses: a 0.2–0.5 s silence before an impact word makes it land.
- **Change something every 1–3 s** (fast niches 1–2 s, storytelling 2–4 s): a cut, a zoom level, B-roll, a graphic, a text treatment. Long stretches without change are where viewers leave.
- **Hide jump cuts** by changing the zoom level on every cut: two consecutive segments of the same take must never share the same scale (e.g. 1.0 → 1.15 → 1.0 → 1.25).
- **Cut on the word**: the cut lands at the end of the impact word or the start of the next sentence, never in the middle of a word. In fast music-driven edits, cut on the beat.
- **Accelerate towards the payoff**: shorter segments and more events as the video builds; one breath (a held shot, a pause) right before the reveal.

## 4. Zoom grammar

| Move | How (edit.json) | Use |
| --- | --- | --- |
| Punch-in on a cut | Next segment `zoom: 1.15–1.3` | Keyword, number, strong line; hides the jump cut |
| Punch-out | Next segment back to `1.0` | New block, reset after an impact |
| Slow push-in | Segment `zoom: 1.0, zoom_to: 1.1` | Tension, a serious or intimate line, building to the twist |
| Slow pull-out / reveal | `zoom: 1.12, zoom_to: 1.0` | Revealing an object or the full frame |
| Zoom pulse without cut | Effect `zoom` (`scale` 1.1–1.2) for the keyword's duration | Emphasis on one word inside a long take |
| Focus | `focus_y` 0.35–0.45 keeps the eyes in the upper third when zooming | Always for talking heads |

Max ~1.3 on phone footage: beyond that the image softens. Every zoom on a cut gets a short SFX (thump, click, soft whoosh).

## 5. Captions and keywords

Most viewers watch muted at first; captions keep them while they decide to turn the sound on.

- **Sync**: word-level timing from the transcript. A caption that lags the voice by more than ~0.1 s feels wrong.
- **Mode**: one word at a time (`word`, high energy) or 2–4 words with the spoken word highlighted (`chunk`, calmer or dense speech). Each preset sets the mode.
- **Legibility without a box**: heavy weight, white, soft dark shadow or outline; add a box or glass backing only over very busy backgrounds.
- **Keywords**: the word to remember (the number, the surprising noun, the punchline, the brand). 1–2 per sentence, max one on screen at a time. They differ in **size** (preset scale), **color** (accent) and often **font**, and they carry a treatment (pop, slam, rise, typewriter) and an SFX. Size and font carry the emphasis too, so it survives for color-blind viewers.
- **Hold**: a keyword stays at least 0.6 s even if the voice moves on.
- **Correct every name, number and brand**; write numbers the way they are read fastest ("3.000", "1,3 M").
- **Never over the face**; move them (`captions.y`) if the framing changes.

## 6. Transitions and effects

- The default transition is the **hard cut**. Effects are punctuation: use them on impact words, block changes and the hook, not on every cut.
- A small vocabulary per video (2–3 effects) looks designed; ten different effects look like a template pack.
- Common punctuation: 2-frame **flash** (white or inverted) on a reveal, 4–8 frame **shake** on an impact, **zoom pulse** on a keyword, **rgb split / glitch** for tech or "error", **black & white** for flashbacks or "the past", **blur** behind a panel.
- Whip pans, match cuts and object-wipe transitions are best shot in camera; plan them in the shooting notes.
- Every effect has an SFX.

## 7. B-roll, icons and graphics

- **Show what is said**: when the voice names a place, object, app, number or action, show it — B-roll full frame (`full: true`), an icon with a pop next to the speaker, or a motion graphic.
- **B-roll** 0.8–2.5 s per insert, cut on the words, voice continues over it. Use the user's footage or licensed stock; credit archive material.
- **Icons**: 180–320 px, next to the speaker (never over the face), pop in on the exact word, max 1–2 at a time, each with its SFX. Official logos for brands.
- **Motion graphics** (counters, maps, lists, comparisons, timelines): one strong piece per scene, synced to the voice; full-frame pieces can drop in on a panel and lift to reveal the speaker again.

## 8. Color and image

- Match all shots of the same scene (white balance, exposure) before any look.
- A consistent look per video: the preset's palette for graphics and a grade that fits the tone (warm and saturated for lifestyle, clean and bright for tutorials, contrasted for drama).
- Skin tones stay natural under any look.
- Phone footage: avoid heavy sharpening and noise; the platform compression amplifies both.

## 9. Sound

Viewers forgive a mediocre image, not bad audio.

- **Voice first**: clean (noise reduction, high-pass ~80 Hz), present (compression, light presence boost) and always intelligible on a phone speaker.
- **Music**: without lyrics under speech, ~18–22 dB below the voice while speaking (the render ducks it automatically), rising in the gaps; a drop or a full stop for the punchline.
- **SFX**: on every visual event, 3–10 dB under the voice, placed 1–2 frames before the visual so they feel in sync. Vary similar sounds (2–3 different pops) so they don't tire.
- **Silence** is a tool: 0.2–0.5 s of near-silence before an impact.
- **Loudness**: final ≈ −14 LUFS, true peak ≤ −1 dBTP.

## 10. Structure and ending

- Typical short structure: **hook (0–2 s) → setup → body → twist/payoff → close**. The preset gives timings.
- **Endings**: a loop back to the hook (rewatch), a punchline, or a short CTA (1–2 s, "follow for part 2") — never a long outro. Cut the last frame right after the last word; dead air at the end kills the loop.
- **Comment trigger** when it fits: a question, an incomplete list, a debatable claim.

## 11. QA checklist

Before delivering, check the final render (QA sheet + a full watch on a phone if possible):

- [ ] Speech starts in the first 0.3 s; the hook has text + image + voice.
- [ ] No silence or breath left that was not planned; no word cut in half.
- [ ] Consecutive cuts of the same take change zoom level.
- [ ] Captions in sync, spelled right (names, numbers), inside the safe zone, not over the face.
- [ ] Keywords visibly bigger, max 1–2 per sentence, held ≥ 0.6 s.
- [ ] Every zoom cut, keyword, icon, transition and graphic has its SFX; none covers a word.
- [ ] Music under the voice, no lyrics under speech, licensed source.
- [ ] Loudness ≈ −14 LUFS, true peak ≤ −1 dBTP; no clipping.
- [ ] No dead frames at the end; the ending loops or closes cleanly.
- [ ] 1080×1920, 30 fps, plays correctly.
