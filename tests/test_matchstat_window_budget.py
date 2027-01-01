"""Offline Matchstat shared window reservation and default-off wiring."""
import copy
import hashlib
import unittest
import sys
sys.path[:0] = ["api", "scripts"]

from matchstat_window_budget import WindowBudget, Hold, HOST
from matchstat_bulk_collect import Client, KeyPool, Stop

NOW = 1_800_000_000


def seed(alias="primary", key="synthetic-key"):
    return dict(schema=1, host=HOST, alias=alias,
                key_sha256=hashlib.sha256(key.encode()).hexdigest(),
                free_hard_stop_verified=True, distinct_subscription_verified=True,
                monthly_scope="verified_subscription", entitlement_ref="synthetic-proof", observed_at=NOW,
                daily_limit=50, daily_remaining=2,
                daily_reset=NOW + 100, monthly_limit=1000, monthly_remaining=3,
                monthly_reset=NOW + 10000, pending=None)


class Store:
    def __init__(self, value):
        self.value = copy.deepcopy(value)
        self.sha = 1 if value is not None else None
        self.fail = False

    def state(self, name):
        store = self

        class State:
            def __init__(self):
                self.sha, self.data = store.sha, copy.deepcopy(store.value or {})

            def save(self):
                assert name == "matchstat-tennis-quota-primary"
                if store.fail or self.sha != store.sha:
                    from tennis_state import StateError
                    raise StateError("conflict")
                store.sha += 1
                self.sha = store.sha
                store.value = copy.deepcopy(self.data)

            def _read(self):
                return store.sha, copy.deepcopy(store.value)
        return State()


class Response:
    status_code = 200
    content = b"{}"

    def __init__(self, left=1, monthly_left=2, reset=100):
        self.headers = {"x-ratelimit-requests-limit": "50",
                        "x-ratelimit-requests-remaining": str(left),
                        "x-ratelimit-requests-reset": str(reset),
                        "x-rate-limit-rapid-free-plans-hard-limit-limit": "1000",
                        "x-rate-limit-rapid-free-plans-hard-limit-remaining": str(monthly_left),
                        "x-rate-limit-rapid-free-plans-hard-limit-reset": "10000"}

    def json(self):
        return {}


def budget(store, key="synthetic-key", now=NOW):
    return WindowBudget("primary", key, state=store.state, clock=lambda: now)


def test_one_shared_quota_across_independent_jobs():
    store = Store(seed())
    ranking = budget(store)
    assert ranking.available() == 2
    ranking()
    assert store.value["daily_remaining"] == 0
    assert budget(store).available()==0
    ranking.confirm(Response())
    ranking.close()
    detail = budget(store)
    assert detail.available() == 1
    detail()
    detail.confirm(Response(left=0, monthly_left=1))
    detail.close()
    assert budget(store).available() == 0
    with unittest.TestCase().assertRaisesRegex(Hold, "quota_clean_exhausted"):
        budget(store)()


def test_no_seed_or_wrong_account_or_unproven_monthly_scope():
    for value, key in ((None, "synthetic-key"), (seed(), "wrong"),
                       ({**seed(), "monthly_scope": "unknown"}, "synthetic-key"),
                       ({**seed(), "free_hard_stop_verified": False}, "synthetic-key")):
        store = Store(value)
        with unittest.TestCase().assertRaisesRegex(Hold, "quota_bootstrap_proof_missing"):
            budget(store, key).available()


def test_cas_conflict_and_receipt_uncertainty_hold():
    store = Store(seed())
    store.fail = True
    b = budget(store)
    with unittest.TestCase().assertRaisesRegex(Hold, "quota_cas_unavailable"):
        b()
    assert b.pending is None
    store.fail = False
    b()
    with unittest.TestCase().assertRaisesRegex(Hold, "quota_daily_receipt_drift"):
        b.confirm(Response(left=2))
    b.close()
    assert budget(store).available()==0
    assert budget(store,now=NOW+86400).available()==50


