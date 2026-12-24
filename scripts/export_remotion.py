"""
ReelCue Remotion & NLE Exporter (`export_remotion.py`)
Generates frame-locked Remotion assets (`reelcue-manifest.json` + `ReelCueAudio.tsx` using
`@remotion/media`) and zero-frame-aligned 24-bit WAV NLE stem folders (`stems_nle/`).

Modes:
  - `mastered` (default): Exports a single mastered `full_master.wav` track (already ducked &
    loudness-calibrated). Eliminates double-ducking and reminds Remotion compositions to mute
    the source `<Video muted />` so original audio never plays twice.
  - `editable-stems`: Exports unmastered, pre-duck stems + discrete frame-bound SFX events plus
    a single frame-indexed `duckCurve` applied ONCE inside `<ReelCueAudio />`. Explicitly flags
    `mastered: false` and `ducked: false` on source audio so downstream code never double-ducks.
"""
import argparse
import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import soundfile as sf


SR = 48000


def parse_fps(val: Any) -> Tuple[float, str]:
    if isinstance(val, (int, float)):
        f = float(val)
        return f, (f"{int(round(f))}/1" if abs(f - round(f)) < 1e-6 else f"{f:.6f}")
    s = str(val).strip()
    if "/" in s:
        a, b = s.split("/", 1)
        return float(a) / max(1e-9, float(b)), s
    f = float(s)
    return f, s


def probe_video_timing(video_path: Path) -> Dict[str, Any]:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video_path)]
    )
    info = json.loads(out)
    v = next(s for s in info.get("streams", []) if s.get("codec_type") == "video")
    a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    fps_str = v.get("avg_frame_rate") or v.get("r_frame_rate") or "60/1"
    if fps_str == "0/0":
        fps_str = v.get("r_frame_rate") or "60/1"
    fps_val, fps_rat = parse_fps(fps_str)
    dur_s = float(v.get("duration") or info.get("format", {}).get("duration") or 0.0)
    start_time_s = float(v.get("start_time") or 0.0)
    return {
        "fps": fps_val,
        "fps_rational": fps_rat,
        "duration_s": dur_s,
        "duration_in_frames": max(1, int(round(dur_s * fps_val))),
        "start_time_s": start_time_s,
        "source_has_audio": a is not None,
    }


def _build_duck_keyframes(
    duck_regions: Sequence[Dict[str, Any]],
    fps: float,
    total_frames: int,
    duck_db: float = -8.5,
    pre_s: float = 0.22,
    post_s: float = 0.28,
    ramp_s: float = 0.08,
    start_frame_offset: int = 0,
) -> List[Dict[str, Any]]:
    """Build compact piecewise-linear Remotion frame keyframes supporting per-region gain_db."""
    if not duck_regions:
        return []
    # Expand intervals preserving per-region gain_db
    intervals = sorted(
        (
            max(0.0, float(s["start"]) - float(s.get("pre_s", pre_s))),
            float(s["end"]) + float(s.get("post_s", post_s)),
            float(s.get("gain_db", duck_db)),
        )
        for s in duck_regions
    )
    merged: List[Tuple[float, float, float]] = []
    for s0, s1, gdb in intervals:
        if merged and s0 <= merged[-1][1] + ramp_s and abs(gdb - merged[-1][2]) < 0.25:
            merged[-1] = (merged[-1][0], max(merged[-1][1], s1), min(merged[-1][2], gdb))
        else:
            merged.append((s0, s1, gdb))

    pts: List[Tuple[int, float]] = [(start_frame_offset, 1.0)]
    for s0, s1, gdb in merged:
        duck_lin = round(10.0 ** (gdb / 20.0), 4)
        f_pre = start_frame_offset + max(0, int(round((s0 - ramp_s) * fps)))
        f_in = start_frame_offset + max(0, int(round(s0 * fps)))
        f_out = start_frame_offset + min(total_frames, int(round(s1 * fps)))
        f_post = start_frame_offset + min(total_frames, int(round((s1 + ramp_s) * fps)))
        if f_in <= f_pre:
            f_in = f_pre + 1
        if f_out <= f_in:
            f_out = f_in + 1
        if f_post <= f_out:
            f_post = f_out + 1
        pts.extend([(f_pre, 1.0), (f_in, duck_lin), (f_out, duck_lin), (f_post, 1.0)])
    pts.append((start_frame_offset + total_frames, 1.0))

    clean: List[Dict[str, Any]] = []
    for f, v in pts:
        if clean and f <= clean[-1]["frame"]:
            clean[-1]["volume"] = min(clean[-1]["volume"], v)
        else:
            clean.append({"frame": int(f), "volume": float(v)})
    return clean


