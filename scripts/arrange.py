from typing import *
import numpy as np
import math,random,hashlib
ENGINE_VERSION="reelcue-ref-1"
VERIFIED_CC0_OCTAVE_OFFSETS: Dict[str, int] = {
    "osiris_piano": 0,
    "sneakybass": 0,
    "shinyguitar": 0,
    "vcsl_harp": 0,
    "vcsl_marimba": +1,
    "vcsl_vibraphone": +1,
    "vcsl_tenor_sax": +1,
    "vsco_trumpet_stac": +1,
    "vsco_trombone_stac": +1,
    "vsco_f_horn_stac": +1,
    "vsco_flute": +1,
    "bigcat_cello": +1,
}
def shift_to_note(
    sample_audio: np.ndarray,
    src_note: str,
    dst_note: str,
    allowed_pitch_classes: Optional[Sequence[int]] = None,
    sr: int = 48000,
    library_name: Optional[str] = None,
    max_semitones: int = 4,
) -> np.ndarray:
    """
    Zero-wrong-note pitch shifter:
      - Automatically accounts for verified CC0 octave naming offsets if `library_name` is given
        (do NOT pass `library_name` if `src_note` was already measured via librosa.yin!)
      - Computes semitones mathematically via librosa.note_to_midi (never by hand!)
      - Asserts abs(semitones) <= max_semitones (default 4) AND destination pitch class in allowed scale
        when `allowed_pitch_classes` is supplied (pass None for intentional modulations/passing tones).
    """
    import librosa

    oct_off = VERIFIED_CC0_OCTAVE_OFFSETS.get(library_name, 0) if library_name else 0
    src_midi = int(round(librosa.note_to_midi(src_note))) + 12 * oct_off
    dst_midi = int(round(librosa.note_to_midi(dst_note)))
    st = dst_midi - src_midi
    assert abs(st) <= max_semitones, (
        f"Pitch shift {st:+d} st ({src_note}[off={oct_off:+d}oct] -> {dst_note}) exceeds +-{max_semitones} st cap!"
    )
    if allowed_pitch_classes is not None:
        assert (dst_midi % 12) in set(allowed_pitch_classes), (
            f"Destination note {dst_note} (pc={dst_midi%12}) violates allowed scale {allowed_pitch_classes}!"
        )
    if st == 0:
        return sample_audio.copy()
    if sample_audio.ndim == 2:
        l = librosa.effects.pitch_shift(sample_audio[:, 0].astype(np.float32), sr=sr, n_steps=st, res_type="soxr_vhq")
        r = librosa.effects.pitch_shift(sample_audio[:, 1].astype(np.float32), sr=sr, n_steps=st, res_type="soxr_vhq")
        return np.stack([l, r], axis=1).astype(np.float64)
    return librosa.effects.pitch_shift(sample_audio.astype(np.float32), sr=sr, n_steps=st, res_type="soxr_vhq").astype(np.float64)


