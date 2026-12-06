from types import SimpleNamespace
from collections import Counter
from datetime import datetime, timedelta, timezone

from pathlib import Path

import pytest

from scripts import plan_primary_point_totals as p


def match(i="42"):
    return SimpleNamespace(match_id=i, player1_id="1", player2_id="2", winner_id="1",
        player1_name="A", player2_name="B", status="finished",
        scheduled_at=datetime(2026,1,1,tzinfo=timezone.utc),tour="atp",
        tournament="Example ATP 250",tournament_level="ATP 250",
        provider_payload={"id":i,"_tbt_event_identity":{"event_id":i,"status":"finished","home":"1","away":"2"}},
        stats={"p1_aces":5,"p2_aces":2,"p1_double_faults":1,"p2_double_faults":3})


def test_queue_new_scope_excludes_duplicates_and_unverified_teams():
    now=datetime(2026,12,6,tzinfo=timezone.utc)
    selected=p.plan([match()],now)
    assert len(selected)==1 and selected[0][2]==p.FIELDS
    assert p.plan([match(),match()],now)==[]
    bad=match()
    bad.provider_payload["_tbt_event_identity"]["away"]="3"
    assert p.plan([bad],now)==[]


def test_native_parser_controls_and_only_nulls(monkeypatch):
    x=match()
    parsed={**x.stats,"p1_service_points_total":78,"p2_return_points_total":78,
            "p2_service_points_total":53,"p1_return_points_total":53}
    monkeypatch.setattr(p,"parse_statistics",lambda *a,**kw:parsed)
    x.stats["p1_return_points_total"]=53
    assert p.stage_one(x,("42",True),{"eventId":42})=={
        "p1_service_points_total":78,"p2_service_points_total":53,"p2_return_points_total":78}
    assert p.stage_one(x,("42",True),{"eventId":41})=={}
    x.stats["p1_return_points_total"]=54
    assert p.stage_one(x,("42",True),{"eventId": 42})=={}
    x.stats["p1_return_points_total"]=53
    parsed["p2_aces"]=77
    assert p.stage_one(x,("42",True),{"eventId": 42})=={}

def test_pilot_stops_after_six_misses_and_never_mutates_matches():
    now=datetime(2026,12,6,tzinfo=timezone.utc)

    class Client:
        attempts=0
        def get(self,url):
            self.attempts+=1
            assert url.startswith("https://tennisapi1.p.rapidapi.com/api/tennis/event/")
            return SimpleNamespace(status_code=204)
    matches=[match(str(i+100)) for i in range(10)]
    before=[dict(x.stats) for x in matches]
    staged,counts=p.collect(p.plan(matches,now),Client(),10,lambda:now,now.replace(minute=10))
    assert staged==[] and counts["provider_calls"]==6 and counts["no_gain_stop"]==1
    assert [x.stats for x in matches]==before

def test_conflicting_return_component_blocks_denominators(monkeypatch):
    x = match()
    parsed = {**x.stats, "p1_service_points_total": 78, "p2_return_points_total": 78,
              "p2_service_points_total": 53, "p1_return_points_total": 53,
              "p1_first_return_win": 10 / 30, "p2_second_return_win": 0.4}
    monkeypatch.setattr(p, "parse_statistics", lambda *a, **kw: parsed)
    for field in ("p1_first_return_win", "p2_second_return_win"):
        x.stats[field] = 0.9
        assert p.stage_one(x, ("42", True), {"eventId": 42}) == {}
        x.stats[field] = parsed[field]
    assert len(p.stage_one(x, ("42", True), {"eventId": 42})) == 4


def test_second_run_skips_six_known_misses_without_paying_for_them_again(monkeypatch):
    now = datetime(2026, 12, 6, 11, 45, tzinfo=timezone.utc)
    candidates = p.plan([match(str(i)) for i in range(100, 107)], now)
    archived = []
    successful = {"p1_return_points_total": 53}

    class Client:
        attempts = 0

        def get(self, url):
            self.attempts += 1
            event_id = url.split("/")[-2]
            status, outcome = (200, "data") if event_id == "106" else (204, "empty")
            archived.append(dict(workflow="pilot", job="verify-and-stage", provider="tennisapi1",
                endpoint="/api/tennis/event/{event}/statistics", event_id=event_id,
                cache_hit=False, status=status, outcome=outcome, attempted_at=now.isoformat()))
            return SimpleNamespace(status_code=status, json=lambda: {})

    class Archive:
        def initialize(self):
            self.days = []

        def load_day(self, day):
            self.days.append(day)
            return (archived[:] if day == "2026-12-05" else []), 1

    monkeypatch.setattr(p, "stage_one", lambda *a: successful)
    _, counts = p.collect(candidates, Client(), 7, lambda: now, now + timedelta(minutes=5))
    assert counts["provider_calls"] == 6 and counts["no_gain_stop"] == 1
    archived.extend([
        {**archived[0], "event_id": "106", "status": 429, "outcome": "http"},
        {**archived[0], "event_id": "107", "status": None, "outcome": "transport"},
        {**archived[0], "event_id": "108", "status": 200, "outcome": "invalid_json"},
        {**archived[0], "event_id": "109", "attempted_at": (now - timedelta(hours=25)).isoformat()},
        {**archived[0], "event_id": "110", "workflow": "Tennis data and predictions", "job": "pipeline"},
        {**archived[0], "event_id": "111", "cache_hit": True},
        {**archived[0], "event_id": "112", "endpoint": "/api/tennis/event/{event}/odds"},
    ])
    archive = Archive()
    attempted = p.recent_pilot_ids(archive, now + timedelta(minutes=1))
    assert attempted == {str(i) for i in range(100, 106)} | {"110"}
    assert archive.days == ["2026-12-04", "2026-12-05"]
    staged, counts = p.collect(candidates, Client(), 1, lambda: now, now + timedelta(minutes=5),
                               recently_attempted=attempted)
    assert staged == [{"match_id": "106", "stats": successful}]
    assert counts["provider_calls"] == 1 and counts["recent_verified_response_skipped"] == 6


