from datetime import date

import pytest

from download_tennis_history import _statistics_candidates
from tbt.services.statistics_enrichment import StatisticsEnricher
from tbt.services.statistics_gapfill import BREAK_POINT_FIELDS, TARGET_FIELDS


@pytest.mark.parametrize("targeted,break_points_focus", [(False, False), (True, False), (True, True)])
@pytest.mark.parametrize("marker", [None, {"schema": 1, "status": "available"},
                                     {"schema": 3, "event_id": "123", "status": "conflict",
                                      "fetched_at": "2020-01-01T00:00:00+00:00"}])
def test_complete_canonical_statistics_neither_queue_nor_pay(
    match_factory, tmp_path, targeted, break_points_focus, marker
):
    class NoRequests:
        def _get(self, *_args, **_kwargs):
            pytest.fail("Canonical coverage must skip provider detail and statistics")

    match = match_factory("synthetic", "A", "B", "A")
    match.stats = dict.fromkeys(BREAK_POINT_FIELDS if break_points_focus else TARGET_FIELDS, 0)
    identity = {"id": "123"}
    if marker is not None:
        identity["_tbt_statistics"] = marker
    match.provider_payload = identity.copy()
    rows, plan = _statistics_candidates(
        [match], date.min, date.max, targeted=targeted, break_points_focus=break_points_focus
    )
    assert rows == []
    assert plan["skipped"] == {"target_fields_present": 1}

    before = match.stats.copy()
    with_enricher = StatisticsEnricher(NoRequests(), tmp_path / "cdb-complete.sqlite",
                                       targeted=targeted, break_points_focus=break_points_focus)
    try:
        assert with_enricher.enrich(match) == "canonical_stats_complete"
    finally:
        with_enricher.close()
    assert match.stats == before
    assert match.provider_payload == identity


def test_canonical_null_ace_still_runs_verified_null_only_enrichment(match_factory, tmp_path):
    class Provider:
        def __init__(self):
            self.calls = []

        def _get(self, path, **_kwargs):
            self.calls.append(path)
            return {"statistics": [{"period": "ALL", "groups": [{"statisticsItems": [
                {"key": "aces", "homeValue": 0, "awayValue": 3},
            ]}]}]}

    match = match_factory("synthetic", "A", "B", "A")
    match.stats = {field: .5 if field.endswith("_won") else 0 for field in TARGET_FIELDS}
    match.stats["p2_aces"] = None
    match.provider_payload = {"id": "123", "_tbt_event_identity": {
        "event_id": "123", "home": "A", "away": "B", "status": "finished",
    }}
    rows, _ = _statistics_candidates([match], date.min, date.max, targeted=True)
    assert rows == [match]
    expected = {**match.stats, "p2_aces": 3}
    provider = Provider()
    enricher = StatisticsEnricher(provider, tmp_path / "cdb-gap.sqlite", targeted=True)
    try:
        assert enricher.enrich(match) == "enriched"
        assert enricher.enrich(match) == "cached"
    finally:
        enricher.close()
    assert provider.calls == ["/api/tennis/event/123/statistics"]
    assert match.stats == expected
