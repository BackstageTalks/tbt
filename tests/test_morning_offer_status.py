from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from tbt.services import morning_offer_status as status
from tbt.services.admin_storage import AdminStorageUnavailable
from tbt.services.feed import empty_feed, visible_feed
from tbt.services.issued_authority import filter_unissued_offers, row_authority_key

DAY = "2026-11-30"
PREVIOUS = "2026-11-29"
BEFORE = datetime(2026, 11, 30, 4, 59, 59, tzinfo=timezone.utc)
AFTER = BEFORE + timedelta(seconds=1)


def source(day=PREVIOUS):
    return {
        **empty_feed(), "ready": True, "generated_at": f"{day}T07:00:00+00:00",
        "prime_picks": [{
            "event_id": "fixed", "scheduled_at": f"{day}T17:00:00+00:00",
            "player1": {"id": "1", "probability": .6}, "player2": {"id": "2", "probability": .4}, "winner_id": "1",
            "model_version": "fixture", "betting": {"selection_id": "1", "market": "match_winner", "odds": 1.9},
        }],
        "results": [{"preserve_unchanged": True}],
    }


def manifest(day, keys=()):
    return {"schema": 1, "confirmed_only": True, "betting_day": day, "keys": list(keys)}


class Entity(dict):
    metadata = {"etag": "test"}


class Table:
    def __init__(self):
        self.rows = {}
        self.reads = []
    def get_entity(self, *, partition_key, row_key):
        self.reads.append((partition_key, row_key))
        return self.rows[(partition_key, row_key)]
    def create_entity(self, record):
        key = record["PartitionKey"], record["RowKey"]
        assert key not in self.rows
        self.rows[key] = Entity(record)
    def update_entity(self, record, *, mode, etag, match_condition):
        assert mode == "merge" and etag == "test"
        self.rows[(record["PartitionKey"], record["RowKey"])] = Entity(record)


@pytest.fixture
def table(monkeypatch):
    storage = Table()
    monkeypatch.setattr(status, "_table", lambda table_name: storage)
    return storage


def report(*, running=True, child=10, now=BEFORE, prior=True):
    status.record_refresh(
        child_id=child, running=running, now=now,
        prior_offer_verified=lambda: prior,
    )


def preparing(feed, now, authority=None):
    sliced = filter_unissued_offers(visible_feed(feed, now=now), authority)
    return status.offer_is_preparing(feed, sliced, now=now)


def test_requires_exact_prior_daily_issuance_not_empty_or_upcoming_only():
    old = source()
    pick = old["prime_picks"][0]
    exact = row_authority_key(pick, "prime_picks")
    upcoming_only = row_authority_key(pick, "upcoming")
    assert status.prior_offer_was_served(old, BEFORE, lambda day: manifest(day, [exact]))
    assert not status.prior_offer_was_served(old, BEFORE, lambda _day: None)
    assert not status.prior_offer_was_served(old, BEFORE, lambda day: manifest(day, [upcoming_only]))
    assert not status.prior_offer_was_served(source(DAY), BEFORE, lambda day: manifest(day, [exact]))


def test_status_between_old_clear_and_new_confirmed_even_if_new_offer_empty(table):
    report()
    assert not preparing(source(), BEFORE)
    assert preparing(source(), AFTER)
    assert preparing(source(DAY), AFTER + timedelta(hours=2),
                     manifest(DAY)) is False
    active_candidate = source(DAY)
    active_candidate["generated_at"] = AFTER.isoformat()
    assert preparing(active_candidate, AFTER)
    assert not preparing(active_candidate, AFTER, manifest(DAY))
    key = row_authority_key(active_candidate["prime_picks"][0], "prime_picks")
    assert not preparing(active_candidate, AFTER, manifest(DAY, [key]))
    assert not preparing(empty_feed(), AFTER)
    assert not preparing(source(), AFTER + status.HEARTBEAT_TTL)


@pytest.mark.parametrize("stamp", ["bad", "2026-11-29T07:00:00", {"bad": True}])
def test_invalid_optional_morning_source_stamp_fails_closed(table, stamp):
    report()
    old = source()
    visible = filter_unissued_offers(visible_feed(old, now=AFTER), None)
    assert not status.offer_is_preparing({**old, "generated_at": stamp}, visible, now=AFTER)
    assert not table.reads[1:]  # no additional lease lookup after malformed evidence