def test_workflow_private_spool_runs_after_zero_stage_and_is_never_public():
    path = Path(__file__).resolve().parents[1] / ".github/workflows/tennisapi-point-totals-pilot.yml"
    workflow = path.read_text(encoding="utf-8")
    archive_step = workflow.split("- name: Archive and independently verify private TennisAPI usage")[1]
    assert '>> "$GITHUB_ENV"' in workflow
    assert "always()" in archive_step and "workflow_dispatch" in archive_step
    assert "refs/heads/main" in archive_step and "scripts/api_usage_report.py" in archive_step
    assert "continue-on-error" not in archive_step and "upload-artifact" not in workflow

def test_rejection_reason_distinguishes_missing_totals_and_canonical_conflicts(monkeypatch):
    x = match()
    reasons = Counter()
    monkeypatch.setattr(p, "parse_statistics", lambda *a, **kw: dict(x.stats))
    assert p.stage_one(x, ("42", True), {"eventId": 42}, reasons) == {}
    parsed = {**x.stats, "p1_service_points_total": 78, "p2_return_points_total": 78,
              "p2_service_points_total": 53, "p1_return_points_total": 53,
              "p1_first_return_win": 0.3}
    monkeypatch.setattr(p, "parse_statistics", lambda *a, **kw: parsed)
    x.stats["p1_first_return_win"] = 0.9
    assert p.stage_one(x, ("42", True), {"eventId": 42}, reasons) == {}
    assert p.stage_one(x, ("42", True), {"eventId": 99}, reasons) == {}
    assert reasons == {"missing_point_totals": 1, "canonical_control_conflict": 1,
                       "event_identity_mismatch": 1}


def test_prefer_distinct_tournaments_and_alternate_tours_in_pinned_year():
    rows = []
    for i, tour, tournament, year in [
        (100, "atp", "One", 2023), (101, "atp", "One", 2023),
        (102, "atp", "Two", 2023), (103, "wta", "Three", 2023),
        (104, "wta", "Four", 2023), (105, "wta", "Five", 2026),
    ]:
        m = match(str(i))
        m.tour, m.tournament = tour, tournament
        m.scheduled_at = m.scheduled_at.replace(year=year)
        rows.append((m, (str(i), True), p.FIELDS))
    assert [row[0].match_id for row in p.select_cohort(rows, 2023)] == ["100", "103", "102", "104", "101"]


def test_http_no_statistics_is_not_a_canonical_rejection():
    now=datetime(2026,12,6,tzinfo=timezone.utc)

    class Client:
        attempts = 0

        def get(self, url):
            self.attempts += 1
            if self.attempts == 1:
                return SimpleNamespace(status_code=204)
            return SimpleNamespace(status_code=200, json=lambda: {})

    staged, report = p.collect(p.plan([match("101"), match("102")], now), Client(), 2,
                               lambda: now, now + timedelta(minutes=5))
    assert not staged and report["provider_calls"] == 2
    assert report["sample_by_tour"] == {"atp_responses": 2}
    assert report["rejections"] == {"http_no_statistics": 1, "empty_json": 1}


def test_scale_keeps_productive_tour_after_six_misses_in_other_tour(monkeypatch):
    now = datetime(2026, 12, 6, 15, 30, tzinfo=timezone.utc)
    rows = []
    for i in range(130):
        m = match(str(1000 + i))
        m.tour = "atp" if i % 2 == 0 else "wta"
        rows.append((m, (str(1000 + i), True), p.FIELDS))

    class Client:
        attempts = 0

        def get(self, url):
            self.attempts += 1
            if int(url.split("/")[-2]) % 2 == 0:
                return SimpleNamespace(status_code=204)
            return SimpleNamespace(status_code=200, json=lambda: {})

    monkeypatch.setattr(p, "stage_one", lambda *a: {"p1_return_points_total": 55})
    staged, report = p.collect(rows, Client(), 96, lambda: now, now + timedelta(minutes=3))
    assert report["provider_calls"] == 71
    assert report["sample_by_tour"] == {
        "atp_responses": 6, "atp_no_gain_pause": 1, "wta_responses": 65, "wta_new_values": 65,
    }
    assert len(staged) == 65


