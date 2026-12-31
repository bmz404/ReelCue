"""
ReelCue Environment Doctor (`doctor.py`)
Offline-first single-command environment diagnostic for ReelCue.
Checks Python version, FFmpeg/FFprobe, optional `rubberband` filter (with auto-fallback),
required & optional Python packages, Node/npx (optional for Remotion), and optional online reachability.

Usage:
    python scripts/doctor.py
    python scripts/doctor.py --json
    python scripts/doctor.py --online
"""
import argparse
import importlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


ROOT = Path(__file__).resolve().parent.parent
REQ_FILE = ROOT / "requirements.txt"


def _run_text(cmd: List[str], timeout: int = 8) -> Tuple[int, str]:
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        return res.returncode, ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
    except FileNotFoundError:
        return 127, ""
    except Exception as e:
        return 1, str(e)


def _check_python() -> Dict[str, Any]:
    ver = sys.version_info
    ok = (ver.major, ver.minor) >= (3, 10)
    return {
        "name": "python",
        "required": True,
        "ok": ok,
        "detail": f"{ver.major}.{ver.minor}.{ver.micro} ({sys.executable})",
        "fix": "" if ok else "Install Python 3.10+ from https://www.python.org/downloads/",
    }


def _check_binary(name: str, required: bool = True, fix_hint: str = "") -> Dict[str, Any]:
    path = shutil.which(name)
    if not path:
        return {
            "name": name,
            "required": required,
            "ok": False,
            "detail": "not found in PATH",
            "fix": fix_hint,
        }
    rc, out = _run_text([path, "-version"])
    first_line = out.splitlines()[0] if out else "installed"
    return {
        "name": name,
        "required": required,
        "ok": rc == 0,
        "detail": f"{first_line} ({path})",
        "fix": "" if rc == 0 else fix_hint,
    }


def _check_ffmpeg_filters(ffmpeg_ok: bool) -> List[Dict[str, Any]]:
    if not ffmpeg_ok:
        return [
            {
                "name": "ffmpeg:loudnorm",
                "required": True,
                "ok": False,
                "detail": "ffmpeg unavailable",
                "fix": "Install FFmpeg (https://ffmpeg.org/download.html)",
            },
            {
                "name": "ffmpeg:rubberband",
                "required": False,
                "ok": False,
                "detail": "ffmpeg unavailable (optional; auto-falls back to librosa/soxr)",
                "fix": "",
            },
        ]
    rc, out = _run_text(["ffmpeg", "-hide_banner", "-filters"])
    has_loudnorm = bool(re.search(r"\bloudnorm\b", out))
    has_rubberband = bool(re.search(r"\brubberband\b", out))
    has_atempo = bool(re.search(r"\batempo\b", out))
    return [
        {
            "name": "ffmpeg:loudnorm",
            "required": True,
            "ok": rc == 0 and has_loudnorm,
            "detail": "available" if has_loudnorm else "missing loudnorm filter",
            "fix": "" if has_loudnorm else "Install a standard FFmpeg build with loudnorm enabled",
        },
        {
            "name": "ffmpeg:rubberband",
            "required": False,
            "ok": rc == 0 and has_rubberband,
            "detail": (
                "available (primary loop stretch/pitch backend)"
                if has_rubberband
                else "absent (optional — loop_fetcher auto-falls back to librosa/soxr_vhq)"
            ),
            "fix": "",
        },
        {
            "name": "ffmpeg:atempo",
            "required": False,
            "ok": rc == 0 and has_atempo,
            "detail": "available (tempo-only fallback)" if has_atempo else "absent",
            "fix": "",
        },
    ]


def _check_pkg(import_name: str, pip_name: str, required: bool, note: str = "") -> Dict[str, Any]:
    try:
        mod = importlib.import_module(import_name)
        ver = getattr(mod, "__version__", "installed")
        detail = f"{ver}" + (f" ({note})" if note else "")
        return {
            "name": f"pkg:{pip_name}",
            "required": required,
            "ok": True,
            "detail": detail,
            "fix": "",
        }
    except Exception:
        return {
            "name": f"pkg:{pip_name}",
            "required": required,
            "ok": False,
            "detail": f"missing ({note})" if note else "missing",
            "fix": f"python -m pip install {pip_name}",
        }


def _check_online() -> List[Dict[str, Any]]:
    results = []
    try:
        import requests
    except Exception:
        return [
            {
                "name": "online:network",
                "required": False,
                "ok": False,
                "detail": "requests package unavailable",
                "fix": "python -m pip install requests",
            }
        ]
    proxies: Optional[Dict[str, str]] = None
    hp = os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")
    hsp = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if hp or hsp:
        proxies = {"http": hp or hsp, "https": hsp or hp}

    for label, url in [
        ("online:sampleradar_cdn", "https://cdn.mos.musicradar.com/audio/samples/musicradar-french-house-chillout-samples.zip"),
        ("online:freesound", "https://freesound.org/"),
    ]:
        try:
            r = requests.head(url, timeout=8, proxies=proxies, allow_redirects=True)
            ok = 200 <= r.status_code < 400
            results.append({
                "name": label,
                "required": False,
                "ok": ok,
                "detail": f"HTTP {r.status_code}",
                "fix": "" if ok else "Check network or HTTP_PROXY / HTTPS_PROXY if fetching remote samples",
            })
        except Exception as e:
            results.append({
                "name": label,
                "required": False,
                "ok": False,
                "detail": f"unreachable ({type(e).__name__})",
                "fix": "Check network or HTTP_PROXY / HTTPS_PROXY if fetching remote samples",
            })
    return results


