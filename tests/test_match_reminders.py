from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import pytest

from tbt.services import match_reminders as reminders, push_notifications as push
from tbt.services.admin_storage import _StorageWriteConflict

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
SUB = {"endpoint": "https://fcm.googleapis.com/fcm/send/fixture",
       "keys": {"p256dh": "p" * 64, "auth": "a" * 22}}


class Table:
    def __init__(self):
        self.rows = {}

    def get_entity(self, *, partition_key, row_key):
        return dict(self.rows[partition_key, row_key])

    def upsert_entity(self, row, mode=None):
        self.rows[row["PartitionKey"], row["RowKey"]] = dict(row)

    def create_entity(self, row):
        if (row["PartitionKey"], row["RowKey"]) in self.rows:
            raise _StorageWriteConflict()
        self.upsert_entity(row)

    def delete_entity(self, *, partition_key, row_key):
        del self.rows[partition_key, row_key]

    def query_entities(self, query_filter):
        part = query_filter.split("'")[1]
        return [dict(row) for (pk, _), row in self.rows.items() if pk == part
                and ("enabled eq true" not in query_filter or row.get("enabled") is True)]


def fixture(event, minutes, **extra):
    return {"event_id": event, "scheduled_at": (NOW + timedelta(minutes=minutes)).isoformat(),
            "player1": {"name": "Hráč A"}, "player2": {"name": "Hráč B"}, **extra}


def status(**kwargs):
    return {"updated_at": NOW.isoformat(), "statuses": {}, "schedule_updates": {}, **kwargs}


def subscribe(uid="fixture-user", lead=15, sub=SUB, lang="sk"):
    return push.save_subscription(user_id=uid, subscription=sub, plan="pro", status="active",
                                  channel="match_reminders", lead_minutes=lead, locale=lang)


@pytest.fixture
def stores(monkeypatch):
    prefs, receipts = Table(), Table()
    monkeypatch.setattr(push, "_table", lambda name: prefs)
    monkeypatch.setattr(reminders, "_table", lambda name: prefs if name == push.PUSH_TABLE else receipts)
    return prefs, receipts


@pytest.mark.parametrize("lead", [15, 30, 60])
def test_prestart_window(lead):
    starts = NOW + timedelta(minutes=lead)
    assert not reminders.due(starts, lead, NOW - timedelta(seconds=1))
    assert reminders.due(starts, lead, NOW)
    assert reminders.due(starts, lead, NOW + timedelta(seconds=299))
    assert not reminders.due(starts, lead, NOW + timedelta(seconds=300))
    assert not reminders.due(starts, lead, starts)
    assert not reminders.due(starts, False, NOW)


def test_zero_is_final_prestart_minute_never_already_started():
    assert not reminders.due(NOW + timedelta(seconds=61), 0, NOW)
    assert reminders.due(NOW + timedelta(seconds=60), 0, NOW)
    assert reminders.due(NOW + timedelta(seconds=1), 0, NOW)
    assert not reminders.due(NOW, 0, NOW)
    assert not reminders.due(NOW - timedelta(seconds=1), 0, NOW)


def test_account_preferences_default_off_disable_preserves_lead_and_other_channel(stores):
    assert push.subscription_preferences(user_id="fixture-user", endpoint="") == {
        "insights": False, "match_reminders": False, "reminder_this_device": False, "lead_minutes": 15,
    }
    for bad in [None, "15", 10, True, [], {}]:
        with pytest.raises(ValueError, match="lead"):
            subscribe(lead=bad)
    push.save_subscription(user_id="fixture-user", subscription=SUB, plan="pro", status="active")
    subscribe(lead=0)
    p = push.subscription_preferences(user_id="fixture-user", endpoint=SUB["endpoint"])
    assert p == {"insights": True, "match_reminders": True, "reminder_this_device": True, "lead_minutes": 0}
    assert not push.subscription_preferences(user_id="different-user", endpoint=SUB["endpoint"])["match_reminders"]
    p = push.subscription_preferences(user_id="fixture-user", endpoint="")
    assert p["match_reminders"] and not p["reminder_this_device"]
    push.delete_subscription(user_id="fixture-user", channel="match_reminders")
    p = push.subscription_preferences(user_id="fixture-user", endpoint=SUB["endpoint"])
    assert p == {"insights": True, "match_reminders": False, "reminder_this_device": False, "lead_minutes": 0}
    assert "endpoint" not in stores[0].rows["reminder", push.reminder_account_key("fixture-user")]


