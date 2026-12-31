"""Source-only release checks. Production bundles intentionally omit release tooling."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/"scripts/release_candidate.py"
if SCRIPT.is_file():
    spec=importlib.util.spec_from_file_location("candidate",SCRIPT)
    release=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(release)


@unittest.skipIf(not SCRIPT.is_file() and not (ROOT/"README.zh-CN.md").exists(),
                 "Commercial runtime has no standalone release tools")
class Candidate(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.is_file())
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp=Path(tmp.name)

    def test_complete_isolated_source(self):
        target=self.temp/"candidate"
        release.materialize(ROOT,target)
        for f in ("scripts/export_studio.py","scripts/host_review.py","scripts/studio_contract.py",
                  "tests/test_final_p0.py","tests/test_candidate.py"):
            self.assertTrue((target/f).is_file(),f)
        self.assertEqual({p.name for p in (ROOT/"tests").glob("test_*.py")},
                         {p.name for p in (target/"tests").glob("test_*.py")})
        (target/"tests/test_release.py").unlink()
        with self.assertRaises(ValueError):
            release.materialize(target,self.temp/"invalid")

    def test_unsaved_files_cannot_qualify_as_release(self):
        def git(root,op,*args):
            if op=="rev-parse":return str(root).encode() if args[0]=="--show-toplevel" else b"revision"
            if op=="ls-tree":return b"\0".join(s.encode() for s in tracked)
            if op=="status":return dirty
            if op=="cat-file":return (root/args[1].split(":",1)[1]).read_bytes()
            raise AssertionError(op)
        tracked=set(release.INPUTS)
        dirty=b" M README.md"
        with patch.object(release,"git",git):
            with self.assertRaisesRegex(ValueError,"clean checkout"):release.require_clean(ROOT)
            dirty=b""
            rev=release.require_clean(ROOT)
            self.assertEqual(release.materialize(ROOT,self.temp/"head",rev),
                             release.materialize(ROOT,self.temp/"snapshot"))
            tracked.remove("scripts/export_studio.py")
            with self.assertRaisesRegex(ValueError,"Missing in HEAD"):release.require_clean(ROOT)

    def test_readme_promises(self):
        for file,terms in [("README.md",("target","same window","charges","media transfer")),
                           ("README.zh-CN.md",("目标","同一时间窗","费用","外传"))]:
            text=(ROOT/file).read_text(encoding="utf8")
            self.assertTrue(all(t in text for t in terms))
            self.assertNotIn("全程纯本地",text)
            self.assertNotIn("输出 " + chr(96) + "≤0.3 LU",text)
            self.assertIn("scripts/release_candidate.py",text)

