---
name: reelcue
description: Use ReelCue (also called RealQ) to compose original frame-locked music for a video, match the feel of an optional reference, synchronize editable sound effects, preserve dialogue, freeze approved stems across revisions, and run 4-tier acoustic verification.
---

# ReelCue

## First contact

Read the current request and prior context. Default to English when no language preference is evident; otherwise use the user's language throughout. When invoked without footage, send this invitation and wait:

> Send me the video you want to score. I'll write music to fit the edit, add effects to key actions, and keep the dialogue.
>
> **Have a sound in mind?** Send the reference video or link first, then your footage. You can copy this line:
>
> The first video is my music reference. The second is my footage. Write an original score in that style for the second video, add sound effects, and keep the dialogue.
>
> **No reference?** Send your footage on its own. You can add a few words about the mood, such as "playful but understated."

Start when inputs are clear. Labels take precedence over order. Ask only about unresolved roles. With an explicit target alone, skip reference comparisons. Work in a dedicated project directory and never overwrite originals or approved baseline renders.

---

## Capability-by-Actual-Input Rule

Do **not** assume fixed model or IDE capabilities. Choose your workflow strictly from the media modalities actually available in this turn:
- **When you receive actual audio/video playback**: Listen directly to the reference, target dialogue, audition slices, and final render. Treat machine checks (`audio_critic.py`) as physical meters (true peak, LUFS, phase correlation, lock hashes), never as a replacement for listening.
- **When audio playback is unavailable**: Use `cue.py profile`, `video_analyzer.py`, and `audio_critic.py` (4-tier JSON + `audit_spectrogram.png`) to guide iteration, and state clearly that audio was verified via metrics/visual inspection only.
- **Provenance discipline**: Receiving a file path, transcript, spectrogram, or zero exit code does **not** prove listening. Record machine checks, heard audio slices (file hash + `[start_s, end_s]`), A/V sync checks, and user confirmation separately.

---

## Workflow

Read [tool instructions](references/tools.md) and [production guidance](references/production.md). Run `python scripts/doctor.py` if setting up a new environment. Keep picture, duration, frame rate, and edit order intact by default. Never invoke external generative music APIs unless explicitly requested.

### 1. Inspect Picture, Audio & Timing

1. **Understand the film first**: Inspect frames and (when available) listen directly to existing dialogue/sound. Note on-screen actions, emotional turns, and **Listening Windows** (pauses where speech drops out and viewers focus on the music).
2. **Preserve dialogue cleanly**:
   - Inspect all target streams via `ffprobe`. Prefer clean production stems when available.
   - To remove old background music while keeping speech, prefer `scripts/vocal_separator.py` (BS-RoFormer via `audio-separator`) and check the output for bleed, missing words, and timing shift. Note that its FFmpeg fallback is vocal-band enhancement only, not true separation.
   - If the target has audio and no voice stem is kept, do not discard it without explicit authorization (`"discard_target_audio": true` in `mix.json`).
3. **Measure exact visual events**:
   - When an edit comes from a code-video project (e.g. Remotion), prefer explicit frame event markers (`--events events.json`).
   - Otherwise run `scripts/video_analyzer.py` (`--fps native` when verifying close cuts or 60 fps transitions). If comb-tempo fitting reports `free_timing_recommended: true`, allow free timing rather than forcing a fake BPM.
   - Treat speech status explicitly (`not_run` / `failed` / `confirmed_no_speech` / `speech_detected`). Never claim automatic dialogue ducking ran when speech intervals are unknown.

### 2. Cinematic Templates & Cue Plan

Before choosing instrumentation, apply [cinematic template routing](references/styles/README.md) when a composer, cinematic technique, or narrative film intent applies.

Write a concise `plan.md` covering:
- Key, harmonic motion, tempo (or free timing), instrumental roles, and section arc;
- Key visual cues, noting whether each aligns to **sound onset**, **perceived peak**, or **free phrasing**;
- Discrete editable SFX cues stored as `events` in `mix.json` (by `frame` + `fps` or `time_s`), so future picture edits (e.g. shifting a logo by +12 frames) move only the bound cue without touching approved music.

### 3. Choose Sound Sources by Role & Compose Modularly

