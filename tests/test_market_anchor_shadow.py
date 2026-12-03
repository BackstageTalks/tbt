import copy
import hashlib
import json
from datetime import date
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import market_anchor_shadow as shadow

MV = "v7.2.1-test"
ROOT = Path(__file__).resolve().parents[1]


def pub(i, section, pm, o1, o2, won, day):
    fair = (1 / o1) / (1 / o1 + 1 / o2)
    snap = {"event_id": f"ev{i}", "scheduled_at": f"{day}T18:00:00+00:00", "provider_id": 1,
            "market_captured_at": f"{day}T09:00:00+00:00", "selection_id": "p1", "odds": o1,
            "players": {"player1": {"id": "p1"}, "player2": {"id": "p2"}},
            "two_way_match_winner": {"player1_odds": o1, "player2_odds": o2, "provider_id": 1,
                                     "captured_at": f"{day}T09:00:00Z"}}
    return {"market": "match_winner", "section": section, "publication_status": "published",
            "publication_key": f"{section}:{i}", "betting_day": day,
            "issued_at": f"{day}T10:{i % 60:02d}:00+00:00", "provider_id": 1,
            "model_probability": pm, "fair_implied_probability": round(fair, 4), "odds": o1,
            "selection": "Secret Player Name", "issued_snapshot": snap,
            "result": {"correct": won, "settled_at": f"{day}T22:00:00+00:00"}}


def ledger(n=300):
    rows = []
    for i in range(n):
        day = f"2026-11-{1 + i % 20:02d}"
        o1 = round(1.2 + (i % 9) / 10, 2)
        sec = ("top_daily", "value", "prime")[i % 3]
        rows.append({"model_version": MV, "event_id": f"ev{i}",
                     "competition": "Challenger" if i % 2 else "Weird Cup 99",
                     "player1": "Secret Player Name", "player2": "Other Secret",
                     "market_publications": [pub(i, sec, 0.7, o1, 2.6, i % 4 != 0, day)]})
    rows.append({"model_version": "other",
                 "market_publications": [pub(999, "prime", .6, 1.6, 2.4, True, "2026-11-02")]})
    rows[0]["market_publications"].append(dict(rows[0]["market_publications"][0]))  # duplicate key
    rows[1]["market_publications"][0]["result"] = {"status": "void"}
    rows[2]["market_publications"][0]["result"] = None
    return rows


def build(led, **kw):
    return shadow.build(led, MV, date(2026, 11, 1), date(2026, 11, 30), seed=kw.get("seed", 7))


class BundleTest(unittest.TestCase):
    def write(self, d, ledger_bytes, manifest_sha=None):
        (Path(d) / "ledger.json").write_bytes(ledger_bytes)
        sha = hashlib.sha256(ledger_bytes).hexdigest()
        man = json.dumps({"files": {"ledger.json": {"sha256": manifest_sha or sha,
                                                    "bytes": len(ledger_bytes)}}}).encode()
        (Path(d) / shadow.MANIFEST).write_bytes(man)
        return {"ledger.json": (1, len(ledger_bytes), sha),
                shadow.MANIFEST: (2, len(man), hashlib.sha256(man).hexdigest())}

    def test_manifest_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            pinned = self.write(d, b"[]", manifest_sha="0" * 64)
            with self.assertRaises(shadow.AuditUnavailable):
                shadow.verify_bundle(d, pinned)

    def test_release_digest_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            pinned = self.write(d, b"[]")
            (Path(d) / "ledger.json").write_bytes(b"[1]")
            with self.assertRaises(shadow.AuditUnavailable):
                shadow.verify_bundle(d, pinned)

    def test_matching_bundle_passes(self):
        with tempfile.TemporaryDirectory() as d:
            pinned = self.write(d, b"[]")
            self.assertEqual(shadow.verify_bundle(d, pinned), pinned["ledger.json"][2])


