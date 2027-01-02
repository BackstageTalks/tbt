from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json

import unittest

from cdb_exact_candidate_freshness import review, source_box, validate_manifest, CORE


def candidate(i=0, source="tml", year=2021):
    return {
        "source": source, "year": year, "source_key": f"synthetic-{i}",
        "source_sha256": "1" * 64, "match_id": f"{i+1:024x}", "event_id": str(i+100),
        "players": ["11", "22"], "winner": "11", "tournament_id": "51",
        "scheduled_at": f"{year}-06-01T10:00:00+00:00", "winner_score": "6-4 6-4",
        "box": {"w_ace": 3, "w_df": 1, "w_svpt": 60, "w_1stIn": 40,
                "w_1stWon": 29, "w_2ndWon": 12, "l_ace": 2, "l_df": 2,
                "l_svpt": 62, "l_1stIn": 41, "l_1stWon": 27, "l_2ndWon": 9},
    }


def row(c):
    return {"match_id": c["match_id"], "tour": "atp", "scheduled_at": datetime(
            c["year"], 6, 1, 10, tzinfo=timezone.utc), "player1_id": "11",
            "player2_id": "22", "player1_name": "A Player", "player2_name": "B Player",
            "winner_id": "11", "tournament_id": "51", "tournament": "Challenger Test",
            "tournament_level": "Challenger", "status": "finished", "surface": "clay",
            "best_of": 3, "stats_json": {"p1_set1_games": 6, "p2_set1_games": 4,
             "p1_set2_games": 6, "p2_set2_games": 4}, "provider_context_json": {
             "_tbt_event_identity": {"event_id": c["event_id"], "status": "finished",
              "home": "11", "away": "22"}, "_tbt_provider_event_id": c["event_id"],
             "_tbt_source_category_id": "72", "_tbt_source_category_name": "ATP Challenger",
             "_tbt_statistics": {"status": "unavailable", "reason": "empty_whole_match_statistics"}}}


def test_exact_provisional_and_no_mutation():
    c = candidate()
    r = row(c)
    old = deepcopy(r)
    result = review(c, r)
    assert result["provisional_core_null_cells"] == 16
    assert result["provisional_primary_null_cells"] == 8
    assert result["provisional_new_quality_ready"] == 1
    assert r == old


def test_replay_and_populated_conflict():
    c = candidate()
    r = row(c)
    r["stats_json"].update(source_box(c)[1])
    assert review(c, r)["no_core_gap"] == 1
    r["stats_json"]["p1_aces"] = 99
    assert review(c, r)["held_populated_conflict"] == 1


def test_hold():
    cases = [
        ("held_native_identity_or_time", lambda r: r["provider_context_json"].update({"id": "999"})),
        ("held_native_identity_or_time", lambda r: r.update({"winner_id": "22"})),
        ("held_native_identity_or_time", lambda r: r.update({"scheduled_at": datetime(2021, 6, 1, 11, tzinfo=timezone.utc)})),
        ("held_canonical_scope", lambda r: r.update({"status": "retired"})),
        ("held_existing_provider_conflict", lambda r: r["provider_context_json"].update({"_tbt_statistics": {"reason": "provider_stat_conflict"}})),
        ("held_canonical_full_score_unproven", lambda r: r.update({"best_of": None})),
        ("held_canonical_full_score_unproven", lambda r: r["stats_json"].pop("p2_set2_games")),
    ]
    for reason, change in cases:
        c = candidate()
        r = row(c)
        change(r)
        assert review(c, r)[reason] == 1


def manifest():
    return {"schema": 1, "candidates": [candidate(i) for i in range(4)] + [
        candidate(i, "tennisstats", 2022) for i in range(4, 6)]}


def checked(m):
    b = json.dumps(m).encode()
    return validate_manifest(b, sha256(b).hexdigest())


def test_exact_six_scope_and_digest():
    m = manifest()
    assert len(checked(m)) == 6
    m["candidates"][0]["year"] = 2019
    with unittest.TestCase().assertRaises(ValueError):
        checked(m)
    with unittest.TestCase().assertRaises(ValueError):
        validate_manifest(json.dumps(manifest()).encode(), "a"*64)


def test_duplicate_and_invalid_source():
    m = manifest()
    m["candidates"][1]["event_id"] = m["candidates"][0]["event_id"]
    with unittest.TestCase().assertRaises(ValueError):
        checked(m)
    m = manifest()
    m["candidates"][0]["box"]["w_1stWon"] = 41
    with unittest.TestCase().assertRaises(ValueError):
        checked(m)
