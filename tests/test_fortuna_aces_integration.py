"""Offline Fortuna parser -> publication -> Python/browser price contract tests."""
from __future__ import annotations

from copy import deepcopy
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "api"), str(ROOT / "tests")]

from ace_working_odds import selected_ace_odds, verified_ace_odds
from archive_fortuna_aces import archive
from fortuna_aces_capture import INDEX, ORIGIN, collect
from fortuna_aces_quotes import ARCHIVE_PREFIX, DATA_REPO, attach_prices, load_evening_report
from test_archive_fortuna_aces import FakeGitHub
from test_fortuna_aces_quotes import archive_name, card, html, report, CAPTURE, MORNING, DAY, URL
from tbt.services.ace_ou_evidence import FIELD
from tbt.services.market_selection import annotate_market_publication_candidates
from tbt.services.publication import (
    confirm_market_publications, prepare_market_publication_evidence,
    restore_published_market_snapshots, validate_market_publication_candidate,
)

EVIDENCE_FIELDS = (
    "odds_source", "odds_bookmaker", "odds_provider_event_id", "odds_market_name",
    "odds_market_id", "odds_source_url", "odds_source_sha256", "odds_scheduled_at",
    "odds_pair", "odds_over_option_id", "odds_under_option_id", "provider_id",
    "captured_at", "odds_contract_version", "price_contract", "market_line", "ou_side",
)


def priced_fixture():
    model = card()
    model.update(projection_scope="player", projection_metric="aces", projection_label="Hráč · Esá",
                 model_version="offline-integration-fixture", created_at=MORNING.isoformat(),
                 winner_id="p1", confidence=.72)
    rows, stats = attach_prices([model], report(), now=MORNING, betting_day=DAY)
    if stats["matched_aces"] != 1:
        raise AssertionError("Synthetic source fixture must pass the real parser/consumer")
    return model, rows[0]


def issued_fixture(priced=None):
    model, original = priced_fixture()
    priced = deepcopy(priced if priced is not None else original)
    annotated = annotate_market_publication_candidates([model], ace_picks=[priced])
    pending = annotated[0]["market_publication_candidates"]
    ledger = [{**model, "market_publications": pending}]
    feed = {"ace_picks": [priced], "sg_picks": [], "generated_at": MORNING.isoformat()}
    prepared, prepared_count = prepare_market_publication_evidence(ledger, feed, now=MORNING)
    confirmed, issued_count = confirm_market_publications(
        prepared, feed, now=MORNING + timedelta(seconds=1), require_prepared=True)
    if (prepared_count, issued_count) != (1, 1):
        raise AssertionError("Fixture publication must pass normal prepare/confirm gates")
    return feed, confirmed


