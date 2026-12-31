"""Local timing and listening records for a matched Stage 1 trial. No network or host calls."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import time
import uuid

import route

HOSTS = ("codex", "agy", "claude")
OUTPUTS = ("full.mp4", "music.mp4", "full.wav", "music.wav")
ROOT = Path(__file__).resolve().parents[1]


def fingerprint():
    h = hashlib.sha256()
    for rel in ("SKILL.md", "references/production.md", "references/execution.md",
                "references/director.md", "scripts/route.py", "scripts/cue.py",
                "scripts/arrange.py", "scripts/studio_contract.py", "scripts/studio_mixer.py",
                "scripts/audio_critic.py", "scripts/host_review.py"):
        h.update(rel.encode())
        h.update(bytes.fromhex(route.digest(ROOT / rel)))
    return h.hexdigest()


def read(path):
    if path.is_symlink() or path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("Expected a small local JSON file")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def write_new(path, obj):
    data = json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with path.open("x", encoding="utf-8") as f:
        f.write(data)


def label(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise ValueError("Supply a short non-empty text value")
    return value.strip()


def texts(values):
    if not isinstance(values, list):
        raise ValueError("Expected an array of notes")
    return [label(v) for v in values]


def begin(folder, host, version, video, brief, *, mode="replay"):
    if not video.is_file() or not brief.is_file() or not video.stat().st_size or not brief.stat().st_size:
        raise ValueError("Supply non-empty input media and brief")
    if host not in HOSTS or mode not in ("live", "replay"):
        raise ValueError("Unsupported host or mode")
    record = dict(schema=1, run_id=uuid.uuid4().hex, mode=mode, host=host,
                  version=label(version), skill_sha256=fingerprint(), video_sha256=route.digest(video),
                  brief_sha256=route.digest(brief), job="original", stage="stage1")
    folder.mkdir(parents=True, exist_ok=False)
    record.update(start_utc=datetime.now(timezone.utc).isoformat(), start_ns=time.perf_counter_ns())
    write_new(folder/"start.json", record)
    return record


def machine(folder, run):
    audit = read(folder/"audit.json")
    binding = audit.get("review_inputs")
    if not isinstance(binding, dict):
        raise ValueError("Missing review input bindings")
    if (binding.get("video") != run["video_sha256"] or binding.get("stage") != run["stage"] or
            audit.get("status") not in ("PASS", "FAIL", "WARN")):
        raise ValueError("Wrong video, stage or machine status")
    for name in OUTPUTS:
        file = folder/name
        if file.is_symlink() or not file.is_file() or binding.get(name) != route.digest(file):
            raise ValueError("Missing or changed output: " + name)
    return audit


def outcome(evidence):
    status = evidence.get("status")
    failures = texts(evidence.get("failures", []))
    tools = texts(evidence.get("tools", []))
    if status not in ("delivered","failed","blocked") or (status != "delivered" and not failures):
        raise ValueError("Record the actual outcome and reasons for failure")
    amount = evidence.get("cost")
    if amount is not None and (type(amount) not in (int,float) or not math.isfinite(amount) or amount < 0):
        raise ValueError("Invalid cost")
    currency = label(evidence.get("currency")) if amount is not None else None
    if status == "delivered" and not tools:
        raise ValueError("Record actual tools")
    return status, failures, tools, amount, currency


def required_checks(run, machine_status, reports, amount):
    if machine_status == "unavailable":
        yield "Complete generation and audit"
    elif machine_status != "PASS":
        yield "Resolve machine " + machine_status
    for name, item in reports.items():
        if item["stream"] == "no_audio_stream":
            if name != "input":
                yield "Check missing audio in " + name
        elif item["coverage"] != "whole_file":
            yield "Check remaining audio in " + name
    if amount is None:
        yield "Confirm fees"
    if run["mode"] == "replay":
        yield "Run an authorized live session"


def finish(folder, video, brief, evidence):
    end_ns = time.perf_counter_ns()
    end_utc = datetime.now(timezone.utc).isoformat()
    run = read(folder/"start.json")
    if (run["skill_sha256"] != fingerprint() or run["brief_sha256"] != route.digest(brief)
            or run["video_sha256"] != route.digest(video) or end_ns <= run["start_ns"]):
        raise ValueError("Changed inputs or invalid clock")
    elapsed = (end_ns - run["start_ns"]) / 1e9
    if abs((datetime.fromisoformat(end_utc)-datetime.fromisoformat(run["start_utc"])).total_seconds()-elapsed) > 5:
        raise ValueError("Clock changed during trial")
    out = folder/"delivery"
    if out.is_symlink():
        raise ValueError("Use a project-local delivery folder")
    out.mkdir(exist_ok=True)
    status, failures, tools, amount, currency = outcome(evidence)
    heard = evidence.get("listening", {})
    if not isinstance(heard,dict) or run["mode"] == "replay" and heard:
        raise ValueError("Replays cannot record listening")
    pending = texts(evidence.get("pending", []))
    reports = {}
    files = [video]
    machine_status = "unavailable"
    audit_digest = None
    if status == "delivered":
        audit = machine(out,run)
        machine_status = audit["status"]
        audit_digest = route.digest(out/"audit.json")
        files += [out/name for name in OUTPUTS]
    for idx,path in enumerate(files):
        name = path.name if idx else "input"
        item = route.receipt(path, heard, "unavailable")
        item.pop("file", None)
        reports[name] = item
    if set(heard) - {x["sha256"] for x in reports.values() if x["heard_segments_s"]}:
        raise ValueError("No matching audio evidence for reported digest")
    pending.extend(required_checks(run, machine_status, reports, amount))
    result = dict(run, end_utc=end_utc, elapsed_s=elapsed, status=status, tools=tools,
                  provenance=label(evidence.get("provenance")), cost=amount, currency=currency,
                  failures=failures, pending=pending, files=reports, machine=machine_status,
                  audit_sha256=audit_digest, listening_source="self-reported" if heard else "none",
                  fixes=texts(evidence.get("fixes", [])), limitations=texts(evidence.get("limitations", [])))
    write_new(out/"review.json",result)
    return result


def recheck_receipts(out, run, data):
    reports = data.get("files")
    expected = {"input": run["video_sha256"]}
    if data["status"] == "delivered":
        audit = machine(out, run)
        if route.digest(out/"audit.json") != data["audit_sha256"] or data["machine"] != audit["status"]:
            raise ValueError("Changed audit")
        expected.update({n: audit["review_inputs"][n] for n in OUTPUTS})
    elif data["machine"] != "unavailable" or data.get("audit_sha256") is not None:
        raise ValueError("Unexpected machine audit for blocked or failed run")
    if not isinstance(reports, dict) or set(reports) != set(expected):
        raise ValueError("Unexpected trial file list")

    heard = {}
    for name, sha in expected.items():
        item = reports[name]
        if not isinstance(item, dict) or item.get("sha256") != sha:
            raise ValueError("Inconsistent file digest")
        segments, notes = item.get("heard_segments_s"), item.get("observations")
        if (not isinstance(segments, list) or not isinstance(notes, list) or len(segments) != len(notes)
                or any(not isinstance(pair, list) or len(pair) != 2 for pair in segments)):
            raise ValueError("Every interval needs a matching observation")
        if segments:
            if run["mode"] == "replay":
                raise ValueError("Replays cannot record listening")
            heard[sha] = [pair + [note] for pair, note in zip(segments, notes)]
    if data.get("listening_source") != ("self-reported" if heard else "none"):
        raise ValueError("Inconsistent listening source")

    for name, sha in expected.items():
        item = reports[name]
        # The original video is not copied into the trial. Its probe was recorded at finish.
        if name == "input":
            stream, duration = item.get("stream"), item.get("duration_s")
            if stream == "audio_stream":
                if type(duration) not in (int, float) or not math.isfinite(duration) or duration <= 0:
                    raise ValueError("Invalid input duration")
            elif stream not in ("probe_unavailable", "no_audio_stream") or duration is not None:
                raise ValueError("Invalid input stream")
        else:
            stream, duration = route.probe(out/name)
        rebuilt = route.listening_receipt(name, sha, stream, duration, heard, "unavailable")
        rebuilt.pop("file")
        if rebuilt != item:
            raise ValueError("Inconsistent audio receipt for " + name)
    return reports


def compare(folders):
    runs = []
    for folder in folders:
        start = read(folder/"start.json")
        out = folder/"delivery"
        if out.is_symlink():
            raise ValueError("Use a project-local delivery folder")
        data = read(out/"review.json")
        if (start.get("schema") != 1 or start.get("mode") not in ("replay", "live")
                or start.get("job") != "original" or start.get("stage") != "stage1"
                or start.get("host") not in HOSTS or type(start.get("start_ns")) is not int):
            raise ValueError("Invalid trial start")
        for key in ("version","run_id","skill_sha256","brief_sha256","video_sha256"):
            label(start.get(key))
        elapsed = data.get("elapsed_s")
        if (any(data.get(k)!=v for k,v in start.items()) or type(elapsed) not in (int,float)
                or not math.isfinite(elapsed) or elapsed <= 0
                or abs((datetime.fromisoformat(data["end_utc"])-datetime.fromisoformat(start["start_utc"])).total_seconds()-elapsed)>5):
            raise ValueError("Inconsistent run record")
        _, _, _, amount, _ = outcome(data)
        label(data.get("provenance"))
        for key in ("failures","tools","fixes","limitations"):
            texts(data.get(key))
        reports = recheck_receipts(out, start, data)
        pending = texts(data.get("pending"))
        if not set(required_checks(start, data["machine"], reports, amount)).issubset(pending):
            raise ValueError("Missing mandatory review items")
        runs.append(data)
    if len(runs)!=3 or {r["host"] for r in runs} != set(HOSTS) or len({r["run_id"] for r in runs})!=3:
        raise ValueError("Expected one independent record per host")
    for key in ("video_sha256","brief_sha256","version","skill_sha256","stage","job","mode"):
        if len({r[key] for r in runs}) != 1:
            raise ValueError("Mismatched "+key)
    live = all(r["mode"]=="live" and r["status"]=="delivered" for r in runs)
    return {"live_deliveries_recorded":live,
            "pending_review":any(r["pending"] or r["machine"]!="PASS" for r in runs),
            "runs":runs}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="command",required=True)
    start=commands.add_parser("begin")
    stop=commands.add_parser("finish")
    for cmd in (start,stop):
        for arg in ("folder","video","brief"):
            cmd.add_argument(arg,type=Path)
    start.add_argument("--host",required=True,choices=HOSTS)
    start.add_argument("--version",required=True)
    start.add_argument("--live",action="store_true",help="Only for an authorized, real host run")
    stop.add_argument("evidence",type=Path)
    commands.add_parser("compare").add_argument("folders",type=Path,nargs=3)
    args=parser.parse_args()
    try:
        if args.command=="begin":
            result=begin(args.folder,args.host,args.version,args.video,args.brief,mode="live" if args.live else "replay")
        elif args.command=="finish":
            result=finish(args.folder,args.video,args.brief,read(args.evidence))
        else:
            result=compare(args.folders)
        print(json.dumps(result,ensure_ascii=False,allow_nan=False))
        return int(args.command=="compare" and not result["live_deliveries_recorded"])
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        parser.error(str(exc))


if __name__=="__main__":
    raise SystemExit(main())

