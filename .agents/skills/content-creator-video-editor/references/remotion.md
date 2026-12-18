# Remotion: motion graphics and fully animated videos

Remotion renders React components into video. Use it for pieces that must look precise and repeatable (counters, maps, timelines, lists, glass cards, kinetic titles, drop-down panels, keyword animations that ffmpeg captions cannot do) and for videos without footage. If Remotion skills are available in the session, load them for API details; this file covers how Remotion fits this skill.

**Licence**: free for individuals and companies of up to 3 people; larger companies need a company licence (remotion.dev/license). Mention it when the user is a business.

## Contents

1. Two ways to use it
2. Project setup
3. Composition conventions
4. Example: keyword pop and counter
5. Rendering
6. Compositing into the edit
7. Glass, behind-the-subject and other special cases

---

## 1. Two ways to use it

- **Overlay pieces** (most common): each piece is a short composition with a transparent background, rendered with alpha and placed in `edit.json` → `overlays`. The footage edit stays in ffmpeg.
- **Fully animated video**: no footage (explainer, list, quote, data story, kinetic typography). One composition for the whole video at 1080×1920, with the voice-over and music as `<Audio>`, captions built from the same `words.json` (word timings → frames). Render to MP4 directly.

## 2. Project setup

Requires Node.js 18+ (check with `scripts/check_deps.py`). Ask before installing.

```bash
npx create-video@latest motion        # choose the blank template; Remotion downloads a headless Chrome on first render
cd motion && npm i @remotion/google-fonts   # only if the kit's font is on Google Fonts; otherwise @font-face
```

Copy the fonts you need from the project's kit into `motion/public/fonts/` and load them with `@font-face` + `staticFile()`, so the pieces match the captions.

## 3. Composition conventions

- 1080 × 1920, 30 fps; each overlay piece 1–4 s, sized to the full frame (position the content inside it) so it can be placed with `full: true`, or to its own box and placed with `x/y/w`.
- **Transparent background**: do not paint a background color on overlay compositions.
- All text, numbers and colors come from **props** (`--props=props.json`), so the same piece is reused across videos. Put the kit's fonts and colors in one `theme` object, the same values as `style` in `edit.json`, so captions and graphics match.
- Entry 6–10 frames, exit 4–8 frames; nothing appears without motion. Use `spring()` for pops and bounces, `interpolate()` with easing for slides. Choose one personality per video (bouncy or smooth) and offset the elements 2–4 frames.
- Plan the SFX: note the frame of each key moment (entry, each tick, landing) and add matching `sfx` entries in `edit.json` (piece start + frame/30).

## 4. Example: keyword pop and counter

```tsx
// src/Pieces.tsx
import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';

// fontFamily and color arrive as props from the project's theme
export const KeywordPop: React.FC<{text: string; color: string; font: string}> = ({text, color, font}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = spring({frame, fps, config: {damping: 9, stiffness: 180}});      // 0 → ~1.1 → 1
  const out = interpolate(frame, [fps * 1.2, fps * 1.4], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center'}}>
      <div style={{fontFamily: font, fontSize: 170, color, transform: `scale(${s * out})`,
                   WebkitTextStroke: '5px rgba(20,17,15,0.8)', textShadow: '0 8px 24px rgba(0,0,0,0.45)'}}>
        {text}
      </div>
    </AbsoluteFill>
  );
};

export const Counter: React.FC<{to: number; suffix?: string; color: string; font: string}> = ({to, suffix = '', color, font}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const v = interpolate(frame, [0, fps * 0.8], [0, to], {extrapolateRight: 'clamp', easing: (t) => 1 - Math.pow(1 - t, 3)});
  return (
    <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center'}}>
      <div style={{fontFamily: font, fontSize: 220, color}}>
        {Math.round(v).toLocaleString('es-ES')}{suffix}
      </div>
    </AbsoluteFill>
  );
};
```

Register each piece in `src/Root.tsx` with `<Composition id="KeywordPop" component={KeywordPop} width={1080} height={1920} fps={30} durationInFrames={45} defaultProps={{text: 'NUNCA', color: theme.accent, font: theme.keywordFont}} />`.

## 5. Rendering

```bash
# Overlay with alpha (best quality, large files)
npx remotion render KeywordPop out/keyword.mov --codec=prores --prores-profile=4444 --pixel-format=yuva444p10le --props=props.json
# Overlay with alpha, small file
npx remotion render Counter out/counter.webm --codec=vp9 --pixel-format=yuva420p --props=props.json
# Fully animated video
npx remotion render Explainer out/video.mp4 --codec=h264 --props=props.json
```

Check a still before rendering everything: `npx remotion still KeywordPop out/check.png --frame=10`, and look at it.

## 6. Compositing into the edit

Add the rendered file to `edit.json`:

```json
{"file": "motion/out/counter.webm", "start": "w21", "dur": 1.5, "full": true}
```

For manual editing, the same `.mov`/`.webm` goes on a track above the footage in CapCut (Overlay) or DaVinci.

## 7. Glass, behind-the-subject and other special cases

- **Liquid glass** (`backdrop-filter: blur()`) only blurs what is inside the same composition. For glass over the footage, either bring the footage into the composition (`<OffthreadVideo>` of the rendered edit, then render the whole video from Remotion), or fake the frost with a semi-transparent white fill, a light border and a reflection strip.
- **Text behind the subject**: needs a cut-out of the person (an alpha video or PNG sequence from CapCut "Remove background", DaVinci Magic Mask, or a segmentation tool). Layer order in Remotion: footage → text → person cut-out. Otherwise flag it as a manual step in CapCut.
- **Maps**: static map images (with their licence/attribution) animated with zoom/pan and a pin, or a map library rendered in the composition.
- **Captions inside a fully animated video**: convert `words.json` to frames (`Math.round(start * fps)`) and render them with the same rules as `captions.py` (word or chunk mode, keywords at the preset's scale).
