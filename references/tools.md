# Local tools

Run `python scripts/doctor.py` first in a new environment (offline by default; pass `--online` to probe remote sample hosts, `--json` for structured output). Use normal Python without `-O` so pitch and routing assertions remain active. Replace `S` below with the path to `scripts/`. Quote paths with spaces and write every revision to a fresh output directory.

## 1. Analyze footage and optional reference

```sh
python S/doctor.py
python S/video_analyzer.py target.mp4 video.json --fps native
python S/cue.py profile reference.mp4 > reference.json   # optional: non-listening fallback or BPM cross-check
```

- `video_analyzer.py` scans up to 30 fps by default; pass `--fps native` (or a number) to preserve 60 fps close-cut resolution, and `--events events.json` when a code-video project supplies exact event frames.
- Hard cuts use a short minimum spacing (~50 ms) separate from softer motion peaks (~220 ms). Weak comb-tempo fits set `free_timing_recommended: true`.
- Speech status is explicitly reported as `confirmed_no_audio_stream`, `not_run`, `failed`, `confirmed_no_speech`, or `speech_detected`. Pass `--speech` only when `faster-whisper` is installed and authorized.
- To isolate spoken dialogue from old music, prefer `python S/vocal_separator.py target.mp4 voice.wav --instrumental old_inst.wav` (BS-RoFormer via `audio-separator`; its FFmpeg fallback is vocal-band enhancement only, not real separation).

## 2. Optional remote samples and loops

```sh
python S/cue.py kits 114 bass guitar --seed <32-hex> > shortlist.json
python S/sfx_fetcher.py search "glass click" --limit 5
```

- `loop_fetcher.load_loop_locked(path, tempo_ratio=..., pitch_semitones=..., backend="auto")`:
  - Direct-decodes when `tempo_ratio == 1.0` and `pitch_semitones == 0.0` (no stretch filter);
  - When transforming, uses FFmpeg `rubberband` if available, and automatically falls back to `librosa` (`time_stretch` / `pitch_shift` with `soxr_vhq`) or FFmpeg `atempo` (tempo-only). Use `load_loop_locked_with_info()` to inspect the exact backend used.
- Always verify rights on individual Freesound or SampleRadar assets before use. Never redistribute raw third-party samples.

## 3. Unified `mix.json` routing, discrete SFX events, and stem freezing

Every full-length stem WAV must be 48 kHz stereo with exactly `N = round(duration * 48000)` finite frames. Create `mix.json` in the stems folder:

```json
{
  "fps": 60,
  "bpm": 120,
  "t0_s": 0.0,
  "speech": [{"start": 2.0, "end": 5.2}],
  "duck_db": -8.5,
  "lufs": -14.3,
  "ceiling": -1.35,
  "events": [
    {
      "id": "logo_chime",
      "file": "assets/logo_chime.wav",
      "bus": "fx",
      "frame": 840,
      "fps": 60,
      "peak_offset_s": 0.005,
      "gain_db": -2.0
    }
  ]
}
```

- **Auto-routing**: `voice.wav`/`vocals.wav` -> `voice` bus; `fx.wav`/`sfx.wav` or `fx_*.wav`/`sfx_*.wav`/`cue_*.wav` -> `fx` bus; `music.wav` or sub-stems (`drums.wav`, `bass.wav`, `pad.wav`, `pluck.wav`, etc.) -> `music` bus.
- **Ambiguity guard**: Never place both `music.wav` and music sub-stems (or both `fx.wav` and `fx_*.wav`) in the same folder without an explicit `"tracks"` list in `mix.json`; `cue.py` will refuse to double-sum and list the conflicting files.
- **Editable events**: Discrete SFX listed under `"events"` can be moved independently (e.g. changing `"frame": 840` to `852` shifts that cue by +12 frames = +200 ms = +9,600 samples at 48 kHz) without touching locked music stems. If SFX are baked into a single `fx.wav`, individual hits cannot be moved automatically.
- **Target audio guard**: If the video has audio and no `voice` stem exists, `finish` fails unless `"discard_target_audio": true` is explicitly set.

## 4. Pure-code sound engine (`synth_engine.py`)

