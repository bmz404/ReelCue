"""
ReelCue Pure-Code Expressive Sound Engine (`synth_engine.py`)
Zero-extra-dependency (numpy + scipy) deterministic instruments, tactile micro-foley,
humanized phrase placement, shared room send, and tempo-synced stereo delay.

Core sound families:
  1. synth_bass  - mono sub + band-limited PolyBLEP warmth + velocity-driven low-pass
  2. synth_pluck - seeded Karplus-Strong physical plucked string with fractional delay tuning
  3. synth_pad   - velvet detuned swell/pad with smooth rise/fall, brightness, and intensity
  4. synth_keys  - warm vintage Rhodes / electric piano with bell tine attack and stereo tremolo
  5. synth_shaker / synth_soft_hat / synth_ghost_percussion - light rhythmic continuity layers
  6. foley_*     - organic micro-foley (foley_click, foley_impact, foley_whoosh)

All generators accept an explicit `seed` and produce bit-reproducible 48 kHz stereo float64 audio.
"""
import math
import re
from typing import Callable, Dict, Optional, Sequence, Tuple, Union

import numpy as np
from scipy import signal

import studio_mixer as mix

SR = 48000
_NOTE_MAP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def note_to_midi(note: Union[str, int, float]) -> float:
    if isinstance(note, (int, float)):
        return float(note)
    m = re.fullmatch(r"\s*([A-Ga-g])([#b]?)(-?\d+)\s*", str(note))
    if not m:
        raise ValueError(f"Invalid note name: {note}")
    letter, acc, octv = m.group(1).upper(), m.group(2), int(m.group(3))
    pc = _NOTE_MAP[letter] + (1 if acc == "#" else (-1 if acc == "b" else 0))
    return float((octv + 1) * 12 + pc)


def note_to_hz(note_or_hz: Union[str, int, float]) -> float:
    if isinstance(note_or_hz, (int, float)):
        return float(note_or_hz)
    return 440.0 * (2.0 ** ((note_to_midi(note_or_hz) - 69.0) / 12.0))


def _polyblep(t: np.ndarray, dt: np.ndarray) -> np.ndarray:
    out = np.zeros_like(t, dtype=np.float64)
    m1 = t < dt
    if np.any(m1):
        x = t[m1] / np.maximum(dt[m1], 1e-9)
        out[m1] = x + x - x * x - 1.0
    m2 = t > (1.0 - dt)
    if np.any(m2):
        x = (t[m2] - 1.0) / np.maximum(dt[m2], 1e-9)
        out[m2] = x * x + x + x + 1.0
    return out


def polyblep_osc(
    freq_hz: Union[float, np.ndarray],
    n_samples: int,
    wave: str = "saw",
    sr: int = SR,
    phase0: float = 0.0,
) -> np.ndarray:
    """Band-limited PolyBLEP oscillator (saw / square / tri / sine)."""
    f = np.full(n_samples, float(freq_hz), dtype=np.float64) if np.isscalar(freq_hz) else np.asarray(freq_hz, dtype=np.float64)[:n_samples]
    dt = np.clip(f / float(sr), 1e-7, 0.45)
    ph = (phase0 + np.cumsum(dt)) % 1.0
    if wave == "sine":
        return np.sin(2.0 * math.pi * ph)
    if wave == "saw":
        return (2.0 * ph - 1.0) - _polyblep(ph, dt)
    if wave == "square":
        sq = np.where(ph < 0.5, 1.0, -1.0)
        sq += _polyblep(ph, dt)
        sq -= _polyblep((ph + 0.5) % 1.0, dt)
        return sq
    if wave == "tri":
        return 1.0 - 4.0 * np.abs(ph - 0.5)
    raise ValueError(f"Unsupported wave: {wave}")


