from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json

import pytest
from tbt.services import point_sg as sg
from tbt.services.point_shadow_results import summarize

NOW = datetime(2026,11,27,6,tzinfo=timezone.utc)
START = (NOW+timedelta(hours=2)).isoformat()


def inputs(market="games"):
    card = {"players":["a","b"],"event_id":"1","competition":"ATP","scheduled_at":START,
            "data_quality":"supported","set_score":{"value":{"2:0":.5,"0:2":.3,"2:1":.2}},
            "other_projections":{"value":{"total_games":{"19":.7,"20":.2,"24":.1}}}}
    line = 20 if market=="games" else 2.5
    row = {"market":market,"event_id":"1","player1":{"id":"a"},"player2":{"id":"b"},
           "scheduled_at":START, "captured_at":NOW.isoformat(),"odds_source":"rapidapi",
           "provider_id":1,"price_status":"priced_projection","odds":1.9, "market_line":line,
           "selection_id":f"{market}:over:{line}"}
    payload = {"markets":[{"marketName":"Total "+market, "choiceName":side,
                           "line":line,"decimalOdds":1.9} for side in ("Over","Under")]}
    return card,row,payload


def test_push_no_vig_and_fair_odds():
    card,row,payload = inputs()
    receipt = sg.freeze(card,row,payload,{},.60,NOW)
    tip = receipt["point"]
    assert tip["side"] == "under" and tip["p_win"] == .7
    assert tip["p_push"] == .2 and tip["fair_odds"] == pytest.approx(.8/.7)
    assert tip["edge"] == pytest.approx(.7/.8-.5)
    assert sg.grade(tip,20) == ("push",0)
    assert sg.grade(tip,24) == ("loss",-1)
    assert sg.grade(tip,19)[1] == pytest.approx(.9)
    assert sg.freeze(card,row,payload,{},.90,NOW)["point"] is None


def test_exact_scores_and_sets_from_same_book():
    card,row,payload = inputs("sets")
    row.update(odds_source="propline",provider_id=2,odds_bookmaker="Book")
    alt = {"bookmaker":"Book","captured_at":row["captured_at"],"payload":payload}
    receipt = sg.freeze(card,row,None,alt,.60,NOW)
    assert receipt["set_score"] == card["set_score"]["value"]
    assert receipt["point"]["p_win"] == pytest.approx(.8)
    assert sg.freeze(card,row,None,dict(alt,bookmaker="Other"),.60,NOW) is None
    assert sg.freeze(card,row,None,dict(alt,captured_at=START),.60,NOW) is None


def test_no_odds_itf_low_quality_and_late_freeze():
    card,row,payload = inputs()
    assert sg.freeze(card,row,None,{},.60,NOW) is None
    assert sg.freeze(card,row,payload,{},.60,datetime.fromisoformat(START)) is None
    assert sg.freeze(dict(card,competition="ITF"),row,payload,{},.6,NOW) is None
    assert sg.freeze(dict(card,data_quality="low"),row,payload,{},.6,NOW)["point"] is None
    payload["markets"][0]["bookmaker"] = "A"
    payload["markets"][1]["bookmaker"] = "B"
    assert sg.freeze(card,row,payload,{},.6,NOW) is None


def test_no_mutation_and_rolling_comparison(monkeypatch):
    card,row,payload = inputs()
    encoded = json.dumps(row).encode()
    monkeypatch.delenv("BLINQ_POINT_SG_SHADOW",raising=False)
    assert not sg.enabled()
    sg.freeze(card,row,payload,{},.6,NOW)
    assert json.dumps(row).encode() == encoded
    record = {"level":"ATP","scheduled":START,"markets":"[]",
              "sg_results":json.dumps([["games","point","push",0],["games","current","loss",-1]])}
    assert "sg_comparison" not in summarize([record])
    monkeypatch.setenv("BLINQ_POINT_SG_SHADOW","true")
    grouped = summarize([record])["sg_comparison"]
    point = next(r for r in grouped if (r["model"],r["level"],r["market"])==("point","ATP","games"))
    assert point["push"]==1 and point["yield"]==0 and point["hit"] is None
    assert point["per_day"]==pytest.approx(1/90)


@pytest.mark.parametrize("market,line,direction", [("sets", 2.5, "under"), ("games", 20.5, "over")])
def test_slovak_shadow_requires_same_private_market_pair(market, line, direction):
    from pulse_sk_offer import compact, price_totals, shadow_totals
    card, row, primary = inputs(market)
    raw = {"eventId": "external", "home": "A", "away": "B", "startTime": START,
           "updatedAt": NOW.isoformat(), "markets": [{
               "canonicalMarket": "TOTAL_" + market.upper(), "period": "FULL_TIME",
               "isActive": True, "marketId": "contract",
               "selections": [{"canonicalOutcome": side, "line": line, "odds": price, "isActive": True}
                              for side, price in (("OVER", 1.8), ("UNDER", 1.9))]}]}
    event, = compact("nike-sk", [raw], NOW)
    linked = {"1": [(event, {0: 0, 1: 1})]}
    row.update(selection_id=f"{market}:{direction}", reference_projection=line,
               projection=line + (1 if direction == "over" else -0.5), projection_direction=direction)
    (priced,), _ = price_totals([row], linked, NOW)
    before = deepcopy(priced)
    original = {"1": {market: {"bookmaker": "Other", "payload": primary}}}
    def staged(links):
        return json.loads(json.dumps(shadow_totals([priced], links, original)))["1"][market]
    proof = staged(linked)
    result = sg.freeze(card, priced, primary, proof, .6, NOW)
    assert result["source"] == "pulse_sk" and result["bookmaker"] == "Niké"
    assert result["current"]["side"] == direction
    assert {q["side"]: q["odds"] for q in result["board"]} == {"over": 1.8, "under": 1.9}
    assert priced == before and "pulse_sk" not in original["1"][market]
    assert sg.freeze(card, priced, primary, staged({}), .6, NOW) is None
    for field in ("odds_bookmaker", "odds_provider_event_id", "odds_market_id", "captured_at",
                  "provider_id", "odds_scheduled_at", "reference_projection", "selection_id"):
        assert sg.freeze(card, dict(priced, **{field: None}), primary, proof, .6, NOW) is None
    assert sg.freeze(card, dict(priced, odds=priced["odds"]+.0001), primary, proof, .6, NOW) is None
    for other in ({"under": None}, {"over": float("nan")}, {"line": line+1},
                  {"market_id": "wrong"}, {"conflict": True}):
        broken = deepcopy(linked)
        broken["1"][0][0][market][0].update(other)
        assert sg.freeze(card, priced, primary, staged(broken), .6, NOW) is None
    split = deepcopy(linked)
    lines = split["1"][0][0][market]
    lines.append(dict(lines[0], market_id="other"))
    del lines[0]["over"]
    del lines[1]["under"]
    assert sg.freeze(card, priced, primary, staged(split), .6, NOW) is None
