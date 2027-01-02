from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError

import pytest

import pulse_sk_offer as sk
from ace_working_odds import selected_ace_odds, verified_ace_odds
from test_admin_quotas import table  # noqa: F401
from test_fortuna_aces_integration import issued_fixture, priced_fixture
from tbt.services.ace_ou_evidence import FIELD

NOW = datetime(2026, 11, 30, 4, 20, tzinfo=timezone.utc)
START = "2026-11-30T12:00:00.000Z"


def market(key="AWAY_ACES", line=10.5, over=1.85, under=1.9, ident="m1", **extra):
    choices = [{"canonicalOutcome": side, "line": line, "odds": odds, "isActive": True, "suspended": False}
               for side, odds in (("OVER", over), ("UNDER", under)) if odds]
    return {"canonicalMarket": key, "period": "FULL_TIME", "isActive": True, "suspended": False,
            "marketId": ident, "selections": choices, **extra}


def event(*markets, home="Zverev A.", away="Shelton B.", **extra):
    return {"eventId": "77", "home": home, "away": away, "startTime": START, "live": False,
            "updatedAt": (NOW - timedelta(minutes=5)).isoformat(), "markets": list(markets), **extra}


def model(**extra):
    return {**priced_fixture()[0], "scheduled_at": "2026-11-30T12:00:00+00:00", **extra}


def offer(*events, book="nike-sk"):
    return sk.compact(book, events, NOW)


def links(rows):
    return sk.match_events(rows, [model()])


def test_only_active_full_match_player_lines_are_read():
    good = market()
    assert sk.ace_lines(event(good)) == [{"player": 1, "line": 10.5, "market_id": "m1", "over": 1.85, "under": 1.9}]
    for bad in (market("TOTAL_ACES"), market("MOST_ACES"), market("HOME_DOUBLE_FAULTS"), market(line=10),
                market(period="FIRST_SET"), market(isActive=False), market(suspended=True), market(ident="")):
        assert sk.ace_lines(event(bad)) == []
    assert offer(event(good, live=True)) == offer(event(good, home="A/B")) == []
    assert offer(event(good, updatedAt=(NOW - timedelta(hours=2)).isoformat())) == []


def test_best_qualified_slovak_price_becomes_a_real_contract():
    rows = offer(event(market(over=1.75))) + offer(event(market(over=1.88), eventId="t1"), book="tipsport")
    picks, stats = sk.apply_offer([model()], links(rows), [model()], lambda found: found, NOW)
    assert stats == {"matched_events": 1, "priced": 1, "line_not_qualified": 0}
    pick = picks[0]
    assert (pick["ou_side"], pick["market_line"], pick["odds"], pick["odds_bookmaker"]) == ("over", 10.5, 1.88, "Tipsport")
    assert verified_ace_odds(pick) == 1.88 and selected_ace_odds(pick) == (1.88, True)
    for field, value in (("odds_bookmaker", "Iná"), ("provider_id", 4), ("odds_market_id", None), ("market_line", 10)):
        assert verified_ace_odds({**pick, field: value}) is None


def test_line_without_cushion_never_becomes_a_pick():
    for bad in (market(line=11.5), market(line=12.5), market(line=13.5, under=None), market(over=1.4, under=None)):
        picks, stats = sk.apply_offer([model()], links(offer(event(bad))), [model()], lambda found: found, NOW)
        assert stats["priced"] == 0 and picks == [model()]
    under, _ = sk.apply_offer([], links(offer(event(market(line=14.5, over=3.0, under=1.6)))), [model()], lambda f: f, NOW)
    assert (under[0]["ou_side"], under[0]["odds"]) == ("under", 1.6)


def test_identity_needs_both_players_and_the_start_time():
    for wrong in (event(market(), home="Zverev M."), event(market(), away="Shelton"),
                  event(market(), startTime="2026-11-30T14:00:00Z")):
        assert sk.match_events(offer(wrong), [model()]) == {}
    swapped = offer(event(market("HOME_ACES"), home="Shelton Ben", away="Zverev Alexander"))
    picks, _ = sk.apply_offer([], links(swapped), [model()], lambda found: found, NOW)
    assert picks[0]["market_line"] == 10.5


