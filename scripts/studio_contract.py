"""Shared, dependency-free track validation for the Bridge and Skill."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

BUS = {"bus", "master", "mix", "full_mix", "stereo_mix", "bus_mix"}
NATIVE = {"native", "native_stem", "native_instrument"}
RESERVED = {"master", "full", "master_full", "master_music", "full_master", "music_pre_duck"}


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for buf in iter(lambda: stream.read(1 << 20), b""):
            h.update(buf)
    return h.hexdigest()


def check_id(value):
    if (not isinstance(value, str) or not re.fullmatch(r"[\w-][\w .-]{0,119}", value)
            or value.endswith((".", " ")) or value.lower() in RESERVED
            or re.match(r"^(?:ref(?:erence)?|temp[ _-]?track|bus|master)(?:[ _.-]|$)", value, re.I)):
        raise ValueError("Invalid, reference or aggregate track ID")
    return value


def active(row):
    return not (row.get("mute") or row.get("active") is False or row.get("enabled") is False)


def validate_delivery(rows, provenance):
    """Count independent rendered music tracks, never FX, voice or a repeated file."""
    if provenance.get("stage") != "stage2":
        return
    music = [r for r in rows if active(r) and r.get("bus") == "music"
             and r.get("source") in NATIVE and r.get("role") != "event"]
    hashes = [r.get("sha256") for r in music]
    if len(music) < 2 or not all(hashes) or len(set(hashes)) != len(hashes):
        raise ValueError("Expected independent native stems")


def guard(rows, provenance, *, strict=False):
    if not isinstance(provenance, dict):
        raise ValueError("Invalid provenance")
    stage = provenance.get("stage")
    if stage not in (None, "stage1", "stage2"):
        raise ValueError("Invalid production stage")
    ref = str(provenance.get("reference_music_sha256") or "").lower()
    if stage == "stage2" and not re.fullmatch("[a-f0-9]{64}", ref):
        raise ValueError("Stage 2 requires reference_music_sha256")
    seen, roles = set(), {}
    for row in rows:
        tid = check_id(row.get("id"))
        if tid.casefold() in seen:
            raise ValueError("Duplicate track ID")
        seen.add(tid.casefold())
        if not active(row):
            continue
        role = str(row.get("role") or "").strip().lower()
        src = str(row.get("source") or "").strip().lower()
        sid = str(row.get("source_id") or "").strip()
        if (strict or stage) and (not isinstance(row.get("source"), str) or not isinstance(row.get("source_id"), str)):
            raise ValueError("Missing source or source_id for " + tid)
        if (strict or stage) and (not src or not sid):
            raise ValueError("Missing source or source_id for " + tid)
        if (role in {"reference", "temp_track", "master", "full_mix"} or
                src in {"reference", "temp_track", "master", "reference_audio"}):
            raise ValueError("Reference or finished master is not an editable track")
        bus = row.get("bus") or ("voice" if tid == "main_audio" else "music")
        if bus not in {"music", "fx", "voice"}:
            raise ValueError("Unsupported bus")
        if ref and (ref in {str(row.get(k) or "").lower() for k in
                            ("sha256", "parent_sha256", "source_sha256", "derived_from", "source_id", "parent_source_id")}
                    or (provenance.get("reference_source_id") and provenance["reference_source_id"] in
                        (sid, row.get("derived_from"), row.get("parent_source_id")))):
            raise ValueError("Track matches locked reference_music_sha256 or its source")
        total = role in BUS or src in {"ai_stereo", "flat", "bus_mix"}
        if stage == "stage2":
            if (src in {"ai_stereo", "separated", "separated_local", "flat", "bus_mix"} or total
                    or (bus == "music" and src not in NATIVE)):
                raise ValueError("Stage 2 requires independent native music tracks")
        if sid:
            previous = roles.setdefault(sid, total)
            if previous != total:
                raise ValueError("Same-source bus and sub-stems cannot play together")
    return rows


def manifest(root, *, verify=False):
    """A declared manifest is authoritative, even if the directory has other WAVs."""
    root = Path(root)
    file = root / "manifest.json"
    if not file.exists():
        return {"tracks": []}
    data = json.loads(file.read_text(encoding="utf-8-sig"))
    if isinstance(data, list):
        data = {"tracks": data}
    if not isinstance(data, dict) or not isinstance(data.get("tracks"), list):
        raise ValueError("Invalid track manifest")
    if data.get("format_version", 2) not in (1, 2, 3):
        raise ValueError("Unsupported manifest version")
    prov = data.get("provenance", {})
    if not isinstance(prov, dict):
        raise ValueError("Invalid provenance")
    rows = []
    for m in data["tracks"]:
        if not isinstance(m, dict):
            raise ValueError("Invalid track")
        if not active(m):
            continue
        tid = check_id(m.get("id"))
        path = root / (tid + ".wav")
        if path.is_symlink() or path.resolve().parent != root.resolve():
            raise ValueError("Invalid track path")
        m = dict(m)
        if verify or prov.get("stage") == "stage2":
            if not path.is_file():
                raise ValueError("Missing declared track " + tid)
            actual = digest(path)
            if m.get("sha256") and m["sha256"] != actual:
                raise ValueError("Changed source " + tid)
            m["sha256"] = actual
        rows.append(m)
    guard(rows, prov, strict=data.get("format_version") == 3)
    validate_delivery(rows, prov)
    return {**data, "tracks": rows}


def select(root, ids):
    declared = {m["id"] for m in manifest(root, verify=True)["tracks"]}
    ids = list(ids)
    if len(ids) != len(set(ids)) or not set(ids).issubset(declared):
        raise ValueError("Unknown or duplicate track requested")
    return ids


def describe(rows):
    kinds = {r.get("source") for r in rows}
    if kinds & {"separated", "separated_local"}:
        return "Separated stems"
    if "ai_stereo" in kinds:
        return "DME + AI stereo" if len({r.get("bus") for r in rows}) > 1 else "AI stereo"
    if kinds & NATIVE:
        return "Native stems"
    return "DME" if len({r.get("bus") for r in rows}) > 1 else "Single bus"
