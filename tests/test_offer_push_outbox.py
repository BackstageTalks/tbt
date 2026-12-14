"""Offline-only checks for durable, once-per-day offer notifications."""
from datetime import datetime, timedelta, timezone

import pytest

from tbt.services import offer_push as push

NOW = datetime(2026, 12, 4, 5, 6, tzinfo=timezone.utc)  # 06:06 Bratislava
DAY = "2026-12-04"
A = "1" * 64
B = "2" * 64


class Conflict(Exception):
    status_code = 409


class FakeTable:
    def __init__(self):
        self.rows = {}

    def create_entity(self, row):
        key = row["PartitionKey"], row["RowKey"]
        if key in self.rows:
            raise Conflict()
        self.rows[key] = dict(row)

    def get_entity(self, *, partition_key, row_key):
        return dict(self.rows[(partition_key, row_key)])

    def update_entity(self, row, *, mode):
        assert mode == "merge"
        self.rows[row["PartitionKey"], row["RowKey"]].update(row)


def sub(i, partition="offer", age=10):
    return {"PartitionKey": partition, "RowKey": str(i) * 64,
            "updated_at": (NOW - timedelta(minutes=age)).isoformat()}


def drain(table, sent, *, keys=(A,), day=DAY, recipients=None, transport=None, recheck=None, now=NOW):
    return push.drain(table, now=now, serving_day=day, verified_visible_keys=keys,
                      recipients=recipients or (lambda: [sub(7), sub(8)]),
                      recheck=recheck or (lambda row, active: row["RowKey"]),
                      send=transport or (lambda token, data, ttl: sent.append((token, data, ttl))))


def stage(table, *, keys=(A,), new=True):
    return push.stage(table, day=DAY, keys=keys, now=NOW, newly_confirmed=new)


def test_cold_zero_delta_does_not_open_subscriptions_or_send():
    table = FakeTable()
    assert not stage(table, new=False)
    assert not stage(table, keys=())
    def must_not_list():
        pytest.fail("read subscriptions without a verified outbox event")
    assert drain(table, [], recipients=must_not_list) == {"status": "no_pending_offer", "attempts": 0}
    assert not table.rows


def test_recover_after_stage_only_when_same_current_offer_is_verified():
    table, sent = FakeTable(), []
    assert stage(table)
    assert drain(table, sent, keys=(B,))["status"] == "not_confirmed_visible"
    assert drain(table, sent, day="2026-12-03")["status"] == "not_current"
    assert not sent
    assert drain(table, sent, keys=(B, A))["accepted"] == 2  # valid union after confirmed publication
    assert len(sent) == 2
    assert all(x[1]["url"] == "/#predictions" and x[1]["body"] == "Nová ponuka je dostupná." for x in sent)


def test_redeploy_with_zero_delta_recovers_only_unattempted_recipient():
    table, sent = FakeTable(), []
    assert stage(table)
    assert drain(table, sent, recipients=lambda: [sub(7)])["accepted"] == 1
    # A new worker starts with no in-memory state, using the same durable rows.
    restarted = FakeTable()
    restarted.rows = {k: dict(v) for k, v in table.rows.items()}
    assert not stage(restarted, keys=(A, B), new=False)
    assert not stage(restarted, keys=(A, B), new=True)
    again = drain(restarted, sent, recipients=lambda: [sub(8), sub(7), sub(9, "push"), sub(6, "reminder"), sub(4, age=-1)])
    assert again["accepted"] == 1 and again["duplicates"] == 1
    assert [x[0] for x in sent] == ["7" * 64, "8" * 64]


def test_timeout_and_process_crash_are_never_retried():
    table, sent = FakeTable(), []
    assert stage(table)
    def timeout(*_):
        raise TimeoutError("unknown delivery")
    assert drain(table, sent, recipients=lambda: [sub(7)], transport=timeout)["ambiguous"] == 1
    class ProcessLost(BaseException):
        pass
    with pytest.raises(ProcessLost):
        drain(table, sent, recipients=lambda: [sub(8)], transport=lambda *_: (_ for _ in ()).throw(ProcessLost()))
    assert drain(table, sent)["attempts"] == 0
    assert not sent
    assert {v["state"] for v in table.rows.values() if "state" in v} == {"ambiguous", "dispatching"}


