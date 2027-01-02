"""Offline-only ACE notifications through the existing confirmed TEN outbox."""
from datetime import datetime, timedelta, timezone
import copy
import json
from types import SimpleNamespace

import pytest

from tbt.services import offer_push as push
from tbt.services.issued_authority import row_authority_key

NOW = datetime(2027, 1, 2, 12, tzinfo=timezone.utc)
DAY = "2027-01-02"
OLD = "a" * 64
OTHER = "b" * 64


class Conflict(Exception):
    status_code = 409


class Table:
    def __init__(self):
        self.rows = {}

    def create_entity(self, row):
        key = row["PartitionKey"], row["RowKey"]
        if key in self.rows:
            raise Conflict()
        self.rows[key] = copy.deepcopy(row)

    def get_entity(self, *, partition_key, row_key):
        return copy.deepcopy(self.rows[partition_key, row_key])

    def update_entity(self, row, *, mode):
        assert mode == "merge"
        self.rows[row["PartitionKey"], row["RowKey"]].update(row)

    def query_entities(self, *, query_filter):
        part = query_filter.split("'")[1]
        return [copy.deepcopy(v) for (p, _), v in self.rows.items() if p == part]


@pytest.fixture(autouse=True)
def gates(monkeypatch):
    monkeypatch.setenv("TBT_INTRADAY_APPEND", "true")
    monkeypatch.setenv("BLINQ_ACES_INTRADAY_PUSH_ENABLED", "true")


def stamp(now, minutes):
    return (now + timedelta(minutes=minutes)).isoformat()


def ace(now=NOW, **changes):
    row = {
        "event_id": "fixture1", "market": "aces", "selection_id": "p1",
        "scheduled_at": stamp(now, 90), "player1": {"id": "p1", "name": "Alice Example"},
        "player2": {"id": "p2", "name": "Betty Other"},
        "price_contract": "player_total_ou", "ou_side": "over", "market_line": 8.5,
        "odds_source": "pulse_sk", "odds_contract_version": "ace_df_real_api_v1",
        "odds_provider_event_id": "pulse-fixture", "odds_market_id": "pulse-market",
        "odds_bookmaker": "Tipsport", "price_status": "priced_projection",
        "provider_id": 5, "odds": 1.8, "probability": .62, "projection": 10.5,
        "captured_at": stamp(now, -6), "odds_scheduled_at": stamp(now, 90),
        "publication_source": "intraday", "intraday_published_at": stamp(now, -5),
        "betting_day": push.betting_day(now),
    }
    row.update(changes)
    return row


def feed(*rows, day=DAY, stale=False):
    return {"daily_offer_day": day, "stale": stale, "ace_picks": list(rows)}


def authority(day=DAY, keys=(OLD,)):
    return {"betting_day": day, "keys": list(keys), "confirmed_only": True}


def proof(row):
    return row_authority_key(row, "ace_picks")


def stage(table, *rows, prior=None, now=NOW, extra=()):
    day = push.betting_day(now)
    return push.stage_intraday_aces(
        table, day=day, feed=feed(*rows, day=day),
        visible_keys={proof(r) for r in rows}.union(extra),
        prior=authority(day) if prior is None else prior, now=now,
    )


def device(now=NOW, age=15, partition="offer"):
    return {"PartitionKey": partition, "RowKey": "7" * 64,
            "updated_at": stamp(now, -age)}


def drain(table, sent, keys, *, now=NOW, verified=None, recipients=None, recheck=None, transport=None):
    return push.drain(
        table, now=now, serving_day=DAY, verified_visible_keys=keys,
        verified_ace_keys=keys if verified is None else verified,
        recipients=recipients or (lambda: [device()]),
        recheck=recheck or (lambda row, active: row["RowKey"]),
        send=transport or (lambda token, payload, ttl: sent.append((payload, ttl))),
    )


def ace_events(table):
    return [r for (_, key), r in table.rows.items() if key.startswith(push.ACE_PREFIX)]


def test_default_off_preserves_existing_generic_path(monkeypatch):
    monkeypatch.delenv("BLINQ_ACES_INTRADAY_PUSH_ENABLED", raising=False)
    row, table = ace(), Table()
    assert stage(table, row, extra=(OTHER,)) == {proof(row), OTHER}
    assert table.rows == {}


