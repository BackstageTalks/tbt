"""Replay the evening workflow audit without network, secrets or CDB writes."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from propline_evening_odds import collect_bulk, SOURCE_URL
from propline_evening_quotes import _valid_report
from test_propline_evening_odds import DAY, NOW, example, research


class EveningBoard(unittest.TestCase):
    def test_reserve_and_rejected_accounts_yield_one_board_without_details(self):
        accounts = {"PROPL_" + suffix: suffix for suffix in ("B", "M", "K", "D", "L", "BT")}
        used = []

        def board(url, *, key, observe):
            self.assertEqual(url, SOURCE_URL)
            used.append(key)
            if key != "primary":
                raise RuntimeError("prop_line_daily_reserve_reached")
            return example(), 100

        with patch.dict(os.environ, accounts | {"PROPL": "primary"}, clear=True), \
                patch("propline_evening_odds._fetch_url", board):
            report = collect_bulk(DAY, now=NOW)
        self.assertCountEqual(used[:-1], accounts.values())
        self.assertEqual(used[-1], "primary")
        self.assertEqual(report["provider_http_attempts"], 7)
        self.assertEqual((report["provider_requests"], report["provider_event_requests"]), (1, 0))
        self.assertTrue(_valid_report(report, betting_day=DAY.isoformat(), now=NOW))

    def test_outage_stops_on_first_supplemental_account(self):
        with patch.dict(os.environ, {"PROPL": "primary", "PROPL_L": "supplemental"}, clear=True), \
                patch("propline_evening_odds._fetch_url", side_effect=RuntimeError("prop_line_http_503")) as api, \
                patch("sys.stdout", new_callable=io.StringIO) as output:
            with self.assertRaisesRegex(RuntimeError, "prop_line_http_503"):
                collect_bulk(DAY, now=NOW)
            self.assertEqual(api.call_count, 1)
            self.assertEqual(api.call_args.kwargs["key"], "supplemental")
            self.assertEqual(json.loads(output.getvalue())["provider_http_attempts"], 1)


class EveningReadBack(unittest.TestCase):
    def audit(self, data, saved):
        workflow = (ROOT / ".github/workflows/propline-evening-odds.yml").read_text(encoding="utf-8")
        inline = workflow.split("          python - <<'PY'\n", 1)[1].split("\n          PY", 1)[0]
        env = dict(BETTING_DAY=DAY.isoformat(), DATA_REPO="BackstageTalks/tbt-data", GITHUB_RUN_ID="42")
        with patch.dict(os.environ, env, clear=True), patch.object(sys, "path", sys.path.copy()), \
                patch.object(Path, "read_bytes", return_value=data), patch.object(Path, "write_text"), \
                patch.object(subprocess, "run") as put, patch.object(subprocess, "check_output", return_value=saved) as get, \
                patch("sys.stdout", new_callable=io.StringIO) as output:
            exec(compile(textwrap.dedent(inline), "propline-evening-odds.yml", "exec"), {})
        self.assertEqual(put.call_count, 1)
        endpoint = f"repos/{env['DATA_REPO']}/contents/research/propline-evening-odds/{DAY}/propline-42.json"
        self.assertEqual(put.call_args.args[0][:5], ["gh", "api", "-X", "PUT", endpoint])
        get.assert_called_once_with(["gh", "api", "-H", "Accept: application/vnd.github.raw+json", endpoint],
                                    timeout=60)
        return json.loads(output.getvalue())

    def test_raw_readback_below_and_above_inline_limit(self):
        for padding in (0, 3 * 1024 * 1024):
            report = dict(research(), provider_http_attempts=1, padding="x" * padding)
            data = (json.dumps(report) + "\n").encode()
            result = self.audit(data, data)
            self.assertEqual(result["status"], "PERSISTED_VERIFIED_READBACK")
            self.assertEqual(result["archive_bytes"], len(data))

    def test_empty_truncated_and_same_length_corruption_block_staging(self):
        data = (json.dumps(dict(research(), provider_http_attempts=2)) + "\n").encode()
        for saved in (b"", data[:-1], data[:-1] + b" "):
            with self.assertRaisesRegex(RuntimeError, "Independent persisted research read-back mismatch"):
                self.audit(data, saved)