def test_storage_conflict_or_revoked_consent_never_sends(monkeypatch):
    table, sent = FakeTable(), []
    assert stage(table)
    assert drain(table, sent, recheck=lambda *args: None)["attempts"] == 0
    def conflict(_):
        raise Conflict()
    monkeypatch.setattr(table, "create_entity", conflict)
    assert drain(table, sent)["duplicates"] == 2
    assert not sent


def test_offer_expiry_and_day_boundary():
    table, sent = FakeTable(), []
    assert stage(table)
    assert drain(table, sent, now=NOW + timedelta(hours=5))["status"] == "expired_or_invalid"
    assert drain(table, sent, now=NOW + timedelta(days=1), day="2026-12-05")["status"] == "no_pending_offer"
    assert not sent


def test_worker_is_authenticated_and_dormant_by_default(monkeypatch):
    import function_app as api
    monkeypatch.delenv("BLINQ_OFFER_PUSH_ENABLED", raising=False)
    monkeypatch.setattr(api, "_live_worker_token_ok", lambda req: False)
    assert api.internal_offer_push_worker(object()).status_code == 403
    monkeypatch.setattr(api, "_live_worker_token_ok", lambda req: True)
    monkeypatch.setattr(api, "_reminder_table", lambda *_: pytest.fail("disabled worker must not access storage"))
    response = api.internal_offer_push_worker(object())
    assert response.status_code == 200 and b'"disabled"' in response.get_body()


def test_staging_precedes_effective_authority_and_does_not_change_persistence(monkeypatch, tmp_path):
    from hashlib import sha256
    from types import SimpleNamespace
    import function_app as api

    tmp = tmp_path / "feed.json"
    tmp.write_bytes(b'{}')
    digest = sha256(tmp.read_bytes()).hexdigest()
    verified = {"betting_day": DAY, "keys": [A], "confirmed_only": True}
    req = SimpleNamespace(method="POST", get_json=lambda: {"feed_sha256": digest})
    calls = []
    table = FakeTable()
    monkeypatch.setenv("BLINQ_OFFER_PUSH_ENABLED", "true")
    monkeypatch.setattr(api, "FEED", tmp)
    monkeypatch.setattr(api, "_live_worker_token_ok", lambda request: True)
    monkeypatch.setattr(api, "read_serving_source_cached", lambda _: {})
    monkeypatch.setattr(api, "read_feed", lambda _: {})
    monkeypatch.setattr(api, "validate_authority", lambda *_, **kw: verified)
    monkeypatch.setattr(api, "load_authority", lambda day: None)
    monkeypatch.setattr(api, "visible_feed", lambda *_, **kw: {})
    monkeypatch.setattr(api.offer_push, "visible_keys", lambda *_, **kw: {A, B})
    monkeypatch.setattr(api, "_reminder_table", lambda name: table)

    def persist(value):
        assert table.get_entity(partition_key="daily-" + DAY, row_key=push.EVENT_ROW)["keys_json"] == '["' + A + '"]'
        calls.append(value)
        return value

    monkeypatch.setattr(api, "persist_authority", persist)
    assert api.internal_issued_offer_authority(req).status_code == 200
    assert calls == [verified]
    # Enabling the feature after publication does not back-notify the day.
    table.rows.clear()
    monkeypatch.setattr(api, "load_authority", lambda day: verified)
    monkeypatch.setattr(api, "persist_authority", lambda value: value)
    assert api.internal_issued_offer_authority(req).status_code == 200
    assert not table.rows
    # A previously authorised schedule identity is not a published offer.
    monkeypatch.setattr(api, "load_authority", lambda day: {**verified, "keys": ["3" * 64]})
    assert api.internal_issued_offer_authority(req).status_code == 200
    assert table.get_entity(partition_key="daily-" + DAY, row_key=push.EVENT_ROW)["keys_json"] == '["' + A + '"]'


