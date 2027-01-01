# ReelCue (v3.0.0)

ReelCue 3.0.0 is available. The source includes tests/. Rendering runs locally. Confirm tool access, media transfer permission and possible charges before using hosts or external models. Loudness-matched A/B targets a measured difference of ≤0.3 LU over the same window. Verify it for each delivery.

[简体中文](README.zh-CN.md) · [English Site](https://reelcue.cashcash.dev/) · [中文官网](https://reelcue.cashcash.dev/zh)

> **Free AI music generator built for video — works with Codex (OpenAI Sound), Claude Code, Cursor, Antigravity, Gemini CLI & Remotion.**
> Watch the edit first, compare 3 musical directions, protect original dialogue & SFX, freeze approved stems, and revise a single frame-bound cue locally without starting over.

[![Download Skill latest](https://img.shields.io/badge/Download_Free_Skill-latest-88a7c2?style=flat-square)](https://github.com/bmz404/ReelCue/releases/latest/download/ReelCue.zip)
[![Audition 9 Style Previews](https://img.shields.io/badge/Music_Library-9_Style_Previews-5d7e9e?style=flat-square)](https://reelcue.cashcash.dev/library)
[![Watch Before / After](https://img.shields.io/badge/Watch-Before_%2F_After-10b981?style=flat-square)](https://bmz404.github.io/ReelCue/?film=before-after)
[![Open in Spaces](https://huggingface.co/datasets/huggingface/badges/resolve/main/open-in-hf-spaces-sm-dark.svg)](https://huggingface.co/spaces/cashinmyhouse/ReelCue-Studio)
[![Web Studio](https://img.shields.io/badge/Visual_Workstation-ReelCue_Studio-5d7e9e?style=flat-square)](https://reelcue.cashcash.dev/studio)
[![License: MIT](https://img.shields.io/badge/Code_License-MIT-334155?style=flat-square)](LICENSE)

## Why ReelCue instead of one-shot AI music generators?

One-shot music generators (Suno, Udio, ElevenLabs Soundtracks, or raw audio prompting) output a single stereo track blind to your cuts and voiceover. ReelCue sits above your sound engine—working with **OpenAI Sound in Codex**, built-in **pure-code synthesis**, or **commercial-safe CC0 samples**—to give your AI coding agent real director control:

| Video Scoring Need | ReelCue (MIT Skill v3.0.0) | One-Shot Cloud Generators |
|---|---|---|
| **Direction before rendering** | Watches cuts & pacing first; compares **3 musical directions** or [9 style previews](https://reelcue.cashcash.dev/library) | Prompt-and-pray retries |
| **Dialogue & source SFX** | Preserves original speech & diegetic cues with auto-ducking, midrange carve & optional local BS-RoFormer | Often masks dialogue or overwrites on-screen sound |
| **Targeted revisions** | Freeze approved stems (`--freeze`), move discrete SFX by exact frames, measure A/B over the same window (target `≤0.3 LU`) | Changing 4 seconds usually means re-rolling the whole track |
| **Programmatic & NLE export** | Native [`@remotion/media`](https://reelcue.cashcash.dev/remotion-video-scoring) `<ReelCueAudio />` (zero double-ducking) + 0-frame 24-bit WAV stems | Single stereo download |
| **Privacy & pricing** | **Local rendering** · **$0 MIT Skill** (optional [$5 Early Bird Studio](https://reelcue.cashcash.dev/#pricing) one-time) | Cloud upload + monthly credits |

Guides: [Codex & OpenAI Sound Workflow](https://reelcue.cashcash.dev/codex-openai-sound-video-scoring) · [Remotion Video Scoring](https://reelcue.cashcash.dev/remotion-video-scoring) · [ReelCue vs ElevenLabs Soundtracks](https://reelcue.cashcash.dev/vs-elevenlabs-soundtracks) · [ReelCue vs Suno & Udio](https://reelcue.cashcash.dev/vs-suno)

## Try the music library

1. [Browse nine 10-second previews](https://reelcue.cashcash.dev/library) for ads, voiceover, vlogs and narrative film. For offline listening, unzip the package and open `reelcue/library.html`.
2. Select **Copy Prompt** and send it with your footage to your agent. Or start with a video and compare three suggestions. Confirm original sound and sync effects, then send back the production brief to start.
3. The Skill asks the agent to verify and listen to the selected recording, then write new music to the edit. If listening is unavailable, it must say so and use the eight included style traits. The preview recordings are for reference only.

[Latest ZIP](https://reelcue.cashcash.dev/ReelCue.zip) · [Director workflow](references/director.md) · [Style reference guide](references/style-guide.md) · [Release notes](https://github.com/bmz404/ReelCue/releases/latest)

Already have a complete brief? Request One-Shot production. After installing or updating, start a fresh session with the new SKILL.md.

## How ReelCue adapts to your agent

ReelCue checks native track creation and listening separately for each job. An agent with audio input listens to the actual clips. If a file cannot be heard, the agent uses the style profile and available measurements, then identifies the passages needing listening. Technical checks stay separate from artistic review. If a fresh multitrack score is unavailable, the agent preserves the brief and reports the limitation without substituting an earlier score or a separated mix. [Execution and review](references/execution.md)

## Hear the difference: Before / After

Click the preview to watch the 23-second **Raw Silent Code Video vs. ReelCue Frame-Locked Score + Micro-Foley** comparison (built from our public launch film `example-1.mp4`):

[<img src="examples/before-after.jpg" width="640" alt="Before and After ReelCue frame-locked video score comparison">](https://bmz404.github.io/ReelCue/?film=before-after)

> **Picture revision proof (tested locally in v2.6.0)**: Shift a discrete `logo_chime` event in `mix.json` by `+12 frames` at `60 fps` (`+200 ms` / `+9,600 samples` @ 48 kHz) while freezing `drums` and `bass` (`--freeze drums,bass`). ReelCue renders into a fresh output directory, keeps the previous baseline intact, proves via SHA-256 that both frozen source stems and the pre-duck music bus are bit-for-bit identical, and generates a gain-only A/B comparison (`cue.py ab`). Measure each revision over the same window against the `≤0.3 LU` target.

## Production tools introduced in v2.6.0

1. **Edit-Preserving Revisions & Stem Freezing (`cue.py freeze` + `mix.json` `events`)**
   - Unified single-source routing via `mix.json` (auto-routes `drums/bass/pad/fx/voice` and blocks ambiguous double-summing of `music.wav` + sub-stems).
   - Lock approved tracks with `--freeze drums,bass` (verifies source SHA-256 + pre-duck music bus SHA-256) and bind hero SFX to exact frame numbers under `events` so late picture edits move only the bound cue.
2. **DAW-Style Slice Audition & Gain-Only Loudness-Matched A/B (`cue.py audition` & `cue.py ab`)**
   - Solo/mute or video-mux any window (`--from 12 --to 16.5 --only drums,bass --video clip.mp4`), or take sample-exact slices from a finished master (`--mastered-from`).
   - Compare revisions fairly with `cue.py ab` — gain-only EBU R128 matching (lowers both targets equally if headroom is tight, no beep by default, exact JSON time boundaries, optional `--split`).
3. **4-Tier Deterministic Audio Critic (`scripts/audio_critic.py`)**
   - Separates provable **`FAIL`** hard blocks (decode/NaN/duration/encoded true peak/broken lock) from **`WARN`** review prompts (sustained negative stereo correlation + mono fold loss, post-duck `music+fx` dialogue masking, L/R imbalance), **`INFO`** artistic clues (low-mid density, pauses, beat-indexed chroma tension), and **`UNAVAILABLE`** skipped checks.
   - Renders `audit_spectrogram.png` with video hard-cut lines, speech bands, and separate RMS vs. EBU R128 LUFS reporting — never equating machine checks with listening review.
4. **Pure-Code Expressive Sound Engine (`scripts/synth_engine.py`)**
   - Zero extra dependencies (`numpy + scipy`): `synth_bass`, `synth_pluck`, `synth_pad`, and tactile `foley_click / foley_impact / foley_whoosh` + band-limited PolyBLEP, SVF filter, seeded humanized `render_phrase`, algorithmic shared room send, and tempo-synced stereo delay.
5. **Native Remotion (`@remotion/media`) & NLE Multi-Track Export (`scripts/export_remotion.py`)**
   - `cue.py finish ... --remotion --export-stems` outputs frame-aligned `reelcue-manifest.json`, ready-to-use `<ReelCueAudio />` TSX, and 0-frame 24-bit WAV `stems_nle/` for Premiere, DaVinci Resolve, and CapCut.
   - Default `mastered` mode exports a single calibrated track and sets `muteOriginalVideoAudio` to avoid double playback; explicit `--remotion-mode editable-stems` exports un-ducked stems + discrete event WAVs and applies `duckCurve` once in Remotion.
   - Verified locally via headless Remotion (`@remotion/media` v4) renders at both `60 fps` (`editable-stems`) and `30000/1001 fps` (`mastered` with non-zero `startFrameOffset: 30`).
6. **Zero-Friction Setup (`scripts/doctor.py` + `rubberband` Auto-Fallback)**
   - Offline-first `python scripts/doctor.py` diagnoses Python, FFmpeg, packages, and prints exact 1-line fixes.
   - `scripts/loop_fetcher.py` direct-decodes neutral loops and automatically falls back from FFmpeg `rubberband` to `librosa` (`soxr_vhq`) or FFmpeg `atempo` when `librubberband` isn't compiled into your FFmpeg.

## Quick start (1 minute)

Local rendering requires Python 3.10+, FFmpeg and ffprobe. On Windows run `winget install Gyan.FFmpeg` and reopen the terminal.

```sh
# Option A: Install as a skill (Claude Code / compatible agent skill managers)
npx skills add bmz404/ReelCue

# Option B: Clone directly
git clone https://github.com/bmz404/ReelCue.git reelcue
cd reelcue
python -m pip install -r requirements.txt
python scripts/doctor.py
```

Or download the self-contained package (~3.3 MB, includes 9 offline style previews): [**ReelCue.zip**](https://github.com/bmz404/ReelCue/releases/latest/download/ReelCue.zip)

Then open your project in **Claude Code, Codex, Antigravity, Cursor, Gemini CLI, or any Python + FFmpeg coding agent** and paste:

> Read `reelcue/SKILL.md` and use ReelCue to score my video.

If you have both a style reference and your own footage:

> The first video is my music reference. The second is my footage. Write an original score in that style for the second video, add editable sound effects, and keep the dialogue.

### Native Remotion usage (`@remotion/media`)

After running `python scripts/cue.py finish target.mp4 stems out_v1 --remotion`, drop the generated `ReelCueAudio.tsx` and `reelcue-manifest.json` into your Remotion `src/` (and copy `public/reelcue/` to `public/`):

```tsx
import { AbsoluteFill, staticFile } from "remotion";
import { Video } from "@remotion/media";
import { ReelCueAudio } from "./ReelCueAudio";
import manifest from "./reelcue-manifest.json";

export const MyScoredVideo = () => (
  <AbsoluteFill>
    <Video src={staticFile("video.mp4")} muted={manifest.muteOriginalVideoAudio} />
    <ReelCueAudio />
  </AbsoluteFill>
);
```

## Checking an open-source release candidate

Run `python scripts/release_candidate.py --snapshot` to test the current files in a fresh directory, including local additions. For release verification, run `python scripts/release_candidate.py` from a clean checkout. It checks the tracked files against HEAD, reconstructs the Skill from that revision and runs the offline tests there. A snapshot pass covers the working files only. The candidate excludes website assets, recordings and user data.

## Optional Visual Companion: ReelCue Studio (v3.0.0)

Want a visual multitrack DAW with 24/32-bit waveforms, 6-dial DSP (Tilt EQ, FET Compressor, Warmth, Convolution Reverb, Pan), 5 video Master presets, live 2-way Local MCP (`http://127.0.0.1:PORT/mcp`), and export?

**ReelCue Studio** (**$5 one-time** Early Bird for first 500 seats / **$19 regular**, no subscription) runs with local rendering via zero-install [Web Studio](https://reelcue.cashcash.dev/studio) + `npx reelcue-bridge@3.0.0`, or the Windows desktop app. The Windows ZIP is unsigned and updates are manual. Mac desktop v3 is deferred.

### Studio 3.0.0 and Local Bridge

[Downloads and activation](https://reelcue.cashcash.dev/download) · [Setup guide](https://reelcue.cashcash.dev/guide) · [npm](https://www.npmjs.com/package/reelcue-bridge/v/3.0.0) · [Hugging Face source](https://huggingface.co/cashinmyhouse/ReelCue) · [Privacy](https://reelcue.cashcash.dev/privacy) · [Terms and refunds](https://reelcue.cashcash.dev/terms#refunds)

Studio supports one active device at a time with transfers. Existing licenses remain valid. For Bridge, install Node.js 18+, Python 3.10+, FFmpeg and ffprobe, then start the Bridge before signing in. Replace PORT with the printed port. MCP requires a private Bearer header. Reload credentials after a restart. Keep tokens out of chats and project files. The nine-track demo uses sample material. External AI tools may receive media and charge separately.

[![ReelCue Studio multitrack workspace](https://reelcue.cashcash.dev/assets/shot-tracks.png?v=3.0.0)](https://reelcue.cashcash.dev/)

- **Homepage & Live 9-Track Demo**: https://reelcue.cashcash.dev/ ([简体中文](https://reelcue.cashcash.dev/zh))
- **Music Library (9 Style Previews)**: https://reelcue.cashcash.dev/library
- **Hugging Face Interactive Space**: https://huggingface.co/spaces/cashinmyhouse/ReelCue-Studio
- **Zero-Install Web Studio**: https://reelcue.cashcash.dev/studio
- **Codex & OpenAI Sound Scoring**: https://reelcue.cashcash.dev/codex-openai-sound-video-scoring
- **Remotion (`@remotion/media`) Export**: https://reelcue.cashcash.dev/remotion-video-scoring
- **Local MCP & Agent Setup**: https://reelcue.cashcash.dev/mcp-video-scoring
- **ReelCue vs ElevenLabs Soundtracks**: https://reelcue.cashcash.dev/vs-elevenlabs-soundtracks
- **ReelCue vs Suno & Udio**: https://reelcue.cashcash.dev/vs-suno
- **50% Lifetime Affiliate Program**: https://reelcue.cashcash.dev/affiliates

## Watch the four launch films

Visuals created with [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio); scores, sound effects, and mixes created with ReelCue.

| Watch | Film | Visuals | Audio |
|---|---|---|---|
| [<img src="examples/before-after.jpg" width="220" alt="Before and After">](https://bmz404.github.io/ReelCue/?film=before-after) | [Before / After](https://bmz404.github.io/ReelCue/?film=before-after) · 23.20 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |
| [<img src="examples/example-1.jpg" width="220" alt="Example 1">](https://bmz404.github.io/ReelCue/?film=example-1) | [Example 1](https://bmz404.github.io/ReelCue/?film=example-1) · 26.00 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |
| [<img src="examples/example-2.jpg" width="220" alt="Example 2">](https://bmz404.github.io/ReelCue/?film=example-2) | [Example 2](https://bmz404.github.io/ReelCue/?film=example-2) · 36.00 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |
| [<img src="examples/example-3.jpg" width="220" alt="Example 3">](https://bmz404.github.io/ReelCue/?film=example-3) | [Example 3](https://bmz404.github.io/ReelCue/?film=example-3) · 38.40 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |
| [<img src="examples/example-4.jpg" width="220" alt="Example 4">](https://bmz404.github.io/ReelCue/?film=example-4) | [Example 4](https://bmz404.github.io/ReelCue/?film=example-4) · 32.00 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |

Videos and thumbnails are excluded from the MIT license. See [examples/NOTICE.md](https://github.com/bmz404/ReelCue/blob/main/examples/NOTICE.md).

## Verified environment & optional tools

Locally verified on Windows 11 with Python 3.12, FFmpeg 8.1 (`rubberband`, `librosa`/`soxr_vhq`, and `atempo` backends), and Remotion v4 (`@remotion/media` headless renders at `60 fps` and `30000/1001 fps`). Other OS/agent clients follow the same standard CLI interface but have not all been individually tested.

- **Optional dialogue separation**: `scripts/vocal_separator.py` uses BS-RoFormer via `audio-separator` (GPU or CPU); if absent, its FFmpeg fallback performs vocal-band enhancement only (not full separation).
- **Optional speech timing**: `faster-whisper` (`video_analyzer.py --speech`).
- **Optional CC0 foley & loops**: `scripts/sfx_fetcher.py` (Freesound CC0 search) and `scripts/loop_fetcher.py` (SampleRadar HTTP Range).

## Documentation & Credits

- [SKILL.md](SKILL.md) — Core agent workflow and capability-by-actual-input rules
- [references/tools.md](references/tools.md) — CLI commands, `mix.json` routing, events, freezing, Remotion export
- [references/production.md](references/production.md) — Role-based sound selection, pitch/harmony checks, mixing & auditing
- [references/styles/README.md](references/styles/README.md) — Optional cinematic scoring templates (Zimmer, Hisaishi, Sakamoto, Reznor/Ross, Göransson, Richter)

### Sample sources & research credits

The nine previews each have a usage notice in their own folder. Raw third-party samples and model weights are not bundled. Verify individual file licenses before commercial release.
- **Samples & IRs**: [MusicRadar SampleRadar](https://www.musicradar.com/news/tech/free-music-samples-royalty-free-loops-hits-and-multis-to-download-sampleradar), [VSCO 2 CE](https://github.com/sgossner/VSCO-2-CE), [VCSL](https://github.com/sgossner/VCSL), [Osiris Piano](https://github.com/sfzinstruments/Osiris_Piano), [SneakyBass](https://github.com/sfzinstruments/karoryfer.sneakybass), [Bigcat Cello](https://github.com/sfzinstruments/karoryfer-bigcat.cello), [ShinyGuitar](https://github.com/sfzinstruments/karoryfer.shinyguitar), [oramics/sampled](https://github.com/oramics/sampled), [Freesound](https://freesound.org/).
- **Research references**: `jtydhr88/music-composition-skills`, `SJY051/music-composition`, `abektes/a22-soundtrack`, `iart-ai/javascript-animation-skills`, `owoevan-dev/music-skill`, `wonsukchoi/domain-experts`, `bitwize-music-studio/claude-ai-music-skills`, `calesthio/generative-media-skills`.

## Privacy, honesty & license

Media processing runs locally. Optional downloads include registered previews and external sample libraries. Machine checks (`audio_critic.py`) verify physical/statistical properties only and do not substitute for watching and listening to the final encoded video before release.

ReelCue's own code and documentation are licensed under the [MIT License](LICENSE). Third-party libraries, samples, recordings, examples (`examples/NOTICE.md`), and user footage retain their own terms.
