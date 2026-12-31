"""Offline tests for the exact entry point used by the manual workflow."""
import contextlib
from datetime import datetime, timezone
import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from scripts import sap_v2_coverage_probe as probe

NOW = datetime(2026, 12, 30, 12, tzinfo=timezone.utc)
RESET = "2026-12-31T00:00:00Z"
ENV = {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": "refs/heads/main",
       "SAP_PILOT_APPROVAL": probe.APPROVAL, "SAP_FREE_NO_TOPUP_CONFIRMED": "true",
       "SAP": "synthetic-key-do-not-publish"}

def status(plan="Free", remaining=50):
    return {"success": True, "account": {"plan": plan, "email": "private@example.test"},
            "usage": {"daily_limit": 100, "remaining": remaining, "requests_today": 100-remaining,
                      "reset_at": RESET}}

def headers(left):
    return {"x-ratelimit-limit": "100", "x-ratelimit-remaining": str(left), "x-ratelimit-reset": RESET}

def sample(sport, day, uid):
    ts = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
    if sport == "table-tennis":
        home = {"current": 3, "period1": 11, "period2": 11, "period3": 11}
        away = {"current": 0, "period1": 7, "period2": 9, "period3": 8}
    elif sport == "handball":
        home = {"current": 28, "period1": 14, "period2": 14}
        away = {"current": 25, "period1": 12, "period2": 13}
    else:
        home = {"current": 2, "period1": 6, "period2": 7}
        away = {"current": 0, "period1": 4, "period2": 5}
    return {"id": uid, "homeTeam": {"id": 111, "name": "Private Name A"},
            "awayTeam": {"id": 222, "name": "Private Name B"},
            "tournament": {"name": "TT Elite Series" if sport == "table-tennis" else "Other",
                           "uniqueTournament": {"id": 333}},
            "homeScore": home, "awayScore": away, "startTimestamp": ts,
            "status": {"type": "finished"}, "odds": ["SECRET_PRICE"]}

class Client:
    def __init__(self, account=None, fail_at=None, failure=None, malformed=None):
        self.calls = []
        self.account = account or status()
        self.fail_at = fail_at
        self.failure = failure
        self.malformed = malformed

    def __call__(self, key, path):
        assert key == ENV["SAP"]
        self.calls.append(path)
        if path == probe.STATUS_PATH:
            return self.account, {}
        n = len(self.calls)-1
        sport, day = probe.REQUESTS[n-1]
        assert path == f"/{sport}/api/schedule/{day}?timezoneName=UTC"
        if n == self.fail_at:
            if isinstance(self.failure, Exception):
                raise self.failure
            return {"events": []}, self.failure
        return (self.malformed if self.malformed is not None else
                {"events": [sample(sport, day, 100000+n)]}), headers(self.account["usage"]["remaining"]-n)