def _generate_tsx(manifest_filename: str) -> str:
    return f"""import React from "react";
import {{ Sequence, interpolate, staticFile }} from "remotion";
import {{ Audio }} from "@remotion/media";
import manifest from "./{manifest_filename}";

type DuckPoint = {{ frame: number; volume: number }};

const evalDuckCurve = (frame: number, curve: DuckPoint[]): number => {{
  if (!curve || curve.length < 2) return 1;
  const inputRange = curve.map((p) => p.frame);
  const outputRange = curve.map((p) => p.volume);
  return interpolate(frame, inputRange, outputRange, {{
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  }});
}};

export interface ReelCueAudioProps {{
  /** Optional relative folder under Remotion's public/ directory (default: "reelcue") */
  publicDir?: string;
  /** Optional extra timeline frame offset if embedding inside a larger composition */
  frameOffset?: number;
}}

/**
 * Auto-generated by ReelCue ({manifest_filename}).
 * Mode: {manifest_filename} controls whether a single mastered mix or editable stems are played.
 * IMPORTANT: When manifest.muteOriginalVideoAudio is true, pass `muted` to your <Video /> / <OffthreadVideo />
 * component so the original video audio stream is not played twice.
 */
export const ReelCueAudio: React.FC<ReelCueAudioProps> = ({{
  publicDir = "reelcue",
  frameOffset = 0,
}}) => {{
  const baseOffset = (manifest.startFrameOffset || 0) + frameOffset;

  return (
    <>
      {{manifest.tracks.map((track) => {{
        const srcPath = publicDir ? `${{publicDir}}/${{track.file}}` : track.file;
        const fromFrame = baseOffset + track.startFrame;
        const duration = Math.max(1, track.durationInFrames);
        const baseGain = Math.pow(10, (track.gainDb || 0) / 20);
        const shouldDuck =
          manifest.mode === "editable-stems" &&
          track.bus === "music" &&
          !track.ducked &&
          manifest.duckCurve.length >= 2;

        return (
          <Sequence key={{track.id}} from={{fromFrame}} durationInFrames={{duration}}>
            <Audio
              src={{staticFile(srcPath)}}
              volume={{(f) => {{
                const absFrame = fromFrame + f;
                const duck = shouldDuck ? evalDuckCurve(absFrame, manifest.duckCurve) : 1;
                return Math.max(0, Math.min(2, baseGain * duck));
              }}}}
            />
          </Sequence>
        );
      }})}}
    </>
  );
}};
"""


