"""Regression tests for the v3 editable delivery contract."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf
from test_v3_p0 import cue, SR
import export_remotion as export
import preview


class DoctorInstall(unittest.TestCase):
    def test_repair_command_keeps_full_path(self):
        import doctor
        import os
        import shlex
        import subprocess
        import sys
        from unittest.mock import patch
        with tempfile.TemporaryDirectory(prefix="下载 ReelCue ") as td:
            req = Path(td) / "requirements.txt"
            req.touch()
            def missing(imp, name, required, note):
                return dict(name="pkg:" + name, ok=False, required=required, fix="")
            with patch.object(doctor, "REQ_FILE", req), patch.object(doctor, "_check_pkg", missing):
                commands = doctor.run_doctor()["fix_commands"]
            line = next(x for x in commands if x.startswith("python -m pip install -r "))
            if os.name == "nt":
                prefix = subprocess.list2cmdline([sys.executable, "-c",
                    "import sys,json;print(json.dumps(sys.argv[1:]))"])
                args = json.loads(subprocess.check_output(prefix + line[len("python"):]))
            else:
                args = shlex.split(line)[1:]
            self.assertEqual(args, ["-m", "pip", "install", "-r", str(req)])


class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        sf.write(root/"bed.wav", np.zeros((SR, 2)), SR, subtype="PCM_24")
        pulse = np.zeros((1200, 2))
        pulse[0] = .1
        sf.write(root/"hit.wav", pulse, SR, subtype="PCM_24")
        self.plan = dict(format_version=3, provenance=dict(stage="stage1"), fps=60,
            tracks=[dict(id="bed", bus="music", file="bed.wav", source_id="bed", source="native",role="instrument")],
            events=[dict(id="hit", bus="fx", file="hit.wav", source_id="hit", source="generated_fx",
                         frame=12, fps=60, peak_offset_s=0)])

    def render(self, plan):
        routing = cue.resolve_routing(self.root, plan)
        return cue.render_buses(self.root, SR, plan, routing, sr=SR)

    def test_reject_implicit_or_conflicting_sources(self):
        for key in ("tracks","events","track_source","event_source","repeat","collision"):
            with self.subTest(key=key):
                plan = copy.deepcopy(self.plan)
                if key == "tracks": plan["tracks"] = []
                if key == "events": del plan["events"]
                if key == "track_source": del plan["tracks"][0]["source_id"]
                if key == "event_source": del plan["events"][0]["source_id"]
                if key == "repeat": plan["events"].append(dict(plan["events"][0], id="duplicate"))
                if key == "collision":
                    plan["tracks"][0]["role"]="bus"
                    plan["events"][0].update(source_id="bed",role="instrument")
                with self.assertRaises((ValueError, RuntimeError)):
                    self.render(plan)

    def test_event_occurs_once_in_each_editable_delivery(self):
        for bus in ("voice","music","fx"):
            with self.subTest(bus=bus):
                self.plan["events"][0]["bus"]=bus
                result = self.render(self.plan)
                root = self.root/bus
                bed = self.root/"bed.wav"
                export.export_remotion_bundle(root, dict(fps=60, fps_rational="60/1", duration_s=1),
                    result, bed, self.plan, mode="editable-stems")
                manifest = json.loads((root/"reelcue-manifest.json").read_text())
                mix = np.zeros(SR)
                for row in manifest["tracks"]:
                    self.assertTrue(row["sourceIds"])
                    samples = sf.read(root/"public/reelcue"/row["file"], always_2d=True)[0][:,0]
                    start = int(row["startFrame"] * SR / 60)
                    mix[start:start+len(samples)] += samples[:SR-start]
                self.assertAlmostEqual(mix[9600], .1, places=5)
                self.assertEqual(np.count_nonzero(abs(mix)>.0001),1)
                nle = root/"nle"
                export.export_nle_stems(nle, result, bed, bed)
                mapping = json.loads((nle/"sources.json").read_text())
                for option in ("buses","stems"):
                    total = sum(sf.read(nle/file, always_2d=True)[0][9600,0]
                                for file in mapping["choose_one"][option])
                    self.assertAlmostEqual(total, .1, places=5)

    def test_preview_sources(self):
        (self.root/"mix.json").write_text(json.dumps(self.plan))
        rows = preview.stem_rows(self.root,1,False)
        self.assertTrue(rows)
        for row in rows:
            self.assertTrue(row["level"])
            self.assertEqual(row["listening"],"unverified")
            self.assertTrue(row["sources"][0]["sha256"])

