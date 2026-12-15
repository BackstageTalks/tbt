import json
from audit_cdb_2026_coverage import census, FIELDS


def row(level, stats, winner="x", tour="atp"):
    return {"tour": tour, "tournament_level": level, "winner_id": winner, "stats_json": json.dumps(stats)}


def test_census_counts_pairs_full_and_skips():
    full = {f"p{i}_{f}": 0 for i in (1, 2) for f in FIELDS}
    pair = {f"p{i}_{f}": 1 for i in (1, 2) for f in ("service_points_won", "return_points_won")}
    res = census([row("Challenger", full), row("Challenger", pair), row("Challenger", {}),
                  row("ITF Men", pair), row("Challenger", full, winner=None), row("UTR Men", full)])
    ch = res["Challenger"]
    assert ch["n"] == 3 and ch["pair"] == 66.7 and ch["full"] == 33.3
    assert res["ALL"]["n"] == 4 and res["ALL_NO_ITF"]["n"] == 3 and res["ITF-M"]["pair"] == 100.0