def run_doctor(online: bool = False) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    checks.append(_check_python())

    ff_fix = "Install FFmpeg: winget install Gyan.FFmpeg (Windows) | brew install ffmpeg (macOS) | apt install ffmpeg (Linux)"
    ff = _check_binary("ffmpeg", required=True, fix_hint=ff_fix)
    fp = _check_binary("ffprobe", required=True, fix_hint=ff_fix)
    checks.extend([ff, fp])
    checks.extend(_check_ffmpeg_filters(ff["ok"]))

    # Required Python packages from requirements.txt
    for imp, pip_n, note in [
        ("numpy", "numpy", "core DSP"),
        ("scipy", "scipy", "filters & convolution"),
        ("soundfile", "soundfile", "24-bit WAV I/O"),
        ("requests", "requests", "optional sample fetch"),
        ("librosa", "librosa", "pitch/chroma & stretch fallback"),
        ("soxr", "soxr", "high-quality resampling"),
    ]:
        checks.append(_check_pkg(imp, pip_n, required=True, note=note))

    # Optional packages
    for imp, pip_n, note in [
        ("matplotlib", "matplotlib", "spectrogram PNG plotting"),
        ("PIL", "pillow", "fallback PNG plotting"),
        ("audio_separator", "audio-separator[cpu]", "BS-RoFormer vocal separation"),
        ("faster_whisper", "faster-whisper", "optional speech timestamp extraction"),
        ("demucs", "demucs", "optional 4-stem separation"),
    ]:
        checks.append(_check_pkg(imp, pip_n, required=False, note=note))

    # Optional Node/npx for Remotion integration
    npx_name = "npx.cmd" if os.name == "nt" else "npx"
    checks.append(_check_binary(npx_name, required=False, fix_hint="Install Node.js LTS for Remotion projects"))

    if online:
        checks.extend(_check_online())

    missing_req = [c for c in checks if c["required"] and not c["ok"]]
    missing_opt = [c for c in checks if (not c["required"]) and not c["ok"]]

    fix_commands: List[str] = []
    missing_pip = [c["name"].split(":", 1)[1] for c in missing_req if c["name"].startswith("pkg:")]
    if missing_pip:
        if REQ_FILE.exists():
            path = str(REQ_FILE)
            argument = f'"{path}"' if os.name == "nt" else shlex.quote(path)
            fix_commands.append(f"python -m pip install -r {argument}")
        else:
            fix_commands.append("python -m pip install " + " ".join(missing_pip))
    for c in missing_req:
        if not c["name"].startswith("pkg:") and c["fix"] and c["fix"] not in fix_commands:
            fix_commands.append(c["fix"])

    # Effective stretch backend summary
    rb_ok = any(c["name"] == "ffmpeg:rubberband" and c["ok"] for c in checks)
    lib_ok = any(c["name"] == "pkg:librosa" and c["ok"] for c in checks)
    if rb_ok:
        stretch_backend = "ffmpeg:rubberband (with librosa/soxr fallback)"
    elif lib_ok:
        stretch_backend = "librosa/soxr_vhq (auto-fallback; ffmpeg rubberband not required)"
    else:
        stretch_backend = "unavailable (install librosa or FFmpeg with rubberband)"

    return {
        "ok": len(missing_req) == 0,
        "mode": "online" if online else "offline",
        "stretch_backend": stretch_backend,
        "required_passed": sum(1 for c in checks if c["required"] and c["ok"]),
        "required_total": sum(1 for c in checks if c["required"]),
        "optional_passed": sum(1 for c in checks if (not c["required"]) and c["ok"]),
        "optional_total": sum(1 for c in checks if not c["required"]),
        "fix_commands": fix_commands,
        "checks": checks,
    }


def _print_human(report: Dict[str, Any]) -> None:
    print(f"ReelCue Doctor ({report['mode']} check)")
    print("=" * 64)
    for c in report["checks"]:
        tag = "OK  " if c["ok"] else ("FAIL" if c["required"] else "OPT ")
        req = "req" if c["required"] else "opt"
        print(f"  [{tag}] ({req}) {c['name']:22s} : {c['detail']}")
    print("-" * 64)
    print(f"  Loop stretch backend : {report['stretch_backend']}")
    print(
        f"  Summary              : required {report['required_passed']}/{report['required_total']} | "
        f"optional {report['optional_passed']}/{report['optional_total']}"
    )
    if report["fix_commands"]:
        print("\nSuggested 1-line fix:")
        for cmd in report["fix_commands"]:
            print(f"  {cmd}")
    else:
        print("\nEnvironment ready for ReelCue.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ReelCue offline-first environment doctor")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    parser.add_argument("--online", action="store_true", help="Also probe remote SampleRadar & Freesound reachability")
    args = parser.parse_args()

    rep = run_doctor(online=args.online)
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        _print_human(rep)
    raise SystemExit(0 if rep["ok"] else 1)