def test_publication_keeps_the_slovak_quote_for_results():
    pick = sk.apply_offer([], links(offer(event(market()))), [model()], lambda found: found, NOW)[0][0]
    _, ledger = issued_fixture(pick)
    publication = ledger[0]["market_publications"][0]
    assert publication["publication_status"] == "published"
    assert publication["issued_snapshot"][FIELD]["quote"]["source"] == "pulse_sk"
    assert publication["odds_bookmaker"] == "Niké" and verified_ace_odds(publication) == 1.85


class Store:
    def __init__(self, data=None):
        self.data, self.saves = data or {}, []

    def archive(self, name, document):
        self.pages = {**getattr(self, "pages", {}), name: document}

    def save(self):
        self.saves.append(deepcopy(self.data))


def test_collector_books_calls_before_reading():
    store = Store()
    pages = {"nike-sk": [event(market())], "tipsport": HTTPError("", 400, "", {}, None)}

    def get(book, page, key):
        assert store.saves[0]["usage"] == {"PULSE_PRO": {"2026-11": 30}}
        if isinstance(pages.get(book), Exception):
            raise pages[book]
        return {"events": pages.get(book, []), "hasNextPage": book == "fortuna-sk"}

    result = sk.collect(store, NOW, get, pause=lambda _: None, key="paid")
    assert result["calls"] == result["used_this_month"] == 7 and store.data["usage"] == {"PULSE_PRO": {"2026-11": 7}}
    assert result["books"]["tipsport"]["status"] == "HTTP_400" and result["books"]["nike-sk"]["lines"] == 1
    assert result["matches_by_section"] == {"esa": 1, "dvojchyby": 0, "sety": 0, "gemy": 0, "vitaz": 0, "stvorhra": 0}
    assert list(store.pages) == ["pages/2026-11-30-042000-pulse-sk"]
    assert len(sk.load_offer(store, NOW + timedelta(hours=1))) == 1
    assert sk.load_offer(store, NOW + timedelta(hours=9)) == [] == sk.load_offer(Store(), NOW)


def test_marks_name_every_bookmaker_with_the_exact_pick():
    base = model()
    slot = [i for i, side in enumerate(("player1", "player2")) if base[side]["id"] == base["selection_id"]][0]
    order = links(offer(event(market())))[str(base["event_id"])][0][1]
    ace = {**base, "ou_side": "over", "market_line": 10.5}
    names = {0: "HOME_ACES", 1: "AWAY_ACES"}
    mine = names[next(book for book, own in order.items() if own == slot)]
    rows = (offer(event(market(mine, line=10.5))) + offer(event(market(mine, line=9.5), eventId="t"), book="tipsport")
            + offer(event(market(mine, line=10.5), two_way(), startTime=(sk._clock(base["scheduled_at"]) + timedelta(hours=2)).isoformat(),
                          eventId="f"), book="fortuna-sk")
            + offer(event(market(mine, line=10.5), eventId="d"), book="doxxbet-sk"))
    winner = {**base, "market": None, "betting": {"market": "match_winner", "odds": 1.7}}
    feed = {"ace_picks": [dict(ace), {**ace, "ou_side": "under", "market_line": 11.5}], "value_picks": [dict(winner)]}
    counts = sk.mark_books(feed, None, {"events": rows}, NOW)
    assert [row["sk_books"] for row in feed["ace_picks"]] == [["n", "f"], []]
    assert feed["value_picks"][0]["sk_books"] == ["f"] and counts == {"n": 1, "t": 0, "f": 2}
    # The next refresh keeps the dots of an issued pick when the match has left the offer.
    later = {"ace_picks": [dict(ace)]}
    sk.mark_books(later, feed, {}, NOW + timedelta(hours=9))
    assert later["ace_picks"][0]["sk_books"] == ["n", "f"]
    stale = {"ace_picks": [dict(ace)]}
    sk.mark_books(stale, None, {"events": rows}, NOW + timedelta(hours=25))
    assert stale["ace_picks"][0]["sk_books"] == []


def test_no_offer_leaves_the_model_selection_alone():
    def never(_):
        pytest.fail("no extra projection without a Slovak line")
    assert sk.apply_offer([model()], {}, [model()], never, NOW)[0] == [model()]


