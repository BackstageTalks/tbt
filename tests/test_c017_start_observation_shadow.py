"""C-017 shadow: explicit provider start state for issued events (#2058).

Shadow only. These tests prove the observation is recorded from data the
worker already fetched, is bound to the exact event and both players, never
downgrades 'live' because of a future provider time, and changes neither the
display overlay nor settlement.
"""
from datetime import datetime, timedelta, timezone

import pytest

from tbt.services import admin_storage
from tbt.services.match_status import (
    apply_verified_schedule_overlay,
    scan_match_statuses, start_observation, start_observation_coverage,
    verified_schedule_observation,
)

NOW = datetime(2026, 12, 4, 5, 20, tzinfo=timezone.utc)  # 06:20 SEČ


def _row(event_id, scheduled_at, p1="11", p2="22", winner="11"):
    return {
        "event_id": event_id,
        "scheduled_at": scheduled_at.isoformat(),
        "winner_id": winner,
        "player1": {"id": p1, "name": "Alpha"},
        "player2": {"id": p2, "name": "Beta"},
    }


def _event(event_id, status_type, p1="11", p2="22", start=None):
    event = {
        "id": event_id,
        "status": {"type": status_type},
        "homeTeam": {"id": p1},
        "awayTeam": {"id": p2},
    }
    if start is not None:
        event["startTimestamp"] = int(start.timestamp())
    return event


class _Provider:
    def __init__(self, live):
        self.live = live
        self.live_calls = 0
        self.request_count = 0

    def live_events(self):
        self.live_calls += 1
        self.request_count += 1
        return self.live

    def previous_player_matches(self, player_id, page=0):
        self.request_count += 1
        return {"events": []}


def test_live_with_future_provider_time_is_recorded_as_live():
    reserved = NOW + timedelta(minutes=15)  # 06:35 SEČ
    obs = start_observation(_row("7", reserved), _event("7", "inprogress", start=reserved), NOW)
    assert obs["state"] == "live"
    assert obs["provider_scheduled_at"] == reserved.isoformat()
    assert obs["observed_at"] == NOW.isoformat()


def test_wrong_event_or_player_gives_no_observation():
    reserved = NOW + timedelta(minutes=15)
    row = _row("7", reserved)
    assert start_observation(row, _event("8", "inprogress"), NOW) is None
    assert start_observation(row, _event("7", "inprogress", p2="99"), NOW) is None
    assert start_observation({**row, "player2": {}}, _event("7", "inprogress"), NOW) is None


def test_states_are_explicit_and_unknown_is_not_safe():
    row = _row("7", NOW + timedelta(minutes=15))
    assert start_observation(row, _event("7", "notstarted"), NOW)["state"] == "notstarted"
    assert start_observation(row, _event("7", "finished"), NOW)["state"] == "finished"
    assert start_observation(row, _event("7", "postponed"), NOW)["state"] == "unknown"
    assert start_observation(row, _event("7", ""), NOW)["state"] == "unknown"


def test_scan_records_not_yet_due_issued_row_from_already_fetched_live_list():
    due_start = NOW - timedelta(hours=1)
    future_start = NOW + timedelta(minutes=15)
    feed = {"upcoming": [_row("1", due_start), _row("7", future_start, p1="33", p2="44", winner="33")]}
    live = [
        _event("1", "inprogress"),
        _event("7", "inprogress", p1="33", p2="44", start=future_start),
    ]
    provider = _Provider(live)
    snapshot = scan_match_statuses(feed, provider, now=NOW, max_checks=5)

    assert provider.live_calls == 1  # no extra provider request
    assert snapshot["start_observations"]["7"]["state"] == "live"
    # Display overlay unchanged: the not-due row gets no schedule update here.
    assert "7" not in snapshot["schedule_updates"]
    # Settlement unchanged: neither live row is terminal.
    assert "7" not in snapshot["statuses"] and "1" not in snapshot["statuses"]
    coverage = snapshot["start_observation_coverage"]
    assert coverage["open_future"] == 1
    assert coverage["fresh_observed"] == 1
    assert coverage["started_while_scheduled_future"] == 1