For deterministic pure-Python synthesis (zero extra dependencies beyond `numpy` + `scipy`), import `synth_engine`:

```python
import numpy as np
import synth_engine as se

buf = np.zeros((48000 * 6, 2), dtype=np.float64)
se.render_phrase(
    buf, [(0, "D2", 0.9, 0.85), (1, "F2", 0.9, 0.8)],
    bpm=120.0, t0_s=0.0, instrument_fn=se.synth_bass, swing=0.08, seed=7,
)
whoosh, peak_offset_s = se.foley_whoosh(dur_s=0.45, peak_frac=0.62, seed=23)
ir = se.make_room_ir(rt60_s=0.55, seed=101)
buf = se.send_room(se.tempo_delay(buf, bpm=120.0, division=0.5), ir=ir, wet_db=-14.0)
```

Available primitives: `synth_bass`, `synth_pluck`, `synth_pad`, `foley_click`, `foley_impact`, `foley_whoosh`, plus low-level `polyblep_osc`, `svf_filter`, `adsr_env`, `make_room_ir`, `send_room`, `tempo_delay`, and seeded `render_phrase`.

## 5. Freeze, audition, loudness-matched A/B, finish, and Remotion / NLE export

```sh
# 1) Render baseline into a fresh output directory and freeze approved rhythm stems
python S/cue.py finish target.mp4 stems out_v1 --video-profile video.json --freeze drums,bass > qc_v1.json

# 2) Or lock stems explicitly before revising
python S/cue.py freeze stems --tracks drums,bass --baseline-out out_v1

# 3) Fast DAW-style slice audition (shared mix pipeline, solo/mute, or exact master slice)
python S/cue.py audition stems --from 12.0 --to 16.5 --only drums,bass --out preview_rhythm.wav
python S/cue.py audition stems --from 12.0 --to 16.5 --video target.mp4 --out preview_sync.mp4
python S/cue.py audition stems --from 12.0 --to 16.5 --mastered-from out_v1/full.wav --out exact_slice.wav

# 4) Gain-only loudness-matched A/B comparison (no beep, exact boundaries, optional --split)
python S/cue.py ab out_v1/full.wav out_v2/full.wav --from 12.0 --to 16.5 --split --out compare_ab.wav

# 5) Render revision + export Remotion (`@remotion/media`) + NLE 0-frame stems
python S/cue.py finish target.mp4 stems out_v2 --video-profile video.json --remotion --export-stems > qc_v2.json
python S/cue.py finish target.mp4 stems out_v2_edit --remotion --remotion-mode editable-stems --remotion-fps 30000/1001 --remotion-start-frame 30
```

- `finish` writes `music.wav`, `music.mp4`, `full.wav`, `full.mp4`, `audit.json`, and `audit_spectrogram.png`, and never overwrites an existing output directory (`exist_ok=False`).
- `--remotion` generates `remotion/reelcue-manifest.json`, `remotion/ReelCueAudio.tsx` (using `@remotion/media`), and `remotion/public/reelcue/*.wav`. Default `--remotion-mode mastered` outputs a single mastered track (already ducked & calibrated) and flags `muteOriginalVideoAudio` to prevent double playback; `--remotion-mode editable-stems` outputs un-ducked unmastered stems + discrete event WAVs and applies `duckCurve` once in Remotion.
- `--export-stems` writes 0-frame-aligned 48 kHz 24-bit WAV stems + `README_IMPORT.txt` into `stems_nle/` for Premiere / DaVinci Resolve / CapCut.
- `audio_critic.py` can also be invoked standalone: `python S/audio_critic.py out_v1/full.wav --encoded-mp4 out_v1/full.mp4 --mix-json stems/mix.json --video-profile video.json --out-png audit.png`.
- Check encoded streams cleanly with `ffmpeg -v error -i out_v1/full.mp4 -f null -`.

## 6. Optional cross-project duplicate ledger

For teams managing multiple campaigns who want exact-match hash tracking across projects, `scripts/ledger.py` remains available:

```sh
python S/ledger.py history.sqlite manifest.json
python S/ledger.py history.sqlite manifest.json --commit
```

This ledger is optional for single-project work and stores hashes only.
