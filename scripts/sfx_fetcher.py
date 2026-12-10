"""
ReelCue Public-Domain CC0 Foley & Cinematic SFX Fetcher (Zero API Key)
======================================================================
Searches and downloads genuine Creative Commons 0 (CC0 / Public Domain)
sound effects and foley recordings on-demand from Freesound.org
(strictly filtered to license:"Creative Commons 0" — 100% commercial-safe,
zero attribution required), caches them locally, and converts to 48kHz stereo
16-bit WAV ready for ReelCue Studio's `sfx_foley.wav` track.

CLI Usage:
    py sfx_fetcher.py search "sword clash" --limit 6
    py sfx_fetcher.py fetch "ocean waves" out_waves.wav --max-dur 15
    py sfx_fetcher.py fetch "punch impact" out_punch.wav --index 0

Python API:
    from sfx_fetcher import search_cc0_sfx, fetch_cc0_sfx
    hits = search_cc0_sfx("sword clash", limit=5)
    wav_path = fetch_cc0_sfx("sword clash", "sword.wav", max_duration=4.0)
"""

import argparse
import hashlib
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

SUBPROC_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def _sanitize_proxy_env():
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        val = os.environ.get(key, "")
        if "(" in val and "http" in val:
            m = re.search(r"https?://[^\s\)\]]+", val)
            if m:
                os.environ[key] = m.group(0)


def _get_cache_dir() -> Path:
    d = Path(tempfile.gettempdir()) / "reelcue_sfx_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    if os.name == "nt":
        local = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        for c in (Path(r"C:\ffmpeg\bin\ffmpeg.exe"), local / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe"):
            if c.is_file():
                return str(c)
    else:
        for c in (Path("/opt/homebrew/bin/ffmpeg"), Path("/usr/local/bin/ffmpeg")):
            if c.is_file():
                return str(c)
    return "ffmpeg"


def _urlopen(url: str, timeout: int = 18):
    _sanitize_proxy_env()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=timeout)


def search_cc0_sfx(
    query: str,
    limit: int = 8,
    min_duration: float = 0.1,
    max_duration: float = 60.0,
) -> List[Dict]:
    """Search Freesound strictly for CC0 Public Domain SFX without any API key."""
    q = urllib.parse.quote(query.strip())
    url = f"https://freesound.org/search/?q={q}&f=license%3A%22Creative+Commons+0%22&s=Score+desc"
    with _urlopen(url, timeout=18) as resp:
        page = resp.read().decode("utf-8", errors="ignore")

    mp3s = re.findall(r'data-mp3="([^"]+)"', page)
    titles = re.findall(r'data-title="([^"]+)"', page)
    durs = re.findall(r'data-duration="([^"]+)"', page)

    results = []
    seen = set()
    for i, mp3 in enumerate(mp3s):
        if mp3 in seen:
            continue
        seen.add(mp3)
        title = html_lib.unescape(titles[i]) if i < len(titles) else f"sfx_{i}"
        try:
            dur = round(float(durs[i]), 3) if i < len(durs) else 0.0
        except ValueError:
            dur = 0.0
        if dur > 0 and (dur < min_duration or dur > max_duration):
            continue
        hq_mp3 = mp3.replace("-lq.mp3", "-hq.mp3")
        results.append({
            "index": len(results),
            "title": title,
            "duration": dur,
            "license": "CC0-1.0",
            "hq_url": hq_mp3,
            "lq_url": mp3,
        })
        if len(results) >= limit:
            break
    return results


def download_sfx_to_wav(item: Dict, out_wav: Optional[Path] = None, sample_rate: int = 48000) -> Path:
    """Download a search result (trying HQ first, then LQ fallback) and convert to 48kHz stereo WAV."""
    cache_dir = _get_cache_dir()
    hq_url = item.get("hq_url") or item.get("lq_url") or ""
    lq_url = item.get("lq_url") or hq_url
    h = hashlib.sha1(hq_url.encode("utf-8")).hexdigest()[:12]
    safe_title = re.sub(r"[^A-Za-z0-9_-]+", "_", str(item.get("title") or "sfx"))[:32].strip("_") or "sfx"
    cached_wav = cache_dir / f"cc0_{h}_{safe_title}.wav"

    if not cached_wav.exists() or cached_wav.stat().st_size < 512:
        raw_mp3 = cache_dir / f"cc0_{h}.mp3"
        downloaded = False
        for candidate_url in (hq_url, lq_url):
            if not candidate_url:
                continue
            try:
                with _urlopen(candidate_url, timeout=25) as resp:
                    data = resp.read()
                if len(data) > 512:
                    raw_mp3.write_bytes(data)
                    downloaded = True
                    break
            except Exception:
                continue
        if not downloaded:
            raise RuntimeError(f"Failed to download CC0 SFX: {hq_url}")
        ffmpeg = _find_ffmpeg()
        subprocess.run(
            [
                ffmpeg, "-y", "-v", "error", "-i", str(raw_mp3),
                "-ar", str(sample_rate), "-ac", "2", "-c:a", "pcm_s16le", str(cached_wav),
            ],
            check=True,
            creationflags=SUBPROC_NO_WINDOW,
        )
        raw_mp3.unlink(missing_ok=True)

    if out_wav:
        dst = Path(out_wav).resolve()
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cached_wav, dst)
        return dst
    return cached_wav


def fetch_cc0_sfx(
    query: str,
    out_wav: Optional[str] = None,
    index: int = 0,
    min_duration: float = 0.1,
    max_duration: float = 60.0,
) -> Dict:
    """One-call search + download + 48kHz stereo WAV conversion for CC0 SFX."""
    hits = search_cc0_sfx(query, limit=max(8, index + 1), min_duration=min_duration, max_duration=max_duration)
    if not hits:
        raise RuntimeError(f"No CC0 SFX found on Freesound for query: {query!r}")
    chosen = hits[min(index, len(hits) - 1)]
    wav_p = download_sfx_to_wav(chosen, Path(out_wav) if out_wav else None)
    return {
        "ok": True,
        "query": query,
        "title": chosen["title"],
        "duration": chosen["duration"],
        "license": "CC0-1.0",
        "wav_path": str(wav_p),
    }


def main():
    p = argparse.ArgumentParser(description="ReelCue CC0 Public-Domain Foley & SFX Fetcher")
    sub = p.add_subparsers(dest="cmd", required=True)

    ps = sub.add_parser("search", help="Search CC0 SFX on Freesound")
    ps.add_argument("query", help="Search keywords, e.g. 'sword clash', 'ocean waves'")
    ps.add_argument("--limit", type=int, default=6)
    ps.add_argument("--min-dur", type=float, default=0.1)
    ps.add_argument("--max-dur", type=float, default=60.0)

    pf = sub.add_parser("fetch", help="Search & download a CC0 SFX as 48kHz stereo WAV")
    pf.add_argument("query", help="Search keywords")
    pf.add_argument("out_wav", nargs="?", default="", help="Optional output WAV path")
    pf.add_argument("--index", type=int, default=0, help="Pick Nth result (default 0)")
    pf.add_argument("--min-dur", type=float, default=0.1)
    pf.add_argument("--max-dur", type=float, default=60.0)

    args = p.parse_args()
    if args.cmd == "search":
        hits = search_cc0_sfx(args.query, limit=args.limit, min_duration=args.min_dur, max_duration=args.max_dur)
        print(json.dumps(hits, ensure_ascii=False, indent=2))
    else:
        res = fetch_cc0_sfx(args.query, args.out_wav or None, index=args.index, min_duration=args.min_dur, max_duration=args.max_dur)
        print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
