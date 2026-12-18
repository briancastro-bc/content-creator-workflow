# Camera, transitions and visual effects

How to move the frame and add effects so they look directed. Field names are the `edit.json` ones (`automation.md`).

## 1. Every move needs a reason

Before adding a zoom, finish the sentence "the camera moves because…". Good endings: *this word matters, the tension is rising, the viewer has to see this detail, a new idea starts, this hides a cut*. "Because nothing has happened for two seconds" calls for a better cut, B-roll or a graphic, not for another zoom.

| Intention | Move | Values |
| --- | --- | --- |
| Stress a word, number or strong line | Punch-in on the cut | Next segment `zoom` 1.12–1.25 |
| Stress one word inside a long take | `zoom` effect on the word | `scale` 1.08–1.18, `attack` 0.1–0.15, `release` 0.15–0.25 |
| Build tension, get closer to something personal | Slow push-in over the whole line | `zoom` 1.0 → `zoom_to` 1.06–1.12 |
| Reveal context or an object, let the scene breathe | Slow pull-out | `zoom` 1.12 → `zoom_to` 1.0 |
| Reset after an impact, open a new block | Punch-out on the cut | Back to `zoom` 1.0 |
| Point at a detail (screen, product, hands) | Zoom into it and **hold** | `zoom_to` 1.3+, `focus_x/y` on the detail, `zoom_dur` 0.4–0.6 |
| Hide a jump cut in the same take | Alternate levels | A difference of at least 0.1 between neighbors |

**When not to zoom**: while the viewer is reading, on a shot that already moves, during the quiet line before the twist, or when the previous cut already zoomed in. Three punch-ins in a row stop meaning anything: after one or two, return to 1.0.

## 2. Make moves feel physical

- **Ease.** Real cameras accelerate and brake. `in_out` (default) for moves that live inside a shot; `out` for a fast arrival that settles on a detail; `in` for a push that is cut at its peak; `linear` only for a move that continues across a cut.
- **Duration.** Punch: instant, or 3–5 frames. Emphasis: 0.3–0.6 s. Push-in: the whole line; under 2 % per second reads as tension, over 8 % as a swoosh.
- **Anchor.** Zoom towards what matters. `focus_y` 0.35–0.45 keeps the eyes in the upper third; move `focus_x` when the subject is off-center or when you want room for text.
- **Resolution limit.** The render samples the native footage, so 4K holds about 1.8–2× and 1080p footage softens from 1.2–1.3×. Horizontal 1080p cropped to vertical is already enlarged 1.8×: keep zooms at 1.1 or less, or use `fit: "blur"`.
- **After every zoom, check the captions.** The face grows, the chin goes down and the caption does not move. Look at `render/qa_tightest.jpg` (the tightest moment); if text touches the chin, raise `captions.y` (a bigger number is lower on screen, up to about 0.75), move `focus_y`, or zoom less.

## 3. Shots to ask for or look for

| Shot | Framing | Use |
| --- | --- | --- |
| Medium | Waist up, frontal | Setup and explanation |
| Wide-angle close-up | Face close to the lens | Hook, numbers, strong lines |
| 3/4 side | Profile next to the light | Change of pace |
| Detail | Hands, screen, object | Covers cuts, proves what is said |
| Silhouette / low light | Backlit or almost black | Mystery, grave moments |
| Full body | Standing, with space around | Floating graphics, movement |
| Mixed B-roll | Image or clip full frame, speaker in a corner or voice only | When the fact must be seen |

## 4. Speed

- Ramps are made with consecutive segments of different `speed` (1.0 → 1.6 → 1.0). Put the change under a whip, a movement or a hit, where the jump is hidden.
- Slow motion needs frames: 60 fps footage holds 0.5×; 30 fps footage looks stuttery below about 0.8×.
- `speed` also changes the voice. Use it on silent or muted pieces, or keep speech within 0.95–1.1.

## 5. Transitions, by function

The hard cut is the default: it is invisible and fast. A visible transition says "something changed", so use it when something did.

| Function | Transition | Where |
| --- | --- | --- |
| Same idea, remove air | Hard cut with a change of zoom | Constantly |
| Cause and effect, change of place | `whip` (`dir` in the direction of the movement) | Between two shots |
| Change of chapter, time passes | `dip` to black, 0.3–0.5 s | 1–2 per video |
| Memory, dream, bright reveal | `dip` to white | Once |
| Revelation, hit | `flash` with `decay: true` (6–10 frames) on the cut | The twist, the number |
| Break, error, technology | `rgb_split` 3–6 frames | If the topic asks for it |
| Continuity between shots | Match cut: same shape, gesture or position | Planned when shooting |
| Voice leads the image | B-roll that starts 0.2–0.4 s before its sentence, or stays after it | Storytelling |

Place `whip` and `dip` with `at` on the exact cut (segment start in `--timeline`): they work around it and don't change the duration. The whip looks best when both shots have similar light, and when the sound carries it.

## 6. Effects as punctuation

| Effect | Says | Dose |
| --- | --- | --- |
| `zoom` pulse | "This word" | Up to 1 per sentence |
| `shake` | Physical impact | 8–14 frames, `amount` 10–20, on a hit you can hear |
| `flash` | Discovery | `decay` for elegance, constant 2 frames for aggression |
| `light` | A mood or source that enters | See `color-and-light.md` |
| `spotlight` | "Look only here" | 1–2 per video, `intensity` 0.4–0.65 |
| `bw` | Past, before, wrong way | Held 1 s or more |
| `invert` | Shock | 2–3 frames, once |
| `blur` | Pushes the footage back | Under a panel or full-screen text |

**Budget.** Choose 2–3 effects per video and repeat them with a fixed meaning; that is what makes an edit look designed. Reserve the strongest one for the payoff. An impact cut (a scene that ends on its strongest word) gets one visual punch and one sound, at most every 4–5 s.

**Photosensitivity.** Never more than 3 flashes or inversions within one second.

## 7. Make added elements belong to the shot

A graphic looks pasted on when it ignores the footage around it. For anything composited in the scene (objects, text behind the subject, screens), match:

- **Light**: the same direction and warmth as the shot, with a shadow on the side opposite the light.
- **Blacks and contrast**: pure black on top of footage with lifted blacks floats; use a dark gray.
- **Sharpness and grain**: a razor-sharp PNG over soft phone footage stands out. Blur it 0.5–1 px and use `look.grain`; B-roll already goes under the look.
- **Motion blur and timing**: it moves with the camera and eases like it.
- **Perspective and scale**: follow the lines of the room.
- **Depth**: something in front of it (a hand, the subject) sells the composite better than any effect.

Interface elements (captions, icons, badges) are the opposite: they live on the screen, above the look, clean and consistent.

Light leaks, dust and paper textures: `overlays` with `full: true` and `blend` (`screen` or `add` for light on black, `multiply` for texture on white, `overlay` or `softlight` for contrast textures), `opacity` 0.2–0.6.

## 8. What needs another tool

Text behind the subject, tracked or 3D elements, object removal, background replacement and real relighting need a mask or a 3D scene: Remotion with a cut-out, or CapCut / DaVinci by hand (`editing-tools.md`). Put them in the plan as manual steps instead of faking them badly.