def svf_filter(
    x: np.ndarray,
    cutoff_hz: Union[float, np.ndarray],
    resonance: float = 0.2,
    mode: str = "lp",
    sr: int = SR,
    block_size: int = 64,
) -> np.ndarray:
    """Fast, unconditionally stable block-modulated 2-pole filter supporting cutoff envelopes."""
    arr = np.asarray(x, dtype=np.float64)
    is_1d = arr.ndim == 1
    sig = arr[:, None] if is_1d else arr
    n = len(sig)
    if np.isscalar(cutoff_hz):
        c = float(np.clip(cutoff_hz, 25.0, 0.45 * sr))
        btype = {"lp": "lowpass", "hp": "highpass", "bp": "bandpass"}[mode]
        if btype == "bandpass":
            bw = max(40.0, c * max(0.15, 1.0 - 0.75 * resonance))
            lo = max(25.0, c - 0.5 * bw)
            hi = min(0.46 * sr, c + 0.5 * bw)
            sos = signal.butter(2, [lo, hi], btype="bandpass", fs=sr, output="sos")
        else:
            sos = signal.butter(2, c, btype=btype, fs=sr, output="sos")
        out = signal.sosfilt(sos, sig, axis=0)
        return out[:, 0] if is_1d else out

    env = np.asarray(cutoff_hz, dtype=np.float64)
    out = np.zeros_like(sig)
    q = float(np.clip(0.55 + resonance * 3.5, 0.5, 5.0))
    btype = {"lp": "lowpass", "hp": "highpass", "bp": "bandpass"}[mode]
    zi = None
    for i in range(0, n, block_size):
        j = min(n, i + block_size)
        c = float(np.clip(env[min(i, len(env) - 1)], 30.0, 0.44 * sr))
        w0 = 2.0 * math.pi * c / sr
        cw, sw = math.cos(w0), math.sin(w0)
        alpha = sw / (2.0 * q)
        if btype == "lowpass":
            b = np.array([(1 - cw) * 0.5, 1 - cw, (1 - cw) * 0.5])
        elif btype == "highpass":
            b = np.array([(1 + cw) * 0.5, -(1 + cw), (1 + cw) * 0.5])
        else:
            b = np.array([alpha, 0.0, -alpha])
        a = np.array([1.0 + alpha, -2.0 * cw, 1.0 - alpha])
        b /= a[0]
        a /= a[0]
        sos = np.array([[b[0], b[1], b[2], 1.0, a[1], a[2]]], dtype=np.float64)
        if zi is None:
            zi = np.zeros((1, 2, sig.shape[1]), dtype=np.float64)
        out[i:j], zi = signal.sosfilt(sos, sig[i:j], axis=0, zi=zi)
    return out[:, 0] if is_1d else out


def adsr_env(
    n_samples: int,
    attack_s: float = 0.008,
    decay_s: float = 0.12,
    sustain: float = 0.65,
    release_s: float = 0.08,
    sr: int = SR,
) -> np.ndarray:
    """Smooth ADSR amplitude envelope."""
    env = np.zeros(n_samples, dtype=np.float64)
    na = max(1, min(n_samples, int(round(attack_s * sr))))
    nr = max(1, min(n_samples - na, int(round(release_s * sr))))
    body = max(0, n_samples - na - nr)
    nd = min(body, max(1, int(round(decay_s * sr)))) if body > 0 else 0
    ns = max(0, body - nd)

    env[:na] = np.linspace(0.0, 1.0, na) ** 0.8
    idx = na
    if nd > 0:
        t_d = np.linspace(0.0, 1.0, nd)
        env[idx : idx + nd] = sustain + (1.0 - sustain) * np.exp(-4.5 * t_d)
        idx += nd
    if ns > 0:
        env[idx : idx + ns] = sustain
        idx += ns
    if nr > 0 and idx < n_samples:
        start_v = env[idx - 1] if idx > 0 else sustain
        rem = n_samples - idx
        env[idx:] = start_v * (np.linspace(1.0, 0.0, rem) ** 1.6)
    return env


def synth_bass(
    note_or_hz: Union[str, int, float],
    dur_s: float,
    vel: float = 0.8,
    warmth: float = 0.6,
    bite: float = 0.35,
    sub_mix: float = 0.55,
    glide_from_hz: Optional[float] = None,
    glide_s: float = 0.045,
    sr: int = SR,
) -> np.ndarray:
    """Tight mono-anchored commercial/analog bass with velocity-coupled filter."""
    f1 = note_to_hz(note_or_hz)
    n = max(64, int(round((dur_s + 0.06) * sr)))
    if glide_from_hz is not None and abs(glide_from_hz - f1) > 0.5:
        ng = min(n, max(8, int(round(glide_s * sr))))
        freq = np.full(n, f1, dtype=np.float64)
        freq[:ng] = np.geomspace(float(glide_from_hz), f1, ng)
    else:
        freq = np.full(n, f1, dtype=np.float64)

    sub = polyblep_osc(freq, n, wave="sine", sr=sr)
    saw = polyblep_osc(freq, n, wave="saw", sr=sr)
    tri = polyblep_osc(freq * 2.0, n, wave="tri", sr=sr) * 0.25 * warmth
    raw = sub_mix * sub + (1.0 - sub_mix) * (0.8 * saw + tri)

    t = np.arange(n) / float(sr)
    base_cut = max(140.0, f1 * (2.2 + 3.5 * warmth))
    peak_cut = min(3800.0, base_cut + (550.0 + 2400.0 * bite) * (0.4 + 0.6 * vel))
    cut_env = base_cut + (peak_cut - base_cut) * np.exp(-t / max(0.035, 0.14 * (1.0 - 0.4 * bite)))
    filt = svf_filter(raw, cut_env, resonance=0.18 + 0.25 * bite, mode="lp", sr=sr)

    amp = adsr_env(n, attack_s=0.006, decay_s=0.14, sustain=0.72, release_s=0.055, sr=sr)
    drive = 1.0 + 0.9 * warmth
    mono = np.tanh(filt * drive) / math.tanh(drive) * amp * (0.42 * vel)
    return np.stack([mono, mono], axis=1)


