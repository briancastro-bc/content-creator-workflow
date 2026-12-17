# Preset: random facts (default)

**For**: random and curious facts told to camera in short, fast videos (the creator's own format, and the default preset).
**Caption preset key**: `random-facts` (word mode, Poppins ExtraBold, keywords in Bebas Neue at 2.3× in amber, pop). The full mapping to `edit.json` is at the end of this file.

Style guide built from the 4 reference videos the creator chose (Diego NXT and Creator Club style; contact sheets in `assets/images/`, one frame per second of each video), adapted to the creator's own format: **random facts in short, fast videos**. If the creator shares more references or corrects something, update this file: it is their style guide.

All on-screen text examples below are in Spanish because the creator publishes in Spanish; on-screen text always follows the user's language.

## The idea in one sentence

Kinetic subtitles word by word that live **inside** the scene (behind the creator, curved around them or spinning in 3D), where the **keyword explodes at 2–2.5× size** in a warm accent color with its own sound, over a high-contrast image with dramatic light. Everything moves; nothing comes in still.

## Canvas and safe zones

- 1080 × 1920 px (9:16), 30 fps. Record at 60 fps if you will use slow motion or speed ramps.
- Zones covered by the Instagram and TikTok UI: 220 px top, 400 px bottom, 140 px right. No important text there.
- Normal subtitles live at **chest or shoulder height** (45–65 % of the height). Keywords and big titles can rise to the upper third.
- Usable width for a keyword: about 820 px (from x = 60 to x = 880).

## Subtitles: kinetic text

No box. They read clearly thanks to weight, contrast and a soft shadow.

| Property | Value |
| --- | --- |
| Rhythm | **One word at a time**, synced to the voice. Each word replaces the previous one. Only exception: the keyword pair (below) |
| Normal text | White #FFFFFF, Poppins ExtraBold, 64–72 px, tracking -2 to -3 % |
| Legibility | Black shadow at 40–60 % with 20–30 px blur. No box |
| Entry | Motion blur with scale 120 → 100 % or a 4–6 frame slide |
| Exit | Cut, or fade with blur in 3–4 frames |

### Keywords (the signature of this style)

The keyword is the word the viewer must remember: the number, the surprising noun, the punchline. It must be **obviously bigger** than the rest and recognizable at a glance.

| Property | Value |
| --- | --- |
| Size | **2–2.5× the normal text**: 130–180 px when the normal text is 64–72 px. Never below 2× |
| Color | The video's accent color (see "Color"). Numbers can use the secondary color |
| Font | Change of font against the normal text: Bebas Neue (numbers, short loud words), Copse (elegant or curious words) or Poppins Black Italic (action words) |
| Length | Max ~12 characters. For longer words, highlight the shortest meaningful word or use Bebas Neue (condensed). Do not shrink below 2× |
| Legibility | 4–6 px dark outline (#14110F at 80 %) or a hard shadow when the background is bright (sky, white wall, daylight). Contrast with what is directly behind ≥ 4.5:1 |
| Accessibility | Size and font change carry the emphasis too, so the keyword still stands out for color-blind viewers or in grayscale |
| Entry | "Pop" with bounce (scale 0 → 115 → 100 % in 6–8 frames), or the treatment's own entry (see below) |
| Hold | At least 0.6 s on screen, even if the voice moves on |
| Frequency | 1–2 per sentence, max one keyword on screen at a time |

### Keyword pair (stacked)

When two consecutive words are shown together and one of them is the keyword, stack them:

- **Top**: the word that stands out less, in normal subtitle style (Poppins ExtraBold, white, 64–72 px).
- **Bottom**: the keyword, with all the keyword rules (2–2.5×, accent color, font change, outline, treatment and SFX).
- Both centered on the same axis, 8–16 px apart. The top word enters first (or both together); the keyword enters with its own animation 2–4 frames later.
- Examples from the references: "sin / **bueno**", "Mis packs / **de presets**", "primeros / **clientes**", "miles de / **recursos**".
- In the script, mark it as `de / **3.000**` so the editor knows which word goes on top.

### Keyword treatments

Alternate 2–3 per video, not all. Save the most striking one for the hook and the close. Each treatment has its own SFX (see "Sound design").

1. **Behind the silhouette**: the giant keyword sits behind the creator's head or body (the creator is cut out with a mask). The most recognizable mark of the references ("bueno", "ACABE"). Best for the hook and the punchline.
2. **3D spin**: the word enters spinning in perspective (15–35°), with motion blur and a light sweep across it ("Creator", "esto").
3. **Typewriter**: letters appear one by one with a blinking cursor, Inter Medium inside a thin frame or alone ("texto manual"). Best for definitions, dates and "official" facts.
4. **Curved ring**: the phrase follows an arc around the subject ("que si añadir textos", "y cientos de recursos"); the keyword sits at the top of the arc, bigger.
5. **Font mix in one sentence**: white Poppins for the normal words and the keyword in Copse or Poppins Black Italic with the warm gradient ("aprenderás el estilo *viral*", "miles de *recursos*").
6. **Big title**: Bebas Neue in the upper third with an optional soft glow ("+45 CLASES", "AFTER EFFECTS"). Best for numbers.
7. **Full-screen card**: short uppercase sentence on black, with scan lines or grain ("ES POR ELLO"), as a dramatic pause before the twist.

## Fonts

Use the files in `assets/fonts/`. Max three families per video, one role each:

| Role | Font | Weight / size |
| --- | --- | --- |
| Normal subtitle | Poppins | ExtraBold, 64–72 px |
| Elegant / curious keyword | Copse | Regular, 2–2.5× (or Poppins Black Italic for action words) |
| Numbers, titles, full-screen cards | Bebas Neue | 2.5× or full width |
| Typewriter | Inter | Medium, 56–64 px (letter-by-letter reveal + cursor) |
| Alternative for normal text | Montserrat | ExtraBold, if a video needs a more geometric look |

## Color

Warm and vibrant, friendly to the eye, not harsh neon. Glow is optional: if used, same color at 30–40 % opacity with 20–30 px blur.

- One main accent per video and, if needed, a secondary color for numbers.
- **Warm keyword gradient** (for Copse / italic keywords): #FFD36B → #FF9F5A → #FF7A6B.

| Video tone | Accent | Hex |
| --- | --- | --- |
| Curiosity, random fact (default) | Amber | #FFB938 |
| Numbers, shocking data, warnings | Coral | #FF7A6B |
| Positive, nature, health, money | Mint | #5EE0A8 |
| Technology, space, science | Sky blue | #6CB8FF |
| History, mystery, premium | Lavender | #B79CFF |

**Contrast check**: these colors read well on dark or mid backgrounds. On bright backgrounds (sky, daylight, white walls) always add the dark outline or a hard shadow; never place amber or mint on a white or yellow area without it.

**Image**: high contrast, deep blacks and one dominant colored light (in the references, a red curtain, an LED ring or a warm lamp). At home: a warm colored LED behind or to the side, plus the key light in front.

## Liquid glass

Glass appears in **objects and panels**, not behind subtitles:

- Frosted glass folders with a label ("SFX", "TRANSICIONES") that come in as a cascade.
- Glass cards or phones with screenshots, photos or videos inside, floating next to the creator.
- Curved glass panels showing a map, a document or an interface, rotating in 3D.
- Glass plates with numbers ("1,3 M").

| Property | Value |
| --- | --- |
| Shape | Rounded rectangle, radius 28–48 px depending on size |
| Background blur | 25–40 px |
| Fill | White at 10–20 % (or very light blue #CFE3F0 at 30 %) |
| Border | 1.5–2 px white at 40 %, lighter on the top edge |
| Reflection | A diagonal white light strip at 15 % that crosses as it moves |
| Text on top | White or graphite, in the video's sans, big and short |
| Movement | Enters with a soft 3D turn (15–25°) and depth blur; never stays still |

**Glass backing for subtitles**: only when the background is so busy that boxless text does not read (a screen full of UI or a detailed photo). Then apply the values above with 40 px horizontal padding.

## Rhythm and cuts

Random-fact videos are short and fast:

- Change something every **1–2 s**: shot, zoom, effect, object or text treatment.
- Remove breaths and silences, except the dramatic pauses marked in the script.
- Real camera movement: wide-angle close to the face, the creator walking toward the camera, location changes between scenes.

### Zoom in / zoom out

Digital zooms keep a single take alive. Define the zoom per scene, with or without a cut:

| Move | With cut / without cut | When |
| --- | --- | --- |
| Punch-in (100 → 115–130 % instantly) | On a cut (jump zoom) | Keyword, number or impact word; to hide a cut in the same take |
| Slow push-in (100 → 110 % over the sentence) | Without cut | Building tension toward the twist, a serious or intimate line |
| Punch-out (130 → 100 % instantly) | On a cut | Reset after an impact, start of a new block |
| Slow pull-out / reveal (110 → 100 %) | Without cut | Revealing an object, the full silhouette or the B-roll around the creator |
| Whip zoom (fast zoom with motion blur, 4–6 frames) | Transition between scenes | Change of shot or location |

Alternate zoom levels so two consecutive cuts never sit at the same scale. Every zoom with a cut gets an SFX (see "Sound design").
- **Impact cuts**: when a scene ends on an impact word (marked `⟂` in the script), cut on the last syllable and add a visual punch on the cut: zoom punch to 110 %, 2-frame white or inverted flash, or a 4–6 frame camera shake. Always with its cut SFX.
- Transitions seen in the references: whip pan with blur, 2–3 frame **inverted color** flash, black-and-white ink stain, glitch with chromatic aberration, and light trails crossing the screen.

## Shots (adapt to the creator's space)

| Shot | Framing | Typical use |
| --- | --- | --- |
| A · medium | Waist up, frontal | Setup and explanation |
| B · wide-angle close-up | Face close to the lens, slight distortion | Hook, numbers, strong lines |
| C · 3/4 side | Profile next to the light source | Change of pace |
| D · detail | Hands, screen, objects | Cover for cuts |
| E · silhouette / low light | Backlit or almost black | Mysterious hook, grave moments, behind-silhouette keyword |
| F · full body | Standing with an object | Floating items next to them: icons, cards |
| G · mixed B-roll | Image, map or clip full frame; creator in a corner bubble or off screen | When the fact must be shown (place, object, animal, document) |

## Icons

Whenever the voice names something that can be shown as an icon, show it: apps, brands, platforms, actions (like, share, search, play, buy), objects, animals, countries (flags), emotions and reactions (emotes, 3D emojis).

- Style: friendly and eye-catching. Glossy 3D icons, or flat icons with rounded shapes and the video's warm palette. Official logos for brands and apps, never redrawn or altered.
- Size: 180–320 px, next to the creator (at hand or shoulder height) or above the keyword. Never over the face.
- Entry: pop with bounce, or coming out of a hand, a laptop or a phone; a soft float while on screen; exit with scale down or a whoosh out.
- Sync: the icon appears on the exact word that names it, and it always carries an SFX (pop, bubble or the sound of the action: notification, click, cash register, camera shutter…).
- Max 1–2 icons on screen at once; a row of 3–5 small icons only when listing.
- Ask the user for brand logos or specific icon packs if they are not obvious.

## Drop-down panel (motion graphic stage)

When a motion graphic needs the whole frame (a map, a timeline, a document, a counter, a comparison), and the context of the video allows it, use a panel that **drops down over the creator**:

1. **Drop**: a panel (frosted glass, or a solid card in a dark tone with rounded bottom corners) slides down from the top in 6–10 frames with a slight bounce, covering the frame or the top 60–75 %.
2. **Play**: the motion graphic does its work on that panel while the voice continues. The creator can remain visible below it, or be fully covered.
3. **Lift**: when the motion finishes, the panel slides back up (6–8 frames, ease in) and the creator's full silhouette is visible again, ideally on a punch-out zoom.

SFX: whoosh on the drop + soft thud or click on landing, the motion graphic's own sounds while it plays, and a reverse whoosh on the lift. Use it at most 1–2 times per video; for short pieces (an icon, a counter next to the face) do not drop a panel.

## Motion graphics catalog

Pick by what is being said. One strong piece per scene:

| Piece | When | How it looks |
| --- | --- | --- |
| Drop-down panel | A motion graphic needs the full frame | Panel drops from the top, the motion plays on it, it lifts and reveals the creator again |
| Text behind the subject | Hook or close keyword | The word passes behind the creator's head |
| Floating 3D icons | An app, brand, action, object, animal or emotion is named (see "Icons") | Glossy 3D icon coming out of a hand or laptop, with its name curved |
| Glass folders cascade | A list of items or categories | Folders entering one after another with their label |
| 3D glass panel | Showing a document, map or interface | Curved panel that turns and reveals the content |
| Metric plate | A record or impressive number | Glass plate with icon and a number that counts up |
| Counter | A number is said | Number in Bebas Neue with the accent color, counting up in 0.6–1 s |
| X-ray / inner layer | The body, the brain, "what's behind" | Creator's silhouette with a glowing skeleton or brain overlaid |
| Double exposure | Reinforce a concept (money, chaos, time) | Semi-transparent B-roll over the creator |
| 3D emoji or object | Humor or reaction ("no tienes ni idea") | 3D object bouncing next to the text |
| Depth background icons | Open a section or convey scale | Many objects (globes, users, folders) floating blurred in layers |
| Light trail | Transition or emphasis | Warm light stroke orbiting the creator |
| Timeline | Dates or historical sequence | Line with dots lighting up and a big year in Copse |
| Map with pin | A place | Dark map, a pin drops, a glass label appears |
| Highlighted document | A quote, study or headline | Document on a glass panel with the sentence underlined |
| Before and after | Compare | Two rounded panels side by side with labels on top (like video 3) |

## Sound design

- Background music without lyrics, at -20 dB under the voice, from the app's royalty-free library. Fast, light tracks (lo-fi, upbeat, light electronic) suit random facts.
- Voice normalized to -14 LUFS. SFX peaks between -12 and -6 dB, never above the voice.
- No commercial songs with lyrics: Instagram and TikTok mute them or cut the reach.
- **Sound everything that moves.** Every transition, zoom on a cut, motion graphic (entry, key moments and exit), icon, keyword and impact cut gets an SFX. A visual event without sound feels unfinished. The only deliberate exception is a planned silence before an impact.

### Transition and motion graphic SFX

| Event | SFX |
| --- | --- |
| Whip pan / whip zoom | Fast whoosh |
| Punch-in / punch-out zoom on a cut | Short "thump", camera click or soft whoosh |
| Slow push-in | Low riser that ends on the next impact |
| Inverted flash, glitch | Glitch burst or electric zap |
| Ink stain transition | Wet swoosh / brush |
| Light trail | Shimmer whoosh |
| Drop-down panel | Whoosh down + thud on landing; reverse whoosh on the lift |
| Icon appears | Pop, bubble, or the sound of the action (notification, click, shutter, coin) |
| Counter | Ticks while counting + ding on the final number |
| Map pin, timeline dot | Drop "plink", tick per dot |
| Glass card / folder cascade | Glass shimmer per item, slight pitch up for each one |
| Strike-through, check, cross | Marker scribble, check "ding", error "buzz" |

### Voice effects on keywords

At a few key moments, process **the creator's own voice** on the keyword so it hits harder. Apply the effect only to the keyword's syllables (split the audio), max 2–3 times per video, and mark them in the script with `[vfx: echo]` after the word.

| Voice effect | Sounds like | Use it for |
| --- | --- | --- |
| Echo / delay tail | The word repeats and fades | Hook keyword, a name or number to remember |
| Big reverb | The word fills a huge room | Revelation, twist, mystery |
| Pitch down + doubled | Deep, "epic" voice | Grave fact, record number |
| Telephone / megaphone (band-pass) | Old radio or announcement | A quote, a "they said…", an old fact |
| Low-pass / muffled | Inner thought, underwater | Aside, a secret, "lo que nadie te dice" |
| Stutter / repeat ("ca-ca-cada") | Glitchy repetition | Humor, technology, emphasis on rhythm |
| Slight distortion | Raw, intense | Shock, exaggeration |

Keep the dry voice intelligible: mix the effect so the original word is still clear, and stack it with the keyword SFX only if they do not cover each other (keyword SFX lower, -14 to -10 dB).

### Keyword SFX

Every highlighted keyword gets a sound that matches how it appears. Sync the SFX to the first frame of the keyword's entry (a riser ends exactly on it).

| Keyword treatment | SFX | Notes |
| --- | --- | --- |
| Behind the silhouette | Deep whoosh + soft low boom | The whoosh follows the word's movement behind the body |
| 3D spin | Swish / spin whoosh | Short (0.3–0.5 s); add a light shimmer if there is a light sweep |
| Typewriter | Typing clicks, one per letter + a "ding" or carriage return at the end | Keep the clicks low (-18 dB) so they do not cover the voice |
| Curved ring | Rising swoosh | Pitch goes up as the ring closes |
| Font mix / pop | Pop, bubble or soft click | The most frequent one; vary between 2–3 pop sounds so it does not tire |
| Big title (number) | Counter ticks + a bright "ding" on the final number | Ticks only while the number counts up |
| Full-screen card | Bass hit or deep boom, with 0.3–0.5 s of silence before | Cut the music under it for the duration of the card |
| Glass pieces | Glass shimmer / chime | Soft, high-pitched |

### Impact-word cut SFX

When a cut lands on an impact word (`⟂`), the cut carries a sound. Choose by the emotion of the word:

| Impact type | SFX | Visual punch |
| --- | --- | --- |
| Surprise, "no way" | Impact hit / boom + short music drop | Zoom punch to 110 % |
| Big number or record | Bass drop or cinematic hit | Flash + counter freezing on the number |
| Mystery, grave fact | Deep boom with reverb tail, or silence then hit | Cut to black or low light for 4–8 frames |
| Humor, absurd fact | Record scratch, cartoon boing or "bruh" | Freeze frame or 3D emoji |
| Revelation, twist | Riser into a hit | Inverted color flash 2–3 frames |
| Glitch / technology | Digital glitch burst | Glitch with chromatic aberration |

Rules: max one cut SFX every 4–5 s so they keep their weight; a 0.2–0.5 s silence (music ducked) before the impact word makes the hit stronger; never stack a keyword SFX and a cut SFX on the same frame: let the keyword SFX lead and the cut SFX land on the cut.

## Automation mapping (edit.json)

How each element of this style maps to the render (`automation.md`), and what stays manual:

| Style element | In edit.json | Notes |
| --- | --- | --- |
| One word at a time, white Poppins ExtraBold | `preset: "random-facts"` | Default caption style |
| Keyword 2–2.5×, accent, font change | `captions.keywords` `{"w", "treatment": "pop"}` | Default scale 2.3; `color` per keyword (coral for numbers); `font: "Copse"` for elegant words, `font: "Poppins Black"` for action words |
| Stacked pair `de / **3.000**` | `captions.pairs: [[i, j]]` | Top word stays above the keyword |
| Typewriter | keyword `treatment: "type"` | Add typing SFX per letter group + ding |
| Big title / number | keyword `treatment: "slam"` with `text`, or a Remotion counter overlay | Counter ticks + ding as SFX |
| Full-screen card | `effects` `flash` with `color: "black"`, `opacity: 1` + a title overlay PNG/Remotion, or a Remotion card | Cut the music under it (music ducks with silence) |
| Behind the silhouette, 3D spin, curved ring | Remotion piece or manual step in CapCut | Needs person cut-out / 3D: flag in "Manual steps" |
| Punch-in / punch-out / push-in / reveal | segment `zoom` / `zoom_to` | Alternate levels on every cut |
| Impact cut `⟂` | `effects` `zoom`, `flash` (white or `invert`), or `shake` on the word + `sfx` | Max one every 4–5 s |
| Icons | `overlays` with `anim: "pop"`, `w` 0.17–0.3 | Never over the face; SFX on the same word |
| Drop-down panel | `overlays` with `anim: "drop"` (panel PNG or Remotion piece) | Whoosh down + thud, reverse whoosh on lift |
| Mixed B-roll | `overlays` with `full: true` | Voice continues underneath |
| Liquid glass panels | Remotion (see `remotion.md`, section 7) | — |
| Voice effects `[vfx: …]` | Manual in CapCut / DaVinci | List them in "Manual steps" |
| Music −20 dB, voice −14 LUFS | `music.gain_db: -20`, `output.lufs: -14` | Ducking on by default |
