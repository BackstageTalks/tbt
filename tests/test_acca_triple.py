from copy import deepcopy
from dataclasses import replace
from datetime import timedelta

from test_winner_waves import BASE, NOW, DAY, fixture
from winner_price_waves import book_pairs, price_row
from tbt.services import acca_triple as a


def slate(prices=(1.20,1.35,1.28),book="one"):
    rows,pairs=[],{}
    for i,odd in enumerate(prices):
        event=str(i); row=fixture(event,model=.80-i*.02)
        row["player1"]["id"]="x"+event
        row["player2"]["id"]="y"+event
        row["winner_id"]="x"+event
        pair=replace(BASE,event=event,players=("x"+event,"y"+event),prices=(odd,4.0),book=book)
        rows.append(row);pairs[event]=[pair]
    return rows,pairs


def catalog(prices=(1.20,1.35,1.28)):
    rows,pairs=slate(prices)
    return rows,a.eligible_legs(rows,pairs,day=DAY,now=NOW,price_row=price_row)


def test_bounds_one_book_and_highest_product():
    rows,cat=catalog()
    ticket=a.choose_ticket(cat,day=DAY,now=NOW,added=False)
    assert ticket and len(ticket["legs"])==3
    assert {leg["odds"] for leg in ticket["legs"]}=={1.20,1.35,1.28}
    for bad in ((1.19,1.35,1.28),(1.2,1.36,1.28)):
        _,c=catalog(bad)
        assert not a.choose_ticket(c,day=DAY,now=NOW,added=False)
    variant={k:{**v,"odds":min(1.35,v["odds"]+.02),"bookmaker":"two"} for k,v in cat["one"].items()}
    assert a.choose_ticket({**cat,"two":variant},day=DAY,now=NOW,added=False)["bookmaker"]=="two"
    split={k:{k:v} for k,v in cat["one"].items()}
    assert not a.choose_ticket(split,day=DAY,now=NOW,added=False)
    assert a.only_common_book_block(split)


def test_duplicate_player_and_two_legs_fail_closed():
    _,cat=catalog()
    legs=cat["one"]
    legs["1"]["players"][0]=legs["0"]["players"][0]
    assert not a.choose_ticket(cat,day=DAY,now=NOW,added=False)
    legs.pop("2")
    assert not a.choose_ticket(cat,day=DAY,now=NOW,added=False)


def test_immutable_ticket_independent_settlement(monkeypatch):
    monkeypatch.delenv(a.ENV,raising=False);assert not a.enabled()
    rows,cat=catalog()
    state=a.update(a.empty_state(),cat,[],day=DAY,now=NOW,morning=True)
    visible=a.display(state,DAY,NOW)
    ticket=visible["ticket"]
    assert ticket["status"]=="pending_confirmation" and not ticket["issued_at"]
    assert "private_doubles" not in visible and len(state["private_doubles"])==1
    state=a.confirm(state,ticket,now=NOW+timedelta(minutes=1))
    before=deepcopy(state["tickets"][0])
    state=a.update(state,{},[],day=DAY,now=NOW+timedelta(minutes=5),morning=False)
    assert state["tickets"]==[before]
    assert a.confirm(state,ticket,now=NOW+timedelta(minutes=6))==state
    outcomes={r["event_id"]:{**r,"result":{"winner_id":r["winner_id"],"correct":True,
                                           "scheduled_at":r["scheduled_at"]}} for r in rows}
    assert a.settle(before,{k:v for k,v in outcomes.items() if k=="0"},NOW)==before
    void=deepcopy(outcomes); void["1"]["result"]={"status":"void","scheduled_at":rows[1]["scheduled_at"]}
    won=a.settle(before,void,NOW)
    assert won["result"]["status"]=="won"
    expected=1.20*1.28-1
    assert abs(won["result"]["profit_units"]-expected)<1e-10
    lost=deepcopy(outcomes["0"]);lost["result"]["winner_id"]="y0";lost["result"]["correct"]=False
    assert a.settle(before,{"0":lost},NOW)["result"]["profit_units"]==-1
    for item in void.values():item["result"]={"status":"void","scheduled_at":item["scheduled_at"]}
    assert a.settle(before,void,NOW)["result"]["status"]=="void"
    assert a.settle(won,{},NOW)==won


