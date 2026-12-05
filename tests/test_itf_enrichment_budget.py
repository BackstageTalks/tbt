"""Offline regression: additive ITF cannot displace higher-tier paid work."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import download_tennis_history as history
from download_tennis_history import _statistics_candidates
from enrich_sg_history import _sg_candidates
from itf_enrichment_budget import ItfEnrichmentBudget, ItfEnrichmentCapReached, itf_enrichment_max
from tbt.providers.budget import RequestBudgetExceeded


def row(tier, minute):
    tour, label, category = {
        "atp": ("atp", "ATP 250", 3),
        "wta": ("wta", "WTA 250", 6),
        "itm": ("atp", "M25 Example", 785),
        "itw": ("wta", "W35 Example", 213),
    }[tier]
    when = datetime(2026, 12, 4, 12, minute, tzinfo=timezone.utc)
    return SimpleNamespace(
        match_id=tier, scheduled_at=when, is_completed=True, stats={}, status="finished",
        tour=tour, tournament=label, tournament_level=label,
        player1_id="11", player2_id="22", player1_name="First Player", player2_name="Other Player",
        provider_payload={
            "id": 123, "_tbt_source_category_id": category,
            "homeTeam": {"id": 11, "name": "First Player"},
            "awayTeam": {"id": 22, "name": "Other Player"},
        },
    )


class OfflineProvider:
    def __init__(self, total):
        self.request_limit = total
        self.request_count = 0
        self.attempted = []

    def pay(self, match):
        if self.request_count >= self.request_limit:
            raise RequestBudgetExceeded("Per-run request limit exhausted")
        self.request_count += 1
        self.attempted.append(match.match_id)


def queued(mode, candidates, monkeypatch):
    first = datetime(2026, 12, 1, tzinfo=timezone.utc)
    last = datetime(2026, 12, 5, tzinfo=timezone.utc)
    if mode == "statistics":
        return _statistics_candidates(candidates, first.date(), last.date())[0]
    if mode == "extras":
        monkeypatch.setattr(history, "needs_extras", lambda _match: True)
        return history._extras_candidates(candidates, first.date(), last.date())
    return _sg_candidates(candidates, {"11"}, first, last, {"11": 0}, 6)


@pytest.mark.parametrize("mode", ["statistics", "extras", "sg"])
@pytest.mark.parametrize("shared_cap,expected", [(1, ["wta"]), (2, ["wta", "atp"]),
                                                (3, ["wta", "atp", "itw"])])
def test_paid_budget_exhausts_250_plus_before_newer_itf(mode, shared_cap, expected, monkeypatch):
    candidates = [row("itm", 50), row("atp", 1), row("itw", 55), row("wta", 2)]
    ordered = queued(mode, candidates, monkeypatch)
    assert [match.match_id for match in ordered] == ["wta", "atp", "itw", "itm"]
    provider = OfflineProvider(shared_cap)
    budget = ItfEnrichmentBudget(1500)
    with pytest.raises(RequestBudgetExceeded, match="Per-run request limit exhausted"):
        for match in ordered:
            with budget.for_candidate(provider, match):
                provider.pay(match)
    assert provider.attempted == expected
    assert budget.requests == max(0, shared_cap - 2)
    assert provider.request_limit == shared_cap


@pytest.mark.parametrize("mode", ["statistics", "extras", "sg"])
def test_itf_keeps_additive_leftover_budget_but_has_its_own_ceiling(mode, monkeypatch):
    provider = OfflineProvider(5)
    budget = ItfEnrichmentBudget(1)
    ordered = queued(mode, [row("itm", 50), row("atp", 1), row("itw", 55)], monkeypatch)
    with pytest.raises(ItfEnrichmentCapReached):
        for match in ordered:
            with budget.for_candidate(provider, match):
                provider.pay(match)
    assert provider.attempted == ["atp", "itw"]
    assert provider.request_limit == 5
    assert budget.requests == 1


def test_itf_cap_stops_even_mid_retry_and_restores_original_limit():
    provider = OfflineProvider(6)
    budget = ItfEnrichmentBudget(2)
    match = row("itw", 1)
    with pytest.raises(ItfEnrichmentCapReached):
        with budget.for_candidate(provider, match):
            for _ in range(3):
                provider.pay(match)
    assert provider.request_count == budget.requests == 2
    assert provider.request_limit == 6


def test_global_budget_stop_does_not_get_swallowed():
    provider = OfflineProvider(7)
    budget = ItfEnrichmentBudget(3)
    with pytest.raises(RequestBudgetExceeded, match="Provider reserve reached"):
        with budget.for_candidate(provider, row("itw", 1)):
            raise RequestBudgetExceeded("Provider reserve reached")
    assert provider.request_limit == 7
    assert budget.requests == 0


def test_itf_only_queue_can_use_free_budget_and_zero_disables_itf(monkeypatch):
    monkeypatch.delenv("BLINQ_ITF_ENRICH_MAX", raising=False)
    assert itf_enrichment_max() == 1500
    monkeypatch.setenv("BLINQ_ITF_ENRICH_MAX", "0")
    assert itf_enrichment_max() == 0
    provider = OfflineProvider(6)
    match = row("itw", 1)
    with ItfEnrichmentBudget(1).for_candidate(provider, match):
        provider.pay(match)
    with pytest.raises(ItfEnrichmentCapReached):
        with ItfEnrichmentBudget(itf_enrichment_max()).for_candidate(provider, match):
            provider.pay(match)
    assert provider.attempted == ["itw"]


@pytest.mark.parametrize("value", ["-1", "12001", "xyz"])
def test_invalid_itf_cap_fails_closed(monkeypatch, value):
    monkeypatch.setenv("BLINQ_ITF_ENRICH_MAX", value)
    with pytest.raises(ValueError, match="BLINQ_ITF_ENRICH_MAX"):
        itf_enrichment_max()


def test_adaptive_paid_queue_does_not_promote_itf_with_prior_or_priority():
    from adaptive_statistics_queue import AdaptiveStatisticsQueue

    regular = [row("atp", 1), row("wta", 2)]
    itf = row("itw", 55)
    itf.scheduled_at = itf.scheduled_at.replace(year=2025)
    queue = AdaptiveStatisticsQueue(
        [itf, *regular],
        verified_prior={
            "wta:2025:serve_return": {"api_requests": 100, "new_fields": 500, "full_serve_return_rows": 20},
            "wta:2026:serve_return": {"api_requests": 100, "new_fields": 3, "full_serve_return_rows": 0},
            "atp:2026:serve_return": {"api_requests": 100, "new_fields": 3, "full_serve_return_rows": 0},
        },
        priority_ids={id(itf)},
        tail_ids={id(itf)},
    )
    selected = []
    for match in queue:
        selected.append(match.match_id)
        queue.record(match, 1, {})
    assert set(selected[:2]) == {"atp", "wta"}
    assert selected[-1] == "itw"
    assert queue.summary()["observed_paid_requests"] == 3
    assert queue.summary()["remaining_rows"] == 0