def test_authorized_issued_scope_cancellations_and_verified_reschedule():
    moved = fixture("moved", 4)
    feed = {
        "top_daily_picks": [moved, fixture("live", 15), fixture("finished", 15), fixture("cancel", 15, status="cancelled")],
        "prime_picks": [fixture("moved", 4), fixture("acca", 15)],
        "ace_picks": [fixture("esa", 15, market="aces"), fixture("most", 15, market="most_aces")],
        "upcoming": [fixture("not-issued", 15)],
    }
    snap = status()
    snap["statuses"] = {"live": {"status": "live"}, "finished": {"status": "win"}}
    snap["schedule_updates"]["moved"] = {"source": "tennis_api_pro", "checked_at": NOW.isoformat(),
                                            "status": "scheduled", "scheduled_at": fixture("moved", 15)["scheduled_at"]}
    allowed = {e: (start, groups) for e, start, _, groups in reminders.authorized_fixtures(feed, snap, NOW)}
    assert allowed == {"moved": (NOW + timedelta(minutes=15), ("TOP", "LOCKS")),
                       "acca": (NOW + timedelta(minutes=15), ("LOCKS",)), "esa": (NOW + timedelta(minutes=15), ("ACES",))}


def run(stores, *, sender, snapshot=None, authorize=None, now=NOW):
    prefs, receipts = stores
    source = {"stale": False, "top_daily_picks": [fixture("event/1", 15), fixture("forbidden", 15)]}
    return reminders.dispatch(
        now=now, snapshot=snapshot or status(), load_source=lambda: source,
        authorize=authorize or (lambda uid, _source: {"top_daily_picks": [fixture("event/1", 15)]}),
        prefs=prefs, receipts=receipts, send=sender, clock=lambda: now,
    )


def test_durable_once_per_user_event_lead_and_no_other_categories(stores):
    subscribe(lang="de")
    seen = []
    sender = lambda token, payload, ttl: seen.append((payload, ttl))
    assert run(stores, sender=sender)["delivered_to_push_service"] == 1
    assert run(stores, sender=sender)["duplicates"] == 1
    subscribe(sub={**SUB, "endpoint": SUB["endpoint"] + "moved"})
    assert run(stores, sender=sender)["duplicates"] == 1
    assert len(seen) == 1
    payload, ttl = seen[0]
    assert payload["url"] == "/?blinq_match=event%2F1#predictions"
    assert payload["title"] == "Hráč A – Hráč B · TOP" and payload["body"] == "Spielbeginn in etwa 15 Min."
    assert ttl == 45 and payload["expires_at"] == fixture("event/1", 15)["scheduled_at"]
    assert "fixture-user" not in str(payload) and "forbidden" not in str(payload)


def test_expired_endpoint_deactivated_and_other_push_not_touched(stores):
    subscribe()
    push.save_subscription(user_id="fixture-user", subscription=SUB, plan="pro", status="active")

    class TransportError(Exception):
        response = SimpleNamespace(status_code=410)

    def fail(*_):
        raise TransportError()

    assert run(stores, sender=fail)["retired"] == 1
    assert run(stores, sender=fail)["due"] == 0
    p = push.subscription_preferences(user_id="fixture-user", endpoint=SUB["endpoint"])
    assert p["insights"] and not p["match_reminders"]


def test_transport_ambiguity_fails_closed_and_retries_do_not_send(stores):
    subscribe()
    def fail(*_):
        raise TimeoutError()
    assert run(stores, sender=fail)["failed"] == 1
    assert run(stores, sender=lambda *_: pytest.fail("retry delivered"))["duplicates"] == 1


