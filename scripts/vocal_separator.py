"""
ReelCue Cinema-Grade Vocal Separator (BS-RoFormer via audio-separator)
Extracts crystal-clear spoken dialogue / vocals with near-zero orchestral/BGM bleed.
Automatically caches models in %LOCALAPPDATA%/ReelCue/models (or ~/.reelcue/models)
and falls back gracefully to FFmpeg vocal-band isolation if audio-separator is absent.

Usage:
    py vocal_separator.py <input_media> <output_vocals.wav> [--instrumental <output_inst.wav>]
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_MODEL = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
SUBPROC_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def _sanitize_proxy_env():
    """Fix malformed markdown-wrapped Windows proxy env vars before downloading models."""
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        val = os.environ.get(key, "")
        if "(" in val and "http" in val:
            m = re.search(r"https?://[^\s\)\]]+", val)
            if m:
                os.environ[key] = m.group(0)


def _model_cache_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "ReelCue"
    else:
        base = Path.home() / ".reelcue"
    d = base / "models"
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


def _polish_to_48k_wav(src_wav: Path, dst_wav: Path, apply_dialogue_eq: bool = False):
    ffmpeg = _find_ffmpeg()
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    af = "highpass=f=78,equalizer=f=260:t=q:w=1.2:g=-1.2,equalizer=f=3200:t=q:w=1.4:g=1.4" if apply_dialogue_eq else "anull"
    subprocess.run(
        [
            ffmpeg, "-y", "-v", "error", "-i", str(src_wav),
            "-af", af, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(dst_wav),
        ],
        check=True,
        creationflags=SUBPROC_NO_WINDOW,
    )


def _ffmpeg_fallback_vocals(inp: Path, out_vocals: Path, out_inst: Path | None):
    ffmpeg = _find_ffmpeg()
    out_vocals.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg, "-y", "-v", "error", "-i", str(inp),
            "-vn", "-af", "highpass=f=120,lowpass=f=6500,equalizer=f=2800:t=q:w=1.3:g=2.0",
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_vocals),
        ],
        check=True,
        creationflags=SUBPROC_NO_WINDOW,
    )
    if out_inst:
        print(
            "[ReelCue vocal_separator] WARNING: FFmpeg fallback performs vocal-band enhancement only "
            "and cannot produce a true separated instrumental stem; refusing to copy vocals onto "
            f"{out_inst}. Install audio-separator[cpu] for true BS-RoFormer separation.",
            file=sys.stderr,
            flush=True,
        )


def separate_vocals(
    input_path: Path,
    out_vocals: Path,
    out_inst: Path | None = None,
    model_name: str = DEFAULT_MODEL,
) -> dict:
    _sanitize_proxy_env()
    input_path = Path(input_path).resolve()
    out_vocals = Path(out_vocals).resolve()
    out_inst = Path(out_inst).resolve() if out_inst else None

    if not input_path.exists():
        raise FileNotFoundError(f"Input media not found: {input_path}")

    try:
        from audio_separator.separator import Separator
    except ImportError:
        print(
            "[ReelCue vocal_separator] audio-separator not installed; using FFmpeg vocal-band enhancement fallback "
            "(NOT true vocal/instrumental separation). For cinema-grade BS-RoFormer separation, run: "
            "pip install audio-separator[cpu]",
            flush=True,
        )
        _ffmpeg_fallback_vocals(input_path, out_vocals, out_inst)
        return {
            "ok": True,
            "engine": "ffmpeg_vocal_band_enhance",
            "true_separation": False,
            "vocals": str(out_vocals),
            "instrumental": "",
            "instrumental_available": False,
            "warning": (
                "FFmpeg fallback performs vocal-band enhancement only; no instrumental stem was written."
                if out_inst
                else "FFmpeg fallback performs vocal-band enhancement only (not true separation)."
            ),
        }

    with tempfile.TemporaryDirectory(prefix="reelcue_vsep_") as td:
        td_p = Path(td)
        # Ensure clean 48kHz stereo WAV input if source is a video file
        src_for_sep = input_path
        if input_path.suffix.lower() not in (".wav", ".flac", ".mp3", ".m4a", ".ogg"):
            src_for_sep = td_p / "input_48k.wav"
            subprocess.run(
                [
                    _find_ffmpeg(), "-y", "-v", "error", "-i", str(input_path),
                    "-vn", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(src_for_sep),
                ],
                check=True,
                creationflags=SUBPROC_NO_WINDOW,
            )

        sep = Separator(
            output_dir=str(td_p),
            model_file_dir=str(_model_cache_dir()),
            output_format="WAV",
            output_single_stem="Vocals" if not out_inst else None,
            normalization_threshold=0.95,
        )
        sep.load_model(model_filename=model_name)
        outputs = sep.separate(str(src_for_sep))

        voc_file = None
        inst_file = None
        for f in outputs:
            fp = Path(f)
            if not fp.is_absolute():
                fp = td_p / fp
            low = fp.name.lower()
            if "(vocals)" in low or "vocal" in low:
                voc_file = fp
            elif "(instrumental)" in low or "instrumental" in low:
                inst_file = fp

        if not voc_file or not voc_file.exists():
            raise RuntimeError(f"BS-RoFormer did not produce a Vocals stem: {outputs}")

        _polish_to_48k_wav(voc_file, out_vocals, apply_dialogue_eq=True)
        if out_inst and inst_file and inst_file.exists():
            _polish_to_48k_wav(inst_file, out_inst, apply_dialogue_eq=False)

    return {
        "ok": True,
        "engine": f"audio-separator:{model_name}",
        "true_separation": True,
        "vocals": str(out_vocals),
        "instrumental": str(out_inst) if out_inst else "",
        "instrumental_available": bool(out_inst and Path(out_inst).exists()),
    }


def main():
    p = argparse.ArgumentParser(description="ReelCue Cinema-Grade Vocal Separator (BS-RoFormer)")
    p.add_argument("input_media", help="Input audio or video file")
    p.add_argument("output_vocals", help="Destination 48kHz stereo WAV for extracted vocals")
    p.add_argument("--instrumental", default="", help="Optional destination WAV for instrumental stem")
    p.add_argument("--model", default=DEFAULT_MODEL, help="audio-separator model filename")
    args = p.parse_args()
    res = separate_vocals(
        Path(args.input_media),
        Path(args.output_vocals),
        Path(args.instrumental) if args.instrumental else None,
        model_name=args.model,
    )
    print(f"VOCAL_SEPARATION_DONE: {res}", flush=True)


if __name__ == "__main__":
    main()
