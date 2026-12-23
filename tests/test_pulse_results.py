from datetime import datetime, timezone
from urllib.error import HTTPError

import pytest

import pulse_results as pr

NOW = datetime(2026, 12, 22, 21, tzinfo=timezone.utc)


class Store:
    def __init__(self, used=0):
        self.data, self.files, self.saves = {"usage": {"2026-12": used}}, {}, []

    def save(self):
        self.saves.append(self.data["usage"]["2026-12"])

    def archive(self, name, obj):
        assert name not in self.files
        self.files[name] = obj


def row(i):
    return {"eventId": str(i), "startTime": "2026-12-01T10:00:00Z", "league": "ITF M15 Test", "home": "Secret Name",
            "metrics": {"aces": {"home": 3, "away": 0}, "Secret Name": 1}, "markets": [{"canonicalMarket": "MATCH_RESULT"}]}


def run(store, books, pages, get, feed="results", **extra):
    clock = [0.0]
    waits = []

    def pause(seconds):
        waits.append(seconds)
        clock[0] += seconds
    return pr.collect(store, NOW, books, feed, pages, get=get, pause=pause, key="k", tick=lambda: clock[0],
                      **{"clock": lambda: NOW, **extra}), waits


def test_reads_to_the_last_page_one_call_a_minute_and_archives_everything():
    store = Store()
    result, waits = run(store, ["bet365", "onexbet"], 300,
                        lambda b, f, p, k: {"results": [row(p)], "total": 12, "hasNextPage": p < 12})
    assert result["calls"] == 24 and store.saves == [1200, 24]
    assert waits == [pr.GAP] * 11  # both bookmakers share each pause
    assert sum(len(page["rows"]) for f in store.files.values() for page in f["pages"]) == 24
    assert result["books"]["bet365"]["files"] == 2 and result["books"]["bet365"]["itf"] == 12


def test_log_has_field_names_but_no_players():
    result, _ = run(Store(), ["bet365"], 1, lambda b, f, p, k: {"results": [row(1)]})
    assert result["books"]["bet365"]["fields"]["metrics.aces.home"] == 1
    assert "Secret" not in str(result)


def test_unknown_prefix_costs_one_call_and_others_continue():
    def get(book, feed, page, key):
        if book == "mozzart":
            raise HTTPError("u", 404, "no", {}, None)
        return {"results": [row(1)], "hasNextPage": False}
    result, _ = run(Store(), ["mozzart", "bet365"], 5, get)
    assert result["calls"] == 2 and result["books"]["mozzart"]["status"] == "HTTP_404" and result["status"] == "ok"


def test_bookmakers_of_the_offer_are_not_read():
    assert not set(pr.BOOKS) & {"nike-sk", "tipsport", "fortuna-sk"}


def test_shared_plan_counts_the_offer_calls():
    result, _ = run(Store(), ["bet365"], 5, lambda b, f, p, k: {"results": [row(p)], "hasNextPage": True},
                    other=pr.PLAN - 2)
    assert result["calls"] == 2 and result["books"]["bet365"]["status"] == "run_cap"


def test_new_month_stops_and_saves_what_was_read():
    times = iter([NOW, NOW, datetime(2027, 1, 1, tzinfo=timezone.utc)])
    store = Store()
    result, _ = run(store, ["bet365"], 5, lambda b, f, p, k: {"results": [row(p)], "hasNextPage": True},
                    clock=lambda: next(times))
    assert result["calls"] == 2 and result["books"]["bet365"]["status"] == "time_cap" and len(store.files) == 1


def test_deadline_leaves_time_to_save():
    def get(book, feed, page, key):
        get.n += 1
        if get.n % 2:
            raise HTTPError("u", 429, "busy", {}, None)
        return {"results": [row(page)], "hasNextPage": True}
    get.n = 0
    store = Store()
    result, waits = run(store, ["bet365"], 300, get)
    assert sum(waits) <= pr.DEADLINE + pr.GAP and result["books"]["bet365"]["status"] == "time_cap"
    assert sum(len(f["pages"]) for f in store.files.values()) == result["books"]["bet365"]["rows"]


def test_month_cap_stops_before_any_call():
    result, _ = run(Store(pr.PLAN), ["bet365"], 1, lambda *a: pytest.fail("called"))
    assert result == {"status": "month_cap", "calls": 0, "used_this_month": pr.PLAN, "books": {}}


@pytest.mark.parametrize("books,pages", [(["x"], 1), ([], 1), (["bet365"], 0), (["bet365"], 301)])
def test_invalid_request_is_refused(books, pages):
    with pytest.raises(ValueError):
        run(Store(), books, pages, lambda *a: pytest.fail("called"))


