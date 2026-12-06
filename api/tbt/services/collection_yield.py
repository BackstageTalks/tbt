"""Classify independently useful statistics and evaluate hourly collection yield."""
from collections import Counter
import hashlib

# Runner-local, per-match input. Do not list it in Actions artifacts.
PRIVATE_EXTRAS_EXPECTED = "_private_extras_readback_input.json"

# New observations per attempted call, shared by reports and historical pilots.
TARGETS = {"serve": 2, "bp": 1, "ace_df": 3, "extras": 0.5}
IMPORTANCE = {"serve": "kritická", "bp": "kritická", "ace_df": "vysoká", "extras": "nízka"}
STATS = "/api/tennis/event/{id}/statistics"
MARKETS = "/api/tennis/event/{id}/odds/{id}/all"
PBP = "/api/tennis/event/{id}/point-by-point"


def purpose(field):
    metric = field.partition("_")[2]
    if metric in ("break_points_won", "break_point_return_win", "break_point_serve_win"):
        return "bp"
    if metric in ("aces", "double_faults"):
        return "ace_df"
    return "serve"


def paid_units(before, after):
    # break_points_won and break_point_return_win are the same return-side rate.
    added = {key for key, value in after.items() if value is not None and before.get(key) is None}
    normalized = {key.replace("_break_points_won", "_break_point_return_win") for key in added}
    existing = {key.replace("_break_points_won", "_break_point_return_win")
                for key, value in before.items() if value is not None}
    return Counter(purpose(key) for key in normalized - existing)


def verified_ids(expected, count):
    if isinstance(expected, dict) and len(expected) == count:
        return sorted(hashlib.sha256(str(key).encode()).hexdigest() for key in expected)
    return [] if count == 0 else None

def verified_stat_ids(expected, proof):
    cells = verified_ids(expected.get("added_fields"), proof.get("persisted_enriched_matches"))
    sets = verified_ids(expected.get("per_set_markers"), proof.get("persisted_new_per_set_matches", 0))
    return sorted(set(cells) | set(sets)) if cells is not None and sets is not None else None
