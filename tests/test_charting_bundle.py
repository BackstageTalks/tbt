import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts import charting_bundle as source


class TestChartingBundle(unittest.TestCase):
    def setUp(self):
        cache = tempfile.TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        self.root = Path(cache.name)
        self.files = {
            "charting-m-matches.csv": b"match_id\n1\n",
            "charting-w-matches.csv": b"match_id\n2\n",
            "README.md": f"{source.ATTRIBUTION} {source.REPO} {source.LICENSE_PATH}".encode(),
        }

    def pin_fixture(self):
        hashes = {k: hashlib.sha256(v).hexdigest() for k, v in self.files.items()}
        digest = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
        return patch.dict(source.MANIFESTS, {source.SHA: digest})

    def upstream(self, sha=source.SHA):
        raw = io.BytesIO()
        with ZipFile(raw, "w") as archive:
            archive.comment = sha.encode()
            for name, data in self.files.items():
                archive.writestr(f"tennis_MatchChartingProject-{sha}/{name}", data)
        raw.seek(0)
        return patch("urllib.request.urlopen", return_value=raw)

    def test_pins(self):
        self.assertEqual(source.SHA, "4d704ceefc1348940b5daaab15d8c424ee21d984")
        self.assertEqual(source.OLD_SHA, "1813a1309b7ed7ebf1c7e884b32bf675d00e4edf")
        self.assertNotEqual(source.MANIFESTS[source.SHA], source.MANIFESTS[source.OLD_SHA])
        with self.assertRaises(ValueError):
            source.bundle(self.root, "HEAD")

    def test_cache_rechecks_bytes_without_network_or_rewrite(self):
        with self.pin_fixture(), self.upstream() as download:
            path = source.bundle(self.root)
            metadata = path.with_suffix(".json")
            report = json.loads(metadata.read_text())
            self.assertEqual(report["commit"], source.SHA)
            self.assertEqual(report["license"], "CC BY-NC-SA 4.0")
            self.assertEqual(set(report["files"]), set(self.files))
            before = [p.stat().st_mtime_ns for p in (path, metadata)]
            self.assertEqual(path, source.bundle(self.root))
            self.assertEqual(before, [p.stat().st_mtime_ns for p in (path, metadata)])
            with ZipFile(path, "a") as archive:
                archive.writestr("unexpected.csv", "x")
            with self.assertRaisesRegex(ValueError, "manifest mismatch"):
                source.bundle(self.root)
            download.assert_called_once_with(
                f"https://codeload.github.com/{source.REPO}/zip/{source.SHA}", timeout=120
            )

    def test_bad_upstream_never_cached(self):
        with self.pin_fixture():
            with self.upstream(source.OLD_SHA), self.assertRaisesRegex(ValueError, "commit"):
                source.bundle(self.root)
            self.files["charting-m-matches.csv"] = b"changed"
            with self.upstream(), self.assertRaisesRegex(ValueError, "manifest mismatch"):
                source.bundle(self.root)
            self.files.pop("charting-m-matches.csv")
            with self.upstream(), self.assertRaisesRegex(ValueError, "manifest mismatch"):
                source.bundle(self.root)
        self.files["README.md"] = b"no license"
        with self.pin_fixture(), self.upstream(), self.assertRaisesRegex(ValueError, "license"):
            source.bundle(self.root)
        self.assertFalse(list(self.root.iterdir()))
