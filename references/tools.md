# Local tools

Run `python scripts/doctor.py` first in a new environment (offline by default; pass `--online` to probe remote sample hosts, `--json` for structured output). Use normal Python without `-O` so pitch and routing assertions remain active. Replace `S` below with the path to `scripts/`. Quote paths with spaces and write every revision to a fresh output directory.

Use the [job and review table](execution.md) to select the permitted workflow. `doctor.py` checks dependencies only. `route.py` reads the current session’s declared capabilities and checks reported listening against each file. Neither tool can hear audio on behalf of an agent.

## 1. Analyze footage and optional reference

```sh
python S/doctor.py
python S/video_analyzer.py target.mp4 video.json --fps native
python S/cue.py profile reference.mp4 > reference.json   # optional: non-listening fallback or BPM cross-check
```

- `video_analyzer.py` scans up to 30 fps by default; pass `--fps native` (or a number) to preserve 60 fps close-cut resolution, and `--events events.json` when a code-video project supplies exact event frames.
- Hard cuts use a short minimum spacing (~50 ms) separate from softer motion peaks (~220 ms). Weak comb-tempo fits set `free_timing_recommended: true`.
- Speech status is explicitly reported as `confirmed_no_audio_stream`, `not_run`, `failed`, `confirmed_no_speech`, or `speech_detected`. Pass `--speech` only when `faster-whisper` is installed and authorized.
- To isolate spoken dialogue from old music, prefer `python S/vocal_separator.py target.mp4 voice.wav --instrumental old_inst.wav` (BS-RoFormer via `audio-separator`). When `audio-separator` is absent, the FFmpeg fallback performs vocal-band enhancement only (`true_separation: false`) and **never** writes a fake instrumental copy to `--instrumental`.

## 1b. Two-stage capability routing (`route.py`)

```sh
# Stage 1 fast draft (host music tool or authorized external service -> DME 3-track mix)
python S/route.py original --stage stage1 --can-host-audio --can-render
python S/route.py original --stage stage1 --can-external-audio --can-render

# Stage 2 commercial native-stem remake (requires locked Stage 1 music.wav + explicit approval + native authoring)
python S/route.py original --stage stage2 --can-author-stems --can-render --remake-approved --reference-music out_v1/music.wav
```

Without `--stage`, `route.py` preserves the exact v2.8.0 contract across all five jobs (`director`, `original`, `edit`, `mix`, `review`).

## 2. Optional remote samples and loops

```sh
python S/cue.py kits 114 bass guitar --seed <32-hex> > shortlist.json
python S/sfx_fetcher.py search "glass click" --limit 5
```

- `loop_fetcher.load_loop_locked(path, tempo_ratio=..., pitch_semitones=..., backend="auto")`:
  - Direct-decodes when `tempo_ratio == 1.0` and `pitch_semitones == 0.0` (no stretch filter);
  - When transforming, uses FFmpeg `rubberband` if available, and automatically falls back to `librosa` (`time_stretch` / `pitch_shift` with `soxr_vhq`) or FFmpeg `atempo` (tempo-only). Use `load_loop_locked_with_info()` to inspect the exact backend used.
- Always verify rights on individual Freesound or SampleRadar assets before use. Never redistribute raw third-party samples.

## 3. Unified `mix.json` routing, explicit provenance, separated `speech_segments` / `duck_regions`, and stem freezing

Every full-length stem WAV must be 48 kHz stereo with exactly `N = round(duration * 48000)` finite frames. For all **new** Stage 1 and Stage 2 projects, write explicit `"tracks"`, `"events"`, and `"provenance"` in `mix.json` (legacy folders without `"tracks"` still auto-route cleanly):

