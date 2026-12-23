"""Offline checks for a CDB fill tick before provider dependencies install."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from tbt.providers import quota_sample


class QuotaSampleSkip(unittest.TestCase):
    def run_without_dependencies(self, folder):
        return subprocess.run(
            [sys.executable, "-S", "-m", "tbt.providers.quota_sample"],
            env={"RUNNER_TEMP": folder,
                 "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "api")},
            cwd=folder, capture_output=True, text=True, timeout=10,
        )

    def test_empty_tick_needs_neither_httpx_nor_token(self):
        with tempfile.TemporaryDirectory() as folder:
            result = self.run_without_dependencies(folder)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("no observations", result.stdout)

    def test_corrupt_sample_is_not_a_skip(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "quota-pro.json").write_text("private-input")
            result = self.run_without_dependencies(folder)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("JSONDecodeError", result.stderr)
            self.assertNotIn("private-input", result.stderr + result.stdout)

    def test_gain_only_is_still_sent(self):
        client = Mock()
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            os.environ, {"RUNNER_TEMP": folder, "QUOTA_TOKEN": "fixture"}, clear=True
        ), patch.dict(sys.modules, {"httpx": client}):
            Path(folder, "quota-gain.json").write_text('{"fields":3}')
            quota_sample.publish()
            client.post.assert_called_once()
            self.assertEqual(client.post.call_args.kwargs["json"], {"gain": {"fields": 3}})
            client.post.return_value.raise_for_status.assert_called_once()
