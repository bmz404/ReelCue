"""Local utilities for frame-locked video scoring. Run with Python 3.10+."""
import argparse
import gzip
import hashlib
import json
import math
import os
import re
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import soundfile as sf
from scipy.signal import correlate, find_peaks, stft

import arrange
import audio_critic as critic
import export_remotion as remotion_exp
import studio_mixer as mix
import studio_contract

ROOT = Path(__file__).resolve().parent
SR = 48000
LOCKS_FILENAME = ".reelcue_locks.json"
VOICE_NAMES = {"voice", "vocals", "dialogue", "speech"}
FX_EXACT_NAMES = {"fx", "sfx", "foley"}


def call(*args) -> bytes:
    return subprocess.check_output([str(a) for a in args])


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1048576), b""):
            h.update(b)
    return h.hexdigest()


def digest_array(arr: np.ndarray) -> str:
    arr64 = np.ascontiguousarray(arr, dtype="<f8")
    return hashlib.sha256(arr64.tobytes()).hexdigest()


def _parse_fps(val: Any) -> float:
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if "/" in s:
        a, b = s.split("/", 1)
        return float(a) / max(1e-9, float(b))
    return float(s)


def _db_to_lin(db: float) -> float:
    return 10.0 ** (float(db) / 20.0)


def _load_stereo_any(path: Path, target_sr: int = SR) -> np.ndarray:
    try:
        x, rate = sf.read(str(path), dtype="float64", always_2d=True)
        if x.shape[1] == 1:
            x = np.repeat(x, 2, axis=1)
        elif x.shape[1] > 2:
            x = x[:, :2]
        if rate != target_sr:
            import librosa

            l = librosa.resample(x[:, 0].astype(np.float32), orig_sr=rate, target_sr=target_sr, res_type="soxr_vhq")
            r = librosa.resample(x[:, 1].astype(np.float32), orig_sr=rate, target_sr=target_sr, res_type="soxr_vhq")
            x = np.stack([l, r], axis=1).astype(np.float64)
        return x
    except Exception:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            twav = tmp.name
        try:
            call("ffmpeg", "-y", "-v", "error", "-i", path, "-ar", target_sr, "-ac", 2, "-c:a", "pcm_s24le", twav)
            x, _ = sf.read(twav, dtype="float64", always_2d=True)
            return x
        finally:
            if os.path.exists(twav):
                os.remove(twav)


def _is_fx_substem(stem_lower: str) -> bool:
    return stem_lower.startswith(("fx_", "sfx_", "cue_", "foley_"))


def _is_reference_filename(stem_lower: str) -> bool:
    return stem_lower.startswith(("reference", "temp_track", "temptrack", "ref_music"))


def _is_bus_role(track: Dict[str, Any]) -> bool:
    role = str(track.get("role") or "").strip().lower()
    if role in ("bus", "master", "full_mix", "stereo_mix", "mix"):
        return True
    if role in ("sub_stem", "substem", "stem", "instrument"):
        return False
    src = str(track.get("source") or "").strip().lower()
    if src in ("ai_stereo", "flat", "bus_mix"):
        return True
    tid_l = str(track.get("id") or "").strip().lower()
    return tid_l in ("music", "fx", "sfx", "full", "master")


def _is_substem_role(track: Dict[str, Any]) -> bool:
    role = str(track.get("role") or "").strip().lower()
    if role in ("sub_stem", "substem", "stem", "instrument"):
        return True
    if role in ("bus", "master", "full_mix", "stereo_mix", "mix"):
        return False
    src = str(track.get("source") or "").strip().lower()
    if src in ("separated_local", "separated", "native_stem", "native"):
        return True
    tid_l = str(track.get("id") or "").strip().lower()
    return tid_l not in ("music", "fx", "sfx", "full", "master") and tid_l not in VOICE_NAMES


