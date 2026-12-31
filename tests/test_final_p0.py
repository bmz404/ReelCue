"""Regression tests at the actual delivery boundary, not just route selection."""
import copy
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from test_v3_p0 import _write_tone_wav, _make_test_video, _run_route, cue
from export_studio import export_studio
import studio_contract as contract


class FinalDelivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        self.video = _make_test_video(root/"target.mp4", 1, 60)
        self.out = root/"delivery.reelcue"
        for i, name in enumerate(("lead","pad","other","take")):
            _write_tone_wav(root/(name+".wav"), 1, 220+i*77, .02)
        self.plan = dict(format_version=3, discard_target_audio=True, fps=60,
            provenance=dict(stage="stage2", reference_source_id="take1",
                            reference_music_sha256=contract.digest(root/"take.wav")),
            tracks=[dict(id=n, file=n+".wav", bus="music", role="instrument", version="1.9",
                         source="native_stem", source_id=n) for n in ("lead","pad")], events=[])

    def deliver(self, plan):
        self.addCleanup(self.out.unlink, missing_ok=True)
        self.out.unlink(missing_ok=True)
        (self.root/"mix.json").write_text(json.dumps(plan))
        export_studio(self.video, self.root, self.out)
        with zipfile.ZipFile(self.out) as z:
            return json.loads(z.read("project.json"))["tracks"]

    def test_parent_lock_applies_to_tracks_and_events(self):
        for kind in ("track","event"):
            with self.subTest(kind=kind):
                plan=copy.deepcopy(self.plan)
                if kind=="track":
                    plan["tracks"][0]["parent_source_id"]="take1"
                else:
                    plan["events"]=[dict(id="effect",file="other.wav",bus="fx",frame=0,
                        source="generated_fx",source_id="fx",parent_source_id="take1")]
                with self.assertRaises(ValueError):
                    self.deliver(plan)
                self.assertFalse(self.out.exists())

    def test_stage2_requires_two_real_active_tracks(self):
        for change in (None, {"active":False},{"enabled":False},{"mute":True}):
            with self.subTest(change=change):
                plan=copy.deepcopy(self.plan)
                if change is None:
                    plan["tracks"].pop()
                else:
                    plan["tracks"][1].update(change)
                with self.assertRaises(ValueError):
                    self.deliver(plan)
                self.assertFalse(self.out.exists())
        (self.root/"pad.wav").write_bytes((self.root/"lead.wav").read_bytes())
        with self.assertRaises(ValueError):
            self.deliver(self.plan)
        self.assertFalse(self.out.exists())

    def test_disabled_entries_absent_and_lineage_retained(self):
        p=self.plan
        p["tracks"][0]["parent_source_id"]="independent"
        p["tracks"].append(dict(p["tracks"][1],id="off",file="other.wav",enabled=False))
        p["events"].append(dict(id="event",file="other.wav",source_id="e",bus="fx",frame=3,
                                source="generated_fx",active=False))
        tracks=self.deliver(p)
        self.assertEqual([t["id"] for t in tracks],["lead","pad"])
        self.assertEqual(tracks[0]["parent_source_id"],"independent")
        self.assertEqual(tracks[0]["version"],"1.9")

    def test_silent_take_is_not_a_remake_candidate(self):
        import wave
        file=self.root/"silent.wav"
        with wave.open(str(file),"wb") as out:
            out.setparams((2,2,48000,0,"NONE",""))
            out.writeframes(bytes(48000*4))
        rc,data,_=_run_route("original","--stage","stage2","--can-author-stems","--can-render",
                              "--remake-approved","--reference-music",str(file))
        self.assertEqual((rc,data["execution"]),(1,"blocked"))

