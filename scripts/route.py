"""Plan a ReelCue job and check the scope of agent-reported listening. Offline, read-only."""
import argparse
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path


def execution(
    job,
    can_render,
    can_author,
    source,
    stage=None,
    can_host_audio=False,
    can_external_audio=False,
    remake_approved=False,
    reference_music_ok=False,
):
    """The caller checks tool access and permission. No model names imply capabilities."""
    if job in ("director", "review"):
        return job, [], None, None

    missing = []
    music_route = None
    stem_route = None

    if job == "original" and stage == "stage1":
        if can_host_audio:
            music_route = "host_audio"
            stem_route = "separated_local" if source == "separated" else "dme"
        elif can_external_audio:
            music_route = "external_audio"
            stem_route = "separated_local" if source == "separated" else "dme"
        elif can_author:
            music_route = "fast_sketch"
            stem_route = "native"
        else:
            missing.append("stage1_music_capability")
        if not can_render:
            missing.append("render_and_qc")
        return ("blocked" if missing else job), missing, music_route, stem_route

    if job == "original" and stage == "stage2":
        music_route = "local_native_stems"
        stem_route = "native"
        if not remake_approved:
            missing.append("explicit_remake_authorization")
        if not reference_music_ok:
            missing.append("locked_stage1_reference_music")
        if not can_author:
            missing.append("original_native_stems")
        if not can_render:
            missing.append("render_and_qc")
        return ("blocked" if missing else job), missing, music_route, stem_route

    # Legacy behavior (no --stage passed): preserve exact v2.8.0 contract.
    if job == "original":
        if not can_author:
            missing.append("original_native_stems")
        else:
            music_route = "local_native_stems"
            stem_route = "native"
    if job == "edit":
        if source != "native":
            missing.append("existing_native_stems")
        else:
            stem_route = "native"
    if job == "mix":
        if source == "none":
            missing.append("authorized_source_audio")
        else:
            stem_route = {"native": "native", "separated": "separated_local", "flat": "dme"}.get(source)
    if not can_render:
        missing.append("render_and_qc")
    return ("blocked" if missing else job), missing, music_route, stem_route


def probe(path):
    """Check for an audio stream. Decoding or probing does not establish listening."""
    parts = ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
             "stream=duration:format=duration", "-of", "json", str(path.resolve())]
    try:
        result = subprocess.run(parts, capture_output=True, check=True, timeout=30)
        info = json.loads(result.stdout)
        if not info["streams"]:
            return "no_audio_stream", None
        value = info["streams"][0].get("duration")
        if value in (None, "N/A"):
            value = info["format"]["duration"]
        seconds = float(value)
        if math.isfinite(seconds) and seconds > 0:
            return "audio_stream", seconds
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        pass
    return "probe_unavailable", None


def decodable_master(path):
    """A reference is a complete, decodable audio-only WAV. This does not certify listening."""
    try:
        if path.suffix.lower() != ".wav" or path.is_symlink():
            return False
        with path.open("rb") as stream:
            header = stream.read(12)
        if header[:4] not in (b"RIFF", b"RF64") or header[8:] != b"WAVE":
            return False
        if header[:4] == b"RIFF" and int.from_bytes(header[4:8], "little") + 8 > path.stat().st_size:
            return False
        # Decode completely, requiring a finite, non-silent peak on at least one channel.
        result = subprocess.run(["ffmpeg", "-nostdin", "-nostats", "-v", "info", "-xerror",
                                 "-i", str(path.resolve()), "-map", "0:a:0",
                                 "-af", "astats=reset=0:measure_perchannel=none:measure_overall=Peak_level",
                                 "-f", "null", "-"], capture_output=True, timeout=120)
        return result.returncode == 0 and any(
            line.split(b"Peak level dB: ")[-1].lstrip(b"-")[:1].isdigit()
            for line in result.stderr.splitlines() if b"Parsed_astats_" in line and b"Peak level dB: " in line)
    except (OSError, subprocess.SubprocessError):
        return False


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def receipt(path, records, hearing):
    sha = digest(path)
    stream, seconds = probe(path)
    return listening_receipt(path.name, sha, stream, seconds, records, hearing)


