from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import pipeline
import pulse_sk_offer as sk
from tbt.providers.rapidapi import RapidTennisClient
from tbt.services.doubles_selection import select_picks
from tbt.tour_scope import doubles_match_scope, doubles_scope

NOW = datetime(2027, 1, 5, 5, 0, tzinfo=timezone.utc)
START = NOW + timedelta(hours=6)
DAY = "2027-01-05"


@pytest.mark.parametrize(("tour", "category", "labels", "expected"), [
    ("atp", 3, ("ATP", "brisbane, australia, doubles"), "offer"),
    ("atp", -100, ("Grand Slam", "australian open, doubles"), "offer"),
    ("atp", 72, ("ATP Challenger", "canberra, australia, doubles"), "offer"),
    ("wta", 871, ("WTA 125", "limoges, france, doubles"), "offer"),
    ("atp", 785, ("ITF Men", "itf m25 monastir 7 men doubles"), "shadow"),
    ("wta", 213, ("ITF Women", "itf w50 funchal women doubles"), "shadow"),
    ("wta", 785, ("ITF Men", "itf m25 monastir men doubles"), None),
    ("atp", 785, ("ITF Men", "itf mixed doubles"), None),
    ("atp", 785, ("ITF Men Juniors", "doubles"), None),
    ("wta", -100, ("Grand Slam", "australian open, legends doubles, women"), None),
    ("wta", -100, ("Grand Slam", "australian open, wheelchairs, doubles, women"), None),
    ("atp", None, ("Davis Cup World Group", "doubles"), None),
    ("atp", 72, ("UTR", "doubles"), None),
    ("atp", None, ("Unknown", "doubles"), None),
])
def test_doubles_scope(tour, category, labels, expected):
    assert doubles_scope(tour, category_id=category, labels=labels) == expected


def raw(ident, tournament, category_name):
    def side(team, names):
        return {"id": team, "name": " / ".join(f"{n.split()[1]} {n[0]}" for n in names),
                "subTeams": [{"id": team * 10 + i, "name": n} for i, n in enumerate(names)]}
    return {"id": ident, "startTimestamp": int(START.timestamp()), "status": {"type": "notstarted"},
            "homeTeam": side(ident + 1, ("Facundo Bagnis", "Facundo Mena")),
            "awayTeam": side(ident + 2, ("Karol Drzewiecki", "Piotr Matuszewski")),
            "tournament": {"id": 9, "name": tournament, "category": {"name": category_name}}}


def test_provider_stamps_the_scope_of_every_pair():
    client = object.__new__(RapidTennisClient)
    client.calendar_categories = lambda day: [{"id": 72, "name": "ATP Challenger"}, {"id": 785, "name": "ITF Men"}]
    events = {72: [raw(100, "Lima, Peru, Doubles", "Challenger")],
              785: [raw(200, "ITF M25 Monastir Men Doubles", "ITF Men")]}
    client.category_events = lambda category, day: events[category]
    rows = client.doubles_for_day(date(2027, 1, 5), historical=False)
    assert {row.tournament.split()[0]: doubles_match_scope(row) for row in rows} == {"Lima,": "offer", "ITF": "shadow"}
    assert doubles_match_scope(SimpleNamespace(provider_payload=None)) is None


def prediction(**extra):
    def side(ident, name, probability, members):
        return {"id": ident, "name": name, "probability": probability,
                "members": [{"id": ident + str(i), "name": m} for i, m in enumerate(members)]}
    return {"event_id": "501", "prediction_family": "doubles", "model_version": "DOUBLES-ELO-v1",
            "scheduled_at": START.isoformat(), "tour": "atp", "tournament": "Lima, Peru, Doubles",
            "player1": side("1", "Bagnis F / Mena F", .33, ("Facundo Bagnis", "Facundo Mena")),
            "player2": side("2", "Drzewiecki K / Matuszewski P", .67, ("Karol Drzewiecki", "Piotr Matuszewski")),
            "winner_id": "2", "pick": "Drzewiecki K / Matuszewski P", "confidence": .67, "data_depth": .9,
            "quality": {"player1": {"matches": 30, "surface_matches": 9},
                        "player2": {"matches": 90, "surface_matches": 40}}, **extra}


def event(home="Matuszewski P./Drzewiecki K.", away="Bagnis F./Mena F.", **extra):
    choices = [{"canonicalOutcome": side, "odds": odds, "isActive": True, "suspended": False}
               for side, odds in (("HOME", 1.70), ("AWAY", 2.05))]
    return {"eventId": "b1", "home": home, "away": away, "startTime": (START + timedelta(hours=2)).isoformat(),
            "updatedAt": NOW.isoformat(), "live": False, "league": "Lima", "markets": [
                {"canonicalMarket": "MATCH_RESULT", "period": "FULL_TIME", "isActive": True, "suspended": False,
                 "marketId": "m", "selections": choices}], **extra}


