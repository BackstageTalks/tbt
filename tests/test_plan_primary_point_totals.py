from types import SimpleNamespace
from datetime import datetime, timezone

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
