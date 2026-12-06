from types import SimpleNamespace
from datetime import datetime, timedelta, timezone

from pathlib import Path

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
    assert p.stage_one(x,("42",True),{})=={}
    x.stats["p1_return_points_total"]=53
    parsed["p2_aces"]=77
    assert p.stage_one(x,("42",True),{})=={}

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
        assert p.stage_one(x, ("42", True), {}) == {}
        x.stats[field] = parsed[field]
    assert len(p.stage_one(x, ("42", True), {})) == 4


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
    ])
    archive = Archive()
    attempted = p.recent_pilot_ids(archive, now + timedelta(minutes=1), "pilot")
    assert attempted == {str(i) for i in range(100, 106)}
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
