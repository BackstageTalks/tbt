"""Only issued, exact identities may suppress the independent morning watchdog."""
from datetime import datetime, timedelta
from types import SimpleNamespace
import json

import pytest
import morning_recovery as recovery

CATEGORIES = ("locks", "sg", "doubles")
A, B = "a" * 64, "b" * 64
NOW = datetime(2026, 12, 25, 6, 51, tzinfo=recovery.ZONE)


def snapshot(**extra):
    return {"ready": True, "generated_at": NOW.isoformat(),
            "betting_day": NOW.date().isoformat(), "stale": False,
            "file_sha256": A, "offer_authority_keys": {"top": [], "value": [], "aces": []},
            **extra}


@pytest.mark.parametrize("category", CATEGORIES)
@pytest.mark.parametrize("keys", [[A], [A, B]])
def test_additional_issued_market_is_published(category, keys):
    live = snapshot(additional_offer_authority_keys={category: keys})
    assert recovery.action(NOW, live, snapshot()) == "published"


@pytest.mark.parametrize("category", CATEGORIES)
@pytest.mark.parametrize("keys", [[], A, [1], ["z" * 64], ["A" * 64], [A, A], [B, A], [A, None]])
def test_noncanonical_authority_cannot_suppress_recovery(category, keys):
    live = snapshot(additional_offer_authority_keys={category: keys})
    assert recovery.action(NOW, live, {}) == "force-refresh"


@pytest.mark.parametrize("digest", [None, 42, "", "a" * 63, "A" * 64, "x" * 64])
def test_additional_authority_requires_valid_file_digest(digest):
    live = snapshot(file_sha256=digest, additional_offer_authority_keys={"locks": [A]})
    assert recovery.action(NOW, live, {}) == "force-refresh"


@pytest.mark.parametrize("override", [
    {"generated_at": (NOW - timedelta(days=1)).isoformat()},
    {"generated_at": (NOW + timedelta(seconds=1)).isoformat()},
    {"generated_at": "2026-12-25T06:50:00"},
    {"ready": False}, {"stale": True}, {"betting_day": "2026-12-24"},
])
def test_additional_authority_cannot_bypass_existing_current_gate(override):
    live = snapshot(additional_offer_authority_keys={"doubles": [A]}, **override)
    assert recovery.action(NOW, live, {}) == "force-refresh"


@pytest.mark.parametrize("authority", [None, [], {"unknown": [A]}])
def test_counts_or_unknown_authority_are_not_issuance(authority):
    live = snapshot(additional_offer_authority_keys=authority,
                    visible_counts={"prime_picks": 5, "sg_picks": 8, "doubles_picks": 2})
    assert recovery.action(NOW, live, {}) == "force-refresh"


@pytest.mark.parametrize("name", ["top", "value", "aces"])
def test_legacy_contract_keeps_existing_behavior(name):
    live = snapshot(file_sha256=None, offer_authority_keys={name: ["legacy"]})
    assert recovery.action(NOW, live, {}) == "published"


def test_early_and_cached_paths_are_unchanged():
    live = snapshot(additional_offer_authority_keys={"locks": [A]})
    assert recovery.action(NOW.replace(minute=49), live, {}) == "wait"
    assert recovery.action(NOW, {}, live) == "deploy-current"


@pytest.mark.parametrize("category", CATEGORIES)
def test_watchdog_and_deadline_do_not_dispatch_when_additional_market_is_issued(monkeypatch, category):
    live = snapshot(additional_offer_authority_keys={category: [A]})
    monkeypatch.setattr(recovery, "datetime", type("Clock", (datetime,), {"now": classmethod(lambda cls, z: NOW)}))
    monkeypatch.setattr(recovery, "live_readback", lambda: live)
    def forbidden(*args, **kwargs):
        raise AssertionError("Published generation must not read receipts, fetch cached feed or dispatch")
    for name in ("confirmed_run", "cached_readback", "dispatch", "alert"):
        monkeypatch.setattr(recovery, name, forbidden)
    recovery.watchdog()
    recovery.watchdog(deadline=True)


def card(event, market):
    return {"event_id": event, "scheduled_at": "2026-12-25T12:00:00+01:00",
            "model_version": "v", "winner_id": "p1",
            "player1": {"id": "p1"}, "player2": {"id": "p2"},
            "betting": {"market": market, "selection_id": "p1", "odds": 1.8}}


def issued_fixture():
    from tbt.services.issued_authority import filter_unissued_offers, row_authority_key
    sources = {"locks": "prime_picks", "sg": "sg_picks", "doubles": "doubles_picks"}
    feed = {"daily_offer_day": NOW.date().isoformat(), "generated_at": NOW.isoformat()}
    expected = {}
    for category, key in sources.items():
        market = "sets" if category == "sg" else "match_winner"
        a, b, withheld = (card(category + suffix, market) for suffix in ("1", "2", "3"))
        feed[key] = [b, a, b, withheld, {"bad": True}]
        expected[category] = sorted({row_authority_key(a, key), row_authority_key(b, key)})
    manifest = {"schema": 1, "confirmed_only": True, "betting_day": feed["daily_offer_day"],
                "keys": [key for keys in expected.values() for key in keys]}
    return filter_unissued_offers(feed, manifest), expected


def test_additional_contract_uses_only_exact_visible_issued_rows_and_keeps_legacy_shape():
    from tbt.services.issued_authority import additional_offer_contract_readback, offer_contract_readback
    issued, expected = issued_fixture()
    assert additional_offer_contract_readback(issued) == expected
    assert offer_contract_readback(issued) == {"top": [], "value": [], "aces": []}
    assert additional_offer_contract_readback({}) == {category: [] for category in CATEGORIES}


@pytest.mark.parametrize("credential,expected_status", [("", 403), ("wrong", 403), ("test-worker", 200)])
def test_additional_readback_remains_worker_only(monkeypatch, credential, expected_status):
    import function_app as api
    issued, expected = issued_fixture()
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "test-worker")
    monkeypatch.setattr(api, "serving_artifact_readback", lambda _: snapshot())
    monkeypatch.setattr(api, "_read_feed_with_confirmed_aces_ou", lambda: issued)
    monkeypatch.setattr(api, "_visible_issued_feed", lambda payload: payload)
    result = api.internal_serving_readback(SimpleNamespace(headers={"X-Blinq-Worker-Token": credential}))
    assert result.status_code == expected_status
    body = json.loads(result.get_body())
    if expected_status == 200:
        assert body["offer_authority_keys"] == {"top": [], "value": [], "aces": []}
        assert body["additional_offer_authority_keys"] == expected
    else:
        assert body == {"error": "forbidden"}


def test_additional_readback_keeps_generation_race_failure(monkeypatch):
    import function_app as api
    issued, _ = issued_fixture()
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "test-worker")
    monkeypatch.setattr(api, "serving_artifact_readback", lambda _: snapshot())
    monkeypatch.setattr(api, "_read_feed_with_confirmed_aces_ou", lambda: {**issued, "generated_at": "moved"})
    monkeypatch.setattr(api, "_visible_issued_feed", lambda payload: payload)
    result = api.internal_serving_readback(SimpleNamespace(headers={"X-Blinq-Worker-Token": "test-worker"}))
    assert result.status_code == 503
    assert json.loads(result.get_body()) == {"error": "serving_readback_unavailable"}
