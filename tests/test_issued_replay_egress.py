from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import issued_replay_aggregate as replay


class EgressTest(unittest.TestCase):
    def test_exact_empty_shape_passes_and_no_false_performance(self):
        clv = replay.summarize_clv([], ())
        combo = replay.combo_report([])
        replay.aggregate_schema({"schema":1,"clv":clv,"combos":combo}, replay.REPORT_FIELDS)
        self.assertEqual(combo["coverage"]["covered_days"],0)
        self.assertEqual(clv["overall"]["close_n"],0)
        self.assertIsNone(clv["overall"]["metrics"]["clv_pct"]["mean"])

    def test_nonempty_normalized_rows_export_only_aggregates(self):
        from test_issued_replay_evidence import DAY, NOW, ledger
        rows, counts = replay.normalized_rows(ledger(),DAY,DAY,now=NOW)
        clv = replay.summarize_clv(rows,())
        combo = replay.combo_report(rows,covered_days=())
        report={"schema":1,"admission":counts,"clv":clv,"combos":combo}
        replay.aggregate_schema(report, replay.REPORT_FIELDS)
        import json
        payload=json.dumps(report)
        for private in ("fixture-event", "player-2", "known-book","fixture-draw"):
            self.assertNotIn(private,payload)

    def test_untrusted_text_or_identity_keys_are_rejected(self):
        for bad in ({"clv":{"gaps":{"private_match_name":1}}},
                    {"clv":{"overall":{"issued_n":"private_match_name"}}},
                    {"clv":{"overall":{"issued_n":[123,456]}}},
                    {"combos":{"schema":float("nan")}},
                    {"combos":{"schema":123456789012345}}):
            with self.assertRaises(replay.AuditUnavailable):
                replay.aggregate_schema(bad,replay.REPORT_FIELDS)

    def test_unresolved_assets_stop_before_private_download(self):
        with patch.object(replay,"get",return_value={
                "tag_name":replay.TAG,"assets":[{"name":"blinq-txn-uncommitted.json"}]}):
            with self.assertRaisesRegex(replay.AuditUnavailable,"unresolved"):
                replay.assets()

    def test_http_cli_only_gets_known_repo(self):
        with patch.object(replay,"command",return_value=b'{"ok":true}') as run:
            self.assertEqual(replay.get(replay.PREFIX),{"ok":True})
            run.assert_called_once_with(["api","--hostname","github.com","--method","GET",replay.PREFIX],missing=False)
        with self.assertRaises(replay.AuditUnavailable):
            replay.get("repos/offscope/repo")

    def test_workflow_only_manual_no_writer_and_pins_upload_path(self):
        root=Path(__file__).resolve().parents[1]
        job=(root/".github/workflows/issued-clv-combo-aggregate.yml").read_text()
        self.assertIn("workflow_dispatch:",job)
        self.assertIn("contents: read",job)
        self.assertNotIn("schedule:",job)
        self.assertNotIn("  push:",job)
        self.assertIn("secrets.TBT_DATA_READ_GH_TOKEN",job)
        self.assertNotIn("secrets.TBT_DATA_GH_TOKEN",job)
        self.assertNotIn("gh workflow run",job)
        self.assertIn("persist-credentials: false",job)
        self.assertIn("    if: github.ref == 'refs/heads/main'",job)
        self.assertIn("path: ${{ runner.temp }}/issued-aggregate/report.json",job)


if __name__=="__main__":
    unittest.main()
