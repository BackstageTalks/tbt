from offer_quality import quality


def row(p=.7, result=True):
    pub = dict(section="value", market="match_winner", betting_day="2027-01-01",
               issued_at="2027-01-01T04:59:00Z", selection_id="P", model_probability=p, odds=1.9,
               publication_status="published", result={"correct":result},
               issued_snapshot={"event_id":"e","scheduled_at":"2027-01-01T10:00:00Z"})
    return dict(event_id="e",scheduled_at="2027-01-01T11:00:00Z",market_publications=[pub])


def test_early_and_retimed_are_visible_but_not_verified():
    q = quality([row(),row()])
    assert q["reasons"]["different_offer_day"] == q["reasons"]["schedule_changed"] == 1
    assert q["groups"]["value"]["issued"] == 1
    assert q["groups"]["value_stress"]["wins"] == 1
    assert q["groups"]["value_stress_paired"]["issued"] == 0


def test_stress_cannot_count_pending_as_loss_or_missing_as_success():
    q = quality([row(.60)])
    assert q["groups"]["value_stress"]["empty_days"] == 1
    assert q["groups"]["value_stress"]["roi"] is None
    assert quality([row(result=None)])["groups"]["value"]["settled"] == 0
    a = row()
    a["market_publications"][0]["issued_snapshot"]["odds"] = 1.1
    assert quality([a])["groups"]["value"]["issued"] == 0


def test_same_selection_and_denominator_across_model_market_and_blend(monkeypatch):
    import offer_quality
    monkeypatch.setattr(offer_quality, "market_evidence", lambda r,p:(.50,1.9))
    groups = quality([row()])["groups"]
    assert [groups["value_"+k]["settled"] for k in ("market","blend","paired")] == [1,1,1]
    assert groups["value_blend"]["mean_probability"] == .6
    assert groups["value_market"]["brier"] == .25