class AdmissionTest(unittest.TestCase):
    def reason(self, mutate):
        led = ledger(4)
        mutate(led[3], led[3]["market_publications"][0])
        _, counts = shadow.settled_rows(led, MV, date(2026, 11, 1), date(2026, 11, 30))
        return {k for k in counts if k.startswith("rejected_")}

    def test_valid_row_admitted_with_rederived_fair(self):
        rows, counts = shadow.settled_rows(ledger(4), MV, date(2026, 11, 1), date(2026, 11, 30))
        self.assertEqual(counts["eligible"], 2)  # rows 0 and 3; 1 void, 2 pending
        self.assertAlmostEqual(rows[-1]["pk"], (1 / 1.5) / (1 / 1.5 + 1 / 2.6))
        self.assertNotIn("rejected_", "".join(counts))

    def test_declared_offer_day_must_match_local_issue_day(self):
        self.assertEqual(self.reason(lambda r, p: p.update(betting_day="2026-11-03")),
                         {"rejected_timing_invalid"})

    def test_impossible_settlement_timestamps_are_rejected_on_read(self):
        for settled in ("2026-11-04T08:00:00Z", "2026-11-04T17:59:59Z",
                        "2026-11-04T18:01:00", "invalid"):
            with self.subTest(settled=settled):
                self.assertEqual(self.reason(lambda r, p: p["result"].update(settled_at=settled)),
                                 {"rejected_timing_invalid"})

    def test_rejection_reasons(self):
        snap = lambda p: p["issued_snapshot"]
        cases = {
            "no_issuance_snapshot": lambda r, p: p.pop("issued_snapshot"),
            "event_mismatch": lambda r, p: r.update(event_id="other"),
            "incomplete_pair": lambda r, p: snap(p)["two_way_match_winner"].pop("player2_odds"),
            "source_mismatch": lambda r, p: snap(p)["two_way_match_winner"].update(provider_id=2),
            "capture_mismatch": lambda r, p: snap(p).update(market_captured_at="2026-11-04T08:00:00Z"),
            "timing_invalid": lambda r, p: snap(p).update(scheduled_at="2026-11-04T10:00:00Z"),
            "selection_not_in_pair": lambda r, p: snap(p).update(selection_id="p9"),
            "fair_mismatch": lambda r, p: p.update(fair_implied_probability=0.9),
            "missing_model_probability": lambda r, p: p.update(model_probability=None),
        }
        self.assertEqual(set(cases), set(shadow.REJECTIONS))
        for reason, mutate in cases.items():
            with self.subTest(reason=reason):
                self.assertEqual(self.reason(mutate), {"rejected_" + reason})

    def test_capture_after_issue_rejected(self):
        def late(r, p):
            p["issued_snapshot"]["two_way_match_winner"]["captured_at"] = "2026-11-04T11:00:00Z"
            p["issued_snapshot"]["market_captured_at"] = "2026-11-04T11:00:00Z"
        self.assertEqual(self.reason(late), {"rejected_timing_invalid"})

    def test_naive_timestamps_rejected(self):
        self.assertEqual(self.reason(lambda r, p: p.update(issued_at="2026-11-04T10:03:00")),
                         {"rejected_timing_invalid"})