def synth_pluck(
    note_or_hz: Union[str, int, float],
    dur_s: float,
    vel: float = 0.8,
    brightness: float = 0.55,
    damping: float = 0.48,
    body: float = 0.4,
    seed: int = 0,
    sr: int = SR,
) -> np.ndarray:
    """Seeded Karplus-Strong physical plucked string with fractional-delay pitch accuracy."""
    f0 = note_to_hz(note_or_hz)
    n = max(128, int(round((dur_s + 0.15) * sr)))
    period = max(4.0, sr / max(30.0, f0))
    L = int(math.floor(period))
    frac = period - L

    rng = np.random.default_rng(seed)
    exc = rng.standard_normal(L + 2)
    # Shape initial pluck brightness
    lp_cut = float(np.clip(800.0 + 5200.0 * brightness * (0.5 + 0.5 * vel), 500.0, 9000.0))
    exc = svf_filter(exc, lp_cut, resonance=0.05, mode="lp", sr=sr)
    exc -= np.mean(exc)
    exc /= (np.max(np.abs(exc)) + 1e-9)

    buf = np.zeros(n + L + 2, dtype=np.float64)
    buf[: L + 2] = exc
    decay_gain = float(np.clip(0.9965 - 0.012 * damping, 0.975, 0.9975))
    lp_alpha = float(np.clip(0.18 + 0.55 * (1.0 - brightness), 0.12, 0.72))

    # Fast loop over pitch periods using vectorized block recursion (length L per iteration!)
    pos = L + 2
    while pos < len(buf):
        step = min(L, len(buf) - pos)
        prev = buf[pos - L : pos - L + step]
        prev1 = buf[pos - L - 1 : pos - L - 1 + step]
        delayed = (1.0 - frac) * prev + frac * prev1
        smoothed = (1.0 - lp_alpha) * delayed + lp_alpha * prev1
        buf[pos : pos + step] = smoothed * decay_gain
        pos += step

    sig = buf[:n]
    if body > 0.01:
        sig = sig + (0.28 * body) * svf_filter(sig, max(180.0, min(650.0, f0 * 1.5)), resonance=0.35, mode="bp", sr=sr)
    sig = mix.butter_filt(sig, max(50.0, f0 * 0.65), "highpass", order=2, sr=sr)
    tail_env = adsr_env(n, attack_s=0.0015, decay_s=max(0.05, dur_s * 0.5), sustain=0.55, release_s=0.12, sr=sr)
    mono = sig * tail_env * (0.36 * vel)
    # Gentle micro-delay stereo sheen (0.9 ms, tiny side blend)
    shift = int(round(0.0009 * sr))
    r = np.concatenate([np.zeros(shift), mono[:-shift]]) if shift < len(mono) else mono
    return np.stack([mono, 0.78 * mono + 0.22 * r], axis=1)


def synth_pad(
    notes_or_hzs: Union[str, int, float, Sequence[Union[str, int, float]]],
    dur_s: float,
    vel: float = 0.7,
    brightness: float = 0.45,
    attack_s: float = 0.35,
    release_s: float = 0.6,
    detune_cents: float = 9.0,
    width: float = 0.6,
    seed: int = 0,
    sr: int = SR,
) -> np.ndarray:
    """Velvet detuned swell/pad with smooth rise/fall, brightness, and intensity control."""
    if isinstance(notes_or_hzs, (str, int, float)):
        hz_list = [note_to_hz(notes_or_hzs)]
    else:
        hz_list = [note_to_hz(v) for v in notes_or_hzs]
    n = max(128, int(round((dur_s + release_s) * sr)))
    rng = np.random.default_rng(seed)

    acc_l = np.zeros(n, dtype=np.float64)
    acc_r = np.zeros(n, dtype=np.float64)
    det_ratios = [2.0 ** (-detune_cents / 1200.0), 1.0, 2.0 ** (detune_cents / 1200.0)]
    pans = [-width * 0.65, 0.0, width * 0.65]

    for f0 in hz_list:
        for dr, pan in zip(det_ratios, pans):
            ph0 = float(rng.random())
            osc = 0.65 * polyblep_osc(f0 * dr, n, wave="saw", sr=sr, phase0=ph0) + 0.35 * polyblep_osc(
                f0 * dr, n, wave="tri", sr=sr, phase0=(ph0 + 0.25) % 1.0
            )
            g_l = math.cos((pan + 1.0) * math.pi * 0.25)
            g_r = math.sin((pan + 1.0) * math.pi * 0.25)
            acc_l += osc * g_l
            acc_r += osc * g_r

    norm = max(1.0, len(hz_list) * 2.2)
    stereo = np.stack([acc_l / norm, acc_r / norm], axis=1)
    env = adsr_env(n, attack_s=attack_s, decay_s=max(0.1, dur_s * 0.25), sustain=0.82, release_s=release_s, sr=sr)
    cut_lo = 350.0 + 700.0 * brightness
    cut_hi = 900.0 + 4200.0 * brightness * (0.45 + 0.55 * vel)
    cut_env = cut_lo + (cut_hi - cut_lo) * env
    filtered = svf_filter(stereo, cut_env, resonance=0.12, mode="lp", sr=sr)
    filtered = mix.butter_filt(filtered, 90.0, "highpass", order=2, sr=sr)
    return filtered * env[:, None] * (0.28 * vel)


