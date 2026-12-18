# Preset: educational / tech

**For**: explainers, tutorials, tips, app and tool recommendations, programming, science, finance basics, "how to".
**Feel**: clear, confident, useful. The viewer must understand and remember; the edit serves comprehension first and energy second.
**Caption preset key**: `educational-tech` (chunk mode, 3 words, keywords at 1.35×).

## Structure (30–60 s)

| Block | Time | Edit |
| --- | --- | --- |
| Hook | 0–2 s | The result or the problem shown first (screen, finished thing) + hook text in the upper third |
| Promise | 2–5 s | What they will learn / how many steps; a numbered list graphic if it is a list |
| Steps | 5–45 s | One step per block: number badge + speaker + screen/B-roll; a zoom or graphic per step |
| Payoff | last 5–10 s | The result working; recap of the steps in one graphic |
| Close | 1–2 s | "Save it for later" or a question; cut right after the last word |

## Pacing

- Change every 2–3 s; slower than entertainment because the viewer is reading the screen.
- Let a screen recording or a diagram stay 2–4 s if the viewer needs to read it, with a slow push-in or a highlight moving over it.

## Captions and keywords

- Chunk mode (2–3 words) with the spoken word highlighted in the accent; keywords are technical terms, numbers and names of tools at 1.35×.
- Captions move to the top third (`captions.y` 0.25–0.3) while a screen recording occupies the lower part.
- Text labels on screen recordings: name the button or setting being clicked ("Settings → Privacy").

## Zooms and effects

- Zoom **into the screen recording** where the action is (`zoom_to` with `focus_x`/`focus_y`, `ease: "out"` and a `zoom_dur` of 0.4–0.6 s so it arrives and holds), not just on the face.
- Highlights: arrows, circles, a box around the important area; a cursor-follow zoom for UI.
- `spotlight` on the part of the screen or the board being explained.
- Few effects: zoom pulses on keywords, a clean flash between steps at most. No glitch unless the topic is tech failure.

## B-roll and graphics

- Screen recordings (crisp, 60 fps, dark or light mode consistent), product shots, diagrams.
- Motion graphics: numbered step badges, checklists that tick, comparison tables, before/after panels, code blocks with typewriter, counters for stats, simple charts.
- App and brand icons with a pop on the word that names them.

## Color and light

- Clean and bright, neutral white balance, readable shadows (`contrast` 0.1, `whites` 0.15). Screen recordings keep their real colors: put them as overlays with `"look": false`.
- Color roles: one accent, one "correct" and one "wrong / avoid" that are also told apart by icon, white text, dark or light panels.
- Type roles: a legible geometric or neutral sans for captions, a monospaced or neutral face for UI labels and code, a display face for big numbers.

## Sound

- Light, positive instrumental (lo-fi, light electronic), −20 dB under voice.
- SFX: click/tick for UI and list items, ding for "correct", error buzz for "wrong", soft whoosh for panel changes, typing for code.

## Avoid

- Text the viewer cannot read in time; UI too small (zoom in).
- Talking over a screen without pointing at what matters.
- Meme effects that undermine credibility.
