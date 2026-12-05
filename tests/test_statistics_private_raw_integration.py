"""StatisticsEnricher opt-in raw-cache read-through across separate runner instances."""
from types import SimpleNamespace

from tbt.services.statistics_enrichment import StatisticsEnricher


def test_enricher_uses_shared_private_cache_between_jobs(tmp_path, monkeypatch):
    private_path = tmp_path / "private-provider-raw.sqlite"
    monkeypatch.setenv("BLINQ_TENNIS_RAW_CACHE_SQLITE", str(private_path))
    calls = []
    class Provider:
        cfg = SimpleNamespace(rapidapi_host="tennisapi1.p.rapidapi.com")
        def _get(self, path, *, enrichment=False):
            calls.append(path)
            return {"statistics": [{"period": "ALL", "groups": [
                {"statisticsItems": [{"key": "aces", "home": "2", "away": "3"}]}
            ]}]}
    first = StatisticsEnricher(Provider(), tmp_path / "runner-a.sqlite")
    payload = first._get("/api/tennis/event/7115726/statistics", max_age=86400)
    first.close()
    second = StatisticsEnricher(Provider(), tmp_path / "runner-b.sqlite")
    assert second._get("/api/tennis/event/7115726/statistics", max_age=86400) == payload
    second.close()
    assert calls == ["/api/tennis/event/7115726/statistics"]


def test_enricher_fails_closed_for_missing_configured_private_mount(tmp_path, monkeypatch):
    monkeypatch.setenv("BLINQ_TENNIS_RAW_CACHE_SQLITE", str(tmp_path / "missing" / "raw.sqlite"))
    from tbt.services.tennis_response_cache import RawCacheUnavailable
    import pytest
    class Provider:
        cfg = SimpleNamespace(rapidapi_host="tennisapi1.p.rapidapi.com")
    with pytest.raises(RawCacheUnavailable):
        StatisticsEnricher(Provider(), tmp_path / "scratch.sqlite")


def test_v2_targeted_statistics_uses_verified_detail_and_provider_orientation(match_factory, tmp_path):
    from datetime import datetime, timezone
    class Cache:
        def read_verified_final_detail(self, **kwargs):
            return detail
    detail = {"event": {"id": 123, "status": {"type": "finished"},
                        "homeTeam": {"id": 2}, "awayTeam": {"id": 1}}}
    payload = {"eventId": 123, "statistics": [{"period": "ALL", "groups": [{"statisticsItems": [
        {"key": "aces", "homeValue": 4, "awayValue": 2},
    ]}]}]}
    class Provider:
        cfg = SimpleNamespace(rapidapi_host="tennisapi1.p.rapidapi.com")
        _verified_raw_cache = Cache()
        def __init__(self): self.contract = None
        def _verified_json(self, path, **contract):
            assert path.endswith("/statistics")
            self.contract = contract
            return payload, datetime.now(timezone.utc).timestamp()
        def _get(self, path, *, enrichment=False):
            raise AssertionError("unexpected extra provider request")
    provider = Provider()
    m = match_factory("synthetic", "1", "2", "2")
    m.provider_payload = {"id": 123, "_tbt_event_identity": {
        "event_id": "123", "status": "finished", "home": "2", "away": "1",
    }}
    m.stats = {"p1_service_points_won": .6, "p1_return_points_won": .4, "p1_double_faults": 1,
               "p2_service_points_won": .6, "p2_return_points_won": .4, "p2_double_faults": 1, "p2_aces": 4}
    enricher = StatisticsEnricher(provider, tmp_path / "v2.sqlite", targeted=True)
    try:
        assert enricher.enrich(m) == "enriched"
        assert provider.contract["required_fields"] == ["canonical:p2_aces"]
        assert provider.contract["final_detail"] == detail
        assert m.stats["p1_aces"] == 2
    finally:
        enricher.close()