def synth_keys(
    note: Union[str, int, float, Sequence[Union[str, int, float]]],
    dur_s: float,
    velocity: float = 0.7,
    warmth: float = 0.7,
    bell: float = 0.3,
    tremolo_hz: float = 3.8,
    release_s: float = 0.25,
    width: float = 0.55,
    roll_ms: float = 9.0,
    seed: int = 0,
    sr: int = SR,
) -> np.ndarray:
    """
    Warm vintage Rhodes / electric piano note or chord for harmonic carry,
    instrumental handoffs, and underscore beds.
    """
    if isinstance(note, (str, int, float)):
        hz_list = [note_to_hz(note)]
    else:
        hz_list = [note_to_hz(v) for v in note]

    vel = float(np.clip(velocity, 0.05, 1.0))
    warm = float(np.clip(warmth, 0.0, 1.0))
    bell_amt = float(np.clip(bell, 0.0, 1.0))
    rel_s = max(0.04, float(release_s))
    roll_s = max(0.0, float(roll_ms) * 0.001)
    total_s = max(0.08, float(dur_s)) + rel_s + roll_s * max(0, len(hz_list) - 1)
    n = max(128, int(round(total_s * sr)))
    rng = np.random.default_rng(seed)

    acc_l = np.zeros(n, dtype=np.float64)
    acc_r = np.zeros(n, dtype=np.float64)
    pans = np.linspace(-width * 0.45, width * 0.45, max(1, len(hz_list)))

    for idx, f0 in enumerate(hz_list):
        start_i = int(round(idx * roll_s * sr))
        m = n - start_i
        if m < 32:
            continue
        t = np.arange(m) / float(sr)
        # Warm tine-bar body: fundamental + 2nd + soft 3rd harmonic with natural decay
        ph0 = float(rng.random()) * 2.0 * math.pi
        body_decay = np.exp(-t / max(0.35, float(dur_s) * (1.25 + 0.6 * warm)))
        fund = np.sin(2.0 * math.pi * f0 * t + ph0)
        h2 = np.sin(2.0 * math.pi * (2.0 * f0) * t + ph0 * 0.5) * (0.18 + 0.16 * vel) * np.exp(-t / 0.55)
        h3 = np.sin(2.0 * math.pi * (3.0 * f0) * t) * (0.06 + 0.08 * vel) * np.exp(-t / 0.25)

        # Rhodes bell tine attack (inharmonic 7th/14th partials, fast 22-40ms ping)
        tine_env = np.exp(-t / (0.022 + 0.018 * bell_amt))
        tine = (
            0.65 * np.sin(2.0 * math.pi * min(0.42 * sr, f0 * 7.02) * t)
            + 0.35 * np.sin(2.0 * math.pi * min(0.44 * sr, f0 * 14.05) * t)
        ) * tine_env * (0.14 * bell_amt * (0.4 + 0.6 * vel))

        # Gate + release envelope
        gate_n = max(16, min(m, int(round(max(0.05, float(dur_s)) * sr))))
        env = np.ones(m, dtype=np.float64)
        na = max(1, min(gate_n, int(round(0.004 * sr))))
        env[:na] = np.linspace(0.0, 1.0, na) ** 0.75
        if gate_n < m:
            rem = m - gate_n
            env[gate_n:] = np.linspace(1.0, 0.0, rem) ** 1.8

        voice = ((fund + h2 + h3) * body_decay + tine) * env
        # Gentle suitcase bark warmth
        drive = 1.0 + 0.75 * warm * vel
        voice = np.tanh(voice * drive) / math.tanh(drive)

        pan = float(np.clip(pans[idx] + float(rng.uniform(-0.05, 0.05)), -0.65, 0.65))
        g_l = math.cos((pan + 1.0) * math.pi * 0.25)
        g_r = math.sin((pan + 1.0) * math.pi * 0.25)
        acc_l[start_i:] += voice * g_l
        acc_r[start_i:] += voice * g_r

    norm = max(1.0, math.sqrt(len(hz_list)) * 1.35)
    stereo = np.stack([acc_l / norm, acc_r / norm], axis=1)

    # Classic Rhodes stereo suitcase tremolo (gentle, never phase-cancelling)
    if tremolo_hz and tremolo_hz > 0.1:
        t_all = np.arange(n) / float(sr)
        depth = 0.14 * float(np.clip(width, 0.2, 1.0))
        lfo_l = 1.0 - depth + depth * np.sin(2.0 * math.pi * float(tremolo_hz) * t_all)
        lfo_r = 1.0 - depth + depth * np.sin(2.0 * math.pi * float(tremolo_hz) * t_all + math.pi * 0.65)
        stereo[:, 0] *= lfo_l
        stereo[:, 1] *= lfo_r

    lp_hz = 2200.0 + 3600.0 * (1.0 - 0.55 * warm) * (0.5 + 0.5 * vel)
    stereo = mix.butter_filt(stereo, lp_hz, "lowpass", order=2, sr=sr)
    stereo = mix.butter_filt(stereo, 110.0, "highpass", order=2, sr=sr)
    return stereo * (0.38 * vel)


