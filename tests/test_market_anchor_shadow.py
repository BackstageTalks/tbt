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


def pub(i, section, pm, pk, odds, won, day):
    return {"market": "match_winner", "section": section, "publication_status": "published",
            "publication_key": f"{section}:{i}", "betting_day": day,
            "issued_at": f"{day}T10:{i % 60:02d}:00",
            "model_probability": pm, "fair_implied_probability": pk, "odds": odds,
            "selection": "Secret Player Name", "result": {"correct": won}}


def ledger(n=60):
    rows = []
    for i in range(n):
        day = f"2026-11-{1 + i % 20:02d}"
        pk = 0.5 + (i % 9) / 20
        sec = ("top_daily", "value", "prime")[i % 3]
        rows.append({"model_version": MV, "competition": "Challenger" if i % 2 else "Weird Cup 99",
                     "player1": "Secret Player Name", "player2": "Other Secret",
                     "market_publications": [pub(i, sec, min(0.95, pk + 0.15), pk,
                                                 round(1 / pk, 2), i % 4 != 0, day)]})
    rows.append({"model_version": "other",
                 "market_publications": [pub(999, "prime", .6, .6, 1.6, True, "2026-11-02")]})
    rows[0]["market_publications"].append(dict(rows[0]["market_publications"][0]))  # duplicate key
    rows[1]["market_publications"][0]["result"] = {"status": "void"}
    rows[2]["market_publications"][0]["result"] = None
    return rows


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


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.rep = shadow.build(ledger(), MV, date(2026, 11, 1), date(2026, 11, 30), seed=7)

    def test_admission(self):
        a = self.rep["admission"]
        self.assertEqual((a["eligible"], a["void"], a["pending"], a["duplicate_or_unkeyed"]),
                         (58, 1, 1, 1))

    def test_blend_endpoints(self):
        self.assertAlmostEqual(shadow.blend(0.8, 0.6, 1.0), 0.8)
        self.assertAlmostEqual(shadow.blend(0.8, 0.6, 0.0), 0.6)
        self.assertTrue(0.6 < shadow.blend(0.8, 0.6, 0.5) < 0.8)
        self.assertEqual(set(self.rep["overall"]), {f"w_{w:.1f}" for w in shadow.WEIGHTS})

    def test_holdout_is_chronological_60_40(self):
        h = self.rep["holdout"]
        self.assertEqual((h["train_n"], h["test_n"]), (34, 24))
        self.assertIn(h["fitted_w_model"], shadow.FIT_GRID)
        rows, _ = shadow.settled_rows(ledger(), MV, date(2026, 11, 1), date(2026, 11, 30))
        self.assertEqual([r["t"] for r in rows], sorted(r["t"] for r in rows))

    def test_bootstrap_deterministic_with_seed(self):
        again = shadow.build(ledger(), MV, date(2026, 11, 1), date(2026, 11, 30), seed=7)
        self.assertEqual(json.dumps(self.rep, sort_keys=True), json.dumps(again, sort_keys=True))
        ci = self.rep["sections"]["prime"]["roi_day_bootstrap_95"]
        self.assertLessEqual(ci["lower"], ci["upper"])

    def test_no_names_or_row_level_values(self):
        out = json.dumps(self.rep) + shadow.markdown(self.rep, MV, "a", "b", "abc")
        for s in ("Secret", "Weird", "Cup", "2026-11-0"):
            self.assertNotIn(s, out)
        self.assertEqual(set(self.rep["competitions"]), {"challenger", "other"})
        self.assertTrue(self.rep["top_what_if"]["limitation_published_rows_only"])


if __name__ == "__main__":
    unittest.main()
