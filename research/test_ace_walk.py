"""Small synthetic tests of the manual offline runner; no provider or DB."""
import unittest
from collections import Counter
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile

import numpy as np
from tbt.schemas import MatchRecord
from tbt.services import ace_selection as live
from tbt.services.ace_ou_evidence import win_push_loss
from ace_walk import Projection, Rates, actuals, exposure, historical_partitions, read_research_partition, pav_points_fast, replay, main
from ace_assessment import METHODS,LINES,normal_over,nb_over,nb_most,assess,_paired_day_ci,decide


def match(i,day,a=5,b=2,fmt=3,surface="hard"):
    return MatchRecord(
        str(i),"atp",day,"a","A","b","B",surface=surface,
        tournament_level="ATP 250",tournament_id="t",status="finished",winner_id="a",best_of=fmt,
        stats={"p1_aces":a,"p2_aces":b,"p1_service_points_total":65,"p2_service_points_total":65})


class AceWalkTests(unittest.TestCase):
    def test_exact_streaming_count_projection_parity(self):
        day=datetime(2023,1,1,12,tzinfo=timezone.utc)
        history=[match(i,day+timedelta(days=i),a=i%7,b=None if i%4==0 else i%5,
                       surface="hard" if i%3 else "clay",fmt=3 if i%2 else 5) for i in range(25)]
        now=day+timedelta(days=35)
        query=match(100,now)
        stream=Projection()
        for row in history:
            stream.observe(row,actuals(row))
        histories,baselines,_=live._history_index(history,now.replace(hour=0))
        pair=stream.pair(query)
        for i,(a,b) in enumerate((("a","b"),("b","a"))):
            ref=live._projection(a,b,"aces",histories,baselines["aces"],now,surface="hard",best_of=3)
            for key in ref:
                self.assertAlmostEqual(ref[key],pair[i][key],places=10,msg=key)

    def test_same_day_is_frozen_and_future_updates_follow_day(self):
        first=datetime(2023,12,10,12,tzinfo=timezone.utc)
        old=[match(i,first+timedelta(days=i)) for i in range(15)]
        day=datetime(2024,1,1,12,tzinfo=timezone.utc)
        first_run=list(replay(old+[match(100,day,30,1),match(101,day+timedelta(hours=1)),match(102,day+timedelta(days=1))],Counter()))
        second_run=list(replay(old+[match(100,day,1,30),match(101,day+timedelta(hours=1)),match(102,day+timedelta(days=1))],Counter()))
        self.assertEqual(first_run[0][5],second_run[0][5])
        self.assertEqual(first_run[1][5],second_run[1][5])
        self.assertNotEqual(first_run[2][5],second_run[2][5])

    def test_exposure_consistency_and_no_fractional_counts(self):
        self.assertEqual(exposure({"p1_service_points_total":65,"p1_service_points_total_n":65,
                                   "p2_return_points_total":65},1,2),65)
        self.assertIsNone(exposure({"p1_service_points_total":65,"p2_return_points_total_n":64},1,2))
        self.assertIsNone(exposure({"p1_service_points_total":65.5},1,2))
        self.assertIsNone(exposure({"p1_service_points_total":65},1,66))

    def test_holdout_closed_and_default_off_no_io(self):
        self.assertIsNone(main(["--history","/must-not-open"]))
        with self.assertRaises(ValueError):
            list(replay([match(1,datetime(2026,1,1,tzinfo=timezone.utc))],Counter()))
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                list(historical_partitions(Path(d),Counter()))

    def test_fast_reader_quarantines_ambiguous_identity_without_merge(self):
        import pandas as pd
        day=datetime(2024,1,1,12,tzinfo=timezone.utc)
        common=dict(tour="atp",scheduled_at=day,surface="hard",tournament="T",
                    tournament_id="tid",tournament_level="ATP 250",round_name="R1",
                    winner_id="a",status="finished",best_of=3,indoor=False,
                    stats_json=json.dumps({"p1_aces":5,"p2_aces":2,"ignored":123}))
        rows=[
            dict(common,match_id="m1",player1_id="a",player2_id="b",provider_context_json='{"id":"p"}'),
            dict(common,match_id="m2",player1_id="a",player2_id="c",provider_context_json='{"id":"p"}'),
            dict(common,match_id="m3",player1_id="a",player2_id="d",provider_context_json="{}"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"history-2024.parquet"
            pd.DataFrame(rows).to_parquet(path,engine="pyarrow")
            audit=Counter()
            safe=read_research_partition(path,2024,3,audit)
            self.assertEqual(len(safe),1)
            self.assertEqual(audit["quarantined"],2)
            self.assertEqual(set(safe[0].stats),{"p1_aces","p2_aces"})
            with self.assertRaises(ValueError):
                read_research_partition(path,2024,4,Counter())

    def test_probability_ou_formula_parity(self):
        means=np.array([0.,.75,2.,4.,8.,12.,25.])
        pred=normal_over(means)
        for i,mu in enumerate(means):
            for j,line in enumerate(LINES):
                self.assertAlmostEqual(pred[i,j],win_push_loss(float(mu),float(line),"over")["win"],places=14)
        nb=nb_over(means)
        self.assertTrue(np.all(np.isfinite(nb)))
        self.assertTrue(np.all(np.diff(nb,axis=1)<=1e-12))
        self.assertAlmostEqual(nb_most(np.array([[6.,6.]]))[0],.5,places=10)
        self.assertGreater(nb_most(np.array([[12.,2.]]))[0],.8)

    def test_fast_calibration_reproduces_production_pav_with_ties(self):
        import random
        rng=random.Random(44)
        for n in (1,19,59,61,79,80,81,119,120,121,1000,10000):
            examples=[(round(rng.uniform(.5,1.),2),rng.randrange(2)) for _ in range(n)]
            self.assertEqual(pav_points_fast(examples),live._pav_points(examples))

    def test_choice_is_frozen_on_development_not_confirmation(self):
        base=dict(mae=4.,ou_logloss=.6,most_logloss=.6)
        score=dict(mae=3.,ou_logloss=.5,most_logloss=.5,
                   paired_ou_logloss_vs_production={"ci95":[-.11,-.01]},
                   paired_most_logloss_vs_production={"ci95":[-.11,-.01]})
        phases={"development_2024":{"all":{"methods":{"production":base,"rate":score,
                                                           "surface":dict(score,ou_logloss=.51)}}},
                "confirmation_2025":{"all":{"methods":{"production":base,
                    "rate":dict(score,paired_most_logloss_vs_production={"ci95":[-.1,.01]}),
                    "surface":dict(score,ou_logloss=.1)}}}}
        result=decide(phases)
        self.assertEqual(result["candidate"],"rate")
        self.assertEqual(result["status"],"NO_GO_CONFIRMATION")

    def test_paired_aggregate_only_and_ties(self):
        old=datetime(2024,12,30,12,tzinfo=timezone.utc)
        days=[old,old+timedelta(days=2),old+timedelta(days=3)]
        rows=[(d.date(),"ATP","hard","atp",act,[[5.]*len(METHODS),[2.]*len(METHODS)],
               [.8]*len(METHODS),[True,True]) for d,act in zip(days,[(5.,2.),(2.,2.),(5.,2.)])]
        out=assess(rows)
        score=out["phases"]["confirmation_2025"]["all"]["methods"]["production"]
        self.assertEqual(score["most_top5_per_day"]["ties"],1)
        self.assertEqual(score["most_top5_per_day"]["wins"],1)
        self.assertEqual(out["status"],"MEASURED_OFFLINE")
        delta=_paired_day_ci(np.array([1.,-1.,2.]),np.array([1,1,2]))
        self.assertAlmostEqual(delta["delta"],2/3,places=7)
        self.assertEqual(delta["days"],2)


if __name__=="__main__":
    unittest.main()
