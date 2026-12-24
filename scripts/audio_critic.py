"""
ReelCue Deterministic Audio Critic (`audio_critic.py`)
4-tier physical & diagnostic audio evaluator with audio-visual spectrogram plotting.

Severity tiers (never confuses statistical clues with hard technical failures):
  - FAIL        : Provable technical failure (decode error, NaN/Inf, silence, duration mismatch,
                  final-encoded true peak above ceiling, or frozen stem hash mutation).
  - WARN        : Review recommended (sustained negative stereo correlation + mono fold loss,
                  post-duck accompaniment masking speech, sustained L/R imbalance, flat-top clipping runs,
                  or large integrated LUFS drift).
  - INFO        : Diagnostic clues (200-450 Hz low-mid share, interior silence gaps, abrupt RMS jumps,
                  beat-indexed chroma clash windows) — verify against score, dialogue, and intentional pauses.
  - UNAVAILABLE : Checks that could not run due to missing inputs (skipped checks NEVER report PASS).

Note: Machine checks verify physical signals only and never replace listening review.
"""
import argparse
import json
import math
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import soundfile as sf
from scipy import signal

import arrange
import studio_mixer as mix


CRITIC_VERSION = "reelcue.audio_critic.v3"
TONAL_STEM_HINTS = ("bass", "lead", "guitar", "keys", "piano", "synth", "pad", "pluck", "strings", "brass", "cello", "harmony", "melody", "organ", "ep", "rhodes")
FOREGROUND_RHYTHM_HINTS = ("drum", "guitar", "clap", "perc", "keys", "organ", "brass", "lead", "synth", "snare", "hat")


def _safe_db(val: float, floor: float = -120.0) -> float:
    if val <= 1e-12:
        return floor
    return max(floor, 20.0 * math.log10(val))


def _load_stereo(path: Path) -> Tuple[np.ndarray, int]:
    data, sr = sf.read(str(path), dtype="float64", always_2d=True)
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    elif data.shape[1] > 2:
        data = data[:, :2]
    return data, int(sr)


def _measure_4x_true_peak_dbtp(audio: np.ndarray) -> float:
    if len(audio) == 0:
        return -120.0
    up_l = signal.resample_poly(audio[:, 0], 4, 1)
    up_r = signal.resample_poly(audio[:, 1], 4, 1)
    tp = float(max(np.max(np.abs(up_l)), np.max(np.abs(up_r))))
    return _safe_db(tp)


def _count_flat_top_runs(audio: np.ndarray, thresh: float = 0.999, min_run: int = 3) -> Tuple[int, int]:
    near_fs = int(np.sum(np.abs(audio) >= thresh))
    runs = 0
    for ch in range(audio.shape[1]):
        mask = np.abs(audio[:, ch]) >= thresh
        if not np.any(mask):
            continue
        padded = np.concatenate([[False], mask, [False]])
        diff = np.diff(padded.astype(np.int8))
        starts = np.where(diff == 1)[0]
        ends = np.where(diff == -1)[0]
        runs += int(np.sum((ends - starts) >= min_run))
    return near_fs, runs


def _analyze_stereo_correlation(audio: np.ndarray, sr: int, win_s: float = 0.5) -> Dict[str, Any]:
    mono = 0.5 * (audio[:, 0] + audio[:, 1])
    side = 0.5 * (audio[:, 0] - audio[:, 1])
    rms_st = math.sqrt(float(np.mean(audio ** 2)) + 1e-16)
    rms_m = math.sqrt(float(np.mean(mono ** 2)) + 1e-16)
    rms_s = math.sqrt(float(np.mean(side ** 2)) + 1e-16)
    side_ratio = rms_s / (rms_m + 1e-12)
    mono_fold_db = 20.0 * math.log10((rms_m + 1e-12) / (rms_st + 1e-12))
    rms_l = math.sqrt(float(np.mean(audio[:, 0] ** 2)) + 1e-16)
    rms_r = math.sqrt(float(np.mean(audio[:, 1] ** 2)) + 1e-16)
    lr_delta_db = 20.0 * math.log10((rms_l + 1e-12) / (rms_r + 1e-12))

    win_n = max(256, int(round(win_s * sr)))
    corrs = []
    neg_windows = []
    for i in range(0, len(audio) - win_n + 1, win_n):
        blk = audio[i : i + win_n]
        el = math.sqrt(float(np.mean(blk[:, 0] ** 2)) + 1e-16)
        er = math.sqrt(float(np.mean(blk[:, 1] ** 2)) + 1e-16)
        if max(el, er) < 1e-4:
            continue
        c = float(np.mean(blk[:, 0] * blk[:, 1]) / (el * er + 1e-16))
        corrs.append(c)
        if c < -0.15:
            neg_windows.append({
                "start_s": round(i / float(sr), 3),
                "end_s": round((i + win_n) / float(sr), 3),
                "correlation": round(c, 3),
            })

    mean_corr = float(np.mean(corrs)) if corrs else 1.0
    min_corr = float(np.min(corrs)) if corrs else 1.0
    neg_ratio = (len(neg_windows) / float(len(corrs))) if corrs else 0.0
    return {
        "side_ratio": round(side_ratio, 4),
        "mono_fold_db": round(mono_fold_db, 3),
        "lr_delta_db": round(lr_delta_db, 3),
        "mean_active_correlation": round(mean_corr, 4),
        "min_active_correlation": round(min_corr, 4),
        "negative_corr_ratio": round(neg_ratio, 4),
        "negative_corr_windows": neg_windows[:12],
    }


