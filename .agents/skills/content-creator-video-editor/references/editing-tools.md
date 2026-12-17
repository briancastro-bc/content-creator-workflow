# Editing by hand: CapCut and DaVinci Resolve

How to execute each element of the edit plan manually, when the user edits themselves or for the steps the automation cannot do. The examples follow the `random-facts` preset; for other presets, use the same techniques with that preset's values (fonts, sizes, colors, caption mode). Recommended split of tools:

| Task | Tool | Why |
| --- | --- | --- |
| Fast cuts, auto subtitles, keywords and SFX | CapCut Pro | Fastest for daily work: transcribes, lets you style words and save presets, and has a built-in SFX library |
| Color, voice cleanup and more polished videos | DaVinci Resolve | Better color (Color), audio (Fairlight) and compositing (Fusion) |
| Automatic edit of talking-head footage | The skill's scripts (`automation.md`) | Cuts, captions, zooms, effects, SFX and loudness in one render; the `.srt` and pieces can still be finished in CapCut |
| Custom, repeatable motion graphics | Remotion (code, Claude can generate it) | Pieces come out identical to the style guide and are reused by changing only the text |

Install the fonts from `assets/fonts/` (Poppins, Copse, Bebas Neue, Inter) on the editing computer before starting; both CapCut desktop and DaVinci read system fonts.

## CapCut Pro

1. **Cuts**: use automatic silence removal, then adjust by hand the cuts where you want a dramatic pause before an impact word.
2. **Subtitles**: generate auto captions in the video's language and fix proper names and numbers. Set them to **one word per caption** (lower the max words/characters per line in the caption settings, or split them by hand). Style them in Poppins ExtraBold, 64–72 px, white, with shadow, and save it as a preset. For a stacked pair, put the weaker word on its own normal-style layer on top and the keyword on its own layer below.
3. **Keywords at 2–2.5×**: split the keyword into its own text layer (do not rely on the caption's highlight alone, it does not reach 2×). Set the size to 2–2.5× the caption size, the accent color, the keyword font, a 4–6 px dark stroke, and a "pop" in animation. Save one preset per treatment (pop, 3D, typewriter).
4. **Keyword SFX**: from the Audio → Sound effects library (whoosh, pop, typing, ding, boom), drop each SFX aligned with the first frame of the keyword layer. Follow the SFX cue sheet.
5. **Impact cuts**: on the cut, add the cut SFX and a visual punch (keyframe zoom 100 → 110 % in 3 frames, the "Shake" effect, or a 2-frame "Invert" / flash effect). Duck the music for 0.3 s before the impact.
6. **Voice effects on keywords**: split the voice clip right before and after the keyword (S), and on that small piece apply a voice changer / audio effect (echo, reverb, deep voice, megaphone, low-pass) or duplicate it on a second track with the effect, under the dry voice.
7. **Zooms**: punch-in/out by splitting the clip and changing the scale of the second part; slow push-in or reveal with two scale keyframes on the same clip.
8. **Icons**: PNG or alpha-video overlays with a pop in-animation, synced to the word that names them, each with its SFX.
9. **Simple motion graphics**: counters, lists and cards with in-animations (scale and opacity) and keyframes. Pieces exported from Remotion go in as overlays. For a drop-down panel, animate the panel's Y position from above the frame to its place with a slight overshoot, place the motion on top, then animate it back up.
10. **SFX on everything**: after placing all visuals, go through the timeline once only for sound: every transition, zoom cut, icon, motion graphic and keyword must have its SFX from the cue sheet.

## DaVinci Resolve

1. **Subtitles**: transcribe the audio and create subtitles (Studio) or import an SRT. For the full style, use Text+ titles in Fusion.
2. **Keywords**: in Text+, Character Level Styling changes the color, size (2–2.5×) and font of a single word. For a separate animated keyword, use its own Text+ with an outline (Shading → Outline).
3. **Glass card in Fusion**: a Rectangle node (rounded corners) as a mask for a Blur of the background, a white Background at 15 % on top, and a second Rectangle with only the border. Save it as a Macro.
4. **Color**: match shots A, B and C with the same base correction. Desaturate for black-and-white sections.
5. **Audio**: Voice Isolation and Dialogue Leveler in Fairlight; place SFX on their own track following the cue sheet; normalize to -14 LUFS on export.
6. **Voice effects on keywords**: cut the keyword's syllables onto a separate track (or use a clip-level effect on that segment) and apply Fairlight FX: Echo, Reverb, Pitch (down), or a band-pass EQ for the telephone/megaphone sound. Keep the dry voice above it.
7. **Zooms**: punch-in/out with the Zoom value in the Inspector after a blade cut; slow push-in or reveal with two Zoom keyframes, ease in/out.
8. **Drop-down panel**: in Fusion, a rounded Rectangle + Background (or the glass Macro) with keyframed Center Y and an overshoot spline; merge the motion graphic on top and animate it back up.

## Style techniques

| Technique | CapCut Pro | DaVinci Resolve |
| --- | --- | --- |
| Keyword behind the silhouette | Duplicate the clip above the text, remove its background with auto background removal; the creator stays in front of the word | Magic Mask (Studio) on the creator in Fusion or Color, and composite the text between background and subject |
| Curved text | Text curve option if your version has it; otherwise make the arc in Remotion | Text+ with Layout: Path and animate the position along the curve |
| 3D spinning keyword | 3D in-animation or rotation keyframes with motion blur | Text3D, or Text+ with a 3D transform node in Fusion |
| Typewriter | "Typewriter" text animation + typing SFX | Text+ Write On (Text → Write On range) + typing SFX |
| Soft glow (optional) | Glow effect at low intensity | Glow node in Fusion, gain ≈ 0.3–0.4 |
| Inverted color flash | 2–3 frame invert effect on the cut | Invert adjustment in Color for 2–3 frames |
| 3D icons and objects | PNG or alpha video overlay; animate scale and position | Same, with a 3D transform node for perspective |
| Double exposure | Overlay at 40–60 % opacity with a blend mode (screen or overlay) | Composite mode on the timeline |
| Stacked keyword pair | Two text layers: weaker word on top in the normal preset, keyword below in a keyword preset | Two Text+ nodes merged, or one Text+ with two lines and Character Level Styling on the second |
| Drop-down panel | Shape or glass PNG with Y-position keyframes (above frame → place → above frame) | Fusion Rectangle + Transform with keyframed Center Y |
| Mixed B-roll / map | Picture-in-picture: image or map full frame, the creator in a rounded corner bubble | Same with a Transform + rounded mask |

3D objects (icons, folders, 3D emojis) come as PNGs or alpha videos from asset banks, or can be generated with Remotion. Ask the creator for them if it is unclear which to use.

## Remotion (motion graphics with code)

For counters, glass cards, timelines, maps, animated lists, drop-down panels, stacked keyword pairs and keyword animations that must always look the same. Claude can write the components from the script.

- One composition per piece, 1080 × 1920 at 30 fps, with the values from the preset as constants (see `remotion.md`) (colors, keyword scale 2–2.5×, radii, blur, fonts loaded from `assets/fonts/`).
- Export with transparency (ProRes 4444 in `.mov`, or WebM VP9 with alpha) and place it over the video in CapCut or DaVinci.
- Each piece's text comes from the script (numbers, names, list items), so only the content changes between videos.
- Requires Node.js on the creator's computer, or a session with internet access to install the packages.

## Final export

1080 × 1920, H.264 or H.265, 30 fps, 15–20 Mbps bitrate and AAC audio at 320 kbps. Watch the video on a phone before posting to confirm keywords are readable and nothing is covered by the buttons.