def test_web_accepts_only_named_slovak_books_and_the_key_stays_in_one_workflow():
    root = Path(__file__).resolve().parents[1]
    web = (root / "web/app.js").read_text(encoding="utf-8")
    assert "const SLOVAK_BOOKS=['Niké','Tipsport','Fortuna SK','DOXXbet'];" in web
    assert "source==='pulse_sk'&&id===5" in web and "skMarksHtml(marks)" in web
    users = sorted(p.name for p in (root / ".github/workflows").glob("*.yml") if "secrets.PULSE" in p.read_text(encoding="utf-8"))
    assert users == ["pulse-max.yml", "pulse-results.yml", "pulse-sk-offer.yml"]  # both manual or external cron only


def test_each_section_gets_its_open_markets_from_the_same_response():
    closed = market("TOTAL_SETS", line=2.5, isActive=False)
    found = sk.sections("tipsport", [event(market("TOTAL_GAMES", line=21.5), market("AWAY_DOUBLE_FAULTS", line=3.5), closed),
                                     event(market("TOTAL_GAMES"), home="A/B")], NOW)
    assert {name: len(rows) for name, rows in found.items()} == {"esa": 0, "dvojchyby": 1, "sety": 0, "gemy": 1, "vitaz": 0}
    assert found["gemy"][0]["prices"][0] == ["TOTAL_GAMES", "FULL_TIME", "OVER", 21.5, None, 1.85]


def test_failed_archive_keeps_the_offer_for_the_model():
    store = Store()
    store.archive = lambda *_: (_ for _ in ()).throw(RuntimeError("storage"))
    result = sk.collect(store, NOW, lambda book, page, key: {"events": [event(market())]}, pause=lambda _: None, key="paid")
    assert result["archive"] == "RuntimeError" and len(sk.load_offer(store, NOW)) == 3


def test_admin_shows_the_monthly_count_until_the_next_month(table):
    from tbt.services import admin_quotas as q
    now = datetime(2026, 12, 13, 22, 9, tzinfo=timezone.utc)
    result = {"calls": 9, "used_this_month": 18, "books": {"nike-sk": {"status": "ok"}, "tipsport": {"status": "HTTP_429"}}}
    q.accept({"pulse": sk.quota_sample(result, now)}, now)

    def card(at):
        return next(row for row in q.report(at)["pools"] if row["id"] == "pulse")

    later = card(now + timedelta(hours=10))
    assert (later["plan"], later["used"], later["left"], later["state"]) == (500, 18, 482, "Posledné meranie")
    assert "500 volaní" in later["policy"] and "30 000" not in later["policy"]
    assert later["reset"] == later["period"]["end"] == "2027-01-01T00:00:00+00:00"
    assert card(datetime(2027, 1, 1, tzinfo=timezone.utc))["state"].startswith("Pred obnovou")
    broken = sk.quota_sample({**result, "books": {"nike-sk": {"status": "HTTP_401"}}}, now)
    assert broken["status"] == 401


def three_way(home=1.7, draw=9.0, away=2.1, **extra):
    choices = [{"canonicalOutcome": side, "odds": odds, "isActive": True, "suspended": False}
               for side, odds in (("HOME", home), ("EQUAL", draw), ("AWAY", away))]
    return {**market("MOST_ACES"), "selections": choices, **extra}


def test_double_faults_take_the_best_book_that_passes_the_existing_rule():
    card = model(market="double_faults", projection=5.5, opponent_projection=3.0)
    rows = (offer(event(market("AWAY_DOUBLE_FAULTS", line=3.5, over=1.7)))
            + offer(event(market("AWAY_DOUBLE_FAULTS", line=3.5, over=1.8), eventId="t"), book="tipsport"))
    picks, stats = sk.apply_offer([card, model()], links(rows), [model()], lambda _: [card], NOW)
    pick = picks[0]
    assert stats["priced"] == 1 and picks[1:] == [model()]
    assert (pick["ou_side"], pick["market_line"], pick["odds"], pick["odds_bookmaker"]) == ("over", 3.5, 1.8, "Tipsport")
    assert sk.verified_contract(pick) and not sk.verified_contract({**pick, "odds_market_id": None})


