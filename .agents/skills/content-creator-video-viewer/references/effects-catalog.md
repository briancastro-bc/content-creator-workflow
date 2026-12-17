# Effects catalog: recognize and replicate

For each effect: the **signature** that gives it away in frames or measurements, and how to rebuild it in **CapCut** (desktop or mobile) and **DaVinci Resolve**. Menu names change between versions: if a path does not match, describe the function and tell the user where it usually lives. Features marked *(Studio)* need DaVinci Resolve Studio; give the free alternative.

To confirm a fast effect, extract the moment at 10–15 fps (see `reverse-engineering.md`, section 4). For sound, pair every effect with its SFX (`audio-engineering.md`).

## Contents

1. Zooms and camera movement
2. Speed and time
3. Transitions
4. Cutouts, masks and compositing
5. Text and captions
6. Graphics and overlays
7. Look and texture
8. Structural editing devices
9. Rendered motion graphics (Remotion)

---

## 1. Zooms and camera movement

**Punch-in (jump zoom)**: the subject's size jumps 10–30 % between two otherwise identical shots, often on a keyword. *CapCut*: split the clip, raise the Scale of the second part (Basic → Transform). *DaVinci*: blade (B), then Inspector → Zoom on the second clip.

**Slow push-in / pull-out**: in a long shot the face grows (or shrinks) steadily across the 1 fps cells. *CapCut*: keyframes on Scale at the start and end of the clip. *DaVinci*: Inspector → Dynamic Zoom, or keyframes on Zoom with ease.

**Ken Burns on stills**: a photo that slowly pans and zooms. *CapCut*: keyframes on Position and Scale. *DaVinci*: Dynamic Zoom.

**Zoom with motion blur (smash zoom)**: 2–4 blurred frames in which the image grows radially. *CapCut*: Animation → In → "Zoom" types, or the Effects library (search "zoom blur"). *DaVinci*: a Zoom keyframe over 3–5 frames plus Motion Blur (Inspector, or the Fusion Transform node with motion blur).

**Camera shake**: the frame shifts a few pixels between consecutive frames, usually on an impact. *CapCut*: Effects → "Shake". *DaVinci*: Fusion → Camera Shake, or an Edit page → Effects → Camera Shake (Resolve FX).

**Handheld movement / follow cam**: natural movement, without zoom jumps. Shot on a phone by hand or with a gimbal. Replicate by shooting, not in the edit.

## 2. Speed and time

**Speed ramp**: an action that speeds up and slows down inside a shot. In the 10 fps extraction, the distance between frames changes. *CapCut*: Speed → Curve (presets "Montage", "Hero", "Bullet", or Custom). *DaVinci*: right click → Retime Controls, add speed points; Retime Curve for smoothness; Optical Flow for the slow parts.

**Velocity edit**: many fast speed ramps synced to the beat of the music (common in dance, cars, sports). Check that the ramps match `beat_times`. *CapCut*: beat markers (Auto beat) + Speed Curve per segment. *DaVinci*: markers on the beats, Retime per segment.

**Freeze frame**: identical frames over several cells, often with an outline or text. *CapCut*: Freeze. *DaVinci*: Retime Controls → Freeze Frame.

**Reverse / rewind**: an action that runs backwards, often with a "rewind" SFX. *CapCut*: Reverse. *DaVinci*: Change Clip Speed → Reverse Speed.

**Time-lapse / hyperlapse**: very fast motion of clouds, people or a process. Shot with the phone's timelapse mode, or speed ×8–×20.

**Stop motion**: discontinuous jumps of objects at ~6–12 fps. Shot frame by frame; in the edit, each photo lasts 2–4 frames.

## 3. Transitions

**Hard cut**: the default. Note when it lands on the beat or on a word.

**Whip pan**: 2–4 frames of horizontal blur between two shots. *Best shot in camera* (fast pan at the end of one shot and the start of the next). *CapCut*: Transitions → "Swipe" / "Whip" types. *DaVinci*: a Directional Blur on the edge frames, or a Smooth Cut.

**Zoom transition**: blur and enlargement from one shot into the next. *CapCut*: Transitions → "Pull in" / "Zoom". *DaVinci*: Transitions → Zoom, or a Fusion zoom with blur.

**Match cut**: the shape, movement or position of one shot continues in the next (a ball → the moon, a hand covering the lens → a new place). Planned when shooting: frame the second shot to continue the first.

**Mask or object transition**: an object or body passes in front of the lens and reveals the new shot. Shot in camera; in the edit, cut on the frame where the object covers the screen.

**Flash / white frame**: 1–3 white or very bright frames between shots, often with a "flash" or "camera" SFX. *CapCut*: Effects → Flash, or a white solid of 2 frames. *DaVinci*: Dip to Color Dissolve (white) of 2–4 frames.

**Glitch / RGB split**: shifted color channels and horizontal tears for a few frames. *CapCut*: Effects → "Glitch". *DaVinci*: Resolve FX → Glitch / Prism Blur; or Fusion channel offsets.

**J-cut / L-cut**: the audio of the next shot starts before the image (J), or the audio of the current one continues over the next (L). It is visible when the words in `timeline.md` cross a cut. *Both editors*: unlink audio and video, and extend the audio.

## 4. Cutouts, masks and compositing

**Text behind the subject**: big text that sits behind the head or body. The text is cut where the person overlaps it. *CapCut*: duplicate the clip on top, apply Remove background / Auto cutout to the top layer, and place the text between the two layers. *DaVinci*: Magic Mask *(Studio)* on a copy of the clip; in the free version, a hand-animated mask (Fusion → Polygon, or Color page → Window with tracking).

