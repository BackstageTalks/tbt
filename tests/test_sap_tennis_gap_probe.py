from datetime import datetime, timezone, timedelta
from dataclasses import replace
import unittest
from unittest.mock import patch

from scripts import sap_tennis_gap_probe as p
from tbt.schemas import MatchRecord

NOW = datetime(2026, 12, 31, 12, tzinfo=timezone.utc)
RESET = NOW.replace(hour=0) + timedelta(days=1)
ENV = {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REPOSITORY": "BackstageTalks/tbt",
       "GITHUB_REF": "refs/heads/main", "GITHUB_RUN_ATTEMPT": "1",
       "GITHUB_SHA": "a" * 40, "SAP_GAP_APPROVED_SHA": "a" * 40,
       "SAP_GAP_ENABLED": "on", "SAP_GAP_APPROVAL": p.APPROVAL,
       "SAP_FREE_NO_TOPUP_CONFIRMED": "true", "SAP": "fake"}
CORE = {"p1_aces": 1, "p2_aces": 2, "p1_double_faults": 2, "p2_double_faults": 1}
SCORES = {"p1_set1_games": 6, "p2_set1_games": 4,
          "p1_set2_games": 6, "p2_set2_games": 1, "total_sets": 2}


def example(uid=1, tour="ITF-M", day=p.DAYS[0], control=False):
    dt = datetime.fromisoformat(day + "T12:31:00+00:00") + timedelta(seconds=uid)
    canonical_tour = "WTA" if tour == "ITF-W" else "ATP"
    level = {"ITF-M": "ITF-M", "ITF-W": "ITF-W", "ATP": "ATP 250"}[tour]
    cat = {"ITF-M": "ITF Men", "ITF-W": "ITF Women", "ATP": "ATP"}[tour]
    names = (f"Test Player {uid}", f"Another Player {uid}")
    old = dict(SCORES)
    if control:
        old.update({key: 0.5 for key in p.TARGET})
        old.update(CORE)
    match = MatchRecord(str(uid), canonical_tour, dt, "11", names[0], "12", names[1],
                        tournament="Example Singles", tournament_level=level,
                        winner_id="11", status="finished", stats=old)
    event = {"id": uid, "startTimestamp": int(dt.timestamp()), "winnerCode": 1,
             "homeTeam": {"id": 101, "name": names[0]}, "awayTeam": {"id": 202, "name": names[1]},
             "status": {"type": "finished"},
             "tournament": {"id": 55, "name": "Example Singles", "category": {"name": cat}},
             "homeScore": {"current": 2, "period1": 6, "period2": 6},
             "awayScore": {"current": 0, "period1": 4, "period2": 1}}
    return match, event


def payload(event_id=1):
    return {"eventId": event_id, "statistics": [{"period": "ALL", "groups": [{"statisticsItems": [
        {"key": "aces", "homeValue": 1, "awayValue": 2},
        {"key": "doubleFaults", "homeValue": 2, "awayValue": 1},
    ]}]}]}


def fake_request(events, *, remaining=100, bad_header=False):
    calls = []
    left = remaining

    def request(key, path, permitted):
        nonlocal left
        assert key == "fake"
        assert path in permitted
        calls.append(path)
        if path == p.STATUS:
            left -= 1
            return {"success": True, "account": {"plan": "Free"},
                    "usage": {"daily_limit": 100, "requests_today": 100 - left,
                              "remaining": left, "reset_at": RESET.isoformat()}}, {}
        left -= 1
        hdr = {"x-ratelimit-limit": "100", "x-ratelimit-remaining": str(left),
               "x-ratelimit-reset": RESET.isoformat()}
        if bad_header:
            hdr.pop("x-ratelimit-remaining")
        if "/schedule/" in path:
            day = path.split("/schedule/")[1].split("?")[0]
            return {"events": events.get(day, []), "page": 1, "totalPages": 1}, hdr
        event_id = int(path.split("/match/")[1].split("/")[0])
        return payload(event_id), hdr
    return request, calls


def run(rows, request, **kwargs):
    return p.run(rows, request=request, env=kwargs.pop("env", ENV),
                 reserve=kwargs.pop("reserve", lambda now, env: now.date().isoformat()),
                 clock=kwargs.pop("clock", lambda: NOW), pause=lambda _: None, **kwargs)