def test_sets_and_games_use_the_model_side_on_a_slovak_line(monkeypatch):
    found = links(offer(event(market("TOTAL_GAMES", line=22.5, over=1.9), market("TOTAL_SETS", line=2.5, over=2.0))))
    available, lines = {}, {}
    sk.offer_totals(found, available, lines)
    key = str(model()["event_id"])
    assert available == {key: {"games", "sets"}} and lines == {key: {"games": [22.5], "sets": [2.5]}}
    base = {**model(), "selection_id": "games:high", "market": "games", "projection": 25.0, "reference_projection": 22.5,
            "projection_direction": "high", "odds": None}
    (card,), stats = sk.price_totals([base], found, NOW)
    assert (stats, card["odds"], card["selection_id"], card["odds_source"]) == ({"priced": 1}, 1.9, "games:over:22.5", "pulse_sk")
    assert card["odds_market_id"] == "m1"
    for flag, shadow in (("sk", False), ("true", True)):
        monkeypatch.setenv("TBT_GAMES_SUSPENDED", flag)
        from tbt.services.sg_selection import games_suspended
        assert games_suspended()
        released = sk.price_totals([{**base, "shadow_only": True}], found, NOW)[0][0]
        assert bool(released.get("shadow_only")) is shadow and released["odds"] == 1.9
    moved = links(offer(event(market("TOTAL_GAMES", line=23.5, over=1.9), market("TOTAL_GAMES", line=22.5, over=1.3, ident="m2"))))
    assert sk.price_totals([base], moved, NOW)[0][0]["odds"] is None  # never a line the model did not judge
    assert sk.price_totals([{**base, "projection": 22.5}], found, NOW)[0][0]["odds"] is None


def test_most_aces_takes_the_real_three_way_price_and_a_draw_loses():
    from tbt.services.most_aces_pricing import freeze_most_aces_price, slovak_three_way, verified_api_pro_most_aces_odds
    card = {**model(), "market": "most_aces", "price_contract": "player_superiority", "price_status": "projection_only",
            "odds": None, "ou_side": None, "market_line": None}
    (pick,), stats = sk.price_most_aces([card], links(offer(event(three_way()))), NOW)
    assert stats["priced"] == 1 and (pick["odds"], pick["odds_bookmaker"]) == (2.1, "Niké")
    assert verified_api_pro_most_aces_odds(pick) == 2.1 and freeze_most_aces_price(pick)["odds"] == 2.1
    assert slovak_three_way(pick) and not slovak_three_way({**pick, "odds_source": "fortuna_sk"})
    assert sk.price_most_aces([card], links(offer(event(three_way(away=1.3)))), NOW)[0] == []
    assert sk.price_most_aces([card], {}, NOW)[0] == [card]
    assert offer(event({**three_way(), "period": "FIRST_SET"})) == []


def test_a_draw_loses_only_on_the_slovak_three_way_market():
    from types import SimpleNamespace
    from tbt.services.engine import _settle_projection_publications
    card = {**model(), "market": "most_aces", "price_contract": "player_superiority", "price_status": "projection_only",
            "odds": None, "ou_side": None, "market_line": None, "issued_at": None}
    (pick,), _ = sk.price_most_aces([card], links(offer(event(three_way()))), NOW)
    start = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
    match = SimpleNamespace(stats={"p1_aces": 7, "p2_aces": 7}, player1_id=pick["player1"]["id"],
                            player2_id=pick["player2"]["id"], scheduled_at=start, status="finished", raw={}, retired=False)
    for row, status, profit in ((pick, "miss", -1.0), ({**pick, "odds_source": "blinq_statistical"}, "void", None)):
        row = {**row, "issued_at": NOW.isoformat()}
        _settle_projection_publications({"market_publications": [row]}, match, start + timedelta(hours=3))
        assert (row["result"]["status"], row["result"].get("profit_units")) == (status, profit)


def test_the_stored_offer_lives_eight_hours():
    for hours, kept in ((7.9, 1), (8.1, 0)):
        captured = (NOW - timedelta(hours=hours)).isoformat()
        rows = [{"captured_at": captured, "scheduled_at": (NOW + timedelta(hours=1)).isoformat()}]
        state = type("S", (), {"data": {"offer": {"captured_at": captured, "events": rows}}})
        assert len(sk.load_offer(state, NOW)) == kept


