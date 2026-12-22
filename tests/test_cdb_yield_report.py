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


def _workflow_boundary(monkeypatch, initial=None):
    """Test the workflow's CLI entry with hermetic GitHub and Admin endpoints."""
    from copy import deepcopy
    from types import SimpleNamespace
    now = datetime(2026, 12, 19, 4, 23, tzinfo=timezone.utc)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    capsule = SimpleNamespace(archive=initial, posts=[], reads=[], receipt_conflict=False, rejected=False,
                              rev=0, private=True)

    def fake_api(path, token, *, body=None):
        assert token == "TBT_DATA_GH_TOKEN"
        if path == report.DATA and body is None:
            return dict(private=capsule.private)
        if path != report.archive_path(DAY) or capsule.archive is None and body is None:
            raise report.HTTPError(path, 404, "missing", None, None)
        if body is None:
            content = report.base64.b64encode(report.json.dumps(capsule.archive).encode()).decode()
            return dict(content=content, sha=str(capsule.rev))
        assert body.get("sha") == (None if capsule.archive is None else str(capsule.rev))
        document = report.json.loads(report.base64.b64decode(body["content"]))
        if capsule.receipt_conflict and (document.get("admin_delivery") or {}).get("accepted_at"):
            raise report.HTTPError(path, 409, "conflict", None, None)
        capsule.rev += 1
        capsule.archive = document
        return {"content": {"sha": str(capsule.rev)}}

    def fake_publish(audit):
        assert capsule.archive["admin_delivery"]["audit"] == audit
        capsule.posts.append(deepcopy(audit))
        if capsule.rejected:
            raise report.HTTPError("admin", 503, "not available", None, None)

    def fake_state(name):
        capsule.reads.append(name)
        return SimpleNamespace(data={"days": NIGHTLY if name == "nightly" else TDA})

    def run(*args):
        import sys
        monkeypatch.setattr(sys, "argv", ["cdb_yield_report.py", *args])
        report.main()

    monkeypatch.setattr(report, "datetime", Clock)
    monkeypatch.setattr(report, "api", fake_api)
    monkeypatch.setattr(report, "publish", fake_publish)
    monkeypatch.setattr(report, "State", fake_state)
    monkeypatch.setattr(report, "day_releases", lambda day: [])
    monkeypatch.setattr(report, "day_runs", lambda day: runs())
    monkeypatch.setattr(report, "usage", lambda day: [13, 9])
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    capsule.run = run
    return capsule


def test_fallback_replays_exact_archived_payload_and_records_receipt(monkeypatch, capsys):
    import pytest
    app = _workflow_boundary(monkeypatch)
    app.rejected = True
    with pytest.raises(SystemExit) as failure:
        app.run()
    assert failure.value.code == 1
    assert report.ADMIN_ERROR in capsys.readouterr().out
    assert app.archive["problems"] == []
    assert "accepted_at" not in app.archive["admin_delivery"]
    assert app.reads == ["nightly", "tda"]
    app.rejected = False
    app.run("--if-missing")
    assert app.posts[0] == app.posts[1]
    assert app.reads == ["nightly", "tda"]
    assert app.archive["admin_delivery"]["accepted_at"] > 0
    app.run("--if-missing")
    assert len(app.posts) == 2


def test_receipt_conflict_and_corrupt_payload_do_not_rebuild_or_resend_wrong_bytes(monkeypatch):
    import pytest
    app = _workflow_boundary(monkeypatch)
    app.receipt_conflict = True
    with pytest.raises(SystemExit):
        app.run()
    assert "accepted_at" not in app.archive["admin_delivery"]
    app.archive["admin_delivery"]["audit"]["pools"]["pro"]["calls"] += 1
    with pytest.raises(SystemExit):
        app.run("--if-missing")
    assert len(app.posts) == 1
    assert app.reads == ["nightly", "tda"]


def test_no_archive_remains_read_only_even_with_fallback_argument(monkeypatch):
    app = _workflow_boundary(monkeypatch)
    app.run("--no-archive", "--if-missing")
    assert app.archive is None and not app.posts



def test_fallback_refuses_to_publish_from_an_archive_that_is_not_private(monkeypatch):
    import pytest
    app = _workflow_boundary(monkeypatch)
    app.private = False
    with pytest.raises(RuntimeError, match="must be private"):
        app.run("--if-missing")
    assert app.archive is None and not app.posts and not app.reads


def test_fallback_upgrades_legacy_archive_once(monkeypatch):
    original = report.build(DAY, runs(), [], [], [], NIGHTLY, TDA)
    app = _workflow_boundary(monkeypatch, initial=original)
    app.run("--if-missing")
    assert app.reads == ["nightly", "tda"]
    assert len(app.posts) == 1
    assert app.archive["admin_delivery"]["accepted_at"] > 0
    app.run("--if-missing")
    assert len(app.posts) == 1


def test_failed_preparation_keeps_the_last_good_archive_and_its_receipt(monkeypatch, capsys):
    import pytest
    from copy import deepcopy
    app = _workflow_boundary(monkeypatch)
    app.run()
    good, rev = deepcopy(app.archive), app.rev
    assert good["admin_delivery"]["accepted_at"] > 0

    def broken(*args):
        raise ValueError("bad counts")
    monkeypatch.setattr(report, "admin_audit", broken)
    with pytest.raises(SystemExit):
        app.run()
    assert report.ADMIN_ERROR in capsys.readouterr().out
    assert (app.archive, app.rev, len(app.posts)) == (good, rev, 1)


def test_latest_published_fill_sets_daily_stop_even_when_clean(monkeypatch):
    earlier = {"id": 8, "published_at": "2026-12-18T19:00:00Z",
               "tag_name": "blinq-cdb-fill-auto-earlier"}
    evening = {"id": 7, "published_at": "2026-12-18T21:05:00Z",
               "tag_name": "blinq-cdb-fill-auto-evening"}
    for releases, expected in [([evening, earlier], "itf_limit"), ([earlier, evening], "itf_limit"),
                                ([evening, earlier], None)]:
        app = _workflow_boundary(monkeypatch)
        monkeypatch.setattr(report, "day_releases", lambda day: releases)
        monkeypatch.setattr(report, "asset", lambda release, name: {
            "used_calls": 87 if release == evening else 100,
            "budget_stop_reason": expected if release == evening else "Per-run request limit exhausted",
        })
        app.run()
        row = app.archive["providers"]["TennisAPI dopĺňanie"]
        assert row["stop"] == expected
        assert row["calls"] == 187
        assert "_release_order" not in row


def test_itf_skip_is_not_reported_as_global_stop():
    row = {"itf_daily_limit_reached": 1, "budget_denial": {"reason": "itf_daily_limit"}}
    assert report.fill_gain([row])["stop"] == "itf_daily_limit (ITF only)"
    assert report.fill_gain([row, {}])["stop"] is None