def test_ace_routes_independently_and_replay_notifies_once():
    row, table, sent = ace(), Table(), []
    assert stage(table, row, extra=(OTHER,)) == {OTHER}
    assert stage(table, row) == set()
    assert len(ace_events(table)) == 1
    # Nothing may dispatch until the exact staged contract is confirmed/visible.
    assert drain(table, sent, (OLD,))["attempts"] == 0
    assert drain(table, sent, (proof(row),), verified=set())["attempts"] == 0
    assert drain(table, sent, (proof(row),))["accepted"] == 1
    assert drain(table, sent, (proof(row),))["attempts"] == 0
    assert len(sent) == 1
    payload, ttl = sent[0]
    assert payload["type"] == "ace_added"
    assert payload["title"] == "Tenis · doplnené ESÁ"
    assert payload["body"] == "14:30 · Alice Example – Betty Other"
    assert payload["url"] == "/#predictions"
    assert payload["expires_at"] == row["scheduled_at"]
    assert "8.5" not in json.dumps(payload) and "1.8" not in json.dumps(payload)
    assert 0 < ttl <= 600


def test_no_repeat_on_changed_contract_or_rescheduled_fixture():
    row, table, sent = ace(), Table(), []
    stage(table, row)
    assert drain(table, sent, (proof(row),))["accepted"] == 1
    changed = ace(market_line=9.5, odds=1.9, scheduled_at=stamp(NOW, 100))
    assert proof(changed) != proof(row)
    assert stage(table, changed) == set()
    assert len(ace_events(table)) == 1
    assert drain(table, sent, (proof(changed),))["attempts"] == 0


@pytest.mark.parametrize("changes", [
    {"odds_source": "rapidapi", "provider_id": 1},
    {"odds_source": "propline", "provider_id": 2},
    {"odds_bookmaker": "Fortuna CZ"},
    {"odds_bookmaker": "DOXXbet"},
    {"odds": 2.0}, {"odds": 1.49}, {"market_line": 8},
    {"odds_market_id": ""}, {"odds_provider_event_id": ""},
    {"price_contract": "player_superiority"}, {"ou_side": "unknown"},
    {"selection_id": "other"}, {"captured_at": stamp(NOW, 20)},
    {"odds_scheduled_at": stamp(NOW, -5)}, {"odds_scheduled_at": stamp(NOW, 460)},
    {"intraday_published_at": stamp(NOW, -300)},
    {"intraday_published_at": stamp(NOW, 1)}, {"scheduled_at": stamp(NOW, 1)},
    {"locked": True},
])
def test_unusable_quotes_cannot_stage_or_reach_generic_intraday_channel(changes):
    row, table = ace(**changes), Table()
    assert stage(table, row) == set()
    assert not table.rows


@pytest.mark.parametrize("changes", [
    {"market": "most_aces"}, {"market": "double_faults"},
    {"publication_source": "morning"},
])
def test_non_individual_or_morning_rows_stay_on_existing_route(changes):
    row, table = ace(**changes), Table()
    assert stage(table, row) == {proof(row)}
    assert table.rows == {}


def test_exact_fortuna_source_and_malformed_pair():
    row = ace(odds_source="fortuna_sk", provider_id=4, odds_bookmaker="Fortuna SK",
              odds_pair={"over": 1.8, "under": 1.9},
              odds_source_url="https://www.ifortuna.sk/stavkovanie/tenis/country/tournament/match",
              odds_provider_event_id="ufo:mtch:fixture1", odds_market_id="ufo:mkt:market1",
              odds_source_sha256="c" * 64, odds_over_option_id="over-1", odds_under_option_id="under-1")
    table = Table()
    assert stage(table, row) == set()
    assert len(ace_events(table)) == 1
    invalid = dict(row, odds_pair={"over": 1.9, "under": 1.9})
    table = Table()
    assert stage(table, invalid) == set()
    assert not table.rows


def test_historical_or_missing_prior_authority_no_backfill():
    row, table = ace(), Table()
    assert stage(table, row, prior=authority(keys=(proof(row),))) == set()
    assert stage(table, row, prior={}) == set()
    assert not table.rows


def test_preexisting_generic_event_never_duplicates_dedicated_notice():
    row, table, sent = ace(), Table(), []
    assert push.stage_intraday(table, day=DAY, keys=(proof(row),), now=NOW)
    assert stage(table, row) == set() and not ace_events(table)
    assert drain(table, sent, (proof(row),))["accepted"] == 1
    assert sent[0][0]["type"] == "offer" and len(sent) == 1


