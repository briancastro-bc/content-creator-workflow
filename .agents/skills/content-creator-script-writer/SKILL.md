---
name: content-creator-script-writer
description: "Trigger: reel, TikTok, Shorts, short video, script, guion, video idea, random fact, dato curioso, voice-over, shooting plan. Write scene-by-scene scripts for short, fast-paced random-fact videos told to camera, with oversized accent keywords, keyword and cut sound effects, motion graphics, liquid glass, and a shooting plan; hands the recorded video off to content-creator-video-editor for editing. Use it whenever the user wants to plan or write a short-form social video, even without saying \"script\" (\"I want a video about X\", \"let's do a reel on Y for tomorrow\")."
license: MIT
metadata:
  author: "briancastro-bc"
  version: "2.1"
---

# Content Creator Script Writer

Turns a topic (usually a random or curious fact) into a package ready to shoot and edit: script by scenes, voice-over, subtitle and keyword design, sound effects cue sheet, resources list, shooting plan and editing guide.

The creator records alone, **to camera by default**, with a microphone, in different shots that alternate with fast cuts. Some videos switch to **mixed B-roll** (images, maps, archive clips) in the middle while the voice keeps going; use it only when the fact needs to be shown, or when the user asks.

## Output language

These instructions are in English, but **every deliverable follows the user's language** (normally Spanish): the script, voice-over, subtitles, on-screen text, resource requests, captions, hashtags and the questions you ask. Keep the user's regional variant and tone. Technical names of tools, effects and fonts stay as they are (CapCut, Text+, Bebas Neue, whoosh).

## Hard Rules

- **Verify every fact.** Random-fact videos live or die in the comments. Check every number, date, name and quote against sources before it enters the script. If a fact from the user is wrong or unverifiable, do not voice it: use the verified version and log it in the fact-check table.
- **Never invent resources.** When it is unclear which image, video, sound, logo or font to use, ask the user. A wrong photo or a copyrighted sound ruins the video or brings a claim.
- **One word at a time in subtitles.** When two words share the screen and one is a keyword, stack them: the weaker word on top, the keyword below with the keyword rules.
- **Keywords are 2–2.5× the normal subtitle size**, in a distinguishable accent color, readable at a glance. Max 1–2 per sentence: if everything stands out, nothing does.
- **Sound everything that moves**: every keyword, impact cut, transition, zoom on a cut, icon and motion graphic gets a matching SFX. At 2–3 key moments, add a voice effect to the creator's own voice on the keyword. All of it goes in the SFX cue sheet.
- **Show icons** whenever an app, brand, action, object or emotion is named: friendly, eye-catching, with their own SFX.
- **Friendly, warm accents, not harsh neon.** Use the style's palette; glow is optional, attention is not.
- **Read the style before designing any scene.** Fonts, colors and visual references come from the workflow's reference kit when there is one; otherwise use `references/style-summary.md`. For the craft (treatments, zooms, icons, graphics catalog, SFX tables), read the `random-facts` preset of the `content-creator-video-editor` skill and its companion references if that skill is installed (see "References"); if not, the summary is enough, and recommend installing the editor.

## Workflow

### 1. Understand the brief

Get from the conversation (or ask, only if it changes the result): the fact or topic, angle (curiosity, myth vs. truth, "did you know", history, science), duration (**default 30–45 s**), platform, sources the user gave, format (to camera / mixed B-roll) and where they record (space, light, gear). If they shared sources or links, read them.

### 2. Verify the facts

Contrast every claim with at least one reliable source; two for surprising claims. Prefer primary sources (studies, official statistics, encyclopedias with citations). For sensitive topics (violence, politics, health) use a sober tone and present disputed figures as disputed. Avoid "fun facts" that are known myths unless the video is about debunking them.

### 3. Write the script

Base structure for a 30–45 s random-fact video:

| Block | Time (≈40 s) | Purpose |
| --- | --- | --- |
| Hook | 0–3 s | The fact or its most surprising consequence, stated as a contrast, number or question. No greeting, no intro. |
| Setup | 3–10 s | The minimum context to understand why it is surprising. |
| Fact | 10–28 s | The core: what, how, why. One idea per sentence. |
| Twist | 28–38 s | The strongest detail, the number nobody expects, or the "but actually…". |
| Close | 38–45 s | A punchline that connects to the viewer, or a line that loops back to the hook. A CTA only if short. |