def listening_receipt(name, sha, stream, seconds, records, hearing):
    """Compute coverage from reported intervals, also used when rechecking trial records."""
    result = dict(file=name, sha256=sha, stream=stream, duration_s=seconds,
                  heard_segments_s=[], observations=[], coverage="none")
    if stream == "no_audio_stream":
        return dict(result, route="visual_only")
    segments = records.get(sha, [])
    if not isinstance(segments, list):
        raise ValueError("Expected an array of [start_s, end_s, observation] per digest")
    for row in segments:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("Each reported interval needs a start, end and observation")
        start, end, note = row
        if (any(type(x) not in (int, float) or not math.isfinite(x) for x in (start, end))
                or not 0 <= start < end or (seconds and end > seconds + .001)
                or not isinstance(note, str) or not note.strip()):
            raise ValueError(f"Invalid reported listening interval for {name}")
        result["heard_segments_s"].append([start, end])
        result["observations"].append(note.strip())
    covered_until = 0
    gaps = []
    for start, end in sorted(result["heard_segments_s"]):
        if start > covered_until:
            gaps.append([covered_until, start])
        covered_until = max(covered_until, end)
    if seconds is not None and covered_until < seconds:
        gaps.append([covered_until, seconds])
    result["unheard_segments_s"] = gaps if seconds is not None else None
    if not segments:
        return dict(result, route="measure" if hearing == "unavailable" else "try_listening")
    whole = seconds is not None and not gaps
    return dict(result, coverage="whole_file" if whole else "intervals_only",
                route="reported_listening" if whole else "partial_review")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("job", choices=["director", "original", "edit", "mix", "review"])
    p.add_argument("--stage", choices=["stage1", "stage2"], default=None,
                   help="Two-stage original scoring mode: stage1 (fast draft) or stage2 (commercial native remake)")
    p.add_argument("--can-render", action="store_true", help="Permitted render and QC tools ready")
    p.add_argument("--can-author-stems", action="store_true",
                   help="A permitted method can originate separate native instrument tracks")
    p.add_argument("--can-host-audio", action="store_true",
                   help="Current host provides an authorized music generation tool (e.g. Sound)")
    p.add_argument("--can-external-audio", action="store_true",
                   help="An authorized external music service (e.g. Lyria) is available in this session")
    p.add_argument("--remake-approved", action="store_true",
                   help="User explicitly approved Stage 2 commercial native-stem remake after locking Stage 1")
    p.add_argument("--reference-music", type=Path, default=None,
                   help="Locked Stage 1 music-only master (e.g. out_vN/music.wav) used as Stage 2 Temp Track")
    p.add_argument("--source", choices=["native", "separated", "flat", "none"], default="none")
    p.add_argument("--hearing", choices=["unknown", "available", "unavailable"], default="unknown")
    p.add_argument("--media", type=Path, action="append", default=[])
    p.add_argument("--evidence", type=Path, help="Trusted local listening notes keyed by SHA-256")
    a = p.parse_args()

    if a.stage is not None and a.job != "original":
        p.error("--stage is only valid with the 'original' job")

    ref_info = None
    ref_ok = False
    if a.reference_music is not None and a.reference_music.is_file():
        ref_stream, ref_dur = probe(a.reference_music)
        ref_info = {
            "file": a.reference_music.name,
            "sha256": digest(a.reference_music),
            "stream": ref_stream,
            "duration_s": ref_dur,
        }
        ref_ok = (ref_stream == "audio_stream" and bool(ref_dur) and decodable_master(a.reference_music))

    mode, missing, music_route, stem_route = execution(
        a.job,
        a.can_render,
        a.can_author_stems,
        a.source,
        stage=a.stage,
        can_host_audio=a.can_host_audio,
        can_external_audio=a.can_external_audio,
        remake_approved=a.remake_approved,
        reference_music_ok=ref_ok,
    )
    try:
        notes = json.loads(a.evidence.read_text(encoding="utf-8-sig")) if a.evidence else {}
        if not isinstance(notes, dict):
            raise ValueError("Expected notes keyed by SHA-256")
        items = [receipt(path, notes, a.hearing) for path in a.media]
    except (OSError, ValueError) as exc:
        p.error(str(exc))

    payload = dict(
        job=a.job,
        execution=mode,
        missing=missing,
        source=a.source,
        review_unheard="measure" if a.hearing == "unavailable" else "try_listening",
        files=items,
        evidence_type="agent_reported",
    )
    if a.stage is not None:
        payload["stage"] = a.stage
        payload["music_route"] = music_route
        payload["stem_route"] = stem_route
        if ref_info is not None:
            payload["reference_music"] = ref_info
    elif a.job in ("original", "edit", "mix"):
        payload["stage"] = None
        payload["music_route"] = music_route
        payload["stem_route"] = stem_route

    print(json.dumps(payload, indent=2))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
