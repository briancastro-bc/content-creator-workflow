# Audio engineering: read, decompose, replicate

Sound often weighs more than the image in short-form video: viewers forgive a mediocre picture, not bad audio, and many watch with sound on precisely because of the trend sound. Analyse the audio as a mix of layers, measure what you can, and give replication steps the user can follow in their editor.

## Contents

1. Reading the measurements
2. Decomposing the mix into layers
3. SFX vocabulary
4. Voice chain
5. Music: choice, ducking and beat sync
6. Loudness and delivery
7. Replicating in CapCut and DaVinci Resolve
8. SFX cue sheet format

---

## 1. Reading the measurements

| Field (`analysis.json`) | What it tells you | How to read it |
| --- | --- | --- |
| `loudness.integrated_lufs` | Average perceived loudness of the whole video | Most polished short-form content sits around −14 to −9 LUFS. Much lower (−20 or below) suggests no mastering; the platform may turn it up, and with it the noise. |
| `loudness.loudness_range_lu` | Variation between quiet and loud parts | Under ~6 LU: compressed and constant (typical talking head with music). Over ~10 LU: deliberate dynamics (silences, drops, whispered parts). |
| `loudness.true_peak_dbfs` | The highest peak | Above about −1 dBTP, it may distort after the platform re-encodes it. |
| `loudness.momentary_lufs_curve` | Loudness every 0.5 s | Look for jumps (a drop, an impact, music coming in) and dips (silence before a punchline). Line them up with the cuts. |
| `silences` | Gaps below −35 dB | In a talking head without music, silences show the pauses that were *not* cut. Very few silences = tight jump cuts or a continuous music bed. Silence right before a keyword = deliberate emphasis. |
| `music.tempo_bpm_estimate` | Estimated tempo | Reliable when the music dominates; an estimate when the voice is on top. Confirm by counting beats over several seconds of the timeline. |
| `music.cuts_on_beat_ratio` vs `cuts_on_beat_chance_ratio` | Whether the edit follows the music | A ratio clearly above chance (e.g. 0.8 vs 0.4) = beat-synced editing. Close to chance = the edit follows the voice, not the music. |
| `music.strong_transients` | Sharp attacks | Candidates for SFX (impacts, pops, whooshes) or plosives in the voice. Check each one against the timeline: a transient on a cut, a zoom or a keyword without a word starting there is very likely an SFX. |

If the user cannot install librosa, rely on the loudness curve and the silences, and say that the tempo and transients were not measured.

## 2. Decomposing the mix into layers

Describe each layer present, with evidence:

1. **Voice**: who speaks (creator, voice-over, AI voice/TTS, interview). Close and dry (lavalier or a phone close to the mouth) or roomy (reverberant). Processed or raw. Whisper does not tell you the timbre: infer it from the context and say that it is an inference, unless you can watch the video with sound.
2. **Music bed**: present or not; genre and energy; constant or with changes (a drop on the payoff, music that stops for the punchline). Original or trend sound (`track` / `artist` in `source.json`).
3. **SFX**: which sounds and on which events (cuts, keywords, text, transitions, graphics). Use the vocabulary below.
4. **Ambience and Foley**: real sound of the place or of the action (keyboard, cooking, steps). In "satisfying" content, Foley is often the main attraction and is recorded close.
5. **Silence**: where the mix drops to almost nothing, and what follows it.

A layer you cannot confirm from evidence goes in as "probable", with the reason.

## 3. SFX vocabulary

| SFX | Typical use | Visual pair |
| --- | --- | --- |
| Whoosh / swoosh | Transitions, text or objects entering | Whip pan, slide-in |
| Riser | Build-up before a reveal (0.5–2 s) | Slow push-in, countdown |
| Impact / boom / hit | The reveal, the key number, the punchline | Punch-in, shake, flash |
| Sub drop | A heavy, dramatic beat | Freeze frame, black screen |
| Pop / bubble | Icons, emojis, small text | Pop-in animation |
| Click / tick | UI, counters, lists | Screenshots, number changes |
| Ding / chime | A correct answer, an idea | Check icon, light bulb |
| Typing | Typewriter text | Write-on text |
| Camera shutter / flash | Photo, snapshot | White flash |
| Record scratch / rewind | "Wait, what?", going back | Freeze, reverse |
| Cash register / coins | Money, prices | Price tags, counters |
| Wrong buzzer / error | A myth, a mistake | Red cross |
| Meme sounds (vine boom, bruh…) | Humour, irony | Zoom on a face |
| Glitch / digital noise | Tech, error | Glitch effect |

