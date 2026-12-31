"""Controlled evidence fixtures. No external account, listening or provider call."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_v3_p0 import SCRIPTS_DIR  # Adds this candidate’s scripts to the test path.
import host_review as review


class HostReview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.video = self.base/"input.mp4"
        self.video.write_bytes(b"source")
        self.brief = self.base/"brief.md"
        self.brief.write_text("fixture")
        probe = patch.object(review.route, "probe", return_value=("audio_stream",8))
        probe.start()
        self.addCleanup(probe.stop)
        self.record = dict(status="delivered", provenance="unit fixture", tools=["fixture"],cost=0,currency="CNY")

    def start(self,host="codex", version="rc", mode="replay", status="PASS"):
        root = self.base/host
        review.begin(root,host,version,self.video,self.brief,mode=mode)
        out = root/"delivery"
        out.mkdir()
        binding = dict(video=review.route.digest(self.video),stage="stage1")
        for name in review.OUTPUTS:
            (out/name).write_bytes(name.encode())
            binding[name]=review.route.digest(out/name)
        review.write_new(out/"audit.json",dict(status=status,review_inputs=binding))
        return root

    def finish(self,root,**kwargs):
        return review.finish(root,self.video,self.brief,{**self.record,**kwargs})

    def test_replay_never_counts_and_cannot_overwrite(self):
        roots = [self.start(host) for host in review.HOSTS]
        for root in roots:
            item = self.finish(root)
            self.assertEqual(item["files"]["full.mp4"]["unheard_segments_s"],[[0,8]])
            with self.assertRaises(FileExistsError):
                self.finish(root)
        self.assertFalse(review.compare(roots)["live_deliveries_recorded"])
        with self.assertRaises(ValueError):
            review.compare([roots[0]]*3)
        (roots[1]/"delivery/music.wav").write_bytes(b"revision")
        with self.assertRaises(ValueError):
            review.compare(roots)

    def matrix(self,mode="replay",**values):
        roots=[self.start(host,mode=mode) for host in review.HOSTS]
        for root in roots:
            self.finish(root,**values)
        return roots

    def test_compare_rechecks_replay_instead_of_trusting_report(self):
        roots=self.matrix()
        report=roots[0]/"delivery/review.json"
        original=review.read(report)
        for field,wrong in (("pending",[]),("listening_source","self-reported"),("status","unknown"),
                            ("cost",-1),("currency",None),("files",{}),("tools",[])):
            with self.subTest(field=field),self.assertRaises(ValueError):
                report.write_text(json.dumps({**original,field:wrong}))
                review.compare(roots)
        for name in ("input","full.mp4"):
            with self.subTest(name=name),self.assertRaises(ValueError):
                fake=json.loads(json.dumps(original))
                fake["files"][name].update(coverage="whole_file",heard_segments_s=[[0,8]],
                    observations=["fixture"],unheard_segments_s=[],route="reported_listening")
                fake["listening_source"]="self-reported"
                report.write_text(json.dumps(fake))
                review.compare(roots)

    def test_compare_recomputes_gaps_cost_and_output_duration(self):
        roots=self.matrix(mode="live",cost=None)
        report=roots[0]/"delivery/review.json"
        original=review.read(report)
        for key,value in (("coverage","whole_file"),("unheard_segments_s",[]),
                          ("observations",["extra"]),("duration_s",1),("stream","no_audio_stream")):
            with self.subTest(field=key),self.assertRaises(ValueError):
                edited=json.loads(json.dumps(original))
                edited["files"]["full.mp4"][key]=value
                report.write_text(json.dumps(edited))
                review.compare(roots)
        original["pending"].remove("Confirm fees")
        report.write_text(json.dumps(original))
        with self.assertRaises(ValueError):
            review.compare(roots)

    def test_compare_complete_self_reports_and_missing_trial_reason(self):
        roots=[self.start(host,mode="live") for host in review.HOSTS]
        for root in roots:
            files=[self.video]+[root/"delivery"/n for n in review.OUTPUTS]
            self.finish(root,listening={review.route.digest(f):[[0,5,"first"],[4,8,"rest"]] for f in files})
        self.assertFalse(review.compare(roots)["pending_review"])
        report=roots[1]/"delivery/review.json"
        original=review.read(report)
        original["status"]="blocked"
        report.write_text(json.dumps(original))
        with self.assertRaises(ValueError):
            review.compare(roots)

    def test_missing_output_audio_and_machine_warning_are_mandatory(self):
        def probe(path):
            if path.name in ("input.mp4","music.mp4"):
                return "no_audio_stream",None
            return "audio_stream",8
        with patch.object(review.route,"probe",side_effect=probe):
            roots=[self.start(host,status="WARN") for host in review.HOSTS]
            for root in roots:
                item=self.finish(root)
                self.assertIn("Check missing audio in music.mp4",item["pending"])
                self.assertNotIn("Check missing audio in input",item["pending"])
            self.assertTrue(review.compare(roots)["pending_review"])
            report=roots[0]/"delivery/review.json"
            original=review.read(report)
            for reason in ("Check missing audio in music.mp4","Resolve machine WARN"):
                with self.subTest(reason=reason),self.assertRaises(ValueError):
                    pending=[s for s in original["pending"] if s!=reason]
                    report.write_text(json.dumps({**original,"pending":pending}))
                    review.compare(roots)

    def test_compare_blocked_replays_remain_pending(self):
        roots=self.matrix(status="blocked",failures=["fixture"],cost=None,tools=[])
        matrix=review.compare(roots)
        self.assertTrue(matrix["pending_review"])
        self.assertFalse(matrix["live_deliveries_recorded"])
        report=roots[0]/"delivery/review.json"
        edited=review.read(report)
        edited["failures"]=[]
        report.write_text(json.dumps(edited))
        with self.assertRaises(ValueError):
            review.compare(roots)

    def test_partial_hearing_preserves_gaps_and_machine_failure(self):
        root = self.start(mode="live",status="FAIL")
        sha = review.route.digest(root/"delivery/full.mp4")
        for receipt in ({"wrong":[[0,2,"fixture"]]}, {sha:[[0,9,"fixture"]]}, {sha:[[1,2,""]]}):
            with self.assertRaises(ValueError):
                self.finish(root,listening=receipt)
        item = self.finish(root,listening={sha:[[1,2,"fixture"]]},cost=None)
        self.assertEqual(item["files"]["full.mp4"]["unheard_segments_s"], [[0,1],[2,8]])
        self.assertEqual(item["files"]["music.mp4"]["coverage"],"none")
        self.assertEqual(item["machine"],"FAIL")
        self.assertIn("Confirm fees",item["pending"])
        self.assertIn("Resolve machine FAIL",item["pending"])

    def test_no_false_success_or_cross_version(self):
        runs = [self.start(host, version="other" if host=="agy" else "rc") for host in review.HOSTS]
        for root in runs:
            self.finish(root)
        with self.assertRaisesRegex(ValueError,"version"):
            review.compare(runs)

    def test_no_mix_of_live_and_replay(self):
        runs = [self.start(host,mode="replay" if host=="codex" else "live") for host in review.HOSTS]
        for root in runs:
            self.finish(root)
        with self.assertRaisesRegex(ValueError,"mode"):
            review.compare(runs)

    def test_declared_live_deliveries_still_require_review(self):
        runs = [self.start(host,mode="live") for host in review.HOSTS]
        for root in runs:
            self.finish(root)
        matrix = review.compare(runs)
        self.assertTrue(matrix["live_deliveries_recorded"])
        self.assertTrue(matrix["pending_review"])
        report=runs[1]/"delivery/review.json"
        edited=review.read(report)
        edited["files"]["music.wav"]["sha256"]="0"*64
        report.write_text(json.dumps(edited))
        with self.assertRaises(ValueError):
            review.compare(runs)

    def test_changed_inputs_and_invalid_fees(self):
        root = self.start()
        for update in (dict(cost=-1),dict(cost=float("nan")),dict(cost=True),dict(tools=[]),
                       dict(listening={"fixture":[[1,2,"unverified"]]})):
            with self.assertRaises(ValueError):
                self.finish(root,**update)
        for file in (self.video,self.brief,root/"delivery/full.wav"):
            original=file.read_bytes()
            file.write_bytes(b"replacement")
            with self.assertRaises(ValueError):
                self.finish(root)
            file.write_bytes(original)
        self.assertFalse((root/"delivery/review.json").exists())

    def test_blocked_trial_keeps_missing_evidence(self):
        root = self.base/"blocked"
        review.begin(root,"agy","rc",self.video,self.brief)
        with self.assertRaises(ValueError):
            self.finish(root,status="blocked")
        data = self.finish(root,status="blocked",tools=[],failures=["no approval"],cost=None)
        self.assertEqual(data["machine"],"unavailable")
        self.assertEqual(set(data["files"]),{"input"})
        self.assertIsNone(data["cost"])

