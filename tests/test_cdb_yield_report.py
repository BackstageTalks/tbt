from collections import Counter
from datetime import date, datetime, timezone

import cdb_yield_report as report

DAY = date(2026, 12, 18)


def runs(**changed):
    return {**{workflow: Counter(success=1) for _, workflow in report.JOBS}, **changed}


def state(**rows):
    return {DAY.isoformat(): {"report": rows}}


NIGHTLY = state(**{"raptor:main": {"calls": 30, "candidates": 4, "stop": None},
                   "ash:main": {"calls": 30, "candidates": 900, "conflicts": 7, "stop": None},
                   "ash:K": {"calls": 0, "not_configured": 1, "stop": None}})
TDA = state(TDA={"calls": 5, "candidates": 0})


def test_gain_counts_only_verified_writes():
    fill = {"used_calls": 3000, "enriched": 2000, "persisted_new_values_by_field": {"a": 5, "b": 6},
            "statistics_data_value": {"new_quality_ready_rows": 2, "new_statistic_values": 999}}
    result = report.build(DAY, runs(), [fill, fill], [("Matchstat", {"added_stat_values": 40, "matched_rows": 9})],
                          [{"requests": 50, "keys": {"B": {"stop_reason": "run_cap_reached"}}}], NIGHTLY, TDA)
    table = result["providers"]
    assert (table["TennisAPI dopĺňanie"]["fields"], table["TennisAPI dopĺňanie"]["ready"]) == (22, 4)
    assert (table["Matchstat"]["calls"], table["Matchstat"]["fields"]) == (50, 40)
    assert table["API.SH"]["candidates"] == 900 and "fields" not in table["API.SH"]
    assert "0 (iba archív)" in report.render(result, set())
    assert result["problems"] == []


def test_missing_failing_and_stopped_jobs_are_problems():
    nightly = state(**{"raptor:main": {"calls": 0, "stop": None}, "ash:B": {"calls": 1, "stop": "HTTP_402"},
                       "ash:D": {"calls": 0, "stop": "payment_cooldown"}})
    result = report.build(DAY, runs(**{"data.yml": Counter(success=2, failure=10), "tda-cdb-audit.yml": Counter(),
                                       "matchstat-daily.yml": Counter(failure=1)}),
                          [], [], [{"keys": {"L": {"stop_reason": "transport_ReadTimeout"}}}], nightly, {})
    assert result["problems"] == sorted([
        "TennisAPI predikcie: väčšina behov zlyhala", "TDA: nebežal", "TDA: bez uloženého výsledku",
        "Matchstat: žiadny úspešný beh", "Matchstat L: transport_ReadTimeout", "ash:B: bez kreditu", "ash:D: bez kreditu", "Raptor: 0 volaní"])


def test_quota_day_bounds_and_signed_redirect_drops_the_token():
    assert [t.isoformat() for t in report.bounds(DAY)] == ["2026-12-17T22:09:00+00:00", "2026-12-18T22:09:00+00:00"]
    for clock, expected in ((datetime(2026, 12, 18, 22, 20), DAY), (datetime(2026, 12, 18, 22, 8), date(2026, 12, 17))):
        assert report.last_closed(clock.replace(tzinfo=timezone.utc)) == expected
    request = report.Request("https://api.github.com/x", headers={"Authorization": "Bearer secret"})
    moved = report._NoAuthRedirect().redirect_request(request, None, 302, "", {}, "https://storage.example/x")
    assert not moved.has_header("Authorization")


def test_admin_audit_matches_the_server_contract():
    from tbt.services.admin_quotas import check_audit
    nightly = state(**{"raptor:main": {"calls": 30, "stop": None}, "ash:B": {"calls": 1, "stop": "HTTP_402"},
                       "ash:K": {"calls": 0, "not_configured": 1}})
    tda = state(TDA={"calls": 3, "http_200": 3, "empty_responses": 1}, TDA_B={"calls": 0})
    raws = [{"requests": 60, "keys": {"primary": {"requests": 50}, "L": {"requests": 10}}}]
    result = report.build(DAY, runs(), [{"used_calls": 5, "persisted_new_values_by_field": {"a": 9}}],
                          [("Matchstat", {"added_stat_values": 40})], raws, nightly, tda)
    audit = report.admin_audit(result, [100, 65], raws, nightly, tda, datetime(2026, 12, 18, 22, 20, tzinfo=timezone.utc))
    check_audit(audit)
    pools = audit["pools"]
    assert set(pools) == {"pro", "matchstat", "matchstatL", "raptor", "ashB", "tdb", "tdbB"}
    assert (pools["pro"]["nonempty"], pools["pro"]["fields"]) == (65, 9)
    assert pools["matchstatL"]["shared_fields"] == 40 and pools["tdb"]["nonempty"] == 2
    assert pools["raptor"]["fields"] == 0 and pools["raptor"]["nonempty"] is None
