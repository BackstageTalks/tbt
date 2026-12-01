"""Synthetic joins; excludes stored after-issue modifications and raw output."""
from copy import deepcopy
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from issued_replay_evidence import commitment_digest, normalized_rows, offer_day, proven_offer_days, stamp

NOW = datetime(2026, 12, 1, 23, tzinfo=timezone.utc)
DAY = date(2026, 12, 1)


def ledger():
    issued = "2026-12-01T05:00:12Z"
    available = "2026-12-01T04:55:00Z"
    starts = "2026-12-01T08:30:00Z"
    prepared = {"schema":2, "source":"pre_deploy_feed",
                "prepared_at":available,"feed_generated_at":available,
                "event_id":"fixture-event","section":"top_daily","market":"match_winner",
                "commitment_sha256":"a"*64,"selection_id":"player-2","model_version":"demo",
                "scheduled_at":starts,"odds":1.66,"market_captured_at":available,
                "model_probability":0.83,"blinq_probability":0.77,
                "players":{"player1":{"id":"player-1"},"player2":{"id":"player-2"}},
                "two_way_match_winner":{"player1_odds":2.5,"player2_odds":1.66,
                    "odds_source":"propline","odds_bookmaker":"known-book","odds_provider_event_id":"42"}}
    publish = dict(prepared_snapshot=prepared,
                   issued_snapshot=dict(prepared,source="pre_deploy_feed_confirmed",confirmed_at=issued),
                   issued_at=issued,publication_status="published",betting_day=DAY.isoformat(),
                   selection_id="player-2",section="top_daily",market="match_winner",
                   model_version="demo",model_probability=.83,odds=1.66,result={"correct":True,
                   "settled_at":"2026-12-01T10:00:00Z","scheduled_at":starts})
    row={"event_id":"fixture-event","tour":"ATP","tournament_id":"fixture-draw",
         "market_publications":[publish]}
    hashed=commitment_digest(row,publish)
    prepared["commitment_sha256"]=hashed
    publish["issued_snapshot"]["commitment_sha256"]=hashed
    return [row]


class ProofTest(unittest.TestCase):
    def run_proof(self, rows):
        return normalized_rows(rows, DAY, DAY, now=NOW)

    def test_decided_h2h_selected_side(self):
        rows,counts=self.run_proof(ledger())
        self.assertEqual(counts["eligible"],1)
        self.assertEqual((rows[0]["odds"],rows[0]["other_odds"],rows[0]["outcome"]),
                         (1.66,2.5,"win"))

    def test_do_not_treat_missing_corrected_clock_as_old_settlement(self):
        data=ledger()
        data[0]["market_publications"][0]["result"]["corrected_at"]="not-recorded"
        rows,counts=self.run_proof(data)
        self.assertEqual(rows[0]["outcome"],"pending")
        self.assertEqual(counts["raw_settled_time_missing"],1)

    def test_no_later_proof_or_ambiguous_booking(self):
        data=ledger()
        data[0]["market_publications"][0]["issued_snapshot"]["market_captured_at"]="2026-12-01T06:10:00Z"
        rows,counts=self.run_proof(data)
        self.assertEqual(rows,[])
        self.assertEqual(counts["legacy_or_unproven"],1)
        data=ledger()
        data[0]["market_publications"][0]["result"]["actual_started_at"]="2026-12-01T05:00:00Z"
        rows,counts=self.run_proof(data)
        self.assertEqual(rows,[])
        self.assertEqual(counts["time_or_day_conflict"],1)

    def test_quote_rewrite_cannot_keep_old_committed_evidence(self):
        data=ledger()
        data[0]["market_publications"][0]["odds"]=1.99
        rows,counts=self.run_proof(data)
        self.assertEqual(rows,[])
        self.assertEqual(counts["legacy_or_unproven"],1)

    def test_disagreeing_duplicates_never_contribute(self):
        data=ledger()
        changed=deepcopy(data[0])
        changed["market_publications"][0]["result"]["correct"]=False
        rows,counts=self.run_proof(data+[changed])
        self.assertEqual(rows,[])
        self.assertEqual(counts["duplicate_conflict"],1)

    def test_covered_day_needs_cutoff_digest_and_exact_row(self):
        data=ledger()
        data[0]["market_publications"][0]["result"]["actual_started_at"]="2026-12-01T08:30:01Z"
        rows,_=self.run_proof(data)
        sections={"top_daily_picks":[{"event_id":"fixture-event","selection_id":"player-2"}],
                  "value_picks":[],"prime_picks":[],"ace_picks":[]}
        digest_src={"betting_day":DAY.isoformat(),"source_feed_generated_at":None,
                    "top_daily_rule":None,"sections":{k:sections[k] for k in ("top_daily_picks","value_picks","ace_picks")}}
        sha=hashlib.sha256(json.dumps(digest_src,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        confirmed="2026-12-01T05:00:20Z"
        snapshot=dict(sections,schema=1,confirmed_only=True,betting_day=DAY.isoformat(),generated_at=confirmed,
                      totals={k:len(v) for k,v in sections.items()},final_offer={"schema":1,"status":"final",
                      "betting_day":DAY.isoformat(),"confirmed_at":confirmed,"premium_sha256":sha})
        self.assertEqual(proven_offer_days(snapshot, rows, DAY, DAY),(DAY.isoformat(),))
        self.assertEqual(proven_offer_days(snapshot,[],DAY,DAY),())
        snapshot["final_offer"]["premium_sha256"]="0"*64
        self.assertEqual(proven_offer_days(snapshot,rows,DAY,DAY),())

    def test_betting_day_and_time_are_explicit(self):
        self.assertEqual(offer_day(stamp("2026-12-01T04:59:59Z")),"2026-11-30")
        self.assertEqual(offer_day(stamp("2026-12-01T05:00:00Z")),"2026-12-01")
        self.assertIsNone(stamp("2026-12-01T05:00:00"))


if __name__=="__main__":
    unittest.main()