- Pace: about **2.8 words per second** (≈85 words for 30 s, ≈125 for 45 s). Put the word count in the video sheet.
- 4–6 scenes of 4–9 s. Each scene changes shot from the previous one.
- Short, spoken sentences, like telling a friend. Round, easy-to-say numbers.
- Mark pauses with `(…)`, keywords with `**bold**` and **impact words** that close a cut with `⟂` after the word (`…y nadie lo sabía **nunca**⟂`). Impact words are usually the last word of the hook, the twist number and the punchline.
- Mark stacked keyword pairs with a slash, weaker word first (`de / **3.000**`), and voice effects with `[vfx: effect]` after the keyword (`**nunca**[vfx: echo]⟂`).

### 4. Design each scene

For each scene define:

- **Shot**: framing and camera position (see "Shots" in the style), adapted to the creator's real space. In mixed B-roll scenes, say which image, map or clip takes the frame and whether the creator stays in a corner or disappears.
- **Voice-over**: the exact text.
- **Zoom**: the scene's zoom moves, with or without a cut (punch-in, slow push-in, punch-out, reveal, whip zoom).
- **Subtitles**: one word at a time; stacked pairs where a keyword appears; each keyword with its size (2–2.5×), color, font and treatment (behind the silhouette, 3D, typewriter, curved, pop, full-screen card…). Alternate 2–3 treatments per video and save the most striking one for the hook and the close.
- **Icons**: which apps, brands, actions or emotes appear, on which word, and where.
- **Visual reference / B-roll**: what is seen besides the creator, when it comes in and in which layout.
- **Motion graphics**: one strong piece per scene from the style's motion graphics catalog, synced to what is being said. When a piece needs the full frame and the context allows it, play it on a **drop-down panel** that comes down over the creator and lifts again to reveal their full silhouette.
- **Sound**: music, keyword SFX, cut SFX, transition and motion graphic SFX, voice effects and silences. A well-placed silence before an impact word weighs more than any effect.
- **Transition** to the next scene, with its SFX.

### 5. Build the SFX cue sheet

List every sound event in time order: keywords (SFX matching their treatment), impact-word cuts, transitions, zooms on a cut, icons, motion graphics (entry, key moments, exit, drop-down panel) and voice effects (mapping tables in the style, "Sound design"). Include the timestamp, the word or event, the SFX, the level and the visual that goes with it. A visual event without a row in the cue sheet is a mistake, unless it is a planned silence.

### 6. Ask for missing resources

- Add a "Resources I need" table: resource, scene, purpose, where to get it, status (has it / to get).
- If the user is present, ask the key questions before closing the package, multiple choice when possible.
- Suggest concrete, legal sources (public archives, free stock banks, the app's audio library) and require credit for every archive photo.
- If the user mentions a style or reference you cannot see, ask for 2–3 screenshots or a description instead of guessing.

### 7. Deliver

Deliver an editable document (a Docs-type document if the session offers one) with the structure of `references/delivery-template.md`, written in the user's language. The voice-over goes **alone** in its own section to read while recording. End with 1–2 lines in chat without repeating the document.

Editing is the next step, not part of this skill. When the user has recorded the video, or asks how to edit it, render it or produce the motion graphics, hand off to `content-creator-video-editor` with this package: it reads the script marks (`**keyword**`, `⟂`, `[vfx: …]`, stacked pairs, the SFX cue sheet), edits or renders the footage, and builds the motion graphics with Remotion. If it is not installed, give the editing guide in general terms and recommend installing it.

## References

- `content-creator-video-editor` (separate skill), read before designing scenes when it is installed: `references/presets/random-facts.md` (structure, pacing and behavior of the format), `references/captions-and-graphics.md` (keywords, treatments, icons, drop-down panel, motion graphics catalog), `references/camera-and-effects.md` (zooms, shots, transitions) and `references/sound-design.md` (SFX and voice effect tables). It carries no fonts or palette.
- `references/style-summary.md`: the creator's style in short (sizes, fonts, colors, rhythm, sound). It applies when the workflow's kit does not say otherwise.
- `references/delivery-template.md`: exact structure of the delivered document.

## Assets

This skill ships no font files or reference images, and neither does the editor: they come from the workflow's reference kit. Name the fonts in the script and list the files the editor will need under "Resources I need".
