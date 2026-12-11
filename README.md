# ReelCue

[简体中文](README.zh-CN.md)

Give ReelCue a video whose music you like and a video of your own. It guides your AI assistant through composing a new score, timing sound effects to key actions and preserving dialogue. If you have no reference, start with your footage.

The reference guides the musical style. Your edit determines when the music builds, changes and ends. ReelCue keeps the picture, duration and frame rate intact by default. There is one entry point, with no style presets to choose or music generation account to set up.

[ Download the lightweight skill · v1.0.1 ](https://github.com/bmz404/ReelCue/releases/download/v1.0.1/ReelCue-v1.0.1.zip)

## ReelCue Studio · Paid desktop app (v2.3.3)

ReelCue Studio is a standalone visual scoring and mixing workstation for Windows and macOS (Apple Silicon & Intel). Drop in your video and an optional reference clip, generate original frame-locked multitrack stems made from real sampled instruments in 1 click, separate dialogue with cinema-grade BS-RoFormer, layer CC0 public-domain foley/SFX, mix on a full DAW timeline, or connect any AI agent (Antigravity, Claude Code, Codex, Gemini CLI) via local MCP.

[![ReelCue Studio multitrack workspace](examples/reelcue-studio.png)](https://reelcue.cashcash.dev/demo)

[Try the interactive demo](https://reelcue.cashcash.dev/demo) · [Get ReelCue Studio](https://reelcue.cashcash.dev/) · [Buyer Download](https://reelcue.cashcash.dev/download) · [Quick-Start Guide (8 Languages)](https://reelcue.cashcash.dev/guide)

## Watch the four launch films

Click a thumbnail or film title to open the player, then press Play. You can also download the original MP4 from the player. These are earlier development examples, not selectable presets or tests of the current release.

### ReelCue launch films made with [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio)

Our AI agent used the [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) skill to create the visuals for these four films. ReelCue provided the score, sound effects and mix.

| Watch | Film | Visuals | Audio |
|---|---|---|---|
| [<img src="examples/example-1.jpg" width="220" alt="Example 1">](https://bmz404.github.io/ReelCue/?film=example-1) | [Example 1](https://bmz404.github.io/ReelCue/?film=example-1) · 26.00 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |
| [<img src="examples/example-2.jpg" width="220" alt="Example 2">](https://bmz404.github.io/ReelCue/?film=example-2) | [Example 2](https://bmz404.github.io/ReelCue/?film=example-2) · 36.00 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |
| [<img src="examples/example-3.jpg" width="220" alt="Example 3">](https://bmz404.github.io/ReelCue/?film=example-3) | [Example 3](https://bmz404.github.io/ReelCue/?film=example-3) · 38.40 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |
| [<img src="examples/example-4.jpg" width="220" alt="Example 4">](https://bmz404.github.io/ReelCue/?film=example-4) | [Example 4](https://bmz404.github.io/ReelCue/?film=example-4) · 32.00 s | [CodeFilm Studio](https://github.com/WoYun520/codefilm-studio) | ReelCue |

Videos and thumbnails are outside the MIT license. See the [media notice](examples/NOTICE.md). The examples directory is optional for installation.

## Quick start

1. Unzip the package and put the entire `reelcue` folder in your project root. Back up any existing folder of the same name.
2. Open the project in an assistant that can read files, inspect video frames, write and run Python, and invoke FFmpeg. Set up the dependencies below.
3. Start a chat and paste this request.

> Read `reelcue/SKILL.md` in this project and use ReelCue to score my video.

The assistant will ask for your footage. If you already have both clips, attach them and add this line.

> The first video is my music reference. The second is my footage. Write an original score in that style for the second video, add sound effects and keep the dialogue.

You can use the same request in Antigravity, Codex, Claude Code or another assistant with the required capabilities. It names the file directly, so it does not depend on a platform-specific shortcut. Individual clients have not all been tested. Once the skill is loaded, just say “Use ReelCue to score my video.”

A reference link is fine if the assistant can access it lawfully. Otherwise, supply a local copy you have permission to use. To rescore the reference itself, say so explicitly.

## Setup

Install Python 3.10+ and [FFmpeg](https://ffmpeg.org/download.html). In an activated virtual environment, run the following from the `reelcue` directory. Use the same environment for your assistant.

```sh
python -m pip install -r requirements.txt
ffmpeg -version
ffprobe -version
python scripts/cue.py --help
```

Changing the tempo or pitch of recorded phrases requires an FFmpeg build with the `rubberband` filter. Check with `ffmpeg -filters`. Optional tools include `scripts/vocal_separator.py` (cinema-grade BS-RoFormer vocal separation via `audio-separator`, GPU-accelerated, with automatic fallback), `scripts/sfx_fetcher.py` (zero-API-key CC0-1.0 public-domain foley & cinematic SFX), [Demucs](https://github.com/facebookresearch/demucs), and [faster-whisper](https://github.com/SYSTRAN/faster-whisper) for speech timing. Optional models require separate installation and may download model weights. A clean dialogue track avoids the need for separation.

## What you get

| Files | Contents |
|---|---|
| `full.mp4`, `full.wav` | Score, effects and retained production audio |
| `music.mp4`, `music.wav` | Score only |
| Project files | Arrangement plan, cue sheet, composition script, stems, source records and checks |

Keep the project files for revisions. Try “Change only the middle lead. Keep the drums, bass and effects.” Check the untouched sections after the new mix is encoded.

## How it works

The assistant analyzes the reference and the target separately, marks important events, then writes a composition script for the new edit. It checks a short sketch, verifies sample rights and pitch, mixes the stems and reviews the encoded video. The scripts alone do not compose a song.

See [production guidance](references/production.md) for musical decisions and [tool instructions](references/tools.md) for commands, stem formats and local history.

## Skills and research credits

These projects informed development to different degrees. None is a required installation. Their manuals are not bundled.

| Source | Documented use |
|---|---|
| [jtydhr88/music-composition-skills](https://github.com/jtydhr88/music-composition-skills) | General melody guidance from mc-melody on motifs, phrasing, rests and leaps. |
| [SJY051/music-composition](https://github.com/SJY051/music-composition) | General and case-specific guidance on hooks, arrangement density and commercial scoring. |
| [abektes/a22-soundtrack](https://github.com/abektes/a22-soundtrack) | A case study cited its cue sheet method for timing musical events. |
| [iart-ai/javascript-animation-skills](https://github.com/iart-ai/javascript-animation-skills) | A case study cited its animation and soundtrack timing guidance. |
| [owoevan-dev/music-skill](https://github.com/owoevan-dev/music-skill) | Research on scene scoring, sound selection, libraries and rights. |
| [wonsukchoi/domain-experts](https://github.com/wonsukchoi/domain-experts) | Music director and composer playbook. |
| [bitwize-music-studio/claude-ai-music-skills](https://github.com/bitwize-music-studio/claude-ai-music-skills) | Mixing, mastering, loudness and delivery checks. |
| [calesthio/generative-media-skills](https://github.com/calesthio/generative-media-skills) | Mix and mastering evaluation materials. |
| [stevederico/music-maker](https://github.com/stevederico/music-maker) | Early research into external music generation. No such service is integrated in v1. |

Development records do not establish which specific methods were adopted from the last five projects. Research also included FME-24 film emotion and music features. The dataset is not bundled.

## Music and sound libraries

The package includes indexes and retrieval tools. The examples contain finished mixes. Raw sample libraries and model weights are not included. Free access, royalty-free use and open licensing have different meanings.

| Source | Use and rights |
|---|---|
| [MusicRadar / SampleRadar](https://www.musicradar.com/news/tech/free-music-samples-royalty-free-loops-hits-and-multis-to-download-sampleradar) | Development projects used Nu Disco and Funk guitar phrases, Dusty Funk stems and Afrobeat stems. Follow the provider’s royalty-free terms. Do not redistribute individual samples. |
| [VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE) | Orchestral samples, including staccato brass. |
| [VCSL](https://github.com/sgossner/VCSL) | Percussion hits including cajon, snare and rim clicks. |
| [Osiris Piano](https://github.com/sfzinstruments/Osiris_Piano) | Piano samples. |
| [SneakyBass](https://github.com/sfzinstruments/karoryfer.sneakybass), [Bigcat Cello](https://github.com/sfzinstruments/karoryfer-bigcat.cello), [ShinyGuitar](https://github.com/sfzinstruments/karoryfer.shinyguitar) | Bass, cello and guitar samples. |
| [oramics/sampled](https://github.com/oramics/sampled) | Room and plate reverb impulse responses. Terms vary by file. Check attribution for plate responses in particular. |
| [Freesound](https://freesound.org/) | CC0 search and preview support. Use in the case studies is unconfirmed. Check the individual sound page and author. |

Development records list VSCO, VCSL, Osiris and the three Karoryfer repositories as CC0. Verify the exact version and file before use. Incompetech and Looperman were researched, with no confirmed use of their tracks. Credit existing performance phrases and describe how they were adapted. Do not claim their melodies were newly written.

## Privacy and limitations

Media processing scripts run locally. Retrieving samples requires network access. The assistant’s handling of your files depends on the platform. Keep project files, source footage, caches and history private. The cross-project duplicate check stores hashes only.

Tempo and cut estimates are provisional. Links can expire, separated speech can contain artifacts, and exact-match checks cannot rule out musical similarity. If the assistant cannot hear the audio, the mix remains pending listening review. Watch and listen to the full result and verify source rights before release.

## License

ReelCue’s own code and documentation use the [MIT License](LICENSE). Third-party projects, indexed assets, recordings, models, dependencies and user footage retain their own terms. MIT grants no rights to those resources.
