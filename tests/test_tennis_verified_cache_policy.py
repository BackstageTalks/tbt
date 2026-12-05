from copy import deepcopy

import pytest

from tbt.services.tennis_response_cache import cache_identity
from tbt.services.tennis_verified_cache_policy import (
    FinalEventIdentity, final_detail_identity, has_final_statistics, verified_cache_identity,
)


def event():
    return {"event": {"id": 123, "status": {"type": "finished"},
                      "homeTeam": {"id": 1}, "awayTeam": {"id": 2}}}


def stats():
    return {"eventId": 123, "statistics": [{"period": "ALL", "groups": [{"statisticsItems": [
        {"name": "Aces", "home": "0", "away": "5"},
    ]}]}]}


def test_final_status_and_provider_identity_never_inferred_from_scheduled_time():
    good = event()
    assert final_detail_identity(good, "123") == FinalEventIdentity("123", "1", "2")
    assert final_detail_identity(good, "124") is None
    for invalid in ("notstarted", "inprogress", "canceled", None):
        sample = deepcopy(good)
        sample["event"]["status"]["type"] = invalid
        sample["event"]["startTimestamp"] = 1
        assert final_detail_identity(sample, "123") is None
    good["event"]["awayTeam"]["id"] = 1
    assert final_detail_identity(good, "123") is None


def test_final_stats_rejects_partial_or_mismatched():
    authority = final_detail_identity(event(), "123")
    good = stats()
    assert has_final_statistics(good, authority, 123)
    assert not has_final_statistics(good, None, 123)
    assert not has_final_statistics(good, authority, 124)
    for patch in ({"eventId": "124"}, {"partial": True}, {"statistics": []}, {"homeTeam": {"id": 2}}):
        assert not has_final_statistics({**good, **patch}, authority, 123)


def test_namespace_ttl_kind_and_provider_identity_never_alias_legacy():
    route = "/api/tennis/event/123/statistics"
    args = ("tennisapi1", "example.invalid", route)
    auth = final_detail_identity(event(), 123)
    a = verified_cache_identity(*args, {"n": 1, "z": "synthetic"}, kind="verified_final_statistics_v2", final_identity=auth)
    b = verified_cache_identity(*args, {"z": "synthetic", "n": 1}, kind="verified_final_statistics_v2", final_identity=auth)
    c = verified_cache_identity(*args, {"n": 1, "z": "synthetic"}, kind="verified_final_statistics_v2",
                                final_identity=FinalEventIdentity("123", "2", "1"))
    assert a == b and a != c
    assert a[0] != cache_identity(*args, {"n": 1, "z": "synthetic"})[0]
    with pytest.raises(ValueError, match="Credentials"):
        verified_cache_identity(*args, {"api_key": "synthetic"}, kind="verified_final_statistics_v2", final_identity=auth)


def test_ttl_and_permanent_receipt_do_not_retimestamp_or_bypass_class():
    from tbt.services.tennis_verified_cache_policy import parse_cache_age, recorded_time
    assert parse_cache_age("schedule_v2") == 3600
    assert parse_cache_age("prematch_odds_v2") == 600
    assert parse_cache_age("verified_final_detail_v2") == "permanent"
    with pytest.raises(ValueError):
        parse_cache_age("prematch_odds_v2", "permanent")
    with pytest.raises(ValueError):
        parse_cache_age("schedule_v2", 3601)
    with pytest.raises(ValueError):
        parse_cache_age("schedule_v2", True)
    assert recorded_time(1000, now=1599.99, age=600) == 1000
    assert recorded_time(1000, now=1600, age=600) is None
    assert recorded_time(1000, now=1e11, age="permanent") == 1000
    assert recorded_time(1000, now=999, age="permanent") is None
    assert recorded_time(float("nan"), now=1000, age="permanent") is None


def test_permanent_statistics_needs_explicit_complete_nonconflicting_coverage():
    from tbt.services.tennis_verified_cache_policy import has_required_final_statistics
    identity = final_detail_identity(event(), "123")
    raw = stats()
    assert has_required_final_statistics(raw, identity, 123, ("  ACES ",))
    assert not has_required_final_statistics(raw, identity, 123, ())
    assert not has_required_final_statistics(raw, identity, 123, ("Aces", "Double faults"))
    items = raw["statistics"][0]["groups"][0]["statisticsItems"]
    items.append({"name": "Double faults", "home": "—", "away": "1"})
    assert not has_required_final_statistics(raw, identity, 123, ("Aces", "Double faults"))
    items[-1]["home"] = "0"
    assert has_required_final_statistics(raw, identity, 123, ("Aces", "Double faults"))
    items.append({"name": "aces", "home": "99", "away": "5"})
    assert not has_required_final_statistics(raw, identity, 123, ("Aces",))


def test_canonical_coverage_accepts_native_home_value_keys_but_not_other_targets():
    from tbt.services.tennis_verified_cache_policy import has_required_final_statistics
    authority = final_detail_identity(event(), "123")
    raw = stats()
    raw["statistics"][0]["groups"][0]["statisticsItems"] = [
        {"key": "aces", "homeValue": 0, "awayValue": 3}
    ]
    assert has_required_final_statistics(raw, authority, 123, ["canonical:p1_aces"])
    assert not has_required_final_statistics(raw, authority, 123, ["canonical:p1_double_faults"])


def test_statistics_permanence_boundary_requires_exact_positive_provider_end():
    from tbt.services.tennis_verified_cache_policy import legacy_statistics_ttl, statistics_receipt_mature

    detail = event()
    for missing in (None, False, "1000", 0, float("inf"), 9000):
        detail["event"]["endTimestamp"] = missing
        assert not statistics_receipt_mature(detail, 123, as_of=22600)
        assert legacy_statistics_ttl(detail, 123, as_of=22600) == 600
    detail["event"]["endTimestamp"] = 1000
    assert not statistics_receipt_mature(detail, 123, as_of=22599)
    assert legacy_statistics_ttl(detail, 123, as_of=22599) == 600
    assert statistics_receipt_mature(detail, 123, as_of=22600)
    assert legacy_statistics_ttl(detail, 123, as_of=22601) == 1
    assert not statistics_receipt_mature(detail, 124, as_of=22600)
    detail["event"]["startTimestamp"] = 1001
    assert not statistics_receipt_mature(detail, 123, as_of=22600)