def test_visible_proof_ignores_locked_started_or_upcoming_rows(monkeypatch):
    from tbt.services import issued_authority
    monkeypatch.setattr(issued_authority, "row_authority_key", lambda row, key: row["id"])
    live = {"id": A, "scheduled_at": (NOW + timedelta(hours=1)).isoformat()}
    started = {"id": B, "scheduled_at": NOW.isoformat()}
    assert push.visible_keys({"daily_offer_day": DAY, "stale": False, "top_daily_picks":
                              [live, started, {"id": "3" * 64, "locked": True, "scheduled_at": live["scheduled_at"]}],
                              "upcoming": [{"id": "4" * 64, "scheduled_at": live["scheduled_at"]}]}, now=NOW) == {A}
    assert not push.visible_keys({"daily_offer_day": DAY, "stale": True, "top_daily_picks": [live]}, now=NOW)


class QueryTable(FakeTable):
    def query_entities(self, *, query_filter):
        part = query_filter.split("'")[1]
        return [dict(v) for (p, _), v in self.rows.items() if p == part]


def test_intraday_append_notice_is_separate_once_per_new_set():
    table, sent = QueryTable(), []
    assert stage(table)
    assert drain(table, sent)["accepted"] == 2
    later = NOW + timedelta(hours=2)
    assert push.stage_intraday(table, day=DAY, keys=(B,), now=later)
    assert not push.stage_intraday(table, day=DAY, keys=(B,), now=later)   # replayed sync
    out = drain(table, sent, keys=(A, B), now=later,
                recipients=lambda: [sub(7, age=-110), sub(8, age=-110)])
    assert out["accepted"] == 2 and out["duplicates"] == 0
    bodies = [x[1]["body"] for x in sent]
    assert bodies[:2] == ["Nová ponuka je dostupná."] * 2
    assert bodies[2:] == ["Pribudla nová predikcia."] * 2
    again = drain(table, sent, keys=(A, B), now=later,
                  recipients=lambda: [sub(7, age=-110), sub(8, age=-110)])
    assert again["attempts"] == 0 and len(sent) == 4


def test_intraday_notice_skipped_when_new_pick_not_visible():
    table, sent = QueryTable(), []
    assert push.stage_intraday(table, day=DAY, keys=(B,), now=NOW)
    assert drain(table, sent, keys=(A,))["status"] == "not_confirmed_visible"
    assert not sent


def test_overlapping_intraday_sets_do_not_notify_same_pick_twice():
    C = "3" * 64
    table, sent = QueryTable(), []
    later = NOW + timedelta(hours=2)
    assert push.stage_intraday(table, day=DAY, keys=(B,), now=later)
    assert push.stage_intraday(table, day=DAY, keys=(B, C), now=later + timedelta(minutes=1))
    out = drain(table, sent, keys=(B, C), now=later + timedelta(minutes=2),
                recipients=lambda: [sub(7, age=-110)])
    assert out["accepted"] == 2
    assert [x[1]["body"] for x in sent] == ["Pribudla nová predikcia.", "Pribudla nová predikcia."]


def test_expired_intraday_set_does_not_suppress_recovery_notice():
    C = "3" * 64
    table, sent = QueryTable(), []
    assert push.stage_intraday(table, day=DAY, keys=(B,), now=NOW)
    later = NOW + timedelta(hours=5)
    assert push.stage_intraday(table, day=DAY, keys=(B, C), now=later)
    seen = []
    out = drain(table, sent, keys=(B, C), now=later + timedelta(minutes=1),
                recipients=lambda: [sub(7, age=-310)],
                recheck=lambda row, active: seen.append(set(active)) or row["RowKey"])
    assert out["accepted"] == 1 and seen == [{B, C}]
    assert sent[0][1]["body"] == "Pribudli nové predikcie (2)."