def test_late_price_flag_and_wrong_contract_and_late_confirmation():
    _,cat=catalog()
    state=a.update(a.empty_state(),cat,[],day=DAY,now=NOW,morning=False)
    ticket=state["tickets"][0]
    assert ticket["added"] is True
    broken=deepcopy(ticket);broken["legs"][0]["odds"]+=.01
    import pytest
    with pytest.raises(ValueError): a.confirm(state,broken,now=NOW)
    expired=a.confirm(state,ticket,now=NOW+timedelta(hours=12))
    assert expired["tickets"][0]["status"]=="expired_unpublished"
    assert a.display(expired,DAY,NOW+timedelta(hours=12))["ticket"] is None


def test_admin_only_never_in_member_count():
    from test_server_entitlements import feed
    from tbt.services.entitlements import filter_feed_for_access
    _,cat=catalog()
    payload=feed()
    payload[a.KEY]=a.display(a.update(a.empty_state(),cat,[],day=DAY,now=NOW,morning=True),DAY,NOW)
    for plan in ("rookie","pro","elite","legend","goat"):
        scoped,manifest=filter_feed_for_access(payload,{"plan":plan,"status":"active"})
        clean,prior=filter_feed_for_access(feed(),{"plan":plan,"status":"active"})
        assert a.KEY not in scoped and scoped==clean
        assert manifest["member_daily_pick_count"]==prior["member_daily_pick_count"]
    admin,_=filter_feed_for_access(payload,{"role":"admin","is_admin":True,"status":"active"})
    assert admin[a.KEY]==payload[a.KEY]


def test_opaque_primary_source_is_not_bookmaker_identity():
    rows,pairs=slate(book="primary:opaque")
    assert a.eligible_legs(rows,pairs,day=DAY,now=NOW,price_row=price_row)=={}


def test_a_median_is_never_a_ticket_book():
    """Three medians are fair prices, but no bookmaker sells that ticket."""
    rows,pairs=slate(book="median")
    pairs={k:[replace(v[0],consensus=True)] for k,v in pairs.items()}
    cat=a.eligible_legs(rows,pairs,day=DAY,now=NOW,price_row=price_row)
    assert "median" not in cat
    ticket=a.choose_ticket(cat,day=DAY,now=NOW,added=False)
    assert ticket is None or ticket["bookmaker"]!="median"


def test_ticket_needs_no_price_wave_switch(monkeypatch):
    """ACCA alone must work: the two waves would also change LOCKS for members."""
    monkeypatch.delenv("TBT_BLEND_TWO_WAVE", raising=False)
    monkeypatch.setenv("TBT_ACCA_TRIPLE", "true")
    rows,_=slate()
    before=deepcopy(rows)
    named={}
    for row,odd in zip(rows,(1.20,1.35,1.28)):
        event=str(row["event_id"])
        named[event]=[{"players":[row["player1"]["id"],row["player2"]["id"]],"prices":[odd,4.0],"book":"two",
                       "provider_event":"s"+event,"scheduled_at":row["scheduled_at"],
                       "captured_at":BASE.captured.isoformat(),"price_at":BASE.captured.isoformat()}]
    pairs=book_pairs(rows,[],named,now=NOW,day=DAY)
    ticket=a.choose_ticket(a.eligible_legs(rows,pairs,day=DAY,now=NOW,price_row=price_row),day=DAY,now=NOW,added=False)
    assert ticket["bookmaker"]=="two" and len(ticket["legs"])==3
    assert rows==before


def test_the_publishing_job_knows_the_switch():
    """Without it a shown ticket would never get its issue time, nor a result."""
    from pathlib import Path
    import yaml
    jobs=yaml.safe_load((Path(__file__).parents[1]/".github/workflows/data.yml").read_text())["jobs"]
    for name in ("pipeline","deploy"):
        assert "vars.TBT_ACCA_TRIPLE == 'true'" in jobs[name]["env"]["TBT_ACCA_TRIPLE"]