def test_no_due_rows_means_no_live_call_and_missing_coverage_is_counted():
    future_start = NOW + timedelta(minutes=15)
    provider = _Provider([_event("7", "inprogress", start=future_start)])
    snapshot = scan_match_statuses({"upcoming": [_row("7", future_start)]}, provider, now=NOW)

    assert provider.live_calls == 0
    assert snapshot["start_observations"] == {}
    coverage = snapshot["start_observation_coverage"]
    assert coverage == {
        "open_future": 1, "fresh_observed": 0, "fresh_missing": 1,
        "started_while_scheduled_future": 0, "explicit_notstarted": 0, "unknown_state": 0,
    }


def test_stale_observation_does_not_count_as_fresh_coverage():
    future_start = NOW + timedelta(minutes=15)
    rows = {"7": _row("7", future_start)}
    stale = {"7": {"state": "notstarted", "observed_at": (NOW - timedelta(minutes=16)).isoformat(),
                   "source": "tennis_api_pro"}}
    coverage = start_observation_coverage(rows, stale, set(), NOW)
    assert coverage["fresh_observed"] == 0 and coverage["fresh_missing"] == 1


def test_prior_observations_carry_only_for_tracked_and_recent_events():
    future_start = NOW + timedelta(minutes=15)
    prior = {"start_observations": {
        "7": {"state": "notstarted", "observed_at": (NOW - timedelta(minutes=5)).isoformat(),
              "source": "tennis_api_pro"},
        "untracked": {"state": "live", "observed_at": NOW.isoformat(), "source": "tennis_api_pro"},
        "old": {"state": "live", "observed_at": (NOW - timedelta(days=2)).isoformat(),
                "source": "tennis_api_pro"},
    }}
    snapshot = scan_match_statuses({"upcoming": [_row("7", future_start)]}, _Provider([]), prior, now=NOW)
    assert set(snapshot["start_observations"]) == {"7"}
    assert snapshot["start_observation_coverage"]["explicit_notstarted"] == 1


def test_scan_counts_live_match_whose_verified_display_time_moved_into_future():
    original = NOW - timedelta(minutes=20)
    effective = NOW + timedelta(minutes=15)
    row = _row("7", original)
    feed = {"top_daily_picks": [row]}
    provider = _Provider([_event("7", "inprogress", start=effective)])

    snapshot = scan_match_statuses(feed, provider, now=NOW)
    rendered = apply_verified_schedule_overlay(
        dict(feed), snapshot["schedule_updates"], now=NOW,
    )["top_daily_picks"][0]

    assert provider.live_calls == provider.request_count == snapshot["provider_requests"] == 1
    assert row["scheduled_at"] == original.isoformat()
    assert rendered["scheduled_at"] == effective.isoformat()
    assert rendered["runtime_match_started"] is False
    assert snapshot["start_observations"]["7"]["state"] == "live"
    assert snapshot["statuses"] == {}
    assert snapshot["start_observation_coverage"] == {
        "open_future": 1, "fresh_observed": 1, "fresh_missing": 0,
        "started_while_scheduled_future": 1, "explicit_notstarted": 0, "unknown_state": 0,
    }


@pytest.mark.parametrize("terminal", [False, True])
def test_scan_keeps_verified_moves_out_of_future_and_terminal_rows_out_of_coverage(terminal):
    original = NOW + timedelta(minutes=15)
    effective = NOW + timedelta(minutes=30) if terminal else NOW - timedelta(minutes=20)
    row = _row("7", original)
    feed = {"top_daily_picks": [row]}
    event = _event("7", "inprogress", start=effective)
    prior = {
        "schedule_updates": {"7": verified_schedule_observation(row, event, NOW)},
        "start_observations": {"7": start_observation(row, event, NOW)},
        "statuses": {"7": {"status": "win"}} if terminal else {},
    }

    snapshot = scan_match_statuses(feed, _Provider([]), prior, now=NOW)

    rendered = apply_verified_schedule_overlay(
        dict(feed), snapshot["schedule_updates"], now=NOW,
    )["top_daily_picks"][0]
    assert rendered["scheduled_at"] == effective.isoformat()
    assert snapshot["start_observation_coverage"] == dict.fromkeys(
        ("open_future", "fresh_observed", "fresh_missing", "started_while_scheduled_future",
         "explicit_notstarted", "unknown_state"), 0,
    )