def export_remotion_bundle(
    out_dir: Path,
    video_timing: Dict[str, Any],
    rendered: Dict[str, Any],
    mastered_full_wav: Path,
    plan: Dict[str, Any],
    mode: str = "mastered",
    start_frame_offset: int = 0,
    fps_override: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Export Remotion-ready `reelcue-manifest.json`, `ReelCueAudio.tsx`, and audio files under `out_dir`.
    """
    if mode not in ("mastered", "editable-stems"):
        raise ValueError(f"Unsupported Remotion mode: {mode} (expected mastered | editable-stems)")

    out_dir = Path(out_dir)
    audio_dir = out_dir / "public" / "reelcue"
    audio_dir.mkdir(parents=True, exist_ok=True)

    if fps_override is not None:
        fps_val, fps_rat = parse_fps(fps_override)
    else:
        fps_val, fps_rat = float(video_timing["fps"]), str(video_timing["fps_rational"])

    dur_s = float(video_timing["duration_s"])
    total_frames = max(1, int(round(dur_s * fps_val)))
    if "duck_regions" in plan and plan["duck_regions"] is not None:
        speech = list(plan["duck_regions"])
    else:
        speech = list(plan.get("speech_segments") or plan.get("speech") or [])
    duck_db = float(plan.get("duck_db", -8.5))

    tracks_out: List[Dict[str, Any]] = []
    duck_curve: List[Dict[str, Any]] = []

    if mode == "mastered":
        dst = audio_dir / "full_master.wav"
        shutil.copy2(mastered_full_wav, dst)
        tracks_out.append({
            "id": "full_master",
            "file": "full_master.wav",
            "bus": "master",
            "startFrame": 0,
            "durationInFrames": total_frames,
            "gainDb": 0.0,
            "mastered": True,
            "ducked": bool(rendered.get("ducking_applied")),
        })
        notes = (
            "Single mastered track (already EBU R128 calibrated and dialogue-ducked when speech is present). "
            "Mute original <Video muted /> so embedded audio is not played twice."
        )
    else:
        # Editable stems mode: pre-duck unmastered music bus + discrete SFX events + optional voice bus
        # Guarantee ducking is applied ONCE (inside Remotion via duckCurve), NEVER double-ducked!
        music_pre = rendered["music_pre_duck"]
        if np.any(music_pre):
            sf.write(str(audio_dir / "music_pre_duck.wav"), music_pre, SR, subtype="PCM_24")
            tracks_out.append({
                "id": "music_pre_duck",
                "file": "music_pre_duck.wav",
                "bus": "music",
                "startFrame": 0,
                "durationInFrames": total_frames,
                "gainDb": 0.0,
                "mastered": False,
                "ducked": False,
            })

        # Export non-event FX stems as fx_base.wav if any exist
        fx_stems = [t for t in rendered.get("tracks", []) if t["bus"] == "fx" and t.get("active")]
        if fx_stems:
            fx_base = np.zeros_like(music_pre)
            for t in fx_stems:
                x, _ = sf.read(t["file"], dtype="float64", always_2d=True)
                fx_base += x * (10.0 ** (float(t.get("gain_db", 0.0)) / 20.0))
            if np.any(fx_base):
                sf.write(str(audio_dir / "fx_base.wav"), fx_base, SR, subtype="PCM_24")
                tracks_out.append({
                    "id": "fx_base",
                    "file": "fx_base.wav",
                    "bus": "fx",
                    "startFrame": 0,
                    "durationInFrames": total_frames,
                    "gainDb": 0.0,
                    "mastered": False,
                    "ducked": False,
                })

        # Export discrete frame-bound SFX events so picture edits can shift a single event's startFrame!
        for ev in rendered.get("events", []):
            if not ev.get("active"):
                continue
            src_p = Path(ev["file"])
            ev_name = f"event_{ev['id']}.wav"
            clip, rate = sf.read(str(src_p), dtype="float64", always_2d=True)
            if clip.shape[1] == 1:
                clip = np.repeat(clip, 2, axis=1)
            sf.write(str(audio_dir / ev_name), clip, rate, subtype="PCM_24")
            ev_dur_s = len(clip) / float(rate)
            ev_start_s = max(0.0, float(ev["time_s"]) - float(ev.get("peak_offset_s", 0.0)))
            ev_start_frame = int(round(ev_start_s * fps_val))
            ev_frames = max(1, int(math.ceil(ev_dur_s * fps_val)))
            tracks_out.append({
                "id": f"event_{ev['id']}",
                "eventId": ev["id"],
                "file": ev_name,
                "bus": ev["bus"],
                "startFrame": ev_start_frame,
                "targetFrame": int(round(float(ev["time_s"]) * fps_val)),
                "peakOffsetSeconds": float(ev.get("peak_offset_s", 0.0)),
                "durationInFrames": ev_frames,
                "gainDb": float(ev.get("gain_db", 0.0)),
                "mastered": False,
                "ducked": False,
            })

        voice_bus = rendered.get("voice_bus")
        if voice_bus is not None and np.any(voice_bus):
            sf.write(str(audio_dir / "voice.wav"), voice_bus, SR, subtype="PCM_24")
            tracks_out.append({
                "id": "voice",
                "file": "voice.wav",
                "bus": "voice",
                "startFrame": 0,
                "durationInFrames": total_frames,
                "gainDb": 0.0,
                "mastered": False,
                "ducked": False,
            })

        duck_curve = _build_duck_keyframes(
            speech_segments=speech,
            fps=fps_val,
            total_frames=total_frames,
            duck_db=duck_db,
            start_frame_offset=start_frame_offset,
        )
        notes = (
            "Editable unmastered stems mode: music_pre_duck.wav is un-ducked and duckCurve applies dialogue ducking ONCE "
            "inside <ReelCueAudio />. Note: linear sum of unmastered stems does not equal nonlinear bus-limited master."
        )

    manifest = {
        "schemaVersion": "reelcue.remotion.v1",
        "mode": mode,
        "fps": round(fps_val, 6),
        "fpsRational": fps_rat,
        "durationSeconds": round(dur_s, 4),
        "durationInFrames": total_frames,
        "startFrameOffset": int(start_frame_offset),
        "bpm": plan.get("bpm"),
        "muteOriginalVideoAudio": bool(video_timing.get("source_has_audio") or rendered.get("has_voice")),
        "duckingAppliedInRemotion": bool(mode == "editable-stems" and len(duck_curve) >= 2),
        "duckingBakedIntoAudio": bool(mode == "mastered" and rendered.get("ducking_applied")),
        "duckCurve": duck_curve,
        "tracks": tracks_out,
        "notes": notes,
    }

    manifest_path = out_dir / "reelcue-manifest.json"
    tsx_path = out_dir / "ReelCueAudio.tsx"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    tsx_path.write_text(_generate_tsx("reelcue-manifest.json"), encoding="utf-8")

    return {
        "mode": mode,
        "dir": str(out_dir),
        "manifest": str(manifest_path),
        "tsx": str(tsx_path),
        "audio_dir": str(audio_dir),
        "track_count": len(tracks_out),
        "fps": manifest["fps"],
        "fps_rational": fps_rat,
        "duration_in_frames": total_frames,
        "start_frame_offset": int(start_frame_offset),
    }


def export_nle_stems(
    out_dir: Path,
    rendered: Dict[str, Any],
    mastered_full_wav: Path,
    mastered_music_wav: Path,
) -> Dict[str, Any]:
    """Export 0-frame-aligned 48 kHz 24-bit WAV stems for Premiere / DaVinci Resolve / CapCut."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    exported: List[str] = []

    for tr in rendered.get("tracks", []):
        if not tr.get("active"):
            continue
        dst = out_dir / f"stem_{tr['bus']}_{tr['id']}.wav"
        x, rate = sf.read(tr["file"], dtype="float64", always_2d=True)
        sf.write(str(dst), x * (10.0 ** (float(tr.get("gain_db", 0.0)) / 20.0)), rate, subtype="PCM_24")
        exported.append(dst.name)

    if np.any(rendered["music_pre_duck"]):
        p = out_dir / "bus_music_pre_duck.wav"
        sf.write(str(p), rendered["music_pre_duck"], SR, subtype="PCM_24")
        exported.append(p.name)

    if np.any(rendered["fx_bus"]):
        p = out_dir / "bus_fx.wav"
        sf.write(str(p), rendered["fx_bus"], SR, subtype="PCM_24")
        exported.append(p.name)

    if rendered.get("voice_bus") is not None and np.any(rendered["voice_bus"]):
        p = out_dir / "bus_voice.wav"
        sf.write(str(p), rendered["voice_bus"], SR, subtype="PCM_24")
        exported.append(p.name)

    shutil.copy2(mastered_music_wav, out_dir / "master_music.wav")
    shutil.copy2(mastered_full_wav, out_dir / "master_full.wav")
    exported.extend(["master_music.wav", "master_full.wav"])

    readme = (
        "ReelCue NLE Multi-Track Stems (48 kHz / 24-bit Stereo PCM WAV)\n"
        "==============================================================\n"
        "All files start at exact frame 0 (00:00:00:00) and match your video duration.\n\n"
        "- Drag `master_full.wav` alone for the ready-to-publish EBU R128 mastered mix.\n"
        "- OR drag `stem_*` / `bus_*` tracks together for manual mixing in Premiere / DaVinci / CapCut.\n"
        "  (Do not unmute `master_*` at the same time as `stem_*` / `bus_*` or you will double-sum!)\n"
        "- Note: `bus_music_pre_duck.wav` is un-ducked and unmastered.\n"
    )
    (out_dir / "README_IMPORT.txt").write_text(readme, encoding="utf-8")
    return {"dir": str(out_dir), "files": exported}
