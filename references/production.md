# Production guidance

## Choose sound sources by musical role

Describe the sonic feel and narrative job of each section before writing code. Match the medium to the musical role instead of forcing one workflow onto every track:
- **Code-driven synthesis**: Ideal for UI clicks/ticks, filtered air whooshes, sub impacts, electronic pulses, synthetic basslines, short plucks, and ambient swells. Fast to tweak and exact to the sample.
- **Multi-velocity CC0 acoustic samples**: Ideal for realistic piano (`Osiris_Piano`), cello (`bigcat.cello`), upright bass (`sneakybass`), percussion/mallets (`VCSL`), and staccato brass (`VSCO-2-CE`).
- **Licensed human performances & real foley**: Ideal when the brief calls for expressive idiomatic playing (funk guitar strumming, jazz sax phrasing) or real-world environmental recordings.

## Pitch, harmony, and sample checks

- Measure stable single notes with `librosa.yin` whenever adopting an unverified sample.
- Pass known CC0 library names to `arrange.shift_to_note(sample, src_note, dst_note, allowed_pitch_classes, library_name=...)` to apply `VERIFIED_CC0_OCTAVE_OFFSETS` automatically. **Do not** pass `library_name` if `src_note` was already measured via `librosa.yin` (that would double-shift an octave).
- Keep single-note acoustic shifts within `±4 st` by default (`±2 st` preferred) and recorded phrases within `±3 st` and `0.80–1.25x` tempo.
- Pass `allowed_pitch_classes=None` when writing intentional modulations, chromatic passing tones, or non-diatonic tension.
- Run `arrange.chroma_compatibility_score(a, b, sr, bpm, t0_s=...)` on aligned tonal stems to locate `flagged_beats` with beat indices and `[start_s, end_s]` timestamps, then verify by ear before changing notes.

## Form, phrasing, and intentional pauses

- **Listening Windows**: Identify 1.5–4 s stretches where speech pauses or a key visual reveal happens; give the listener a clear musical payoff or focused tactile cue there.
- **Singable leads**: Consider a 2-bar motif, alternating long and short notes, 20–35% breathing rests, rebound after wide leaps, and variation on the third statement. Keep background beds out of vocal territory when dialogue is active.
- **Continuity vs intentional pauses**: Avoid accidental hard mutes mid-phrase, but **intentional musical pauses and role handoffs are valid expressive tools**. Whenever you pause or drop the band, explain who hands off before and after the pause and verify de-click fades and natural reverb/room tails.
- **Action sync**: Distinguish onset, acceleration, perceived peak, and stop. Align each cue either to sound onset, perceived peak (`start_sample = round((t_target - peak_offset_s) * sr)`), or free phrasing. Keep discrete hero SFX in `mix.json`'s `events` array so picture timing revisions move only the bound cue.

## Mix, iterate, and evaluate honestly

- Keep approved rhythm/harmonic stems frozen (`cue.py freeze`) while refining a single cue or lead; verify that the frozen source SHA256 hashes and pre-duck music bus hash stay unchanged.
- Match audition length to the question: 1–2 s for transients/sync, 4–8 s with context for groove or dialogue masking, and the full mix before sign-off.
- Use `cue.py ab` (gain-only loudness matching, no beep) whenever judging whether a revision actually improved the mix so a +1.5 dB level bump never fools the ear.
- Interpret `audio_critic.py` tiers honestly: fix every `FAIL` (true peak, non-finite samples, decode/duration error, broken stem lock), listen to every `WARN` (negative stereo correlation with mono fold loss, post-duck `music + fx` masking dialogue, L/R imbalance), and judge `INFO` clues (low-mid share, silence gaps, RMS jumps, chroma tension) against your actual musical intent.