def test_no_marker_no_claim_even_if_empty_and_old_source(table):
    assert not preparing(source(), AFTER)
    report(prior=False)
    assert not preparing(source(), AFTER)


def test_finish_error_and_old_run_cannot_poison_recovery(table):
    report()
    report(running=False)
    assert not preparing(source(), AFTER)
    report()  # delayed same-run heartbeat cannot reopen a closed run
    assert not preparing(source(), AFTER)
    report(child=11, prior=False)  # newer child inherits verified prior board
    assert preparing(source(), AFTER)
    report(child=10, running=False)
    assert preparing(source(), AFTER)
    report(child=11, running=False)
    assert not preparing(source(), AFTER)


def test_authority_error_or_missing_lease_storage_never_shows_status(monkeypatch, table):
    import function_app as api
    monkeypatch.setattr(api, "visible_feed",
                        lambda raw: visible_feed(raw, now=AFTER))
    monkeypatch.setattr(api, "filter_unissued_offers", filter_unissued_offers)
    monkeypatch.setattr(api, "response", lambda value, code=200: (value, code))
    raw = source()
    def unavailable(*_args, **_kwargs):
        raise AdminStorageUnavailable("fixture")
    monkeypatch.setattr(api, "load_authority", unavailable)
    monkeypatch.setattr(api, "offer_is_preparing", lambda *_a, **_k: pytest.fail("do not consult marker"))
    assert api._visible_issued_feed(raw)["results"] == raw["results"]
    assert "morning_offer_preparing" not in api._visible_issued_feed(raw)
    monkeypatch.setattr(api, "load_authority", lambda _day: None)
    monkeypatch.setattr(api, "offer_is_preparing", unavailable)
    assert "morning_offer_preparing" not in api._visible_issued_feed(raw)
    def malformed(*_a, **_k):
        raise ValueError("optional presentation lookup could not parse its source")
    monkeypatch.setattr(api, "offer_is_preparing", malformed)
    assert "morning_offer_preparing" not in api._visible_issued_feed(raw)
    assert api._visible_issued_feed(raw)["results"] == raw["results"]
    monkeypatch.setattr(api, "offer_is_preparing", lambda *_a, **_k: True)
    assert api._visible_issued_feed(raw)["morning_offer_preparing"] is True
    monkeypatch.setattr(api, "load_authority", lambda day: manifest(day))
    assert "morning_offer_preparing" not in api._visible_issued_feed(raw)


def test_worker_route_requires_existing_secret_and_strict_message(monkeypatch):
    import function_app as api
    monkeypatch.setattr(api, "response", lambda value, code=200: (value, code))
    calls = []
    monkeypatch.setattr(api, "record_refresh", lambda **data: calls.append(data))
    payload = {"child_id": 47000000000, "running": True}
    req = SimpleNamespace(headers={}, get_json=lambda: payload)
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "test")
    assert api.internal_morning_offer_status(req)[1] == 403
    assert calls == []
    req.headers["X-Blinq-Worker-Token"] = "test"
    for invalid in ({"child_id": True}, {"day": DAY}, {"running": "true"}):
        req.get_json = lambda: {**payload, **invalid}
        assert api.internal_morning_offer_status(req)[1] == 400
    req.get_json = lambda: payload
    assert api.internal_morning_offer_status(req) == ({"ok": True}, 200)
    assert calls[0]["child_id"] == payload["child_id"]


def test_workflow_requires_confirmed_active_child_and_always_closes():
    body = Path(".github/workflows/morning-refresh.yml").read_text(encoding="utf-8")
    assert '[[ "$status" == "in_progress"' in body
    assert '[[ "$status" == "completed" ]]; then\n                close_morning_status' in body
    assert "trap close_morning_status EXIT" in body
    assert "scripts/morning_recovery.py dispatch data.yml" in body
    heartbeat = body.split("report_morning_status ()", 1)[1].split("close_morning_status ()", 1)[0]
    assert "|| true" in heartbeat
    assert "--proto '=https'" in heartbeat and "--location" not in heartbeat
    assert "https://agreeable-sky-011a7fe10.7.azurestaticapps.net/api/v1/internal/morning-offer-status" in heartbeat
    assert "TBT_PRODUCTION_URL" not in heartbeat and "MORNING_STATUS_URL" not in body