class PrivateReportTest(unittest.TestCase):
    def setUp(self):
        self.rep = build(ledger())

    def test_admission(self):
        a = self.rep["admission"]
        self.assertEqual((a["eligible"], a["void"], a["pending"], a["duplicate_or_unkeyed"]),
                         (298, 1, 1, 1))

    def test_blend_endpoints(self):
        self.assertAlmostEqual(shadow.blend(0.8, 0.6, 1.0), 0.8)
        self.assertAlmostEqual(shadow.blend(0.8, 0.6, 0.0), 0.6)
        self.assertTrue(0.6 < shadow.blend(0.8, 0.6, 0.5) < 0.8)
        self.assertEqual(set(self.rep["overall"]), {f"w_{w:.1f}" for w in shadow.WEIGHTS})

    def test_holdout_splits_whole_days(self):
        h = self.rep["holdout"]
        self.assertEqual((h["train_days"], h["test_days"]), (12, 8))
        self.assertEqual(h["train_n"] + h["test_n"], 298)
        self.assertIn(h["fitted_w_model"], shadow.FIT_GRID)
        rows, _ = shadow.settled_rows(ledger(), MV, date(2026, 11, 1), date(2026, 11, 30))
        train, test, _ = shadow.split(rows)
        self.assertLess(max(r["day"] for r in train), min(r["day"] for r in test))
        rows, _ = shadow.settled_rows(ledger(), MV, date(2026, 11, 1), date(2026, 11, 30))
        self.assertEqual([r["t"] for r in rows], sorted(r["t"] for r in rows))

    def test_bootstrap_deterministic_with_seed(self):
        again = build(ledger())
        self.assertEqual(json.dumps(self.rep, sort_keys=True), json.dumps(again, sort_keys=True))
        ci = self.rep["sections"]["prime"]["roi_day_bootstrap_95"]
        self.assertLessEqual(ci["lower"], ci["upper"])

    def test_no_names_or_row_level_values(self):
        out = json.dumps(self.rep)
        for s in ("Secret", "Weird", "Cup", "2026-11-0", "ev1"):
            self.assertNotIn(s, out)
        self.assertEqual(set(self.rep["competitions"]), {"challenger", "other"})
        self.assertEqual(self.rep["top_what_if"], shadow.SUPPRESSED)  # holdout TOP n < 50
        self.assertTrue(build(ledger(900))["top_what_if"]["limitation_published_rows_only"])

    def test_small_population_fully_suppressed(self):
        rep = build(ledger(40))
        for key in ("overall", "holdout", "sections", "competitions", "top_what_if"):
            self.assertEqual(rep[key], shadow.SUPPRESSED)
        self.assertEqual(rep["admission"]["eligible"], 38)

    def test_segment_below_threshold_suppressed(self):
        led = ledger()
        for i, rec in enumerate(led[:-1]):
            if i % 3 == 2 and i > 120:  # leave ~40 prime rows
                rec["market_publications"][0]["section"] = "value"
        rep = build(led)
        self.assertEqual(rep["sections"]["prime"], shadow.SUPPRESSED)
        self.assertIsInstance(rep["sections"]["value"], dict)

    def test_complement_below_threshold_suppressed(self):
        """A segment whose complement is < 50 would be recoverable by differencing."""
        led = ledger(120)
        for i, rec in enumerate(led[:-1]):
            if i >= 30:
                rec["competition"] = "Challenger"
        rep = build(led)
        self.assertGreaterEqual(rep["admission"]["eligible"], 100)
        self.assertEqual(rep["competitions"]["challenger"], shadow.SUPPRESSED)
        self.assertEqual(rep["competitions"]["other"], shadow.SUPPRESSED)
        self.assertFalse(shadow.publishable_segment(80, 118))
        self.assertTrue(shadow.publishable_segment(50, 100))

    def test_every_published_group_meets_threshold(self):
        def walk(v):
            if isinstance(v, dict):
                if "n" in v:
                    self.assertGreaterEqual(v["n"], shadow.MIN_REPORTABLE_N)
                for c in v.values():
                    walk(c)
        walk(self.rep)

    def test_schema_rejects_unexpected_strings(self):
        bad = copy.deepcopy(self.rep)
        bad["sections"]["prime"] = "Secret Player Name"
        with self.assertRaises(shadow.AuditUnavailable):
            shadow.aggregate_schema(shadow._unsuppress(bad), shadow.REPORT_FIELDS)


class LeakageTest(unittest.TestCase):
    def rows(self, led):
        return shadow.settled_rows(led, MV, date(2026, 11, 1), date(2026, 11, 30))[0]

    def test_result_settled_after_cut_not_in_fit(self):
        led = ledger()
        led[5]["market_publications"][0]["result"]["settled_at"] = "2026-11-25T00:00:00Z"
        led[7]["market_publications"][0]["result"].pop("settled_at")
        train, _, info = shadow.split(self.rows(led))
        self.assertEqual(info["excluded_unsettled_before_cut"], 2)
        self.assertNotIn("ev5", {r["event"] for r in train})
        self.assertNotIn("ev7", {r["event"] for r in train})

    def test_event_in_train_and_test_dropped_from_test(self):
        led = ledger()
        led[19]["event_id"] = "ev3"  # day 20 (test) shares a canonical event with day 4 (train)
        led[19]["market_publications"][0]["issued_snapshot"]["event_id"] = "ev3"
        train, test, info = shadow.split(self.rows(led))
        self.assertEqual(info["excluded_event_overlap"], 1)
        self.assertFalse({r["event"] for r in train} & {r["event"] for r in test})

    def test_what_if_uses_holdout_rows_only(self):
        rep = build(ledger(900))
        rows = self.rows(ledger(900))
        _, test, _ = shadow.split(rows)
        test_top_days = len({r["day"] for r in test if r["section"] == "top_daily"})
        self.assertEqual(rep["top_what_if"]["days"], test_top_days)
        self.assertEqual(rep["top_what_if"]["blend_w_model"], rep["holdout"]["fitted_w_model"])

    def test_prepared_snapshot_only_is_rejected(self):
        led = ledger(4)
        p = led[3]["market_publications"][0]
        p["prepared_snapshot"] = p.pop("issued_snapshot")
        _, counts = shadow.settled_rows(led, MV, date(2026, 11, 1), date(2026, 11, 30))
        self.assertEqual(counts["rejected_no_issuance_snapshot"], 1)


