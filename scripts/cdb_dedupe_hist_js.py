#!/usr/bin/env python3
"""Reviewed removal of legacy ``hist-js`` rows that duplicate a native match.

A ``hist-js`` row is a duplicate only when a native (non ``hist-js``) row in
the same UTC year has the SAME ISO week, the SAME unordered pair of player IDs
and the SAME winner. Before removal, every approved stat field the duplicate
has and the native twin lacks is copied (orientation-corrected, NULL-only)
to the native row, so no statistic is lost. Odds, venue and proven ranks move the
same way (``cdb_twin_context``). Nothing else changes.

A second, score-proven rule for split player IDs lives in
``cdb_dedupe_score_twins``.

Modes: stage (read-only plan), write (local partitions), verify (before/after).
Lock, backup, CAS publish and remote readback belong to the CI workflow.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import pandas as pd

from _bootstrap import ROOT  # noqa: F401
from import_offline_linked_serve_return import ALLOWED
import cdb_dedupe_score_twins as twins
import cdb_twin_context as context
from tbt.data.history_snapshot import load_manifest, load_snapshot, partition_path, update_year_manifest

POLICY = "hist_js_exact_duplicate_removal_v1"
COLS = ["match_id", "scheduled_at", "player1_id", "player2_id", "winner_id", "stats_json"]
MOVED = ["stats_json", *context.COLS]


def _years(directory):
    return sorted(int(y) for y in load_manifest(directory)["years"])


def _stats(raw):
    try:
        value = json.loads(raw) if isinstance(raw, str) and raw else {}
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _swap(stats):
    out = {}
    for k, v in stats.items():
        out[("p2_" + k[3:]) if k.startswith("p1_") else ("p1_" + k[3:]) if k.startswith("p2_") else k] = v
    return out


def _valid(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0


def plan_year(frame: pd.DataFrame, year: int):
    f = frame[COLS].copy()
    f["match_id"] = f["match_id"].astype(str)
    when = pd.to_datetime(f["scheduled_at"], utc=True)
    iso = when.dt.isocalendar()
    f["key"] = [(int(a), int(b), frozenset((str(c), str(d))), str(w))
                for a, b, c, d, w in zip(iso.year, iso.week, f.player1_id, f.player2_id, f.winner_id)]
    is_js = f["match_id"].str.startswith("hist-js")
    native = f[~is_js & f["winner_id"].notna()]
    # A key shared by two native rows is ambiguous: never use it.
    counts = native["key"].value_counts()
    native = native[native["key"].map(counts) == 1]
    twin = dict(zip(native["key"], native.index))
    rows, c = [], {"hist_js_rows": int(is_js.sum()), "ambiguous_native_keys": int((counts > 1).sum()),
                   "invalid_stats_json": 0}
    used_keep = set()
    for idx, r in f[is_js & f["winner_id"].notna()].iterrows():
        k = r["key"]
        if k not in twin:
            continue
        keep_idx = twin[k]
        keep = f.loc[keep_idx]
        if keep["match_id"] in used_keep:
            continue  # two hist-js rows for one native: leave both, ambiguous
        dup_stats, keep_stats = _stats(r["stats_json"]), _stats(keep["stats_json"])
        if dup_stats is None or keep_stats is None:
            c["invalid_stats_json"] += 1
            continue
        if str(r["player1_id"]) != str(keep["player1_id"]):
            dup_stats = _swap(dup_stats)
        adds = {k2: float(v) for k2, v in sorted(dup_stats.items())
                if k2 in ALLOWED and _valid(v) and keep_stats.get(k2) is None}
        used_keep.add(keep["match_id"])
        rows.append({"schema": 1, "policy": POLICY, "utc_year": year,
                     "remove_id": r["match_id"], "keep_id": keep["match_id"],
                     "stat_additions": adds})
    return rows, c


def proven(rows, frame):
    """Rows of the first rule that pass the proof of the second one: event, round, sets, and a single candidate."""
    if not rows:
        return [], {}
    ids = frame["match_id"].astype(str)
    by_id = {str(r.match_id): r for r in
             frame[ids.isin({r[k] for r in rows for k in ("remove_id", "keep_id")})].itertuples(index=False)}
    week = pd.to_datetime(frame["scheduled_at"], utc=True).dt.isocalendar()
    legacy = [(a, b, frozenset((str(c), str(d)))) if str(i).startswith("hist-js") else None for a, b, c, d, i in
              zip(week.year, week.week, frame.player1_id, frame.player2_id, ids)]
    key = dict(zip(ids, legacy))
    kept, counts = [], {}
    for row in rows:
        old, new = by_id[row["remove_id"]], by_id[row["keep_id"]]
        same = str(old.player1_id) == str(new.player1_id)
        stats = _stats(old.stats_json), _stats(new.stats_json)
        if any(str(r.winner_id) not in (str(r.player1_id), str(r.player2_id)) or str(r.player1_id) == str(r.player2_id)
               for r in (old, new)):
            reason = "winner_unproven"
        elif legacy.count(key[row["remove_id"]]) != 1:
            reason = "ambiguous"
        else:
            moved = stats[0] if same else _swap(stats[0])
            reason = twins.unproven(old, new, moved, stats[1])
            if not reason and any(v is not None and stats[1].get(k) is None and k not in row["stat_additions"]
                                  for k, v in moved.items()):
                reason = "stat_lost"
        if reason:
            counts["first_rule_" + reason] = counts.get("first_rule_" + reason, 0) + 1
        else:
            kept.append(row)
    return kept, counts


# Known top-level identity representations are proved elsewhere. Every other
# canonical column is read in full and explicitly checked for lost data.
IDENTITY_COLUMNS = {"match_id", "scheduled_at", "player1_id", "player2_id",
                    "winner_id", "player1_name", "player2_name", "tournament",
                    "tournament_id", "round_name", "status", "tour"}

def _present(value):
    if not pd.api.types.is_scalar(value):
        return True  # non-scalar unknown fields must never silently disappear
    return value is not None and not pd.isna(value) and value != ""


def _subset(old, new):
    """Preserve every old nonempty context leaf, including False/0 and lists."""
    if isinstance(old, dict):
        return all(_subset(v, new.get(k) if isinstance(new, dict) else None)
                   for k, v in old.items())
    if isinstance(old, list):
        rest = list(new) if isinstance(new, list) else []
        for v in old:
            if v not in rest:
                return False
            rest.remove(v)
        return True
    return old is None or old == "" or (type(old) is type(new) and old == new)


def _completed_score(scores, keep):
    """Conservative ordinary completed set scores only; unusual formats stay."""
    if not scores or getattr(keep, "best_of", None) not in (3, 5):
        return False
    wins = [0, 0]
    target = int(keep.best_of) // 2 + 1
    for i, pair in enumerate(scores.values()):
        if max(wins) == target or any(not math.isfinite(x) or x < 0 or x != int(x) for x in pair):
            return False
        high, low = max(pair), min(pair)
        if not (high == 6 and low <= 4 or high == 7 and low in (5, 6)):
            return False
        wins[int(pair[1] > pair[0])] += 1
    winner = 0 if str(keep.winner_id) == str(keep.player1_id) else 1
    return wins[winner] == target and wins[1-winner] < target


def retention_gate(rows, frame):
    """Fail closed on any loss in the *full* persisted row, not a projection."""
    if frame["match_id"].astype(str).duplicated().any():
        raise ValueError("Duplicate canonical match IDs")
    wanted = {r[k] for r in rows for k in ("remove_id", "keep_id")}
    table = {str(r.match_id): r for r in
             frame[frame["match_id"].astype(str).isin(wanted)].itertuples(index=False)}
    accepted, refused = [], {}
    for plan in rows:
        old, keep = (table[plan[k]] for k in ("remove_id", "keep_id"))
        turned = (str(old.winner_id) == str(old.player1_id)) != (str(keep.winner_id) == str(keep.player1_id))
        old_stats, new_stats = _stats(old.stats_json), _stats(keep.stats_json)
        reason = None
        if not old_stats or not new_stats:
            reason = "stats_invalid"
        else:
            old_stats = _swap(old_stats) if turned else old_stats
            scores = twins.set_scores(old_stats)
            # Do not infer missing set scores from totals in a destructive plan.
            if (not scores or set(scores) != set(range(1, len(scores)+1))
                    or [sum(s[i] for s in scores.values()) for i in (0,1)]
                    != [old_stats.get("p1_games_won"), old_stats.get("p2_games_won")]
                    or not _completed_score(scores, keep)
                    or twins.unproven(old, keep, old_stats, new_stats)):
                reason = "full_score_unproven"
            elif any(v is not None and ({**new_stats, **plan["stat_additions"]}).get(k) != v
                     for k, v in old_stats.items()):
                reason = "stat_loss_or_conflict"
        if not reason:
            # Even explicit BO3 versus unknown is loss; do not infer format.
            if _present(old.best_of) != _present(keep.best_of) or (_present(old.best_of) and old.best_of != keep.best_of):
                reason = "best_of_unproven"
            elif str(old.tournament_level or "").strip().lower() != str(keep.tournament_level or "").strip().lower():
                reason = "tournament_level_unproven"
            elif (twins.round_key(old.round_name) != twins.round_key(keep.round_name)
                  or twins.round_key(old.round_name) in (None, "q-any", "q-final")):
                reason = "round_not_exact"
            elif ({w for w in twins.normalize_player_name(str(old.tournament).split(",")[0]).split()
                   if len(w) > 2 and w.isalpha() and w not in twins.GENERIC}
                  != {w for w in twins.normalize_player_name(str(keep.tournament).split(",")[0]).split()
                      if len(w) > 2 and w.isalpha() and w not in twins.GENERIC}):
                reason = "event_place_not_exact"
        if not reason:
            a = _stats(old.provider_context_json)
            b = _stats(keep.provider_context_json)
            if a is None or b is None or not _subset(context.turn(a) if turned else a,
                                                    {**b, **plan.get("context_additions", {})}):
                reason = "context_loss_or_conflict"
        if not reason:
            for column in frame.columns:
                if column in IDENTITY_COLUMNS or column in MOVED:
                    continue
                if not hasattr(old, column) or not hasattr(keep, column):
                    reason = "unknown_unaddressable_column"
                    break
                value, retained = getattr(old, column), getattr(keep, column)
                if _present(value) and (not pd.api.types.is_scalar(value)
                                        or not pd.api.types.is_scalar(retained)
                                        or not _present(retained) or value != retained):
                    reason = "column_loss_" + column
                    break
        if not reason:
            for i, key in enumerate(context.RANKS):
                value = getattr(old, context.RANKS[1-i] if turned else key)
                retained = plan.get("rank_additions", {}).get(key, getattr(keep, key))
                if _present(value) and (not pd.api.types.is_scalar(value)
                                        or not pd.api.types.is_scalar(retained)
                                        or not _present(retained) or value != retained):
                    reason = "rank_loss_or_conflict"
                    break
        if reason:
            refused["retention_" + reason] = refused.get("retention_" + reason, 0) + 1
        else:
            accepted.append(plan)
    return accepted, refused


def plan_frame(frame, y):
    rows, c = plan_year(frame, y)
    rows, refused = proven(rows, frame)
    c.update(refused)
    if frame["match_id"].astype(str).str.startswith("hist-js").nunique() == 2:
        more, extra = twins.plan_year(
            frame, y, skip={r[k] for r in rows for k in ("remove_id", "keep_id")},
            parse=_stats, swap=_swap, valid=_valid)
        rows = rows + more
        c.update(extra)
    for keep in (twins.witnessed, context.guard):
        rows, left = keep(rows, frame)
        c.update(left)
    context.enrich(rows, frame, parse=_stats, swap=_swap)
    rows, refused = retention_gate(rows, frame)
    c.update(refused)
    # The third witness must itself survive retention; no discarded witness
    # may license another pair for deletion.
    rows, refused = twins.witnessed(rows, frame)
    c.update({"retention_" + k: v for k, v in refused.items()})
    c.update(context.enrich(rows, frame, parse=_stats, swap=_swap))
    return rows, c


def validate_plan(frame, year, rows):
    """Replan the exact current input before any write, even on a local copy."""
    actual, _ = plan_frame(frame, year)
    by_id = {r["remove_id"]: r for r in actual}
    if (len({r["remove_id"] for r in rows}) != len(rows)
            or len({r["keep_id"] for r in rows}) != len(rows)
            or set(by_id) != {r["remove_id"] for r in rows}
            or any(by_id.get(r["remove_id"]) != r for r in rows)):
        raise ValueError("Plan no longer matches current fail-closed proof")


def stage(directory):
    out, totals = [], {}
    for y in _years(directory):
        frame = pd.read_parquet(partition_path(directory, y))
        rows, c = plan_frame(frame, y)
        out.extend(rows)
        for k, v in c.items():
            totals[k] = totals.get(k, 0) + v
    totals["removed_matches"] = len(out)
    totals["score_twin_removed"] = sum(r["policy"] == twins.POLICY for r in out)
    totals["player_links"] = len({(r["tour"], *p) for r in out for p in r.get("player_links", ())})
    totals["moved_stat_values"] = sum(len(r["stat_additions"]) for r in out)
    return out, totals


def write(directory, rows):
    years = sorted({int(r["utc_year"]) for r in rows})
    # Validate all year cohorts first (before even a local staging write).
    for y in years:
        validate_plan(pd.read_parquet(partition_path(directory, y)), y,
                      [r for r in rows if int(r["utc_year"]) == y])
    for y in years:
        batch = [r for r in rows if int(r["utc_year"]) == y]
        remove = {r["remove_id"] for r in batch}
        adds = {r["keep_id"]: r["stat_additions"] for r in batch}
        path = partition_path(directory, y)
        frame = pd.read_parquet(path, engine="pyarrow")
        validate_plan(frame, y, batch)
        ids = frame["match_id"].astype(str)
        if ids.duplicated().any() or not remove.issubset(set(ids)) or not set(adds).issubset(set(ids)):
            raise SystemExit(f"Planned identity missing or duplicated in {y}")
        if remove & set(adds):
            raise SystemExit("A row cannot be both removed and kept")
        before = frame.copy(deep=True)
        pos = dict(zip(ids, frame.index))
        for mid, add in adds.items():
            if not add:
                continue
            parsed = _stats(frame.at[pos[mid], "stats_json"])
            if parsed is None or any(parsed.get(k) is not None for k in add):
                raise SystemExit("Refusing stat overwrite on keep row " + mid)
            parsed.update(add)
            frame.at[pos[mid], "stats_json"] = json.dumps(parsed, sort_keys=True)
        context.apply(frame, pos, batch)
        frame = frame[~ids.isin(remove)].reset_index(drop=True)
        kept_before = before[~before["match_id"].astype(str).isin(remove)].reset_index(drop=True)
        pd.testing.assert_frame_equal(frame.drop(columns=MOVED), kept_before.drop(columns=MOVED), check_dtype=True)
        context.check(kept_before, frame, batch)
        changed = frame["stats_json"] != kept_before["stats_json"]
        if not set(frame.loc[changed, "match_id"].astype(str)).issubset({m for m, a in adds.items() if a}):
            raise ValueError("Unplanned stats_json change")
        if len(frame) != len(before) - len(remove):
            raise ValueError("Row delta mismatch")
        tmp = path.with_name(path.name + ".dedupe.tmp")
        try:
            frame.to_parquet(tmp, engine="pyarrow", compression="zstd", index=False)
            if len(load_snapshot(tmp)) != len(frame):
                raise ValueError("Candidate partition unreadable")
            digest = hashlib.sha256(tmp.read_bytes()).hexdigest()
            size = tmp.stat().st_size
            tmp.replace(path)
            update_year_manifest(directory, y, {"sha256": digest, "bytes": size, "rows": len(frame)})
        finally:
            if tmp.exists():
                tmp.unlink()
    return years


def verify(before_dir, after_dir, rows):
    by_year = {}
    for r in rows:
        by_year.setdefault(int(r["utc_year"]), []).append(r)
    res = {"status": "verified", "removed_matches": 0, "moved_stat_values": 0,
           "moved_context_values": 0, "moved_rank_values": 0, "unplanned_changes": 0, "canonical_matches_after": 0}
    for y in _years(before_dir):
        a = pd.read_parquet(partition_path(before_dir, y))
        b = pd.read_parquet(partition_path(after_dir, y))
        plan = by_year.get(y, [])
        if plan:
            validate_plan(a, y, plan)
        remove = {r["remove_id"] for r in plan}
        adds = {r["keep_id"]: r["stat_additions"] for r in plan}
        a_ids = a["match_id"].astype(str)
        if list(b["match_id"].astype(str)) != [m for m in a_ids if m not in remove]:
            raise ValueError(f"Identity/order mismatch after removal {y}")
        a_kept = a[~a_ids.isin(remove)].reset_index(drop=True)
        pd.testing.assert_frame_equal(a_kept.drop(columns=MOVED), b.drop(columns=MOVED))
        for name, value in context.check(a_kept, b, plan).items():
            res[name] += value
        for mid, sa, sb in zip(b["match_id"].astype(str), a_kept["stats_json"], b["stats_json"]):
            if sa == sb:
                if adds.get(mid):
                    raise ValueError("Planned stats missing: " + mid)
                continue
            old, new = _stats(sa) or {}, _stats(sb) or {}
            expect = {**old, **adds.get(mid, {})}
            if not adds.get(mid) or new != expect or any(old.get(k) is not None for k in adds[mid]):
                res["unplanned_changes"] += 1
                raise ValueError("Unplanned stats change: " + mid)
            res["moved_stat_values"] += len(adds[mid])
        res["removed_matches"] += len(remove)
        res["canonical_matches_after"] += len(b)
    if res["removed_matches"] != len(rows):
        raise ValueError("Readback did not cover every planned removal")
    return res


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=("stage", "write", "verify"), required=True)
    p.add_argument("--history-dir", type=Path, required=True)
    p.add_argument("--stage-file", type=Path)
    p.add_argument("--before-dir", type=Path)
    p.add_argument("--out-dir", type=Path, required=True)
    a = p.parse_args()
    a.out_dir.mkdir(parents=True, exist_ok=True)
    if a.mode == "stage":
        rows, counts = stage(a.history_dir)
        with (a.out_dir / "stage.jsonl").open("w") as fp:
            for r in rows:
                fp.write(json.dumps(r, sort_keys=True) + "\n")
        report = {"schema": 1, "mode": "stage", "policy": POLICY, "counts": counts,
                  "changed_years": sorted({r["utc_year"] for r in rows}),
                  "removals_by_year": {str(y): sum(1 for r in rows if r["utc_year"] == y)
                                       for y in sorted({r["utc_year"] for r in rows})},
                  "production_mutated": False, "provider_requests": 0}
    else:
        rows = [json.loads(x) for x in a.stage_file.read_text().splitlines() if x.strip()]
        if a.mode == "write":
            years = write(a.history_dir, rows)
            report = {"schema": 1, "mode": "write", "changed_years": years, "removed": len(rows),
                      "production_mutated": False, "provider_requests": 0}
        else:
            report = verify(a.before_dir, a.history_dir, rows)
    (a.out_dir / "report.json").write_text(json.dumps(report, sort_keys=True, indent=1))
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