Rule of thumb in fast-paced content: every visual event gets a sound, and SFX sit 3–6 dB under the voice so that they never cover a word.

## 4. Voice chain

When the voice sounds "produced" (present, even, no harsh S), it usually went through this chain, in this order:

1. **Noise reduction** (light, so that it does not sound underwater).
2. **High-pass filter** at 70–100 Hz (removes rumble and handling noise).
3. **Subtractive EQ**: −2 to −4 dB around 200–400 Hz if it sounds boxy.
4. **Compression**: ratio 3:1–4:1, 3–6 dB of gain reduction, medium attack, fast release. This is what makes the voice "in your face".
5. **Presence EQ**: +2 to +4 dB around 3–5 kHz for intelligibility on phone speakers.
6. **De-esser** around 5–8 kHz if the S sounds harsh after the presence boost.
7. **Limiter** at the end, ceiling −1 dBTP.

**Voice effects** in short-form content (short and on purpose, on 1–3 words): echo or delay throw on a keyword, pitch up or down (comedy), telephone or radio filter (a quote, a "flashback"), robot (tech), big reverb (drama), slowed + low pitch (the "deep voice" meme).

## 5. Music: choice, ducking and beat sync

- **Choice**: match the energy to the edit (fast cuts → percussive music, 100–130 BPM is common; emotional stories → slow piano or ambient). A trend sound gives reach, but **only use it from the platform's own library**, and remember that business accounts have a restricted, commercial-only library. Outside the platforms (YouTube, ads), use royalty-free music with a licence.
- **Level and ducking**: the music sits 12–20 dB under the voice while someone speaks and rises in the gaps. Duck with automation or sidechain, not with a constant low level, so that the music still has energy between sentences.
- **Music as structure**: the drop on the payoff, a full stop of the music for the punchline, a change of track when the video changes block.
- **Beat sync**: mark the beats (CapCut Auto beat, DaVinci markers on the waveform peaks) and put the cuts, the punch-ins and the text appearances on them. Not every cut needs to be on the beat: the strongest moments do.

## 6. Loudness and delivery

The platforms normalize or re-encode the audio. YouTube normalizes towards about −14 LUFS; TikTok and Instagram do not publish an official target, and creators commonly deliver between −14 and −10 LUFS. Practical guidance for the user:

- Master the final mix around **−14 to −11 LUFS integrated** with a **true peak at or below −1 dBTP**.
- Check it with a meter (DaVinci Fairlight's Loudness meter; in CapCut, compare by ear with references and avoid red peaks).
- Phone speakers do not reproduce bass: check the mix on a phone. The voice must be understood on the phone's speaker at low volume.

## 7. Replicating in CapCut and DaVinci Resolve

**CapCut**

- Voice: Audio → Enhance voice / Reduce noise; Voice effects and Voice filters for the effects; Volume with keyframes for manual ducking.
- Music: Audio → Sounds / Music library; Beats → Auto beat (or mark by hand) to align cuts; Fade in/out.
- SFX: Audio → Sound effects (search by name: whoosh, pop, boom…). Place each SFX 1–2 frames *before* the visual event so that it is perceived as in sync.
- Loudness: CapCut desktop has Normalize loudness on audio clips; use it on the voice and adjust the music under it.

**DaVinci Resolve (Fairlight page)**

- Voice: Voice Isolation *(Studio)* or Noise Reduction; EQ and Dynamics on the track (high-pass, compressor, de-esser); Dialogue Leveler.
- Ducking: Dynamics → Compressor on the music track with a sidechain from the voice track (Sidechain → the voice bus), or volume automation.
- Loudness: Loudness meter on the main bus, Limiter on the bus at −1 dBTP; Deliver → Audio → Normalize audio levels (target −14 LUFS) when exporting.
- SFX: an SFX track (or several) below the voice; the Fairlight Sound Library for a local library.

## 8. SFX cue sheet format

Every concept and every replication recipe includes a cue sheet in time order. A visual event without a row is a mistake, unless it is a planned silence.

| Time | Event (word / visual) | Sound | Level vs voice | Notes |
| --- | --- | --- | --- | --- |
| 00:00.0 | Hook text enters | Whoosh (short) | −6 dB | 1 frame before the text |
| 00:01.8 | "**never**" + punch-in | Impact | −4 dB | Silence of 0.3 s before |
| 00:04.2 | Cut to B-roll | Swoosh | −8 dB | |
| … | | | | |
| — | Music bed | [genre / BPM / source] | −16 dB under voice | Duck while speaking; drop at the payoff |