def synth_shaker(
    dur_s: float = 0.11,
    vel: float = 0.6,
    brightness: float = 0.55,
    pan: float = 0.0,
    seed: int = 0,
    sr: int = SR,
) -> np.ndarray:
    """Organic studio cabasa/shaker grain burst for light rhythmic continuity."""
    rng = np.random.default_rng(seed)
    n = max(128, int(round(max(0.035, dur_s) * sr)))
    t = np.linspace(0.0, 1.0, n)
    peak_f = 0.26
    env = np.where(t <= peak_f, (t / peak_f) ** 1.4, ((1.0 - t) / (1.0 - peak_f)) ** 2.2)
    raw = rng.standard_normal(n)
    center_hz = 4600.0 + 3200.0 * float(np.clip(brightness, 0.0, 1.0))
    sig = svf_filter(raw, center_hz, resonance=0.18, mode="bp", sr=sr)
    sig = mix.butter_filt(sig, 2800.0, "highpass", order=2, sr=sr)
    sig = sig / (float(np.max(np.abs(sig))) + 1e-9) * env * (0.28 * float(np.clip(vel, 0.05, 1.0)))
    g_l = math.cos((float(np.clip(pan, -0.8, 0.8)) + 1.0) * math.pi * 0.25)
    g_r = math.sin((float(np.clip(pan, -0.8, 0.8)) + 1.0) * math.pi * 0.25)
    return np.stack([sig * g_l, sig * g_r], axis=1)


def synth_soft_hat(
    dur_s: float = 0.08,
    vel: float = 0.55,
    openness: float = 0.12,
    pan: float = 0.0,
    seed: int = 0,
    sr: int = SR,
) -> np.ndarray:
    """Delicate closed/brushed hi-hat for ghost-groove timekeeping without vocal clutter."""
    rng = np.random.default_rng(seed)
    op = float(np.clip(openness, 0.0, 1.0))
    eff_dur = max(float(dur_s), 0.045 + 0.18 * op)
    n = max(128, int(round(eff_dur * sr)))
    t = np.arange(n) / float(sr)
    # Metallic partial sheen + fine high-passed air
    metal = sum(
        np.sin(2.0 * math.pi * f * t + float(rng.random()) * 6.28)
        for f in (3280.0, 4710.0, 5890.0, 7640.0, 9320.0)
    ) / 5.0
    air = mix.butter_filt(rng.standard_normal(n), 5800.0, "highpass", order=2, sr=sr)
    raw = 0.35 * metal + 0.65 * air
    tau = 0.016 + 0.075 * op
    env = np.where(t < 0.002, t / 0.002, np.exp(-(t - 0.002) / tau))
    sig = mix.butter_filt(raw * env, 11500.0, "lowpass", order=2, sr=sr)
    sig = sig / (float(np.max(np.abs(sig))) + 1e-9) * (0.26 * float(np.clip(vel, 0.05, 1.0)))
    g_l = math.cos((float(np.clip(pan, -0.8, 0.8)) + 1.0) * math.pi * 0.25)
    g_r = math.sin((float(np.clip(pan, -0.8, 0.8)) + 1.0) * math.pi * 0.25)
    return np.stack([sig * g_l, sig * g_r], axis=1)


