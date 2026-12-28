import sys
import unittest
from pathlib import Path
from datetime import datetime, timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from pulse_sk_clv import archive_quotes,same_pulse_contract,summarize, measure, contract
from closing_receipts import receipt

def board():
    return {"schema":1,"captured_at":"2026-12-24T11:00:00Z",
            "price":["market","period","outcome","line","name","odds"],
            "sections":{"sety":[{"book":"nike-sk","event_id":"1","players":["A","B"],
                "scheduled_at":"2026-12-24T12:00:00Z","updated_at":"2026-12-24T10:59:00Z",
                "prices":[["TOTAL_SETS","FULL_TIME","OVER",2.5,"",2.0],
                          ["TOTAL_SETS","FULL_TIME","UNDER",2.5,"",1.8]]}]}}

class PulseClv(unittest.TestCase):
    def test_exact(self):
        q=list(archive_quotes(board(),"2026-12-24T11:03:00Z"))[0]
        c=dict(provider="pulse_sk",bookmaker="Niké",event_id="1",market="TOTAL_SETS",
               line=2.5,side="OVER",players=("A","B"))
        self.assertTrue(same_pulse_contract({**c, "players": ("B","A")}, q))
        self.assertTrue(same_pulse_contract(c,q))
        for k,v in (("bookmaker","Tipsport"),("event_id","2"),("line",3.5),("selection","UNDER"),("home","C")):
            self.assertFalse(same_pulse_contract(c,{**q,k:v}))
    def test_winner_price_follows_player_in_both_orders(self):
        fixture = board()
        event = fixture["sections"].pop("sety")[0]
        # Distinct synthetic prices already in the fixture, now for a two-way winner.
        fixture["sections"]["vitaz"] = [event]
        for player_order in (["A", "B"], ["B", "A"]):
            event["players"] = player_order
            for item, side in zip(event["prices"], ("HOME", "AWAY")):
                item[0], item[2], item[3] = "MATCH_RESULT", side, None
            quotes = list(archive_quotes(fixture, "2026-12-24T11:03:00Z"))
            self.assertEqual(len(quotes), 2)
            for chosen in ("A", "B"):
                c = dict(provider="pulse_sk", bookmaker="Niké", event_id="1", market="MATCH_RESULT",
                         line=None, side=chosen, players=("A", "B"))
                matches = [q["odds"] for q in quotes if same_pulse_contract(c, q)]
                self.assertEqual(matches, [event["prices"][player_order.index(chosen)][5]])
                # Even the correct selected player is insufficient with a different opponent.
                for q in quotes:
                    other = "away" if q["home"] == chosen else "home"
                    self.assertFalse(same_pulse_contract(c, {**q, other: "C"}))

    def test_unreliable_collection(self):
        for end in (None,"2026-12-24T10:59:00Z","2026-12-24T12:01:00Z"):
            self.assertEqual(list(archive_quotes(board(),end)),[])
        b=board(); b["sections"]["sety"][0]["updated_at"]="2026-12-24T11:01:00Z"
        self.assertEqual(list(archive_quotes(b,"2026-12-24T11:03:00Z")),[])
    def test_duplicate(self):
        b=board(); b["sections"]["sety"][0]["prices"].append(b["sections"]["sety"][0]["prices"][0])
        self.assertEqual(list(archive_quotes(b,"2026-12-24T11:03:00Z")),[])
    def test_clusters(self):
        s=summarize([("a",10,1),("a",0,-1),("b",-5,None)])
        self.assertEqual(s["n"],3); self.assertEqual(s["match_clusters"],2)
        self.assertEqual(s["settled_n"],2); self.assertEqual(s["roi_pct"],0)
        self.assertIsNotNone(s["cluster_95_pct"])
        self.assertIsNone(summarize([])["mean_clv_pct"])
    def test_frozen_issued_close_and_actual_settlement(self):
        from issued_replay_evidence import commitment_digest
        row={"event_id":"model-1"}
        pub={"section":"sets","market":"sets","selection_id":"sets:over:2.5","odds":2.2,
             "market_line":2.5,"publication_status":"published","publication_key":"test",
             "model_version":"v","issued_at":"2026-12-24T10:00:00Z",
             "result":{"actual_started_at":"2026-12-24T12:01:00Z","scheduled_at":"2026-12-24T12:00:00Z",
                       "settled_at":"2026-12-24T13:00:00Z","correct":True}}
        prep={"schema":2,"source":"pre_deploy_feed","event_id":"model-1","section":"sets",
              "market":"sets","selection_id":"sets:over:2.5","model_version":"v","odds":2.2,
              "scheduled_at":"2026-12-24T12:00:00Z","tournament_id":"t9","season_id":"s26",
              "feed_generated_at":"2026-12-24T09:00:00Z",
              "prepared_at":"2026-12-24T09:59:00Z","players":{"player1":{"id":"a","name":"A"},
              "player2":{"id":"b","name":"B"}},"betting":{"odds_source":"pulse_sk",
              "odds_bookmaker":"Niké","odds_provider_event_id":"1"}}
        prep["commitment_sha256"]=commitment_digest(row,pub)
        pub["prepared_snapshot"]=prep
        pub["issued_snapshot"]={**prep,"source":"pre_deploy_feed_confirmed","confirmed_at":pub["issued_at"]}
        row["market_publications"]=[pub]
        now=datetime(2026,12,24,14,tzinfo=timezone.utc)
        archive=[(board(),"2026-12-24T11:03:00Z")]
        actual={"model-1":{"event_id":"model-1","player1_id":"a","player2_id":"b","tournament_id":"t9","season_id":"s26",
                 "scheduled_at":"2026-12-24T12:00:00Z","actual_started_at":"2026-12-24T12:01:00Z","observed_at":"2026-12-24T12:02:00Z",
                 "status":"verified_explicit","source":"tennis_api_pro"}}
        report=measure([row],archive,now,actual)["groups"]["SETS"]
        self.assertEqual(report["n"],1)
        self.assertAlmostEqual(report["mean_clv_pct"],10)
        self.assertAlmostEqual(report["roi_pct"],120)
        self.assertEqual(measure([row],archive,now)["exclusions"]["missing_or_invalid_actual_start"],1)
        pub["result"]["actual_start_at"]="2026-12-24T11:02:00Z"
        self.assertEqual(measure([row],archive,now,actual)["groups"]["SETS"]["n"],0)
        del pub["result"]["actual_start_at"]
        pub["ou_side"]="under"
        self.assertEqual(measure([row],archive,now,actual)["groups"]["SETS"]["n"],0)
        del pub["ou_side"]
        pub["market_line"]=3.5
        self.assertEqual(measure([row],archive,now,actual)["groups"]["SETS"]["n"],0)
        pub["market_line"]=2.5
        pub["result"]["actual_started_at"]="2026-12-24T11:02:00Z"
        self.assertEqual(measure([row],archive,now,actual)["groups"]["SETS"]["n"],0)
        actual["model-1"]["actual_started_at"]="2026-12-24T11:02:00Z"
        self.assertEqual(measure([row],archive,now,actual)["groups"]["SETS"]["n"],0)
        actual["model-1"]["actual_started_at"]="2026-12-24T12:01:00Z"
        pub["result"].pop("actual_started_at")
        self.assertEqual(measure([row],archive,now,actual)["groups"]["SETS"]["n"],1)
        row["season_id"]="wrong"
        self.assertEqual(measure([row],archive,now,actual)["groups"]["SETS"]["n"],0)
        del row["season_id"]
        actual["model-1"]["season_id"]="wrong"
        self.assertEqual(measure([row],archive,now,actual)["groups"]["SETS"]["n"],0)
        actual["model-1"]["season_id"]="s26"
        row["scheduled_at"]="2026-12-24T12:00:00Z"
        q=list(archive_quotes(board(),"2026-12-24T11:03:00Z"))
        self.assertIsNone(receipt("x",row,pub,0,q,now)["closing_odds"])
        self.assertEqual(receipt("x",row,pub,0,q,now,actual_start_receipts=actual)["closing_odds"],2.0)
    def test_unproven(self):
        r=measure([{"market_publications":[{"section":"top_daily","publication_status":"published",
            "publication_key":"x"}]}],[],datetime.now(timezone.utc))
        self.assertEqual(r["exclusions"]["unproven_publication"],1)

if __name__=="__main__":
    unittest.main()
