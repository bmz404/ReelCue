"""Compare style previews or present a finished local ReelCue video. No scoring or downloads."""
import argparse
import base64
import html
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import quote

from style_reference import block as style_block

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "references"
I18N = json.loads((REF / "preview-languages.json").read_text(encoding="utf-8-sig"))
LANGS = I18N["languages"]


def catalog():
    rows = json.loads((REF / "directions.json").read_text(encoding="utf-8-sig"))
    items = {}
    for row in rows:
        key = row["id"]
        if (not re.fullmatch("[a-z0-9]+(?:-[a-z0-9]+)*", key) or key in items
                or not all(row[k].strip() for k in ("en", "zh", "direction"))):
            raise ValueError(f"Invalid or duplicate direction {key}")
        items[key] = row
    return items


def run(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=90).stdout


def duration(path, stream):
    raw = run("ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams",
              stream, "-show_entries", "stream=duration:format=duration", "-of", "json", str(path))
    data = json.loads(raw)
    if not data.get("streams"):
        raise ValueError("Missing requested media stream")
    value = float(data["streams"][0].get("duration") or data["format"].get("duration", 0))
    if not math.isfinite(value) or value <= 0:
        raise ValueError("Invalid duration")
    return value


def read_clip(root, key, seconds):
    folder = root.resolve() / key
    path, rights = folder / "preview.mp3", folder / "license.md"
    if not path.is_file():
        return None, "missing"
    if any(p.is_symlink() or p.resolve().parent != root.resolve() / key
           for p in (path, rights)) or not rights.is_file():
        return None, "unapproved"
    try:
        flag, _, credit = rights.read_text(encoding="utf-8-sig").partition("\n")
        if flag.strip() != "preview_allowed: true" or not credit.strip():
            return None, "unapproved"
        length = duration(path, "a:0")
        if length + .03 < seconds:
            return None, "too_short"
        # Decode the requested window as PCM. Reject silence, corrupt or short content.
        n = min(seconds or 20, length)
        raw = run("ffmpeg", "-v", "error", "-xerror", "-nostdin", "-protocol_whitelist", "file",
                  "-f", "mp3", "-i", str(path), "-map", "0:a:0", "-t", str(n), "-ac", "1",
                  "-ar", "8000", "-f", "s16le", "-")
        if len(raw) < (n - .1) * 16000:
            return None, "too_short"
        if max(map(abs, memoryview(raw).cast("h")), default=0) < 32:
            return None, "silent"
        return (path, credit.strip()), "available"
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None, "unreadable"


def encode(path):
    return base64.b64encode(path.read_bytes()).decode("ascii")


def render(mode, language, media, **values):
    page = (REF / "preview.html").read_text(encoding="utf8")
    page = re.sub(r"@@(COMPARE|RESULT)@@\n(.*?)\n@@END@@",
                  lambda m: m[2] if m[1].lower() == mode else "", page, flags=re.S)
    options = "".join(f'<option value="{code}">{html.escape(name)}</option>'
                      for code, name in LANGS.items())
    messages = json.dumps(I18N["messages"], ensure_ascii=False).replace("<", "\\u003c")
    values.update(MODE=mode, LANG=language, MEDIA=media, OPTIONS=options, MESSAGES=messages)
    return re.sub(r"@@([A-Z]+)@@", lambda m: values[m[1]], page)


def prompt_attrs(item, source):
    """Keep a style handoff usable outside the session and away from the clip."""
    fields = {k: item.get("direction_" + k) or item["direction"] for k in LANGS}
    notes = source.with_name("prompt.json")
    if notes.exists():
        if notes.is_symlink() or not notes.is_file():
            raise ValueError("Invalid local prompt.json")
        data = json.loads(notes.read_text(encoding="utf-8-sig"))
        # Never mix a recording-specific prompt with unrelated catalog notes.
        if not isinstance(data, dict) or "en" not in data:
            raise ValueError("Supply public English arrangement notes in prompt.json")
        for language in LANGS:
            note = data.get(language, data["en"])
            if not isinstance(note, str) or not note.strip():
                raise ValueError(f"Invalid {language} notes in prompt.json")
            fields[language] = note.strip()
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    clip = digest[:12]
    for language in fields:
        profile = style_block(item["id"], digest, language)
        if profile:
            fields[language] += "\n" + profile
    return (f' data-key="{item["id"]}" data-clip="{clip}"' +
            "".join(f' data-note-{k}="{html.escape(v)}"' for k, v in fields.items()))