class FortunaCaptureArchiveIntegration(unittest.TestCase):
    def collect_inventory(self, details, catalogs, *, stop_after_pacing=False):
        categories = [f"{ORIGIN}/stavkovanie/tenis/test-cat-{n}?tab=matches"
                      for n in range(catalogs - 1)]
        selected = [URL, *(f"{URL}-{n}" for n in range(1, details))]
        index = ''.join(f'<a href="{url}">Fixture</a>' for url in categories + selected)
        finished = ('<div data-testing-selector="DetailPage">'
                    '<section data-testing-selector="FinishedMatchSubpage">'
                    '<div data-testing-selector="EmptyStateCard"></div></section></div>')
        def get(url):
            if url == INDEX:
                return index
            if url in categories:
                return ""
            if url in selected:
                return html() if url == URL else finished
            self.fail("Synthetic capture must not access any other URL")
        kwargs = dict(get=get, now=CAPTURE, sleep_seconds=0)
        if not stop_after_pacing:
            return collect(date.fromisoformat(DAY), **kwargs)
        clock = [0.]
        def sleep(seconds):
            clock[0] += seconds
        with patch("fortuna_aces_capture.clock.monotonic", side_effect=lambda: clock[0]), patch("fortuna_aces_capture.clock.sleep", side_effect=sleep):
            return collect(date.fromisoformat(DAY), **{**kwargs, "sleep_seconds": 0.6, "max_seconds": 1})

    def archive_then_load(self, capture, *, old_archive_listed=False):
        from datetime import datetime
        terminal = datetime.fromisoformat(capture["completed_at"])
        filename = archive_name(7, terminal=terminal)
        folder = f"{ARCHIVE_PREFIX}/{DAY}"
        fake = FakeGitHub(path=f"{folder}/{filename}", blob=True)
        with TemporaryDirectory() as work:
            path = Path(work) / "report.json"
            raw = (json.dumps(capture, ensure_ascii=False) + "\n").encode()
            path.write_bytes(raw)
            receipt = archive(path, repo=DATA_REPO, run_id=7, attempt=1, runner=fake)
        self.assertEqual(receipt["status"], "PERSISTED_VERIFIED_READBACK")
        self.assertEqual(receipt["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(fake.saved, raw)
        self.assertEqual(len(fake.puts), 1)
        def read(args):
            self.assertNotIn("PUT", args)
            if args[-1] == f"repos/{DATA_REPO}/contents/{folder}":
                entries = [{"name": filename, "type": "file"}]
                if old_archive_listed:
                    entries.append({"name": archive_name(9, terminal=terminal - timedelta(seconds=1)),
                                    "type": "file"})
                return json.dumps(entries).encode()
            if "/contents/" in args[-1]:
                self.assertTrue(args[-1].endswith("/" + filename), "never revive an older price")
            return fake(args)
        return load_evening_report(betting_day=DAY, now=MORNING, runner=read)

    def test_complete_large_capture_is_archived_read_back_and_attaches(self):
        for details, catalogs in ((125, 9), (200, 13)):
            with self.subTest(details=details, catalogs=catalogs):
                capture = self.collect_inventory(details, catalogs)
                self.assertEqual((capture["detail_requests"], capture["catalog_requests"],
                                  capture["provider_requests"]), (details, catalogs, details + catalogs))
                self.assertFalse(capture["coverage_truncated"])
                self.assertEqual(capture["exact_aces_pairs"], 1)
                loaded, status = self.archive_then_load(capture)
                self.assertEqual(status, "loaded")
                selected = card()
                rows, counts = attach_prices([selected], loaded, now=MORNING, betting_day=DAY)
                self.assertEqual(counts["matched_aces"], 1)
                self.assertEqual((rows[0]["odds_source"], rows[0]["provider_id"], rows[0]["odds"]),
                                 ("fortuna_sk", 4, 1.90))
                self.assertIsNone(selected["odds"])

    def test_impossible_counts_or_partial_coverage_do_not_revive_older_prices(self):
        capture = self.collect_inventory(125, 9)
        deadline = self.collect_inventory(2, 1, stop_after_pacing=True)
        self.assertEqual(deadline["errors"][0]["reason"], "capture_time_budget_exceeded")
        self.assertEqual(deadline["exact_aces_pairs"], 1)
        self.assertTrue(deadline["coverage_truncated"])
        for bad in (
            {**capture, "detail_requests": 201, "provider_requests": 210},
            {**capture, "catalog_requests": 14, "provider_requests": 139},
            {**capture, "provider_requests": 135},
            {**capture, "coverage_truncated": True},
            self.collect_inventory(201, 1), deadline,
        ):
            with self.subTest(details=bad["detail_requests"], catalogs=bad["catalog_requests"],
                              total=bad["provider_requests"], status=bad["status"]):
                loaded, status = self.archive_then_load(bad, old_archive_listed=True)
                self.assertEqual((loaded, status), (None, "invalid_latest_snapshot"))
                selected = card()
                rows, counts = attach_prices([selected], loaded, now=MORNING, betting_day=DAY)
                self.assertEqual(counts["matched_aces"], 0)
                self.assertEqual(rows, [selected])


class FortunaPublicationIntegration(unittest.TestCase):
    def test_real_parser_to_server_price_guard_preserves_model_identity(self):
        model, priced = priced_fixture()
        self.assertEqual(verified_ace_odds(priced), 1.90)
        self.assertEqual(selected_ace_odds(priced), (1.90, True))
        for field in ("event_id", "selection_id", "player1", "player2", "projection",
                      "opponent_projection", "projection_model", "projection_confidence"):
            self.assertEqual(priced[field], model[field])
        self.assertIsNone(model["odds"])
        self.assertEqual(model["price_status"], "projection_only")

    def test_annotation_deep_copies_all_evidence_into_pending_publication(self):
        model, priced = priced_fixture()
        original = deepcopy(priced)
        annotations = annotate_market_publication_candidates([model], ace_picks=[priced])
        publication = annotations[0]["market_publication_candidates"][0]
        for field in EVIDENCE_FIELDS:
            self.assertEqual(publication[field], original[field], field)
        self.assertEqual(verified_ace_odds(publication), 1.90)
        self.assertEqual(publication["publication_status"], "pending")
        self.assertIsNone(publication["issued_at"])
        priced["odds_pair"]["over"] = 8.8
        self.assertEqual(publication["odds_pair"]["over"], 1.90)

    def test_real_publication_lifecycle_retains_quote_for_later_results(self):
        feed, ledger = issued_fixture()
        publication = ledger[0]["market_publications"][0]
        self.assertEqual(publication["publication_status"], "published")
        self.assertEqual(publication["issued_snapshot"]["source"], "pre_deploy_feed_confirmed")
        evidence = publication["issued_snapshot"][FIELD]
        self.assertEqual(evidence["quote"]["source"], "fortuna_sk")
        self.assertEqual(evidence["quote"]["decimal_odds"], 1.90)
        self.assertEqual(evidence["line"], feed["ace_picks"][0]["market_line"])
        self.assertEqual(evidence["probabilities"]["push"], 0)
        for field in EVIDENCE_FIELDS:
            self.assertEqual(publication[field], feed["ace_picks"][0][field], field)
        # A publication does not carry its parent scheduled_at; the captured
        # source start still permits independent verification after settlement.
        self.assertNotIn("scheduled_at", publication)
        self.assertEqual(verified_ace_odds(publication), 1.90)
        self.assertEqual(validate_market_publication_candidate(feed, ledger), 1)

    def test_new_price_and_provenance_restore_exact_issued_snapshot(self):
        feed, ledger = issued_fixture()
        issued = ledger[0]["market_publications"][0]
        current = deepcopy(feed)
        newer = current["ace_picks"][0]
        newer.update(odds=2.15, captured_at=MORNING.isoformat(), odds_market_id="ufo:mkt:999",
                     odds_source_sha256="f" * 64, odds_pair={"over": 2.15, "under": 1.65},
                     odds_over_option_id="new-over", odds_under_option_id="new-under")
        before = deepcopy((current, ledger))
        restored = restore_published_market_snapshots(current, ledger)
        self.assertEqual((current, ledger), before)
        restored_row = restored["ace_picks"][0]
        self.assertEqual(restored_row["odds"], issued["odds"])
        for field in EVIDENCE_FIELDS:
            self.assertEqual(restored_row[field], issued[field], field)
        public_issued = deepcopy(issued)
        del public_issued["prepared_snapshot"][FIELD]
        del public_issued["issued_snapshot"][FIELD]
        self.assertEqual(restored_row["market_publications"], [public_issued])
        self.assertEqual(verified_ace_odds(restored_row), 1.90)

    def test_equal_price_does_not_keep_a_newer_quote_provenance(self):
        feed, ledger = issued_fixture()
        issued = ledger[0]["market_publications"][0]
        current = deepcopy(feed)
        current["ace_picks"][0].update(
            captured_at=MORNING.isoformat(), odds_market_id="ufo:mkt:999",
            odds_source_sha256="f" * 64, odds_over_option_id="new-over",
            odds_under_option_id="new-under", odds_pair={"over": 1.90, "under": 1.65})
        restored = restore_published_market_snapshots(current, ledger)["ace_picks"][0]
        for field in EVIDENCE_FIELDS:
            self.assertEqual(restored[field], issued[field], field)
        self.assertEqual(verified_ace_odds(restored), 1.90)

    def test_issued_primary_price_cannot_receive_fortuna_provenance(self):
        _, priced = priced_fixture()
        primary = deepcopy(priced)
        primary.update(odds_source="propline", provider_id=2, odds_bookmaker="Original Book",
                       odds_provider_event_id="123", odds_market_name="player_aces")
        fortuna_only = ("odds_market_id", "odds_source_url", "odds_source_sha256", "odds_scheduled_at",
                        "odds_pair", "odds_over_option_id", "odds_under_option_id")
        for field in fortuna_only:
            primary.pop(field)
        _, ledger = issued_fixture(primary)
        # Same odds/contract is still a different source. The first issued
        # provider record is authoritative, including absence of Fortuna data.
        restored = restore_published_market_snapshots({"ace_picks": [priced], "sg_picks": []}, ledger)
        row = restored["ace_picks"][0]
        self.assertEqual((row["odds_source"], row["provider_id"], row["odds_bookmaker"]),
                         ("propline", 2, "Original Book"))
        for field in fortuna_only:
            self.assertNotIn(field, row, field)
        self.assertEqual(verified_ace_odds(row), 1.90)


@unittest.skipUnless(shutil.which("node"), "Node.js required for actual browser helper parity")
class FortunaBrowserParity(unittest.TestCase):
    def node_prices(self, rows):
        script = r"""
const fs=require('node:fs'),vm=require('node:vm');
const app=fs.readFileSync('web/app.js','utf8');
function source(name){
  const start=app.indexOf('  function '+name+'(');
  const end=app.indexOf('  function ',start+12);
  if(start<0||end<=start)throw new Error('Missing browser helper: '+name);
  return app.slice(start,end);
}
const sandbox={};vm.createContext(sandbox);
vm.runInContext(source('verifiedFortunaAceContract')+source('verifiedAceProviderOdds')
  +source('acePlaceholderOdds'),sandbox);
const rows=JSON.parse(fs.readFileSync(0,'utf8')),before=JSON.stringify(rows);
const prices=rows.map(row=>sandbox.verifiedAceProviderOdds(row));
if(JSON.stringify(rows)!==before)throw new Error('Price validation mutated the source');
process.stdout.write(JSON.stringify(prices));
"""
        process = subprocess.run(["node", "-e", script], input=json.dumps(rows), cwd=ROOT,
                                 text=True, capture_output=True, timeout=15)
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        return json.loads(process.stdout)

    def test_parser_output_and_issued_snapshot_have_equal_python_js_prices(self):
        _, priced = priced_fixture()
        _, ledger = issued_fixture()
        publication = ledger[0]["market_publications"][0]
        under = deepcopy(priced)
        under.update(ou_side="under", odds=under["odds_pair"]["under"])
        rows = [priced, publication, under]
        self.assertEqual(self.node_prices(rows), [verified_ace_odds(row) for row in rows])
        self.assertEqual(self.node_prices(rows), [1.90, 1.90, 1.85])

    def test_missing_corrupted_one_sided_or_post_start_evidence_rejected_equally(self):
        _, priced = priced_fixture()
        variants = []
        names = []
        for field in (name for name in EVIDENCE_FIELDS if name != "odds_market_name"):
            row = deepcopy(priced)
            row.pop(field)
            variants.append(row)
            names.append("missing:" + field)
        for name, patch in (
            ("one_sided", {"odds_pair": {"over": 1.90}}),
            ("same_options", {"odds_under_option_id": priced["odds_over_option_id"]}),
            ("blank_option", {"odds_over_option_id": " "}),
            ("at_start", {"captured_at": priced["odds_scheduled_at"]}),
            ("post_start", {"captured_at": "2026-11-30T12:01:00+00:00"}),
            ("naive_capture", {"captured_at": "2026-11-29T22:00:01"}),
            ("wrong_source", {"odds_source": "unsupported"}),
            ("wrong_provider", {"provider_id": 2}),
            ("wrong_host", {"odds_source_url": priced["odds_source_url"].replace("www.ifortuna.sk", "evil.example")}),
            ("integer_line", {"market_line": 10}),
            ("boolean_line", {"market_line": True}),
            ("pair_mismatch", {"odds_pair": {"over": 1.95, "under": 1.85}}),
            ("below_floor", {"odds": 1.49, "odds_pair": {"over": 1.49, "under": 1.85}}),
            ("existing_two_decimal_guard", {"odds": 2.0, "odds_pair": {"over": 2.0, "under": 1.85}}),
        ):
            variants.append({**deepcopy(priced), **patch})
            names.append(name)
        python_prices = [verified_ace_odds(row) for row in variants]
        node_prices = self.node_prices(variants)
        for name, python_price, node_price in zip(names, python_prices, node_prices):
            with self.subTest(case=name):
                self.assertIsNone(python_price)
                self.assertEqual(node_price, python_price)


if __name__ == "__main__":
    unittest.main()
