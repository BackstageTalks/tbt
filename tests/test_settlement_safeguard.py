"""Synthetic exact-event replay; no real provider calls."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from pathlib import Path

import pytest

from tbt.errors import ProviderError
from tbt.providers.budget import RequestBudgetExceeded
from tbt.services import settlement_safeguard as s

NOW = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)


def row(key="123", age=40):
    scheduled = NOW - timedelta(hours=age)
    return {"event_id": key, "scheduled_at": scheduled.isoformat(),
            "issued_at": (scheduled - timedelta(hours=1)).isoformat(),
            "publication_status": "published", "tour": "ATP",
            "player1": {"id": "10"}, "player2": {"id": "20"},
            "result": None, "winner_id": "10"}


def completed(key="123", age=40):
    return SimpleNamespace(match_id=key, provider_payload={"id": key},
                           player1_id="10", player2_id="20", winner_id="10",
                           scheduled_at=NOW - timedelta(hours=age),
                           status="finished", is_completed=True, stats={})


class Provider:
    request_count = 0

    def __init__(self, *, exhausted=False, final=True):
        self.calls = []
        self.exhausted = exhausted
        self.final = final

    def _get(self, path, *, enrichment):
        assert enrichment
        if self.exhausted:
            raise RequestBudgetExceeded("shared budget")
        self.request_count += 1
        key = path.rsplit("/", 1)[-1]
        assert path == f"/api/tennis/event/{key}"
        self.calls.append(key)
        return {"event": {"id": key, "status": {"type": "finished" if self.final else "inprogress"},
                          "homeTeam": {"id": "10"}, "awayTeam": {"id": "20"}}}

    def normalize_match(self, raw, *, tour, historical):
        assert historical and tour == "atp"
        return completed(raw["id"])


def test_targeted_backfill_and_local_result():
    p = Provider()
    known = completed("456")
    e, reasons, report = s.collect(p, [row(), row(), row("456"), row("789", 36)], [known], NOW)
    assert p.calls == ["123"]
    assert report["eligible_events"] == 2
    assert report["attempted_events"] == 1
    assert report["verified_final_events"] == 2
    assert e["123"].winner_id == "10"
    assert e["456"] is not known
    assert len(s.settlement_history([known], e)) == 2
    print("synthetic: eligible=2 attempted=1 verified_final=2 local_reuse=1")


def test_cap_and_budget_fail_closed():
    p = Provider()
    rows = [row(str(i + 1000), 80) for i in range(205)]
    e, reasons, report = s.collect(p, rows, [], NOW)
    assert len(p.calls) == 200 and report["attempted_events"] == 200
    assert len(e) == 200 and list(reasons.reasons.values()).count("event_cap_reached") == 5
    p = Provider(exhausted=True)
    e, reasons, report = s.collect(p, rows, [], NOW)
    assert report["attempted_events"] == 0 and report["budget_stopped"]
    assert report["budget_refused"] == 1 and report["requests_used"] == 0
    assert not p.calls and not e and set(reasons.reasons.values()) == {"shared_budget_exhausted"}
    print("synthetic: cap=200/205, budget_exhausted=fail_closed")


def test_void_boundary_no_invented_result_and_idempotence():
    older, edge, younger, settled = row("1", 73), row("2", 72), row("3", 71), row("4", 90)
    settled["result"] = {"correct": True, "winner_id": "10"}
    original = deepcopy(settled)
    rows = [older, edge, younger, settled]
    _, reasons, _ = s.collect(Provider(final=False), rows, [], NOW)
    assert s.void_unresolved(rows, NOW, reasons, morning_refresh=True) == 2
    assert older["result"]["status"] == "void"
    assert older["result"]["reason"] == "void_unresolved"
    assert older["result"]["correct"] is None
    assert "winner_id" not in older["result"]
    assert younger["result"] is None and settled == original
    assert s.void_unresolved(rows, NOW, reasons, morning_refresh=True) == 0
    print("synthetic: void_unresolved=2, already_settled_untouched=1, repeat=0")


def test_publications_and_conflict():
    r = row(age=80)
    r["result"] = {"correct": True}
    pub = {"market": "aces", "issued_at": r["issued_at"], "publication_status": "published",
           "result": None, "excluded_reason": "projection_result_unavailable"}
    r["market_publications"] = [pub, {**pub, "market": "games", "issued_at": None}]
    p = Provider(final=False)
    _, reasons, _ = s.collect(p, [r], [], NOW)
    assert s.void_unresolved([r], NOW, reasons, morning_refresh=True) == 1
    assert pub["result"]["staked_units"] == 0
    assert "excluded_reason" not in pub
    assert r["market_publications"][1]["result"] is None
    bad = row()
    bad["player2"] = {"id": "30"}
    p = Provider()
    e, reasons, report = s.collect(p, [row(), bad], [], NOW)
    assert not e and not p.calls and reasons.reasons["123"] == "conflicting_identity_or_final_results"

def test_actual_engine_reconciliation_and_late_verified_result():
    from tbt.services.engine import reconcile_ledger
    from tbt.schemas import MatchRecord

    r = row(age=80)
    final = MatchRecord("synthetic", "atp", NOW - timedelta(hours=80),
                        "10", "Synthetic A", "20", "Synthetic B",
                        winner_id="10", status="finished", provider_payload={"id": "123"})
    p = Provider()
    evidence, reasons, _ = s.collect(p, [r], [final], NOW)
    resolved = reconcile_ledger([r], [], s.settlement_history([], evidence), NOW)
    assert resolved[0]["result"]["correct"] is True
    assert s.void_unresolved(resolved, NOW, reasons, morning_refresh=True) == 0
    assert not p.calls
    missing = deepcopy(r)
    _, failed, _ = s.collect(Provider(final=False), [missing], [], NOW)
    assert s.void_unresolved([missing], NOW, failed, morning_refresh=True) == 1
    later = NOW + timedelta(hours=2)
    corrected = reconcile_ledger([missing], [], [final], later)[0]["result"]
    assert corrected["correct"] is True
    assert corrected["winner_id"] == "10"
    assert "unresolved_reason" not in corrected and "reason" not in corrected
    assert corrected["settled_at"] == later.isoformat()


@pytest.mark.parametrize("reason", [
    "event_cap_reached", "shared_budget_exhausted", "settlement_backfill_deferred",
    "stored_final_result_or_market_stats_unavailable", "verified_final_result", "unknown",
])
def test_unattempted_or_successful_event_stays_pending_after_72h(reason):
    r = row(age=80)
    attempts = s.SettlementAttempts({"123": reason})
    assert s.void_unresolved([r], NOW, attempts, morning_refresh=True) == 0
    assert r["result"] is None


def test_cap_and_budget_real_flow_do_not_void_deferred():
    rows = [row("123", 80), row("456", 80)]
    p = Provider(final=False)
    _, reasons, report = s.collect(p, rows, [], NOW, limit=1)
    assert report["attempted_events"] == 1 and report["budget_refused"] == 0
    assert s.void_unresolved(rows, NOW, reasons, morning_refresh=True) == 1
    assert rows[0]["result"]["reason"] == "void_unresolved" and rows[1]["result"] is None
    rows = [row("123", 80), row("456", 80)]
    _, reasons, report = s.collect(Provider(exhausted=True), rows, [], NOW)
    assert report["attempted_events"] == 0 and report["budget_refused"] == 1
    assert s.void_unresolved(rows, NOW, reasons, morning_refresh=True) == 0
    assert all(r["result"] is None for r in rows)


def test_refusal_after_detail_counts_real_event_but_does_not_void():
    class StatsRefused(Provider):
        def event_statistics(self, key):
            raise RequestBudgetExceeded("shared budget")
    r = row(age=80)
    r["market_publications"] = [{
        "market": "aces", "issued_at": r["issued_at"],
        "publication_status": "published", "result": None,
    }]
    _, reasons, report = s.collect(StatsRefused(), [r], [], NOW)
    assert report["attempted_events"] == 1 and report["requests_used"] == 1
    assert report["budget_refused"] == 1
    assert s.void_unresolved([r], NOW, reasons, morning_refresh=True) == 0
    assert r["market_publications"][0]["result"] is None


def test_void_only_in_morning_and_target_window_starts_after_36h():
    r = row(age=80)
    _, reason, _ = s.collect(Provider(final=False), [r], [], NOW)
    assert s.void_unresolved([r], NOW, reason) == 0
    assert s.void_unresolved([r], NOW, reason, morning_refresh=False) == 0
    assert s.void_unresolved([r], NOW, reason, morning_refresh=True) == 1
    p = Provider()
    rows = [row("24", 24), row("36", 36), row("37", 37)]
    _, _, report = s.collect(p, rows, [], NOW)
    assert p.calls == ["37"] and report["eligible_events"] == 1
    pipeline = (Path(__file__).resolve().parents[1] / "scripts/pipeline.py").read_text()
    assert "if morning_refresh and settlement_backfill_attempts is not None:" in pipeline
    gate = pipeline.index('_optional_allowed("settlement_backfill")')
    lookup = pipeline.index("settlement_safeguard.collect(provider, prediction_ledger, matches, now)")
    strict = pipeline.index('_optional_allowed("settlement_statistics")')
    index = pipeline.index("ace_df_settlement_stats_report = _enrich_pending_ace_df_settlement_stats(")
    assert gate < lookup < strict < index  # whole-history index keeps the strict limit
    assert "_enrich_pending_ace_df_settlement_stats(\n                provider, recent_ledger, matches, now=now" in pipeline

@pytest.mark.parametrize("reason", [s.UNAVAILABLE, "conflicting_provider_final_result",
                                     "unverified_provider_event_id"])
def test_reason_alone_never_creates_failed_evidence(reason):
    r = row(age=80)
    assert s.void_unresolved([r], NOW, s.SettlementAttempts({"123": reason}),
                             morning_refresh=True) == 0
    assert r["result"] is None


@pytest.mark.parametrize("invalid", ["invalid_id", "conflict", "deferred"])
def test_preflight_leaves_72h_publications_pending(invalid):
    r = row("bad-id" if invalid == "invalid_id" else "123", age=80)
    rows = [r]
    if invalid == "conflict":
        other = deepcopy(r)
        other["player2"]["id"] = "33"
        rows += [other]

    class NoSend(Provider):
        def _get(self, path, *, enrichment):
            if invalid == "deferred":
                raise ProviderError("failed before an HTTP request")
            pytest.fail("unverified identity should not reach the provider")

    e, diag, report = s.collect(NoSend(), rows, [], NOW)
    assert not e and not diag.failures and report["requests_used"] == 0
    assert s.void_unresolved(rows, NOW, diag, morning_refresh=True) == 0
    assert all(r["result"] is None for r in rows)


def test_failed_transport_counts_against_cap_but_not_returned_events():
    class Transport(Provider):
        def _get(self, path, *, enrichment):
            self.request_count += 1
            self.calls.append(path)
            raise ProviderError("synthetic transport failure")

    rows = [row("123", 80), row("456", 80)]
    _, diag, report = s.collect(Transport(), rows, [], NOW, limit=1)
    assert report["attempted_events"] == 0 and report["contacted_events"] == 1
    assert diag.reasons["456"] == "event_cap_reached"
    assert s.void_unresolved(rows, NOW, diag, morning_refresh=True) == 1
    assert rows[1]["result"] is None


def _market(r, market, key):
    return {"market": market, "publication_key": key, "issued_at": r["issued_at"],
            "selection_id": "10", "publication_status": "published", "result": None}


@pytest.mark.parametrize("refused", [False, True])
def test_exact_statistics_lookup_after_actual_reconciliation(refused):
    from tbt.services.engine import reconcile_ledger
    from tbt.schemas import MatchRecord

    r = row(age=80)
    r["market_publications"] = [_market(r, "aces", "exact-aces")]
    final = MatchRecord("synthetic", "atp", NOW - timedelta(hours=80),
                        "10", "Synthetic A", "20", "Synthetic B",
                        winner_id="10", status="finished", provider_payload={"id": "123"})

    class Fixture(Provider):
        def normalize_match(self, raw, *, tour, historical):
            return deepcopy(final)

        def event_statistics(self, key):
            if refused:
                raise RequestBudgetExceeded("synthetic refusal")
            self.request_count += 1
            raise ProviderError("synthetic provider failure")

    evidence, diag, report = s.collect(Fixture(), [r], [], NOW)
    assert report["attempted_events"] == 1
    assert report["budget_refused"] == int(refused)
    future_publication = _market(r, "aces", "not-part-of-lookup")
    r["market_publications"].append(future_publication)
    result = reconcile_ledger([r], [], s.settlement_history([], evidence), NOW)
    assert result[0]["result"]["correct"] is True
    assert s.void_unresolved(result, NOW, diag, morning_refresh=True) == (0 if refused else 1)
    first, other = result[0]["market_publications"]
    assert other["result"] is None
    if refused:
        assert first["result"] is None
    else:
        assert first["result"]["reason"] == "void_unresolved"


def test_failed_detail_does_not_void_a_skipped_stats_lookup_with_local_final():
    class Fixture(Provider):
        def _get(self, path, *, enrichment):
            self.request_count += 1
            raise ProviderError("synthetic provider failure")

    r = row(age=80)
    r["market_publications"] = [_market(r, "aces", "exact-aces"), _market(r, "games", "exact-games")]
    _, diag, _ = s.collect(Fixture(), [r], [completed(age=80)], NOW)
    assert s.void_unresolved([r], NOW, diag, morning_refresh=True) == 1
    assert r["result"] is None and r["market_publications"][0]["result"] is None
    assert r["market_publications"][1]["result"]["status"] == "void"


def _winner_publication(r, section, *, frozen=True):
    pub = {"market": "match_winner", "section": section,
           "publication_status": "published", "issued_at": r["issued_at"],
           "publication_key": f"{section}:{r['event_id']}",
           "selection_id": "10", "result": None}
    if frozen:
        pub["issued_snapshot"] = {"schema": 1}
    r.setdefault("market_publications", []).append(pub)
    return r


def test_frozen_top_value_settlement_precedes_old_background_under_same_cap():
    stale = row("111", age=500)
    legacy = _winner_publication(row("112", age=490), "top_daily", frozen=False)
    value = _winner_publication(row("222", age=120), "value")
    top = _winner_publication(row("333", age=100), "top_daily")
    provider = Provider()
    evidence, diag, report = s.collect(provider, [stale, legacy, top, value], [], NOW, limit=2)
    assert sorted(provider.calls) == ["222", "333"]  # the day decides who starts
    assert report["requests_used"] == 2
    assert set(evidence) == {"222", "333"}
    assert diag.reasons["111"] == "event_cap_reached"
    assert diag.reasons["112"] == "event_cap_reached"
    assert s.void_unresolved([stale, legacy], NOW, diag, morning_refresh=True) == 0


def test_priority_survives_duplicate_row_without_bypassing_identity_guard():
    stale = row("111", age=500)
    issued = _winner_publication(row("222", age=120), "top_daily")
    provider = Provider()
    s.collect(provider, [stale, row("222", 120), issued], [], NOW, limit=1)
    assert provider.calls == ["222"]
    conflicting = row("222", 120)
    conflicting["player2"] = {"id": "30"}
    provider = Provider()
    _, diag, _ = s.collect(provider, [stale, conflicting, issued], [], NOW, limit=1)
    assert provider.calls == ["111"]
    assert diag.reasons["222"] == "conflicting_identity_or_final_results"


def test_other_frozen_offer_is_ahead_of_legacy_and_budget_skip_stays_pending():
    legacy = row("111", age=500)
    locks = _winner_publication(row("222", age=110), "prime")
    top = _winner_publication(row("333", age=100), "top_daily")
    provider = Provider()
    evidence, diag, _ = s.collect(provider, [legacy, locks, top], [], NOW, limit=1)
    assert provider.calls == ["333"]
    assert diag.reasons["222"] == "event_cap_reached"
    assert s.void_unresolved([legacy, locks], NOW, diag, morning_refresh=True) == 0
    assert locks["market_publications"][0]["result"] is None
    provider = Provider()
    evidence, _, _ = s.collect(provider, [legacy, locks], [], NOW, limit=1)
    assert provider.calls == ["222"]
    assert set(evidence) == {"222"}


def test_statistical_offer_passes_older_background_without_relaxing_evidence():
    legacy = row("111", age=500)
    r = row("222", age=110)
    pub = _market(r, "aces", "aces:222")
    pub.update(section="ace", issued_snapshot={"schema": 1})
    r["market_publications"] = [pub]
    provider = Provider(exhausted=True)
    evidence, diag, report = s.collect(provider, [legacy, r], [], NOW, limit=1)
    assert not evidence and not provider.calls and report["budget_refused"] == 1
    assert s.void_unresolved([legacy, r], NOW, diag, morning_refresh=True) == 0
    assert pub["result"] is None

    class WithStats(Provider):
        def event_statistics(self, key):
            self.request_count += 1
            return {}
    provider = WithStats()
    s.collect(provider, [legacy, r], [], NOW, limit=1)
    assert provider.calls == ["222"]


class Slow(Provider):
    """Every call takes 70 s; `dead` events never return a result."""

    def __init__(self, clock, dead=True):
        super().__init__()
        self.clock, self.dead = clock, dead

    def _get(self, path, *, enrichment):
        self.clock[0] += 70
        if self.dead:
            self.request_count += 1
            self.calls.append(path.rsplit("/", 1)[-1])
            raise ProviderError("no result")
        return super()._get(path, enrichment=enrichment)


@pytest.fixture
def clock(monkeypatch):
    value = [0.0]
    monkeypatch.setattr(s.time, "monotonic", lambda: value[0])
    return value


@pytest.mark.parametrize("limit, per_day", [(2, 2), (200, 3)])
def test_events_without_a_result_do_not_block_the_rest(clock, limit, per_day):
    # Cut by the event cap and, second case, only by the time limit.
    rows = [row(str(i + 1000), 500 - i) for i in range(10)]
    top = _winner_publication(row("9", age=100), "top_daily")
    seen = set()
    for day in range(30):
        provider = Slow(clock)
        s.collect(provider, [*rows, top], [], NOW + timedelta(days=day), limit=limit)
        assert provider.calls[0] == "9" and len(provider.calls) == per_day
        seen.update(provider.calls)
    assert seen == {"9", *(r["event_id"] for r in rows)}


def test_slow_provider_stops_at_the_time_limit(clock):
    rows = [row(str(i + 1000), 80) for i in range(10)]
    provider = Slow(clock, dead=False)
    evidence, diag, report = s.collect(provider, rows, [], NOW)
    assert len(provider.calls) == len(evidence) == 3 and report["time_stopped"] is True
    assert list(diag.reasons.values()).count("time_limit_reached") == 7
    assert not diag.failures and s.void_unresolved(rows, NOW, diag, morning_refresh=True) == 0


def test_statistics_do_not_start_after_the_time_limit(clock):
    r = row(age=80)
    r["market_publications"] = [_market(r, "aces", "aces:123")]
    provider = Slow(clock, dead=False)  # has no event_statistics: a call would fail
    _, diag, report = s.collect(provider, [r], [], NOW, max_seconds=60)
    assert report["time_stopped"] is True and diag.reasons == {"123": "time_limit_reached"}
    assert not diag.failures


def test_rate_limit_ends_the_lookup_without_waiting(monkeypatch):
    import httpx
    from tbt.config import Settings
    from tbt.providers import rapidapi

    waits = []
    monkeypatch.setattr(rapidapi.time, "sleep", waits.append)
    provider = rapidapi.RapidTennisClient(Settings(rapidapi_key="synthetic"), request_budget=lambda *a, **k: None)
    provider.client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(429, headers={"Retry-After": "3600"})))
    provider.retry_attempts = 3
    rows = [row(str(i + 1000), 80) for i in range(4)]
    _, diag, report = s.collect(provider, rows, [], NOW)
    assert report["rate_limited"] is True and report["requests_used"] == 1
    assert set(diag.reasons.values()) == {"provider_rate_limited"} and not diag.failures
    assert provider.retry_attempts == 3 and sum(waits) < 5


def test_automatic_void_is_off_until_repeated_checks_exist():
    assert s.AUTO_VOID is False


class Status(Provider):
    def __init__(self, state, home="10", error=None):
        super().__init__()
        self.state, self.home, self.error = state, home, error

    def _get(self, path, *, enrichment):
        self.request_count += 1
        if self.error:
            raise ProviderError(self.error)
        return {"event": {"id": path.rsplit("/", 1)[-1], "status": {"type": self.state},
                          "homeTeam": {"id": self.home}, "awayTeam": {"id": "20"}}}


def test_only_a_confirmed_cancellation_is_void_while_automatic_void_is_off():
    r = _winner_publication(row(age=80), "top_daily")
    _, diag, report = s.collect(Status("canceled"), [r], [], NOW)
    assert diag.reasons == {"123": "provider_cancelled"} and not diag.failures
    assert report["why_unresolved"] == {"issued": {"cancelled": 1}, "background": {}}
    assert s.void_cancelled([r], NOW, diag) == 0  # morning run only
    assert s.void_cancelled([r], NOW, diag, morning_refresh=True) == 2
    pub = r["market_publications"][0]["result"]
    assert pub["status"] == "void" and pub["reason"] == "cancelled" and pub["correct"] is None
    assert pub["staked_units"] == pub["profit_units"] == 0.0
    assert s.void_cancelled([r], NOW, diag, morning_refresh=True) == 0


@pytest.mark.parametrize("provider, reason", [
    (Status("notstarted"), "status_notstarted"),
    (Status("postponed"), "status_postponed"),
    (Status(None), "status_missing"),
    (Status("canceled", home="99"), "provider_player_identity_mismatch"),
    (Status("", error="RapidAPI HTTP 404 for /secret/path: body"), "http_404"),
    (Status("<b>Private text 123"), "status_bprivatetext"),
])
def test_other_failures_stay_pending_with_a_plain_reason(provider, reason):
    r = row(age=80)
    _, diag, report = s.collect(provider, [r], [], NOW)
    assert report["why_unresolved"]["background"] == {reason: 1}
    assert not diag.cancelled and s.void_cancelled([r], NOW, diag, morning_refresh=True) == 0
    assert r["result"] is None


def test_stored_result_wins_over_a_cancelled_listing():
    r = row(age=80)
    r["market_publications"] = [_market(r, "sets", "sets:123")]  # score missing: provider is asked
    evidence, diag, _ = s.collect(Status("canceled"), [r], [completed(age=80)], NOW)
    assert evidence["123"].winner_id == "10" and not diag.cancelled


def test_later_real_result_replaces_a_cancelled_void():
    from tbt.services.engine import reconcile_ledger
    from tbt.schemas import MatchRecord
    r = row(age=80)
    _, diag, _ = s.collect(Status("canceled"), [r], [], NOW)
    assert s.void_cancelled([r], NOW, diag, morning_refresh=True) == 1
    match = MatchRecord(match_id="m1", tour="ATP", scheduled_at=NOW - timedelta(hours=80), player1_id="10",
                        player1_name="A", player2_id="20", player2_name="B", winner_id="10",
                        status="finished", provider_payload={"id": "123"})
    result = reconcile_ledger([r], [], [match], now=NOW)[0]["result"]
    assert result["correct"] is True and result.get("status") != "void"


def test_cancelled_pick_stays_in_public_results_as_void():
    from tbt.services.engine import serving_feed
    from tbt.services.feed import sanitize_public_results
    r = _winner_publication(row(age=80), "top_daily")
    r["player1"]["name"], r["player2"]["name"] = "A", "B"
    r.update(confidence=.7, original_scheduled_at=r["scheduled_at"])
    _, diag, _ = s.collect(Status("canceled"), [r], [], NOW)
    assert s.void_cancelled([r], NOW, diag, morning_refresh=True) == 2
    feed = serving_feed([r], SimpleNamespace(version="fixture"), [], {}, [], NOW)
    assert [x["event_id"] for x in feed["results"]] == ["123"]
    assert sanitize_public_results(feed) == 0 and len(feed["results"]) == 1
    assert feed["results"][0]["result"]["status"] == "void"
    for broken in ({"correct": True}, {"reason": "void_unresolved"}, {"status": None}):
        bad = {**r, "result": {**r["result"], **broken}}
        assert sanitize_public_results({"results": [bad]}) == 1


def test_cancelled_publication_without_an_issued_winner_stays_visible():
    from tbt.services.engine import serving_feed
    from tbt.services.feed import sanitize_public_results
    r = row(age=80)
    r["player1"]["name"], r["player2"]["name"] = "A", "B"
    r["market_publications"] = [{**_market(r, "sets", "sets:123"), "section": "sets"}]
    r["issued_at"] = None
    _, diag, _ = s.collect(Status("canceled"), [r], [], NOW)
    assert s.void_cancelled([r], NOW, diag, morning_refresh=True) == 1
    assert r["issued_at"] is None and r["result"]["reason"] == "cancelled"
    assert "staked_units" not in r["result"]
    feed = serving_feed([r], SimpleNamespace(version="fixture"), [], {}, [], NOW)
    assert sanitize_public_results(feed) == 0 and len(feed["results"]) == 1
    assert [p["market"] for p in feed["results"][0]["market_publications"]] == ["sets"]


def test_settled_ledger_result_wins_over_a_cancelled_listing():
    r = row(age=80)
    r["result"] = {"winner_id": "10", "correct": True}
    r["market_publications"] = [_market(r, "aces", "aces:123")]
    _, diag, report = s.collect(Status("canceled"), [r], [], NOW)
    assert not diag.cancelled and report["why_unresolved"]["background"] == {"cancelled": 1}
    # The same holds for a second row of the event when only one of them is settled.
    pending = {**row(age=80), "market_publications": [_market(r, "aces", "aces:123")]}
    _, diag, _ = s.collect(Status("canceled"), [pending], [], NOW)
    assert diag.cancelled and s.void_cancelled([r], NOW, diag, morning_refresh=True) == 0
    assert r["market_publications"][0]["result"] is None and r["result"]["correct"] is True