def stem_rows(folder, seconds, music_only):
    """Show routed source peaks only. Keep master playback independent of this data."""
    if not folder:
        return []
    import cue
    import numpy as np
    import soundfile as sf
    folder = folder.resolve(strict=True)
    plan = json.loads((folder / "mix.json").read_text(encoding="utf-8-sig"))
    routing = cue.resolve_routing(folder, plan)
    n = round(seconds * cue.SR)
    rows = []
    names = I18N["tracks"]

    import studio_contract
    def add(samples, label, bus, gain, sources):
        summary = [{k:row.get(k) for k in ("id","source","source_id","role","generator","version","license")}
                   for row in sources]
        for row, item in zip(sources, summary):
            item["sha256"] = cue.digest(Path(row["file"]))
        if plan.get("provenance",{}).get("stage"):
            studio_contract.guard([{**item, "bus":bus} for item in summary], plan["provenance"])
        if not np.isfinite(samples).all() or not math.isfinite(gain):
            raise ValueError("Invalid track data")
        bins = min(n, 1800)
        peak = np.max(np.abs(samples), axis=1)
        peaks = np.maximum.reduceat(peak, np.arange(bins) * n // bins)
        # Per-row scaling keeps quiet instrument details visible, silence stays zero.
        scaled = np.rint(255 * np.sqrt(peaks / max(1e-12, float(peaks.max()))))
        rows.append(dict(**label, bus=bus, gain=gain, sources=summary,
                         level=studio_contract.describe(sources), listening="unverified",
                         peaks=base64.b64encode(scaled.astype("uint8")).decode("ascii")))

    def include(t):
        return not t["mute"] and (not music_only or t["bus"] == "music")

    for tr in filter(include, routing["tracks"]):
        path = Path(tr["file"]).resolve(strict=True)
        if not path.is_relative_to(folder):
            raise ValueError("Preview tracks must be local to the project stems folder")
        x, sr = sf.read(path, dtype="float32", always_2d=True)
        if sr != cue.SR or x.shape != (n, 2):
            raise ValueError("Stem duration or format differs from the delivered edit")
        key = tr["id"]
        label = names.get(key.lower(), {"en": key.replace("_", " ")})
        custom = plan.get("preview_names", {}).get(key)
        if custom:
            label = {k: custom[k] for k in LANGS if custom.get(k)}
            label.setdefault("en", key.replace("_", " "))
        add(x, label, tr["bus"], tr["gain_db"], [tr])
        del x

    for bus in ("music", "voice", "fx"):
        label = names["cue_" + bus]
        events = [e for e in filter(include, routing["events"]) if e["bus"] == bus]
        if not events:
            continue
        # Same offset, gain and clipping rules as cue.render_buses.
        merged = np.zeros((n, 2), dtype="float64")
        for e in events:
            path = Path(e["file"]).resolve(strict=True)
            if not path.is_relative_to(folder):
                raise ValueError("Preview events must be local to the project stems folder")
            raw = cue._load_stereo_any(path, target_sr=cue.SR)
            start = round((e["time_s"] - e["peak_offset_s"]) * cue.SR)
            a, b = max(0, -start), max(0, start)
            count = min(len(raw) - a, n - b)
            if count > 0:
                merged[b:b+count] += raw[a:a+count] * cue._db_to_lin(e["gain_db"])
        add(merged, label, bus, 0, events)
        del merged
    return rows


def showcase(args):
    """Play the delivered mix directly. Do not normalize, rescore or upload it."""
    source = args.target.resolve(strict=True)
    if not source.is_file() or source.suffix.lower() != ".mp4":
        raise ValueError("Choose a finished MP4")
    if args.out.suffix.lower() != ".html" or args.out.exists():
        raise ValueError("Choose a new .html file")
    seconds = duration(source, "v:0")
    duration(source, "a:0")
    # Avoid a large base64 allocation on long projects. Keep a relative link only.
    linked = args.linked or source.stat().st_size > 80 * 1024 * 1024
    if linked:
        if args.out.resolve().parent != source.parent:
            raise ValueError("Save the linked HTML next to its MP4")
        media = f'data-file="{quote(source.name)}"'
    else:
        media = f'data-payload="{encode(source)}"'
    rows = stem_rows(args.stems, seconds, args.music_only)
    page = render("result", args.lang, media, AUDIO="",
                  ROWS=html.escape(json.dumps(rows, ensure_ascii=False, allow_nan=False)))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8") as f:
        f.write(page)
    return dict(status="ready", page=str(args.out), seconds=seconds,
                mode="result", tracks=len(rows), embedded=not linked, companion=source.name if linked else None)


def build(args, items):
    if len(set(args.ids)) != 3 or any(k not in items for k in args.ids):
        raise ValueError("Choose three distinct catalog IDs in A/B/C order")
    if not 0 <= args.start < math.inf or not 0 < args.seconds <= 20:
        raise ValueError("Use a nonnegative start and duration up to 20 seconds")
    if args.out.suffix.lower() != ".html" or args.out.exists():
        raise ValueError("Choose a new .html file")
    if args.mp4 and any(args.out.with_name(f"{args.out.stem}-{k}.mp4").exists() for k in "ABC"):
        raise ValueError("Choose a fresh name for comparison files")
    rows = [{"label": letter, "id": key} for letter, key in zip("ABC", args.ids)]
    result = {"status": "text_only", "options": rows, "page": None}
    if not any((args.library / key / "preview.mp3").is_file() for key in args.ids):
        for row in rows:
            row["status"] = "missing"
        return result
    target = args.target.resolve(strict=True)
    seconds = min(args.seconds, duration(target, "v:0") - args.start)
    if seconds <= 0:
        raise ValueError("Start lies outside the target")
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        cards, audio, credits, exports = [], [], [], []
        for row in rows:
            key, label = row["id"], row["label"]
            clip, row["status"] = read_clip(args.library, key, seconds)
            titles = {k: html.escape(items[key].get(k) or items[key]["en"]) for k in LANGS}
            attrs = " ".join(f'data-{k}="{v}"' for k, v in titles.items())
            if clip:
                source, credit = clip
                dest = tmp / (label + ".mp3")
                try:
                    run("ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file",
                        "-f", "mp3", "-i", str(source), "-map", "0:a:0", "-t", str(seconds),
                        "-map_metadata", "-1", "-af", "loudnorm=I=-17:TP=-2:LRA=9",
                        "-ar", "44100", "-ac", "2", "-c:a", "libmp3lame", "-b:a", "192k", str(dest))
                    audio.append(f'<audio id="{label}" preload="auto" data-mime="audio/mpeg" '
                                 f'data-payload="{encode(dest)}"></audio>')
                    credits.append(f'<p>{label} · {html.escape(credit)}</p>')
                    if args.mp4:
                        exports.append((row, dest, credit))
                except (OSError, subprocess.SubprocessError):
                    row["status"] = "encode_failed"
            ready = row["status"] == "available"
            state = prompt_attrs(items[key], source) if ready else " disabled"
            cards.append(f'<button data-id="{label}" aria-pressed="false" aria-keyshortcuts="{label}"{state}>'
                         f'<b>{label}</b><span class="name" {attrs}>'
                         f'{titles[args.lang]}</span></button>')
        if not audio:
            return result
        video = tmp / "picture.mp4"
        run("ffmpeg", "-v", "error", "-nostdin", "-ss", str(args.start),
            "-protocol_whitelist", "file", "-i", str(target), "-t", str(seconds),
            "-map", "0:v:0", "-an", "-sn", "-map_metadata", "-1", "-vf",
            "scale=960:960:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "22",
            "-movflags", "+faststart", str(video))
        page = render("compare", args.lang, f'muted data-payload="{encode(video)}"',
                      CARDS="".join(cards), AUDIO="".join(audio), CREDITS="".join(credits))
        for row, source, credit in exports:
            # Use exactly the same muted picture and normalized clip as the page.
            run("ffmpeg", "-v", "error", "-nostdin", "-i", str(video), "-i", str(source),
                "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
                "-b:a", "192k", "-metadata", "comment=" + credit, "-movflags", "+faststart",
                str(source.with_suffix(".mp4")))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf8") as f:
            f.write(page)
        for row, source, credit in exports:
            dest = args.out.with_name(f"{args.out.stem}-{row['label']}.mp4")
            with dest.open("xb") as f:
                f.write(source.with_suffix(".mp4").read_bytes())
            row.update(mp4=str(dest), credit=credit)
        result.update(status="ready" if len(audio) == 3 else "partial",
                      page=str(args.out), start=args.start, seconds=seconds)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="command", required=True)
    listing = cmds.add_parser("list")
    comp = cmds.add_parser("compare")
    for cmd in (listing, comp):
        cmd.add_argument("--library", type=Path, default=ROOT / "style-previews")
    comp.add_argument("target", type=Path)
    comp.add_argument("ids", nargs=3)
    comp.add_argument("--out", type=Path, required=True)
    comp.add_argument("--start", type=float, default=0)
    comp.add_argument("--seconds", type=float, default=10)
    comp.add_argument("--lang", choices=tuple(LANGS), default="en")
    comp.add_argument("--mp4", action="store_true", help="Also export a comparison MP4 per available option")
    show = cmds.add_parser("show", help="Present a finished MP4 with a link to ReelCue Studio")
    show.add_argument("target", type=Path)
    show.add_argument("--out", type=Path, required=True)
    show.add_argument("--lang", choices=tuple(LANGS), default="en")
    show.add_argument("--stems", type=Path, help="Finished project folder containing mix.json")
    show.add_argument("--music-only", action="store_true", help="Show music tracks only")
    show.add_argument("--linked", action="store_true", help="Read the adjacent MP4 instead of embedding")
    args = parser.parse_args()
    try:
        if args.command == "show":
            result = showcase(args)
        elif args.command == "list":
            items = catalog()
            result = [dict(row, status=read_clip(args.library, key, 0)[1])
                      for key, row in items.items()]
        else:
            result = build(args, catalog())
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as e:
        print(json.dumps({"status": "error", "page": None, "reason": str(e)}))
        return 1
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