```json
{
  "fps": 60,
  "bpm": 120,
  "t0_s": 0.0,
  "provenance": {
    "stage": "stage1",
    "music_route": "host_audio",
    "stem_route": "dme"
  },
  "tracks": [
    {
      "id": "voice",
      "file": "voice.wav",
      "bus": "voice",
      "gain_db": 0.0,
      "mute": false,
      "source": "original_audio",
      "source_id": "target_video_audio",
      "role": "voice",
      "generator": "original_video",
      "license": "user_original"
    },
    {
      "id": "music",
      "file": "music.wav",
      "bus": "music",
      "gain_db": 0.0,
      "mute": false,
      "source": "ai_stereo",
      "source_id": "stage1_take1",
      "role": "bus",
      "generator": "host_music_model",
      "license": "service_terms"
    }
  ],
  "speech_segments": [
    {"start": 0.30, "end": 2.95},
    {"start": 3.35, "end": 5.30}
  ],
  "duck_regions": [
    {"start": 0.0, "end": 43.65, "gain_db": -6.5}
  ],
  "music_bus_glue": {
    "enabled": false,
    "thresh_db": -20.0,
    "ratio": 2.4,
    "attack_ms": 18.0,
    "release_ms": 115.0,
    "makeup_db": 1.8
  },
  "lufs": -14.3,
  "ceiling": -1.35,
  "events": [
    {
      "id": "logo_chime",
      "file": "fx_logo_chime.wav",
      "bus": "fx",
      "frame": 12,
      "fps": 60,
      "peak_offset_s": 0.0,
      "gain_db": -3.0,
      "source": "generated_fx",
      "source_id": "fx_logo_chime_v1",
      "generator": "synth_engine",
      "license": "MIT"
    }
  ]
}
```

- **Per-track provenance & same-source collision guard**:
  - Record `source` (`ai_stereo`, `separated_local`, `native_stem`, `original_audio`, `generated_fx`), `source_id`, `role` (`bus` | `sub_stem` | `voice`), `generator` and `license` on each track and event. `cue.py` preserves all provenance metadata through routing and `finish`.
  - **Same-source guard**: If a `bus` track and `sub_stem` track(s) sharing the same `source_id` are enabled at the same time on the same bus (e.g. an AI stereo mix and its separated stems both unmuted), `resolve_routing` raises `ValueError`.
  - **Reference isolation guard**: Keep Stage 1 reference / Temp Track files **outside** `stems/`. In Stage 2, set `provenance.reference_music_sha256` to the locked `out_vN/music.wav` digest; `cue.py` rejects any active track or event whose SHA-256 matches the reference, and auto-discovery rejects `reference*.wav` / `temp_track*.wav` inside `stems/`.
- **Separated `speech_segments` vs `duck_regions` (P0)**:
  - `speech_segments`: Accurate utterance intervals used for narrative spotting, per-sentence dialogue masking QC, and contributor-stem diagnosis (`dialogue_masking_by_stem`).
  - `duck_regions`: Smoothed/merged or hand-shaped gain regions `[{"start", "end", "gain_db"}]` (optional `pre_s`, `post_s`, `smooth_s`) that drive the actual music ducking envelope without blinding per-sentence masking QC.
  - Legacy `"speech"` + `"duck_db"` remains fully supported for backwards compatibility (if `duck_regions` is omitted, ducking derives from `speech_segments` or `speech` with `duck_db`).
- **Optional `music_bus_glue`**: Off by default to avoid double-compressing already-processed stems. Enable only when raw acoustic stems have high crest factor and need gentle SSL glue before ducking.
- **Legacy auto-routing**: Projects without explicit `"tracks"` still infer `voice.wav`/`vocals.wav` -> `voice` bus; `fx.wav`/`sfx.wav` or `fx_*.wav`/`sfx_*.wav`/`cue_*.wav` -> `fx` bus; `music.wav` or sub-stems (`drums.wav`, `bass.wav`, `guitar.wav`, `keys.wav`, etc.) -> `music` bus, with filename ambiguity checks intact.
- **Target audio guard**: If the video has audio and no `voice` stem exists, `finish` fails unless `"discard_target_audio": true` is explicitly set.

## 4. Expressive synthesis (`synth_engine.py`) & smooth transitions (`arrange.py`)

### Pure-code sound engine (`synth_engine.py`)
```python
import numpy as np
import synth_engine as se

ep = se.synth_keys(["A3", "C#4", "G4", "B4"], dur_s=1.8, velocity=0.72, warmth=0.75, bell=0.25, tremolo_hz=3.8, seed=11)
shaker = se.synth_shaker(dur_s=0.12, vel=0.55, seed=3)
hat = se.synth_soft_hat(dur_s=0.09, vel=0.5, openness=0.15, seed=5)
ghost = se.synth_ghost_percussion(n_samples=48000 * 4, bpm=120.0, pattern="16th_shaker_hat", seed=7)
```
Available primitives: `synth_bass`, `synth_pluck`, `synth_pad`, `synth_keys` (warm Rhodes/EP chords & notes with bell transient and stereo tremolo), `synth_shaker`, `synth_soft_hat`, `synth_ghost_percussion`, `foley_click`, `foley_impact`, `foley_whoosh`, plus `polyblep_osc`, `svf_filter`, `adsr_env`, `make_room_ir`, `send_room`, `tempo_delay`, and `render_phrase`.