def two_way(home=1.5, away=2.6, **extra):
    choices = [{"canonicalOutcome": side, "odds": odds, "isActive": True, "suspended": False}
               for side, odds in (("HOME", home), ("AWAY", away))]
    return {**market("MATCH_RESULT"), "selections": choices, **extra}


def test_winner_price_fills_only_unpriced_matches_with_one_books_pair():
    row = model()
    row = {**row, "winner_id": row["player1"]["id"], "player1": {**row["player1"], "probability": .7},
           "player2": {**row["player2"], "probability": .3}}
    books = offer(event(two_way())) + offer(event(two_way(1.45, 2.8), eventId="t"), book="tipsport")
    pick_is_home = sk.match_events(books, [row])[str(row["event_id"])][0][1][0] == 0
    (out,), stats = sk.attach_winners([row], books, "2026-11-30", NOW)
    bet, pair = out["betting"], out["match_winner_market"]
    assert stats == {"matched_events": 1, "attached": 1}
    assert (bet["odds"], bet["odds_bookmaker"]) == ((1.5, "Niké") if pick_is_home else (2.8, "Tipsport"))
    assert {pair["player1_odds"], pair["player2_odds"]} == ({1.5, 2.6} if pick_is_home else {1.45, 2.8})
    assert (bet["odds_source"], bet["provider_id"], pair["source"]) == ("pulse_sk", 5, "pulse_sk")
    from morning_recovery import current_winner_prices
    captured = sk._clock(bet["captured_at"])
    assert current_winner_prices({"top_daily_picks": [out]}, captured + timedelta(hours=8.5))
    assert not current_winner_prices({"top_daily_picks": [out]}, captured + timedelta(hours=9.5))
    for kept, day, now in (({**row, "betting": {"market": "match_winner", "odds": 1.9, "provider_id": 1}}, "2026-11-30", NOW),
                           (row, "2026-12-01", NOW), (row, None, NOW), (row, "2026-11-30", NOW + timedelta(days=1))):
        skips = {}
        unchanged, result = sk.attach_winners([kept], books, day, now, skip_counts=skips)
        assert unchanged == [kept]
        assert result == {"matched_events": 1, "attached": 0}
        expected = ("already_priced" if kept.get("betting", {}).get("odds")
                    else "not_open" if now > NOW else "outside_offer_day")
        assert skips == {expected: 1}
    assert offer(event(two_way(period="FIRST_SET"))) == [] == offer(event(two_way(), two_way()))


def test_a_rate_limit_stops_one_book_and_keeps_it_under_its_own_time():
    def stored(book, age):
        return {"book": book, "event_id": book, "captured_at": (NOW - age).isoformat(),
                "scheduled_at": (NOW + timedelta(hours=12)).isoformat()}
    for failing, code in (("nike-sk", 429), ("tipsport", 429), ("fortuna-sk", 400)):
        store, calls, age = Store(), [], timedelta(hours=2)
        store.data["offer"] = {"captured_at": (NOW - age).isoformat(), "events": [stored(book, age) for book in sk.BOOKS]}

        def get(book, page, key):
            calls.append((book, key))
            if book == failing:
                raise HTTPError("", code, "", {}, None)
            return {"events": [], "hasNextPage": False}
        result = sk.collect(store, NOW, get, pause=lambda _: None, key="paid")
        assert [book for book, _ in calls] == [b for b in sk.READ for _ in range(2 if (b, code) == (failing, 429) else 1)] and result["status"] == "partial"
        offer_now = sk.load_offer(store, NOW)
        assert [(row["book"], row["captured_at"]) for row in offer_now] == [(failing, (NOW - age).isoformat())]
        assert sk.load_offer(store, NOW + timedelta(hours=6, minutes=1)) == []


