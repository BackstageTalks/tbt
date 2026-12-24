from datetime import date
from types import SimpleNamespace
import pytest

from tbt.tour_scope import (is_native_itf_singles_scope, native_itf_event_identity,
                            match_is_native_itf_singles, match_is_250_plus_or_native_itf)
from tbt.providers.rapidapi import RapidTennisClient
from tbt.services.market_selection import value_level_ok
from tbt.services.top_policy import rejection_reasons
from tbt.services.feed import ace_eligibility_reason


def raw(category=785):
    return {"id": 123, "homeTeam": {"id": 11, "name": "First Player"},
            "awayTeam": {"id": 22, "name": "Second Player"},
            "tournament": {"name": "M25 Example" if category == 785 else "W35 Example",
                           "category": {"id": category, "name": "ITF Men" if category == 785 else "ITF Women"}},
            "_tbt_source_category_id": category,
            "_tbt_source_category_name": "ITF Men" if category == 785 else "ITF Women"}


def match(category=785):
    return SimpleNamespace(tour="atp" if category == 785 else "wta",
                           tournament="Example", tournament_level="ITF",
                           player1_id="11", player2_id="22",
                           player1_name="First Player", player2_name="Second Player",
                           provider_payload=raw(category))


@pytest.mark.parametrize("tour,category,label,expected", [
    ("atp",785,"ITF Men",True), ("wta",213,"ITF Women",True),
    ("atp",213,"ITF Men",False), ("wta",785,"ITF Women",False),
    ("atp",785,"ITF Juniors",False), ("atp",785,"ITF UTR",False),
    ("wta",213,"ITF Exhibition",False), ("wta",213,"ITF Mixed",False),
    ("atp",785,"ITF Men W35",False), ("wta",213,"ITF Women M25",False),
    ("atp",None,"ITF Men",False), ("atp",72,"Challenger",False),
])
def test_native_itf_scope(tour, category, label, expected):
    assert is_native_itf_singles_scope(tour, category_id=category, labels=(label,)) is expected


@pytest.mark.parametrize("category", [785,213])
def test_canonical_identity_required(category):
    m = match(category)
    assert match_is_native_itf_singles(m)
    assert match_is_250_plus_or_native_itf(m)
    m.player1_id = "hist-js:11"
    assert not match_is_250_plus_or_native_itf(m)
    m.player1_id = "11"
    m.provider_payload["_tbt_event_identity"] = {"event_id":"999","home":"11","away":"22"}
    assert not match_is_native_itf_singles(m)


@pytest.mark.parametrize("change", ["missing_id","same_id","conflicting_alias","wrong_category","junior"])
def test_partial_or_conflicting_event_rejected(change):
    row = raw()
    if change == "missing_id":
        del row["awayTeam"]["id"]
    elif change == "same_id":
        row["awayTeam"]["id"] = 11
    elif change == "conflicting_alias":
        row["player1Id"] = 22
    elif change == "wrong_category":
        row["tournament"]["category"]["id"] = 213
    elif change == "junior":
        row["tournament"]["name"] = "ITF Juniors"
    assert native_itf_event_identity(row, "atp", 785) is None


def test_itf_opens_both_modes_but_unsafe_stays_closed():
    client = object.__new__(RapidTennisClient)
    calls = []
    client.calendar_categories = lambda _: [
        {"id":785,"name":"ITF Men"}, {"id":213,"name":"ITF Women"},
        {"id":72,"name":"ATP Challenger"}, {"id":871,"name":"WTA 125"},
        {"id":999,"name":"ITF Juniors"}]
    client.category_events = lambda c, d: calls.append(c) or []
    for historical in (True, False):
        calls.clear()
        for tour in ("atp","wta"):
            client.matches_for_day(tour,date(2026,12,4),historical)
        assert calls == [785,72,213,871]
    calls.clear()
    client.doubles_for_day(date(2026,12,4), historical=False)
    assert calls == [785,213,72,871]  # doubles reuse the singles days; juniors stay closed


def test_section_policy_stays_explicit(monkeypatch):
    male = {"tour":"atp","competition":"ITF Men","tournament":"M25 Example",
            "probability":.99,"odds":1.8,"player1":{"rank":500},"player2":{"rank":700}}
    female = {**male,"tour":"wta","competition":"ITF Women","tournament":"W35 Example"}
    challenger = {**male,"competition":"Challenger","tournament":"Challenger Example"}
    for row in (male,female):
        assert "competition_not_approved" in rejection_reasons(row)
        assert ace_eligibility_reason(row) == "eligible"
    monkeypatch.setenv("TBT_VALUE_LEVELS","ATP,ITF-M")
    assert value_level_ok(male) and not value_level_ok(female) and not value_level_ok(challenger)
    monkeypatch.setenv("TBT_VALUE_LEVELS","ATP,ITF-M,Challenger,ITF-W")
    assert value_level_ok(challenger) and not value_level_ok(female)
    monkeypatch.delenv("TBT_VALUE_LEVELS")
    assert not value_level_ok(female)


@pytest.mark.parametrize("tour,competition,tournament", [
    ("atp", "ITF Men", "M25 Example"),
    ("wta", "ITF Women", "W35 Example"),
])
def test_itf_keeps_standard_double_fault_eligibility(monkeypatch, tour, competition, tournament):
    from tbt.services.ace_selection import eligible_projection
    row = {"tour": tour, "competition": competition, "tournament": tournament}
    monkeypatch.setenv("TBT_ACE_MIN_STAT_MATCHES", "10")
    monkeypatch.delenv("TBT_DF_ATP_WTA_ENABLED", raising=False)
    assert eligible_projection(row, "aces", (20, 20))
    assert eligible_projection(row, "double_faults", (20, 20))
    assert not eligible_projection(row, "double_faults", (9, 20))


def test_no_new_itf_sg_publications(monkeypatch):
    from datetime import datetime, timezone
    from tbt.services import sg_selection
    row = {"tour":"atp","competition":"ITF Men","tournament":"M25 Example",
           "player1":{"id":"11"},"player2":{"id":"22"}}
    monkeypatch.setattr(sg_selection, "_history_index", lambda *args: ({},{},0,{}))
    def unexpected(*args, **kwargs):
        raise AssertionError("ITF SG must stop before projection")
    monkeypatch.setattr(sg_selection, "infer_best_of", unexpected)
    cards, _ = sg_selection.select_sg_picks([], [row], now=datetime(2026,12,4,tzinfo=timezone.utc))
    assert cards == []
