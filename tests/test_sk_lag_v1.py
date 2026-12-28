from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import pytest
from scripts.sk_lag_v1 import evaluate, settle, private_path, publish_private, evaluate_archives
NOW=datetime(2026,12,28,12,tzinfo=timezone.utc)
START=NOW+timedelta(hours=2)

def card(event="native",tour="ATP"):
    return {"event_id":event,"scheduled_at":START.isoformat(),"tour":tour,
            "player1":{"id":"a","name":"Synthetic Alpha"},
            "player2":{"id":"b","name":"Synthetic Beta"}}

def pair(book, at, *, foreign=True, selected=1.6, other=2.4, flip=False, event=None):
    names=["Synthetic Alpha","Synthetic Beta"]
    if flip:names.reverse()
    basis={"provider":"propline" if foreign else "pulse_sk","event_id":event or ("f1" if foreign else "sk1"),
           "bookmaker":book,"market":"h2h" if foreign else "MATCH_RESULT","line":None,
           "home":names[0],"away":names[1],"requested_at":at-timedelta(seconds=1),"captured_at":at,
           "completed_at":at,"scheduled_at":START,"archive_source":"hourly" if foreign else "pulse"}
    sides=names if foreign else ["HOME","AWAY"]
    odds=[selected,other] if not flip else [other,selected]
    return [{**basis,"selection":side,"odds":odds[i]} for i,side in enumerate(sides)]

def frame(at, *, available=None, books=("pinnacle","bet365","unibet"), selected=1.6, other=2.4):
    return {"captured_at":at,"available_at":available or at,
            "pairs":[pair(book,at,selected=selected,other=other,flip=i%2==1) for i,book in enumerate(books)]}

def run(*,cards=None,pulses=None,frames=None,prior=()):
    return evaluate(cards if cards is not None else [card()],
                    pulses if pulses is not None else [pair("Niké",NOW,foreign=False,selected=1.8,other=2.1)],
                    frames if frames is not None else [frame(NOW-timedelta(minutes=2))],
                    decision=NOW,previous=prior)

def test_signal_exact_reverse_and_no_data_mutation():
    c=[card()]
    rows,stats=run(cards=c)
    assert len(rows)==stats["primary"]==1
    assert rows[0]["foreign_chance"]==pytest.approx(.6)
    assert rows[0]["selection_id"]=="a"
    assert rows[0]["price"]==1.8
    assert rows[0]["shadow_only"] is True
    assert "odds" not in c[0]
    assert run(prior=rows)[0]==[]

def test_rules_reject_stale_future_unavailable_unknown_book_short_price_or_low_edge():
    for frames in ([frame(NOW-timedelta(minutes=16))],[frame(NOW+timedelta(seconds=1))],
                   [frame(NOW-timedelta(minutes=2),available=NOW+timedelta(seconds=1))],
                   [frame(NOW-timedelta(minutes=2),books=("pinnacle","bet365","fortuna-sk"))],
                   [frame(NOW-timedelta(minutes=2),selected=1.95,other=1.96)]):
        assert run(frames=frames)[0]==[]
    for chosen in (1.49,1.60):  # below odds floor / below required 2% edge
        assert run(pulses=[pair("Niké",NOW,foreign=False,selected=chosen,other=2.1)])[0]==[]

def test_duplicates_conflicting_identity_late_kickoff_and_first_signal():
    assert run(cards=[card(),card("duplicate")])[0]==[]
    c=card();c["runtime_match_started"]=True
    assert run(cards=[c])[0]==[]
    q=pair("Niké",NOW,foreign=False,selected=1.8,other=2.1)
    assert run(pulses=[q,q])[0]==[]
    earliest=pair("Niké",NOW-timedelta(minutes=1),foreign=False,selected=1.8,other=2.1)
    later=pair("Tipsport",NOW,foreign=False,selected=2.0,other=1.9)
    rows,_=run(pulses=[later,earliest])
    assert len(rows)==1 and rows[0]["bookmaker"]=="nike-sk"

def test_itf_kept_separate_and_movement_requires_same_books():
    older=frame(NOW-timedelta(hours=5),selected=1.8,other=2.2)
    recent=frame(NOW-timedelta(minutes=2))
    rows,stats=run(cards=[card(tour="ITF")],frames=[older,recent])
    assert rows[0]["scope"]=="itf_separate" and stats["itf_separate"]==1
    assert rows[0]["movement_6h_pp"]==pytest.approx(5.)
    assert run(cards=[card(tour="UST")])[0]==[]

def test_private_storage_is_off_by_default_create_only_and_no_read_on_off():
    rows,_=run()
    records={}
    def create(path,r):
        if path in records:return False
        records[path]=r;return True
    with patch.dict("os.environ",{"BLINQ_SK_LAG_V1_ENABLED":"false"}):
        assert publish_private(rows,repo="wrong",is_private=lambda:1/0,put_if_absent=create)["status"]=="disabled"
        assert evaluate_archives([],None,decision=NOW,available_at=None)[1]["status"]=="disabled"
    with patch.dict("os.environ",{"BLINQ_SK_LAG_V1_ENABLED":"true"}):
        assert publish_private(rows,repo="wrong",is_private=lambda:True,put_if_absent=create)["added"]==0
        args=dict(repo="BackstageTalks/tbt-data",is_private=lambda:True,put_if_absent=create)
        assert publish_private(rows,**args)["added"]==1
        assert publish_private(rows,**args)["added"]==0
        assert len(records)==1 and private_path(rows[0]) in records

def test_settlement_requires_actual_start_verified_and_never_uses_after_start_quote():
    rows,_=run()
    finished=START+timedelta(hours=2)
    decision=finished+timedelta(minutes=1)
    result={"confirmed":True,"actual_start_verified":True,"actual_start":START.isoformat(),
            "scheduled_at":START.isoformat(),"finished_at":finished.isoformat(),"winner_id":"a",
            "player_ids":["a","b"],"player_names":["Synthetic Alpha","Synthetic Beta"]}
    good=frame(START-timedelta(minutes=30))
    late=frame(START+timedelta(minutes=1),selected=1.5,other=3.)
    settled=settle(rows,{"native":result},[good,late],decision=decision)
    assert len(settled)==1 and settled[0]["closing_chance"]==pytest.approx(.6)
    assert settled[0]["profit"]==pytest.approx(.8)
    assert settled[0]["return_against_close"]==pytest.approx(.08)
    assert settle(rows,{"native":result},[good],decision=decision,previous=settled)==[]
    result["actual_start_verified"]=False
    assert settle(rows,{"native":result},[good],decision=decision)==[]