class TestProbe(unittest.TestCase):
    def invoke(self, client, env=None):
        # Exercise main() and its real report serialization; only HTTP transport and time mocked.
        output = io.StringIO()
        run = probe.run
        with patch.object(probe, "run", lambda: run(env or ENV, client, NOW)), contextlib.redirect_stdout(output):
            rc = probe.main()
        raw = output.getvalue()
        for value in ("Private Name", "private@example.test", "SECRET_PRICE", ENV["SAP"], "100001"):
            self.assertNotIn(value, raw)
        return rc, json.loads(raw)

    def test_exact_9_data_and_only_10_total(self):
        client = Client()
        rc, report = self.invoke(client)
        self.assertEqual((rc, report["http_attempts"], report["data_completed"]), (0, 10, 9))
        self.assertEqual(len(client.calls), 10)
        self.assertEqual([x["observed_delta"] for x in report["receipts"]], [1]*9)
        self.assertTrue(all(next(iter(r["leagues"].values()))["periods_score_consistent"] == 1
                            for r in report["results"]))

    def test_no_explicit_approval_means_no_call(self):
        for key in ("SAP_FREE_NO_TOPUP_CONFIRMED", "SAP_PILOT_APPROVAL", "SAP", "GITHUB_REF", "GITHUB_EVENT_NAME"):
            with self.subTest(key=key):
                client = Client()
                rc, _ = self.invoke(client, {**ENV, key: ""})
                self.assertEqual((rc, len(client.calls)), (1, 0))

    def test_paid_plan_no_data(self):
        client = Client(status("Pro"))
        rc, report = self.invoke(client)
        self.assertEqual((rc, len(client.calls), report["reason"]), (1, 1, "not_free_plan"))

    def test_insufficient_quota_no_data(self):
        client = Client(status(remaining=8))
        rc, report = self.invoke(client)
        self.assertEqual((rc, len(client.calls), report["reason"]), (1, 1, "quota_insufficient"))

    def test_reset_boundary_no_data(self):
        bad = status()
        bad["usage"]["reset_at"] = "2026-12-30T12:01:00Z"
        rc, report = self.invoke(Client(bad))
        self.assertEqual((rc, report["reason"]), (1, "status_reset_unsafe"))

    def test_http_failure_no_retry(self):
        for code in (401, 403, 429):
            with self.subTest(code=code):
                client = Client(fail_at=2, failure=probe.Stop("http_"+str(code)))
                rc, report = self.invoke(client)
                self.assertEqual((rc, len(client.calls), report["data_completed"]), (1, 3, 1))

    def test_quota_headers_missing_no_retry(self):
        client = Client(fail_at=1, failure={})
        rc, report = self.invoke(client)
        self.assertEqual((rc, len(client.calls), report["reason"]), (1, 2, "quota_headers_missing"))

    def test_quota_header_delta_and_reset_no_retry(self):
        for hdr in (headers(50), headers(47), {**headers(49), "x-ratelimit-reset":"2027-01-01T00:00:00Z"}):
            with self.subTest(hdr=hdr):
                client = Client(fail_at=1, failure=hdr)
                rc, report = self.invoke(client)
                self.assertEqual((rc, len(client.calls), report["reason"]), (1, 2, "quota_delta_mismatch"))

    def test_status_call_may_be_counted_late_but_only_once(self):
        reset = probe.utc_time(headers(48)["x-ratelimit-reset"])
        self.assertEqual(probe.header_quota(headers(48), 50, reset, first=True), 48)
        with self.assertRaises(probe.Stop):
            probe.header_quota(headers(48), 50, reset)

    def test_unknown_shape_stops_after_receipt(self):
        rc, report = self.invoke(Client(malformed={"wrong": []}))
        self.assertEqual((rc, report["data_completed"], len(report["receipts"])), (1, 0, 1))

    def test_pagination_not_claimed_complete(self):
        rc, report = self.invoke(Client(malformed={"events": [], "page": 1, "totalPages": 4}))
        self.assertEqual((rc, report["data_attempts"]), (0, 9))
        self.assertEqual({r["page_state"] for r in report["results"]}, {"continuation_required"})

    def test_duplicate_and_outside_day(self):
        event = sample("table-tennis", probe.DATES[0], 123)
        other = sample("table-tennis", probe.DATES[1], 124)
        result = probe.summarize({"events": [event, event, other]}, "table-tennis", probe.DATES[0], set())
        self.assertEqual(result["shape"]["duplicate_event_id"], 1)
        self.assertEqual(result["shape"]["outside_utc_day"], 1)
        self.assertEqual(result["leagues"]["TT Elite Series"]["events"], 1)

    def test_invalid_periods_and_false_native_ids(self):
        event = sample("table-tennis", probe.DATES[0], 123)
        event["homeScore"]["period2"] = 9
        event["homeTeam"]["id"] = True
        result = probe.summarize({"events": [event]}, "table-tennis", probe.DATES[0], set())
        result = result["leagues"]["TT Elite Series"]
        self.assertEqual(result["periods_structurally_complete"], 1)
        self.assertEqual(result["periods_score_consistent"], 0)
        self.assertEqual(result.get("all_native_ids", 0), 0)

    def test_transport_identifies_application_and_stops_on_403(self):
        for route in (probe.STATUS_PATH, "/tennis/api/schedule/2026-07-01?timezoneName=UTC"):
            with self.subTest(route=route), patch.object(probe, "build_opener") as factory:
                opener = factory.return_value
                opener.open.side_effect = HTTPError("https://example.invalid", 403, "Forbid", {}, None)
                with self.assertRaisesRegex(probe.Stop, "^http_403$"):
                    probe.fetch(ENV["SAP"], route)
                opener.open.assert_called_once()
                req = opener.open.call_args.args[0]
                self.assertEqual(req.full_url, probe.BASE + route)
                self.assertEqual({k.lower(): v for k, v in req.header_items()}, {
                    "user-agent": "BlinQ-Research-Pilot/1.0",
                    "x-api-key": ENV["SAP"], "accept": "application/json"})

    def test_transport_refuses_unknown_route_and_redirect(self):
        with patch.object(probe, "build_opener") as opener:
            with self.assertRaises(probe.Stop):
                probe.fetch(ENV["SAP"], "/unapproved")
            opener.assert_not_called()
        self.assertIsNone(probe.NoRedirect().redirect_request(None, None, None, None, None, None))

if __name__ == "__main__":
    unittest.main()
