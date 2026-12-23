from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import gzip
import json
import math
from types import SimpleNamespace

import pytest
import rank_feature_inputs as inputs

from tbt.data.atp_rank_history import ATPRankHistory
from tbt.data.weekly_rank_lists import COLUMNS, parse_list
from tbt.data.wta_rank_history import WTARankHistory

END = date(2026, 6, 8)
NEXT = END + timedelta(days=7)
CLASSES = {"atp": ATPRankHistory, "wta": WTARankHistory}


def history(tour, extra=()):
    rows = [{"date": END, "rank": i, "points": 5000 - i, "name": f"Player Number{i}",
             "sackmann_player_id": str(i)} for i in range(1, 251)]
    return CLASSES[tour](rows + list(extra))


def weekly(day, changes=None, shift=0):
    rows = {i: [i, f"Player Number{i}", "XXX", i + shift, 5000 - i] for i in range(1, 251)}
    rows.update(changes or {})
    return day, [row for row in rows.values() if row]


def features(target, tour, day, p1, p2):
    match = SimpleNamespace(
        tour=tour, scheduled_at=datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc),
        player1_id="x", player1_name=p1, player2_id="y", player2_name=p2)
    return target.features_for_match(match)


@pytest.mark.parametrize("tour", CLASSES)
def test_archive_continues_and_uses_only_earlier_lists(tour):
    target = history(tour)
    changed = {5: [5, "Player Number5", "XXX", 251, 10]}
    report = target.extend_with_weekly_lists([weekly(END), weekly(NEXT, changed)])
    assert report["status"] == "extended" and report["latest_date"] == str(NEXT)
    known, value = f"{tour}_hist_known_both", f"{tour}_hist_rank_advantage"
    same_day = features(target, tour, NEXT, "Player Number5", "Player Number9")
    assert same_day[value] == pytest.approx(math.log1p(9) - math.log1p(5))
    after = features(target, tour, NEXT + timedelta(days=1), "Player Number5", "Player Number9")
    assert after[value] == pytest.approx(math.log1p(9) - math.log1p(251))
    late = features(target, tour, NEXT + timedelta(days=15), "Player Number5", "Player Number9")
    assert late[known] == 0


@pytest.mark.parametrize("tour", CLASSES)
def test_disagreeing_sources_change_nothing(tour):
    target = history(tour)
    before = {key: list(days) for key, days in target._dates.items()}
    report = target.extend_with_weekly_lists([weekly(END, shift=5), weekly(NEXT)])
    assert report["status"] == "sources_disagree"
    assert target._dates == before
    assert target.extend_with_weekly_lists([weekly(NEXT)])["status"] == "no_shared_date"


@pytest.mark.parametrize("tour", CLASSES)
def test_other_spelling_is_found_and_namesake_refused(tour):
    target = history(tour)
    changes = {7: [7, "Coco Number7", "XXX", 7, 4993],          # same place, points and surname
               8: [8, "Player Number9", "XXX", 200, 1], 9: None}  # another person called Number9
    report = target.extend_with_weekly_lists([weekly(END, changes), weekly(NEXT, changes)])
    assert (report["renamed_players"], report["refused_players"]) == (1, 1)
    day = NEXT + timedelta(days=10)  # the archive itself is too old by then
    known = f"{tour}_hist_known_both"
    assert features(target, tour, day, "Player Number7", "Player Number20")[known] == 1
    assert features(target, tour, day, "Coco Number7", "Player Number20")[known] == 1
    assert features(target, tour, day, "Player Number9", "Player Number20")[known] == 0


@pytest.mark.parametrize("tour", CLASSES)
def test_newcomer_does_not_take_over_an_archive_namesake(tour):
    old = [{"date": END - timedelta(days=700), "rank": 40, "points": 900, "name": "Alex Smith",
            "sackmann_player_id": "901"}]
    target = history(tour, old)
    before = {key: list(days) for key, days in target._dates.items() if key.endswith(("alex smith", "id:901"))}
    changes = {999: [999, "Alex Smith", "XXX", 700, 3], 998: [998, "New Person", "XXX", 701, 2]}
    later = {**changes, 998: [998, "New Person", "XXX", 600, 9]}
    second = NEXT + timedelta(days=7)
    target.extend_with_weekly_lists([weekly(END), weekly(NEXT, changes), weekly(second, later)])
    assert before and all(target._dates[key] == days for key, days in before.items())
    day, known = NEXT + timedelta(days=1), f"{tour}_hist_known_both"
    assert features(target, tour, day, "Alex Smith", "Player Number20")[known] == 0
    assert features(target, tour, day, "New Person", "Player Number20")[known] == 1
    # A newcomer keeps getting every later list, not only the first one.
    newest = features(target, tour, second + timedelta(days=1), "New Person", "Player Number20")
    assert newest[f"{tour}_hist_rank_advantage"] == pytest.approx(math.log1p(20) - math.log1p(600))


def test_two_archive_players_with_one_name_stay_unknown():
    twin = [{"date": END, "rank": 240, "points": 2, "name": "Player Number3", "sackmann_player_id": "900"}]
    target = history("wta", twin)
    target.extend_with_weekly_lists([weekly(END), weekly(NEXT)])
    assert target._dates["id:3"] == [END]
    assert NEXT not in target._dates["name:player number3"]


def test_unclear_lists_are_refused():
    rows = weekly(NEXT)[1]
    good = {"schema": 1, "tour": "atp", "date": str(NEXT), "columns": COLUMNS, "rows": rows}
    assert parse_list(good)[:2] == ("atp", NEXT)
    for bad in ({**good, "schema": 2}, {**good, "rows": rows[:50]},
                {**good, "rows": rows + rows[:1]}, {**good, "rows": [[1, "A", "", "1", 1]] + rows[1:]}):
        with pytest.raises(ValueError):
            parse_list(bad)


def stored(tmp_path):
    values = [{"schema": 1, "tour": tour, "date": str(day), "columns": COLUMNS, "rows": weekly(day)[1]}
              for tour in CLASSES for day in (END, NEXT)]
    path = tmp_path / inputs.WEEKLY_LISTS_FILE
    path.write_bytes(gzip.compress(json.dumps(values).encode()))
    return path


def test_frozen_training_reads_only_its_own_copy(tmp_path, monkeypatch):
    def live(*_):
        raise AssertionError("live source")
    monkeypatch.setattr(inputs, "gh", live)
    report = inputs._extend_with_weekly_lists("r", stored(tmp_path), True, history("atp"), history("wta"))
    assert report["atp"]["status"] == report["wta"]["status"] == "extended"
    missing = inputs._extend_with_weekly_lists("r", tmp_path / "none.gz", True, None, None)
    assert missing == {"status": "not_frozen_with_this_training"}
    (tmp_path / "broken.gz").write_bytes(b"broken")
    with pytest.raises(OSError):
        inputs._extend_with_weekly_lists("r", tmp_path / "broken.gz", True, None, None)


def test_failed_live_download_keeps_the_archive_and_drops_old_copy(tmp_path, monkeypatch):
    path = stored(tmp_path)

    def broken(*_):
        raise RuntimeError("offline")
    monkeypatch.setattr(inputs, "gh", broken)
    report = inputs._extend_with_weekly_lists("r", path, False, history("atp"), history("wta"))
    assert report == {"status": "unavailable", "reason": "RuntimeError"}
    assert not path.exists()
