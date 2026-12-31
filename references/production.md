# Production & Music Direction Guidance

## 1. Direct Before Composing: Attention Protagonist & Spotting

Never tile full-band loops from `0.0s` to the end. Decide **per section** who owns the viewer's attention:
- Voiceover / dialogue / narration
- Key numbers, contrasts, or punchlines
- Visual motion / product UI choreography
- Authentic original SFX / ambience
- The music itself (hooks, payoffs, dialogue-free stretches)
- Deliberate quiet

For each meaningful beat in `plan.md`, answer five short questions:
1. **What should the viewer notice right now?**
2. **What emotion or subtext is carried?**
3. **Which musical elements stay?**
4. **Which step back or soften?**
5. **How does the music transition into the next state?**

For each section record the time range, the lead, the layer that yields, the cue for a change and the intended space. Specify the sound that stops or thins out, the return point and the reason. Mark deliberate continuity when a beat needs no change. Check those choices at the same timestamps on each host and flag anything that still needs listening.

Never force a fixed number of pauses or layer switches — steady groove is a valid choice when continuity serves the edit.

---

## 2. Dialogue-Aware Arrangement (Keep the Style Alive)

When speech leads a section:
- **Speech is the lead rhythm.** Support the speaker's phrasing instead of competing with it.
- **Do not neuter the genre**: Never globally ban 16th notes, syncopation, fills, or melodies (Funk, Disco, Hip-Hop, Pop need them). Judge whether a specific foreground layer crowds the current line.
- **Avoid stacked foreground claims**: Don't run busy fills + chattering rhythm guitar + lead riff + dense keys all at once beneath dense narration.
- **Breathe even without long speech gaps**: Continuous narration often has only `0.2–0.5s` breaths. Create space through **subtractive arrangement** on key numbers, contrasts, and punchlines — not by pumping a ducking compressor up and down on every breath.

### Conflict Resolution Priority
When music competes with dialogue, resolve in this order:
1. **Arrangement subtraction** (step busy foreground stems down)
2. **Competing stem fix** (pinpoint via ear + `dialogue_masking_by_stem`)
3. **Rhythmic placement** (tuck hits/fills into phrasing gaps)
4. **Local gain / filter shaping** (`arrange.fade_to_support`, `gain_envelope`, `transition_filter`)
5. **Light targeted EQ** (`-1.5 to -2.5 dB`, never a `-6 dB` midrange canyon)
6. **Steady bus ducking** (pump-free `duck_regions`)
7. **Master limiting** (true-peak protection only)

Create real dynamics across **arrangement, rhythm, timbre, harmony, and space** — not just RMS volume swings.

---

## 3. Musical Continuity, Four States & Transitions

Dropping drums alone sounds broken — always design **both the withdrawal and the return**.

| State | Role & Texture |
|---|---|
| **Full Groove** | Full rhythm section and primary arrangement for hooks, reveals, payoffs, and music-led stretches. |
| **Support** | Trimmed foreground chatter while keeping warm groove, pulse, and harmonic anchor under speech. |
| **Underscore** | Minimal, warm, continuous bed (sustained chords, subtle pulse/shaker, or room tail) for key numbers, deadpan beats, or dense info. |
| **Intentional Silence** | True silence reserved for moments with genuine dramatic/comedic payoff — never routine dialogue ducking. |

### Transition Toolkit
- **Subtractive Transition**: Stagger exits cleanly (`guitar exits -> organ simplifies -> drums soften -> bass + warm keys carry`).
- **Instrumental Handoff**: As a busy stem steps back, a genre-appropriate counterpart (warm keys, soft pad, strings, muted synth) catches its register/harmony.
- **Harmonic Carry**: Hold warm chords or common-tone voicings underneath speech for continuity.
- **Ghost Groove**: Soften main kit hits while keeping subtle timekeeping (`synth_shaker`, `synth_soft_hat`, `synth_ghost_percussion`).
- **Pickup & Re-entry**: Lead back into full band with a brief fill, anacrusis, chord anticipation, or filter bloom.
- **Stop-Time with Tail**: Halt obvious rhythmic drive on a narrative beat while letting chord resonance and room ambience ring naturally.
- **Controlled Silence**: Verify clean pre-silence decay, exact silent span, and an earned re-entry.

### Anti-Patterns to Avoid
- Cutting the entire band to zero on the same millisecond without setup or tail.
- Leaving only a sub-100 Hz bass stem (disappears on phone/laptop speakers and sounds like an accidental dropout).
- Slamming straight from minimal underscore to 100% full band on the downbeat.
- Pumping music up on every `0.3s` speech gap, or using flat linear fades instead of orchestration handoffs.

---

## 4. Sound Sources, Pitch Hygiene & Staging Order

- **Sources by role**: Pure-code `synth_engine.py` (`synth_keys`, `synth_shaker`, `synth_soft_hat`, `synth_ghost_percussion`, bass, plucks, swells, foley), multi-velocity CC0 samples (`Osiris_Piano`, `bigcat.cello`, `sneakybass`, `VCSL`, `VSCO-2-CE`), or licensed performances (`loop_fetcher.py` / CC0 Freesound). Disclose synthesized voices honestly.
- **Pitch hygiene**: Measure unverified notes with `librosa.yin`. Pass `library_name` to `arrange.shift_to_note()` only for raw sample filenames (never double-shift after `yin`). Stay within `±4 st` (`±2 st` preferred) for acoustic single notes, and `±3 st` / `0.80–1.25x` tempo for phrase loops. Pass `allowed_pitch_classes=None` for intentional modulations.
- **Staging order (critical)**: Always EQ and `gain_stage_stem()` **before** applying `fade_to_support()` / `gain_envelope()` / `transition_filter()`. Running active-RMS auto-gain *after* section dips undoes your arrangement dynamics and boosts Full Groove sections unexpectedly.
- **Optional pre-duck `music_bus_glue`**: Use only if raw acoustic stems have high crest factor (`>18 dB`) and lose body behind speech (~2–3 dB GR). Never double-compress already-glued stems.

---

## 5. Efficient Autonomous Listening

Follow the [file-specific review route](execution.md). Keep the musical standards in sections 1–4 on both paths. Use only methods available and permitted in this job. For direct listening, cover these windows on the actual output.
- Audition **opening**, **dense-speech/number beats**, **every major transition (±2 s context)**, and **ending** — plus isolated music transitions to catch dropouts or sub-only holes that speech can hide.
- If a window cannot be heard, mark it pending with a timestamp and the point to check. Inspect the same interval in the arrangement, event timing, spectrogram and available meters. Fix measured faults and remeasure.
- On revisions, freeze approved stems (`cue.py freeze`), render to a new directory, and compare with loudness-matched `cue.py ab` (`|delta| <= 0.3 LU`).
- Fix every `FAIL` across **both `full.mp4` and `music.mp4`**, audition every `WARN` when possible or flag it for listening, and treat `INFO` arrangement clues strictly as hints judged against your musical intent.
