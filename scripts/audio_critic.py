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


CRITIC_VERSION = "reelcue.audio_critic.v2"
TONAL_STEM_HINTS = ("bass", "lead", "guitar", "keys", "piano", "synth", "pad", "pluck", "strings", "brass", "cello", "harmony", "melody")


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
) -> Dict[str, Any]:
    """Compare voice clarity against post-duck accompaniment (music + fx) over speech segments."""
    n = min(len(voice), len(accomp))
    v = 0.5 * (voice[:n, 0] + voice[:n, 1])
    a = 0.5 * (accomp[:n, 0] + accomp[:n, 1])
    sos_bp = signal.butter(2, [1000.0, 4000.0], btype="bandpass", fs=sr, output="sos")
    v_bp = signal.sosfilt(sos_bp, v)
    a_bp = signal.sosfilt(sos_bp, a)

    segs_out = []
    flagged = []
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
        entry = {
            "start_s": round(float(seg["start"]), 3),
            "end_s": round(float(seg["end"]), 3),
            "broadband_headroom_db": round(bb_headroom, 2),
            "clarity_1_4khz_headroom_db": round(clarity_headroom, 2),
        }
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

    # 4. Dialogue masking (measured on post-duck accompaniment = music + fx vs voice)
    dialogue_report: Optional[Dict[str, Any]] = None
    if voice_audio is not None and accompaniment_audio is not None and speech_segments:
        dialogue_report = _analyze_dialogue_masking(voice_audio, accompaniment_audio, speech_segments, sr)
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
    else:
        unavailable.append({
            "check": "dialogue_masking",
            "reason": "requires isolated voice stem, post-duck accompaniment (music+fx), and speech intervals",
        })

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
    speech = mix_cfg.get("speech", [])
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
