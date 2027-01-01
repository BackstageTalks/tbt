"""Offline verified-snapshot rollover and workflow wiring tests. No real jobs."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.cdb_first_match import verify_wait


NOW = datetime(2027, 1, 1, 8, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"


def write(path, data):
    raw = json.dumps(data).encode()
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


class Rollover(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.receipt = self.root / "source.json"
        self.years = {}
        self.files = {}
        self.partition(2026)
        self.seal()

    def partition(self, year):
        name = f"history-{year}.parquet"
        self.years[str(year)] = {"asset": name, "rows": 1}
        self.files[name] = {"sha256": write(self.root / name, ["synthetic"])}

    def seal(self):
        inventory = write(self.root / "history_manifest.json", {"years": self.years})
        self.files["history_manifest.json"] = {"sha256": inventory}
        bundle = write(self.root / "_tbt_bundle_manifest.json", {"files": self.files})
        write(self.receipt, {"status": "verified", "manifest_sha256": bundle})

    def wait(self, reader="coverage", now=NOW):
        verify_wait(self.root, self.receipt, 2027, reader, now)

    def test_clocks_and_timeout(self):
        self.wait()
        self.wait("players")
        boundary = datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc)
        self.wait("players", boundary)
        with self.assertRaises(ValueError):
            self.wait("coverage", boundary)
        for reader in ("coverage", "players"):
            with self.assertRaises(ValueError):
                self.wait(reader, NOW.replace(day=2))
            with self.assertRaises(ValueError):
                self.wait(reader, NOW.replace(year=2028))

    def test_declared_but_missing_is_never_waiting(self):
        self.partition(2027)
        self.seal()
        (self.root / "history-2027.parquet").unlink()
        with self.assertRaises(ValueError):
            self.wait()
        del self.years["2027"]
        self.seal()
        with self.assertRaises(ValueError):
            self.wait()
        self.years["2027"] = {"rows": 1}
        del self.files["history-2027.parquet"]
        self.seal()
        with self.assertRaises(ValueError):
            self.wait()

    def test_corruption_and_stale_receipt(self):
        for name in ("source.json", "history_manifest.json", "_tbt_bundle_manifest.json",
                     "history-2026.parquet"):
            path = self.root / name
            original = path.read_bytes()
            write(path, {"status": "failed"})
            with self.assertRaises(ValueError):
                self.wait()
            path.write_bytes(original)

    def test_empty_or_misdirected_prior_year(self):
        for entry in ({"rows": 0}, {"rows": 1, "asset": "history-2027.parquet"}):
            self.years["2026"] = entry
            self.seal()
            with self.assertRaises(ValueError):
                self.wait()
        self.years.clear()
        del self.files["history-2026.parquet"]
        (self.root / "history-2026.parquet").unlink()
        self.seal()
        with self.assertRaises(ValueError):
            self.wait()

    def branch(self, reader, corr="c123", strategy="players", mode="collect"):
        # Extract only the local conditional. Mock the day and terminate before
        # any reader/provider command. Keep the actual shell pipefail behavior.
        coverage = reader == "coverage"
        workflow = "cdb-coverage-daily" if coverage else "matchstat-bulk-collect"
        source = (WORKFLOWS / (workflow + ".yml")).read_text()
        start = source.rindex("          if [[", 0, source.index("python scripts/cdb_first_match.py"))
        end = source.index("\n          fi", start)
        guard = source[start:end] + "\n          fi\necho READER"
        prefix = ".cache/cov/current" if coverage else "work/history"
        receipt = ".cache/cov/source-report.json" if coverage else "work/source-snapshot.json"
        guard = guard.replace(prefix, ".").replace(receipt, "source.json")
        guard = guard.replace(".cache/cov/coverage-", "coverage-")
        guard = guard.replace("python scripts/cdb_first_match.py", '"$PY" runner.py')
        (self.root / "runner.py").write_text(
            "import sys\nsys.path.insert(0," + repr(str(ROOT)) + ")\n"
            "from scripts import cdb_first_match as c\n"
            "from datetime import datetime\n"
            "from unittest.mock import patch\n"
            "with patch.object(c, 'datetime') as clock:\n"
            "    clock.now.return_value = datetime(2027,1,1,8,tzinfo=c.timezone.utc)\n"
            "    c.main()\n"
        )
        return subprocess.run(
            ["bash", "-euo", "pipefail", "-c", guard], cwd=self.root, text=True,
            env={"PY": sys.executable, "year": "2027", "IN_YEAR": "2027", "IN_MODE": mode,
                 "IN_STRATEGY": strategy, "IN_CORR": corr, "GITHUB_STEP_SUMMARY": "summary"},
            capture_output=True, timeout=10,
        )

    def test_both_guards_wait_and_next_tick_continues(self):
        for reader in ("coverage", "players"):
            first = self.branch(reader)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertIn("WAITING_FIRST_MATCH", first.stdout)
            # The coverage reader stops, the players collector goes on with the previous season.
            self.assertEqual("READER" in first.stdout, reader == "players")
            self.assertEqual("previous season 2026" in first.stdout, reader == "players")
        status = json.loads((self.root / "coverage-2027.json").read_text())
        self.assertIsNone(status["coverage"])
        self.assertFalse((self.root / "report.json").exists())
        self.partition(2027)
        self.seal()
        for reader in ("coverage", "players"):
            self.assertEqual(self.branch(reader).stdout.strip(), "READER")

    def test_shell_guard_keeps_error_and_mode_boundaries(self):
        write(self.receipt, {"status": "failed"})
        for reader in ("coverage", "players"):
            result = self.branch(reader)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("WAITING_FIRST_MATCH", result.stdout)
            self.assertNotIn("READER", result.stdout)
        for params in ({"mode": "probe"}, {"mode": "build"}, {"strategy": "draws"}, {"corr": ""}):
            self.assertEqual(self.branch("players", **params).stdout.strip(), "READER")