Mix approaches freely by musical role instead of forcing one source on every track:
- **Code-driven synthesis**: Preferred for UI ticks/clicks, whooshes, sub impacts, electronic pulses, synthetic bass, short plucks, and swells — instant iteration, exact frame sync, zero redistribution issues.
- **Multi-velocity CC0 acoustic samples**: Preferred for realistic piano (`Osiris_Piano`), cello (`bigcat.cello`), upright bass (`sneakybass`), percussion/mallets (`VCSL`), and staccato brass (`VSCO-2-CE`). Use `arrange.shift_to_note()` with `VERIFIED_CC0_OCTAVE_OFFSETS` (do **not** apply `library_name` again if `src_note` was already measured via `librosa.yin`). Keep shifts within `±4 st` by default; pass `allowed_pitch_classes=None` for intentional modulations or chromatic passing tones.
- **Licensed human performances & real-world foley**: Use `scripts/loop_fetcher.py` (auto-falls back from FFmpeg `rubberband` to `librosa`/`soxr_vhq`) or `scripts/sfx_fetcher.py` (CC0 Freesound) when complex real playing (funk guitar strumming, expressive sax slides) or authentic environmental sound is needed. Verify individual licenses before use.

Keep stems modular (`drums.wav`, `bass.wav`, `pad.wav`, `voice.wav`, plus discrete `events` in `mix.json`). Avoid accidental dead cuts mid-song; intentional musical pauses and handoffs are welcome—verify clean fades, de-click edges, and natural room tails.

### 4. Freeze Approved Stems & Iterate with Targeted Audition

1. **Unified routing via `mix.json`**: Standard filenames auto-route into `music`, `fx`, and `voice` buses. Never keep both a baked `music.wav` and music sub-stems in the same folder without explicit `tracks` in `mix.json`.
2. **Freeze approved baselines**: After a version's rhythm/music is approved, lock it with `cue.py freeze <folder> --tracks drums,bass` (or `finish --freeze ...`) and render every revision into a **new** output directory so the previous working baseline is preserved. Subsequent runs verify both frozen source SHA256 hashes and the pre-duck music bus hash.
3. **Choose audition length by question**:
   - Transients / UI sync: 1–2 s slice;
   - Groove / dialogue masking / transitions: 4–8 s slice with context;
   - Final sign-off: full rendered mix.
4. **Use `cue.py audition` and `cue.py ab`**:
   - Re-listening to a finished mix: `cue.py audition ... --mastered-from out/full.wav` (exact sample slice);
   - Checking a local fix or A/V sync: `cue.py audition ... --only/--mute` or `--video target.mp4 --out slice.mp4`;
   - Comparing before vs after without loudness bias: `cue.py ab old.wav new.wav --from ... --to ... --out compare.wav` (gain-only EBU R128 matching, no beep by default, explicit time boundaries, optional `--split`).

### 5. Mix, 4-Tier Audit & Honest Delivery

Run `python scripts/cue.py finish target.mp4 stems out_v1` (with `--video-profile video.json` when available). It mixes via the shared routing pipeline, calibrates loudness and 4x true peak (`studio_mixer.py`), muxes lossless video (`-c:v copy`), and runs `scripts/audio_critic.py`:
- **`FAIL` (Hard Block)**: Must fix before delivery (decode error, NaN/Inf, silent score, duration mismatch, encoded true peak above ceiling, or mutated frozen stem).
- **`WARN` (Review Recommended)**: Audition the flagged timestamps (sustained negative stereo correlation + mono fold loss, post-duck `music + fx` masking dialogue, sustained L/R imbalance, flat-top clip runs, large LUFS drift).
- **`INFO` (Diagnostic Clues)**: Low-mid density, interior silence gaps, RMS jumps, beat-indexed chroma clashes — evaluate against your score, dialogue, and intentional pauses.
- **`UNAVAILABLE`**: Explicitly reports skipped/unmeasurable checks; never treated as `PASS`.

Deliver `full.mp4`, `full.wav`, `music.mp4`, `music.wav`, and `audit.json` / `audit_spectrogram.png`, along with a concise note stating:
1. Retained audio and sample sources/licenses;
2. Machine audit summary (including any `WARN` or `UNAVAILABLE` items);
3. Exact listening & A/V sync scope actually performed (file hashes + time ranges) vs what remains for user sign-off.

Never commit private paths, personal history, raw third-party samples, or unauthorized footage to public repositories.