def test_new_month_without_manual_refresh():
    store=Store(seed())
    b=budget(store,now=NOW+40*86400)
    assert b.available()==50
    b()
    b.confirm(Response(left=49,monthly_left=999))
    b.close()
    assert store.value["daily_remaining"]==49
    assert store.value["monthly_remaining"]==999


def test_timeout_today_works_tomorrow():
    store=Store(seed())
    b=budget(store)
    b()
    b.close()
    assert budget(store).available()==0
    assert budget(store,now=NOW+86400).available()==50


def test_two_writes_per_key_per_batch():
    store=Store(seed())
    b=budget(store)
    b()
    b.confirm(Response())
    b()
    b.confirm(Response(left=0,monthly_left=1))
    b.close()
    assert store.sha==3


def test_monthly_conflicting_header_leaves_debit_pending():
    store = Store(seed())
    b = budget(store)
    b()
    r = Response()
    r.headers["x-ratelimit-rapid-free-plans-hard-limit-remaining"] = "9"
    with unittest.TestCase().assertRaisesRegex(Hold, "quota_monthly_header_missing_or_conflict"):
        b.confirm(r)
    b.close()
    assert budget(store).available()==0


def test_strict_pool_does_not_repeat_failed_request_but_rotates_clean_cap():
    class Fake:
        def __init__(self, reason):
            self.reason = reason
            self.calls = 0

        def get(self, *args):
            self.calls += 1
            if self.reason:
                raise Stop(self.reason)
            return "next"

    for label in ("http_401", "http_403", "http_429", "transport_timeout",
                  "quota_uncertain_pending", "guard: header absent"):
        a, b = Fake(label), Fake(None)
        p = KeyPool([("a", a), ("b", b)], strict=True)
        with unittest.TestCase().assertRaises(Stop):
            p.get("x", "/synthetic")
        assert a.calls == 1 and b.calls == 0
        with unittest.TestCase().assertRaises(Stop):p.get("x","/synthetic")
        assert p.get("x","/other")=="next"
    a, b = Fake("run_cap_reached"), Fake(None)
    assert KeyPool([("a", a), ("b", b)], strict=True).get("x", "/x") == "next"


def test_strict_client_attempts_once_and_pending_on_auth_failure():
    class Http:
        def __init__(self, b):
            self.b, self.calls = b, 0

        def get(self, *args, **kwargs):
            self.b()
            self.calls += 1
            r = Response()
            r.status_code = 403
            return r

    store = Store(seed())
    b = budget(store)
    h = Http(b)
    c = Client("synthetic-key", 50, 0, http=h, sleep=lambda _: None, window_budget=b)
    with unittest.TestCase().assertRaisesRegex(Stop, "http_403"):
        c.get("past-matches", "/synthetic")
    b.close()
    assert h.calls==1 and budget(store).available()==0


def test_missing_proof_blocks_client_before_any_transport():
    class Http:
        def __init__(self):
            self.calls = 0

        def get(self, *args, **kwargs):
            self.calls += 1
            raise AssertionError("no transport without quota proof")

    h = Http()
    c = Client("synthetic-key", 50, 0, http=h, sleep=lambda _: None,
               window_budget=budget(Store(None)))
    with unittest.TestCase().assertRaisesRegex(Stop, "quota_bootstrap_proof_missing"):
        c.get("past-matches", "/synthetic")
    assert h.calls == 0 and c.attempts == 0


def test_workflow_opt_in_identical_and_daily_schedule_unchanged():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    flag = "BLINQ_MATCHSTAT_DURABLE_BUDGET"
    for file in ("matchstat-bulk-collect.yml", "rank-weekly.yml"):
        source = (root / ".github" / "workflows" / file).read_text()
        assert flag + ": ${{ vars." + flag + " || 'off' }}" in source
        assert "group: blinq-matchstat-bulk" in source
    source = (root / "scripts" / "matchstat_bulk_collect.py").read_text()
    assert "client = build_pool(found, a.max_requests, a.keep)" in source
    assert "report = run_seasons(" in source
    rank = (root / "scripts" / "rank_weekly.py").read_text()
    assert "client = build_pool(accounts(os.environ), args.max_requests, 0)" in rank