**Background replacement / green screen**: the edge of the subject is slightly soft, and the background does not move with the camera. *CapCut*: Chroma key, or Remove background. *DaVinci*: Delta Keyer / 3D Keyer (Fusion or Color page); Magic Mask *(Studio)* without a green screen.

**Clone effect**: the same person twice in the frame. Shot on a tripod without moving the camera; in the edit, two layers with a mask down the middle.

**Picture-in-picture**: the creator in a corner over a screenshot, a website or a video. *CapCut*: Overlay + Scale + Mask (circle or rounded rectangle) + border. *DaVinci*: a second track + Inspector → Transform / Cropping.

**Split screen / duet**: two images side by side or one above the other. *CapCut*: Layout presets, or two overlays with Mask. *DaVinci*: two tracks with Cropping. On TikTok, the native Duet / Stitch.

**Horizontal footage adapted to 9:16**: a 16:9 strip in the middle, with blurred copies above and below. *CapCut*: Canvas → Blur. *DaVinci*: the same clip on two tracks, the lower one zoomed in with a Gaussian Blur.

## 5. Text and captions

**Word-by-word subtitles**: one or two words that change with the voice, the text centred. *CapCut*: Auto captions, then a template, and split into short segments. *DaVinci*: Subtitles → Create Subtitles from Audio *(Studio)*, or the free version with Text+ per word (slow) or an SRT from the transcript of this skill (`transcript.srt`).

**Karaoke highlight**: the phrase stays and the spoken word changes color. *CapCut*: caption templates with highlight. *DaVinci*: Text+ with Fusion character-level styling, or captions rendered with Remotion.

**Keyword emphasis**: one word much bigger and in an accent color, often with a pop and an SFX. *CapCut*: a separate text layer with In animation "Pop" / "Bounce". *DaVinci*: Text+ with Zoom keyframes (overshoot ease).

**Typewriter text**: letters appear one at a time, usually with typing SFX. *CapCut*: Animation → "Typewriter". *DaVinci*: Text+ → Write On (Fusion).

**3D or tracked text**: text that sits in the space of the scene and follows the camera. *CapCut*: Tracking (desktop). *DaVinci*: Fusion → Planar Tracker or Camera Tracker *(Studio)*.

**Hook title**: a bold sentence in the upper third during the first 2–3 s, sometimes with a background box. Note how long it stays and where it sits in relation to the platform's interface.

## 6. Graphics and overlays

**Icons, emojis and stickers**: friendly graphics that appear with a pop when something is mentioned. *CapCut*: Stickers, or PNGs as overlays with In animation. *DaVinci*: PNGs on a track with Zoom keyframes.

**Arrows, circles and highlights**: they point to part of a screenshot or a product. *CapCut*: Stickers → shapes, or "Draw" type effects. *DaVinci*: Fusion shapes (Rectangle, Ellipse, Polygon) with Write On.

**Screenshots and screen recordings**: a phone UI, a tweet, a website. Recorded with the phone's screen recorder; in the edit, Overlay with rounded corners and a shadow.

**Counters, progress bars and timers**: numbers that roll, a bar that fills. Better rendered (see section 9).

**Maps and routes**: animated maps with a moving line. Rendered (Remotion, or map animation apps).

## 7. Look and texture

**Color grade**: warm and saturated (lifestyle), teal and orange (cinematic), desaturated with high contrast (serious, documentary), bright and clean (tutorial). *CapCut*: Adjust (temperature, saturation, contrast) or Filters. *DaVinci*: Color page (primaries, curves, LUTs).

**Film grain / VHS / retro**: noise, tracking lines, a date stamp. *CapCut*: Effects → "Retro" / "VHS" / "Grain". *DaVinci*: Film Grain *(Studio)*, or a grain overlay video in Screen/Overlay mode.

**Light leaks and lens flares**: orange-tinted light that crosses the frame, usually at a transition. Overlays in Screen mode in both editors.

**Vignette and glow**: dark corners; halos around bright areas. *CapCut*: Adjust → Vignette; Effects → Glow. *DaVinci*: Vignette and Glow (Resolve FX).

## 8. Structural editing devices

**Jump cuts**: pauses and breaths removed from a talking head. *CapCut*: Auto cut / remove silences, or manual splits. *DaVinci*: Cut page, or remove silences manually with the waveform. Hide the jump with a small zoom change.

**Seamless loop**: the last frame and the first frame match (same framing, the sentence continues). Compare the first and last cells of the contact sheet. Plan the last line so that it leads into the first.

**Pattern-interrupt B-roll**: 0.5–1.5 s inserts every few seconds over the voice. Measure the B-roll ratio from the shots sheet.

**Pre-roll payoff ("watch until the end")**: the final result shown for a second at the very beginning, then the video rewinds and explains.

**Text-only / faceless**: stock or gameplay footage under text and an AI or recorded voice. Note it, because the production cost is very different.

## 9. Rendered motion graphics (Remotion)

When an element is a precise graphic (counters, charts, maps, kinetic typography, progress bars), it is cleaner to render it than to animate it by hand. If the Remotion skills are available, use them; render with transparency (ProRes 4444 `.mov`, or a PNG sequence) and place the result as an overlay in CapCut or DaVinci. Keep each graphic short (1–4 s), in 1080×1920 or the size of its box, and give it its own entry and exit SFX.