class GapPilot(unittest.TestCase):
    def test_exact_link_and_orientation(self):
        m, e = example()
        rows, _ = p.matches_for({p.DAYS[0]: [e]}, [m])
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0][2])
        reversed_m = m.swapped()
        rows, _ = p.matches_for({p.DAYS[0]: [e]}, [reversed_m])
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0][2])
        self.assertEqual(p.analyse(payload(), rows[0][0], reversed_m, False)["candidate_core_null_cells"], 4)

    def test_wrong_score_winner_or_tournament_held(self):
        m, e = example()
        for bad in (replace(m, stats={**m.stats, "p2_set2_games": 2}),
                    replace(m, winner_id="12"), replace(m, tournament="Another Event"),
                    replace(m, player1_name="T Player 1"),
                    replace(m, scheduled_at=m.scheduled_at + timedelta(seconds=1))):
            self.assertFalse(p.matches_for({p.DAYS[0]: [e]}, [bad])[0])

    def test_ambiguity_and_duplicate_source(self):
        m, e = example()
        second = replace(m, match_id="other")
        self.assertFalse(p.matches_for({p.DAYS[0]: [e]}, [m, second])[0])
        self.assertFalse(p.matches_for({p.DAYS[0]: [e, e]}, [m])[0])
        self.assertFalse(p.matches_for({p.DAYS[0]: [e, {**e, "id": 123}]}, [m])[0])
        self.assertFalse(p.matches_for({p.DAYS[0]: [e]}, [m, m])[0])

    def test_missing_set_or_invalid_status_held(self):
        m, e = example()
        self.assertFalse(p.matches_for({p.DAYS[0]: [e]}, [replace(m, stats={})])[0])
        self.assertFalse(p.matches_for({p.DAYS[0]: [{**e, "winnerCode": 2}]}, [m])[0])
        self.assertFalse(p.matches_for({p.DAYS[0]: [{**e, "status": {"type": "retired"}}]}, [m])[0])

    def test_stats_only_null_fields_and_controls(self):
        m, e = example()
        r = p.event_record(e, p.DAYS[0])
        facts = p.analyse(payload(), r, m, True)
        self.assertEqual(facts["candidate_core_null_cells"], 4)
        control = replace(m, stats={**m.stats, **CORE})
        facts = p.analyse(payload(), r, control, True)
        self.assertEqual(facts["core_controls"], 4)
        self.assertEqual(facts["candidate_core_null_cells"], 0)
        conflict = replace(m, stats={**m.stats, "p1_aces": 9})
        facts = p.analyse(payload(), r, conflict, True)
        self.assertEqual(facts["conflict"], 1)
        self.assertEqual(facts["candidate_core_null_cells"], 0)

    def test_stats_unrecognized_and_wrong_explicit_id_held(self):
        m, e = example()
        r = p.event_record(e, p.DAYS[0])
        self.assertEqual(p.analyse({}, r, m, True), {"shape_held": 1})
        self.assertEqual(p.analyse(payload(9), r, m, True), {"identity_conflict": 1})
        self.assertEqual(p.analyse({"data": payload(), **payload()}, r, m, True), {"shape_held": 1})

    def test_no_default_enable_no_old_alias_fallback(self):
        req, calls = fake_request({})
        for env in ({}, {**ENV, "SAP_GAP_ENABLED": "off"},
                    {**ENV, "SAP": "", "SAPP": "fake"},
                    {**ENV, "SAP_V2_PILOT_ENABLED": "on"},
                    {**ENV, "SAP_V6_PBP_PILOT_ENABLED": "on"},
                    {**ENV, "GITHUB_RUN_ATTEMPT": "2"}):
            self.assertEqual(run([], req, env=env)["attempts"], 0)
        self.assertEqual(calls, [])

    def test_stale_or_invalid_exact_sha_denied_before_reservation(self):
        req, calls = fake_request({})
        claimed = []
        def reserve(now, env):
            claimed.append(now)
            return now.date().isoformat()
        for env in ({**ENV, "SAP_GAP_APPROVED_SHA": "b" * 40},
                    {**ENV, "SAP_GAP_APPROVED_SHA": ""},
                    {**ENV, "GITHUB_SHA": "a", "SAP_GAP_APPROVED_SHA": "a"}):
            self.assertEqual(run([], req, env=env, reserve=reserve)["attempts"], 0)
        self.assertEqual(claimed, [])
        self.assertEqual(calls, [])

    def test_durable_reservation_failure_stops_before_transport(self):
        req, calls = fake_request({})
        def deny(now, env):
            raise p.base.Stop("private_reservation_failed")
        self.assertEqual(run([], req, reserve=deny)["attempts"], 0)
        self.assertEqual(calls, [])

    def test_missing_quota_headers_stops(self):
        req, calls = fake_request({}, bad_header=True)
        result = run([], req)
        self.assertEqual(result["reason"], "quota_headers_missing")
        self.assertEqual(len(calls), 2)

    def test_low_quota_never_reads_data(self):
        req, calls = fake_request({}, remaining=10)
        result = run([], req)
        self.assertEqual(result["reason"], "quota_or_free_unverified")
        self.assertEqual(calls, [p.STATUS])

    def test_resume_never_after_quota_mismatch(self):
        req, calls = fake_request({})
        def bad(key, route, permit):
            data, headers = req(key, route, permit)
            if route != p.STATUS:
                headers["x-ratelimit-remaining"] = "0"
            return data, headers
        self.assertEqual(run([], bad)["reason"], "quota_delta_mismatch")
        self.assertEqual(len(calls), 2)

    def test_schedule_paging_checks(self):
        self.assertTrue(p.page_continuation({"page": 1, "totalPages": 2}, 1))
        self.assertFalse(p.page_continuation({"page": 2, "totalPages": 2}, 2))
        for bad in ({"partial": True}, {"page": 2}, {"totalPages": 0},
                    {"totalPages": 2, "hasMore": False}, {"nextCursor": "abc"}):
            with self.assertRaises(p.base.Stop):
                p.page_continuation(bad, 1)

    def test_page_cap_no_detail_on_partial(self):
        req, calls = fake_request({})
        page = 0
        def always_more(key, route, permit):
            nonlocal page
            result, headers = req(key, route, permit)
            if route != p.STATUS:
                page += 1
                result = {"events": [], "page": page, "hasMore": True}
            return result, headers
        result = run([], always_more)
        self.assertEqual(result["schedule_attempts"], 8)
        self.assertEqual(len(calls), 9)
        self.assertEqual(result["stats_attempts"], 0)

    def test_fixed_three_cohort_sample_no_persistence(self):
        rows, events = [], []
        for j, tour in enumerate(("ITF-M", "ITF-W", "ATP")):
            for i in range(7):
                m, e = example(100*j+i+1, tour, control=i >= 4)
                rows.append(m)
                events.append(e)
        req, calls = fake_request({p.DAYS[0]: events})
        result = run(rows, req)
        self.assertEqual(result["outcome"], "COMPLETE_AGGREGATE_ONLY")
        self.assertEqual(result["stats_attempts"], 15)
        self.assertEqual(result["attempts"], 19)
        self.assertEqual(result["persisted_cdb_values"], 0)
        self.assertNotIn("Test Player", str(result))
        self.assertFalse(result["gate_for_followup_review"])  # controls deliberately incomplete
        for group in p.GROUPS:
            self.assertEqual(result["cohorts"][group]["gap"]["attempted"], 3)
            self.assertEqual(result["cohorts"][group]["control"]["attempted"], 2)

    def test_full_attempt_budget_and_serving_gate(self):
        rows, events = [], []
        for j, tour in enumerate(("ITF-M", "ITF-W", "ATP")):
            for i in range(5):
                m, e = example(100*j+i+1, tour, control=i >= 3)
                rows.append(m)
                events.append(e)
        req, calls = fake_request({p.DAYS[0]: events})
        def multi(key, route, permit):
            data, headers = req(key, route, permit)
            if "/schedule/" in route:
                day = route.split("/schedule/")[1].split("?")[0]
                page = int(route.rsplit("=", 1)[1])
                n = (3, 3, 2)[p.DAYS.index(day)]
                data = {"events": data["events"] if page == 1 else [], "page": page, "totalPages": n}
            elif "/statistics" in route:
                items = data["statistics"][0]["groups"][0]["statisticsItems"]
                for key in ("firstServePointsWon", "secondServePointsWon", "servicePointsWon", "returnPointsWon"):
                    n = 10 if key in ("servicePointsWon", "returnPointsWon") else 5
                    items.append({"key": key, "homeValue": n, "homeTotal": 2*n, "awayValue": n, "awayTotal": 2*n})
            return data, headers
        result = run(rows, multi)
        self.assertEqual(result["outcome"], "COMPLETE_AGGREGATE_ONLY")
        self.assertEqual(result["attempts"], 24)
        self.assertEqual(result["schedule_attempts"], 8)
        self.assertEqual(result["stats_attempts"], 15)
        self.assertTrue(result["gate_for_followup_review"], result)
        self.assertEqual(len(calls), 24)

    def _missing_sample(self, missing_ids, bad=False):
        rows, events = [], []
        for j, tour in enumerate(("ITF-M", "ITF-W", "ATP")):
            for i in range(5):
                m, e = example(100*j+i+1, tour, control=i >= 3)
                rows.append(m)
                events.append(e)
        req, calls = fake_request({p.DAYS[0]: events})
        def missing(key, route, permit):
            data, headers = req(key, route, permit)
            if route in {p.stats_path(i) for i in missing_ids}:
                if bad == "delta":
                    headers["x-ratelimit-remaining"] = "0"
                elif bad:
                    headers.pop("x-ratelimit-remaining")
                return p.MISSING_STATS, headers
            return data, headers
        return run(rows, missing), calls

    def test_missing_first_gap_continues_and_counts_rate(self):
        result, calls = self._missing_sample({3})
        self.assertEqual(result["outcome"], "COMPLETE_AGGREGATE_ONLY")
        self.assertEqual(result["stats_attempts"], 15)
        self.assertEqual(calls[4], p.stats_path(3))
        c = result["cohorts"]["ITF-M"]["gap"]
        self.assertEqual((c["attempted"], c["missing"], c["nonempty"]), (3, 1, 2))
        self.assertAlmostEqual(c["missing_rate"], 1/3)
        self.assertFalse(result["gate_for_followup_review"])

    def test_missing_control_continues(self):
        result, calls = self._missing_sample({5})
        self.assertEqual(len(calls), 19)
        c = result["cohorts"]["ITF-M"]["control"]
        self.assertEqual((c["attempted"], c["missing"], c["nonempty"]), (2, 1, 1))
        self.assertEqual(c["missing_rate"], 0.5)
        self.assertFalse(result["gate_for_followup_review"])

    def test_missing_stats_bad_headers_is_terminal(self):
        result, calls = self._missing_sample({3}, bad=True)
        self.assertEqual(result["reason"], "quota_headers_missing")
        self.assertEqual(result["stats_attempts"], 1)
        self.assertEqual(len(calls), 5)
        self.assertEqual(result["cohorts"]["ITF-M"]["gap"]["missing"], 0)

    def test_missing_stats_inconsistent_quota_is_terminal(self):
        result, calls = self._missing_sample({3}, bad="delta")
        self.assertEqual(result["reason"], "quota_delta_mismatch")
        self.assertEqual(len(calls), 5)
        self.assertEqual(result["cohorts"]["ITF-M"]["gap"]["missing"], 0)

    def test_successful_null_response_is_not_http404(self):
        m, e = example()
        req, calls = fake_request({p.DAYS[0]: [e]})
        def null_stats(key, route, permit):
            data, headers = req(key, route, permit)
            return (None if route == p.stats_path(1) else data), headers
        result = run([m], null_stats)
        self.assertEqual(result["reason"], "unexpected_response")
        self.assertEqual(result["cohorts"]["ITF-M"]["gap"]["missing"], 0)

    def test_http404_only_stats_route_and_headers_preserved(self):
        from email.message import Message
        from io import BytesIO
        hdr = Message()
        hdr["X-Ratelimit-Remaining"] = "94"
        stats = p.stats_path(3)
        schedule = p.schedule_path(p.DAYS[0], 1)
        for route in (stats, schedule, p.STATUS):
            with patch.object(p, "build_opener") as opener:
                opener.return_value.open.side_effect = p.HTTPError(
                    route, 404, "Not Found", hdr, BytesIO(b"not-json"))
                if route == stats:
                    self.assertEqual(p.fetch("fake", route, {route}),
                                     (p.MISSING_STATS, {"x-ratelimit-remaining": "94"}))
                else:
                    with self.assertRaisesRegex(p.base.Stop, "http_404"):
                        p.fetch("fake", route, {route})
        for code in (401, 403, 429):
            with patch.object(p, "build_opener") as opener:
                opener.return_value.open.side_effect = p.HTTPError(
                    stats, code, "denied", hdr, BytesIO(b""))
                with self.assertRaisesRegex(p.base.Stop, f"http_{code}"):
                    p.fetch("fake", stats, {stats})

    def test_reservation_existing_ref_is_terminal(self):
        class Completed:
            def __init__(self, value):
                import json
                self.stdout = json.dumps(value)
        calls = []
        def gh(args, **kwargs):
            calls.append(args)
            if len(calls) == 1:
                return Completed({"private": True, "default_branch": "main"})
            if len(calls) == 2:
                return Completed({"sha": "a" * 40})
            raise p.subprocess.CalledProcessError(1, args)
        with patch.object(p.subprocess, "run", gh):
            with self.assertRaises(p.base.Stop):
                p.reserve_day(NOW, {**ENV, "GH_TOKEN": "mock"})
        self.assertEqual(len(calls), 3)  # never retries/reuses existing claim

    def test_route_allowlist(self):
        for day, page in (("x", 1), (p.DAYS[0], 0), (p.DAYS[0], 100)):
            with self.assertRaises(p.base.Stop):
                p.schedule_path(day, page)
        with self.assertRaises(p.base.Stop):
            p.stats_path("1/odds")

if __name__ == "__main__":
    unittest.main()
