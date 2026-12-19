"""Offline fixtures only; no provider, archive service or publication runtime."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json

import pytest

from issued_replay_clv import summarize_clv

START = datetime(2026, 12, 1, 21, tzinfo=timezone.utc)
ENTRY = START - timedelta(hours=6)
ACQUIRED = ENTRY - timedelta(minutes=5)


def issued(index, *, result="win", actual=START, provider="propline", tour="atp"):
    eid, source_id = f"internal-private-{index}", f"external-private-{index}"
    return {
        "day": "2026-12-01", "section": "top_daily", "event_id": eid, "selection_id": "selected-private",
        "tour": tour, "scheduled": START, "actual_start": actual, "issued": ENTRY,
        "market_captured": ACQUIRED, "market": "match_winner", "odds": 2.0, "other_odds": 1.8,
        "outcome": result, "book": "Exact Book", "provider": provider, "provider_event_id": source_id,
        "evidence": {
            "event_id": eid, "selection_id": "selected-private", "selection": "Fixture Selected",
            "scheduled_at": START.isoformat(), "odds": 2.0,
            "betting": {"odds_source": provider, "odds_bookmaker": "Exact Book",
                        "odds_provider_event_id": source_id, "odds_price_basis": "single_classical_book",
                        "captured_at": ACQUIRED.isoformat()},
            "players": {"player1": {"id": "other-private", "name": "Fixture Opponent"},
                        "player2": {"id": "selected-private", "name": "Fixture Selected"}},
            "two_way_match_winner": {"player1_odds": 1.8, "player2_odds": 2.0,
                                     "player1_t24_odds": 6, "player2_t24_odds": 5},
        },
    }


def archive(rows, t, *, odds=1.6, other=2.2, exact=True, upper=None, source="propline"):
    raw = {"schema": 1, "captured_at": t.isoformat(), "events": []}
    if source == "the_odds":
        raw["source"] = "the-odds-api"
    if upper is not None:
        raw["_archive_finished_at"] = upper.isoformat()
    for r in rows:
        rec = {"event_id": r["provider_event_id"], "commence_time": START.isoformat(),
               "home_team": "Fixture Opponent", "away_team": "Fixture Selected",
               "bookmakers": [{"key": "exactbook", "title": "Exact Book", "markets": [
                   {"key": "h2h", "last_update": (t - timedelta(minutes=1)).isoformat(),
                    "outcomes": [{"name": "Fixture Opponent", "price": other},
                                 {"name": "Fixture Selected", "price": odds}]},
               ]}]}
        if exact:
            rec["observed_at"] = t.isoformat()
        elif source == "propline":
            rec["captured_at"] = t.isoformat()
        raw["events"].append(rec)
    return source, raw


def summary(rows, captures):
    return summarize_clv(rows, captures)["overall"]


def test_exact_two_sided_clv_t24_and_no_raw_fields():
    rows = [issued(i, result="win" if i < 21 else "loss",
                   tour="Private Tournament Name") for i in range(30)]
    close = archive(rows, START - timedelta(minutes=15))
    physical_t24 = archive(rows, START - timedelta(hours=24), odds=2.2, other=1.68)
    report = summarize_clv(rows, [physical_t24, close])
    overall = report["overall"]
    assert overall["issued_n"] == overall["close_n"] == overall["verified_actual_start_n"] == 30
    assert overall["exact_event_capture_n"] == 30 and overall["archive_finish_bound_n"] == 0
    metrics = overall["metrics"]
    assert metrics["clv_pct"] == {"decided": 30, "mean": 25.0, "positive_rate": 1.0}
    assert metrics["positive_clv"] == {"decided": 30, "hit_rate": .7}
    assert metrics["nonpositive_clv"] == {"decided": 0, "hit_rate": None}
    assert metrics["t24_to_issue_pct"]["mean"] == 10.0
    assert metrics["t24_to_close_pct"]["mean"] == 37.5
    assert metrics["fair_clv_pp"]["mean"] == pytest.approx((2.2 / 3.8 - 1.8 / 3.8) * 100, abs=1e-5)
    assert set(report["groups"]["tour"]) == {"other"}
    aggregate = json.dumps(report)
    for prohibited in ("Fixture", "private", "Exact Book", "Private Tournament Name", "external"):
        assert prohibited not in aggregate


def test_threshold_does_not_count_void_pending_or_other_metric_subgroup():
    rows = [issued(i, result="win" if i < 29 else "void" if i == 29 else "pending") for i in range(31)]
    result = summary(rows, [archive(rows, START - timedelta(minutes=15))])
    assert result["close_n"] == 31
    assert result["metrics"]["clv_pct"]["decided"] == 29
    assert result["metrics"]["clv_pct"]["mean"] is None
    assert result["metrics"]["positive_clv"]["hit_rate"] is None


@pytest.mark.parametrize("mutation", ["source", "event", "book", "guess_name", "kickoff", "no_quote_clock", "conflict", "live"])
def test_strict_matching_refuses_even_very_similar_false_joins(mutation):
    row = issued(1)
    source, raw = archive([row], START - timedelta(minutes=15))
    event = raw["events"][0]
    book = event["bookmakers"][0]
    market = book["markets"][0]
    if mutation == "source":
        source = "the_odds"
        raw["source"] = "the-odds-api"
    elif mutation == "event":
        event["event_id"] += "-similar"
    elif mutation == "book":
        book["title"] = "Exact BOOK"
    elif mutation == "guess_name":
        event["away_team"] = market["outcomes"][1]["name"] = "F. Selected"
    elif mutation == "kickoff":
        event["commence_time"] = (START + timedelta(minutes=1)).isoformat()
    elif mutation == "no_quote_clock":
        del market["last_update"]
    elif mutation == "conflict":
        clone = deepcopy(market)
        clone["outcomes"][1]["price"] = 1.7
        book["markets"].append(clone)
    elif mutation == "live":
        event["live"] = True
    assert summary([row], [(source, raw)])["close_n"] == 0


def test_raw_snapshot_with_ids_but_no_immutable_names_cannot_join():
    row = issued(1)
    del row["evidence"]["players"]["player1"]["name"]
    assert summarize_clv([row], [archive([row], START - timedelta(minutes=15))])["gaps"] == {
        "missing_immutable_participants": 1,
    }


def test_native_t24_ignored_but_exact_t24_to_issue_without_any_close_works():
    rows = [issued(i) for i in range(30)]
    late = archive(rows, START - timedelta(minutes=15))
    assert summary(rows, [late])["metrics"]["t24_to_issue_pct"]["decided"] == 0
    early = archive(rows, START - timedelta(hours=24), odds=2.1)
    report = summary(rows, [early])
    assert report["close_n"] == 0
    assert report["metrics"]["t24_to_issue_pct"]["mean"] == 5.0
    assert report["metrics"]["t24_to_close_pct"]["mean"] is None


def test_archive_interval_is_prestart_safe_and_measured_with_fallback():
    early, late = START - timedelta(minutes=16), START - timedelta(minutes=6)
    row = issued(1, actual=None)
    bounds = archive([row], early, exact=False, upper=late)
    result = summary([row], [bounds])
    assert result["archive_finish_bound_n"] == result["scheduled_start_buffered_n"] == 1
    assert result["verified_actual_start_n"] == result["exact_event_capture_n"] == 0
    for bounds in [
        archive([row], early, exact=False, upper=START - timedelta(minutes=5)),
        archive([row], START - timedelta(minutes=91), exact=False, upper=late),
        archive([row], early, exact=False),
        archive([row], early, exact=False, upper=early - timedelta(seconds=1)),
    ]:
        assert summary([row], [bounds])["close_n"] == 0


def test_the_odds_bounded_archive_never_claims_batch_started_was_capture():
    row = issued(1, provider="the_odds")
    same = archive([row], START - timedelta(minutes=30), source="the_odds", exact=False)
    report = summarize_clv([row], [same])
    assert report["overall"]["close_n"] == 0
    assert report["archive_inventory"]["the_odds_event_capture_missing"] == 1
    same[1]["_archive_finished_at"] = (START - timedelta(minutes=28)).isoformat()
    assert summary([row], [same])["archive_finish_bound_n"] == 1


def test_actual_start_clips_late_after_early_kickoff_and_exact_preferred():
    row = issued(1, actual=START - timedelta(minutes=20))
    in_play = archive([row], START - timedelta(minutes=18))
    assert summary([row], [in_play])["close_n"] == 0
    actual = archive([row], START - timedelta(minutes=30))
    bounded = archive([row], START - timedelta(minutes=25), exact=False, upper=START - timedelta(minutes=23))
    assert summary([row], [bounded, actual])["exact_event_capture_n"] == 1


def test_overlapping_nonidentical_intervals_and_different_book_ids_abstain():
    row = issued(1)
    a = archive([row], START - timedelta(minutes=31), exact=False, upper=START - timedelta(minutes=20))
    b = archive([row], START - timedelta(minutes=25), odds=1.65, exact=False,
                upper=START - timedelta(minutes=17))
    assert summarize_clv([row], [a, b])["gaps"] == {"ambiguous_close": 1}
    b[1]["events"][0]["bookmakers"][0]["key"] = "another-exact-book-id"
    assert summarize_clv([row], [a, b])["gaps"] == {"ambiguous_book_identity": 1}


def test_mixed_aces_lines_and_wrong_side_never_substitute_exact_contract():
    row = issued(1)
    row["section"], row["market"] = "ace", "aces"
    row["evidence"]["ace_ou_probability_evidence"] = {
        "event_id": row["event_id"], "selection_id": row["selection_id"], "side": "under", "line": 6.5,
    }
    source, raw = archive([row], START - timedelta(minutes=30))
    market = raw["events"][0]["bookmakers"][0]["markets"][0]
    market["key"] = "player_aces"
    for side, line, price in (("Under", 7.5, 1.9), ("Over", 6.5, 1.7)):
        market.setdefault("outcomes", []).append({"name": side, "description": "Fixture Selected", "point": line, "price": price})
    assert summary([row], [(source, raw)])["close_n"] == 0
    market["outcomes"].append({"name": "Under", "description": "Fixture Selected", "point": 6.5, "price": 2.2})
    assert summary([row], [(source, raw)])["close_n"] == 1


def test_repeated_issued_identity_never_manufactures_denominator():
    row = issued(1)
    report = summarize_clv([row] * 30, [archive([row], START - timedelta(minutes=15))])
    assert report["gaps"] == {"duplicate_issued_identity": 29}
    assert report["overall"]["metrics"]["clv_pct"]["mean"] is None


def test_t24_direction_and_nonpositive_hit_each_have_fixed_decided_counts():
    rs = [issued(i, result="loss" if i >= 20 else "win") for i in range(30)]
    close = archive(rs, START - timedelta(minutes=15), odds=2.2)
    first = START - timedelta(hours=24)
    captures = [
        archive(rs[:10], first, odds=2.1), archive(rs[10:20], first, odds=2.0),
        archive(rs[20:], first, odds=1.9), close,
    ]
    metrics = summary(rs, captures)["metrics"]
    assert metrics["nonpositive_clv"] == {"decided": 30, "hit_rate": .66667}
    assert metrics["positive_clv"]["hit_rate"] is None
    directions = metrics["t24_to_issue_pct"]
    assert directions["positive_rate"] == directions["negative_rate"] == directions["unchanged_rate"] == .33333


def test_earlier_verified_schedule_is_a_tighter_proxy_not_proven_actual():
    row = issued(81, actual=None)
    row["scheduled"] = START - timedelta(minutes=20)
    eligible = archive([row], START - timedelta(minutes=31))
    book_proxy = summary([row], [eligible])
    assert book_proxy["scheduled_start_buffered_n"] == 1
    assert book_proxy["verified_actual_start_n"] == 0
    unsafe = archive([row], START - timedelta(minutes=23))
    assert summary([row], [unsafe])["close_n"] == 0


@pytest.mark.parametrize("node", ["event", "book", "market", "outcome"])
@pytest.mark.parametrize("flags", [{"isLive": True}, {"live": "true"}, {"active": False}, {"suspended": True}])
def test_replay_rejects_explicit_unavailable_state_at_every_level(node, flags):
    row = issued(1)
    source, raw = archive([row], START - timedelta(minutes=25))
    event = raw["events"][0]
    book = event["bookmakers"][0]
    market = book["markets"][0]
    {"event": event, "book": book, "market": market, "outcome": market["outcomes"][0]}[node].update(flags)
    assert summary([row], [(source, raw)])["close_n"] == 0


def test_replay_explicit_american_format_is_normalized_and_legacy_ambiguity_fails_closed():
    rows = [issued(i) for i in range(30)]
    t = START - timedelta(minutes=25)
    source, raw = archive(rows, t, odds=150, other=-222)
    assert summary(rows, [(source, raw)])["close_n"] == 0
    raw["odds_format"] = "american"
    result = summary(rows, [(source, raw)])
    assert result["close_n"] == len(rows)
    assert result["metrics"]["clv_pct"]["mean"] == -20.0

    # A numerical +100 is possible in American odds and could otherwise look
    # like 100.0 decimal. Require an explicit quote format for this edge.
    legacy = archive(rows, t, odds=100, other=100)
    assert summary(rows, [legacy])["close_n"] == 0
    legacy[1]["odds_format"] = "american"
    assert summary(rows, [legacy])["metrics"]["clv_pct"]["mean"] == 0.0

    raw["events"][0]["bookmakers"][0]["markets"][0]["odds_format"] = "decimal"
    assert summary(rows, [(source, raw)])["close_n"] == 29


def test_invalid_explicit_observation_does_not_fall_back_to_archive_interval():
    row = issued(1)
    source, raw = archive([row], START - timedelta(minutes=25), exact=False,
                          upper=START - timedelta(minutes=20))
    assert summary([row], [(source, raw)])["close_n"] == 1
    raw["events"][0]["observed_at"] = "unparseable"
    assert summary([row], [(source, raw)])["close_n"] == 0
    assert summarize_clv([row], [(source, raw)])["archive_inventory"]["propline_event_capture_missing"] == 1


def test_freshness_per_unique_issued_pick():
    r = issued(7)
    t = START - timedelta(minutes=10)
    snapshots = [archive([r], t), archive([r], START), archive([r], t)]
    def audit():
        return summarize_clv([r, r], snapshots)["propline_freshness_120s"]
    assert audit()["T-10"] == {"issued": 1, "fresh": 1}
    assert audit()["T-2"] == {"issued": 1, "no_fresh_evidence": 1}
    snapshots.append(archive([r], t, odds=1.7))
    assert audit()["T-10"]["ambiguous"] == 1
