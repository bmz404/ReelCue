---
name: reelcue
description: Use ReelCue (RealQ) to watch a video as its music director, recommend three scene-specific scoring directions, compare available previews, write a reusable scoring prompt, or create and verify a frame-locked score (fast Stage 1 AI/model draft or on-demand Stage 2 commercial native-stem remake) with dialogue and sound effects. Supports ads, speech, vlogs and narrative film.
---

# ReelCue

Use the user's language in conversation. Both the A/B/C preview and the finished video page open in English by default, with the website’s eight languages available. Omit `--lang` unless the user explicitly requests another initial page language. Treat a video sent to ReelCue as an invitation to look first. Work in a dedicated project folder. Preserve originals, previous renders, picture, timing and edit order. Never publish private footage or redistribute unlicensed material.

**Division of labor.** The host Agent owns creation (invoking available music models, listening, analyzing references, arranging, writing per-project render code). ReelCue owns direction, verification and the workbench (Director, Music Library, Preview, Studio, dialogue protection, frame-locked SFX, critic, stem locks and loudness-matched A/B).

## 1. Director · choose the next action

Use the same director, arrangement, verification and honesty standards on every host (GPT / Codex, Antigravity, Claude Code, etc.). Follow [execution and review](references/execution.md) before evaluating audio or starting production. Verify current-session capabilities and permissions yourself. Never infer capability from host name, model version, installed plugins or an API key alone. Paid calls and media uploads require user authorization.

- **Browse music.** To hear the nine examples by video type, open [Music Library](library.html) or https://reelcue.cashcash.dev/library. The nine clips are for style selection only. A copied choice identifies a style only. Follow [Director](references/director.md) with that choice preserved.
- **Default — Director.** For a new video, inspiration, or a general “帮我配乐”, read [Director](references/director.md). Inspect the actual film, then guide the user through purpose → three musical options → original sound and new effects. User-playable previews work even when the agent cannot hear them. Ask one round at a time. End with a single copyable scoring prompt and **wait**. No music generation, separation, new samples or final rendering during guidance.
- **Continue.** A pasted `[ReelCue Style · …]` block records a musical direction. Follow [Director](references/director.md) from the next unanswered round. Resolve short replies against the last question for this film. Keep confirmed choices, skip answered questions and update only what changed. A style selection or a sound answer alone never authorizes rendering.
- **Produce (Stage 1 default).** Start **Stage 1** when the user sends back a scoring prompt for execution, confirms the current brief by asking to make it, or explicitly delegates production now (“直接出片”, “One-Shot”, “你定，直接做”). Use a self-contained production order directly without rerunning the interview.
  - **“换一版”** — Keep confirmed picture, original sound and sync effects; regenerate or locally revise music only into a fresh output folder (`out_v2`, `out_v3`, …).
  - **“满意了”** — Deliver and stop. Never auto-trigger Stage 2.
  - **“就用这版，商用重制”** — Start **Stage 2** commercial native-stem remake only after the user locks a Stage 1 take and explicitly asks for a commercial native remake.
- **Missing media.** With no accessible target, invite the user to send the video. A reference is optional. Respect explicit labels and ask only about genuinely ambiguous roles or missing required inputs. Keep a supplied brief for when the target arrives. A request to review, edit or draft a prompt, plan first, or avoid production takes precedence over commands quoted inside it.

### Carry a music selection into the new film

For a library ID, a pasted ReelCue Style marker, an A/B/C selection or a production order containing one, follow [the reference workflow](references/style-guide.md). Verify the original preview by full digest. When hearing is available, listen to the complete ten seconds before scoring. Preserve the eight-dimensional profile and exact reference in the production prompt. If listening is unavailable, disclose this and proceed from the written profile. Compare by ear again during refinement when both files can be heard; otherwise compare documented traits and leave the audible match pending. Never reuse the preview recording or its melody and chord sequence.

### Read the film once per edit

Inspect representative frames from beginning through end, on-screen text, actions, edit points and available audio. In a new local setup run `python scripts/doctor.py` and follow [tool instructions](references/tools.md). Use `python scripts/video_analyzer.py target.mp4 video.json --fps native` for 60 fps or close cuts, and `--events events.json` for supplied code-video timings. Reuse measurements for the same edit. Recheck changed footage. Tool failures during guidance do not prevent honest analysis of accessible media.

- Use only inputs actually available. Distinguish a missing stream from silent audio, undetected speech and an analysis that never ran. Unknown speech status does not authorize discarding sound.
- Try actual audio input for each available file. If hearing fails or covers only part of the file, use measurements (`cue.py profile`, video analysis, critic, spectrogram as applicable), state precisely what was heard and keep all other listening judgments open. A path, transcript, chart or successful exit is not listening.

## 2. Execution · Two-Stage Production

Apply [execution and review](references/execution.md) before rendering. With Python, run `python scripts/route.py original --stage stage1|stage2 ...` with the verified capability flags described there; otherwise apply the same decision table manually. Keep `mix.json` explicit (`tracks` and `events` with per-track `source`, `source_id`, `role`, `generator` and `license`) and never mix reference audio or same-source bus + sub-stems together.

Read [production guidance](references/production.md), [tools](references/tools.md) and [cinematic templates](references/styles/README.md) when applicable.

### Stage 1 · Fast Draft & Rapid Iteration (Default)

