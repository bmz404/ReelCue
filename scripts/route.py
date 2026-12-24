"""Plan a ReelCue job and check the scope of agent-reported listening. Offline, read-only."""
import argparse
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path


def execution(job, can_render, can_author, source):
    """The caller checks tool access and permission. No model names imply capabilities."""
    if job in ("director", "review"):
        return job, []
    missing = []
    if job == "original" and not can_author:
        missing.append("original_native_stems")
    if job == "edit" and source != "native":
        missing.append("existing_native_stems")
    if job == "mix" and source == "none":
        missing.append("authorized_source_audio")
    if not can_render:
        missing.append("render_and_qc")
    return ("blocked" if missing else job), missing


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


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def receipt(path, records, hearing):
    sha = digest(path)
    stream, seconds = probe(path)
    result = dict(file=path.name, sha256=sha, stream=stream, duration_s=seconds,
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
            raise ValueError(f"Invalid reported listening interval for {path.name}")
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
    p.add_argument("--can-render", action="store_true", help="Permitted render and QC tools ready")
    p.add_argument("--can-author-stems", action="store_true",
                   help="A permitted method can originate separate native instrument tracks")
    p.add_argument("--source", choices=["native", "separated", "flat", "none"], default="none")
    p.add_argument("--hearing", choices=["unknown", "available", "unavailable"], default="unknown")
    p.add_argument("--media", type=Path, action="append", default=[])
    p.add_argument("--evidence", type=Path, help="Trusted local listening notes keyed by SHA-256")
    a = p.parse_args()
    mode, missing = execution(a.job, a.can_render, a.can_author_stems, a.source)
    try:
        notes = json.loads(a.evidence.read_text(encoding="utf-8-sig")) if a.evidence else {}
        if not isinstance(notes, dict):
            raise ValueError("Expected notes keyed by SHA-256")
        items = [receipt(path, notes, a.hearing) for path in a.media]
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    print(json.dumps(dict(job=a.job, execution=mode, missing=missing, source=a.source,
                          review_unheard="measure" if a.hearing == "unavailable" else "try_listening",
                          files=items, evidence_type="agent_reported"), indent=2))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