def test_stale_worker_and_unauthorized_identity_never_send(stores):
    subscribe()
    never = lambda *_: pytest.fail("must not deliver")
    snap = {**status(), "updated_at": (NOW - timedelta(minutes=50)).isoformat()}
    assert run(stores, snapshot=snap, sender=never)["status"] == "match_status_unavailable"
    assert run(stores, authorize=lambda *_: None, sender=never)["due"] == 0


def test_health_requires_three_distinct_timely_ticks_and_fails_closed(stores, monkeypatch):
    monkeypatch.setattr(reminders, "enabled", lambda: True)
    receipts = stores[1]
    reminders.record_tick(receipts, NOW, True)
    reminders.record_tick(receipts, NOW + timedelta(seconds=5), True)
    assert reminders.readiness(now=NOW + timedelta(seconds=5))["ready"] is False
    reminders.record_tick(receipts, NOW + timedelta(seconds=30), True)
    assert reminders.readiness(now=NOW + timedelta(seconds=45))["ready"] is False
    reminders.record_tick(receipts, NOW + timedelta(seconds=60), True)
    assert reminders.readiness(now=NOW + timedelta(seconds=60))["ready"] is True
    assert reminders.readiness(now=NOW + timedelta(seconds=140))["ready"] is False
    reminders.record_tick(receipts, NOW + timedelta(seconds=90), False)
    assert reminders.readiness(now=NOW + timedelta(seconds=90))["ready"] is False


def test_device_test_push_requires_ownership_and_rate_limits(stores):
    subscribe(lang="hu")
    seen = []
    sender = lambda sub, payload, ttl: seen.append(payload)
    args = {"now": NOW, "send": sender}
    assert reminders.send_test(user_id="other", endpoint=SUB["endpoint"], **args) == "not_enabled"
    assert reminders.send_test(user_id="fixture-user", endpoint=SUB["endpoint"], **args) == "accepted_by_push_service"
    assert reminders.send_test(user_id="fixture-user", endpoint=SUB["endpoint"], **args) == "try_next_minute"
    assert [payload["title"] for payload in seen] == ["BlinQ-tesztértesítés"]


def test_worker_hook_is_secret_protected_and_rechecks_member_access(monkeypatch, stores):
    import json
    import function_app as api
    from tbt.services import auth

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    def decode(response):
        return json.loads(response.get_body())

    source = {"stale": False, "daily_offer_day": "2026-12-01",
              "top_daily_picks": [fixture("good", 15), fixture("unissued", 15)]}
    issued = {**source, "top_daily_picks": [fixture("good", 15)]}
    monkeypatch.setattr(api, "datetime", Frozen)
    monkeypatch.setattr(reminders, "enabled", lambda: True)
    monkeypatch.setattr(api, "load_match_status_snapshot", status)
    monkeypatch.setattr(api, "load_effective_ui_config", lambda: ({}, False, True))
    monkeypatch.setattr(api, "read_serving_source_cached", lambda _: source)
    monkeypatch.setattr(api, "visible_feed", lambda feed, **kwargs: feed)
    monkeypatch.setattr(api, "load_authority", lambda _: {"verified": True})
    monkeypatch.setattr(api, "filter_unissued_offers", lambda *_: issued)
    monkeypatch.setattr(api, "_reminder_table", lambda name: stores[0] if name == push.PUSH_TABLE else stores[1])
    monkeypatch.setattr(auth, "firebase_get_user", lambda cfg, uid: {
        "id": uid, "email_verified": uid != "unverified", "firebase_disabled": uid == "disabled",
    })
    monkeypatch.setattr(api, "_profile_for", lambda *_args, **_kw: {})
    monkeypatch.setattr(api, "public_account", lambda *_args, **_kw: {"plan": "rookie", "status": "active"})
    monkeypatch.setattr(api, "build_daily_access_state", lambda *_args, **_kw: ({"sections": {}, "day": "2026-12-01"}, False))
    monkeypatch.setattr(api, "filter_feed_for_access", lambda authorized, *_args: (authorized, {}))

    def dispatch(**kwargs):
        assert kwargs["load_source"]() == issued
        assert kwargs["authorize"]("unverified", issued) is None
        assert kwargs["authorize"]("disabled", issued) is None
        assert kwargs["authorize"]("verified", issued) == issued
        return {"status": "ok", "provider_requests": 0}

    monkeypatch.setattr(reminders, "dispatch", dispatch)
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "local-test-token")
    assert api.internal_match_reminders_worker(SimpleNamespace(headers={})).status_code == 403
    request = SimpleNamespace(headers={"X-Blinq-Worker-Token": "local-test-token"})
    assert decode(api.internal_match_reminders_worker(request))["status"] == "warming_scheduler"
    monkeypatch.setattr(reminders, "readiness", lambda **kwargs: {"ready": True})
    assert decode(api.internal_match_reminders_worker(request)) == {"status": "ok", "provider_requests": 0}