def test_double_faults_under_other_are_recognised_by_name():
    def kind(name, **extra):
        return sk.markets_of(event(market("OTHER", line=2.5, rawName=name, **extra)))[0]["canonicalMarket"]
    assert kind("Zverev A. Total Double Faults") == kind("Počet dvojchýb Zverev") == "HOME_DOUBLE_FAULTS"
    assert kind("Double Fault Totals", moreInfo={"subMarket": "Ben Shelton"}) == "AWAY_DOUBLE_FAULTS"
    assert kind("Počet dvojchyb v zápasu") == kind("Dvojchyby Zverev - Shelton") == "TOTAL_DOUBLE_FAULTS"
    assert kind("Viac dvojchýb") == "MOST_DOUBLE_FAULTS"
    for other in ("Počet vyhraných setů v zápasu — Zverev", "1. set: dvojchyby Zverev", "Zverev esá a dvojchyby", "Handicap dvojchýb"):
        assert kind(other) == "OTHER"
    assert kind("Dvojchyby Zverev", period="FIRST_SET") == "OTHER"
    row = offer(event(market("OTHER", line=2.5, rawName="Dvojchyby Zverev")))[0]
    assert row["double_faults"] == [{"player": 0, "line": 2.5, "market_id": "m1", "over": 1.85, "under": 1.9}]
    assert "double_faults" not in (offer(event(market("OTHER", line=2.5, rawName="Dvojchyby spolu"), two_way()))[0])

def test_bracket_slovak_quote_uses_verified_upstream_time():
    from retry_bracket_prices import add_slovak

    row = model()
    record = {"predicted_winner_id": str(row["player1"]["id"])}
    now = NOW + timedelta(hours=5, minutes=45)
    stale = offer(event(two_way(), updatedAt=(NOW - timedelta(minutes=50)).isoformat()))
    assert stale[0]["source_updated_at"] == (NOW - timedelta(minutes=50)).isoformat()
    assert add_slovak([(row, record)], stale, now) == 0
    assert "prematch_quote" not in record

    fresh = offer(event(two_way(), updatedAt=(NOW - timedelta(minutes=5)).isoformat()))[0]
    for invalid in (
        {key: value for key, value in fresh.items() if key != "source_updated_at"},
        {**fresh, "source_updated_at": (NOW + timedelta(minutes=1)).isoformat()},
        {**fresh, "source_updated_at": "malformed"},
    ):
        assert add_slovak([(row, record)], [invalid], now) == 0
        assert "prematch_quote" not in record
    assert add_slovak([(row, record)], [fresh], now) == 1
    quote = record["prematch_quote"]
    assert quote["captured_at"] == now.isoformat()
    assert quote["odds_price_at"] == quote["odds_price_latest_at"] == fresh["source_updated_at"]


def test_collector_records_each_response_after_book_pause_for_bracket_retry(monkeypatch):
    from retry_bracket_prices import add_slovak

    row = model()
    record = {"predicted_winner_id": str(row["player1"]["id"])}
    store = Store()
    cached = {"book": "tipsport", "event_id": "cached", "captured_at": (NOW - timedelta(hours=2)).isoformat(),
              "source_updated_at": (NOW - timedelta(hours=2, minutes=5)).isoformat(),
              "scheduled_at": START}
    store.data["offer"] = {"captured_at": cached["captured_at"], "events": [cached]}
    elapsed = 0
    calls = []

    def pause(seconds):
        nonlocal elapsed
        elapsed += seconds

    def get(book, page, key):
        nonlocal elapsed
        calls.append((book, page))
        if book == "tipsport":
            raise HTTPError("", 400, "", {}, None)
        if book != "nike-sk":
            return {"events": [], "hasNextPage": False}
        if page == 1:
            return {"events": [event(two_way(), eventId="first", home="Other Alpha", away="Other Beta")], "hasNextPage": True}
        assert elapsed >= sk.GAP
        elapsed += 1
        return {"events": [event(two_way(), updatedAt=(NOW + timedelta(seconds=60)).isoformat())], "hasNextPage": False}

    monkeypatch.setattr(sk.time, "monotonic", lambda: elapsed)
    report = sk.collect(store, NOW, get, pause=pause, key="paid", clock=lambda: NOW + timedelta(seconds=elapsed))
    assert calls == [("nike-sk", 1), ("tipsport", 1), ("fortuna-sk", 1), ("nike-sk", 2)]
    assert report["calls"] == 4
    observed = NOW + timedelta(seconds=elapsed)
    assert observed == NOW + timedelta(seconds=62)
    assert store.data["offer"]["captured_at"] == observed.isoformat()
    offers = sk.load_offer(store, NOW + timedelta(minutes=5))
    assert cached in offers
    first = next(event for event in offers if event["event_id"] == "first")
    fresh = next(event for event in offers if event["event_id"] == "77")
    assert first["captured_at"] == NOW.isoformat()
    assert fresh["captured_at"] == observed.isoformat()
    assert fresh["source_updated_at"] == (NOW + timedelta(seconds=60)).isoformat()
    assert add_slovak([(row, record)], [fresh], NOW + timedelta(minutes=5)) == 1
    assert record["prematch_quote"]["odds_price_at"] == fresh["source_updated_at"]


