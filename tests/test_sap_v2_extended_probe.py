"""Offline tests for extended V6 + V2 point-by-point pilot."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from scripts import sap_v2_extended_probe as ext
from test_sap_v2_coverage_probe import status, headers, sample, NOW, ENV

EXT_ENV = {**ENV, "SAP_EXTENDED_APPROVAL": ext.APPROVAL}

class Transport:
    def __init__(self, fail=None, bad_v6=False, missing_headers=False):
        self.routes = []
        self.fail = fail
        self.bad_v6 = bad_v6
        self.missing_headers = missing_headers

    def __call__(self, key, path, permitted):
        assert key == EXT_ENV["SAP"]
        self.routes.append(path)
        if path == ext.STATUS:
            return status(), {}
        n = len(self.routes)-1
        hdr = headers(50-n)
        if n == self.fail:
            raise ext.base.Stop("http_404")
        if self.missing_headers and n == 2:
            hdr = {}
        for sport in ext.base.SPORTS:
            if path == ext.V2_PATHS[sport]:
                names = ext.TT_BUCKETS if sport == "table-tennis" else ("Other", "Other")
                events = [sample(sport, ext.DAY, 100000+i) for i in range(len(names))]
                for e, name in zip(events, names):
                    e["tournament"]["name"] = name
                return {"events": events}, hdr
            if path == ext.V6_PATHS[sport]:
                ev = sample(sport, ext.DAY, 100000)
                score = ev["homeScore"]; away = ev["awayScore"]
                row = {"id":"v6fake123", "sportId":ext.SPORT_IDS[sport],"matchStatus":3,
                       "matchTime":ev["startTimestamp"],"homeTeam":{"name":"Private Name A","id":"v6h"},
                       "awayTeam":{"name":"Private Name B","id":"v6a"},
                       "competition":{"name":"TT Elite Series","id":"v6c"},
                       "homeScores":[score["current"]]+[v for k,v in score.items() if k.startswith("period")],
                       "awayScores":[away["current"]]+[v for k,v in away.items() if k.startswith("period")]}
                return {"success":True,"sport":sport,"matches":[row],"count":2 if self.bad_v6 else 1}, hdr
        assert path in permitted
        return {"pointByPoint":[{"set":1, "points":[{"homePoint":1,"awayPoint":0}],
                                 "games":[{"points":[{"homePoint":"15","awayPoint":"0"}]}]}]}, hdr

class TestExtended(unittest.TestCase):
    def invoke(self, transport, env=EXT_ENV):
        raw = io.StringIO()
        run = ext.run
        with patch.object(ext, "run", lambda: run(env, transport, NOW)), contextlib.redirect_stdout(raw):
            rc = ext.main()
        for value in ("Private Name", "v6fake123", EXT_ENV["SAP"], "100000", "private@example.test"):
            self.assertNotIn(value, raw.getvalue())
        return rc, json.loads(raw.getvalue())

    def test_exact_twelve_data_plus_one_status(self):
        t = Transport()
        rc, r = self.invoke(t)
        self.assertEqual((rc, r["data_attempts"],r["http_attempts"],len(t.routes)), (0,12,13,13))
        self.assertEqual(len([x for x in t.routes if "point-by-point" in x]),6)

    def test_original_mode_not_authorized(self):
        t = Transport()
        rc, r = self.invoke(t, ENV)
        self.assertEqual((rc,r["http_attempts"],len(t.routes)),(1,0,0))

    def test_missing_v6_header_stops_before_more_calls(self):
        t = Transport(missing_headers=True)
        rc, r = self.invoke(t)
        self.assertEqual((rc,len(t.routes),r["reason"]),(1,3,"quota_headers_missing"))

    def test_count_mismatch_not_a_good_day(self):
        t = Transport(bad_v6=True)
        rc,r = self.invoke(t)
        self.assertEqual((rc,len(t.routes),r["reason"]),(1,3,"v6_count_or_sport_mismatch"))

    def test_404_is_not_usable_and_no_retry(self):
        t = Transport(fail=7)
        rc,r = self.invoke(t)
        self.assertEqual((rc,len(t.routes),r["reason"]),(1,8,"http_404"))
        self.assertEqual(r["data_completed"],6)

    def test_duplicate_id_excluded(self):
        e=sample("table-tennis",ext.DAY,123)
        self.assertEqual(ext.samples([e,e],"table-tennis"),[])

    def test_tt_reconciliation_true_only_complete(self):
        e=sample("table-tennis",ext.DAY,123)
        sets=[]
        for i in range(1,4):
            h=a=0; points=[]
            for _ in range(e["awayScore"][f"period{i}"]):
                a+=1;points.append({"homePoint":h,"awayPoint":a})
            for _ in range(e["homeScore"][f"period{i}"]):
                h+=1;points.append({"homePoint":h,"awayPoint":a})
            sets.append({"set":i,"points":points,"score":{"serving":-1}})
        result=ext.pbp_summary({"pointByPoint":sets},"table-tennis",e)
        self.assertTrue(result["tt_sequence_reconciles_every_final_set"])
        self.assertFalse(result["server_for_every_point_proven"])
        sets[1]["points"].pop(0)
        self.assertFalse(ext.pbp_summary({"pointByPoint":sets},"table-tennis",e)["tt_sequence_reconciles_every_final_set"])

    def test_v6_array_mapping_is_candidate_not_proof(self):
        t=Transport()
        t(EXT_ENV["SAP"],ext.STATUS,set())
        v2,_=t(EXT_ENV["SAP"],ext.V2_PATHS["table-tennis"],set())
        v6,_=t(EXT_ENV["SAP"],ext.V6_PATHS["table-tennis"],set())
        # Synthetic rows share identity across four leagues, so ambiguity is detected.
        s=ext.v6_summary(v6,"table-tennis",v2["events"])
        self.assertFalse(s["absolute_coverage_proven"])
        self.assertEqual(s["leagues"]["TT Elite Series"]["unmatched_or_ambiguous_v2"],1)
        s=ext.v6_summary(v6,"table-tennis",v2["events"][:1])
        self.assertEqual(s["leagues"]["TT Elite Series"]["candidate_period_slots_match_coherent_v2"],1)

    def test_transport_identifies_application_and_stops_on_403(self):
        point = ext.pbp_path("table-tennis", 123)
        for route in (ext.STATUS, ext.V2_PATHS["tennis"], ext.V6_PATHS["handball"], point):
            with self.subTest(route=route), patch.object(ext, "build_opener") as factory:
                opener = factory.return_value
                opener.open.side_effect = HTTPError("https://example.invalid", 403, "Forbid", {}, None)
                with self.assertRaisesRegex(ext.base.Stop, "^http_403$"):
                    ext.fetch(EXT_ENV["SAP"], route, frozenset({point}))
                opener.open.assert_called_once()
                req = opener.open.call_args.args[0]
                self.assertEqual(req.full_url, ext.HOST + route)
                self.assertEqual({k.lower(): v for k, v in req.header_items()}, {
                    "user-agent": "BlinQ-Research-Pilot/1.0",
                    "x-api-key": EXT_ENV["SAP"], "accept": "application/json"})

    def test_unrecognized_pbp_not_coverage(self):
        self.assertEqual(ext.pbp_summary({"raw":[]}, "tennis", {}),{"shape":"unrecognized_or_absent","usable_points":0})

if __name__=="__main__":
    unittest.main()