def test_over_capacity_is_reported_and_capped(monkeypatch, stores):
    subscribe()
    monkeypatch.setattr(reminders, "MAX_ATTEMPTS", 1)
    view = {"top_daily_picks": [fixture("event/1", 15), fixture("event/2", 15)]}
    result = run(stores, sender=lambda *_: True, authorize=lambda *_: view)
    assert result["status"] == "capacity_limited" and result["capacity_limited"] == 1
    assert result["due"] == 2 and result["delivered_to_push_service"] == 1


def test_existing_receipts_do_not_starve_eighty_first_user(stores):
    for i in range(81):
        subscribe(uid=f"synthetic-{i}", sub={**SUB, "endpoint": SUB["endpoint"] + str(i)})
    sent = []
    sender = lambda token, *_: sent.append(token["endpoint"])
    first = run(stores, sender=sender, now=NOW)
    assert (first["delivered_to_push_service"], first["capacity_limited"]) == (80, 1)
    second = run(stores, sender=sender, now=NOW + timedelta(seconds=30))
    assert (second["duplicates"], second["delivered_to_push_service"], second["capacity_limited"]) == (80, 1, 0)
    third = run(stores, sender=sender, now=NOW + timedelta(minutes=4))
    assert (third["duplicates"], third["delivered_to_push_service"]) == (81, 0)
    assert len(set(sent)) == len(sent) == 81


def test_parallel_ticks_claim_once_without_skip_race(stores, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Lock

    subscribe()
    barrier, lock = Barrier(2, timeout=5), Lock()
    original = stores[1].create_entity

    def aligned_create(row):
        barrier.wait()
        with lock:
            return original(row)

    monkeypatch.setattr(stores[1], "create_entity", aligned_create)
    seen = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: run(stores, sender=lambda *_: seen.append(1)), range(2)))
    assert len(seen) == 1
    assert sum(r["duplicates"] for r in outcomes) == 1
    assert sum(r["delivered_to_push_service"] for r in outcomes) == 1


def test_no_worker_send_if_window_closes_after_claim(stores):
    subscribe()
    now = NOW + timedelta(minutes=4, seconds=59)
    clocks = iter([now, now + timedelta(seconds=1)])
    source = {"stale": False, "top_daily_picks": [fixture("late", 15)]}
    result = reminders.dispatch(
        now=now, snapshot=status(), load_source=lambda: source, authorize=lambda *_: source,
        prefs=stores[0], receipts=stores[1], send=lambda *_: pytest.fail("late push"),
        clock=lambda: next(clocks),
    )
    assert result["blocked"] == 1
    assert result["delivered_to_push_service"] == 0


def test_candidate_checks_are_bounded_even_when_all_prior_receipts_conflict(stores, monkeypatch):
    for i in range(10):
        subscribe(uid=f"synthetic-{i}", sub={**SUB, "endpoint": SUB["endpoint"] + str(i)})
    run(stores, sender=lambda *_: None)
    monkeypatch.setattr(reminders, "MAX_CANDIDATE_CHECKS", 4)
    result = run(stores, sender=lambda *_: pytest.fail("unexpected push"))
    assert (result["duplicates"], result["capacity_limited"]) == (4, 6)