def fixture(one, two, start="2026-11-30T12:00:00+00:00", ident="m"):
    return {"event_id": ident, "scheduled_at": start, "player1": {"id": ident + "1", "name": one},
            "player2": {"id": ident + "2", "name": two}}


@pytest.mark.parametrize("home,away,one,two,start", [
    ("Gauff Cori", "Putintseva Yulia", "Coco Gauff", "Yulia Putintseva", START),
    ("Shevchenko Alexander", "Shelton Ben", "Aleksandr Shevchenko", "Ben Shelton", START),
    ("Tirante T.A.", "De Minaur A.", "Thiago Agustin Tirante", "Alex de Minaur", "2026-11-30T11:00:00Z"),
    ("Dedura-Palomero Diego", "Faria Jaime", "Diego Dedura", "Jaime Faria", "2026-11-30T08:00:00Z"),
    ("Popyrin Al.", "Fritz T.", "Alexei Popyrin", "Taylor Fritz", START),
    ("Zhang Shuai", "Yaneva E.", "Shuai Zhang", "Elizara Yaneva", START),
    ("Diaz Acosta F.", "Mannarino A.", "Facundo Diaz Acosta", "Adrian Mannarino", START),
])
def test_ace_match_accepts_bookmaker_spelling_and_round_start(home, away, one, two, start):
    rows = offer(event(market(), home=home, away=away, startTime=start), book="tipsport")
    for row, order in ((fixture(one, two), {0: 0, 1: 1}), (fixture(two, one), {0: 1, 1: 0})):
        assert sk.match_ace_events(rows, [row])["m"][0][1] == order


@pytest.mark.parametrize("home,away,one,two,start", [
    ("Zverev M.", "Shelton B.", "Alexander Zverev", "Ben Shelton", START),  # the brother
    ("Gauff Cori", "Putintseva Yana", "Coco Gauff", "Yulia Putintseva", START),  # two uncertain players
    ("Gauff", "Putintseva Yulia", "Coco Gauff", "Yulia Putintseva", START),  # no given name
    ("Cerundolo F.", "Cerundolo F.", "Francisco Cerundolo", "Facundo Cerundolo", START),
    ("Gauff Cori", "Putintseva Yulia", "Coco Gauff", "Yulia Putintseva", "2026-11-30T18:30:00Z"),
    ("Minaur A.", "Fritz T.", "Taylor Fritz", "Alexei Popyrin", START),
])
def test_ace_match_refuses_other_people_and_other_days(home, away, one, two, start):
    rows = offer(event(market(), home=home, away=away, startTime=start))
    assert sk.match_ace_events(rows, [fixture(one, two)]) == {}


def test_ace_match_refuses_two_candidates():
    rows = offer(event(market(), home="Gauff Cori", away="Putintseva Yulia"))
    twice = [fixture("Coco Gauff", "Yulia Putintseva", ident=key) for key in ("a", "b")]
    assert sk.match_ace_events(rows, twice) == {}


def test_round_start_price_passes_the_publication_guard():
    import ace_api_price_policy as policy
    rows = offer(event(market(line=8.5), startTime="2026-11-30T11:00:00Z"), book="tipsport")
    cards, _ = sk.apply_offer([], sk.match_ace_events(rows, [model()]), [model()], lambda found: found, NOW,
                              ace_min_probability=.55, ace_min_cushion=0.)
    kept, _ = policy.filter_new_aces(cards, [], NOW, min_probability=.55, min_cushion=0.)
    assert len(kept) == 1 and kept[0]["ou_side"] == "over"
    started = datetime(2026, 11, 30, 11, 30, tzinfo=timezone.utc)  # the bookmaker's own start has passed
    assert policy.filter_new_aces(cards, [], started, min_probability=.55, min_cushion=0.)[0] == []