def test_scale_cap_and_in_run_dedupe(monkeypatch):
    now = datetime(2026, 12, 6, 15, 30, tzinfo=timezone.utc)
    matches = [match(str(1000+i)) for i in range(104)]
    rows = p.plan(matches, now)
    rows = [rows[0], *rows]

    class Client:
        attempts = 0

        def get(self, _url):
            self.attempts += 1
            return SimpleNamespace(status_code=200, json=lambda: {})

    monkeypatch.setattr(p, "stage_one", lambda *a: {"p1_return_points_total": 55})
    staged, report = p.collect(rows, Client(), p.SCALE_LIMIT, lambda: now, now + timedelta(minutes=3))
    assert len(staged) == report["provider_calls"] == p.SCALE_LIMIT
    assert report["duplicate_candidate_skipped"] == 1
    with pytest.raises(ValueError, match="1..96"):
        p.collect(rows, Client(), p.SCALE_LIMIT + 1, lambda: now, now + timedelta(minutes=3))


def test_campaign_accounts_all_attempt_outcomes_and_reserves_unverified_run():
    now = datetime(2026, 12, 6, 15, 30, tzinfo=timezone.utc)
    workflow = "Primary TennisAPI"
    prior = dict(id=30, created_at="2026-12-06T15:05:00Z", run_attempt=1,
                 status="completed", conclusion="success")
    unknown = {**prior, "id": 31, "conclusion": "cancelled"}
    active = {**prior, "id": 32, "created_at": "2026-12-06T15:15:00Z",
              "status": "in_progress", "conclusion": None}
    listing = {"total_count": 3, "workflow_runs": [active, unknown, prior]}
    base = dict(workflow=workflow, job="verify-and-stage", provider="tennisapi1",
                endpoint=p.STATISTICS_ENDPOINT, cache_hit=False, run_id="30", run_attempt="1",
                attempted_at="2026-12-06T15:06:00+00:00")
    archive = [{**base, "outcome": "http"}, {**base, "outcome": "transport"},
               {**base, "outcome": "data", "cache_hit": True}]
    assert p.campaign_remaining(archive, listing, now, 32, workflow) == 902
    with pytest.raises(ValueError, match="Incomplete"):
        p.campaign_remaining(archive, {**listing, "total_count": 4}, now, 32, workflow)
    with pytest.raises(ValueError, match="outside verified"):
        p.campaign_remaining([*archive, {**base, "run_id": "11"}], listing, now, 32, workflow)
    with pytest.raises(ValueError, match="fresh run"):
        p.campaign_remaining(archive, listing, now, 33, workflow)


def test_campaign_deduplicates_its_own_known_responses_after_24_hours():
    now = datetime(2026, 12, 8, 15, 30, tzinfo=timezone.utc)
    own = dict(workflow="pilot", job="verify-and-stage", provider="tennisapi1",
               endpoint=p.STATISTICS_ENDPOINT, event_id="12", cache_hit=False, status=200,
               outcome="data", attempted_at="2026-12-06T15:15:00+00:00")
    archive = [own, {**own, "event_id": "13", "workflow": "Tennis data and predictions"},
               {**own, "event_id": "14", "outcome": "invalid_json"},
               {**own, "event_id": "15", "attempted_at": "2026-12-06T13:58:00+00:00"}]
    assert p._recent_statistics_ids(archive, now, campaign_workflow="pilot") == {"12"}

def test_scale_workflow_keeps_exact_baseline_in_same_verified_private_release():
    workflow = (Path(__file__).resolve().parents[1] /
                ".github/workflows/tennisapi-point-totals-pilot.yml").read_text(encoding="utf-8")
    staging = workflow.split("- name: Pin private snapshot and stage only verified NULL values")[1]
    staging = staging.split("- name: Archive and independently verify private TennisAPI usage")[0]
    publish = staging.index('gh release create "$tag"')
    download = staging.index('gh release download "$tag"')
    assert staging.count("gh release create") == 1
    assert staging.index('if [[ -s "$root/tennisapi-point-totals.json" ]]') < publish
    assert "MAX_REQUESTS > 24" in staging and "2023" in staging
    assert staging.index('repo=BackstageTalks/tbt-data') < publish
    assert staging.index('verify_primary_pilot_archive.py\n') < publish
    assert publish < staging.index('verify_primary_pilot_archive.py --release "$tag"') < download
    assert staging.index('release_assets+=("$baseline")') < publish
    assert '.year_digests' in staging and 'test("^[0-9a-f]{64}$")' in staging
    assert staging.count("sha256sum --check --status") == 2
    assert download < staging.index('cmp "$baseline" "$root/readback/history-2023.parquet"')
    assert 'sha256sum tennisapi-point-totals.json > SHA256SUMS' in staging