FAKE_GH = r'''#!/usr/bin/env bash
mode="$FAKE_MODE"; store="$FAKE_STORE"
echo "SECRET-CLIENT-DETAIL $*" >&2
args="$*"
if [[ "$args" == *"--method PUT"* ]]; then
  [[ "$mode" == reject ]] && exit 1
  for a in "$@"; do [[ "$a" == content=* ]] && printf '%s' "${a#content=}" > "$store"; done
  exit 0
fi
if [[ "$args" == *"--jq .sha"* ]]; then echo "gh: Not Found (HTTP 404)" >&2; exit 1; fi
if [[ "$args" == *"--jq .content"* ]]; then
  [[ "$mode" == mismatch ]] && { printf 'e30K'; exit 0; }
  cat "$store"; exit 0
fi
[[ "$mode" == public ]] && { echo "false,true"; exit 0; }
echo "true,true"
'''


class PersistTest(unittest.TestCase):
    def run_persist(self, mode):
        import os
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            bindir = Path(d) / "bin"
            bindir.mkdir()
            (bindir / "gh").write_text(FAKE_GH)
            (bindir / "gh").chmod(0o755)
            report = Path(d) / "private.json"
            report.write_text('{"brier": 0.1}\n')
            env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "FAKE_MODE": mode,
                   "FAKE_STORE": str(Path(d) / "store"), "DATA_REPO": "o/r", "GH_TOKEN": "x"}
            p = subprocess.run(["bash", str(ROOT / "scripts/market_anchor_persist.sh"), str(report),
                                "research/market-anchor-shadow/2026-11-30-v7.json"],
                               env=env, capture_output=True, text=True)
            return p.returncode, p.stdout + p.stderr

    def test_ok(self):
        self.assertEqual(self.run_persist("ok"), (0, "MARKET_ANCHOR_PRIVATE_PERSISTED_VERIFIED\n"))

    def test_failure_paths_print_fixed_message_only(self):
        for mode, msg in (("public", "Private destination unavailable or not private\n"),
                          ("reject", "Private write rejected\n"),
                          ("mismatch", "Private read-back mismatch\n")):
            with self.subTest(mode=mode):
                code, out = self.run_persist(mode)
                self.assertNotEqual(code, 0)
                self.assertEqual(out, msg)
                self.assertNotIn("SECRET", out)
                self.assertNotIn("brier", out)


class PublicFormatTest(unittest.TestCase):
    def test_public_summary_counts_only(self):
        rep = build(ledger())
        pub = shadow.public_summary(rep["admission"], "abcdef123456")
        md = shadow.public_markdown(pub, MV, "2026-11-01", "2026-11-30")
        self.assertEqual(set(pub), {"status", "ledger_sha256_prefix", "eligible",
                                    "rejected_by_reason", "not_admitted"})
        self.assertEqual(pub["eligible"], 298)
        for value in list(pub["rejected_by_reason"].values()) + list(pub["not_admitted"].values()):
            self.assertIs(type(value), int)
        for forbidden in ("brier", "roi", "hit", "log_loss", "mean", "Secret", "0.", "w_"):
            self.assertNotIn(forbidden, md.lower() if forbidden.islower() else md)

    def test_cli_writes_private_file_and_prints_nothing(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            data = json.dumps(ledger()).encode()
            (Path(d) / "ledger.json").write_bytes(data)
            orig = (shadow.pinned_assets, shadow.verify_bundle)
            shadow.pinned_assets = lambda: {"ledger.json": (1, len(data), "f" * 64)}
            shadow.verify_bundle = lambda *a: None
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    shadow.cli(["--model-version", MV, "--since", "2026-11-01", "--until", "2026-11-30",
                                "--ledger-dir", d, "--out", f"{d}/p/private.json",
                                "--public-out", f"{d}/p/public.md"])
            finally:
                shadow.pinned_assets, shadow.verify_bundle = orig
            self.assertEqual(out.getvalue(), "")
            private = json.loads(Path(f"{d}/p/private.json").read_text())
            self.assertIn("brier", json.dumps(private["overall"]))
            self.assertNotIn("brier", Path(f"{d}/p/public.md").read_text())


class WorkflowTest(unittest.TestCase):
    def test_no_artifact_and_private_destination(self):
        wf = (ROOT / ".github/workflows/market-anchor-shadow.yml").read_text()
        self.assertNotIn("upload-artifact", wf)
        self.assertIn("DATA_REPO: BackstageTalks/tbt-data", wf)
        self.assertIn('test "$state" = "true,true"', wf)
        self.assertIn("scripts/market_anchor_persist.sh", wf)
        self.assertIn("cmp -s", (ROOT / "scripts/market_anchor_persist.sh").read_text())
        self.assertNotIn(">> \"$GITHUB_STEP_SUMMARY\"\n          python", wf)


if __name__ == "__main__":
    unittest.main()