@pytest.mark.parametrize("invalid", [
    {"checked_at": (NOW - timedelta(hours=25)).isoformat()},
    {"checked_at": (NOW + timedelta(minutes=3)).isoformat()},
    {"source": "not-verified"},
    {"scheduled_at": "malformed"},
])
def test_scan_and_display_ignore_stale_or_invalid_prior_schedule_updates(invalid):
    original = NOW - timedelta(minutes=20)
    effective = NOW + timedelta(minutes=15)
    row = _row("7", original)
    feed = {"top_daily_picks": [row]}
    event = _event("7", "inprogress", start=effective)
    verified = verified_schedule_observation(row, event, NOW)
    prior = {
        "schedule_updates": {"7": {**verified, **invalid}},
        "start_observations": {"7": start_observation(row, event, NOW)},
    }

    snapshot = scan_match_statuses(feed, _Provider([]), prior, now=NOW)
    rendered = apply_verified_schedule_overlay(
        dict(feed), prior["schedule_updates"], now=NOW,
    )["top_daily_picks"][0]

    assert rendered["scheduled_at"] == original.isoformat()
    assert "7" not in snapshot["schedule_updates"]
    assert snapshot["start_observation_coverage"]["open_future"] == 0
    assert snapshot["start_observation_coverage"]["started_while_scheduled_future"] == 0


def test_scan_does_not_count_a_future_move_from_mismatched_player():
    original = NOW - timedelta(minutes=20)
    row = _row("7", original)
    provider = _Provider([_event("7", "inprogress", p2="99", start=NOW + timedelta(minutes=15))])

    snapshot = scan_match_statuses({"top_daily_picks": [row]}, provider, now=NOW)

    assert "7" not in snapshot["schedule_updates"]
    assert "7" not in snapshot["start_observations"]
    assert snapshot["start_observation_coverage"]["open_future"] == 0


class _Table:
    def __init__(self):
        self.rows = {}

    def upsert_entity(self, entity, mode=None):
        self.rows[(entity["PartitionKey"], entity["RowKey"])] = dict(entity)

    def get_entity(self, partition_key, row_key):
        return dict(self.rows[(partition_key, row_key)])

    def query_entities(self, query_filter=None):
        return list(self.rows.values())

    def delete_entity(self, *, partition_key, row_key):
        self.rows.pop((partition_key, row_key), None)


def test_storage_persists_only_valid_observations_and_coverage(monkeypatch):
    table = _Table()
    monkeypatch.setattr(admin_storage, "_table", lambda name: table)
    fresh = datetime.now(timezone.utc).isoformat()
    saved = admin_storage.save_match_status_snapshot({
        "start_observations": {
            "7": {"state": "live", "observed_at": fresh, "source": "tennis_api_pro",
                  "provider_scheduled_at": "2026-12-04T05:35:00+00:00", "name": "dropped"},
            "8": {"state": "scheduled", "observed_at": fresh, "source": "tennis_api_pro"},
            "9": {"state": "live", "observed_at": fresh, "source": "other"},
            "bad id!": {"state": "live", "observed_at": fresh, "source": "tennis_api_pro"},
        },
        "start_observation_coverage": {"open_future": 3, "fresh_missing": -4, "x": 9},
    })
    assert set(saved["start_observations"]) == {"7"}
    assert "name" not in saved["start_observations"]["7"]
    assert saved["start_observations"]["7"]["provider_scheduled_at"] == "2026-12-04T05:35:00+00:00"
    assert saved["start_observation_coverage"]["open_future"] == 3
    assert saved["start_observation_coverage"]["fresh_missing"] == 0
    assert "x" not in saved["start_observation_coverage"]
    restored = admin_storage.load_match_status_snapshot()
    assert restored["start_observations"]["7"]["state"] == "live"
