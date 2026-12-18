# Color and light

Good light makes phone footage look expensive; bad grading makes expensive footage look cheap. Correct first, style later. Fields: `color` (per source or segment), `look` (whole video), effects `light` and `spotlight`.

## 1. Diagnose before touching anything

Look at the contact sheets from `kit.py --sheets` and the `luma_*` numbers (0–100). For each clip, write one line: exposure, white balance, contrast, what is wrong.

| You see | Likely cause | First move |
| --- | --- | --- |
| Face darker than the background | Backlight, window behind | `exposure` +0.2 to +0.6, then `spotlight`; the window will stay white |
| Everything dark, `luma_avg` under ~20 without intending it | Underexposed | `exposure` up, then `denoise`, because the noise comes up with it |
| White patches on forehead or wall | Overexposed, clipped | Nothing recovers it: lower `whites`, avoid extra contrast, or choose another take |
| Orange image | Tungsten light | `temperature` −0.2 to −0.5 |
| Blue image | Shade, screen or overcast | `temperature` +0.2 to +0.4 |
| Green or magenta skin | LED or fluorescent light | `tint` +0.1 to +0.4 (towards magenta) or negative (towards green) |
| Grey, flat image | Log profile or HDR | HDR is converted automatically; log needs its conversion LUT first |
| Grain in the shadows | High ISO | `denoise` 0.3–0.6 before sharpening |

A dark, colored or low-key image can be the intention. Compare it with the references before "fixing" it.

## 2. Order of work

1. **Exposure**: the face first. Work in steps of 0.2 stops.
2. **White balance**: find something that should be neutral (a wall, teeth, paper, the white of the eye).
3. **Contrast, blacks and whites**: real blacks without losing the hair, whites without burning the skin.
4. **Saturation**: prefer `vibrance` 0.1–0.3, which raises the dull colors more than the strong ones. Watch the skin in both.
5. **Match the shots** of the same scene to the best one (the hero shot).
6. **Look**: the style, on everything at once.
7. **Finish**: sharpening, vignette, bloom, grain, in small amounts.

The render applies them in this order. Values around 0.1–0.3 are normal, 0.5 is strong, 1 is an effect.

## 3. Skin is the judge

The viewer does not know what color your wall is, but knows what a person looks like. After each change look at the skin: it should stay between pink and golden for any skin tone, with texture in the highlights, and without turning orange, grey or green. Deep skin needs its own exposure: give it light and reflections instead of raising everything until the background washes out. If a look hurts the skin, lower its `lut_strength` (0.4–0.7) before anything else.

## 4. Matching shots

Cutting between two takes with different light is one of the clearest signs of an amateur edit. Choose the hero shot, and correct the others towards it in `color`:

```json
"color": {"A": {"exposure": 0.2, "temperature": -0.15}, "B": {"exposure": 0.55, "temperature": 0.1, "denoise": 0.3}}
```

Compare them side by side in the preview: first brightness of the face, then warmth, then contrast. A single difficult piece gets its own `color` in the segment (it replaces the source's values key by key). Full-frame B-roll passes through the `look`, which helps it belong; correct very different stock before importing it.

## 5. The look

Take it from the references: describe it in words ("lifted blacks, warm highlights, muted greens") and translate it.

| Look | Starting point |
| --- | --- |
| Clean and bright (tutorial, product) | `contrast` 0.1, `whites` 0.2, `vibrance` 0.1 |
| Warm and cinematic (story, lifestyle) | `temperature` 0.15, `contrast` 0.15, `blacks` 0.25, `vignette` 0.25, `grain` 0.15 |
| Dramatic (mystery, hard facts) | `contrast` 0.35, `exposure` −0.2, `saturation` −0.1, `vignette` 0.45 |
| Energetic (entertainment, sport) | `contrast` 0.25, `vibrance` 0.3, `sharpen` 0.2 |
| Dreamy (memory, beauty) | `bloom` 0.4, `blacks` 0.3, `contrast` −0.1 |

A LUT from the kit goes in `look.lut` after the correction. *Technical* LUTs (log to Rec.709) convert a camera profile and belong in `color` of that source; *creative* LUTs are a style and belong in `look`. Applying one in place of the other is the usual cause of crushed or radioactive images.

Platforms recompress: heavy grain turns to mush and strong sharpening to halos. Keep `grain` under 0.3 and `sharpen` under 0.4. Icons, captions and logos stay above the look, with their exact colors.

## 6. Light in post: what it can do

- **Direct the eye**: `spotlight` on the subject (`x`, `y` on the face, `radius` 0.4–0.6, `intensity` 0.3–0.6), or a light `vignette` for the whole video. If someone notices the vignette, it is too strong.
- **Add atmosphere**: `light` is a soft glow that spills from a point. Put the source at the edge or outside the frame (`x` −0.1 or 1.1), with the color of something in the scene or of the palette, `intensity` 0.15–0.35 for a hint, 0.5–0.7 with a smaller `radius` (0.35–0.5) when the references show a clearly visible colored light. Otherwise `radius` 0.6–1.0. It should come from where the real light comes from.
- **Accompany the story**: a warm light that enters on the resolution, a spotlight that closes on the secret, a cold tone that becomes warm. One idea per video, synced to a word or a change in the music.
- **Textures**: light leaks and flares from the kit with `blend: "screen"`.

What it cannot do: change the direction of the shadows, light one side of a face, recover burned areas or separate a subject from a wall of the same brightness. `light` paints a glow over the frame and does not know where the person is. Real relighting needs DaVinci (Relight, Magic Mask) or shooting again.

## 7. When it has to be fixed at the shoot

If the footage cannot get there, say so and give the fix for the next recording:

- **Key light** large and soft, 30–45° to the side and slightly above the eyes. A window works: face it, never have it behind you.
- **Fill**: a white wall or card on the other side. Less fill means more drama.
- **Separation**: distance from the wall (1.5 m or more), and a back light or a colored lamp behind.
- **One dominant practical** (a lamp, an LED with the accent color) gives depth to the background.
- **One color temperature** for the lights on the face; turn off the ceiling light.
- **Phone**: lock exposure and focus, clean the lens, use the rear camera, expose for the skin, 4K, 30 fps (60 for slow motion), HDR off if the app allows it.
