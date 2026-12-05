from pathlib import Path
import os
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/preserve_failed_history_private.sh"
FAKE_GH = """#!/usr/bin/env python3
from pathlib import Path
import os, shutil, sys
args = sys.argv[1:]
dest = Path(os.environ["RESCUE_FAKE_REMOTE"])
with (dest / "calls").open("a") as out:
    print(" ".join(args[:2]), file=out)
if args[:2] == ["repo", "view"]:
    print("BackstageTalks/tbt-data\\t" + os.environ.get("TEST_VISIBILITY", "PRIVATE"))
elif args[:2] == ["release", "create"]:
    assert args[args.index("-R") + 1] == "BackstageTalks/tbt-data"
    source = args[3:args.index("-R")]
    for file in source:
        shutil.copyfile(file, dest / Path(file).name)
elif args[:2] == ["release", "download"]:
    assert args[args.index("-R") + 1] == "BackstageTalks/tbt-data"
    out = Path(args[args.index("-D") + 1])
    for file in dest.iterdir():
        if file.name == "calls":
            continue
        shutil.copyfile(file, out / file.name)
    if os.environ.get("TEST_CORRUPT"):
        (out / "history-2026.parquet").write_text("different")
else:
    raise SystemExit(4)
"""


class PrivateHistoryRecoveryTests(unittest.TestCase):
    def run_script(self, *, have_partition=True, symlink=False, **overrides):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / ".cache/tbt/history"
            data.mkdir(parents=True)
            if have_partition and not symlink:
                (data / "history-2026.parquet").write_bytes(b"synthetic only")
            elif symlink:
                (data / "history-2026.parquet").symlink_to("/dev/null")
            (data / "download_report.json").write_text("{}")
            (data / "ignore-me.json").write_text('{"ignored": true}')
            fake = root / "gh"
            fake.write_text(FAKE_GH)
            fake.chmod(0o700)
            dest = root / "fake-remote"
            dest.mkdir()
            env = dict(os.environ, PATH=f"{root}:{os.environ['PATH']}",
                       RESCUE_FAKE_REMOTE=str(dest), GITHUB_REPOSITORY="BackstageTalks/tbt",
                       GITHUB_REF="refs/heads/main", GITHUB_RUN_ID="123",
                       GITHUB_RUN_ATTEMPT="1", TBT_DATA_GH_TOKEN="synthetic-only",
                       TBT_DATA_REPOSITORY="BackstageTalks/tbt-data", **overrides)
            res = subprocess.run(["bash", str(SCRIPT)], cwd=root, env=env, text=True,
                                 capture_output=True, check=False)
            calls = (dest / "calls").read_text().splitlines() if (dest / "calls").exists() else []
            return res, calls, set(x.name for x in dest.iterdir())

    def test_exact_private_copy_verified(self):
        r, calls, names = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(calls, ["repo view", "release create", "release download"])
        self.assertEqual(names, {"calls", "history-2026.parquet", "download_report.json", "SHA256SUMS"})
        self.assertIn("verified readback of 2 files", r.stdout)
        self.assertNotIn("history-2026", r.stdout + r.stderr)

    def test_public_destination_stops_before_upload(self):
        r, calls, _ = self.run_script(TEST_VISIBILITY="PUBLIC")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(calls, ["repo view"])

    def test_corrupt_readback_fails(self):
        r, calls, _ = self.run_script(TEST_CORRUPT="1")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("verified readback", r.stdout)
        self.assertEqual(calls, ["repo view", "release create", "release download"])

    def test_empty_runner_does_not_publish(self):
        r, calls, _ = self.run_script(have_partition=False)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(calls, [])
        self.assertIn("nothing published", r.stdout)

    def test_symlink_is_refused_before_upload(self):
        r, calls, _ = self.run_script(symlink=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(calls, ["repo view"])


if __name__ == "__main__":
    unittest.main()
