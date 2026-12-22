import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from raptor_replay import replay


@pytest.fixture
def sample():
    row = dict(id="m", tour="atp", day=dt.date(2026, 1, 2), group="Challenger/WTA125",
               winner="a", p=(("b", "Boris North"), ("a", "Adam South")),
               tournament_id="tid", round_name="Final",
               st=dict(total_sets=2, p1_games_won=5, p2_games_won=12, p1_set1_games=2,
                       p1_set2_games=3, p2_set1_games=6, p2_set2_games=6, p1_aces=1))
    item = dict(id=1, has_stats=True, date="2026-01-02", round="final",
                tournament=dict(edition_id=7, circuit="atp", level="challenger"),
                winner=dict(name="Adam South", player_id="w"), loser=dict(name="Boris North", player_id="l"),
                score="6-2 6-3", score_status="completed")
    detail = dict(match_id=1, source_derived=False, winner=dict(aces=4, double_faults=0),
                  loser=dict(aces=1, double_faults=5))
    pages = [dict(account="raptor:main", responses={"matches/x": dict(data=[item]), "stats/1": dict(data=detail)})]
    links = dict(atp=dict(players=dict(w="a", l="b"), editions={"7": ["tid", 2026]}))
    return pages, row, links, item, detail


def test_replay(sample):
    pages, row, links, _, _ = sample
    assert replay(pages, [row])["main"]["new_fields"] == 0
    report = replay(pages, [row], links)["main"]
    assert report["new_fields"] == 3 and report["completed"] == 1
    row["st"].update(p2_aces=4, p2_double_faults=0, p1_double_faults=5)
    assert replay(pages, [row], links)["main"]["new_fields"] == 0


@pytest.mark.parametrize("reason", ["player_ids", "round", "score", "edition", "level", "detail_rejected"])
def test_quarantine(sample, reason):
    pages, row, links, item, detail = sample
    if reason == "player_ids":
        item["loser"]["player_id"] = "w"
    elif reason == "round":
        item["round"] = "sf"
    elif reason == "score":
        item["score"] = "6-3 6-2"
    elif reason == "edition":
        item["tournament"]["edition_id"] = 9
    elif reason == "level":
        item["tournament"]["level"] = "itf"
    else:
        detail["loser"]["aces"] = 2
    report = replay(pages, [row], links)["main"]
    assert report["legacy_fields"] == 3 and report["new_fields"] == 0
    assert report[reason if reason == "detail_rejected" else "reject_" + reason] == 1


def test_complete_card_still_audited(sample):
    pages, row, links, _, _ = sample
    row["st"].update(p2_aces=4, p2_double_faults=0, p1_double_faults=5)
    del row["st"]["p2_set2_games"]
    report = replay(pages, [row], links)["main"]
    assert report["existing_agree"] == 4 and report["reject_missing_set_score"] == 1
    assert report["new_fields"] == report["exact"] == 0


def test_listing_filter_measures_pages_separately_from_writes(sample):
    pages, row, _, _, _ = sample
    responses = pages[0]["responses"]
    responses["matches/2026-01/x/"] = responses.pop("matches/x")
    responses["matches/2025-08/x/"] = {"data": []}
    report = replay(pages, [row], as_of=dt.date(2026, 1, 21))["main"]
    assert report["matches_pages"] == 2 and report["retained_pages"] == 1
    assert report["retained_gap_fields"] == report["consistent_gap_fields"] == 3
    assert not report["new_fields"]