def test_daily_run_stops_at_the_matches_of_the_previous_run():
    def feed(newest):
        return lambda b, f, p, k: {"results": [row(i) for i in range(newest - 20 * (p - 1), newest - 20 * p, -1)],
                                   "hasNextPage": True}
    store = Store()
    store.data["seen"] = {"bet365": [str(i) for i in range(1000, 980, -1)]}
    result, _ = run_later(store, feed(1050))
    assert result["books"]["bet365"]["status"] == "caught_up" and result["calls"] == 3
    assert store.data["seen"]["bet365"][0] == "1050"


def test_interrupted_run_keeps_the_old_mark_and_prices_have_none():
    store = Store()
    store.data["seen"] = {"bet365": ["1"] * 20}
    run(store, ["bet365"], 2, lambda b, f, p, k: {"results": [row(100 + p)], "hasNextPage": True})
    assert store.data["seen"]["bet365"] == ["1"] * 20
    prices = Store()
    run(prices, ["ps3838"], 1, lambda b, f, p, k: {"events": [row(1)]}, feed="events")
    assert "seen" not in prices.data


def test_short_first_run_leaves_no_mark_and_the_known_archive_ends_the_reading():
    store = Store()
    run(store, ["bet365"], 1, lambda b, f, p, k: {"results": [row(p)], "hasNextPage": True})
    assert store.data["seen"] == {}

    def get(book, feed, page, key):
        return {"results": [{**row(page), "createdAt": f"2026-12-{25 - page}T08:00:00Z"}], "hasNextPage": True}
    result, _ = run_later(store, get)
    assert result["calls"] == 3 and result["books"]["bet365"]["status"] == "caught_up"
    assert store.data["seen"]["bet365"] == ["1"]


def run_later(store, get):
    store.files.clear()
    return run(store, ["bet365"], 60, get)


def test_archive_cutoff_never_shortens_the_price_reading():
    old = {**row(1), "createdAt": "2026-12-01T08:00:00Z"}
    result, _ = run(Store(), ["bet365"], 3, lambda b, f, p, k: {"events": [old], "hasNextPage": p < 3}, feed="events")
    assert result["calls"] == 3


def test_owner_sets_the_plan_without_a_code_change(monkeypatch):
    monkeypatch.setenv("PULSE_MONTH_PLAN", "30000")
    page = lambda b, f, p, k: {"results": [row(p)], "hasNextPage": True}  # noqa: E731
    assert run(Store(20_000), ["bet365"], 1, page)[0]["status"] == "month_cap"
    assert run(Store(19_999), ["bet365"], 1, page)[0]["calls"] == 1
    monkeypatch.setenv("PULSE_MONTH_PLAN", "vela")
    with pytest.raises(ValueError):
        run(Store(), ["bet365"], 1, page)


def test_only_changed_prices_are_stored_again():
    def price(i, odds, at):
        return {**row(i), "updatedAt": at, "markets": [{"canonicalMarket": "MATCH_RESULT", "odds": odds, "lastUpdated": at}]}

    def once(store, *rows):
        store.files.clear()
        run(store, ["ps3838"], 1, lambda b, f, p, k: {"events": list(rows)}, feed="events")
        page = next(iter(store.files.values()))["pages"][0]
        return [r["eventId"] for r in page["rows"]], page["unchanged"]
    store = Store()
    assert once(store, price(1, 1.5, "a"), price(2, 2.0, "a")) == (["1", "2"], [])
    assert once(store, price(1, 1.5, "b"), price(2, 2.1, "b")) == (["2"], ["1"])
    assert once(store, {**price(1, 1.5, "c"), "startTime": "2026-12-02T10:00:00Z"}) == (["1"], [])
    assert set(store.data["prices"]["ps3838"]) == {"1"}


def test_feeds_run_side_by_side_and_count_each_other(monkeypatch):
    import sys
    import types
    text = (pr.__file__.replace("scripts/pulse_results.py", ".github/workflows/pulse-results.yml"))
    assert "group: pulse-results-${{ inputs.feed }}" in open(text, encoding="utf-8").read()
    used = {"pulse-sk": 5, "pulse-results": 7, "pulse-prices": 11}
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    state = lambda name: types.SimpleNamespace(name=name, data={"usage": {pr.KEY: {month: used[name]}} if name == "pulse-sk" else {month: used[name]}})  # noqa: E731
    monkeypatch.setitem(sys.modules, "tennis_state", types.SimpleNamespace(State=state))
    seen = []
    monkeypatch.setattr(pr, "collect", lambda s, now, books, feed, pages, other: seen.append((s.name, other)) or {"status": "ok"})
    for feed in ("results", "events"):
        monkeypatch.setattr(sys, "argv", ["x", "--feed", feed])
        pr.main()
    assert seen == [("pulse-results", 16), ("pulse-prices", 12)]
