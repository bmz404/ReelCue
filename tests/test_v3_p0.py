"""Offline P0 regression tests for ReelCue v3.0 two-stage routing, provenance, and legacy parity."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import cue  # noqa: E402
import vocal_separator  # noqa: E402

SR = 48000


def _write_tone_wav(path: Path, dur_s: float, freq_hz: float = 220.0, amp: float = 0.15) -> Path:
    n = int(round(dur_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    sig = amp * np.sin(2.0 * np.pi * freq_hz * t)
    stereo = np.stack([sig, sig * 0.96], axis=1)
    sf.write(str(path), stereo, SR, subtype="PCM_24")
    return path


def _write_impulse_wav(path: Path, length_samples: int = 1200) -> Path:
    arr = np.zeros((length_samples, 2), dtype=np.float64)
    arr[0, :] = 0.85
    arr[1:80, :] = 0.25 * np.exp(-np.arange(79) / 18.0)[:, None]
    sf.write(str(path), arr, SR, subtype="PCM_24")
    return path


def _make_test_video(path: Path, dur_s: float = 2.0, fps: int = 60) -> Path:
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", f"color=c=#101820:s=320x180:r={fps}:d={dur_s}",
            "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate={SR}:duration={dur_s}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast",
            "-c:a", "aac", "-b:a", "128k",
            "-shortest", str(path),
        ],
        check=True,
    )
    return path


def _run_route(*args: str) -> tuple[int, dict, str]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "route.py"), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    data = json.loads(proc.stdout) if proc.stdout.strip() else {}
    return proc.returncode, data, proc.stderr


class TestRouteTwoStageAndLegacy(unittest.TestCase):
    def test_legacy_contract_preserved(self):
        rc, data, _ = _run_route("director")
        self.assertEqual(rc, 0)
        self.assertEqual(data["execution"], "director")
        self.assertEqual(data["missing"], [])

        rc, data, _ = _run_route("original", "--can-render")
        self.assertEqual(rc, 1)
        self.assertEqual(data["execution"], "blocked")
        self.assertIn("original_native_stems", data["missing"])

        rc, data, _ = _run_route("original", "--can-render", "--can-author-stems")
        self.assertEqual(rc, 0)
        self.assertEqual(data["execution"], "original")
        self.assertEqual(data["music_route"], "local_native_stems")
        self.assertEqual(data["stem_route"], "native")

        rc, data, _ = _run_route("edit", "--can-render", "--source", "separated")
        self.assertEqual(rc, 1)
        self.assertEqual(data["execution"], "blocked")
        self.assertIn("existing_native_stems", data["missing"])

        rc, data, _ = _run_route("mix", "--can-render", "--source", "flat")
        self.assertEqual(rc, 0)
        self.assertEqual(data["execution"], "mix")
        self.assertEqual(data["stem_route"], "dme")

        rc, _, _ = _run_route("director", "--stage", "stage1")
        self.assertEqual(rc, 2)

    def test_stage1_allows_single_track_while_stage2_blocks(self):
        # Single-track host audio only (no --can-author-stems): Stage 1 passes, Stage 2 blocks.
        rc, data, _ = _run_route("original", "--stage", "stage1", "--can-host-audio", "--can-render")
        self.assertEqual(rc, 0)
        self.assertEqual(data["execution"], "original")
        self.assertEqual(data["stage"], "stage1")
        self.assertEqual(data["music_route"], "host_audio")
        self.assertEqual(data["stem_route"], "dme")

        # External audio only
        rc, data, _ = _run_route("original", "--stage", "stage1", "--can-external-audio", "--can-render")
        self.assertEqual(rc, 0)
        self.assertEqual(data["music_route"], "external_audio")
        self.assertEqual(data["stem_route"], "dme")

        # Fast sketch fallback when only native authoring is available
        rc, data, _ = _run_route("original", "--stage", "stage1", "--can-author-stems", "--can-render")
        self.assertEqual(rc, 0)
        self.assertEqual(data["music_route"], "fast_sketch")
        self.assertEqual(data["stem_route"], "native")

        # Stage 1 still blocks if render/QC is unavailable
        rc, data, _ = _run_route("original", "--stage", "stage1", "--can-host-audio")
        self.assertEqual(rc, 1)
        self.assertEqual(data["execution"], "blocked")
        self.assertIn("render_and_qc", data["missing"])

        # Stage 2 blocks without --can-author-stems even if host audio exists
        with tempfile.TemporaryDirectory(prefix="rc_rt_") as td:
            ref_wav = _write_tone_wav(Path(td) / "music.wav", 1.0)
            rc, data, _ = _run_route(
                "original", "--stage", "stage2",
                "--can-host-audio", "--can-render",
                "--remake-approved", "--reference-music", str(ref_wav),
            )
            self.assertEqual(rc, 1)
            self.assertEqual(data["execution"], "blocked")
            self.assertIn("original_native_stems", data["missing"])

            # Stage 2 blocks without explicit remake approval
            rc, data, _ = _run_route(
                "original", "--stage", "stage2",
                "--can-author-stems", "--can-render",
                "--reference-music", str(ref_wav),
            )
            self.assertEqual(rc, 1)
            self.assertIn("explicit_remake_authorization", data["missing"])

            # Stage 2 blocks without locked reference music
            rc, data, _ = _run_route(
                "original", "--stage", "stage2",
                "--can-author-stems", "--can-render", "--remake-approved",
            )
            self.assertEqual(rc, 1)
            self.assertIn("locked_stage1_reference_music", data["missing"])

            # Stage 2 succeeds when all prerequisites are satisfied
            rc, data, _ = _run_route(
                "original", "--stage", "stage2",
                "--can-author-stems", "--can-render",
                "--remake-approved", "--reference-music", str(ref_wav),
            )
            self.assertEqual(rc, 0)
            self.assertEqual(data["execution"], "original")
            self.assertEqual(data["stage"], "stage2")
            self.assertEqual(data["music_route"], "local_native_stems")
            self.assertEqual(data["stem_route"], "native")
            self.assertEqual(data["reference_music"]["sha256"], cue.digest(ref_wav))

    def test_listening_receipt_honesty(self):
        with tempfile.TemporaryDirectory(prefix="rc_listen_") as td:
            wav = _write_tone_wav(Path(td) / "full.wav", 2.0)
            rc, data, _ = _run_route("review", "--media", str(wav), "--hearing", "unavailable")
            self.assertEqual(rc, 0)
            self.assertEqual(data["files"][0]["route"], "measure")
            self.assertEqual(data["files"][0]["coverage"], "none")

            sha = data["files"][0]["sha256"]
            ev = Path(td) / "heard.json"
            ev.write_text(json.dumps({sha: [[0.0, 1.0, "clean intro"]]}), encoding="utf-8")
            rc, data, _ = _run_route("review", "--media", str(wav), "--evidence", str(ev))
            self.assertEqual(rc, 0)
            self.assertEqual(data["files"][0]["route"], "partial_review")
            self.assertEqual(data["files"][0]["coverage"], "intervals_only")


class TestCueRoutingProvenanceAndTiming(unittest.TestCase):
    def test_same_source_bus_and_substem_blocked(self):
        with tempfile.TemporaryDirectory(prefix="rc_guard_") as td:
            folder = Path(td)
            _write_tone_wav(folder / "music.wav", 1.0, 220.0)
            _write_tone_wav(folder / "drums.wav", 1.0, 110.0)
            plan = {
                "fps": 60,
                "tracks": [
                    {"id": "music", "file": "music.wav", "bus": "music", "source": "ai_stereo", "source_id": "s1_take1", "role": "bus"},
                    {"id": "drums", "file": "drums.wav", "bus": "music", "source": "separated_local", "source_id": "s1_take1", "role": "sub_stem"},
                ],
            }
            with self.assertRaisesRegex(ValueError, "Same-source bus and sub-stems"):
                cue.resolve_routing(folder, plan)

            # Muting the bus resolves the conflict cleanly
            plan["tracks"][0]["mute"] = True
            routing = cue.resolve_routing(folder, plan)
            self.assertEqual(len(routing["tracks"]), 2)
            self.assertEqual(routing["tracks"][1]["source"], "separated_local")
            self.assertEqual(routing["tracks"][1]["source_id"], "s1_take1")

    def test_reference_audio_blocked_in_stems(self):
        with tempfile.TemporaryDirectory(prefix="rc_ref_") as td:
            root = Path(td)
            stems = root / "stems"
            stems.mkdir()
            ref_outside = _write_tone_wav(root / "stage1_music.wav", 1.0, 330.0)
            ref_sha = cue.digest(ref_outside)

            # Auto-discovery blocks reference*.wav placed inside stems/
            _write_tone_wav(stems / "reference_music.wav", 1.0, 330.0)
            with self.assertRaisesRegex(ValueError, "Reference audio file"):
                cue.resolve_routing(stems, {"fps": 60})
            (stems / "reference_music.wav").unlink()

            # Explicit Stage 2 mix.json blocks any active track matching reference_music_sha256
            copied = stems / "sneaky_bed.wav"
            copied.write_bytes(ref_outside.read_bytes())
            plan = {
                "fps": 60,
                "provenance": {"stage": "stage2", "reference_music_sha256": ref_sha},
                "tracks": [
                    {"id": "sneaky_bed", "file": "sneaky_bed.wav", "bus": "music", "source": "native_stem", "source_id": "s2_v1"},
                ],
            }
            routing = cue.resolve_routing(stems, plan)
            with self.assertRaisesRegex(ValueError, "matches locked reference_music_sha256"):
                cue.render_buses(stems, SR, plan, routing, sr=SR)

    def test_event_frame_12_at_60fps_lands_at_sample_9600(self):
        with tempfile.TemporaryDirectory(prefix="rc_ev_") as td:
            folder = Path(td)
            _write_tone_wav(folder / "music.wav", 1.0, 220.0, amp=0.05)
            _write_impulse_wav(folder / "fx_chime.wav")
            plan = {
                "fps": 60,
                "tracks": [
                    {"id": "music", "file": "music.wav", "bus": "music", "source": "ai_stereo", "source_id": "s1"},
                ],
                "events": [
                    {"id": "logo_hit", "file": "fx_chime.wav", "bus": "fx", "frame": 12, "fps": 60, "peak_offset_s": 0.0, "source": "generated_fx"},
                ],
            }
            routing = cue.resolve_routing(folder, plan)
            rendered = cue.render_buses(folder, SR, plan, routing, sr=SR)
            ev_rec = rendered["events"][0]
            self.assertEqual(ev_rec["start_sample"], 9600)
            peak_idx = int(np.argmax(np.abs(rendered["fx_bus"][:, 0])))
            self.assertEqual(peak_idx, 9600)


class TestVocalSeparatorHonestFallback(unittest.TestCase):
    def test_ffmpeg_fallback_never_copies_vocals_as_instrumental(self):
        with tempfile.TemporaryDirectory(prefix="rc_vsep_") as td:
            root = Path(td)
            inp = _write_tone_wav(root / "input.wav", 0.5, 440.0)
            out_voc = root / "voice.wav"
            out_inst = root / "old_inst.wav"
            with mock.patch.dict(sys.modules, {"audio_separator": None, "audio_separator.separator": None}):
                res = vocal_separator.separate_vocals(inp, out_voc, out_inst)
            self.assertTrue(out_voc.is_file())
            self.assertFalse(out_inst.exists(), "FFmpeg fallback must never write fake instrumental audio")
            self.assertFalse(res["true_separation"])
            self.assertFalse(res["instrumental_available"])
            self.assertEqual(res["engine"], "ffmpeg_vocal_band_enhance")


class TestEndToEndLegacyAndStage1Finish(unittest.TestCase):
    def test_legacy_finish_freeze_remotion_nle_and_ab(self):
        with tempfile.TemporaryDirectory(prefix="rc_e2e_") as td:
            root = Path(td)
            video = _make_test_video(root / "target.mp4", dur_s=2.0, fps=60)
            stems = root / "stems"
            stems.mkdir()
            _write_tone_wav(stems / "drums.wav", 2.0, 90.0, amp=0.14)
            _write_tone_wav(stems / "bass.wav", 2.0, 140.0, amp=0.14)
            _write_tone_wav(stems / "voice.wav", 2.0, 520.0, amp=0.10)
            (stems / "mix.json").write_text(
                json.dumps({"fps": 60, "bpm": 120, "speech_segments": [{"start": 0.2, "end": 1.4}]}),
                encoding="utf-8",
            )

            out1 = root / "out_v1"
            res = cue.finish(
                video, stems, out1,
                freeze_tracks=["drums", "bass"],
                remotion=True,
                export_stems=True,
            )
            self.assertTrue((out1 / "full.mp4").is_file())
            self.assertTrue((out1 / "music.mp4").is_file())
            self.assertTrue((out1 / "audit.json").is_file())
            self.assertTrue((out1 / "remotion" / "reelcue-manifest.json").is_file())
            self.assertTrue((out1 / "remotion" / "ReelCueAudio.tsx").is_file())
            self.assertTrue((out1 / "stems_nle").is_dir())
            # Honest non-listening status without real evidence
            self.assertEqual(res["audition_scope"]["heard_segments"], [])
            self.assertNotIn("listening_passed", res["review"])

            # Preview page renders cleanly from legacy project
            prev_html = root / "preview_legacy.html"
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "preview.py"), "show", str(out1 / "full.mp4"),
                 "--stems", str(stems), "--out", str(prev_html)],
                capture_output=True, text=True, check=True,
            )
            prev_res = json.loads(proc.stdout)
            self.assertEqual(prev_res["status"], "ready")
            self.assertTrue(prev_html.is_file())

            # Mutating a frozen stem must fail verification on next render
            _write_tone_wav(stems / "drums.wav", 2.0, 95.0, amp=0.16)
            with self.assertRaisesRegex(RuntimeError, "Frozen stem verification failed"):
                cue.finish(video, stems, root / "out_v2_fail")

            # Loudness-matched A/B comparison works cleanly
            ab = cue.ab_compare(out1 / "full.wav", out1 / "music.wav", root / "ab.wav", split=True)
            self.assertTrue(ab["within_0_3_lu"])

    def test_stage1_dme_explicit_provenance_finish(self):
        with tempfile.TemporaryDirectory(prefix="rc_s1_") as td:
            root = Path(td)
            video = _make_test_video(root / "target.mp4", dur_s=2.0, fps=60)
            stems = root / "stems"
            stems.mkdir()
            _write_tone_wav(stems / "voice.wav", 2.0, 500.0, amp=0.10)
            _write_tone_wav(stems / "music.wav", 2.0, 220.0, amp=0.16)
            _write_impulse_wav(stems / "fx_logo.wav")
            plan = {
                "fps": 60,
                "provenance": {"stage": "stage1", "music_route": "host_audio", "stem_route": "dme"},
                "tracks": [
                    {"id": "voice", "file": "voice.wav", "bus": "voice", "source": "original_audio", "source_id": "orig_v", "role": "voice", "license": "user_original"},
                    {"id": "music", "file": "music.wav", "bus": "music", "source": "ai_stereo", "source_id": "s1_take1", "role": "bus", "generator": "host_music_model", "license": "service_terms"},
                ],
                "events": [
                    {"id": "logo", "file": "fx_logo.wav", "bus": "fx", "frame": 12, "fps": 60, "peak_offset_s": 0.0, "source": "generated_fx", "source_id": "fx1", "generator": "synth_engine", "license": "MIT"},
                ],
            }
            (stems / "mix.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
            out1 = root / "out_v1"
            res = cue.finish(video, stems, out1)
            self.assertEqual(res["provenance"]["stage"], "stage1")
            self.assertEqual(res["provenance"]["music_route"], "host_audio")
            self.assertEqual(res["provenance"]["stem_route"], "dme")
            by_id = {t["id"]: t for t in res["routing"]["tracks"]}
            self.assertEqual(by_id["music"]["source"], "ai_stereo")
            self.assertEqual(by_id["music"]["source_id"], "s1_take1")
            self.assertEqual(by_id["music"]["generator"], "host_music_model")
            self.assertEqual(res["routing"]["events"][0]["start_sample"], 9600)


if __name__ == "__main__":
    unittest.main(verbosity=2)
