# Reverse-engineering framework

Eight layers, analysed in order. For each one, record what you observe, with the timestamp and the evidence (frame, transcript, measurement, metadata), then your inference. The typical ranges below describe common practice in fast-paced short-form content. They give you a point of comparison, not a rule: a slow, intimate video can work precisely because it breaks them.

## Contents

1. Hook (0–3 s)
2. Structure and retention
3. Pacing and editing
4. Visuals and effects
5. On-screen text and captions
6. Audio and sound design
7. Performance and delivery
8. Packaging and distribution
9. Why it works: synthesis

---

## 1. Hook (0–3 s)

The hook decides whether the viewer stays past the first swipe. Analyse it frame by frame with `hook_sheet.jpg` and the first words of the transcript.

**Three channels, usually working at the same time:**

- **Visual hook**: what the first frame shows. Look for movement from frame 1, an unusual image, a face very close to the camera, an object or result shown before it is explained, or a pattern break (an odd angle, a color, a mess).
- **Text hook**: the on-screen text in the first second. Look at what it promises and how long it takes to read (it should be under ~1.5 s).
- **Verbal hook**: the first sentence. Note `time_to_first_word_s`: under ~0.5 s is typical of fast hooks, and a silent visual opening is a deliberate choice.

**Hook types (name the one or ones in use):**

| Type | Pattern | Example shape |
| --- | --- | --- |
| Curiosity gap | Reveals that something exists but not what it is | "Nobody tells you this about…" |
| Result first | Shows the final result, then how to get there | Finished dish, then the recipe |
| Contrarian | Contradicts a common belief | "Stop doing X" |
| Number or list | A concrete promise of size | "3 apps that…" |
| Direct address | Calls out the target viewer | "If you have a cat, watch this" |
| Story drop-in | Starts in the middle of the action | "So I was locked out when…" |
| Visual shock or satisfying | The image alone holds attention | Slicing, transformation, a fall |
| Question | A question the viewer wants answered | "Why do flamingos…?" |
| Stakes or challenge | Something may go wrong | "If this fails I lose…" |
| POV or relatable | "POV:" or a recognizable situation | "POV: your mom finds the bill" |
| Wait for it | A promise of a later payoff | A countdown, "wait for the end" |

Also measure `cuts_in_first_3s` and `words_in_hook`. A cut or zoom inside the first second is a common way to stop the swipe.

## 2. Structure and retention

Map the video into blocks with timings (hook, setup, body, twist or payoff, close) and look for the devices that keep the viewer watching:

- **Open loops**: a question or promise opened early and closed late. Note where each one opens and where it closes.
- **Pattern interrupts**: a change every ~2–4 s (cut, zoom, B-roll, text, SFX, angle). Find long stretches without one: they are retention risks, or a deliberate contrast.
- **Payoff placement**: where the best moment is. Near the end rewards watching to completion, and right after the hook confirms the promise.
- **Escalation**: whether each block is bigger, funnier or more surprising than the last.
- **Loop**: whether the last frame or line connects back to the first, so the replay feels seamless and the video gets watched twice.
- **CTA**: whether there is one, how long it is, and whether it interrupts the payoff.
- **Comment trigger**: a question, a deliberate mistake, a divisive opinion, "part 2?".

**Common short-form structures (name the closest):** listicle, tutorial or how-to, before/after or transformation, storytime, myth vs. truth, explainer or fact, POV or skit, reaction or stitch, challenge or experiment, day-in-the-life or vlog, product demo or review, "things that…" montage, satisfying process, talking head with text, trend or meme format.

## 3. Pacing and editing

Use the metrics from `analysis.json` and the cut list:

| Metric | Fast, high-energy | Medium | Slow, intimate |
| --- | --- | --- | --- |
| Average shot length | < 1.5 s | 1.5–3 s | > 3 s |
| Cuts per minute | > 30 | 15–30 | < 15 |
| Words per second while speaking | > 3.2 | 2.5–3.2 | < 2.5 |

Then look at the following:

- **Where the cuts land**: on the beat (`cuts_on_beat_ratio` well above `cuts_on_beat_chance_ratio`), at the end of sentences, or on keywords (a cut on the impact word). Check it against the words in `timeline.md`.
- **Jump cuts**: the same framing with pauses and breaths removed. Two consecutive shots that look identical on the shots sheet mean a jump cut, usually with a small zoom change to hide it.
- **Framing changes**: wide, medium, close-up, extreme close-up. Note the alternation pattern.
- **Zoom inside shots**: compare the 1 fps cells of a long shot. A growing face means a slow push-in, and a sudden size change at a cut means a punch-in.
- **B-roll ratio**: the share of time without the speaker on screen.
- **Rhythm changes**: whether the edit accelerates towards the payoff, or slows down for the emotional moment.

## 4. Visuals and effects

For each notable visual moment, name the effect and how it was made, using `effects-catalog.md`. Also note:

- **Format and composition**: native 9:16 or adapted horizontal footage (blurred bars, split), subject placement, use of the safe zone.
- **Look**: color grade (warm, cold, desaturated, high contrast), lighting (natural window light, ring light, practical lights), camera (phone or camera, stabilized or handheld, front or rear lens).
- **Setting and props**: they say who the creator is and what the video is about without words.
- **Graphics**: icons, emojis, arrows, maps, counters, progress bars, screenshots, stickers.

When the frames are not enough to identify a fast effect, extract the moment at 10–15 fps: `ffmpeg -ss <t-0.3> -t 0.8 -i source.mp4 -vf fps=15,scale=360:-2,tile=6x2 fx.jpg`.

## 5. On-screen text and captions

- **Transcribe it exactly**, with its timestamp. The text is often the real script of the video.
- **Role**: hook title, subtitles of the voice, keywords, a counterpoint to the voice (it says something different), a list index, or a "wait for it" promise.
- **Style**: subtitles (word by word, karaoke highlight, phrases), font type (bold sans, condensed, serif, handwritten), size, colors and highlight color, outline or shadow, position (center, upper third, above the platform UI), and animation (pop, typewriter, bounce).
- **Reading time**: about 3–4 words per second is comfortable to read. Text that is shown too briefly to read is either a rewatch trigger or a mistake.

## 6. Audio and sound design

Analysed in detail in `audio-engineering.md`. In the report, summarize the voice (raw or processed, close or room sound), the music (genre, energy, BPM, trending or library), the SFX layer (which sounds, on which events), silences used for emphasis, the loudness, and the sync between audio and edit.

## 7. Performance and delivery

- **Energy and tone**: calm, intense, deadpan, excited, intimate (whispering), authoritative.
- **Eye contact and framing**: looking at the lens, looking away (POV or interview), moving towards the camera.
- **Gestures and body**: hands that illustrate, objects shown to the camera, walking and talking.
- **Persona**: expert, friend, everyman, character. Note what is the creator's personal identity and therefore not transferable.
- **Voice**: speed, pauses before the key words, emphasis.

## 8. Packaging and distribution

From `source.json` and the first frame:

- **Caption**: length, a hook in the first line, a question, keywords for search.
- **Hashtags**: how many, broad or niche, trend tags.
- **Sound**: original audio or a trend sound (`track` / `artist`). A trending sound can carry part of the reach on its own.
- **Cover or first frame**: whether it reads as a thumbnail in the profile grid.
- **Length**: compare it with the content. Short and loopable, or long and narrative.
- **Metrics** (only if available): views relative to followers, `like_to_view_ratio` and `comment_to_view_ratio`. Comments well above usual point to a comment trigger, and saves or shares point to utility or identity. Never state retention.
- **Timing and context**: a trend, a news peg, a series ("part 3"). These are usually not replicable, so say so.

## 9. Why it works: synthesis

Close with the 3–5 levers that carry the video, ranked by weight. Each lever states its layer, the evidence and why it works on the viewer (curiosity, identification, surprise, satisfaction, usefulness, humor, controversy). Then separate:

- **Replicable**: structure, hook type, edit rhythm, text system, sound design, effects.
- **Not replicable or only partly**: the creator's audience and reputation, a trend at its peak, an unrepeatable event, access to people or places.

Then write the **replication recipe**: the format as a template with timed blocks, edit rules ("cut on every keyword", "zoom-in every 2 s"), text rules, sound rules and the hook formula, written so that it works for a topic other than the original.
