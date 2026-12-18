# Sound design

People forgive an average image, not bad sound. Sounds and music come from the project's kit; this file says which **kind** goes where and how loud.

## 1. Voice

- `voice: "light"` for a correct recording (low rumble out, gentle noise reduction, compression, presence). `"strong"` for a noisy room or uneven volume. `"off"` if it is already processed: processing twice makes it dull.
- Listen for metallic or underwater artifacts with `strong`; if they appear, go back to `light` or clean the file elsewhere (DaVinci Voice Isolation, CapCut Enhance voice, Adobe Podcast). No filter removes the echo of an empty room: say so.
- Micro-fades on every cut are automatic. If a cut sounds chopped, leave 60–120 ms of air.

## 2. Music

- Without lyrics under speech, about 18–22 dB below the voice (`under_voice`: 20, measured by the render); about 14 in gaps and montages.
- Choose it for its **structure** as much as for its mood: it needs a change where the video has its twist. Use `in` to start it so the drop lands on the payoff.
- In montages without voice, cut on the beat (1 or 3); with voice, the word rules.
- Stopping the music is the strongest effect you have. Use it once.
- Nothing commercial in a rendered file: royalty-free or licensed tracks, or leave it for the platform's library.
- If the account belongs to a business or the video promotes one, the track needs a licence for commercial use, in any format. Business accounts see a smaller library, and finding a song inside an editing app does not license it.

## 3. SFX

**What moves, sounds.** A visual event without sound feels unfinished, unless the silence is planned. But they support the voice: 3–10 dB below it (`under_voice`, 6 by default). The format sets the density: dense in entertainment and random facts; in storytelling, sound only what carries the story (the turn, the B-roll ambience) and leave cuts and small captions silent on purpose.

**Sync to the hit, not to the file.** Many sounds build up before the impact. `kit.py` gives `peak_at`:

- Short sounds (pop, click): as they are. The render already advances them 30 ms.
- Whoosh, riser, reverse: `"offset": -peak_at`, so the peak coincides with the cut or word.
- Boom, hit: `"offset": -silence_before` to remove the empty start.

| Event | Kind of sound |
| --- | --- |
| Punch-in / punch-out on a cut | Short thump, camera click, soft whoosh |
| Slow push-in | Low riser that ends on the next impact |
| Whip | Fast whoosh, peak on the cut |
| Flash, reveal | Hit, shutter, shine |
| Dip to black | Low boom with tail, or silence |
| Glitch, `rgb_split`, invert | Digital burst, electric zap |
| Light entering | Soft shimmer or warm swell |
| Keyword: pop / slam / rise | Pop or bubble / hit or bass / soft swish |
| Keyword: typewriter | One click per letter (−18 dB) + a bell at the end |
| Keyword behind the subject / 3D / ring | Deep whoosh + boom / spin swish / rising swoosh |
| Full-screen card | Bass hit after 0.3–0.5 s of silence, music cut |
| Icon | Pop, or the sound of the action (notification, coin, shutter, click) |
| Counter | Ticks while it counts + a bell on the final number |
| Drop-down panel | Whoosh down + thud on landing; reverse whoosh on the lift |
| Map pin, timeline dot | Drop, one tick per dot |
| Card cascade, glass | Shimmer per item, with the pitch rising |
| Check / cross / underline | Bell / buzz / marker |

**Impact word that closes a cut** (`⟂` in scripts): choose by emotion.

| Emotion | Sound | Image |
| --- | --- | --- |
| Surprise | Hit + short music drop | Zoom pulse |
| Big number | Bass drop, cinematic hit | Flash, the counter stops |
| Mystery, grave fact | Deep boom with tail, or silence and hit | Dip or darkness for 4–8 frames |
| Humor | Record scratch, boing | Freeze, reaction |
| Revelation | Riser into a hit | `flash` with `decay` |
| Technology | Digital burst | `rgb_split` |

- Maximum one impact every 4–5 s. 0.2–0.5 s of near-silence before it doubles its strength.
- Don't stack two strong sounds on the same frame: the keyword leads and the cut follows.
- Vary 2–3 versions of the frequent sounds, or alternate their volume, so they don't tire.
- **Ambience and Foley** (street, kitchen, the product in the hand) give more realism than any whoosh. Keep them if the footage has them.

## 4. Effects on the voice

On the syllables of one keyword, 2–3 times per video; in scripts, `[vfx: echo]`. They are made in the editor (`editing-tools.md`).

| Effect | Use |
| --- | --- |
| Echo / delay | Hook keyword, a name to remember |
| Big reverb | Revelation, mystery |
| Low pitch, doubled | Grave fact, record |
| Telephone / megaphone | A quote, "they said…", something old |
| Muffled (low-pass) | Aside, secret, inner thought |
| Stutter | Humor, technology |
| Slight distortion | Shock, exaggeration |

The original word must still be understood.

## 5. Final mix

- −14 LUFS with true peak ≤ −1 dBTP (automatic). The preview is not normalized: don't judge its loudness. When the user edits by hand, see "Final export" in `editing-tools.md`.
- Listen on a phone speaker at low volume: every word must be understood. Then with headphones for clicks and cut breaths.
- **Cue sheet** in the plan: time, event, sound, file, level. A visual event without a row is an omission or a decided silence, and it should say which.
