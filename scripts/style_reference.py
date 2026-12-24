"""Resolve a registered ReelCue preview for listening. No arbitrary URL or media inputs."""
import argparse
import hashlib
import json
import re
import sys
from http.client import HTTPException
from pathlib import Path
from urllib.request import HTTPRedirectHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "https://reelcue-studio.cashinmyhouse.workers.dev/library/audio/"
DNA = json.loads((ROOT / "references/style-dna.json").read_text(encoding="utf-8-sig"))
FIELDS = ("tempo", "groove", "instruments", "timbre", "harmony", "melody", "arrangement", "mix")


def select(style, clip=None):
    if style.count("[ReelCue Style · ") > 1:
        raise ValueError("Resolve one recording at a time")
    supplied = re.findall(r"(?m)^SHA-256 (\S+)\s*$", style)
    marker = re.search(r"\[ReelCue Style · ([a-z0-9-]+) · ([0-9a-f]{12})\]", style)
    if marker:
        if clip and clip != marker[2]:
            raise ValueError("Conflicting recording IDs")
        style, clip = marker.groups()
    for key, row in DNA["tracks"].items():
        if style.casefold() in (key, row["name"].casefold(), row["number"], str(int(row["number"]))):
            if supplied and supplied != [row["sha256"]]:
                raise ValueError("Full digest mismatch. Do not substitute audio.")
            if clip is not None and clip != row["sha256"][:12]:
                raise ValueError("Recording ID mismatch. Use supplied notes only. Do not substitute audio.")
            return key, row
    raise ValueError("Unknown recording. Use the supplied notes without assuming a catalog match.")


def url(key, row):
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", key) or not re.fullmatch(r"0[1-9]", row["number"]):
        raise ValueError("Invalid catalog path")
    return SOURCE + row["number"] + "-" + key + ".mp3"


def fields(row, lang):
    low, high = row["suggested_bpm"]
    tempo = f'{low}–{high} BPM · {row["suggested_meter"]}'
    return dict(zip(FIELDS, [tempo] + row["traits"][lang], strict=True))


def block(key, digest, lang):
    """Emit a self-contained reference only for the exact built-in recording."""
    row = DNA["tracks"].get(key)
    if not row or row["sha256"] != digest:
        return ""
    labels = DNA["labels"][lang]
    descriptors = [f"{label} · {value}" for label, value in
                   zip(labels, fields(row, lang).values(), strict=True)]
    return "\n".join(["", "ReelCue Style DNA · " + row["name"], *descriptors,
                      DNA["listen"][lang], url(key, row), "SHA-256 " + digest])


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Unexpected redirect")


def verified(path, row):
    return (not path.is_symlink() and path.is_file() and path.stat().st_size == row["bytes"]
            and hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"])


def resolve(style, clip, lang, online_dir=None):
    key, row = select(style, clip)
    expected = row["sha256"]
    path = ROOT / "style-previews" / key / "preview.mp3"
    result = dict(id=key, clip=expected[:12], sha256=expected, seconds=10, reference=url(key, row),
                  profile=fields(row, lang), status="profile_only", audio=None, listened=False)
    try:
        if verified(path, row):
            result.update(status="verified_local", audio=str(path))
            return result
        result["reason"] = "Local preview missing or mismatched"
        if online_dir is None:
            return result
        # Only the nine project-owned ReelCue previews, never a URL supplied by clipboard text.
        cached = online_dir / f"{key}-{expected[:12]}.mp3"
        if not verified(cached, row):
            if cached.exists() or cached.is_symlink():
                result["reason"] = "Cache conflict. Use an empty directory."
                return result
            with build_opener(NoRedirects()).open(result["reference"], timeout=15) as response:
                raw = response.read(row["bytes"] + 1)
            if len(raw) != row["bytes"] or hashlib.sha256(raw).hexdigest() != expected:
                result["reason"] = "Online preview failed verification"
                return result
            online_dir.mkdir(parents=True, exist_ok=True)
            with cached.open("xb") as handle:
                handle.write(raw)
        if verified(cached, row):
            result.pop("reason", None)
            result.update(status="verified_cache", audio=str(cached.resolve()))
    except (OSError, ValueError, HTTPException) as error:
        result["reason"] = "Reference unavailable: " + type(error).__name__
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("style", help="Library number, name, ID or quoted [ReelCue Style · …] marker")
    parser.add_argument("--clip", help="12-character recording ID. Pass this for copied choices.")
    parser.add_argument("--lang", choices=list(DNA["labels"]), default="en")
    parser.add_argument("--online-dir", type=Path, help="Permit verified official fallback in this folder")
    args = parser.parse_args()
    try:
        output = resolve(args.style, args.clip, args.lang, args.online_dir)
    except ValueError as error:
        print(json.dumps(dict(status="unmatched", reason=str(error), audio=None, listened=False)))
        return 2
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