def _analyze_spectrum_and_dynamics(audio: np.ndarray, sr: int) -> Dict[str, Any]:
    mono = 0.5 * (audio[:, 0] + audio[:, 1])
    nperseg = 4096 if len(mono) >= 4096 else max(256, 2 ** int(math.log2(max(256, len(mono)))))
    freqs, times, zxx = signal.stft(mono, fs=sr, nperseg=nperseg, noverlap=nperseg // 2)
    power = np.abs(zxx) ** 2
    tot = float(np.sum(power)) + 1e-16

    low_mid_mask = (freqs >= 200.0) & (freqs < 450.0)
    mid_mask = (freqs >= 800.0) & (freqs < 2500.0)
    low_mid_e = float(np.sum(power[low_mid_mask]))
    mid_e = float(np.sum(power[mid_mask]))
    low_mid_pct = round(100.0 * low_mid_e / tot, 2)
    low_mid_to_mid_db = round(10.0 * math.log10((low_mid_e + 1e-16) / (mid_e + 1e-16)), 2)

    bands = {}
    for bn, f1, f2 in [
        ("Sub_20_60", 20, 60),
        ("Bass_60_200", 60, 200),
        ("LowMid_200_450", 200, 450),
        ("Mid_450_2500", 450, 2500),
        ("Pres_2500_6000", 2500, 6000),
        ("Air_6000_16000", 6000, 16000),
    ]:
        bands[bn] = round(100.0 * float(np.sum(power[(freqs >= f1) & (freqs < f2)])) / tot, 2)

    # 0.5s short-term RMS curve
    win_s = 0.5
    win_n = max(256, int(round(win_s * sr)))
    step_n = max(128, win_n // 2)
    rms_times: List[float] = []
    rms_db: List[float] = []
    for i in range(0, max(1, len(mono) - win_n + 1), step_n):
        blk = mono[i : i + win_n]
        r = math.sqrt(float(np.mean(blk ** 2)) + 1e-16)
        rms_times.append(round((i + 0.5 * win_n) / float(sr), 3))
        rms_db.append(round(_safe_db(r, floor=-90.0), 2))

    # Interior silence gaps (>= 1.2s below -55 dBFS, excluding first/last 0.6s)
    dur_s = len(mono) / float(sr)
    silence_gaps: List[Dict[str, Any]] = []
    in_gap = False
    g_start = 0.0
    for t_s, db in zip(rms_times, rms_db):
        if t_s < 0.6 or t_s > max(0.6, dur_s - 0.6):
            continue
        if db < -55.0:
            if not in_gap:
                in_gap = True
                g_start = t_s
        else:
            if in_gap:
                if t_s - g_start >= 1.2:
                    silence_gaps.append({"start_s": round(g_start, 3), "end_s": round(t_s, 3)})
                in_gap = False
    if in_gap and (dur_s - 0.6 - g_start) >= 1.2:
        silence_gaps.append({"start_s": round(g_start, 3), "end_s": round(dur_s - 0.6, 3)})

    # Abrupt jumps (> 10 dB between adjacent active windows separated by 0.5s)
    rms_jumps: List[Dict[str, Any]] = []
    for idx in range(2, len(rms_db)):
        prev_db = rms_db[idx - 2]
        cur_db = rms_db[idx]
        if prev_db > -45.0 and cur_db > -45.0 and abs(cur_db - prev_db) > 10.0:
            rms_jumps.append({
                "t_s": rms_times[idx],
                "delta_db": round(cur_db - prev_db, 2),
                "from_db": prev_db,
                "to_db": cur_db,
            })

    return {
        "low_mid_200_450_pct": low_mid_pct,
        "low_mid_to_mid_db": low_mid_to_mid_db,
        "bands_pct": bands,
        "rms_times": rms_times,
        "rms_db": rms_db,
        "silence_gaps": silence_gaps[:12],
        "rms_jumps": rms_jumps[:12],
        "stft_freqs": freqs,
        "stft_times": times,
        "stft_power": power,
    }


def _analyze_dialogue_masking(
    voice: np.ndarray,
    accomp: np.ndarray,
    speech_segments: Sequence[Dict[str, Any]],
    sr: int,
    music_stems_post_duck: Optional[Dict[str, np.ndarray]] = None,
) -> Dict[str, Any]:
    """
    Compare voice clarity against post-duck accompaniment (music + fx) over true `speech_segments`.
    When `music_stems_post_duck` is supplied, identifies exact competing stems (`possible_contributors`
    with `headroom_if_muted`) so revisions touch only the responsible stem(s).
    """
    n = min(len(voice), len(accomp))
    v = 0.5 * (voice[:n, 0] + voice[:n, 1])
    a = 0.5 * (accomp[:n, 0] + accomp[:n, 1])
    sos_bp = signal.butter(2, [1000.0, 4000.0], btype="bandpass", fs=sr, output="sos")
    v_bp = signal.sosfilt(sos_bp, v)
    a_bp = signal.sosfilt(sos_bp, a)

    stem_bp: Dict[str, np.ndarray] = {}
    if music_stems_post_duck:
        for sname, sarr in music_stems_post_duck.items():
            sm = 0.5 * (sarr[:n, 0] + sarr[:n, 1]) if sarr.ndim == 2 else sarr[:n]
            stem_bp[sname] = signal.sosfilt(sos_bp, sm)

    segs_out = []
    flagged = []
    by_stem_clues = []
    for seg in speech_segments:
        s0 = max(0, int(round(float(seg["start"]) * sr)))
        s1 = min(n, int(round(float(seg["end"]) * sr)))
        if s1 - s0 < int(0.08 * sr):
            continue
        vr = math.sqrt(float(np.mean(v[s0:s1] ** 2)) + 1e-16)
        ar = math.sqrt(float(np.mean(a[s0:s1] ** 2)) + 1e-16)
        if vr < 1e-4:
            continue
        v_bp_r = math.sqrt(float(np.mean(v_bp[s0:s1] ** 2)) + 1e-16)
        a_bp_r = math.sqrt(float(np.mean(a_bp[s0:s1] ** 2)) + 1e-16)
        bb_headroom = 20.0 * math.log10((vr + 1e-12) / (ar + 1e-12))
        clarity_headroom = 20.0 * math.log10((v_bp_r + 1e-12) / (a_bp_r + 1e-12))
        entry: Dict[str, Any] = {
            "start_s": round(float(seg["start"]), 3),
            "end_s": round(float(seg["end"]), 3),
            "broadband_headroom_db": round(bb_headroom, 2),
            "clarity_1_4khz_headroom_db": round(clarity_headroom, 2),
        }

        if stem_bp and (clarity_headroom < 5.5 or bb_headroom < 4.5):
            contribs = []
            for sname, s_bp in stem_bp.items():
                rem_bp = a_bp[s0:s1] - s_bp[s0:s1]
                rem_r = math.sqrt(float(np.mean(rem_bp ** 2)) + 1e-16)
                hr_muted = 20.0 * math.log10((v_bp_r + 1e-12) / (rem_r + 1e-12))
                gain_if_muted = hr_muted - clarity_headroom
                if gain_if_muted >= 0.35:
                    contribs.append({
                        "stem": sname,
                        "headroom_if_muted_db": round(hr_muted, 2),
                        "gain_if_muted_db": round(gain_if_muted, 2),
                    })
            contribs.sort(key=lambda c: -c["gain_if_muted_db"])
            if contribs:
                top_names = ", ".join(c["stem"] for c in contribs[:2])
                entry["possible_contributors"] = contribs[:4]
                entry["suggestion"] = f"Audition reducing or simplifying {top_names} during {entry['start_s']}-{entry['end_s']}s."
                by_stem_clues.append(entry)

        segs_out.append(entry)
        if clarity_headroom < 4.0 or bb_headroom < 3.0:
            flagged.append(entry)

    if not segs_out:
        return {"evaluated": False, "reason": "no active voice energy inside provided speech intervals"}
    return {
        "evaluated": True,
        "segments_checked": len(segs_out),
        "min_broadband_headroom_db": min(s["broadband_headroom_db"] for s in segs_out),
        "min_clarity_1_4khz_headroom_db": min(s["clarity_1_4khz_headroom_db"] for s in segs_out),
        "flagged_segments": flagged,
        "by_stem_clues": by_stem_clues[:10],
    }


def _analyze_ducking_pump(duck_curve_db: Optional[np.ndarray], sr: int) -> Dict[str, Any]:
    """Analyze the actual ducking gain curve for rapid up-down pumping/breathing."""
    if duck_curve_db is None or len(duck_curve_db) < int(0.5 * sr):
        return {"evaluated": False, "reason": "no ducking gain curve provided"}
    # Downsample to 20 Hz (50ms steps)
    step = max(1, int(round(0.05 * sr)))
    ds = duck_curve_db[::step]
    dt = step / float(sr)
    if len(ds) < 6 or float(np.max(ds) - np.min(ds)) < 1.0:
        return {"evaluated": True, "pump_events": [], "max_slope_db_per_s": 0.0, "risk": "none"}

    slopes = np.diff(ds) / dt
    max_slope = float(np.max(np.abs(slopes)))

    # Detect short spikes where gain rises >= 2.5 dB then drops back >= 2.5 dB within <= 1.2s
    pump_events: List[Dict[str, Any]] = []
    win_steps = max(2, int(round(1.2 / dt)))
    i = 1
    while i < len(ds) - 2:
        if ds[i] >= ds[i - 1] + 0.4 and ds[i] >= ds[i + 1]:
            # Local peak in gain (brief music swell up)
            j_l = max(0, i - win_steps // 2)
            j_r = min(len(ds) - 1, i + win_steps // 2)
            rise = float(ds[i] - np.min(ds[j_l:i]))
            drop = float(ds[i] - np.min(ds[i + 1 : j_r + 1]))
            if rise >= 2.5 and drop >= 2.5:
                pump_events.append({
                    "t_s": round(i * dt, 3),
                    "rise_db": round(rise, 2),
                    "drop_db": round(drop, 2),
                })
                i += max(2, win_steps // 2)
                continue
        i += 1

    risk = "warn" if len(pump_events) >= 2 else ("info" if len(pump_events) == 1 else "none")
    return {
        "evaluated": True,
        "pump_events": pump_events[:12],
        "max_slope_db_per_s": round(max_slope, 2),
        "risk": risk,
    }


def _analyze_music_arrangement_and_continuity(
    music_bus: Optional[np.ndarray],
    music_stems: Optional[Dict[str, np.ndarray]],
    speech_segments: Sequence[Dict[str, Any]],
    sr: int,
) -> Dict[str, Any]:
    """
    Music-bus diagnostics (INFO clues, never hard-blocking artistic minimalism):
      - abrupt_music_dropout : sudden music collapse or exposed sub-only bed (<140 Hz)
      - weak_transition      : simultaneous multi-stem instant cuts or harsh full-band re-entry
      - flat_arrangement_dynamics : high-speech timeline with near-zero sectional arrangement variation
      - rhythmic_competition : dense 1.2-6 kHz foreground transient flux colliding with active speech
    """
    if music_bus is None or len(music_bus) < int(0.5 * sr):
        return {"evaluated": False, "reason": "no isolated music bus provided"}

    n = len(music_bus)
    dur_s = n / float(sr)
    mono = 0.5 * (music_bus[:, 0] + music_bus[:, 1])

    # 1) 150ms short-term music RMS & low-vs-mid ratio (detects dropouts + exposed sub-only beds)
    win_n = max(256, int(round(0.15 * sr)))
    hop_n = max(128, win_n // 2)
    sos_low = signal.butter(4, 150.0, btype="lowpass", fs=sr, output="sos")
    sos_mid = signal.butter(4, [260.0, 6000.0], btype="bandpass", fs=sr, output="sos")
    low_sig = signal.sosfilt(sos_low, mono)
    mid_sig = signal.sosfilt(sos_mid, mono)

    times_m, rms_m, sub_only_flags = [], [], []
    for i in range(0, max(1, n - win_n + 1), hop_n):
        t_c = (i + 0.5 * win_n) / float(sr)
        r_all = _safe_db(math.sqrt(float(np.mean(mono[i : i + win_n] ** 2)) + 1e-16), floor=-90.0)
        e_low = float(np.mean(low_sig[i : i + win_n] ** 2)) + 1e-16
        e_mid = float(np.mean(mid_sig[i : i + win_n] ** 2)) + 1e-16
        r_mid = _safe_db(math.sqrt(e_mid), floor=-90.0)
        sub_share = e_low / (e_low + e_mid)
        times_m.append(t_c)
        rms_m.append(r_all)
        sub_only_flags.append(r_all > -42.0 and sub_share > 0.90 and (r_mid < r_all - 14.0))

    abrupt_dropouts: List[Dict[str, Any]] = []
    abrupt_reentries: List[Dict[str, Any]] = []
    for k in range(2, len(rms_m)):
        t_c = times_m[k]
        if t_c < 0.4 or t_c > max(0.4, dur_s - 0.5):
            continue
        prev_db, cur_db = rms_m[k - 2], rms_m[k]
        if prev_db > -36.0 and cur_db < -55.0 and (prev_db - cur_db) >= 18.0:
            if not abrupt_dropouts or (t_c - abrupt_dropouts[-1]["t_s"]) > 0.6:
                abrupt_dropouts.append({
                    "t_s": round(t_c, 3),
                    "kind": "sudden_silence_drop",
                    "from_db": round(prev_db, 1),
                    "to_db": round(cur_db, 1),
                })
        elif prev_db < -42.0 and cur_db > -26.0 and (cur_db - prev_db) >= 13.0:
            if not abrupt_reentries or (t_c - abrupt_reentries[-1]["t_s"]) > 0.6:
                abrupt_reentries.append({
                    "t_s": round(t_c, 3),
                    "kind": "abrupt_full_reentry",
                    "from_db": round(prev_db, 1),
                    "to_db": round(cur_db, 1),
                })

    # Detect exposed sub-only spans >= 0.8s
    sub_start = None
    for t_c, fl in zip(times_m, sub_only_flags):
        if fl and sub_start is None:
            sub_start = t_c
        elif not fl and sub_start is not None:
            if t_c - sub_start >= 0.8:
                abrupt_dropouts.append({
                    "t_s": round(sub_start, 3),
                    "end_s": round(t_c, 3),
                    "kind": "exposed_low_frequency_only",
                })
            sub_start = None
    if sub_start is not None and (dur_s - sub_start) >= 0.8:
        abrupt_dropouts.append({
            "t_s": round(sub_start, 3),
            "end_s": round(dur_s, 3),
            "kind": "exposed_low_frequency_only",
        })

    # 2) Stem activity matrix (2s blocks) + simultaneous multi-stem transition check
    flat_clue = None
    multi_stem_cuts: List[Dict[str, Any]] = []
    rhythmic_clues: List[Dict[str, Any]] = []

    if music_stems:
        # 2s sectional RMS and active stem count
        blk_n = max(1024, int(round(2.0 * sr)))
        sec_rms = []
        active_counts = []
        stem_active_ratios: Dict[str, float] = {}
        n_blks = max(1, n // blk_n)
        for sname, sarr in music_stems.items():
            sm = 0.5 * (sarr[:n, 0] + sarr[:n, 1]) if sarr.ndim == 2 else sarr[:n]
            act_b = 0
            for b in range(n_blks):
                seg = sm[b * blk_n : (b + 1) * blk_n]
                if _safe_db(math.sqrt(float(np.mean(seg ** 2)) + 1e-16)) > -44.0:
                    act_b += 1
            stem_active_ratios[sname] = round(act_b / float(n_blks), 3)

        for b in range(n_blks):
            seg = mono[b * blk_n : (b + 1) * blk_n]
            r_b = _safe_db(math.sqrt(float(np.mean(seg ** 2)) + 1e-16))
            if r_b > -55.0:
                sec_rms.append(r_b)
            cnt = 0
            for sarr in music_stems.values():
                sm = 0.5 * (sarr[:n, 0] + sarr[:n, 1]) if sarr.ndim == 2 else sarr[:n]
                if _safe_db(math.sqrt(float(np.mean(sm[b * blk_n : (b + 1) * blk_n] ** 2)) + 1e-16)) > -44.0:
                    cnt += 1
            active_counts.append(cnt)

        rms_spread = float(np.percentile(sec_rms, 90) - np.percentile(sec_rms, 10)) if len(sec_rms) >= 4 else 0.0
        always_on = [k for k, r in stem_active_ratios.items() if r >= 0.88]
        speech_cov = sum(max(0.0, float(s["end"]) - float(s["start"])) for s in (speech_segments or [])) / max(0.1, dur_s)
        if dur_s >= 14.0 and speech_cov >= 0.45 and len(always_on) >= 3 and rms_spread < 2.6:
            flat_clue = {
                "speech_coverage_ratio": round(speech_cov, 3),
                "sectional_rms_p90_p10_db": round(rms_spread, 2),
                "continuously_active_stems": always_on,
                "stem_active_ratios": stem_active_ratios,
            }

        # Simultaneous multi-stem abrupt cut check (0.2s blocks)
        st_win = max(256, int(round(0.20 * sr)))
        n_st_blks = max(1, n // st_win)
        stem_rms_200 = {}
        for sname, sarr in music_stems.items():
            sm = 0.5 * (sarr[:n, 0] + sarr[:n, 1]) if sarr.ndim == 2 else sarr[:n]
            stem_rms_200[sname] = [
                _safe_db(math.sqrt(float(np.mean(sm[b * st_win : (b + 1) * st_win] ** 2)) + 1e-16))
                for b in range(n_st_blks)
            ]
        for b in range(1, n_st_blks - 1):
            t_b = b * 0.20
            if t_b < 0.4 or t_b > max(0.4, dur_s - 0.5):
                continue
            dropped = [
                k for k, vals in stem_rms_200.items()
                if vals[b - 1] > -38.0 and (vals[b - 1] - vals[b]) >= 14.0
            ]
            if len(dropped) >= 3:
                if not multi_stem_cuts or (t_b - multi_stem_cuts[-1]["t_s"]) > 0.6:
                    multi_stem_cuts.append({
                        "t_s": round(t_b, 3),
                        "kind": "simultaneous_multi_stem_drop",
                        "stems": dropped,
                    })

        # Rhythmic competition clues inside speech segments (1.2-6 kHz transient flux)
        if speech_segments:
            sos_hf = signal.butter(2, [1200.0, 6000.0], btype="bandpass", fs=sr, output="sos")
            fg_stems = {
                k: signal.sosfilt(sos_hf, 0.5 * (v[:n, 0] + v[:n, 1]) if v.ndim == 2 else v[:n])
                for k, v in music_stems.items()
                if any(h in k.lower() for h in FOREGROUND_RHYTHM_HINTS)
            }
            frame_n = max(128, int(round(0.025 * sr)))
            for seg in speech_segments:
                s0 = max(0, int(round(float(seg["start"]) * sr)))
                s1 = min(n, int(round(float(seg["end"]) * sr)))
                if s1 - s0 < int(0.4 * sr) or not fg_stems:
                    continue
                active_fg = []
                for sname, s_hf in fg_stems.items():
                    sl = s_hf[s0:s1]
                    n_f = len(sl) // frame_n
                    if n_f < 4:
                        continue
                    env = np.sqrt(np.mean(sl[: n_f * frame_n].reshape(n_f, frame_n) ** 2, axis=1) + 1e-16)
                    med = float(np.median(env)) + 1e-9
                    # Positive transient flux normalized by local floor + active RMS check
                    rms_hf = _safe_db(float(np.sqrt(np.mean(sl ** 2)) + 1e-16))
                    flux_peaks = int(np.sum(np.diff(env) > max(0.004, med * 0.45)))
                    flux_hz = flux_peaks / max(0.1, (s1 - s0) / float(sr))
                    if rms_hf > -40.0 and flux_hz >= 2.2:
                        active_fg.append({"stem": sname, "flux_per_s": round(flux_hz, 2), "hf_rms_db": round(rms_hf, 1)})
                active_fg.sort(key=lambda x: -x["flux_per_s"])
                if len(active_fg) >= 3:
                    rhythmic_clues.append({
                        "start_s": round(float(seg["start"]), 3),
                        "end_s": round(float(seg["end"]), 3),
                        "busy_stems": active_fg[:4],
                    })

    return {
        "evaluated": True,
        "abrupt_music_dropouts": abrupt_dropouts[:10],
        "weak_transitions": (multi_stem_cuts + abrupt_reentries)[:10],
        "flat_arrangement_dynamics": flat_clue,
        "rhythmic_competition": rhythmic_clues[:8],
    }


def _render_spectrogram_png(
    out_png: Path,
    spec_data: Dict[str, Any],
    duration_s: float,
    lufs_i: Optional[float],
    true_peak_dbtp: Optional[float],
    hard_cuts: Sequence[float],
    speech_segments: Sequence[Dict[str, Any]],
    warn_markers: Sequence[Tuple[float, str]],
) -> Optional[str]:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    freqs = spec_data["stft_freqs"]
    times = spec_data["stft_times"]
    power = spec_data["stft_power"]
    db_spec = 10.0 * np.log10(power + 1e-12)
    vmax = float(np.percentile(db_spec, 99.5)) if db_spec.size else 0.0
    vmin = vmax - 75.0

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, (ax1, ax2) = plt.subplots(
            2, 1, figsize=(12, 6.4), sharex=True, gridspec_kw={"height_ratios": [2.2, 1.0]}
        )
        fig.patch.set_facecolor("#101419")
        for ax in (ax1, ax2):
            ax.set_facecolor("#151b22")
            ax.tick_params(colors="#cbd5e1", labelsize=9)
            for sp in ax.spines.values():
                sp.set_color("#334155")

        fmask = (freqs >= 25.0) & (freqs <= 16000.0)
        ax1.pcolormesh(
            times, freqs[fmask], db_spec[fmask, :],
            shading="auto", cmap="magma", vmin=vmin, vmax=vmax,
        )
        ax1.set_yscale("log")
        ax1.set_ylim(25.0, 16000.0)
        ax1.set_ylabel("Frequency (Hz)", color="#e2e8f0", fontsize=10)
        badge_parts = []
        if lufs_i is not None:
            badge_parts.append(f"Integrated: {lufs_i:.2f} LUFS (EBU R128)")
        if true_peak_dbtp is not None:
            badge_parts.append(f"True Peak: {true_peak_dbtp:.2f} dBTP")
        badge = "  |  ".join(badge_parts) if badge_parts else "Audio Critic Timeline"
        ax1.set_title(f"ReelCue Audio Critic  —  {badge}", color="#f8fafc", fontsize=11, pad=10)

        for seg in speech_segments:
            ax1.axvspan(float(seg["start"]), float(seg["end"]), color="#38bdf8", alpha=0.14)
            ax2.axvspan(float(seg["start"]), float(seg["end"]), color="#38bdf8", alpha=0.14)
        for cut_t in hard_cuts:
            ax1.axvline(cut_t, color="#94a3b8", linestyle="--", linewidth=0.8, alpha=0.65)
            ax2.axvline(cut_t, color="#94a3b8", linestyle="--", linewidth=0.8, alpha=0.65)
        for mt, label in warn_markers:
            ax1.axvline(mt, color="#f43f5e", linestyle="-", linewidth=1.2, alpha=0.85)
            ax2.axvline(mt, color="#f43f5e", linestyle="-", linewidth=1.2, alpha=0.85)

        ax2.plot(spec_data["rms_times"], spec_data["rms_db"], color="#34d399", linewidth=1.5, label="0.5s Short-Term RMS (dBFS)")
        ax2.set_ylim(-70.0, 0.0)
        ax2.set_xlim(0.0, max(0.5, duration_s))
        ax2.set_ylabel("Short-Term RMS (dBFS)", color="#e2e8f0", fontsize=10)
        ax2.set_xlabel("Time (s)  [dashed = video hard cuts | blue shade = speech | red = review markers]", color="#cbd5e1", fontsize=9)
        ax2.grid(color="#293548", linestyle=":", linewidth=0.7)
        ax2.legend(loc="lower right", facecolor="#101419", edgecolor="#334155", labelcolor="#e2e8f0", fontsize=8)

        fig.tight_layout()
        fig.savefig(str(out_png), dpi=130, facecolor=fig.get_facecolor())
        plt.close(fig)
        return str(out_png)
    except Exception:
        pass

    # Fallback pure-PIL grayscale spectrogram if matplotlib is absent
    try:
        from PIL import Image

        norm = np.clip((db_spec - vmin) / max(1e-6, vmax - vmin), 0.0, 1.0)
        img_arr = (np.flipud(norm) * 255.0).astype(np.uint8)
        im = Image.fromarray(img_arr, mode="L").resize((960, 360))
        im.save(str(out_png))
        return str(out_png)
    except Exception:
        return None


def audit_mix(
    audio_path: Path,
    encoded_path: Optional[Path] = None,
    accompaniment_audio: Optional[np.ndarray] = None,
    voice_audio: Optional[np.ndarray] = None,
    speech_segments: Optional[Sequence[Dict[str, Any]]] = None,
    tonal_stems: Optional[Dict[str, np.ndarray]] = None,
    bpm: Optional[float] = None,
    t0_s: float = 0.0,
    video_profile: Optional[Dict[str, Any]] = None,
    expected_duration_s: Optional[float] = None,
    target_lufs: float = -14.3,
    max_true_peak_dbtp: float = -0.9,
    lock_errors: Optional[Sequence[str]] = None,
    out_png: Optional[Path] = None,
    music_bus_audio: Optional[np.ndarray] = None,
    music_stems_pre_duck: Optional[Dict[str, np.ndarray]] = None,
    music_stems_post_duck: Optional[Dict[str, np.ndarray]] = None,
    duck_curve_db: Optional[np.ndarray] = None,
    extra_masters: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Run 4-tier deterministic audio critic on rendered audio (+ optional encoded MP4 & stems).
    Returns structured JSON report separating FAIL / WARN / INFO / UNAVAILABLE.
    """
    audio_path = Path(audio_path)
    fails: List[Dict[str, Any]] = []
    warns: List[Dict[str, Any]] = []
    infos: List[Dict[str, Any]] = []
    unavailable: List[Dict[str, str]] = []
    warn_markers: List[Tuple[float, str]] = []

    for le in (lock_errors or []):
        fails.append({"code": "frozen_stem_violated", "detail": str(le)})

    try:
        audio, sr = _load_stereo(audio_path)
    except Exception as e:
        return {
            "critic_version": CRITIC_VERSION,
            "status": "FAIL",
            "fails": [{"code": "decode_error", "detail": f"Cannot decode {audio_path}: {e}"}],
            "warns": [],
            "infos": [],
            "unavailable": [],
            "audition_note": "Machine checks measure physical/statistical signals only and do NOT constitute listening review.",
        }

    if not np.isfinite(audio).all():
        fails.append({"code": "non_finite_samples", "detail": "Audio contains NaN or Inf values"})
    if len(audio) == 0 or float(np.max(np.abs(audio))) < 1e-6:
        fails.append({"code": "silent_audio", "detail": "Audio is empty or effectively silent"})

    duration_s = len(audio) / float(sr)
    if expected_duration_s is not None and abs(duration_s - expected_duration_s) > 0.05:
        fails.append({
            "code": "duration_mismatch",
            "detail": f"Rendered duration {duration_s:.3f}s differs from expected {expected_duration_s:.3f}s",
        })

    if fails and any(f["code"] in ("non_finite_samples", "silent_audio") for f in fails):
        return {
            "critic_version": CRITIC_VERSION,
            "status": "FAIL",
            "fails": fails,
            "warns": warns,
            "infos": infos,
            "unavailable": unavailable,
            "metrics": {"sr": sr, "duration_s": round(duration_s, 4)},
            "audition_note": "Machine checks measure physical/statistical signals only and do NOT constitute listening review.",
        }

    # 1. Loudness, 4x True Peak, and flat-top clip runs
    wav_tp_4x = _measure_4x_true_peak_dbtp(audio)
    near_fs, flat_runs = _count_flat_top_runs(audio)
    if flat_runs > 0:
        warns.append({
            "code": "flat_top_clipping_runs",
            "detail": f"Detected {flat_runs} consecutive near-0 dBFS flat-top runs ({near_fs} samples >= 0.999); audition for clipping.",
        })

    ebu_wav = None
    try:
        ebu_wav = mix.measure_lufs_ffmpeg(str(audio_path))
    except Exception as e:
        unavailable.append({"check": "ebu_r128_wav", "reason": str(e)})

    ebu_enc = None
    if encoded_path is not None:
        try:
            ebu_enc = mix.measure_lufs_ffmpeg(str(encoded_path))
        except Exception as e:
            fails.append({"code": "encoded_decode_error", "detail": f"Cannot measure encoded file {encoded_path}: {e}"})
    else:
        unavailable.append({"check": "encoded_true_peak", "reason": "no encoded MP4 provided"})

    primary_ebu = ebu_enc or ebu_wav
    lufs_i = float(primary_ebu["input_i"]) if (primary_ebu and "input_i" in primary_ebu) else None
    enc_tp = float(ebu_enc["input_tp"]) if (ebu_enc and "input_tp" in ebu_enc) else None
    wav_tp_ff = float(ebu_wav["input_tp"]) if (ebu_wav and "input_tp" in ebu_wav) else None
    effective_tp = enc_tp if enc_tp is not None else max(wav_tp_4x, wav_tp_ff if wav_tp_ff is not None else -120.0)

    if effective_tp > max_true_peak_dbtp:
        fails.append({
            "code": "true_peak_exceeded",
            "detail": f"True peak {effective_tp:.2f} dBTP exceeds ceiling {max_true_peak_dbtp:.2f} dBTP",
        })
    if lufs_i is not None and abs(lufs_i - target_lufs) > 2.5:
        warns.append({
            "code": "loudness_drift",
            "detail": f"Integrated loudness {lufs_i:.2f} LUFS differs from target {target_lufs:.2f} LUFS by {lufs_i - target_lufs:+.2f} LU",
        })

    # 2. Stereo phase correlation + mono fold (never false-warns uncorrelated r~=0 stereo!)
    stereo = _analyze_stereo_correlation(audio, sr)
    if stereo["mono_fold_db"] < -2.0 and (
        stereo["mean_active_correlation"] < -0.15 or stereo["negative_corr_ratio"] >= 0.15
    ):
        first_w = stereo["negative_corr_windows"][0] if stereo["negative_corr_windows"] else None
        if first_w:
            warn_markers.append((first_w["start_s"], "phase"))
        warns.append({
            "code": "negative_phase_mono_loss",
            "detail": (
                f"Sustained negative stereo correlation (mean={stereo['mean_active_correlation']}, "
                f"neg_ratio={stereo['negative_corr_ratio']}) with mono fold {stereo['mono_fold_db']} dB"
            ),
            "windows": stereo["negative_corr_windows"],
        })
    elif stereo["mono_fold_db"] < -2.5:
        infos.append({
            "code": "wide_uncorrelated_stereo",
            "detail": (
                f"Mono fold is {stereo['mono_fold_db']} dB with non-negative correlation "
                f"(mean={stereo['mean_active_correlation']}); check mono compatibility by ear if needed."
            ),
        })

    if abs(stereo["lr_delta_db"]) > 1.8:
        warns.append({
            "code": "lr_imbalance",
            "detail": f"Sustained L/R balance offset {stereo['lr_delta_db']:+.2f} dB (exceeds +-1.8 dB)",
        })

    # 3. Spectrum & short-term RMS clues (INFO only — never hard-block artistic minimalism!)
    spec = _analyze_spectrum_and_dynamics(audio, sr)
    if spec["low_mid_200_450_pct"] > 45.0:
        infos.append({
            "code": "low_mid_density_clue",
            "detail": (
                f"200-450 Hz accounts for {spec['low_mid_200_450_pct']}% of total energy "
                f"(vs 800-2500 Hz: {spec['low_mid_to_mid_db']:+.1f} dB); verify warmth vs mud by ear."
            ),
        })
    if spec["silence_gaps"]:
        infos.append({
            "code": "interior_silence_gaps",
            "detail": f"Found {len(spec['silence_gaps'])} interior quiet/silent spans (>=1.2s); verify intentional pauses/tails.",
            "windows": spec["silence_gaps"],
        })
    if spec["rms_jumps"]:
        infos.append({
            "code": "abrupt_rms_jumps",
            "detail": f"Found {len(spec['rms_jumps'])} abrupt short-term RMS shifts (>10 dB); verify transitions.",
            "events": spec["rms_jumps"],
        })

    # 4. Dialogue masking (measured on post-duck accompaniment vs voice over true speech_segments)
    dialogue_report: Optional[Dict[str, Any]] = None
    if voice_audio is not None and accompaniment_audio is not None and speech_segments:
        dialogue_report = _analyze_dialogue_masking(
            voice_audio,
            accompaniment_audio,
            speech_segments,
            sr,
            music_stems_post_duck=music_stems_post_duck,
        )
        if not dialogue_report.get("evaluated"):
            unavailable.append({"check": "dialogue_masking", "reason": dialogue_report.get("reason", "not evaluated")})
        elif dialogue_report["flagged_segments"]:
            for seg in dialogue_report["flagged_segments"]:
                warn_markers.append((seg["start_s"], "speech_mask"))
            warns.append({
                "code": "dialogue_masking_risk",
                "detail": (
                    f"{len(dialogue_report['flagged_segments'])} speech segment(s) have tight accompaniment headroom "
                    f"(min 1-4kHz={dialogue_report['min_clarity_1_4khz_headroom_db']} dB, "
                    f"min broadband={dialogue_report['min_broadband_headroom_db']} dB)."
                ),
                "segments": dialogue_report["flagged_segments"],
            })
        elif dialogue_report.get("by_stem_clues"):
            infos.append({
                "code": "dialogue_masking_by_stem",
                "detail": f"Identified {len(dialogue_report['by_stem_clues'])} tight-headroom speech window(s) with competing stems.",
                "segments": dialogue_report["by_stem_clues"],
            })
    else:
        unavailable.append({
            "check": "dialogue_masking",
            "reason": "requires isolated voice stem, post-duck accompaniment (music+fx), and speech intervals",
        })

    # 4b. Actual ducking gain-curve pump diagnostic
    duck_pump_report = _analyze_ducking_pump(duck_curve_db, sr)
    if duck_pump_report.get("evaluated"):
        if duck_pump_report.get("risk") == "warn":
            for ev in duck_pump_report["pump_events"][:4]:
                warn_markers.append((ev["t_s"], "duck_pump"))
            warns.append({
                "code": "ducking_pump_risk",
                "detail": (
                    f"Detected {len(duck_pump_report['pump_events'])} rapid ducking swell/drop reversal(s) "
                    f"(max slope={duck_pump_report['max_slope_db_per_s']} dB/s); consider merging short gaps into smooth duck_regions."
                ),
                "events": duck_pump_report["pump_events"],
            })
        elif duck_pump_report.get("risk") == "info":
            infos.append({
                "code": "ducking_pump_risk",
                "detail": f"Detected 1 brief ducking swell/drop reversal at {duck_pump_report['pump_events'][0]['t_s']}s; verify by ear.",
                "events": duck_pump_report["pump_events"],
            })

    # 4c. Isolated music-bus continuity, transitions, arrangement dynamics & rhythmic competition (INFO)
    arrangement_report = _analyze_music_arrangement_and_continuity(
        music_bus_audio,
        music_stems_post_duck or music_stems_pre_duck,
        speech_segments or [],
        sr,
    )
    if arrangement_report.get("evaluated"):
        if arrangement_report["abrupt_music_dropouts"]:
            infos.append({
                "code": "abrupt_music_dropout",
                "detail": (
                    f"Music bus has {len(arrangement_report['abrupt_music_dropouts'])} sudden dropout or exposed low-frequency-only span(s); "
                    "verify continuity on small speakers and intentionality by ear."
                ),
                "events": arrangement_report["abrupt_music_dropouts"],
            })
        if arrangement_report["weak_transitions"]:
            infos.append({
                "code": "weak_transition",
                "detail": (
                    f"Detected {len(arrangement_report['weak_transitions'])} simultaneous multi-stem drop or abrupt full-band re-entry; "
                    "audition surrounding context for smooth handoffs/pickups."
                ),
                "events": arrangement_report["weak_transitions"],
            })
        if arrangement_report["flat_arrangement_dynamics"]:
            infos.append({
                "code": "flat_arrangement_dynamics",
                "detail": (
                    f"Music bus keeps >=3 stems continuously active across a dialogue-heavy timeline "
                    f"(sectional RMS P90-P10={arrangement_report['flat_arrangement_dynamics']['sectional_rms_p90_p10_db']} dB); "
                    "verify breathing room and narrative dynamics by ear."
                ),
                **arrangement_report["flat_arrangement_dynamics"],
            })
        if arrangement_report["rhythmic_competition"]:
            infos.append({
                "code": "rhythmic_competition",
                "detail": (
                    f"Found {len(arrangement_report['rhythmic_competition'])} speech window(s) where >=3 foreground stems have high 1.2-6 kHz transient flux; "
                    "audition for rhythmic competition against narration."
                ),
                "windows": arrangement_report["rhythmic_competition"],
            })

    # 4d. Independent post-encoding verification of every additional delivered master (e.g. music.mp4)
    extra_master_reports: Dict[str, Any] = {}
    for em in (extra_masters or []):
        em_name = str(em.get("name") or "extra")
        em_wav = Path(em["wav"]) if em.get("wav") else None
        em_enc = Path(em["encoded"]) if em.get("encoded") else None
        em_rec: Dict[str, Any] = {"name": em_name}
        if em_wav and em_wav.exists():
            try:
                em_arr, _ = _load_stereo(em_wav)
                em_rec["wav_true_peak_4x_dbtp"] = round(_measure_4x_true_peak_dbtp(em_arr), 2)
                em_ebu_w = mix.measure_lufs_ffmpeg(str(em_wav))
                em_rec["wav_lufs"] = float(em_ebu_w["input_i"])
                em_rec["wav_true_peak_ffmpeg_dbtp"] = float(em_ebu_w["input_tp"])
            except Exception as e:
                fails.append({"code": "extra_master_decode_error", "detail": f"Cannot decode {em_name} WAV ({em_wav}): {e}"})
        if em_enc and em_enc.exists():
            try:
                em_ebu_e = mix.measure_lufs_ffmpeg(str(em_enc))
                em_enc_tp = float(em_ebu_e["input_tp"])
                em_rec["encoded_lufs"] = float(em_ebu_e["input_i"])
                em_rec["encoded_true_peak_dbtp"] = em_enc_tp
                if em_enc_tp > max_true_peak_dbtp:
                    fails.append({
                        "code": "extra_master_true_peak_exceeded",
                        "detail": f"Delivered master '{em_name}' encoded true peak {em_enc_tp:.2f} dBTP exceeds ceiling {max_true_peak_dbtp:.2f} dBTP",
                    })
            except Exception as e:
                fails.append({"code": "extra_master_decode_error", "detail": f"Cannot decode {em_name} MP4 ({em_enc}): {e}"})
        extra_master_reports[em_name] = em_rec

    # 5. Chroma compatibility across independent tonal stems (INFO with beat index & timestamps)
    chroma_reports: List[Dict[str, Any]] = []
    if tonal_stems and len(tonal_stems) >= 2 and bpm and bpm > 0:
        names = sorted(tonal_stems.keys())
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                n1, n2 = names[i], names[j]
                res = arrange.chroma_compatibility_score(tonal_stems[n1], tonal_stems[n2], sr=sr, bpm=bpm, t0_s=t0_s)
                res["pair"] = [n1, n2]
                chroma_reports.append(res)
                if res["flagged_beats"]:
                    infos.append({
                        "code": "chroma_clash_clue",
                        "detail": (
                            f"Stems '{n1}' vs '{n2}' show {len(res['flagged_beats'])} high-tension beat(s) "
                            f"(mean_clash={res['mean_clash_ratio']}); verify against intentional harmony/passing tones."
                        ),
                        "pair": [n1, n2],
                        "t0_s": res["t0_s"],
                        "flagged_beats": res["flagged_beats"][:12],
                    })
    else:
        unavailable.append({
            "check": "chroma_compatibility",
            "reason": "requires >= 2 independent tonal stems and a positive bpm",
        })

    # 6. Spectrogram + Short-Term RMS PNG (strictly separating RMS curve from LUFS badge)
    hard_cuts = []
    if video_profile:
        for ev in video_profile.get("motion", {}).get("events", []):
            if ev.get("kind") == "hard_cut":
                hard_cuts.append(float(ev["t"]))

    png_written = None
    if out_png is not None:
        png_written = _render_spectrogram_png(
            out_png=Path(out_png),
            spec_data=spec,
            duration_s=duration_s,
            lufs_i=lufs_i,
            true_peak_dbtp=effective_tp,
            hard_cuts=hard_cuts,
            speech_segments=speech_segments or [],
            warn_markers=warn_markers,
        )

    if fails:
        status = "FAIL"
    elif warns:
        status = "WARN"
    else:
        status = "PASS"

    return {
        "critic_version": CRITIC_VERSION,
        "status": status,
        "fails": fails,
        "warns": warns,
        "infos": infos,
        "unavailable": unavailable,
        "spectrogram_png": png_written,
        "metrics": {
            "sr": sr,
            "duration_s": round(duration_s, 4),
            "integrated_lufs": lufs_i,
            "wav_true_peak_4x_dbtp": round(wav_tp_4x, 2),
            "wav_true_peak_ffmpeg_dbtp": wav_tp_ff,
            "encoded_true_peak_dbtp": enc_tp,
            "near_full_scale_samples": near_fs,
            "flat_top_clip_runs": flat_runs,
            "stereo": stereo,
            "low_mid_200_450_pct": spec["low_mid_200_450_pct"],
            "low_mid_to_mid_db": spec["low_mid_to_mid_db"],
            "bands_pct": spec["bands_pct"],
            "dialogue_masking": dialogue_report,
            "ducking_pump": duck_pump_report,
            "arrangement_continuity": arrangement_report,
            "extra_masters": extra_master_reports,
            "chroma_pairs": chroma_reports,
        },
        "audition_note": "Machine checks measure physical/statistical signals only and do NOT constitute listening review.",
    }


def _discover_tonal_stems(stems_dir: Path) -> Dict[str, np.ndarray]:
    found: Dict[str, np.ndarray] = {}
    for p in sorted(stems_dir.glob("*.wav")):
        stem = p.stem.lower()
        if stem in ("music", "fx", "sfx", "voice", "vocals", "drums", "perc", "percussion"):
            continue
        if any(h in stem for h in TONAL_STEM_HINTS):
            arr, _ = _load_stereo(p)
            found[p.stem] = arr
    return found


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ReelCue 4-tier deterministic audio critic")
    parser.add_argument("audio", type=Path, help="Primary WAV/audio file to audit")
    parser.add_argument("--encoded-mp4", type=Path, default=None, help="Optional final encoded MP4 to verify true peak")
    parser.add_argument("--accompaniment", type=Path, default=None, help="Optional post-duck music+fx WAV")
    parser.add_argument("--voice", type=Path, default=None, help="Optional isolated voice WAV")
    parser.add_argument("--stems-dir", type=Path, default=None, help="Optional stems dir for tonal chroma checks")
    parser.add_argument("--mix-json", type=Path, default=None, help="Optional mix.json for speech intervals / bpm")
    parser.add_argument("--video-profile", type=Path, default=None, help="Optional video_profile.json for cut lines")
    parser.add_argument("--bpm", type=float, default=None, help="Optional BPM for beat-by-beat chroma checks")
    parser.add_argument("--t0", type=float, default=0.0, help="Optional first-beat offset in seconds")
    parser.add_argument("--target-lufs", type=float, default=-14.3)
    parser.add_argument("--max-tp", type=float, default=-0.9)
    parser.add_argument("--out-png", type=Path, default=None, help="Optional output spectrogram PNG path")
    parser.add_argument("--out-json", type=Path, default=None, help="Optional output JSON report path")
    args = parser.parse_args()

    mix_cfg = json.loads(args.mix_json.read_text("utf-8-sig")) if (args.mix_json and args.mix_json.exists()) else {}
    vprof = json.loads(args.video_profile.read_text("utf-8-sig")) if (args.video_profile and args.video_profile.exists()) else None
    speech = mix_cfg.get("speech_segments") or mix_cfg.get("speech", [])
    bpm_val = args.bpm or mix_cfg.get("bpm")
    t0_val = args.t0 if args.t0 else float(mix_cfg.get("t0_s", 0.0))

    accomp_arr = _load_stereo(args.accompaniment)[0] if args.accompaniment else None
    voice_arr = _load_stereo(args.voice)[0] if args.voice else None
    tonal = _discover_tonal_stems(args.stems_dir) if args.stems_dir else None

    rep = audit_mix(
        audio_path=args.audio,
        encoded_path=args.encoded_mp4,
        accompaniment_audio=accomp_arr,
        voice_audio=voice_arr,
        speech_segments=speech,
        tonal_stems=tonal,
        bpm=bpm_val,
        t0_s=t0_val,
        video_profile=vprof,
        target_lufs=float(mix_cfg.get("lufs", args.target_lufs)),
        max_true_peak_dbtp=args.max_tp,
        out_png=args.out_png,
    )
    text = json.dumps(rep, indent=2)
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(text, encoding="utf-8")
    print(text)
    raise SystemExit(1 if rep["status"] == "FAIL" else 0)
