"""What else a removed duplicate holds: odds, venue, proven ranks and conflicting statistics.

``enrich`` completes the removal plan of ``cdb_dedupe_hist_js``. Values move only into
empty places of the kept row, turned to its player order. Statistics on which the two
rows disagree are never moved: both values go to the private evidence, together with
the source that the provider's own point-by-point count supports.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache

import pandas as pd

COLS = ["player1_rank", "player2_rank", "provider_context_json"]
MARKETS = ("_tbt_market_history", "_tbt_match_winner_odds")
ENVIRONMENT = "_tbt_environment"
PROVENANCE = "_tbt_rank_provenance"
RANKS = ("player1_rank", "player2_rank")
COUNTS = ("aces", "double_faults")
SERVE = ("service_points_won", "first_serve_win", "second_serve_win")


def turn(value):
    """Exchange player1_* and player2_* at every level."""
    if not isinstance(value, dict):
        return value
    other = {"player1_": "player2_", "player2_": "player1_"}
    return {(other[k[:8]] + k[8:] if k[:8] in other else k): turn(v) for k, v in value.items()}


def _holds(value):
    return value is not None and value != "" and value != [] and value != {}


def leaves_missing(old, new):
    """Whether the old block holds a value the new one lacks. False and 0 are values."""
    if isinstance(old, dict):
        return any(leaves_missing(v, new.get(k) if isinstance(new, dict) else None) for k, v in old.items())
    if isinstance(old, list):    # an element that differs is an element the new list lacks
        rest = list(new) if isinstance(new, list) else []
        for item in old:
            if item not in rest:
                return True
            rest.remove(item)
        return False
    return _holds(old) and not _holds(new)


def partial_block(old, new, turned):
    """A block both rows have, but the removed row more completely. It cannot move whole and is never mixed."""
    a, b = (json.loads(x.provider_context_json or "{}") for x in (old, new))
    a = turn(a) if turned else a
    return next((k for k in (*MARKETS, ENVIRONMENT) if a.get(k) and b.get(k) and leaves_missing(a[k], b[k])), None)


MATERIALS = ("clay", "grass", "carpet", "hard")


def _witnesses(value):
    """Every court statement inside the stored context, however deep."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in ("indoor", "isIndoor", "setting", "ground_type", "groundType", "surface") and not isinstance(inner, (dict, list)):
                yield ("indoor" if key == "isIndoor" else key), inner
            else:
                yield from _witnesses(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _witnesses(inner)


def court(row, context):
    """({materials}, {indoor: True or False}) from every statement of the row. An unmarked court stays unknown, never outdoor."""
    materials, settings = set(), set()
    said = [("surface", getattr(row, "surface", None)), ("indoor", getattr(row, "indoor", None))]
    said += [w for key in ("_tbt_match_facts", ENVIRONMENT) for w in _witnesses(context.get(key))]
    for key, value in said:
        if value is None or pd.isna(value):
            continue
        text = str(value).strip().lower().replace("_", " ")
        if key == "indoor":
            settings |= {{"true": True, "1": True, "1.0": True, "false": False, "0": False, "0.0": False}.get(text)} - {None}
            continue
        materials |= {m for m in MATERIALS if m in text}
        if "indoor" in text or text.endswith("- i") or text.startswith("i.hard"):
            settings.add(True)
        if "outdoor" in text or text.endswith("- o"):
            settings.add(False)
    return materials, settings


def court_loss(old, new, a, b):
    first, second = court(old, a), court(new, b)
    if any(len(said) > 1 for said in (*first, *second)):
        return "court_contradictory"    # a row that disagrees with itself proves nothing
    if first[0] and first[0] != second[0]:
        return "surface"
    if first[1] and first[1] != second[1]:
        return "indoor"
    if second[1] == {True} and not first[1]:
        return "indoor_unproven"    # ITF pages show outdoor editions that the kept source calls indoor
    return None


def loss(old, new, turned):
    """What would leave the CDB for good with the removed row, or None. Later rank claims are left out on purpose."""
    if key := partial_block(old, new, turned):
        return "partial" + key.removeprefix("_tbt")
    a, b = (json.loads(x.provider_context_json or "{}") for x in (old, new))
    known = {*MARKETS, ENVIRONMENT, PROVENANCE}
    if any(k.startswith("_tbt_") and k not in known and leaves_missing(v, b.get(k)) for k, v in a.items()):
        return "other_context"
    if reason := court_loss(old, new, a, b):
        return reason
    if str(getattr(old, "status", "completed")) != "completed" or str(getattr(new, "status", "finished")) != "finished":
        return "status"
    formats = [_rank(getattr(x, "best_of", None)) for x in (old, new)]
    if formats[0] is not None and formats[0] != formats[1] and (formats[1] is not None or formats[0] != 3):
        return "best_of"    # a missing format means three sets to the model
    ranks = [[_rank(getattr(x, k)) for k in RANKS] for x in (old, new)]
    ranks[0] = ranks[0][::-1 if turned else 1]
    if any(o is not None and n is None for o, n in zip(*ranks)):
        if b.get(PROVENANCE):
            return "rank"
        # The model reads a rank only with its provenance. One without it stays in the private evidence.
        if a.get(PROVENANCE) and rank_move(a[PROVENANCE], *ranks, new.scheduled_at)[1] not in ("", "later_than_start"):
            return "rank"
    return None


def guard(rows, frame):
    """Drop planned removals that would lose a value. Both rows stay."""
    ids = {r[k] for r in rows for k in ("remove_id", "keep_id")}
    by_id = {str(r.match_id): r for r in frame[frame["match_id"].astype(str).isin(ids)].itertuples(index=False)}
    kept, counts = [], Counter()
    for row in rows:
        old, new = by_id[row["remove_id"]], by_id[row["keep_id"]]
        turned = (str(old.winner_id) == str(old.player1_id)) != (str(new.winner_id) == str(new.player1_id))
        if reason := loss(old, new, turned):
            counts["left_" + reason] += 1
        else:
            kept.append(row)
    return kept, counts


def _rank(value):
    return None if value is None or pd.isna(value) else float(value)


def _instant(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def rank_move(claim, old, new, start):
    """(ranks to fill, reason). The claim must be true for both ranks of the kept row."""
    as_of = _instant(claim.get("as_of"))
    if claim.get("point_in_time") is not True or not claim.get("source") or as_of is None:
        return None, "unverified"
    if as_of > pd.Timestamp(start).to_pydatetime():
        return None, "later_than_start"
    if any(n is not None and n != o for o, n in zip(old, new)):
        return None, "conflict"
    fill = {k: o for k, o, n in zip(RANKS, old, new) if o is not None and n is None}
    return (fill, "") if any(o is not None for o in old) else (None, "no_rank")


@lru_cache(maxsize=None)
def serve_totals(won, first, second):
    """Every number of service points for which the three rates are whole counts."""
    found = set()
    for total in range(10, 261):
        points = round(won * total)
        if abs(won * total - points) > 1e-6 * total:
            continue
        for firsts in range(1, total):
            a, b = round(first * firsts), round(second * (total - firsts))
            if (a + b == points and abs(first * firsts - a) <= 1e-6 * total
                    and abs(second * (total - firsts) - b) <= 1e-6 * total):
                found.add(total)
                break
    return frozenset(found)


def fits_points(stats, points):
    """Whether the serve rates of both players can add up to this many points."""
    values = [[stats.get(p + k) for k in SERVE] for p in ("p1_", "p2_")]
    if any(v is None for side in values for v in side):
        return None
    left, right = (serve_totals(*map(float, side)) for side in values)
    return any(points - n in right for n in left) if left and right else None


def played_points(context, stats):
    """Points of the match from the provider's games.

    The provider lists the points of a game without its last one, except in a tie-break.
    """
    pbp = context.get("_tbt_tennisapi_pbp")
    games = [stats.get("p1_games_won"), stats.get("p2_games_won")]
    if (not isinstance(pbp, dict) or None in games or stats.get("tiebreak_sets") is None
            or pbp.get("games") != sum(games) or not isinstance(pbp.get("points"), int)):
        return None
    return int(pbp["points"] + pbp["games"] - stats["tiebreak_sets"])


def verdict(removed, kept, context):
    points = played_points(context, removed)
    if points is None:
        return "unknown"
    fits = fits_points(removed, points), fits_points(kept, points)
    return {(True, False): "removed", (False, True): "kept", (True, True): "both_fit",
            (False, False): "neither"}.get(fits, "unknown")


def enrich(rows, frame, *, parse, swap):
    counts = Counter()
    if not rows:
        return counts
    table = frame.assign(match_id=frame["match_id"].astype(str))
    table = table[table["match_id"].isin({r[k] for r in rows for k in ("remove_id", "keep_id")})]
    by_id = {r.match_id: r for r in table.itertuples(index=False)}
    for row in rows:
        old, new = by_id[row["remove_id"]], by_id[row["keep_id"]]
        # Both rows name the same winner, so his side shows the player order.
        turned = (str(old.winner_id) == str(old.player1_id)) != (str(new.winner_id) == str(new.player1_id))
        a, b = (json.loads(x.provider_context_json or "{}") for x in (old, new))
        a = turn(a) if turned else a
        ranks = [_rank(getattr(old, k)) for k in RANKS][::-1 if turned else 1]
        move = {k: a[k] for k in (*MARKETS, ENVIRONMENT) if a.get(k) and not b.get(k)}
        fill = {}
        if a.get(PROVENANCE) and not b.get(PROVENANCE):
            got, reason = rank_move(a[PROVENANCE], ranks, [_rank(getattr(new, k)) for k in RANKS], new.scheduled_at)
            if got is None:
                counts["rank_not_moved_" + reason] += 1
            else:
                move[PROVENANCE], fill = a[PROVENANCE], got
        row["context_additions"], row["rank_additions"] = move, fill
        for key in move:
            counts["moved" + key.removeprefix("_tbt")] += 1
        counts["moved_context_values"] += len(move)
        counts["moved_rank_values"] += len(fill)
        # Private evidence: whatever leaves the CDB with the removed row.
        row["removed_ranks"] = ranks
        row["unmoved_context"] = {k: v for k, v in a.items() if k.startswith("_tbt_") and k not in move and b.get(k) != v}
        left, right = parse(old.stats_json) or {}, parse(new.stats_json) or {}
        left = swap(left) if turned else left
        differ = {k: {"removed": left[k], "kept": right[k]} for k in sorted(left)
                  if left[k] is not None and right.get(k) is not None and abs(left[k] - right[k]) > 1e-6}
        row["stat_conflicts"] = differ
        serve = {p + c for p in ("p1_", "p2_") for c in COUNTS}
        if serve & differ.keys():
            row["conflict_supported"] = verdict(left, right, b)
            row["removed_stats"] = left
            counts["ace_or_double_fault_conflicts"] += 1
            counts["conflict_supported_" + row["conflict_supported"]] += 1
    return counts


def apply(frame, positions, rows):
    """Write the planned context and ranks into the kept rows; refuse to overwrite."""
    for row in rows:
        at = positions[row["keep_id"]]
        if move := row.get("context_additions"):
            context = json.loads(frame.at[at, "provider_context_json"] or "{}")
            if any(context.get(k) for k in move):
                raise SystemExit("Refusing context overwrite on keep row")
            context.update(move)
            frame.at[at, "provider_context_json"] = json.dumps(
                context, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        for key, value in row.get("rank_additions", {}).items():
            if _rank(frame.at[at, key]) is not None:
                raise SystemExit("Refusing rank overwrite on keep row")
            frame.at[at, key] = value


def check(before, after, rows):
    """Every context and rank cell is unchanged or exactly as planned. Same row order required."""
    plan = {r["keep_id"]: r for r in rows if r.get("context_additions") or r.get("rank_additions")}
    done = Counter()
    ids = after["match_id"].astype(str)
    for key in RANKS:
        for mid, old, new in zip(ids, before[key], after[key]):
            expect = plan.get(mid, {}).get("rank_additions", {}).get(key)
            if expect is not None:
                if _rank(old) is not None or _rank(new) != expect:
                    raise ValueError("Planned rank missing or overwritten")
                done["moved_rank_values"] += 1
            elif _rank(old) != _rank(new):
                raise ValueError("Unplanned rank change")
    for mid, old, new in zip(ids, before["provider_context_json"], after["provider_context_json"]):
        move = plan.get(mid, {}).get("context_additions")
        if move:
            if json.loads(new) != {**json.loads(old or "{}"), **move}:
                raise ValueError("Planned context missing")
            done["moved_context_values"] += len(move)
        elif old != new:
            raise ValueError("Unplanned context change")
    return done