### Smooth arrangement transitions & automation (`arrange.py`)

> **Critical staging order**: Always apply EQ and `studio_mixer.gain_stage_stem()` **BEFORE** `fade_to_support()` / `gain_envelope()` / `transition_filter()`. Active-RMS auto-gain run *after* dynamic section dips will push Full Groove sections upward and undo your subtractive balance.

```python
import arrange

# Smooth breakpoint gain curve (dB, cosine or linear interpolation)
env = arrange.gain_envelope(n_samples, [(0.0, 0.0), (7.6, 0.0), (8.0, -9.0), (11.4, -9.0), (11.8, 0.0)], sr=48000)

# Step down a busy foreground stem into support/underscore cleanly
drums_shaped = arrange.fade_to_support(drums, [(7.8, 11.6, -11.0), (21.7, 23.9, -12.0)], fade_in_s=0.35, fade_out_s=0.30, sr=48000)

# Gentle low-pass convergence during underscore windows (timbral withdrawal without vanishing)
gtr_shaped = arrange.transition_filter(guitar, [(7.8, 11.6, 950.0)], transition_s=0.35, sr=48000)

# Smooth handoff crossfade between two stems & pickup placement before re-entry
bed = arrange.crossfade_stems(guitar, ep_keys, t_start_s=7.6, t_end_s=8.2, sr=48000)
arrange.place_pickup(drums, pickup_clip, target_downbeat_s=24.0, sr=48000, gain=0.85)

# Voice-lead chords smoothly from previous voicing (common-tone & minimal movement)
next_notes = arrange.voice_lead_chord(["A3", "C#4", "G4", "B4"], ["E", "G#", "D", "F#"])

# Merge tight breath gaps into smooth pump-free duck_regions
duck_regions = arrange.merge_duck_regions(speech_segments, min_gap_s=1.2, gain_db=-6.5)
```

## 5. Freeze, audition, loudness-matched A/B, finish, and Remotion / NLE export

```sh
# 1) Render baseline into a fresh output directory and freeze approved stems
python S/cue.py finish target.mp4 stems out_v1 --video-profile video.json --freeze drums,bass > qc_v1.json

# 2) Lock stems explicitly before revising
python S/cue.py freeze stems --tracks drums,bass --baseline-out out_v1

# 3) Fast DAW-style slice audition (shared mix pipeline, solo/mute, or exact master slice)
python S/cue.py audition stems --from 7.0 --to 13.0 --only drums,bass,keys --out preview_handoff.wav
python S/cue.py audition stems --from 7.0 --to 13.0 --video target.mp4 --out preview_sync.mp4
python S/cue.py audition stems --from 7.0 --to 13.0 --mastered-from out_v1/full.wav --out exact_slice.wav

# 4) Gain-only loudness-matched A/B comparison (no beep, exact boundaries, optional --split)
python S/cue.py ab out_v1/full.wav out_v2/full.wav --from 12.0 --to 24.0 --split --out compare_ab.wav

# 5) Render revision + export Remotion (`@remotion/media`) + NLE 0-frame stems
python S/cue.py finish target.mp4 stems out_v2 --video-profile video.json --remotion --export-stems > qc_v2.json
```

- `finish` writes `music.wav`, `music.mp4`, `full.wav`, `full.mp4`, `audit.json`, and `audit_spectrogram.png`, never overwrites an existing output directory (`exist_ok=False`), and verifies **both `full.mp4` AND `music.mp4`** post-encoding true peak and loudness!
- `audio_critic.py` now reports:
  - Per-master encoded verification (`full.mp4` + `music.mp4`, hard `FAIL` if either exceeds `max_true_peak_dbtp`).
  - Per-segment `dialogue_masking` with `dialogue_masking_by_stem` (identifies exact `possible_contributors` and `headroom_if_muted` so targeted revisions touch only the competing stem).
  - `ducking_pump_risk` (`WARN`/`INFO` directly analyzing the actual ducking gain curve for rapid pumping).
  - Music-bus arrangement diagnostics (`INFO`): `flat_arrangement_dynamics`, `rhythmic_competition`, `abrupt_music_dropout`, and `weak_transition` (measured on the isolated music bus so dialogue never hides sudden music dropouts!).
- Check encoded streams cleanly with `ffmpeg -v error -i out_v1/full.mp4 -f null -`.

## 6. Optional cross-project duplicate ledger

```sh
python S/ledger.py history.sqlite manifest.json
python S/ledger.py history.sqlite manifest.json --commit
```