def test_rescheduled_fixture_next_betting_day_never_repeats():
    row, table = ace(), Table()
    stage(table, row)
    tomorrow = NOW + timedelta(days=1)
    changed = ace(tomorrow, market_line=9.5, odds=1.9)
    assert stage(table, changed, now=tomorrow) == set()
    assert len(ace_events(table)) == 1


def test_ambiguous_two_picks_one_fixture_fail_closed():
    table = Table()
    r, r2 = ace(), ace(market_line=9.5)
    assert stage(table, r, r2) == set()
    assert not ace_events(table)


def test_opt_in_and_access_recheck_revocation_no_history():
    table, sent = Table(), []
    row = ace()
    stage(table, row)
    assert drain(table, sent, (proof(row),), recipients=lambda: [
        device(age=2), device(partition="tt")])["attempts"] == 0
    assert drain(table, sent, (proof(row),), recheck=lambda *_: None)["attempts"] == 0
    assert not sent


def test_ambiguous_transport_never_retries():
    table, sent = Table(), []
    row = ace()
    stage(table, row)
    def fail(*_):
        raise TimeoutError("unknown delivery")
    assert drain(table, sent, (proof(row),), transport=fail)["ambiguous"] == 1
    assert drain(table, sent, (proof(row),))["attempts"] == 0
    assert not sent


def test_disable_feature_or_start_prevents_queued_send(monkeypatch):
    table, sent = Table(), []
    row = ace()
    stage(table, row)
    monkeypatch.setenv("BLINQ_ACES_INTRADAY_PUSH_ENABLED", "false")
    assert drain(table, sent, (proof(row),))["attempts"] == 0
    monkeypatch.setenv("BLINQ_ACES_INTRADAY_PUSH_ENABLED", "true")
    assert drain(table, sent, (proof(row),), now=NOW+timedelta(minutes=90))["attempts"] == 0
    assert not sent


def test_current_readback_proof_checks_exact_slovak_quote():
    row = ace()
    assert push.current_ace_keys(feed(row), now=NOW) == {proof(row)}
    invalid = dict(row, odds_source="rapidapi", provider_id=1)
    assert proof(invalid) == proof(row)  # identity hash alone is insufficient
    assert not push.current_ace_keys(feed(invalid), now=NOW)
    assert not push.current_ace_keys(feed(row, stale=True), now=NOW)


def test_authority_post_stages_before_persist_and_does_not_dispatch(monkeypatch, tmp_path):
    """Hosted CI uses Azure Functions runtime; no route calls outside fake state."""
    from hashlib import sha256
    import function_app as api

    now = datetime.now(timezone.utc)
    day = push.betting_day(now)
    # Use a frozen time in the route to avoid the 06:00 test boundary.
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW if tz else NOW.replace(tzinfo=None)
    monkeypatch.setattr(api, "datetime", Clock)
    now, day = NOW, DAY
    row, table = ace(now), Table()
    current = feed(row, day=day)
    prior = authority(day)
    verified = authority(day, keys=(proof(row), OTHER))
    file = tmp_path / "feed.json"
    file.write_bytes(b"{}")
    req = SimpleNamespace(method="POST", get_json=lambda: {"feed_sha256": sha256(file.read_bytes()).hexdigest()})
    monkeypatch.setenv("BLINQ_OFFER_PUSH_ENABLED", "true")
    monkeypatch.setattr(api, "FEED", file)
    monkeypatch.setattr(api, "_live_worker_token_ok", lambda request: True)
    monkeypatch.setattr(api, "read_serving_source_cached", lambda _: current)
    monkeypatch.setattr(api, "read_feed", lambda _: current)
    monkeypatch.setattr(api, "validate_authority", lambda *_, **kw: verified)
    monkeypatch.setattr(api, "load_authority", lambda day: prior)
    monkeypatch.setattr(api, "visible_feed", lambda *_, **kw: current)
    monkeypatch.setattr(api.offer_push, "visible_keys", lambda *_, **kw: {proof(row), OTHER})
    monkeypatch.setattr(api, "_reminder_table", lambda name: table)
    monkeypatch.setattr(api.offer_push, "transport", lambda *_: pytest.fail("authority route must not send"))

    def persist(value):
        assert len(ace_events(table)) == 1
        assert json.loads(ace_events(table)[0]["keys_json"]) == [proof(row)]
        return value
    monkeypatch.setattr(api, "persist_authority", persist)
    assert api.internal_issued_offer_authority(req).status_code == 200
