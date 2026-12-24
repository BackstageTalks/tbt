"""Winner predictions next to the TT offer: checks, member rules and results."""
import copy
import json
import pytest
from datetime import datetime, timedelta, timezone
from tbt.services.tt_board import card_rule, limited, limited_winners, member_offer, results_view, MAX_BODY, MAX_DAILY, MAX_WINNERS, today_total, validate, validate_cards

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)


def row(rank=1, **extra):
    return {"players": ["a", "b"], "rank": rank, "side": 1, "probability": .86, "score": None, "books": [],
            "start": "2026-12-23T15:00:00Z", "observed": "2026-12-23T09:00:00Z", **extra}


def board(rows, **extra):
    return {"day": "2026-12-23", "generated": NOW.isoformat(), "items": [], "history": {}, "winners": {"2026-12-23": rows}, **extra}


def test_accepted_with_and_without_winners():
    for b in (board([row(books=[{"book": "Niké SK", "price": 1.05}]), row(2)]), board([row(n) for n in range(1, 111)]),
              {k: v for k, v in board([]).items() if k != "winners"}):
        assert validate(copy.deepcopy(b), NOW) == b


@pytest.mark.parametrize("rows", [
    [row(2)], [row(price=1.5)], [row(probability=.4)], [row(observed="2026-12-23T15:00:00Z")], [row(score=[2, 2])],
    [row(start="2026-12-24T15:00:00Z")], [row(books=[{"book": "X", "price": 1.2}])], [row(books=[{"book": "Niké SK", "price": 1}])],
    [row(books=[{"book": "Niké SK", "price": 1.2}] * 2)], [row(n) for n in range(1, 112)], "x"])
def test_bad_rows_are_rejected(rows):
    with pytest.raises(ValueError):
        validate(board(rows), NOW)


def test_members_get_only_their_rows():
    b = {"items": [{"rank": 1}], "winners": [{"rank": 1}, {"rank": 2}, {"rank": 3}]}
    cut = limited_winners(limited(b, "all"), 1)
    assert cut == {"items": [{"rank": 1}], "winners": [{"rank": 1}], "winners_locked": 2}
    assert limited_winners(b, "locked")["winners"] == [] and limited_winners(b, "locked")["winners_locked"] == 3
    assert limited_winners(b, "hidden")["winners_locked"] == 0
    assert limited_winners({"items": []}, "all") == {"items": [], "winners": [], "winners_locked": 0}


def test_locked_overlap_counts_once():
    r = [{"start": str(n), "players": ["a", "b"]} for n in range(4)]
    b = {"items": r[:3], "winners": r[1:]}
    assert today_total(b, (1, "locked")) == 4 and today_total(b, ("all", "hidden")) == 3 and today_total({}, ("all", "all")) == 0


def test_match_moved_to_top_leaves_the_offer_but_not_the_results():
    top = {"players": ["a", "b"], "rank": 1, "side": 0, "probability": .8, "score": [3, 1], "price": 1.5, "book": "Niké SK",
           "start": "2026-12-23T15:00:00Z", "observed": "2026-12-23T09:00:00Z"}
    day = [row(score=[3, 1]), row(2, players=["c", "d"]), row(3, players=["e", "f"])]
    full = board(day, items=[top], generated="2026-12-23T18:00:00+00:00")
    validate(copy.deepcopy(full), datetime(2026, 12, 23, 18, tzinfo=timezone.utc))
    today = {**full, "winners": day}
    ranks = lambda *rules: [r["rank"] for r in member_offer(today, rules)["winners"]]
    assert ranks("all", "all") == [2, 3] and member_offer(today, ("all", "all"))["total"] == 3
    assert ranks("all", 2) == [2]                                          # no extra row beyond the member's ranks
    assert ranks("locked", "all") == ranks("hidden", "all") == [1, 2, 3]   # TOP is closed: LOCKS keeps the row
    kept = results_view(full, NOW, None)["winners"]
    assert sorted(r["rank"] for r in kept) == [1, 2, 3] and [r["side"] for r in kept if r["score"]] == [1]


def test_a_year_at_both_limits_passes_the_transport():
    books = [{"book": "Niké SK", "price": 1.5}, {"book": "Tipsport", "price": 1.6}]
    names = ["Przemyslaw Walaszek", "Krzysztof Kolodziejczyk"]
    def day(n):
        at = lambda hour: (NOW - timedelta(days=n)).replace(hour=hour).isoformat()
        base = lambda rank: {"players": names, "rank": rank, "side": 1, "probability": .7654321098765432, "score": [1, 3],
                             "books": books, "start": at(9), "observed": at(8)}
        return ([{**base(r), "price": 1.55, "book": "Niké SK", "added": True} for r in range(1, MAX_DAILY + 1)],
                [base(r) for r in range(1, MAX_WINNERS + 1)])
    days = {str((NOW - timedelta(days=n)).date()): day(n) for n in range(366)}
    today = str(NOW.date())
    full = {"day": today, "generated": NOW.isoformat(), "items": days[today][0],
            "history": {k: v[0] for k, v in days.items() if k != today}, "winners": {k: v[1] for k, v in days.items()}}
    size = len(json.dumps(validate(full, NOW)).encode())
    assert 12_000_000 < size < MAX_BODY < 30 * 1024 * 1024, size


def test_unset_card_follows_top():
    tabs = {"daily": {"plans": {"rookie": "locked", "pro": 2}}, "winner": {"plans": {"pro": 5}}}
    validate_cards({"tabs": tabs})
    ui = {"dashboard": {"tt_hub": {"tabs": tabs}}}
    assert [card_rule(ui, "winner", p) for p in ("rookie", "pro", "elite", "admin")] == ["locked", 5, "all", "all"]
    assert card_rule(ui, "sets", "rookie") == "all"


def test_results_keep_predictions_apart_and_hide_open_ones():
    b = board([row(score=[1, 3]), row(2)])
    assert len(results_view(b, NOW, None)["winners"]) == 2 and results_view(b, NOW, None)["items"] == []
    assert len(results_view(b, NOW, None, True, False)["winners"]) == 1
    assert results_view({"items": []}, NOW, None)["winners"] == []
