# Editing principles: the professional baseline

What separates a professional short-form edit from an amateur one, for any niche. The project's references and the preset in use refine these values. Each craft has its own file; this one holds the decisions that come before them.

| For | Read |
| --- | --- |
| Zooms, transitions, effects, compositing | `camera-and-effects.md` |
| Correction, look, light | `color-and-light.md` |
| Text, keywords, icons, graphics | `captions-and-graphics.md` |
| Voice, music, SFX | `sound-design.md` |

## 1. Canvas, safe zones and export

- **1080 × 1920 (9:16), 30 fps.** Horizontal footage: crop it (`fit: cover`, with `focus_x` on the subject) when the subject is enough, or use a blurred background (`fit: blur`) when the whole frame matters.
- **Safe zone**: the platform UI covers about 220 px at the top, 400 px at the bottom and 140 px on the right. Faces, captions and key text live inside the central area.
- **Export**: H.264, CRF 18 (or 15–20 Mbps), BT.709, AAC 320 kbps 48 kHz, ≈ −14 LUFS, true peak ≤ −1 dBTP. The scripts do this by default.

## 2. The first 2 seconds

Most viewers decide in the first second. The edit has to help the hook:

- **No dead start**: the first frame already moves or speaks. Cut the breath, the greeting, the reach for the camera. Speech within 0.3 s.
- **Three channels at once**: a strong image (close-up, movement, the result first), a text readable in under 1.5 s, and the spoken hook.
- **A change inside the first second**: a punch-in, a cut, a text or a sound.
- **The best light and framing of the video go here.** If the first frame is dull, start with another one.
- If the payoff comes later, show a glimpse of it.

## 3. Attention and pacing

- **One protagonist at a time.** At every moment decide what the viewer looks at (face, word, object, graphic) and make the rest step back.
- **Jump cuts**: remove silences, breaths, fillers and retakes. Keep 60–120 ms of air around phrases, and keep the pauses that mean something.
- **Change something every 1–3 s** (fast formats 1–2 s, storytelling 2–4 s): cut, zoom level, B-roll, graphic, light. The change should add information or emotion.
- **Rhythm needs contrast.** Accelerate towards the payoff, with one breath just before it. A constant speed, even a fast one, becomes monotonous.
- **Cut on the word or the gesture**: at the end of the impact word, the start of the next sentence, or in the middle of a movement; never in the middle of a word.
- **Two neighboring pieces of the same take never share a zoom level** (at least 0.1 apart), unless B-roll covers the cut. In calm formats, prefer covering it or a gentle step of 0.1 over a visible punch.

## 4. Show what is said

- When the voice names a place, object, app, number or action, show it: full-frame B-roll, an icon next to the speaker, or a motion graphic.
- B-roll of 0.8–2.5 s, entering on its word, with the voice underneath. Literal B-roll proves; B-roll of details and reactions gives emotion. Both are better than generic stock.
- User's footage or licensed stock; credit archive material.

## 5. Coherence

What makes a video look designed is repetition with meaning:

- 2–3 effects, 2–3 keyword treatments, one icon family, one motion personality (bouncy or smooth), one look.
- The same kind of event always looks and sounds the same.
- The strongest resource is used once, at the payoff.
- When in doubt, remove. A simple edit with good sound and matched color beats a busy one.

## 6. Structure and ending

- **Hook (0–2 s) → setup → body → twist or payoff → close.** The preset gives the times.
- **Endings**: a loop to the hook, a punchline, or a CTA of 1–2 s. Cut right after the last word; dead air kills the loop.
- **Comment trigger** when it fits: a question, an incomplete list, a debatable claim.

## 7. QA checklist

Look at `render/qa_sheet_NN.jpg` and `render/qa_tightest.jpg`, and watch the video in full on a phone if possible.

**Story and rhythm**
- [ ] Speech starts in the first 0.3 s; the hook has text, image and voice.
- [ ] No unplanned silence, no word cut in half, no dead frames at the end.

**Image**
- [ ] Every zoom has a reason, eases, and returns; neighboring cuts change level; nothing looks soft.
- [ ] Shots of the same scene match; natural skin; nothing burned or crushed that was not so before.
- [ ] Light and effects point at the subject, and you would miss them if they were removed.

**Text and graphics**
- [ ] Fonts and colors are the project's. Spelling of names and numbers checked.
- [ ] Captions in sync, inside the safe zone, and clear of the face **at the tightest zoom**.
- [ ] Keywords stand out, 1–2 per sentence, held ≥ 0.6 s.

**Sound and file**
- [ ] Every visual event has its sound or a decided silence; none covers a word.
- [ ] Voice clear on a phone speaker; music under it and licensed.
- [ ] ≈ −14 LUFS, true peak ≤ −1 dBTP, 1080×1920, 30 fps.
