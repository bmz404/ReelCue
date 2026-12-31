"""Offline v3 release contract and exporter regressions."""
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
import numpy as np
import soundfile as sf
from test_v3_p0 import _write_tone_wav, _write_impulse_wav, _make_test_video, _run_route, cue
import studio_contract as contract
from export_studio import export_studio
from export_remotion import export_remotion_bundle


class Release(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = r = Path(folder.name)
        _write_tone_wav(r / "a.wav", 1, 210, .02)
        _write_tone_wav(r / "b.wav", 1, 330, .02)
        _write_impulse_wav(r / "hit.wav")
        self.plan = {"fps":60, "discard_target_audio":True,
                     "provenance":{"stage":"stage2", "reference_music_sha256":"a"*64,"reference_source_id":"old"},
                     "tracks":[dict(id=k,file=k+".wav",bus="music",source="native",source_id=k,role="instrument") for k in "ab"],
                     "events":[dict(id="hit",file="hit.wav",bus="fx",source="native",source_id="hit",frame=12,fps=60,peak_offset_s=0)]}

    def test_corrupt_take_is_blocked(self):
        p = self.root / "bad.wav"
        p.write_bytes(b"RIFF" + bytes(6000))
        rc, data, _ = _run_route("original","--stage","stage2","--can-author-stems","--can-render",
                                 "--remake-approved","--reference-music",str(p))
        self.assertEqual((rc,data["execution"]),(1,"blocked"))

    def test_locked_sources_and_manifest(self):
        row = self.plan["tracks"][0]
        for change in ({"id":"../x"},{"id":"temp_track"},{"source_id":"old"},{"source":"separated"},
                       {"source_id":""},{"parent_sha256":"a"*64},{"sha256":"a"*64}):
            with self.assertRaises(ValueError):
                contract.guard([{**row,**change}],self.plan["provenance"])
        with self.assertRaises(ValueError):
            contract.guard([row],{"stage":"stage2"})
        (self.root/"manifest.json").write_text(json.dumps({"tracks":[row]}))
        self.assertEqual(contract.select(self.root,["a"]),["a"])
        with self.assertRaises(ValueError):
            contract.select(self.root,["b"])

    def test_editable_project(self):
        r = self.root
        _make_test_video(r/"target.mp4",1,60)
        (r/"mix.json").write_text(json.dumps(self.plan))
        dest = r/"test.reelcue"
        export_studio(r/"target.mp4",r,dest)
        with zipfile.ZipFile(dest) as z:
            meta = json.loads(z.read("project.json"))
            self.assertEqual(meta["format_version"],3)
            self.assertEqual(set(z.namelist()),{"video.mp4","project.json","stems/a.wav","stems/b.wav","stems/hit.wav"})
            hit,sr = sf.read(io.BytesIO(z.read("stems/hit.wav")))
            self.assertEqual((sr,np.argmax(abs(hit[:,0]))),(48000,9600))

    def test_remotion_matrix(self):
        r,plan = self.root,self.plan
        timing = dict(fps=60,fps_rational="60/1",duration_s=1)
        for bus in ("music","voice","fx"):
            plan["events"][0]["bus"] = bus
            for speech in ([],[{"start":0.3,"end":0.6}]):
                plan["speech_segments"] = speech
                rendered = cue.render_buses(r,48000,plan,cue.resolve_routing(r,plan))
                for mode in ("mastered","editable-stems"):
                    with self.subTest(bus=bus, speech=speech, mode=mode):
                        out = r/(bus+str(len(speech))+mode)
                        result = export_remotion_bundle(out,timing,rendered,r/"a.wav",plan,mode)
                        mf = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
                        self.assertEqual(mf["mode"],mode)
                        self.assertTrue(Path(result["tsx"]).is_file())
                        self.assertTrue(mf["tracks"])
                        for tr in mf["tracks"]:
                            self.assertGreater(sf.info(Path(result["audio_dir"])/tr["file"]).frames,0)
        with self.assertRaises(FileNotFoundError):
            export_remotion_bundle(r/"failed",timing,{},r/"missing.wav",plan)
        self.assertFalse((r/"failed").exists())