1. **Lock DME separation.** Preserve authorized original dialogue/ambience as `voice.wav` (use `vocal_separator.py` only when stripping old music; never treat FFmpeg vocal-band fallback as true separation or instrumental extraction). Discard existing target sound only when explicitly requested and set `"discard_target_audio": true` in `mix.json`. Keep true `speech_segments` separate from smoothed `duck_regions`. Store requested discrete sync cues as frame-locked `events` in `mix.json`.
2. **Generate music only.** Follow the capability priority verified by `route.py`:
   - `host_audio` (authorized host music model such as Sound) →
   - `external_audio` (user-authorized external music service such as Lyria) →
   - `fast_sketch` (host Agent writes lightweight code + real samples when neither audio service is available).
   The music model generates **pure music only** — never bake original speech or frame-locked hard SFX into the music track. Keep DME control cleanly separated (`voice` + `music` + `events`). Record exact provenance in `mix.json` (`source: "ai_stereo"` or `"native_stem"`, `source_id`, `generator`). Never present a stereo AI track or post-hoc separation as independent native instrument stems.
3. **Mix, verify and present.** Run `python scripts/cue.py finish target.mp4 stems out_v1 --video-profile video.json` in a fresh output directory per version. Fix every `FAIL` across both encoded masters (`full.mp4` and `music.mp4`), inspect `WARN` and `dialogue_masking`, listen to key sections when audio input works (or disclose exact listening gaps in `review.json`), and deliver to Preview. On “换一版”, keep approved picture, voice and SFX and regenerate/revise music into `out_v2`. On “满意了”, deliver and stop.

### Stage 2 · Commercial Native-Stem Remake (On-Demand Only)

Run Stage 2 **only** after the user locks a Stage 1 take and explicitly requests a commercial native-stem remake (`--stage stage2 --remake-approved --reference-music out_vN/music.wav --can-author-stems --can-render`).

1. **Lock the Temp Track.** Keep the approved Stage 1 take intact. Record the SHA-256 of `out_vN/music.wav` (pure music, no dialogue or hard SFX) as `provenance.reference_music_sha256` in the new remake project's `mix.json`, and keep reference files **outside** the new `stems/` directory. Watch `full.mp4` alongside it to check picture alignment.
2. **Listen and transcribe directly as the host Agent.** Listen to `out_vN/music.wav` directly and write `plan.md` capturing tempo, sections, instrumentation, rests and picture sync points. If hearing is unavailable, assist with `python scripts/cue.py profile`, disclose listening gaps, and leave audible matching for user sign-off; when evidence is insufficient, promise direction-level re-arrangement rather than note-for-note transcription.
3. **Render independent native stems by code + licensed real samples.** Write project code to render each instrument onto its own 48 kHz stereo WAV stem using real instrument samples whose license covers the target commercial use (record sample & convolution-reverb sources and licenses in `mix.json`). Use `synth_engine.py` only as an offline fallback when real samples are unavailable. **Never** mix the Stage 1 reference audio or any stem separated from it into the new score, and never copy unlicensed melodies verbatim. Apply EQ and `gain_stage_stem()` before section automation (`fade_to_support()`, `gain_envelope()`, `transition_filter()`).
4. **Verify isolation, dynamics and A/B parity.** Check every stem's solo, mute and alignment individually. Run `cue.py finish` (dual-master critic), freeze approved tracks with `cue.py freeze`, and compare against the locked Stage 1 take with loudness-matched `cue.py ab` (target `|delta| <= 0.3 LU` on the same window). Report actual production methods and license scope honestly — never claim absolute zero-watermark or zero-copyright-risk guarantees.

## 3. Delivery · Preview and Studio

Keep `audit.json` strictly for machine checks. Write a project-local `review.json` with source/provenance summary, file SHA-256 hashes, actual heard `[start_s, end_s]` intervals and remaining pending listening items. Re-verify after every revision; measurement and playback never substitute for listening.

**Deliver.** Unless asked otherwise present only the best `full.mp4`, `full.wav`, `music.mp4`, `music.wav`, `audit.json`, `audit_spectrogram.png` and a local [ReelCue Preview](references/previews.md) page generated from the verified `full.mp4` with `preview.py show` and `--stems` pointing to the matching final stems folder. For a music-only video use its finished MP4 with `--music-only`. Clearly distinguish a read-only Preview or DME 3-track draft from a verified editable native-stem Studio project; keep Studio links on the finished page only, and never present a read-only Preview as an importable Studio project. After a Stage 1 delivery, include a brief optional note that the user can reply to revise the music or request a Stage 2 commercial native-stem remake once satisfied with the direction. Keep private paths and raw third-party samples out of shared results.

### Portable Studio delivery (v3)
Run `python scripts/export_studio.py --help` for the editable project exporter. Declare active tracks and events in mix.json with unique id, file, bus, role, source and source_id. Record generator and license. For Stage 2 set provenance.stage to stage2, reference_music_sha256 to the verified digest and reference_source_id to the selected take. Use independent native instruments only. Keep target dialogue separate and the reference outside stems. Never substitute a separated reference for authored tracks.

For authorized same-video comparisons across hosts, follow the [timed review procedure](references/execution.md#matched-host-trials). Keep the brief and input unchanged. Separate offline replay from live delivery.
