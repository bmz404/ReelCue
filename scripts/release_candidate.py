"""Verify the standalone Skill from explicit inputs without staging or writing Git state."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
INPUTS = (
    "LICENSE",
    "README.md",
    "README.zh-CN.md",
    "SKILL.md",
    "agents/openai.yaml",
    "references/directions.json",
    "references/director.md",
    "references/execution.md",
    "references/preview-languages.json",
    "references/preview.html",
    "references/previews.md",
    "references/production.md",
    "references/style-dna.json",
    "references/style-guide.md",
    "references/styles/README.md",
    "references/styles/goransson.md",
    "references/styles/hisaishi.md",
    "references/styles/reznor-ross.md",
    "references/styles/richter.md",
    "references/styles/sakamoto.md",
    "references/styles/zimmer.md",
    "references/tools.md",
    "requirements.txt",
    "scripts/arrange.py",
    "scripts/audio_critic.py",
    "scripts/cue.py",
    "scripts/doctor.py",
    "scripts/export_remotion.py",
    "scripts/export_studio.py",
    "scripts/host_review.py",
    "scripts/kit_catalog.json.gz",
    "scripts/ledger.py",
    "scripts/loop_fetcher.py",
    "scripts/preview.py",
    "scripts/release_candidate.py",
    "scripts/route.py",
    "scripts/sampleradar_catalog.json",
    "scripts/sfx_fetcher.py",
    "scripts/studio_contract.py",
    "scripts/studio_mixer.py",
    "scripts/style_reference.py",
    "scripts/synth_engine.py",
    "scripts/video_analyzer.py",
    "scripts/vocal_separator.py",
    "tests/test_candidate.py",
    "tests/test_final_p0.py",
    "tests/test_p1.py",
    "tests/test_p2.py",
    "tests/test_release.py",
    "tests/test_v3_p0.py",
)


def git(root, *args):
    return subprocess.check_output(["git", "--no-optional-locks", "-C", str(root), *args],
                                   stderr=subprocess.PIPE, timeout=30)


def require_clean(root):
    if Path(git(root,"rev-parse","--show-toplevel").decode().strip()).resolve() != root.resolve():
        raise ValueError("Run from a standalone ReelCue checkout")
    revision = git(root, "rev-parse", "--verify", "HEAD").decode().strip()
    tracked = set(git(root, "ls-tree", "-r", "--name-only", "-z", revision).decode().split("\0"))
    missing = sorted(set(INPUTS) - tracked)
    if missing:
        raise ValueError("Missing in HEAD: " + ", ".join(missing))
    if git(root, "status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("A clean checkout is required for release verification")
    return revision


def materialize(root, target, revision=None):
    digest = hashlib.sha256()
    for rel in INPUTS:
        src = root/rel
        if not src.is_file() or src.is_symlink() or not src.resolve().is_relative_to(root.resolve()):
            raise ValueError("Missing or invalid candidate input: " + rel)
        data = src.read_bytes()
        if revision:
            head = git(root,"cat-file","blob",revision+":"+rel)
            if data != head and (rel.endswith(".gz") or data.replace(b"\r\n",b"\n") != head.replace(b"\r\n",b"\n")):
                raise ValueError("Source differs from HEAD: "+rel)
            data = head
        digest.update(rel.encode()+b"\0"+hashlib.sha256(data).digest())
        out = target/rel
        out.parent.mkdir(exist_ok=True, parents=True)
        with out.open("xb") as stream:
            stream.write(data)
    return digest.hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", action="store_true", help="Test local files only, no release approval")
    args=parser.parse_args()
    try:
        revision=None if args.snapshot else require_clean(ROOT)
        with tempfile.TemporaryDirectory(prefix="reelcue-candidate-") as folder:
            digest=materialize(ROOT,Path(folder),revision)
            subprocess.run([sys.executable,"-B","-m","unittest","discover","-s","tests","-v"],
                           cwd=folder,check=True)
            print("Verified",revision or "WORKTREE ONLY",len(INPUTS),"inputs",digest)
    except subprocess.CalledProcessError as exc:
        parser.error("Candidate check failed. Verify repository access and test results.")
    except (ValueError,OSError) as exc:
        parser.error(str(exc))


if __name__=="__main__":
    main()

