"""Network-free tests of the exact TML delta review path."""
from types import SimpleNamespace
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import tml_challenger_delta_review as m


def fixture():
    raw=dict(tourney_id="2022-1",match_num="1",tourney_date="20221003",
        tourney_level="C",tourney_name="Synthetic Open",surface="Hard",round="F",
        winner_id="A1",loser_id="B2",best_of="3",score="6-3 6-4")
    for p,v in (("w",(4,1,55,33,26,12,10,2,3)),
                ("l",(0,2,56,35,22,10,9,3,7))):
        raw.update({p+"_"+k:str(x) for k,x in zip(
            ("ace","df","svpt","1stIn","1stWon","2ndWon","SvGms","bpSaved","bpFaced"),v)})
    obs=m.observation(raw,2022,"a"*64,"b"*64,1)
    row={"_review_canonical_tier":"Challenger","match_id":"synthetic","scheduled_day":"2022-10-04","tour":"atp",
        "player1_id":"c1","player2_id":"c2","winner_id":"c1",
        "tournament":"Synthetic Open","surface":"hard","round_name":"Final","best_of":3,
        "status":"finished","stats_json":{"p1_set1_games":6,"p2_set1_games":3,
        "p1_set2_games":6,"p2_set2_games":4,"p1_aces":4,"p2_aces":0}}
    return obs,row,{"A1":"c1","B2":"c2"}


class TestTmlDelta(unittest.TestCase):
    def test_exact_pinned_bundle_required(self):
        p=mock.Mock();p.is_symlink.return_value=False;p.is_file.return_value=True
        p.stat.return_value=SimpleNamespace(st_size=10);p.read_bytes.return_value=b"not pinned"
        with self.assertRaisesRegex(ValueError,"SHA mismatch"):
            m.load_delta(p)

    def test_verified_player_score_context_is_never_import_ready(self):
        obs,row,links=fixture()
        private,report=m.compare_review([obs],[row],links)
        self.assertEqual(len(private),1)
        self.assertGreater(report["typed_null_cells_review_only"],20)
        case=private[0]
        self.assertFalse(case["import_ready"]);self.assertFalse(case["write_authorized"])
        self.assertFalse(case["independent_event_id_attested"])
        self.assertTrue(case["score_attested"])
        self.assertNotIn("p1_aces",case["provisional_null_field_names"])
        self.assertNotIn("p2_aces",case["provisional_null_field_names"])
        self.assertNotIn("incoming_stats",case)

    def test_conflict_holds_whole_match(self):
        obs,row,links=fixture();row["stats_json"]["p1_aces"]=99
        private,report=m.compare_review([obs],[row],links)
        self.assertEqual(private,[])
        self.assertEqual(report["held_any_populated_conflict"],1)

    def test_missing_full_score_holds(self):
        obs,row,links=fixture();del row["stats_json"]["p2_set2_games"]
        private,report=m.compare_review([obs],[row],links)
        self.assertEqual(private,[])
        self.assertEqual(report["held_no_full_score"],1)

    def test_missing_both_player_witness_never_guesses(self):
        obs,row,links=fixture()
        private,report=m.compare_review([obs],[row],{"A1":"c1"})
        self.assertEqual(private,[])
        self.assertEqual(report["blocked_unverified_current_player_pair"],1)

    def test_ambiguous_events_held(self):
        obs,row,links=fixture()
        private,report=m.compare_review([obs],[row,dict(row,match_id="ambiguous")],links)
        self.assertEqual(private,[])
        self.assertEqual(report["ambiguous_canonical_event_candidates"],1)

    def test_reverse_orientation(self):
        obs,row,links=fixture()
        row["player1_id"],row["player2_id"]="c2","c1"
        s=row["stats_json"]
        s["p1_set1_games"],s["p2_set1_games"]=s["p2_set1_games"],s["p1_set1_games"]
        s["p1_set2_games"],s["p2_set2_games"]=s["p2_set2_games"],s["p1_set2_games"]
        s["p1_aces"],s["p2_aces"]=s["p2_aces"],s["p1_aces"]
        private,report=m.compare_review([obs],[row],links)
        self.assertEqual(len(private),1)
        self.assertGreater(report["typed_null_cells_review_only"],20)

    def test_cross_tier_control_held(self):
        obs,row,links=fixture();row["_review_canonical_tier"]="ATP 250"
        private,report=m.compare_review([obs],[row],links)
        self.assertEqual(private,[])
        self.assertEqual(report["held_canonical_tier_mismatch"],1)
        obs,row,links=fixture()
        other=dict(row,match_id="other",_review_canonical_tier="ATP 250")
        private,report=m.compare_review([obs],[row,other],links)
        self.assertEqual(private,[])
        self.assertEqual(report["ambiguous_canonical_event_candidates"],1)

    def test_duplicate_provider_alias_outside_source_year_aborts(self):
        import cdb_coverage_inventory as inv
        import pyarrow.parquet as pq
        import json
        years={str(y):{"asset":f"history-{y}.parquet","rows":1} for y in (2021,2022,2023)}
        def partition(path):
            y=int(path.stem.split("-")[-1])
            row={"match_id":f"id-{y}","scheduled_at":datetime(y,1,1,tzinfo=timezone.utc),
                 "provider_context_json":json.dumps({"_tbt_provider_event_id":12345}),"tour":"wta"}
            return SimpleNamespace(metadata=SimpleNamespace(num_rows=1),
                iter_batches=lambda **kw: [SimpleNamespace(to_pylist=lambda:[row])])
        with mock.patch.object(inv,"checked_snapshot",return_value=("a"*64,"stamp",years)), mock.patch.object(pq,"ParquetFile",side_effect=partition):
            with self.assertRaisesRegex(ValueError,"duplicate match identity"):
                m.current_rows(Path("unused"),Path("unused"),"a"*64)

    def test_source_tier_or_retirement_held(self):
        obs,row,links=fixture();raw=dict(obs["raw_columns"],tourney_level="A")
        with self.assertRaises(ValueError):
            m.observation(raw,2022,"a"*64,"b"*64,1)
        raw=dict(obs["raw_columns"],score="6-3 RET")
        with self.assertRaises(ValueError):
            m.observation(raw,2022,"a"*64,"b"*64,1)


if __name__=="__main__":
    unittest.main()