@pytest.mark.parametrize(("home", "away", "found"), [
    ("Matuszewski P./Drzewiecki K.", "Bagnis F./Mena F.", True),
    ("Drzewiecki/Matuszewski", "Mena/Bagnis", True),
    ("Karol Drzewiecki / Piotr Matuszewski", "Facundo Bagnis / Facundo Mena", True),
    ("Drzewiecki/Matuszewski", "Mena/Bagnis F. X", False),
    ("Drzewiecki/Matuszewski", "Facundo/Facundo", False),   # first names are not enough
    ("Drzewiecki A./Matuszewski P.", "Mena/Bagnis", False),
    ("Drzewiecki/Kowalski", "Mena/Bagnis", False),          # one partner differs
    ("Drzewiecki/Bagnis", "Mena/Matuszewski", False),
])
def test_all_four_players_must_agree(home, away, found):
    rows = sk.compact_doubles("tipsport", [event(home, away)], NOW)
    assert bool(sk.match_doubles(rows, [prediction()])) is found


def test_ambiguous_or_distant_events_are_dropped():
    rows = sk.compact_doubles("tipsport", [event()], NOW)
    assert sk.match_doubles(rows, [prediction(), prediction(event_id="502")]) == {}
    assert sk.match_doubles(rows + rows, [prediction()]) == {}
    assert sk.match_doubles(rows, [prediction(scheduled_at=(START - timedelta(hours=9)).isoformat())]) == {}
    assert sk.compact_doubles("tipsport", [event(live=True), event(home="Zverev A.")], NOW) == []


def test_slovak_pair_price_lands_on_the_right_side_and_is_selected():
    rows = sk.compact_doubles("tipsport", [event()], NOW)
    priced, stats = sk.attach_winners([prediction()], rows, DAY, NOW, sk.match_doubles)
    assert stats == {"matched_events": 1, "attached": 1}
    betting = priced[0]["betting"]
    assert (betting["selection_id"], betting["odds"], betting["provider_id"]) == ("2", 1.70, 5)
    picks, _ = select_picks(priced)
    assert [pick["event_id"] for pick in picks] == ["501"]
    feed = {"doubles_picks": picks}
    counts = sk.mark_books(feed, None, {"events": [], "doubles": rows}, NOW)
    assert picks[0]["sk_books"] == ["t"] and counts["t"] == 1


def test_collector_keeps_pairs_apart_from_singles():
    class Store:
        data = {}
        def save(self): pass
        def archive(self, name, document): self.page = document
    store = Store()
    result = sk.collect(store, NOW, lambda book, page, key: {"events": [event()] if book == "tipsport" else []},
                        pause=lambda _: None, key="paid")
    assert result["calls"] == 3  # unchanged: one page per bookmaker
    assert sk.load_offer(store, NOW) == [] and store.page["sections"]["vitaz"] == []
    assert [row["book"] for row in sk.load_offer(store, NOW, "doubles")] == ["tipsport"]
    assert len(store.page["sections"]["stvorhra"]) == 1


def payload(**extra):
    choices = [{"choiceName": "Bagnis F / Mena F", "decimalOdds": 2.1},
               {"choiceName": "Drzewiecki K / Matuszewski P", "decimalOdds": 1.67}]
    return {"501": {"match_winner": {"captured_at": NOW.isoformat(), "provenance": {},
                                     "payload": {"markets": [{"name": "Match Winner", "choices": choices}]}, **extra}}}


def test_propline_prices_a_pair_only_when_allowed_and_timestamped(monkeypatch):
    monkeypatch.delenv("BLINQ_PROPLINE_WINNER_FALLBACK", raising=False)
    before = [prediction()]
    rows, count = pipeline.attach_propline_doubles(deepcopy(before), payload(), DAY)
    assert count == 1 and (rows[0]["betting"]["odds"], rows[0]["betting"]["provider_id"]) == (1.67, 2)
    assert pipeline.attach_propline_doubles(rows, payload(), DAY) == (rows, 0)
    for bad in (payload(captured_at="2027-01-05T05:00:00"), payload(captured_at=None), {}):
        assert pipeline.attach_propline_doubles(before, bad, DAY) == (before, 0)
    monkeypatch.setenv("BLINQ_PROPLINE_WINNER_FALLBACK", "false")
    assert pipeline.attach_propline_doubles(before, payload(), DAY) == (before, 0)


def test_shadow_rows_hold_what_an_evaluation_needs():
    row = pipeline.doubles_shadow_rows([prediction()])[0]
    assert (row["event_id"], row["winner_id"], row["player1_id"], row["confidence"], row["odds"]) == ("501", "2", "1", .67, None)
