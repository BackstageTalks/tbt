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
    picks, stats = sk.apply_offer([model()], rows, [model()], lambda found: found, NOW)
    assert stats == {"offer_events": 2, "matched_events": 1, "priced": 1, "line_not_qualified": 0}
    pick = picks[0]
    assert (pick["ou_side"], pick["market_line"], pick["odds"], pick["odds_bookmaker"]) == ("over", 10.5, 1.88, "Tipsport")
    assert verified_ace_odds(pick) == 1.88 and selected_ace_odds(pick) == (1.88, True)
    for field, value in (("odds_bookmaker", "Iná"), ("provider_id", 4), ("odds_market_id", None), ("market_line", 10)):
        assert verified_ace_odds({**pick, field: value}) is None


def test_line_without_cushion_never_becomes_a_pick():
    for bad in (market(line=11.5), market(line=12.5), market(line=13.5, under=None), market(over=1.4, under=None)):
        picks, stats = sk.apply_offer([model()], offer(event(bad)), [model()], lambda found: found, NOW)
        assert stats["priced"] == 0 and picks == [model()]
    under, _ = sk.apply_offer([], offer(event(market(line=14.5, over=3.0, under=1.6))), [model()], lambda f: f, NOW)
    assert (under[0]["ou_side"], under[0]["odds"]) == ("under", 1.6)


def test_identity_needs_both_players_and_the_start_time():
    for wrong in (event(market(), home="Zverev M."), event(market(), away="Shelton"),
                  event(market(), startTime="2026-11-30T14:00:00Z")):
        assert sk.match_events(offer(wrong), [model()]) == {}
    swapped = offer(event(market("HOME_ACES"), home="Shelton Ben", away="Zverev Alexander"))
    picks, _ = sk.apply_offer([], swapped, [model()], lambda found: found, NOW)
    assert picks[0]["market_line"] == 10.5


def test_publication_keeps_the_slovak_quote_for_results():
    pick = sk.apply_offer([], offer(event(market())), [model()], lambda found: found, NOW)[0][0]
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


def test_collector_books_calls_first_and_keeps_one_run_a_day():
    store = Store()
    pages = {"nike-sk": [event(market())], "tipsport": HTTPError("", 400, "", {}, None)}

    def get(book, page):
        assert store.saves and store.saves[0]["months"]["2026-11"] == sk.RUN_CAP
        if isinstance(pages.get(book), Exception):
            raise pages[book]
        return {"events": pages.get(book, []), "hasNextPage": book == "fortuna-sk"}

    result = sk.collect(store, NOW, get, pause=lambda _: None)
    assert (result["calls"], store.data["months"]["2026-11"]) == (8, 8)
    assert result["books"]["tipsport"]["status"] == "HTTP_400" and result["books"]["nike-sk"]["lines"] == 1
    assert result["matches_by_section"] == {"esa": 1, "dvojchyby": 0, "sety": 0, "gemy": 0, "vitaz": 0}
    assert list(store.pages) == ["pages/2026-11-30-042000-pulse-sk"]
    assert len(sk.load_offer(store, NOW + timedelta(hours=1))) == 1
    assert sk.load_offer(store, NOW + timedelta(hours=4)) == [] == sk.load_offer(Store(), NOW)

    day = datetime(2026, 12, 10, tzinfo=timezone.utc)
    assert sk.may_run(200, 0, day) and sk.may_run(200, 1, day) and not sk.may_run(300, 1, day)
    assert sk.may_run(460, 0, day) and not sk.may_run(470, 0, day)


def test_no_offer_leaves_the_model_selection_alone():
    def never(_):
        pytest.fail("no extra projection without a Slovak line")
    assert sk.apply_offer([model()], [], [model()], never, NOW)[0] == [model()]


def test_web_accepts_only_named_slovak_books_and_the_key_stays_in_one_workflow():
    root = Path(__file__).resolve().parents[1]
    web = (root / "web/app.js").read_text(encoding="utf-8")
    assert "const SLOVAK_BOOKS=['Niké','Tipsport','Fortuna SK','DOXXbet'];" in web
    assert "source==='pulse_sk'&&id===5" in web
    users = [p.name for p in (root / ".github/workflows").glob("*.yml") if "secrets.PULSE" in p.read_text(encoding="utf-8")]
    assert users == ["pulse-sk-offer.yml"]


def test_each_section_gets_its_open_markets_from_the_same_response():
    closed = market("TOTAL_SETS", line=2.5, isActive=False)
    found = sk.sections("tipsport", [event(market("TOTAL_GAMES", line=21.5), market("AWAY_DOUBLE_FAULTS", line=3.5), closed),
                                     event(market("TOTAL_GAMES"), home="A/B")], NOW)
    assert {name: len(rows) for name, rows in found.items()} == {"esa": 0, "dvojchyby": 1, "sety": 0, "gemy": 1, "vitaz": 0}
    assert found["gemy"][0]["prices"][0] == ["TOTAL_GAMES", "FULL_TIME", "OVER", 21.5, None, 1.85]


def test_failed_archive_keeps_the_offer_for_the_model():
    store = Store()
    store.archive = lambda *_: (_ for _ in ()).throw(RuntimeError("storage"))
    result = sk.collect(store, NOW, lambda book, page: {"events": [event(market())]}, pause=lambda _: None)
    assert result["archive"] == "RuntimeError" and len(sk.load_offer(store, NOW)) == 4


def test_admin_shows_the_monthly_count_until_the_next_month(table):
    from tbt.services import admin_quotas as q
    now = datetime(2026, 12, 13, 22, 9, tzinfo=timezone.utc)
    result = {"calls": 9, "used_this_month": 18, "books": {"nike-sk": {"status": "ok"}, "tipsport": {"status": "HTTP_429"}}}
    q.accept({"pulse": sk.quota_sample(result, now)}, now)

    def card(at):
        return next(row for row in q.report(at)["pools"] if row["id"] == "pulse")

    later = card(now + timedelta(hours=10))
    assert (later["plan"], later["used"], later["left"], later["state"]) == (500, 18, 482, "Posledné meranie")
    assert later["reset"] == later["period"]["end"] == "2027-01-01T00:00:00+00:00"
    assert card(datetime(2027, 1, 1, tzinfo=timezone.utc))["state"].startswith("Pred obnovou")
    broken = sk.quota_sample({**result, "books": {"nike-sk": {"status": "HTTP_401"}}}, now)
    assert broken["status"] == 401