def synth_ghost_percussion(
    n_samples: int,
    bpm: float,
    t0_s: float = 0.0,
    pattern: str = "16th_shaker_hat",
    vel: float = 0.45,
    swing: float = 0.06,
    seed: int = 0,
    sr: int = SR,
) -> np.ndarray:
    """
    Generate a whisper-soft, humanized ghost percussion layer (shaker + delicate closed hat)
    to maintain forward pulse during Support/Underscore sections without competing with speech.
    """
    buf = np.zeros((n_samples, 2), dtype=np.float64)
    rng = np.random.default_rng(seed)
    step_s = (60.0 / max(30.0, float(bpm))) * 0.25  # 16th note
    n_steps = int(math.ceil((n_samples / float(sr) - t0_s) / step_s)) + 1
    accents_shaker = [0.68, 0.32, 0.55, 0.38]

    for k in range(max(0, n_steps)):
        sub = k % 4
        sw_off = (swing * step_s) if (sub in (1, 3)) else 0.0
        jitter = float(rng.uniform(-0.003, 0.003))
        t_hit = t0_s + k * step_s + sw_off + jitter
        if t_hit < 0.0 or t_hit * sr >= n_samples:
            continue

        if pattern in ("16th_shaker_hat", "shaker_only"):
            v_sh = vel * accents_shaker[sub] * float(rng.uniform(0.88, 1.08))
            pan_sh = -0.18 if (sub % 2 == 0) else 0.18
            sh = synth_shaker(dur_s=0.085, vel=v_sh, brightness=0.48 + 0.12 * (sub == 0), pan=pan_sh, seed=seed * 97 + k, sr=sr)
            i0 = int(round(t_hit * sr))
            cn = min(len(sh), n_samples - i0)
            if cn > 0:
                buf[i0 : i0 + cn] += sh[:cn]

        if pattern in ("16th_shaker_hat", "8th_hat") and (sub in (0, 2)):
            v_ht = vel * (0.72 if sub == 2 else 0.52) * float(rng.uniform(0.90, 1.08))
            ht = synth_soft_hat(dur_s=0.065, vel=v_ht, openness=0.08 if sub == 0 else 0.14, pan=0.14, seed=seed * 131 + k, sr=sr)
            i0 = int(round(t_hit * sr))
            cn = min(len(ht), n_samples - i0)
            if cn > 0:
                buf[i0 : i0 + cn] += ht[:cn]
    return buf


def foley_click(
    material: str = "glass",
    vel: float = 0.75,
    pitch_scale: float = 1.0,
    seed: int = 0,
    sr: int = SR,
) -> np.ndarray:
    """Organic tactile UI / notification click or chime (short attack, crisp decay)."""
    rng = np.random.default_rng(seed)
    if material == "glass":
        n = int(0.32 * sr)
        t = np.arange(n) / float(sr)
        env = np.where(t < 0.003, t / 0.003, np.exp(-(t - 0.003) * 14.0))
        f1, f2, f3 = 1174.66 * pitch_scale, 1760.0 * pitch_scale, 2637.02 * pitch_scale
        l = (0.58 * np.sin(2 * math.pi * f1 * t) + 0.30 * np.sin(2 * math.pi * f2 * t) + 0.12 * np.sin(2 * math.pi * f3 * t)) * env
        r = (0.55 * np.sin(2 * math.pi * f1 * t + 0.12) + 0.33 * np.sin(2 * math.pi * f2 * t) + 0.12 * np.sin(2 * math.pi * f3 * t)) * env
        return np.stack([l, r], axis=1) * (0.38 * vel)
    if material == "wood":
        n = int(0.09 * sr)
        t = np.arange(n) / float(sr)
        env = np.where(t < 0.0015, t / 0.0015, np.exp(-(t - 0.0015) * 65.0))
        tone = (0.7 * np.sin(2 * math.pi * 680.0 * pitch_scale * t) + 0.3 * np.sin(2 * math.pi * 1420.0 * pitch_scale * t)) * env
        tap = svf_filter(rng.standard_normal(n), 1900.0 * pitch_scale, resonance=0.35, mode="bp", sr=sr) * np.exp(-t * 140.0) * 0.3
        m = (tone + tap) * (0.42 * vel)
        return np.stack([m, m], axis=1)
    if material == "tick":
        n = int(0.035 * sr)
        t = np.arange(n) / float(sr)
        raw = rng.standard_normal(n) * np.exp(-t * 190.0)
        m = svf_filter(raw, 2800.0 * pitch_scale, resonance=0.4, mode="bp", sr=sr) * (0.55 * vel)
        return np.stack([m, m], axis=1)
    # soft_ui default
    n = int(0.11 * sr)
    t = np.arange(n) / float(sr)
    env = np.where(t < 0.0025, t / 0.0025, np.exp(-(t - 0.0025) * 48.0))
    f0 = 880.0 * pitch_scale
    m = (0.75 * np.sin(2 * math.pi * f0 * t) + 0.25 * np.sin(2 * math.pi * (f0 * 1.5) * t)) * env * (0.34 * vel)
    return np.stack([m, m], axis=1)


