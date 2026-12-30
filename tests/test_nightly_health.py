import io
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock
from contextlib import redirect_stdout
from scripts.daily_alert import alert, seen


class AlertTests(unittest.TestCase):
    def test_daily_marker(self):
        get = Mock(side_effect=[
            {"workflow_runs": [{"status":"in_progress"}, {"status":"completed", "id":12}]},
            {"jobs":[{"check_run_url":"https://example.invalid/check-runs/34"}]},
            [{"message":"other"}, {"message":"same"}]])
        self.assertTrue(seen("daily.yml", "same", datetime(2026,12,30,12,tzinfo=timezone.utc), get))
        self.assertIn("2026-12-29T23:00:00Z", get.call_args_list[0].args[0])
        self.assertIn("/check-runs/34/annotations", get.call_args.args[0])

    def test_repeat_and_outage(self):
        output = io.StringIO()
        with redirect_stdout(output):
            alert("daily.yml", "TIMEOUT", lookup=Mock(return_value=True))
            alert("daily.yml", "TIMEOUT", lookup=Mock(side_effect=OSError("sensitive")))
        self.assertEqual(output.getvalue().count("::error::"), 1)
        self.assertNotIn("sensitive", output.getvalue())

from nightly_health import key_health, verify


class NightlyTests(unittest.TestCase):
    def setUp(self):
        self.accounts = {"ash:main": {"calls":1, "outcome":"data"}}
        self.report = {"status":"ok","accounts":self.accounts}
        self.row = {"run":"45","report":self.accounts,"finished":"t","two_keys":True,
                    "used":{"ash:main":1}}

    def test_key_scope(self):
        self.assertEqual(key_health({"ASH":"a","ASH_B":" a "}), "KEYS")
        self.assertEqual(key_health({"ASH":"a"}), "KEYS")
        self.assertEqual(key_health({"ASH":"a","ASH_B":"b"}), "OK")

    def test_eventual_consistency(self):
        read = Mock(side_effect=[{}, {"day":self.row}])
        sleep = Mock()
        self.assertEqual(verify(self.report,"45","day",read,sleep), "OK")
        sleep.assert_called_once_with(3)
        self.assertEqual(read.call_count,2)

    def test_wrong_run_or_mismatch(self):
        read = Mock(return_value={"day":self.row})
        self.assertEqual(verify(self.report,"46","day",read,Mock()), "READBACK")
        self.assertEqual(read.call_count,2)
        read.reset_mock()
        self.row["used"] = {}
        self.assertEqual(verify(self.report,"45","day",read,Mock()), "READBACK")
        read.assert_called_once()

    def test_auth_quota_and_claim(self):
        read = Mock(return_value={"day":self.row})
        self.accounts["ash:main"].update(stop="HTTP_401",outcome="failure")
        self.assertEqual(verify(self.report,"45","day",read), "AUTH")
        self.accounts["ash:main"].update(stop="HTTP_429",outcome="quota")
        self.assertEqual(verify(self.report,"45","day",read), "BLOCKED")
        self.assertEqual(verify({"status":"already_claimed"},"46","day",read), "DUPLICATE")
        self.row.pop("finished")
        self.assertEqual(verify({"status":"already_claimed"},"46","day",read), "UNFINISHED")

    def test_missing_partial_and_timeout(self):
        read = Mock(return_value={"day":self.row})
        self.assertEqual(verify({"status":"ok","accounts":{}},"45","day",read), "READBACK")
        self.accounts["ash:main"]["unknown_outcome"] = 1
        self.assertEqual(verify(self.report,"45","day",read), "COLLECTION")
        read.assert_called_once()

    def test_workflow_does_not_repeat_provider(self):
        from pathlib import Path
        text = Path(".github/workflows/tennis-nightly.yml").read_text()
        self.assertNotIn("|| secrets.ASH",text)
        self.assertEqual(text.count("python scripts/tennis_collect.py"),1)
        self.assertLess(text.index("nightly_health.py readback"),text.index("apish_ready=$ash"))