def place_loop_grid(
    buf: np.ndarray,
    loop_audio: np.ndarray,
    t_start_s: float,
    t_end_s: float,
    sr: int = 48000,
    gain: float = 1.0,
    fade_ms: float = 12.0,
) -> None:
    """Tile a beat-locked stereo loop strictly onto clean musical boundaries [t_start_s, t_end_s]."""
    i0 = max(0, int(round(t_start_s * sr)))
    i1 = min(len(buf), int(round(t_end_s * sr)))
    if i1 <= i0 or len(loop_audio) == 0:
        return
    span = i1 - i0
    reps = int(math.ceil(span / len(loop_audio)))
    tiled = np.tile(loop_audio, (reps, 1))[:span].astype(np.float64) * gain
    nf = min(span // 4, int(round(fade_ms * 0.001 * sr)))
    if nf > 1:
        tiled[:nf] *= np.linspace(0.0, 1.0, nf)[:, None]
        tiled[-nf:] *= np.linspace(1.0, 0.0, nf)[:, None]
    buf[i0:i1] += tiled


def place_role_sequence(
    buf: np.ndarray,
    loop_audios: Sequence[np.ndarray],
    section_bounds_s: Sequence[Tuple[float, float]],
    sr: int = 48000,
    gain: float = 1.0,
    xfade_ms: float = 45.0,
) -> None:
    """
    NON-STACKING RULE for tonal foreground roles (`guitar / keys / lead / synth / pad / bass`):
    NEVER stack 2 independent tonal loops of the SAME role simultaneously!
    Instead, hand off sequentially across sections (Act A -> Act B -> ...) with clean crossfades.
    """
    if not loop_audios or not section_bounds_s:
        return
    for idx, (t0, t1) in enumerate(section_bounds_s):
        lp = loop_audios[idx % len(loop_audios)]
        place_loop_grid(buf, lp, t0, t1, sr=sr, gain=gain, fade_ms=xfade_ms)


def insert_hard_stop(
    buf: np.ndarray,
    t_stop_s: float,
    t_resume_s: float,
    sr: int = 48000,
    fade_ms: float = 8.0,
) -> None:
    """Cleanly mute a music bus between [t_stop_s, t_resume_s] for hero visual breaks."""
    i0 = max(0, int(round(t_stop_s * sr)))
    i1 = min(len(buf), int(round(t_resume_s * sr)))
    if i1 <= i0:
        return
    nf = min((i1 - i0) // 2, int(round(fade_ms * 0.001 * sr)))
    if nf > 1:
        buf[i0 : i0 + nf] *= np.linspace(1.0, 0.0, nf)[:, None]
        buf[i0 + nf : i1 - nf] = 0.0
        buf[i1 - nf : i1] *= np.linspace(0.0, 1.0, nf)[:, None]
    else:
        buf[i0:i1] = 0.0


def merge_duck_regions(
    speech_segments: Sequence[Dict],
    min_gap_s: float = 1.2,
    gain_db: float = -7.5,
    pre_s: float = 0.22,
    post_s: float = 0.28,
) -> List[Dict]:
    """
    Merge closely spaced speech segments into smooth, pump-free `duck_regions`.
    Keeps `speech_segments` intact for per-sentence masking QC while preventing rapid pumping
    on short 0.2-0.8s speaker breaths.
    """
    if not speech_segments:
        return []
    ordered = sorted((float(s["start"]), float(s["end"])) for s in speech_segments)
    merged: List[List[float]] = []
    for s0, s1 in ordered:
        if s1 <= s0:
            continue
        if merged and (s0 - merged[-1][1]) <= float(min_gap_s):
            merged[-1][1] = max(merged[-1][1], s1)
        else:
            merged.append([s0, s1])
    return [
        {
            "start": round(a, 4),
            "end": round(b, 4),
            "gain_db": round(float(gain_db), 2),
            "pre_s": float(pre_s),
            "post_s": float(post_s),
        }
        for a, b in merged
    ]


def duck_from_regions(
    music_bus: np.ndarray,
    duck_regions: Sequence[Dict],
    sr: int = 48000,
    default_duck_db: float = -8.5,
    pre_s: float = 0.22,
    post_s: float = 0.28,
    smooth_s: float = 0.08,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Apply smooth dialogue ducking from `duck_regions` (supporting per-region `gain_db`, `pre_s`, `post_s`).
    Returns `(ducked_audio, smooth_db_curve)` so critics can inspect the actual gain curve for pumping.
    """
    N = len(music_bus)
    env_db = np.zeros(N, dtype=np.float64)
    for seg in duck_regions or []:
        g_db = float(seg.get("gain_db", default_duck_db))
        p_pre = float(seg.get("pre_s", pre_s))
        p_post = float(seg.get("post_s", post_s))
        s0 = max(0, int(round((float(seg["start"]) - p_pre) * sr)))
        s1 = min(N, int(round((float(seg["end"]) + p_post) * sr)))
        if s1 > s0:
            env_db[s0:s1] = np.minimum(env_db[s0:s1], g_db)
    win = max(1, int(round(max(0.01, float(smooth_s)) * sr)))
    if win > 1 and N >= win:
        kernel = np.ones(win, dtype=np.float64) / win
        # Pad edges with boundary values so start/end regions don't dip toward 0 dB artificially
        pad_l = win // 2
        pad_r = win - 1 - pad_l
        padded = np.pad(env_db, (pad_l, pad_r), mode="edge")
        smooth_db = np.convolve(padded, kernel, mode="valid")[:N]
    else:
        smooth_db = env_db
    gain = 10.0 ** (smooth_db / 20.0)
    return music_bus * gain[:, None], smooth_db


def duck_for_dialogue(
    music_bus: np.ndarray,
    speech_segments: Sequence[Dict],
    sr: int = 48000,
    duck_db: float = -8.5,
    pre_s: float = 0.22,
    post_s: float = 0.28,
) -> np.ndarray:
    """Smooth broadcast dialogue ducking envelope derived from speech/duck intervals."""
    ducked, _ = duck_from_regions(
        music_bus,
        speech_segments,
        sr=sr,
        default_duck_db=duck_db,
        pre_s=pre_s,
        post_s=post_s,
    )
    return ducked


def gain_envelope(
    n_samples: int,
    breakpoints: Sequence[Tuple[float, float]],
    sr: int = 48000,
    curve: str = "cosine",
) -> np.ndarray:
    """
    Build a smooth linear gain curve of length `n_samples` from `[(time_s, gain_db), ...]` breakpoints.
    Supports `"cosine"` (smooth S-curve, default) or `"linear"` interpolation in dB.
    """
    if not breakpoints:
        return np.ones(n_samples, dtype=np.float64)
    pts = sorted((float(t), float(db)) for t, db in breakpoints)
    db_arr = np.full(n_samples, pts[0][1], dtype=np.float64)
    for (t0, db0), (t1, db1) in zip(pts[:-1], pts[1:]):
        i0 = max(0, min(n_samples, int(round(t0 * sr))))
        i1 = max(0, min(n_samples, int(round(t1 * sr))))
        if i1 <= i0:
            continue
        u = np.linspace(0.0, 1.0, i1 - i0)
        if curve == "cosine":
            u = 0.5 - 0.5 * np.cos(math.pi * u)
        db_arr[i0:i1] = db0 + (db1 - db0) * u
    i_last = max(0, min(n_samples, int(round(pts[-1][0] * sr))))
    if i_last < n_samples:
        db_arr[i_last:] = pts[-1][1]
    return 10.0 ** (db_arr / 20.0)


def fade_to_support(
    audio: np.ndarray,
    windows: Sequence[Tuple[float, float, float]],
    fade_in_s: float = 0.30,
    fade_out_s: float = 0.35,
    sr: int = 48000,
    curve: str = "cosine",
) -> np.ndarray:
    """
    Smoothly step a foreground stem down into Support/Underscore over `[(start_s, end_s, atten_db), ...]`
    and recover cleanly with S-curve transitions (eliminates abrupt stem cuts).
    """
    n = len(audio)
    total_db = np.zeros(n, dtype=np.float64)
    for t0, t1, atten_db in windows:
        t0, t1, atten_db = float(t0), float(t1), float(atten_db)
        if t1 <= t0:
            continue
        fi = min(float(fade_in_s), 0.45 * (t1 - t0))
        fo = min(float(fade_out_s), 0.45 * (t1 - t0))
        pts = [
            (max(0.0, t0 - 0.5 * fi), 0.0),
            (t0 + 0.5 * fi, atten_db),
            (max(t0 + 0.5 * fi + 1e-4, t1 - 0.5 * fo), atten_db),
            (t1 + 0.5 * fo, 0.0),
        ]
        env_lin = gain_envelope(n, pts, sr=sr, curve=curve)
        env_db = 20.0 * np.log10(np.maximum(env_lin, 1e-9))
        total_db = np.minimum(total_db, env_db) if atten_db <= 0 else np.maximum(total_db, env_db)
    gain = 10.0 ** (total_db / 20.0)
    return audio * (gain[:, None] if audio.ndim == 2 else gain)


def crossfade_stems(
    stem_a: np.ndarray,
    stem_b: np.ndarray,
    t_start_s: float,
    t_end_s: float,
    sr: int = 48000,
    equal_power: bool = True,
) -> np.ndarray:
    """Smooth instrumental handoff transitioning from `stem_a` to `stem_b` over `[t_start_s, t_end_s]`."""
    n = min(len(stem_a), len(stem_b))
    i0 = max(0, min(n, int(round(float(t_start_s) * sr))))
    i1 = max(i0, min(n, int(round(float(t_end_s) * sr))))
    w_b = np.zeros(n, dtype=np.float64)
    if i1 > i0:
        u = np.linspace(0.0, 1.0, i1 - i0)
        w_b[i0:i1] = u
    w_b[i1:] = 1.0
    if equal_power:
        g_a = np.cos(0.5 * math.pi * w_b)
        g_b = np.sin(0.5 * math.pi * w_b)
    else:
        g_a = 1.0 - w_b
        g_b = w_b
    if stem_a.ndim == 2:
        return stem_a[:n] * g_a[:, None] + stem_b[:n] * g_b[:, None]
    return stem_a[:n] * g_a + stem_b[:n] * g_b


def transition_filter(
    audio: np.ndarray,
    windows: Sequence[Tuple[float, float, float]],
    default_cutoff_hz: float = 16000.0,
    transition_s: float = 0.35,
    resonance: float = 0.12,
    sr: int = 48000,
) -> np.ndarray:
    """
    Smoothly sweep a warm 2-pole low-pass filter down during `[(start_s, end_s, target_cutoff_hz), ...]`
    so stems recede timbrally during underscore/support windows and bloom back naturally.
    """
    import synth_engine as se

    n = len(audio)
    log_def = math.log(max(80.0, float(default_cutoff_hz)))
    log_env = np.full(n, log_def, dtype=np.float64)
    for t0, t1, cut_hz in windows:
        t0, t1 = float(t0), float(t1)
        if t1 <= t0:
            continue
        log_tgt = math.log(max(120.0, min(float(default_cutoff_hz), float(cut_hz))))
        tr = min(float(transition_s), 0.45 * (t1 - t0))
        i_a = max(0, min(n, int(round((t0 - 0.5 * tr) * sr))))
        i_b = max(i_a, min(n, int(round((t0 + 0.5 * tr) * sr))))
        i_c = max(i_b, min(n, int(round((t1 - 0.5 * tr) * sr))))
        i_d = max(i_c, min(n, int(round((t1 + 0.5 * tr) * sr))))
        cur = np.full(n, log_def, dtype=np.float64)
        if i_b > i_a:
            u = 0.5 - 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, i_b - i_a))
            cur[i_a:i_b] = log_def + (log_tgt - log_def) * u
        cur[i_b:i_c] = log_tgt
        if i_d > i_c:
            u = 0.5 - 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, i_d - i_c))
            cur[i_c:i_d] = log_tgt + (log_def - log_tgt) * u
        log_env = np.minimum(log_env, cur)
    cut_env = np.exp(log_env)
    return se.svf_filter(audio, cut_env, resonance=resonance, mode="lp", sr=sr)


def place_pickup(
    buf: np.ndarray,
    clip: np.ndarray,
    target_downbeat_s: float,
    sr: int = 48000,
    gain: float = 1.0,
    anchor_offset_s: Optional[float] = None,
    fade_in_ms: float = 8.0,
    fade_out_ms: float = 12.0,
) -> np.ndarray:
    """
    Place a pickup clip (drum fill, swell, or anacrusis) so its anchor point (default: clip end)
    lands cleanly on `target_downbeat_s` to lead naturally into a re-entry.
    """
    if len(clip) == 0:
        return buf
    off_s = (len(clip) / float(sr)) if anchor_offset_s is None else float(anchor_offset_s)
    i0 = int(round((float(target_downbeat_s) - off_s) * sr))
    seg = clip.astype(np.float64, copy=True) * float(gain)
    nfi = min(len(seg) // 4, int(round(fade_in_ms * 0.001 * sr)))
    nfo = min(len(seg) // 4, int(round(fade_out_ms * 0.001 * sr)))
    if nfi > 1:
        seg[:nfi] *= np.linspace(0.0, 1.0, nfi)[:, None] if seg.ndim == 2 else np.linspace(0.0, 1.0, nfi)
    if nfo > 1:
        seg[-nfo:] *= np.linspace(1.0, 0.0, nfo)[:, None] if seg.ndim == 2 else np.linspace(1.0, 0.0, nfo)
    src0 = max(0, -i0)
    dst0 = max(0, i0)
    cn = min(len(seg) - src0, len(buf) - dst0)
    if cn > 0:
        buf[dst0 : dst0 + cn] += seg[src0 : src0 + cn]
    return buf


def voice_lead_chord(
    prev_notes: Sequence[str],
    target_tones: Sequence[Union[str, int]],
    min_midi: int = 52,
    max_midi: int = 76,
) -> List[str]:
    """
    Choose a smooth chord voicing for `target_tones` (note names like ['E','G#','D','F#']
    or pitch classes 0..11) minimizing semitone movement from `prev_notes` (common-tone friendly).
    """
    import librosa

    note_pc_map = {
        "C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5,
        "F#": 6, "GB": 6, "G": 7, "G#": 8, "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11,
    }
    prev_midis = sorted(int(round(librosa.note_to_midi(n))) for n in prev_notes) if prev_notes else [60, 64, 67]
    center = float(np.mean(prev_midis))

    pcs: List[int] = []
    for t in target_tones:
        if isinstance(t, int):
            pcs.append(int(t) % 12)
        else:
            s = str(t).strip().upper()
            if any(ch.isdigit() for ch in s):
                pcs.append(int(round(librosa.note_to_midi(s))) % 12)
            else:
                pcs.append(note_pc_map[s])

    # Generate candidate MIDI pitches inside [min_midi, max_midi] for each pitch class
    chosen: List[int] = []
    used = set()
    for idx, pc in enumerate(pcs):
        ref = prev_midis[idx] if idx < len(prev_midis) else center
        cands = [m for m in range(min_midi, max_midi + 1) if (m % 12) == pc and m not in used]
        if not cands:
            cands = [m for m in range(min_midi - 12, max_midi + 13) if (m % 12) == pc]
        best = min(cands, key=lambda m: (abs(m - ref), abs(m - center)))
        chosen.append(best)
        used.add(best)

    chosen.sort()
    return [librosa.midi_to_note(m, unicode=False) for m in chosen]

def derive_rng(run_seed: str, domain: str, engine_version: str = ENGINE_VERSION) -> random.Random:
    """Derive an isolated deterministic PRNG for a specific decision domain."""
    digest = hashlib.blake2b(
        f"{engine_version}|{run_seed}|{domain}".encode("utf-8"),
        digest_size=16,
    ).digest()
    return random.Random(int.from_bytes(digest, "big"))
def chroma_compatibility_score(
    audio_a: np.ndarray,
    audio_b: np.ndarray,
    sr: int,
    bpm: float,
    max_clash_ratio: float = 0.24,
    t0_s: float = 0.0,
) -> Dict:
    """
    Beat-by-beat CQT chroma compatibility check between two aligned stereo/mono audio buffers.
    Flags minor-second (1 st) and tritone (6 st) strong simultaneous clashes across beats,
    returning beat indices, first-beat offset, and exact [start_s, end_s] time windows.
    """
    import librosa

    n = min(len(audio_a), len(audio_b))
    a = (0.5 * (audio_a[:n, 0] + audio_a[:n, 1]) if audio_a.ndim == 2 else audio_a[:n]).astype(np.float32)
    b = (0.5 * (audio_b[:n, 0] + audio_b[:n, 1]) if audio_b.ndim == 2 else audio_b[:n]).astype(np.float32)

    if sr != 22050:
        a = librosa.resample(a, orig_sr=sr, target_sr=22050, res_type="soxr_vhq")
        b = librosa.resample(b, orig_sr=sr, target_sr=22050, res_type="soxr_vhq")
        fs = 22050
    else:
        fs = sr

    beat_s = 60.0 / max(40.0, bpm)
    beat_n = max(512, int(round(beat_s * fs)))
    start_offset = max(0, int(round(max(0.0, float(t0_s)) * fs)))
    usable = max(0, len(a) - start_offset)
    n_beats = max(1, usable // beat_n) if usable >= 512 else 0

    dots = []
    clashes = []
    flagged_beats = []
    for k in range(n_beats):
        i0 = start_offset + k * beat_n
        i1 = min(len(a), i0 + beat_n)
        if i1 - i0 < 512:
            continue
        seg_a = a[i0:i1]
        seg_b = b[i0:i1]
        if float(np.sqrt(np.mean(seg_a ** 2))) < 1e-4 or float(np.sqrt(np.mean(seg_b ** 2))) < 1e-4:
            continue
        ca = np.mean(librosa.feature.chroma_cqt(y=seg_a, sr=fs, hop_length=256), axis=1)
        cb = np.mean(librosa.feature.chroma_cqt(y=seg_b, sr=fs, hop_length=256), axis=1)
        ca = ca / (np.sum(ca) + 1e-9)
        cb = cb / (np.sum(cb) + 1e-9)
        cos_v = float(np.dot(ca, cb) / (np.linalg.norm(ca) * np.linalg.norm(cb) + 1e-9))
        dots.append(cos_v)
        # Dissonance mass: minor 2nd (+1, -1) + tritone (+6)
        clash = float(
            np.sum(ca * np.roll(cb, 1))
            + np.sum(ca * np.roll(cb, -1))
            + 0.65 * np.sum(ca * np.roll(cb, 6))
        )
        clashes.append(clash)
        if clash > max_clash_ratio * 1.25:
            flagged_beats.append({
                "beat_index": k,
                "start_s": round(i0 / float(fs), 3),
                "end_s": round(i1 / float(fs), 3),
                "clash_ratio": round(clash, 4),
                "chroma_cos": round(cos_v, 4),
            })

    mean_dot = float(np.mean(dots)) if dots else 1.0
    mean_clash = float(np.mean(clashes)) if clashes else 0.0
    worst_clash = float(np.max(clashes)) if clashes else 0.0
    compatible = (mean_clash <= max_clash_ratio) and (worst_clash <= max_clash_ratio * 1.65)
    return {
        "compatible": bool(compatible),
        "beats_checked": len(dots),
        "bpm": round(float(bpm), 2),
        "t0_s": round(float(t0_s), 4),
        "mean_chroma_cos": round(mean_dot, 4),
        "mean_clash_ratio": round(mean_clash, 4),
        "worst_beat_clash": round(worst_clash, 4),
        "flagged_beats": flagged_beats,
    }