def resolve_routing(folder: Path, plan: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve stem-to-bus routing once (shared by audition, finish, freeze, and exporters).
    - Honors explicit `plan["tracks"]` if supplied, preserving per-track provenance
      (`source`, `source_id`, `role`, `generator`, `license`) and blocking active
      same-source bus + sub-stem collisions or duplicate active file paths on the same bus.
    - Otherwise infers standard buses from folder *.wav files (legacy projects) and FAILS
      loudly on ambiguous bus + sub-stems or reference files left inside stems/.
    """
    folder = Path(folder)
    tracks: List[Dict[str, Any]] = []

    provenance = plan.get("provenance") or {}
    strict = plan.get("format_version") == 3
    if strict and (not provenance.get("stage") or not isinstance(plan.get("events"), list)
                   or not isinstance(plan.get("tracks"), list)):
        raise ValueError("v3 requires stage, tracks and events arrays")
    if ("tracks" in plan or provenance.get("stage")) and not plan.get("tracks"):
        raise ValueError("Stage projects require explicit tracks")
    if "tracks" in plan and plan["tracks"]:
        raw_tracks = plan["tracks"]
        items = raw_tracks if isinstance(raw_tracks, list) else [
            {"id": k, **(v if isinstance(v, dict) else {"file": v})} for k, v in raw_tracks.items()
        ]
        for idx, item in enumerate(items):
            if item.get("active") is False or item.get("enabled") is False:
                continue
            tid = str(item.get("id") or Path(item["file"]).stem)
            fpath = Path(item["file"])
            if not fpath.is_absolute():
                fpath = folder / fpath
            if not fpath.exists():
                raise FileNotFoundError(f"Track '{tid}' file not found: {fpath}")
            bus = str(item.get("bus", "music")).lower()
            if bus not in ("music", "fx", "voice"):
                raise ValueError(f"Track '{tid}' has unsupported bus '{bus}' (expected music|fx|voice)")
            role = str(item.get("role") or "").strip().lower() or None
            if role == "reference" and not bool(item.get("mute", False)):
                raise ValueError(
                    f"Reference track '{tid}' cannot be enabled in mix.json; keep reference audio outside stems/."
                )
            tracks.append({
                "id": tid,
                "file": str(fpath),
                "rel_file": os.path.relpath(fpath, folder).replace("\\", "/"),
                "bus": bus,
                "gain_db": float(item.get("gain_db", 0.0)),
                "mute": bool(item.get("mute", False)),
                "source": item.get("source"),
                "parent_source_id": item.get("parent_source_id"),
                "parent_sha256": item.get("parent_sha256"),
                "source_sha256": item.get("source_sha256"),
                "derived_from": item.get("derived_from"),
                "source_id": item.get("source_id"),
                "role": role,
                "generator": item.get("generator"),
                "version": item.get("version"),
                "license": item.get("license"),
            })

        # Guard 1: Block active same-source bus + sub-stems enabled simultaneously.
        active_by_bus_src: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        seen_files_by_bus: Dict[Tuple[str, str], str] = {}
        for tr in tracks:
            if tr["mute"]:
                continue
            resolved_fp = str(Path(tr["file"]).resolve()).lower()
            file_key = (tr["bus"], resolved_fp)
            if file_key in seen_files_by_bus:
                raise ValueError(
                    f"Duplicate active audio file on bus '{tr['bus']}': "
                    f"tracks '{seen_files_by_bus[file_key]}' and '{tr['id']}' share '{tr['rel_file']}'."
                )
            seen_files_by_bus[file_key] = tr["id"]

            sid = tr.get("source_id")
            if sid is not None and str(sid).strip():
                active_by_bus_src.setdefault((tr["bus"], str(sid).strip()), []).append(tr)

        for (bus, sid), group in active_by_bus_src.items():
            if len(group) < 2:
                continue
            bus_tracks = [t for t in group if _is_bus_role(t)]
            sub_tracks = [t for t in group if _is_substem_role(t) and t not in bus_tracks]
            if bus_tracks and sub_tracks:
                raise ValueError(
                    f"Same-source bus and sub-stems enabled simultaneously on bus '{bus}' "
                    f"(source_id='{sid}'): bus={[t['id'] for t in bus_tracks]} vs "
                    f"sub_stems={[t['id'] for t in sub_tracks]}. Mute or remove one side."
                )
    else:
        wavs = sorted(p for p in folder.glob("*.wav") if not p.name.startswith("."))
        ref_files = [p.name for p in wavs if _is_reference_filename(p.stem.lower())]
        if ref_files:
            raise ValueError(
                f"Reference audio file(s) found inside stems folder {folder}: {ref_files}. "
                "Keep Stage 1 / reference audio outside stems/ so it is never mixed into the score."
            )
        by_lower = {p.stem.lower(): p for p in wavs}

        music_bus_file = by_lower.get("music")
        fx_bus_file = by_lower.get("fx") or by_lower.get("sfx")
        voice_files = [p for k, p in by_lower.items() if k in VOICE_NAMES]
        fx_substems = [p for k, p in by_lower.items() if _is_fx_substem(k)]
        music_substems = [
            p for k, p in by_lower.items()
            if k not in VOICE_NAMES and k not in FX_EXACT_NAMES and k != "music" and not _is_fx_substem(k)
        ]

        if music_bus_file is not None and music_substems:
            conflict = [music_bus_file.name] + [p.name for p in music_substems]
            raise ValueError(
                f"Ambiguous music routing in {folder}: both bus file and sub-stems exist ({conflict}). "
                "Remove music.wav, move sub-stems out, or declare explicit 'tracks' in mix.json."
            )
        if fx_bus_file is not None and fx_substems:
            conflict = [fx_bus_file.name] + [p.name for p in fx_substems]
            raise ValueError(
                f"Ambiguous FX routing in {folder}: both bus file and FX sub-stems exist ({conflict}). "
                "Remove fx.wav or declare explicit 'tracks' in mix.json."
            )

        music_sources = [music_bus_file] if music_bus_file is not None else music_substems
        fx_sources = [fx_bus_file] if fx_bus_file is not None else fx_substems

        for p in music_sources:
            tracks.append({
                "id": p.stem,
                "file": str(p),
                "rel_file": p.name,
                "bus": "music",
                "gain_db": 0.0,
                "mute": False,
                "source": None,
                "source_id": None,
                "role": "bus" if p is music_bus_file else "sub_stem",
                "generator": None,
                "license": None,
            })
        for p in fx_sources:
            tracks.append({
                "id": p.stem,
                "file": str(p),
                "rel_file": p.name,
                "bus": "fx",
                "gain_db": 0.0,
                "mute": False,
                "source": None,
                "source_id": None,
                "role": "bus" if p is fx_bus_file else "sub_stem",
                "generator": None,
                "license": None,
            })
        for p in voice_files:
            tracks.append({
                "id": p.stem,
                "file": str(p),
                "rel_file": p.name,
                "bus": "voice",
                "gain_db": 0.0,
                "mute": False,
                "source": "original_audio",
                "source_id": None,
                "role": "voice",
                "generator": None,
                "license": None,
            })

    events: List[Dict[str, Any]] = []
    for idx, ev in enumerate(plan.get("events", []) or []):
        if ev.get("active") is False or ev.get("enabled") is False:
            continue
        eid = str(ev.get("id") or f"event_{idx}")
        fpath = Path(ev["file"])
        if not fpath.is_absolute():
            fpath = folder / fpath
        if not fpath.exists():
            raise FileNotFoundError(f"Event '{eid}' audio file not found: {fpath}")
        bus = str(ev.get("bus", "fx")).lower()
        if bus not in ("music", "fx", "voice"):
            raise ValueError(f"Event '{eid}' has unsupported bus '{bus}'")
        if ev.get("frame") is not None:
            fps = _parse_fps(ev.get("fps", plan.get("fps", 60)))
            time_s = float(ev["frame"]) / fps
        elif ev.get("time_s") is not None:
            fps = _parse_fps(ev.get("fps", plan.get("fps", 60)))
            time_s = float(ev["time_s"])
        else:
            raise ValueError(f"Event '{eid}' requires 'frame' or 'time_s'")
        events.append({
            "id": eid,
            "file": str(fpath),
            "rel_file": os.path.relpath(fpath, folder).replace("\\", "/"),
            "bus": bus,
            "frame": ev.get("frame"),
            "fps": fps,
            "time_s": round(time_s, 6),
            "peak_offset_s": float(ev.get("peak_offset_s", 0.0)),
            "gain_db": float(ev.get("gain_db", 0.0)),
            "mute": bool(ev.get("mute", False)),
            "source": ev.get("source"),
            "parent_source_id": ev.get("parent_source_id"),
            "parent_sha256": ev.get("parent_sha256"),
            "source_sha256": ev.get("source_sha256"),
            "derived_from": ev.get("derived_from"),
            "source_id": ev.get("source_id"),
            "role": ev.get("role") or "event",
            "version": ev.get("version"),
            "generator": ev.get("generator"),
            "license": ev.get("license"),
        })

    if provenance.get("stage"):
        for row in tracks + events:
            path = Path(row["file"])
            if (path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()) or
                    _is_reference_filename(path.stem.lower())):
                raise ValueError("Stage track files must be local and reference-free")
        if not any(studio_contract.active(t) for t in tracks):
            raise ValueError("Stage projects require active tracks")
        studio_contract.guard(tracks + events, provenance)
        played = set()
        for entry in tracks + events:
            if entry.get("mute"):
                continue
            position = round((entry.get("time_s",0) - entry.get("peak_offset_s",0))*SR)
            identity = (entry["source_id"], digest(Path(entry["file"])), position)
            if identity in played:
                raise ValueError("Duplicate source at the same sample")
            played.add(identity)
    return {"tracks": tracks, "events": events}


def _infer_length_samples(routing: Dict[str, Any], sr: int = SR) -> int:
    for t in routing["tracks"]:
        info = sf.info(t["file"])
        if info.samplerate != sr:
            raise ValueError(f"{t['file']}: expected {sr} Hz, got {info.samplerate} Hz")
        return int(info.frames)
    raise ValueError("Cannot infer timeline length: no full-length stems found; supply --video or stem WAVs")


def resolve_speech_and_duck(plan: Dict[str, Any], duration_s: float) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Separate true `speech_segments` (for per-sentence dialogue masking QC & spotting)
    from `duck_regions` (smoothed/merged gain regions driving the ducking envelope).
    Fully backwards-compatible with legacy `speech` + `duck_db`.
    """
    speech_segments = list(plan.get("speech_segments") or plan.get("speech") or [])
    for seg in speech_segments:
        if not 0 <= float(seg["start"]) < float(seg["end"]) <= duration_s + 0.005:
            raise ValueError(f"Invalid speech segment interval: {seg}")

    if "duck_regions" in plan and plan["duck_regions"] is not None:
        duck_regions = list(plan["duck_regions"])
    else:
        duck_regions = [
            {"start": float(s["start"]), "end": float(s["end"]), "gain_db": float(plan.get("duck_db", -8.5))}
            for s in speech_segments
        ]
    for reg in duck_regions:
        if not 0 <= float(reg["start"]) < float(reg["end"]) <= duration_s + 0.005:
            raise ValueError(f"Invalid duck region interval: {reg}")
    return speech_segments, duck_regions


def render_buses(
    folder: Path,
    n_samples: int,
    plan: Dict[str, Any],
    routing: Dict[str, Any],
    sr: int = SR,
    only: Optional[Sequence[str]] = None,
    mute: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """
    Shared deterministic bus mixer used by finish, audition, freeze, and exporters.
    Ensures exact parity across audition and final render.
    """
    only_set = {s.strip() for s in only if s.strip()} if only else None
    mute_set = {s.strip() for s in mute if s.strip()} if mute else set()

    music_bus = np.zeros((n_samples, 2), dtype=np.float64)
    fx_bus = np.zeros((n_samples, 2), dtype=np.float64)
    voice_bus = np.zeros((n_samples, 2), dtype=np.float64)
    has_voice = False

    track_hashes: Dict[str, str] = {}
    tonal_stems: Dict[str, np.ndarray] = {}
    music_stems_pre_duck: Dict[str, np.ndarray] = {}
    loaded_tracks: List[Dict[str, Any]] = []

    ref_sha = (plan.get("provenance") or {}).get("reference_music_sha256") or plan.get("reference_music_sha256")
    if (plan.get("provenance") or {}).get("stage"):
        studio_contract.guard(routing["tracks"] + routing["events"], plan["provenance"])
    for tr in routing["tracks"]:
        tid = tr["id"]
        p = Path(tr["file"])
        x, rate = sf.read(str(p), dtype="float64", always_2d=True)
        if rate != sr or x.shape != (n_samples, 2) or not np.isfinite(x).all():
            raise ValueError(f"{p}: need {n_samples} finite stereo frames at {sr} Hz (got {x.shape} @ {rate} Hz)")
        sha = digest(p)
        track_hashes[tid] = sha
        active = (not tr["mute"]) and (tid not in mute_set) and (only_set is None or tid in only_set or tr["bus"] in only_set)
        if active and ref_sha and sha.lower() == str(ref_sha).strip().lower():
            raise ValueError(
                f"Track '{tid}' ({tr['rel_file']}) matches locked reference_music_sha256 ({ref_sha[:12]}). "
                "Reference audio must never be mixed into a Stage 2 remake."
            )
        loaded_tracks.append({**tr, "sha256": sha, "active": active})
        if not active:
            continue
        scaled = x * _db_to_lin(tr["gain_db"])
        if tr["bus"] == "music":
            music_bus += scaled
            music_stems_pre_duck[tid] = scaled
            if any(h in tid.lower() for h in critic.TONAL_STEM_HINTS):
                tonal_stems[tid] = scaled
        elif tr["bus"] == "fx":
            fx_bus += scaled
        elif tr["bus"] == "voice":
            voice_bus += scaled
            has_voice = True

    studio_contract.validate_delivery(loaded_tracks, plan.get("provenance") or {})
    event_records: List[Dict[str, Any]] = []
    for ev in routing["events"]:
        eid = ev["id"]
        p = Path(ev["file"])
        sha = digest(p)
        track_hashes[f"event:{eid}"] = sha
        active = (not ev["mute"]) and (eid not in mute_set) and (only_set is None or eid in only_set or ev["bus"] in only_set)
        if active and ref_sha and sha.lower() == str(ref_sha).strip().lower():
            raise ValueError(
                f"Event '{eid}' ({ev['rel_file']}) matches locked reference_music_sha256 ({ref_sha[:12]}). "
                "Reference audio must never be mixed into a Stage 2 remake."
            )
        start_sample = int(round((ev["time_s"] - ev["peak_offset_s"]) * sr))
        rec = {**ev, "sha256": sha, "start_sample": start_sample, "active": active}
        event_records.append(rec)
        if not active:
            continue
        clip = _load_stereo_any(p, target_sr=sr) * _db_to_lin(ev["gain_db"])
        if not np.isfinite(clip).all():
            raise ValueError(f"Event '{eid}' contains non-finite samples")
        src_start = max(0, -start_sample)
        dst_start = max(0, start_sample)
        copy_len = min(len(clip) - src_start, n_samples - dst_start)
        if copy_len > 0:
            seg = clip[src_start : src_start + copy_len]
            if ev["bus"] == "music":
                music_bus[dst_start : dst_start + copy_len] += seg
            elif ev["bus"] == "fx":
                fx_bus[dst_start : dst_start + copy_len] += seg
            elif ev["bus"] == "voice":
                voice_bus[dst_start : dst_start + copy_len] += seg
                has_voice = True

    dur_s = n_samples / float(sr)
    speech_segments, duck_regions = resolve_speech_and_duck(plan, dur_s)

    # Optional pre-duck music bus glue (off by default to prevent double-compression)
    glue_cfg = plan.get("music_bus_glue")
    bus_glue_report = None
    if isinstance(glue_cfg, dict) and glue_cfg.get("enabled") is True and np.any(music_bus):
        glued, max_gr, mean_gr = mix.bus_compress(
            music_bus,
            thresh_db=float(glue_cfg.get("thresh_db", -20.0)),
            ratio=float(glue_cfg.get("ratio", 2.4)),
            attack_ms=float(glue_cfg.get("attack_ms", 18.0)),
            release_ms=float(glue_cfg.get("release_ms", 115.0)),
            knee_db=float(glue_cfg.get("knee_db", 4.5)),
            makeup_db=float(glue_cfg.get("makeup_db", 1.8)),
            sr=sr,
        )
        # Preserve proportional per-stem gain scaling for accurate stem diagnostics
        raw_mag = np.sqrt(0.5 * (music_bus[:, 0] ** 2 + music_bus[:, 1] ** 2) + 1e-16)
        glu_mag = np.sqrt(0.5 * (glued[:, 0] ** 2 + glued[:, 1] ** 2) + 1e-16)
        g_ratio = np.where(raw_mag > 1e-7, np.clip(glu_mag / raw_mag, 0.1, 4.0), 1.0)
        music_bus = glued
        music_stems_pre_duck = {k: v * g_ratio[:, None] for k, v in music_stems_pre_duck.items()}
        bus_glue_report = {"enabled": True, "mean_gr_db": round(mean_gr, 2), "max_gr_db": round(max_gr, 2)}

    music_pre_duck_sha = digest_array(music_bus)
    duck_applied = bool(duck_regions)
    if duck_applied:
        music_post_duck, duck_curve_db = arrange.duck_from_regions(
            music_bus.copy(),
            duck_regions,
            sr=sr,
            default_duck_db=float(plan.get("duck_db", -8.5)),
            pre_s=float(plan.get("duck_pre_s", 0.22)),
            post_s=float(plan.get("duck_post_s", 0.28)),
            smooth_s=float(plan.get("duck_smooth_s", 0.08)),
        )
    else:
        music_post_duck = music_bus.copy()
        duck_curve_db = np.zeros(n_samples, dtype=np.float64)

    duck_gain_lin = 10.0 ** (duck_curve_db / 20.0)
    music_stems_post_duck = {k: v * duck_gain_lin[:, None] for k, v in music_stems_pre_duck.items()}

    accompaniment = music_post_duck + fx_bus
    full_pre_master = accompaniment + (voice_bus if has_voice else 0.0)

    return {
        "music_pre_duck": music_bus,
        "music_pre_duck_sha256": music_pre_duck_sha,
        "music_post_duck": music_post_duck,
        "music_stems_pre_duck": music_stems_pre_duck,
        "music_stems_post_duck": music_stems_post_duck,
        "duck_curve_db": duck_curve_db,
        "speech_segments": speech_segments,
        "duck_regions": duck_regions,
        "music_bus_glue": bus_glue_report,
        "fx_bus": fx_bus,
        "voice_bus": voice_bus if has_voice else None,
        "has_voice": has_voice,
        "ducking_applied": duck_applied,
        "accompaniment": accompaniment,
        "full_pre_master": full_pre_master,
        "track_hashes": track_hashes,
        "tracks": loaded_tracks,
        "events": event_records,
        "tonal_stems": tonal_stems,
    }


def _load_locks(folder: Path) -> Optional[Dict[str, Any]]:
    lp = folder / LOCKS_FILENAME
    if not lp.exists():
        return None
    return json.loads(lp.read_text("utf-8"))


def save_locks(
    folder: Path,
    freeze_ids: Sequence[str],
    rendered: Dict[str, Any],
    baseline_out: Optional[Path] = None,
    overwrite: bool = False,
) -> Dict[str, Any]:
    lp = folder / LOCKS_FILENAME
    if lp.exists() and not overwrite:
        raise FileExistsError(
            f"Lock file {lp} already exists. Refusing to overwrite baseline locks without --update-locks."
        )
    by_id = {t["id"]: t for t in rendered["tracks"]}
    frozen: Dict[str, Dict[str, Any]] = {}
    for tid in freeze_ids:
        if tid not in by_id:
            raise ValueError(f"Cannot freeze unknown track '{tid}'. Available: {sorted(by_id.keys())}")
        t = by_id[tid]
        frozen[tid] = {
            "rel_file": t["rel_file"],
            "bus": t["bus"],
            "gain_db": t["gain_db"],
            "mute": t["mute"],
            "sha256": t["sha256"],
        }
    active_music_ids = [t["id"] for t in rendered["tracks"] if t["bus"] == "music" and t["active"]]
    all_music_frozen = bool(active_music_ids) and all(tid in frozen for tid in active_music_ids)
    payload = {
        "version": 1,
        "baseline_out": str(baseline_out) if baseline_out else None,
        "frozen_tracks": frozen,
        "all_music_frozen": all_music_frozen,
        "music_pre_duck_sha256": rendered["music_pre_duck_sha256"],
    }
    lp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def verify_locks(folder: Path, rendered: Dict[str, Any]) -> Dict[str, Any]:
    locks = _load_locks(folder)
    if not locks:
        return {"has_locks": False, "ok": True, "errors": [], "checked_tracks": []}
    by_id = {t["id"]: t for t in rendered["tracks"]}
    errors: List[str] = []
    checked: List[Dict[str, Any]] = []
    for tid, expected in locks.get("frozen_tracks", {}).items():
        cur = by_id.get(tid)
        if cur is None:
            errors.append(f"Frozen track '{tid}' is missing from current routing")
            continue
        match = cur["sha256"] == expected["sha256"]
        checked.append({
            "id": tid,
            "expected_sha256": expected["sha256"],
            "actual_sha256": cur["sha256"],
            "sha256_match": match,
        })
        if not match:
            errors.append(
                f"Frozen track '{tid}' SHA256 changed: expected {expected['sha256'][:12]}, got {cur['sha256'][:12]}"
            )
        if abs(cur["gain_db"] - float(expected.get("gain_db", 0.0))) > 1e-6 or cur["mute"] != bool(expected.get("mute", False)):
            errors.append(f"Frozen track '{tid}' gain/mute settings changed in routing")

    pre_duck_match = None
    if locks.get("all_music_frozen"):
        exp_bus = locks.get("music_pre_duck_sha256")
        act_bus = rendered["music_pre_duck_sha256"]
        pre_duck_match = (exp_bus == act_bus)
        if not pre_duck_match:
            errors.append(
                f"Pre-duck music bus changed despite all music tracks being frozen "
                f"(expected {str(exp_bus)[:12]}, got {act_bus[:12]})"
            )

    return {
        "has_locks": True,
        "ok": len(errors) == 0,
        "errors": errors,
        "checked_tracks": checked,
        "all_music_frozen": bool(locks.get("all_music_frozen")),
        "music_pre_duck_sha256_match": pre_duck_match,
        "baseline_out": locks.get("baseline_out"),
    }


def profile(path: Path) -> Dict[str, Any]:
    sr = 22050
    raw = call("ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-ac", "1", "-ar", sr, "-f", "f32le", "-")
    y = np.frombuffer(raw, dtype="<f4")
    if len(y) < 2048 or np.max(np.abs(y)) < 1e-6:
        raise ValueError("Missing or silent reference music")
    f, t, z = stft(y, sr, nperseg=2048, noverlap=1536)
    a = np.abs(z)
    onset = np.maximum(np.diff(a, axis=1), 0).sum(axis=0)
    ac = correlate(onset - onset.mean(), onset - onset.mean(), method="fft")[len(onset) - 1 :]
    peaks = find_peaks(ac)[0]

    def refined(i):
        left, mid, right = map(float, ac[i - 1 : i + 2])
        delta = 0.5 * (left - right) / (left - 2 * mid + right) if left + right != 2 * mid else 0
        return round(60 * sr / (512 * (i + delta)), 1)

    bpms = [
        refined(i)
        for i in sorted(peaks, key=lambda i: -ac[i])
        if 55 <= 60 * sr / (512 * i) <= 190 and ac[i] > 0.08 * ac[0]
    ][:4]
    windows = []
    for s in range(0, int(np.ceil(len(y) / sr)), 2):
        block = y[s * sr : (s + 2) * sr]
        spec = a[:, (t >= s) & (t < s + 2)]
        power = (spec ** 2).sum(axis=1)
        windows.append(dict(
            start=s,
            rms_db=round(float(10 * np.log10(np.mean(block ** 2) + 1e-12)), 1),
            centroid_hz=round(float(f @ spec.sum(axis=1) / (spec.sum() + 1e-12))),
            bass_power_share=round(float(power[f < 180].sum() / (power.sum() + 1e-12)), 3),
        ))
    return dict(sha256=digest(path), duration=len(y) / sr, tempo_hypotheses=bpms, windows=windows)


def kits(bpm: float, roles: Sequence[str], seed: Optional[str]) -> Dict[str, Any]:
    seed = seed or secrets.token_hex(16)
    if not re.fullmatch("[0-9a-f]{32}", seed) or not 0 < bpm < 400:
        raise ValueError("invalid seed or bpm")
    rng = arrange.derive_rng(seed, "kits")
    catalog = json.load(gzip.open(ROOT / "kit_catalog.json.gz"))
    pool = []
    for k in catalog["kits"]:
        if not set(roles) <= set(k["roles"]) or not k.get("bpm"):
            continue
        r = bpm / k["bpm"]
        if 0.8 <= r <= 1.25:
            weight = k["quality"] ** 2 / (1 + 10 * abs(1 - r))
            pool.append((rng.random() ** (1 / max(weight, 0.01)), k))
    return dict(
        seed=seed,
        catalog=digest(ROOT / "kit_catalog.json.gz"),
        count=len(pool),
        available_roles=sorted({r for k in catalog["kits"] for r in k["roles"]}),
        candidates=[k for _, k in sorted(pool, key=lambda x: -x[0])[:10]],
    )


def freeze_cmd(
    folder: Path,
    tracks: Sequence[str],
    video: Optional[Path] = None,
    baseline_out: Optional[Path] = None,
    update_locks: bool = False,
) -> Dict[str, Any]:
    mix_path = folder / "mix.json"
    plan = json.loads(mix_path.read_text("utf-8-sig")) if mix_path.exists() else {}
    routing = resolve_routing(folder, plan)
    if video is not None:
        meta = json.loads(call("ffprobe", "-v", "error", "-show_streams", "-of", "json", video))["streams"]
        v = next(x for x in meta if x["codec_type"] == "video")
        n = round(float(v["duration"]) * SR)
    else:
        n = _infer_length_samples(routing, sr=SR)
    rendered = render_buses(folder, n, plan, routing, sr=SR)
    locks = save_locks(folder, tracks, rendered, baseline_out=baseline_out, overwrite=update_locks)
    return {"ok": True, "locks_file": str(folder / LOCKS_FILENAME), "locks": locks}


def audition(
    folder: Path,
    from_s: float,
    to_s: float,
    out_path: Path,
    only: Optional[Sequence[str]] = None,
    mute: Optional[Sequence[str]] = None,
    video: Optional[Path] = None,
    mastered_from: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Fast DAW-style slice audition:
      - If `--mastered-from` is supplied (re-listening to final mix), slices exact sample indices
        from the already-rendered master WAV (sample-accurate parity).
      - Otherwise renders through the shared bus + master pipeline (preserving reverb tails and
        bus compression state), then slices [from_s, to_s].
      - If `--video` is supplied and output ends with .mp4, muxes the matching video window.
    """
    if to_s <= from_s or from_s < 0:
        raise ValueError(f"Invalid slice window [{from_s}, {to_s}]")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    lock_status = None
    source_sha = None
    mode = ""

    if mastered_from is not None:
        mp = Path(mastered_from)
        full_audio, sr = sf.read(str(mp), dtype="float64", always_2d=True)
        if full_audio.shape[1] == 1:
            full_audio = np.repeat(full_audio, 2, axis=1)
        source_sha = digest(mp)
        i0 = max(0, int(round(from_s * sr)))
        i1 = min(len(full_audio), int(round(to_s * sr)))
        if i1 <= i0:
            raise ValueError("Slice window is outside rendered audio duration")
        sliced = full_audio[i0:i1]
        mode = "mastered_exact_slice"
    else:
        mix_path = folder / "mix.json"
        plan = json.loads(mix_path.read_text("utf-8-sig")) if mix_path.exists() else {}
        routing = resolve_routing(folder, plan)
        if video is not None:
            meta = json.loads(call("ffprobe", "-v", "error", "-show_streams", "-of", "json", video))["streams"]
            v = next(x for x in meta if x["codec_type"] == "video")
            n = round(float(v["duration"]) * SR)
        else:
            n = _infer_length_samples(routing, sr=SR)
        rendered = render_buses(folder, n, plan, routing, sr=SR, only=only, mute=mute)
        lock_status = verify_locks(folder, rendered) if (only is None and not mute) else None
        raw = rendered["full_pre_master"]
        if not np.any(raw):
            raise ValueError("Selected audition tracks are completely silent")
        if only is None and not mute:
            mastered = mix.calibrate_lufs_and_limit(
                raw,
                target_lufs=float(plan.get("lufs", -14.3)),
                ceil_db=float(plan.get("ceiling", -1.35)),
            )
            mode = "shared_full_master_slice"
        else:
            mastered = mix.soft_true_peak_limit(raw, ceil_db=float(plan.get("ceiling", -1.35)))
            mode = "shared_bus_solo_mute_slice"
        sr = SR
        i0 = max(0, int(round(from_s * sr)))
        i1 = min(len(mastered), int(round(to_s * sr)))
        if i1 <= i0:
            raise ValueError("Slice window is outside timeline duration")
        sliced = mastered[i0:i1]

    if out_path.suffix.lower() == ".mp4":
        if video is None:
            raise ValueError("Outputting .mp4 audition slice requires --video")
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            twav = tmp.name
        try:
            sf.write(twav, sliced, sr, subtype="PCM_24")
            dur = (i1 - i0) / float(sr)
            call(
                "ffmpeg", "-y", "-v", "error",
                "-ss", f"{from_s:.6f}", "-t", f"{dur:.6f}", "-i", video,
                "-i", twav,
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart",
                out_path,
            )
        finally:
            if os.path.exists(twav):
                os.remove(twav)
    else:
        sf.write(str(out_path), sliced, sr, subtype="PCM_24")

    return {
        "mode": mode,
        "out": str(out_path),
        "out_sha256": digest(out_path),
        "source_sha256": source_sha,
        "window_s": [round(i0 / float(sr), 4), round(i1 / float(sr), 4)],
        "sample_range": [i0, i1],
        "sr": sr,
        "only": list(only) if only else None,
        "mute": list(mute) if mute else None,
        "locks": lock_status,
        "audition_note": "Slicing creates an audition clip; record listening judgment only after actually hearing this file.",
    }


def _measure_array_lufs(arr: np.ndarray, sr: int) -> Tuple[float, float]:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        twav = tmp.name
    try:
        sf.write(twav, arr, sr, subtype="PCM_24")
        ln = mix.measure_lufs_ffmpeg(twav)
        return float(ln["input_i"]), float(ln["input_tp"])
    finally:
        if os.path.exists(twav):
            os.remove(twav)


def ab_compare(
    file_a: Path,
    file_b: Path,
    out_path: Path,
    from_s: Optional[float] = None,
    to_s: Optional[float] = None,
    target_lufs: float = -16.0,
    gap_s: float = 0.8,
    split: bool = False,
) -> Dict[str, Any]:
    """
    Gain-only loudness-matched A/B comparison (no beep by default):
      - Matches A and B independently BEFORE concatenating (never measuring silence gap).
      - Lowers BOTH targets equally if peak headroom would clip either clip (no limiter coloration).
      - Independently re-measures matched A and B and verifies |delta| <= 0.3 LU.
      - Reports exact A / gap / B time boundaries and optionally saves --split files.
    """
    a = _load_stereo_any(Path(file_a), target_sr=SR)
    b = _load_stereo_any(Path(file_b), target_sr=SR)
    min_len = min(len(a), len(b))
    i0 = max(0, int(round((from_s or 0.0) * SR)))
    i1 = min(min_len, int(round(to_s * SR))) if to_s is not None else min_len
    if i1 - i0 < int(0.4 * SR):
        raise ValueError("A/B slice must be at least 0.4s long for reliable loudness measurement")
    sa = a[i0:i1]
    sb = b[i0:i1]

    if float(np.max(np.abs(sa))) < 1e-6 or float(np.max(np.abs(sb))) < 1e-6:
        raise ValueError("Cannot loudness-match A/B: one or both clips are silent in the requested window")

    lufs_a, tp_a = _measure_array_lufs(sa, SR)
    lufs_b, tp_b = _measure_array_lufs(sb, SR)
    if not (math.isfinite(lufs_a) and math.isfinite(lufs_b)) or lufs_a < -65.0 or lufs_b < -65.0:
        raise ValueError(f"Loudness unmeasurable in window (A={lufs_a}, B={lufs_b}); use a longer/active window")

    gain_a = target_lufs - lufs_a
    gain_b = target_lufs - lufs_b

    # Common headroom guard so neither clip clips or needs nonlinear limiting
    max_ceil_lin = _db_to_lin(-1.0)
    pk_a = float(np.max(np.abs(sa))) * _db_to_lin(gain_a)
    pk_b = float(np.max(np.abs(sb))) * _db_to_lin(gain_b)
    worst_pk = max(pk_a, pk_b)
    headroom_trim_db = 0.0
    if worst_pk > max_ceil_lin:
        headroom_trim_db = 20.0 * math.log10(max_ceil_lin / worst_pk)
        gain_a += headroom_trim_db
        gain_b += headroom_trim_db

    ma = sa * _db_to_lin(gain_a)
    mb = sb * _db_to_lin(gain_b)
    m_lufs_a, m_tp_a = _measure_array_lufs(ma, SR)
    m_lufs_b, m_tp_b = _measure_array_lufs(mb, SR)
    delta_lu = abs(m_lufs_a - m_lufs_b)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    gap_n = max(0, int(round(gap_s * SR)))
    gap = np.zeros((gap_n, 2), dtype=np.float64)
    concat = np.vstack([ma, gap, mb])
    sf.write(str(out_path), concat, SR, subtype="PCM_24")

    split_files = None
    if split:
        p_a = out_path.with_name(out_path.stem + "_A.wav")
        p_b = out_path.with_name(out_path.stem + "_B.wav")
        sf.write(str(p_a), ma, SR, subtype="PCM_24")
        sf.write(str(p_b), mb, SR, subtype="PCM_24")
        split_files = {"a": str(p_a), "b": str(p_b)}

    dur_seg = len(ma) / float(SR)
    actual_gap = gap_n / float(SR)
    return {
        "out": str(out_path),
        "out_sha256": digest(out_path),
        "split_files": split_files,
        "source_window_s": [round(i0 / float(SR), 4), round(i1 / float(SR), 4)],
        "boundaries_s": {
            "a": [0.0, round(dur_seg, 4)],
            "gap": [round(dur_seg, 4), round(dur_seg + actual_gap, 4)],
            "b": [round(dur_seg + actual_gap, 4), round(2.0 * dur_seg + actual_gap, 4)],
        },
        "marker_tone": False,
        "requested_target_lufs": target_lufs,
        "effective_target_lufs": round(target_lufs + headroom_trim_db, 2),
        "headroom_trim_db": round(headroom_trim_db, 2),
        "original_lufs": {"a": round(lufs_a, 2), "b": round(lufs_b, 2)},
        "gain_db_applied": {"a": round(gain_a, 2), "b": round(gain_b, 2)},
        "matched_lufs": {"a": round(m_lufs_a, 2), "b": round(m_lufs_b, 2)},
        "matched_tp_dbtp": {"a": round(m_tp_a, 2), "b": round(m_tp_b, 2)},
        "delta_lu": round(delta_lu, 3),
        "within_0_3_lu": bool(delta_lu <= 0.3),
    }


def finish(
    video: Path,
    folder: Path,
    out: Path,
    freeze_tracks: Optional[Sequence[str]] = None,
    update_locks: bool = False,
    ignore_locks: bool = False,
    video_profile_path: Optional[Path] = None,
    skip_critic: bool = False,
    remotion: bool = False,
    remotion_mode: str = "mastered",
    remotion_start_frame: int = 0,
    remotion_fps: Optional[str] = None,
    export_stems: bool = False,
) -> Dict[str, Any]:
    meta = json.loads(call("ffprobe", "-v", "error", "-show_streams", "-of", "json", video))["streams"]
    v = next(x for x in meta if x["codec_type"] == "video")
    if abs(float(v.get("start_time", 0))) > 0.001:
        raise ValueError("Normalize timestamps on a working copy")
    dur_s = float(v["duration"])
    n = round(dur_s * SR)

    plan_path = folder / "mix.json"
    plan = json.loads(plan_path.read_text("utf-8-sig"))
    routing = resolve_routing(folder, plan)
    rendered = render_buses(folder, n, plan, routing, sr=SR)
    speech_segments = rendered["speech_segments"]
    duck_regions = rendered["duck_regions"]

    has_target_audio = any(x["codec_type"] == "audio" for x in meta)
    if has_target_audio and not rendered["has_voice"] and plan.get("discard_target_audio") is not True:
        raise ValueError("Preserve target audio or explicitly authorize discard in mix.json")
    if (speech_segments or duck_regions) and not rendered["has_voice"]:
        raise ValueError("Missing voice stem while mix.json defines speech_segments/duck_regions")
    if not np.any(rendered["music_pre_duck"]) and not np.any(rendered["fx_bus"]):
        raise ValueError("Silent score")

    lock_report = verify_locks(folder, rendered)
    if lock_report["has_locks"] and not lock_report["ok"] and not ignore_locks:
        raise RuntimeError("Frozen stem verification failed: " + "; ".join(lock_report["errors"]))

    out.mkdir(exist_ok=False)
    hashes: Dict[str, str] = {"video": digest(video), "mix.json": digest(plan_path)}
    hashes.update(rendered["track_hashes"])
    hashes["music_pre_duck"] = rendered["music_pre_duck_sha256"]

    reports: Dict[str, Any] = {}
    target_lufs = float(plan.get("lufs", -14.3))
    ceiling_db = float(plan.get("ceiling", -1.35))
    max_enc_tp = float(plan.get("max_true_peak_dbtp", -0.9))

    for name, x in [("music", rendered["music_pre_duck"]), ("full", rendered["full_pre_master"])]:
        wav = out / (name + ".wav")
        mp4 = out / (name + ".mp4")
        cur_ceil = ceiling_db
        enc_rep: Dict[str, Any] = {}
        for attempt in range(3):
            mastered = mix.calibrate_lufs_and_limit(x, target_lufs=target_lufs, ceil_db=cur_ceil) if np.any(x) else x
            sf.write(wav, mastered, SR, subtype="PCM_24")
            if mp4.exists():
                mp4.unlink()
            call(
                "ffmpeg", "-n", "-v", "error", "-i", video, "-i", wav,
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart",
                mp4,
            )
            enc_rep = mix.measure_lufs_ffmpeg(str(mp4))
            try:
                enc_tp = float(enc_rep.get("input_tp", -99.0))
            except Exception:
                enc_tp = -99.0
            if enc_tp <= max_enc_tp or not np.any(x):
                break
            # AAC inter-sample overshoot guard: pull WAV ceiling down cleanly and re-encode
            overshoot = enc_tp - max_enc_tp
            cur_ceil = round(cur_ceil - overshoot - 0.30, 2)
        reports[name] = enc_rep

    saved_locks = None
    if freeze_tracks:
        saved_locks = save_locks(folder, freeze_tracks, rendered, baseline_out=out, overwrite=update_locks)
        lock_report = verify_locks(folder, rendered)

    audit_report = None
    if not skip_critic:
        vprof = (
            json.loads(video_profile_path.read_text("utf-8-sig"))
            if (video_profile_path and video_profile_path.exists())
            else None
        )
        bpm_val = plan.get("bpm")
        if not bpm_val and vprof and vprof.get("tempo_candidates"):
            top_c = vprof["tempo_candidates"][0]
            if not top_c.get("free_timing_recommended"):
                bpm_val = top_c.get("bpm")
        extra_masters = []
        if np.any(rendered["music_pre_duck"]):
            extra_masters.append({"name": "music", "wav": out / "music.wav", "encoded": out / "music.mp4"})
        audit_report = critic.audit_mix(
            audio_path=out / "full.wav",
            encoded_path=out / "full.mp4",
            accompaniment_audio=rendered["accompaniment"],
            voice_audio=rendered["voice_bus"],
            speech_segments=speech_segments,
            tonal_stems=rendered["tonal_stems"],
            bpm=bpm_val,
            t0_s=float(plan.get("t0_s", 0.0)),
            video_profile=vprof,
            expected_duration_s=dur_s,
            target_lufs=target_lufs,
            max_true_peak_dbtp=max_enc_tp,
            lock_errors=lock_report.get("errors", []) if not ignore_locks else [],
            out_png=out / "audit_spectrogram.png",
            music_bus_audio=rendered["music_post_duck"],
            music_stems_pre_duck=rendered["music_stems_pre_duck"],
            music_stems_post_duck=rendered["music_stems_post_duck"],
            duck_curve_db=rendered["duck_curve_db"] if rendered["ducking_applied"] else None,
            extra_masters=extra_masters,
        )
        # Bind the machine audit to the exact files an agent may later report hearing.
        audit_report["review_inputs"] = {
            "video": hashes["video"],
            "stage": (plan.get("provenance") or {}).get("stage"),
            **{name: digest(out / name) for name in ("full.mp4","music.mp4","full.wav","music.wav")},
        }
        (out / "audit.json").write_text(json.dumps(audit_report, indent=2), encoding="utf-8")

    # Backward-compatible `review` summary while strictly separating machine checks from listening
    if audit_report is None:
        review_str = "machine_audit_skipped_awaiting_listening_check"
    elif audit_report["status"] == "FAIL":
        review_str = "machine_audit_failed_fix_before_delivery"
    elif audit_report["status"] == "WARN":
        review_str = "machine_audit_warn_listen_and_verify"
    else:
        review_str = "machine_audit_passed_record_listening_check"

    remotion_report = None
    if remotion:
        vtiming = remotion_exp.probe_video_timing(video)
        remotion_report = remotion_exp.export_remotion_bundle(
            out_dir=out / "remotion",
            video_timing=vtiming,
            rendered=rendered,
            mastered_full_wav=out / "full.wav",
            plan=plan,
            mode=remotion_mode,
            start_frame_offset=remotion_start_frame,
            fps_override=remotion_fps,
        )

    nle_report = None
    if export_stems:
        nle_report = remotion_exp.export_nle_stems(
            out_dir=out / "stems_nle",
            rendered=rendered,
            mastered_full_wav=out / "full.wav",
            mastered_music_wav=out / "music.wav",
        )

    speech_dur_s = round(sum(max(0.0, float(s["end"]) - float(s["start"])) for s in speech_segments), 3)
    duck_dur_s = round(sum(max(0.0, float(r["end"]) - float(r["start"])) for r in duck_regions), 3)
    transcript_dur_s = None
    if video_profile_path and video_profile_path.exists():
        try:
            vp_tmp = json.loads(video_profile_path.read_text("utf-8-sig"))
            transcript_dur_s = vp_tmp.get("speech", {}).get("speech_duration_s")
        except Exception:
            pass

    return {
        "hashes": hashes,
        "encoded_audio": reports,
        "music_pre_duck_sha256": rendered["music_pre_duck_sha256"],
        "ducking_applied": rendered["ducking_applied"],
        "music_bus_glue": rendered["music_bus_glue"],
        "timing_coverage": {
            "duration_s": round(dur_s, 3),
            "transcript_duration_s": transcript_dur_s,
            "speech_segments_count": len(speech_segments),
            "speech_segments_duration_s": speech_dur_s,
            "duck_regions_count": len(duck_regions),
            "duck_regions_duration_s": duck_dur_s,
        },
        "provenance": plan.get("provenance"),
        "routing": {
            "tracks": [
                {k: t.get(k) for k in ("id", "rel_file", "bus", "gain_db", "mute", "source", "source_id", "role", "generator", "version", "license", "sha256")}
                for t in rendered["tracks"]
            ],
            "events": [
                {k: e.get(k) for k in ("id", "rel_file", "bus", "frame", "fps", "time_s", "start_sample", "source", "source_id", "role", "generator", "version", "license", "sha256")}
                for e in rendered["events"]
            ],
        },
        "locks": saved_locks or lock_report,
        "audit": audit_report,
        "remotion": remotion_report,
        "nle_stems": nle_report,
        "audition_scope": {
            "heard_segments": [],
            "note": "Machine checks do not equal listening review. Record heard file hashes and [start_s, end_s] after listening.",
        },
        "review": review_str,
    }


def _split_csv(val: Optional[str]) -> Optional[List[str]]:
    if not val:
        return None
    return [x.strip() for x in val.split(",") if x.strip()]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="ReelCue local scoring utilities")
    sub = p.add_subparsers(dest="action", required=True)

    sp = sub.add_parser("profile", help="Optional numeric audio profile (for non-listening agents or BPM cross-check)")
    sp.add_argument("file", type=Path)

    sk = sub.add_parser("kits", help="Shortlist SampleRadar kits by BPM and roles")
    sk.add_argument("bpm", type=float)
    sk.add_argument("roles", nargs="+")
    sk.add_argument("--seed")

    sfr = sub.add_parser("freeze", help="Lock SHA256 hashes of approved stems and pre-duck music bus")
    sfr.add_argument("folder", type=Path)
    sfr.add_argument("--tracks", required=True, help="Comma-separated track IDs to freeze (e.g. drums,bass)")
    sfr.add_argument("--video", type=Path, default=None)
    sfr.add_argument("--baseline-out", type=Path, default=None)
    sfr.add_argument("--update-locks", action="store_true", help="Explicitly overwrite an existing lock baseline")

    sa = sub.add_parser("audition", help="Render a fast DAW-style slice (solo/mute/video or exact master slice)")
    sa.add_argument("folder", type=Path)
    sa.add_argument("--from", dest="from_s", type=float, required=True)
    sa.add_argument("--to", dest="to_s", type=float, required=True)
    sa.add_argument("--out", type=Path, required=True)
    sa.add_argument("--only", default=None, help="Comma-separated track IDs or bus names to solo")
    sa.add_argument("--mute", default=None, help="Comma-separated track IDs or bus names to mute")
    sa.add_argument("--video", type=Path, default=None)
    sa.add_argument("--mastered-from", type=Path, default=None, help="Exact sample slice from an already-rendered WAV")

    sab = sub.add_parser("ab", help="Gain-only loudness-matched A/B comparison (no beep by default)")
    sab.add_argument("file_a", type=Path)
    sab.add_argument("file_b", type=Path)
    sab.add_argument("--out", type=Path, required=True)
    sab.add_argument("--from", dest="from_s", type=float, default=None)
    sab.add_argument("--to", dest="to_s", type=float, default=None)
    sab.add_argument("--target-lufs", type=float, default=-16.0)
    sab.add_argument("--gap-s", type=float, default=0.8)
    sab.add_argument("--split", action="store_true", help="Also write matched *_A.wav and *_B.wav separately")

    sf_p = sub.add_parser("finish", help="Render final mastered music & full mixes with audit & lock checks")
    for name in ("video", "folder", "out"):
        sf_p.add_argument(name, type=Path)
    sf_p.add_argument("--freeze", default=None, help="Comma-separated track IDs to freeze after rendering")
    sf_p.add_argument("--update-locks", action="store_true")
    sf_p.add_argument("--ignore-locks", action="store_true")
    sf_p.add_argument("--video-profile", type=Path, default=None)
    sf_p.add_argument("--skip-critic", action="store_true")
    sf_p.add_argument("--remotion", action="store_true", help="Export frame-locked Remotion manifest + <ReelCueAudio /> TSX")
    sf_p.add_argument("--remotion-mode", choices=("mastered", "editable-stems"), default="mastered")
    sf_p.add_argument("--remotion-start-frame", type=int, default=0)
    sf_p.add_argument("--remotion-fps", default=None, help="Optional FPS override (e.g. 60 or 30000/1001)")
    sf_p.add_argument("--export-stems", action="store_true", help="Export 0-frame-aligned 24-bit WAV stems for NLEs")

    sr_p = sub.add_parser("remotion", help="Export Remotion bundle from an existing stems folder and rendered master")
    sr_p.add_argument("video", type=Path)
    sr_p.add_argument("folder", type=Path)
    sr_p.add_argument("master_wav", type=Path)
    sr_p.add_argument("out_dir", type=Path)
    sr_p.add_argument("--mode", choices=("mastered", "editable-stems"), default="mastered")
    sr_p.add_argument("--start-frame", type=int, default=0)
    sr_p.add_argument("--fps", default=None)

    args = p.parse_args()
    if args.action == "profile":
        result = profile(args.file)
    elif args.action == "kits":
        result = kits(args.bpm, args.roles, args.seed)
    elif args.action == "freeze":
        result = freeze_cmd(
            args.folder,
            _split_csv(args.tracks) or [],
            video=args.video,
            baseline_out=args.baseline_out,
            update_locks=args.update_locks,
        )
    elif args.action == "audition":
        result = audition(
            args.folder,
            from_s=args.from_s,
            to_s=args.to_s,
            out_path=args.out,
            only=_split_csv(args.only),
            mute=_split_csv(args.mute),
            video=args.video,
            mastered_from=args.mastered_from,
        )
    elif args.action == "ab":
        result = ab_compare(
            args.file_a,
            args.file_b,
            out_path=args.out,
            from_s=args.from_s,
            to_s=args.to_s,
            target_lufs=args.target_lufs,
            gap_s=args.gap_s,
            split=args.split,
        )
    elif args.action == "remotion":
        vtiming = remotion_exp.probe_video_timing(args.video)
        plan_path = args.folder / "mix.json"
        plan = json.loads(plan_path.read_text("utf-8-sig")) if plan_path.exists() else {}
        routing = resolve_routing(args.folder, plan)
        n = round(float(vtiming["duration_s"]) * SR)
        rendered = render_buses(args.folder, n, plan, routing, sr=SR)
        result = remotion_exp.export_remotion_bundle(
            out_dir=args.out_dir,
            video_timing=vtiming,
            rendered=rendered,
            mastered_full_wav=args.master_wav,
            plan=plan,
            mode=args.mode,
            start_frame_offset=args.start_frame,
            fps_override=args.fps,
        )
    else:
        result = finish(
            args.video,
            args.folder,
            args.out,
            freeze_tracks=_split_csv(args.freeze),
            update_locks=args.update_locks,
            ignore_locks=args.ignore_locks,
            video_profile_path=args.video_profile,
            skip_critic=args.skip_critic,
            remotion=args.remotion,
            remotion_mode=args.remotion_mode,
            remotion_start_frame=args.remotion_start_frame,
            remotion_fps=args.remotion_fps,
            export_stems=args.export_stems,
        )
    print(json.dumps(result, indent=2, allow_nan=False))
