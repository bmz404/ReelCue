"""Create a portable, editable Studio v3 project from an explicit ReelCue mix."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import soundfile as sf

import cue
import studio_contract as contract
from export_remotion import probe_video_timing


def export_studio(video, stems, output):
    video, stems, output = map(Path, (video, stems, output))
    if video.suffix.lower() != ".mp4" or output.suffix.lower() != ".reelcue":
        raise ValueError("Expected a target MP4 and a new .reelcue file")
    if output.exists():
        raise FileExistsError(output)
    timing = probe_video_timing(video)
    count = round(timing["duration_s"] * cue.SR)
    plan = json.loads((stems / "mix.json").read_text(encoding="utf-8-sig"))
    if not plan.get("tracks") or not isinstance(plan.get("events"), list):
        raise ValueError("Explicit tracks and events required")
    provenance = plan.get("provenance") or {}
    if provenance.get("stage") not in ("stage1", "stage2"):
        raise ValueError("Specify the production stage")
    routing = cue.resolve_routing(stems, plan)
    audio = cue.render_buses(stems, count, plan, routing)
    if timing["source_has_audio"] and not audio["has_voice"] and plan.get("discard_target_audio") is not True:
        raise ValueError("Protect target sound or explicitly authorize discard in mix.json")
    tracks = []
    metadata = {"format_version": 3, "title": video.stem, "duration": timing["duration_s"],
                "fps": timing["fps"], "tracks": tracks, "provenance": provenance,
                "bpm": plan.get("bpm"), "key": plan.get("key")}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as td:
        tmp = Path(td) / "studio.zip"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
            z.write(video, "video.mp4")
            for row in audio["tracks"] + audio["events"]:
                if not row["active"]:
                    continue
                tid = contract.check_id(row["id"])
                samples = cue._load_stereo_any(Path(row["file"]), target_sr=cue.SR)
                start = row.get("start_sample", 0)
                a, b = max(0, -start), max(0, start)
                length = min(len(samples) - a, count - b)
                if length <= 0:
                    raise ValueError("Event outside target edit: " + tid)
                aligned = np.zeros((count, 2), dtype="float32")
                aligned[b:b+length] = samples[a:a+length] * cue._db_to_lin(row["gain_db"])
                if not np.isfinite(aligned).all() or np.max(np.abs(aligned)) > 1:
                    raise ValueError("Invalid samples or clipping: " + tid)
                buf = io.BytesIO()
                sf.write(buf, aligned, cue.SR, format="WAV", subtype="PCM_24")
                data = buf.getvalue()
                info = {k: row[k] for k in ("id", "bus", "source", "source_id", "role", "license",
                                            "generator", "version", "start_sample", "parent_sha256",
                                            "parent_source_id", "derived_from") if row.get(k) is not None}
                info.update(name=tid, source_sha256=row["sha256"], sha256=hashlib.sha256(data).hexdigest())
                tracks.append(info)
                contract.guard(tracks, provenance, strict=True)
                z.writestr("stems/" + tid + ".wav", data)
            if not tracks or not any(t["bus"] == "music" for t in tracks):
                raise ValueError("No active music tracks")
            contract.validate_delivery(tracks, provenance)
            metadata["studio_state"] = {"duration": timing["duration_s"], "tracks": [
                {"id": t["id"], "val": 100, "muted": False, "solo": False} for t in tracks]}
            z.writestr("project.json", json.dumps(metadata, ensure_ascii=False))
        if output.exists():
            raise FileExistsError(output)
        os.replace(tmp, output)
    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("video", "stems", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(export_studio(args.video, args.stems, args.output), ensure_ascii=False))