def foley_impact(
    weight: str = "light",
    pitch_hz: float = 55.0,
    tail_s: float = 0.75,
    vel: float = 0.8,
    seed: int = 0,
    sr: int = SR,
) -> np.ndarray:
    """Controlled pitch-drop sub impact + air transient."""
    rng = np.random.default_rng(seed)
    n = max(128, int(round(tail_s * sr)))
    t = np.arange(n) / float(sr)
    drop = {"light": 1.8, "sub": 2.6, "cinematic": 3.4}.get(weight, 2.2)
    f_inst = pitch_hz * (1.0 + drop * np.exp(-t * 28.0))
    ph = 2.0 * math.pi * np.cumsum(f_inst) / float(sr)
    decay = {"light": 9.0, "sub": 5.2, "cinematic": 3.2}.get(weight, 5.5)
    sub = np.sin(ph) * np.where(t < 0.004, t / 0.004, np.exp(-(t - 0.004) * decay))
    air_n = svf_filter(rng.standard_normal(n), 950.0, resonance=0.15, mode="lp", sr=sr) * np.exp(-t * 16.0)
    mix_air = {"light": 0.14, "sub": 0.18, "cinematic": 0.30}.get(weight, 0.18)
    m = (sub + mix_air * air_n) * (0.48 * vel)
    return np.stack([m, m], axis=1)


def foley_whoosh(
    dur_s: float = 0.45,
    peak_frac: float = 0.62,
    low_hz: float = 180.0,
    high_hz: float = 2600.0,
    pan_from: float = -0.35,
    pan_to: float = 0.35,
    vel: float = 0.75,
    seed: int = 0,
    sr: int = SR,
) -> Tuple[np.ndarray, float]:
    """Filtered air sweep whoosh returning `(stereo_audio, peak_offset_s)` for exact `t_peak` sync."""
    rng = np.random.default_rng(seed)
    n = max(128, int(round(dur_s * sr)))
    t = np.linspace(0.0, 1.0, n)
    pf = float(np.clip(peak_frac, 0.15, 0.85))
    env = np.where(t <= pf, (t / pf) ** 1.7, ((1.0 - t) / (1.0 - pf)) ** 2.1)
    cut_env = low_hz + (high_hz - low_hz) * (env ** 1.1)

    noise_l = rng.standard_normal(n)
    noise_r = 0.55 * noise_l + 0.45 * rng.standard_normal(n)
    filt = svf_filter(np.stack([noise_l, noise_r], axis=1), cut_env, resonance=0.35, mode="bp", sr=sr)

    pan = np.linspace(pan_from, pan_to, n)
    g_l = np.cos((pan + 1.0) * math.pi * 0.25)
    g_r = np.sin((pan + 1.0) * math.pi * 0.25)
    out = np.stack([filt[:, 0] * g_l, filt[:, 1] * g_r], axis=1) * env[:, None]
    pk = float(np.max(np.abs(out))) + 1e-9
    out = out / pk * (0.42 * vel)
    peak_offset_s = pf * dur_s
    return out, round(peak_offset_s, 6)


def make_room_ir(
    rt60_s: float = 0.55,
    predelay_s: float = 0.012,
    brightness: float = 0.55,
    seed: int = 101,
    sr: int = SR,
) -> np.ndarray:
    """Deterministic algorithmic stereo studio room IR (reuse with `studio_mixer.convolve_ir`)."""
    rng = np.random.default_rng(seed)
    n = max(512, int(round((predelay_s + rt60_s * 1.15) * sr)))
    ir = np.zeros((n, 2), dtype=np.float64)
    p0 = max(1, int(round(predelay_s * sr)))
    m = n - p0
    t = np.arange(m) / float(sr)
    tau = max(0.05, rt60_s / 6.9078)
    decay = np.exp(-t / tau)
    raw_l = rng.standard_normal(m) * decay
    raw_r = rng.standard_normal(m) * decay
    # Subtle early reflections
    for er_ms, amp in [(6.0, 0.35), (11.0, 0.25), (17.0, 0.18)]:
        idx = int(round(er_ms * 0.001 * sr))
        if idx < m:
            raw_l[idx] += amp
            raw_r[min(m - 1, idx + 19)] += amp * 0.9
    cut = float(np.clip(2200.0 + 4800.0 * brightness, 1800.0, 7500.0))
    wet = mix.butter_filt(np.stack([raw_l, raw_r], axis=1), cut, "lowpass", order=2, sr=sr)
    wet = mix.butter_filt(wet, 240.0, "highpass", order=2, sr=sr)
    ir[p0:] = wet
    rms = math.sqrt(float(np.mean(ir ** 2)) + 1e-16)
    return ir / max(rms * 18.0, 1e-6)


def send_room(
    audio: np.ndarray,
    ir: Optional[np.ndarray] = None,
    wet_db: float = -14.0,
    sr: int = SR,
) -> np.ndarray:
    """Send stereo audio into a shared physical/algorithmic room via `studio_mixer.convolve_ir`."""
    room_ir = ir if ir is not None else make_room_ir(sr=sr)
    wet = mix.convolve_ir(audio, room_ir)
    return audio + wet * (10.0 ** (wet_db / 20.0))


def tempo_delay(
    audio: np.ndarray,
    bpm: float,
    division: float = 0.5,
    feedback: float = 0.28,
    wet_db: float = -12.0,
    ping_pong: bool = True,
    lp_hz: float = 3600.0,
    hp_hz: float = 280.0,
    sr: int = SR,
) -> np.ndarray:
    """Tempo-synced filtered stereo / ping-pong delay."""
    delay_s = (60.0 / max(30.0, float(bpm))) * float(division)
    d_n = max(1, int(round(delay_s * sr)))
    fb = float(np.clip(feedback, 0.0, 0.78))
    wet = np.zeros_like(audio, dtype=np.float64)
    tap = mix.butter_filt(mix.butter_filt(audio, lp_hz, "lowpass", order=2, sr=sr), hp_hz, "highpass", order=2, sr=sr)
    g = 1.0
    for k in range(1, 9):
        off = k * d_n
        if off >= len(audio) or g < 0.01:
            break
        src = tap[: len(audio) - off] * g
        if ping_pong and (k % 2 == 1):
            wet[off:, 0] += src[:, 1]
            wet[off:, 1] += src[:, 0]
        else:
            wet[off:] += src
        g *= fb
    return audio + wet * (10.0 ** (wet_db / 20.0))


def render_phrase(
    buf: np.ndarray,
    notes: Sequence[Tuple[float, Union[str, int, float], float, float]],
    bpm: float,
    t0_s: float,
    instrument_fn: Callable,
    swing: float = 0.0,
    humanize_ms: float = 5.0,
    vel_jitter: float = 0.05,
    seed: int = 0,
    sr: int = SR,
    gain: float = 1.0,
    allowed_pitch_classes: Optional[Sequence[int]] = None,
    **inst_kwargs,
) -> np.ndarray:
    """
    Place a humanized phrase `[(beat, note, dur_beats, vel), ...]` onto stereo `buf` deterministically.
    Identical inputs + seed always produce bit-identical audio.
    """
    rng = np.random.default_rng(seed)
    beat_s = 60.0 / max(30.0, float(bpm))
    allowed_set = set(allowed_pitch_classes) if allowed_pitch_classes is not None else None

    for idx, (beat, note, dur_beats, vel) in enumerate(notes):
        if allowed_set is not None:
            pc = int(round(note_to_midi(note))) % 12
            assert pc in allowed_set, f"Note {note} (pc={pc}) outside allowed pitch classes {sorted(allowed_set)}"
        # Off-beat eighth-note swing
        frac = beat - math.floor(beat)
        swing_off = (swing * 0.5 * beat_s) if abs(frac - 0.5) < 0.08 else 0.0
        jitter_s = float(rng.uniform(-humanize_ms, humanize_ms)) * 0.001 if humanize_ms > 0 else 0.0
        t_start = t0_s + beat * beat_s + swing_off + jitter_s
        v_eff = float(np.clip(vel + (rng.uniform(-vel_jitter, vel_jitter) if vel_jitter > 0 else 0.0), 0.05, 1.0))

        kw = dict(inst_kwargs)
        if "seed" in instrument_fn.__code__.co_varnames and "seed" not in kw:
            kw["seed"] = int(seed) * 1009 + idx
        rendered = instrument_fn(note, max(0.03, dur_beats * beat_s), vel=v_eff, sr=sr, **kw)
        if isinstance(rendered, tuple):
            rendered = rendered[0]
        i0 = int(round(t_start * sr))
        src0 = max(0, -i0)
        dst0 = max(0, i0)
        copy_n = min(len(rendered) - src0, len(buf) - dst0)
        if copy_n > 0:
            buf[dst0 : dst0 + copy_n] += rendered[src0 : src0 + copy_n] * gain
    return buf
