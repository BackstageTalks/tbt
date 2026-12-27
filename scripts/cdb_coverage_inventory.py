"""Private, read-only canonical CDB inventory. No provider, writer, or scheduler.

Use --history and --source from download_stable_cdb.py. The output is a
gzip-compressed JSON aggregate, never a row extract. Preserve the last good
file on every error. See the accompanying change note for counting rules.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import io
from hashlib import file_digest, sha256
import json
import math
import os
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace

import pyarrow.parquet as pq

from _bootstrap import ROOT
from tbt.data.history_snapshot import _provider_event_id
from tbt.services.cdb_fill_fields import REGISTRY, count_names
from tbt.services.statistics_gapfill import MODEL_INPUT_FIELDS, identity_quarantined
from tbt.services.tiers import tier_of
from tbt.utils import RATE_STAT_SUFFIXES
from tbt.tour_scope import is_250_plus


VERSION = 1
# Exact canonical historical labels. No promotion of vague old letter codes
# or guesses based on the city/name of the event.
HISTORICAL = {
    ("atp", "utr men"): "UTR-M", ("wta", "utr women"): "UTR-W",
    ("atp", "atp tour"): "ATP Tour (historical)",
    ("wta", "wta international"): "WTA International",
    ("wta", "wta premier"): "WTA Premier",
    ("wta", "wta premier mandatory"): "WTA Premier Mandatory",
    ("wta", "wta premier 5"): "WTA Premier 5",
}
CORE = frozenset(MODEL_INPUT_FIELDS)
COLUMNS = (
    "match_id", "tour", "scheduled_at", "player1_id", "player1_name", "player2_id",
    "player2_name", "surface", "tournament", "tournament_id", "tournament_level",
    "round_name", "player1_rank", "player2_rank", "winner_id", "status", "best_of",
    "indoor", "stats_json", "provider_context_json",
)
# These are presence indicators only. A provider marker is never a per-field receipt.
CONTEXT = frozenset("""
    _tbt_provider_event_id _tbt_event_identity _tbt_source_category_name
    _tbt_environment _tbt_statistics _tbt_source_category_id id tournament
    _tbt_rank_provenance _tbt_match_facts awayTeam homeTeam _tbt_match_format
    _tbt_statistics_by_set _tbt_tennisapi_pbp _tbt_score city _tbt_termination
    _tbt_pbpx_delayed_observation _tbt_usopen_2024_serve_research _tbt_canonical_match_id
""".split())
ARCHIVE = {"_tbt_market_history", "_tbt_tennisapi_markets", "_tbt_match_winner_odds"}
DIMENSIONS = ("tour", "level", "discipline", "surface", "indoor")
COUNTS = ("eligible", "valid", "absent", "null", "invalid", "not_applicable",
          "unknown", "quarantine", "both_valid")
UNITS = {key: meta.unit for key, meta in REGISTRY.items()}
for side in ("p1_", "p2_"):
    for name in RATE_STAT_SUFFIXES | {
        "attacking_points_rate", "first_strike_serve_win", "net_points_win",
        "return_deep_rate", "return_in_play_rate", "unforced_error_rate",
    }:
        UNITS.setdefault(side + name, "ratio")
    for name in ("break_points", "break_points_won_count", "net_points", "net_points_won",
                 "set3_tiebreak_points", "unforced_errors", "winners"):
        UNITS.setdefault(side + name, "count")
PERIOD = {key: int(m[1]) if (m := re.match(r"^p[12]_set([1-5])_", key)) else 0
          for key in UNITS}
for side in ("p1_", "p2_"):
    PERIOD[side + "first_set_won"] = 1
    PERIOD[side + "second_set_won"] = 2
MATCH_TIEBREAK = ("p1_set3_tiebreak_points", "p2_set3_tiebreak_points")
PAIRS = {key: "p1_" + key[3:] for key in UNITS if key.startswith("p2_")}
DENOM = {}
for key, unit in UNITS.items():
    if unit == "ratio" and key.startswith(("p1_", "p2_")):
        prefix = 8 if PERIOD[key] else 3
        DENOM[key[:prefix] + count_names(key[prefix:])[1]] = key
for key in list(DENOM):
    if key.endswith(("service_points_total_n", "return_points_total_n")):
        DENOM[key[:-2]] = DENOM[key]
STAT_KEYS = frozenset(UNITS)
COUNT_PAIRS = {}
for key, ratio in DENOM.items():
    if key not in STAT_KEYS:
        continue
    stem = key.removesuffix("_n").removesuffix("_total")
    other = key[:-2] if key.endswith("_n") else key + "_n"
    COUNT_PAIRS[key] = (ratio, stem + "_won_n", other if other in STAT_KEYS else None)
ALL_CONTEXT = CONTEXT | ARCHIVE
BUNDLE = "_tbt_bundle_manifest.json"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("Duplicate JSON key")
        out[key] = value
    return out


def checked_snapshot(root, source):
    receipt = json.loads(source.read_bytes(), object_pairs_hook=unique)
    pin = digest(root / BUNDLE)
    if (receipt.get("status") != "verified" or receipt.get("manifest_sha256") != pin
            or receipt.get("provider_api_requests") != 0):
        raise ValueError("Verified read-only snapshot required")
    bundle = json.loads((root / BUNDLE).read_bytes(), object_pairs_hook=unique)
    files = bundle["files"]

    def verify(path, meta):
        if (path.is_symlink() or path.stat().st_size != meta["bytes"]
                or digest(path) != meta["sha256"]):
            raise ValueError("Canonical asset mismatch")

    history = root / "history_manifest.json"
    verify(history, files[history.name])
    years = json.loads(history.read_bytes(), object_pairs_hook=unique)["years"]
    if not years or not all(re.fullmatch(r"[0-9]{4}", y) for y in years):
        raise ValueError("Missing or invalid year keys")
    expected = {f"history-{y}.parquet" for y in years}
    if expected != {p.name for p in root.glob("history-*.parquet")} or expected != {
            name for name in files if name.startswith("history-") and name.endswith(".parquet")}:
        raise ValueError("Inconsistent partition inventory")
    for year, entry in years.items():
        name = f"history-{year}.parquet"
        if (entry["asset"] != name or entry["year"] != int(year)
                or type(entry["rows"]) is not int or entry["rows"] < 1
                or any(entry[k] != files[name][k] for k in ("bytes", "sha256"))):
            raise ValueError("Year manifest mismatch")
        verify(root / name, entry)
    stamp = datetime.fromisoformat(bundle["generated_at"].replace("Z", "+00:00"))
    if stamp.utcoffset() is None:
        raise ValueError("Timezone missing")
    return pin, stamp.astimezone(timezone.utc).isoformat(), years


def dimensions(row):
    tour = str(row.get("tour") or "").lower()
    if tour not in ("atp", "wta"):
        tour = "unknown"
    level = tier_of(row)
    if level == "unclassified":
        label = str(row.get("tournament_level") or "").strip().lower()
        ctx = row.get("provider_context_json") or {}
        fallback = HISTORICAL.get((tour, label))
        # Never turn contradictory native identifiers into a positive grade.
        category = str(ctx.get("_tbt_source_category_name") or "").strip().lower()
        if fallback in {"UTR-M", "UTR-W"}:
            native = ctx.get("tournament") or {}
            native_id = native.get("id") if isinstance(native, dict) else None
            if (category == label and str(ctx.get("_tbt_source_category_id")) not in {"3", "6"}
                    and (not native_id or not row.get("tournament_id")
                         or str(native_id) == str(row["tournament_id"]))):
                level = fallback
            elif not ctx.get("_tbt_source_category_id") and not native and not category:
                level = fallback
        elif (fallback and not ctx.get("tournament") and not ctx.get("_tbt_source_category_id")
              and category in {"", "historical_main", "historical_qualifying"}):
            if not fallback.startswith("WTA ") or is_250_plus(tour, labels=[label, row.get("tournament")]):
                level = fallback
    discipline = ("doubles" if level == "doubles" else
                  "unknown" if level == "unclassified" else "singles")
    surface = str(row.get("surface") or "").lower()
    # Do not silently infer an indoor flag from a missing observation.
    if surface == "indoor_hard":
        surface = "hard"
    if surface not in {"clay", "grass", "carpet", "hard"}:
        surface = "unknown"
    flag = row.get("indoor")
    indoor = ("indoor" if flag else "outdoor") if type(flag) is bool else "unknown"
    return tour, level, discipline, surface, indoor


def limits(key):
    """Bounds shared by the validator and the exported physical field catalog."""
    if UNITS[key] == "ratio":
        return 0, 1
    if key == "total_sets":
        return 1, 5
    if key.endswith("_sets_won"):
        return 0, 3
    if key in ("straight_sets", "deciding_set") or key.endswith(("_first_set_won", "_second_set_won")):
        return 0, 1
    return 0, None


BOUNDS = {k: limits(k) for k in UNITS}


def stat_valid(key, value):
    if type(value) not in (float, int) or not math.isfinite(value):
        return False
    lo, hi = BOUNDS[key]
    return (value >= lo and (hi is None or value <= hi)
            and (UNITS[key] == "ratio" or value == int(value)))


def identifier(v):
    return isinstance(v, str) and v.strip().lower() not in ("", "unknown", "null", "nan", "n/a", "none", "-1")


def column_valid(name, v, row):
    if name in ("player1_rank", "player2_rank", "best_of"):
        if type(v) not in (int, float) or not math.isfinite(v) or v != int(v):
            return False
        return v in (1, 3, 5) if name == "best_of" else v > 0
    if name == "indoor":
        return type(v) is bool
    if name == "scheduled_at":
        return True  # checked before counting
    if name == "winner_id":
        return identifier(v) and v in (row.get("player1_id"), row.get("player2_id"))
    if name in ("stats_json", "provider_context_json"):
        return isinstance(v, dict)
    if name == "tour":
        return v in ("atp", "wta")
    if name == "surface":
        return v in ("clay", "grass", "carpet", "hard", "indoor_hard")
    return identifier(v)


def decode(raw):
    if raw is None:
        return None
    try:
        value = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, TypeError):
        return False
    return value if isinstance(value, dict) else False


def positive_provider_aliases(ctx):
    """Same explicit positive numeric aliases as statistics_gapfill.event_id.

    Keep the set rather than selecting one value: agreeing aliases identify
    one event; conflicting aliases cannot confirm an eligible statistics row.
    """
    values = [ctx.get(k) for k in
              ("_tbt_provider_event_id", "provider_event_id", "event_id", "eventId", "id")]
    identity = ctx.get("_tbt_event_identity")
    if isinstance(identity, dict):
        values.append(identity.get("event_id"))
    return {str(v) for v in values if v is not None and str(v).isascii()
            and str(v).isdigit() and int(str(v)) > 0}


def reason(row, discipline):
    ctx = row["provider_context_json"] or {}
    if row["stats_json"] is False or row["provider_context_json"] is False:
        return "quarantine", "malformed_json"
    p1, p2 = row.get("player1_id"), row.get("player2_id")
    if (not identifier(p1) or not identifier(p2) or p1.strip() == p2.strip()
            or (row.get("winner_id") not in (None, "") and not column_valid("winner_id", row["winner_id"], row))):
        return "quarantine", "identity"
    if any(k in ctx and ctx[k] is not None and not isinstance(ctx[k], dict)
           for k in ("_tbt_statistics", "_tbt_event_identity", "_tbt_score")):
        return "quarantine", "malformed_marker"
    if len(positive_provider_aliases(ctx)) > 1:
        return "quarantine", "provider_event_alias_conflict"
    if identity_quarantined(SimpleNamespace(provider_payload=ctx, player1_id=p1, player2_id=p2)):
        return "quarantine", "provider_identity"
    if row.get("status") in {"retired", "walkover", "canceled", "cancelled", "interrupted", "scheduled", "upcoming"}:
        return "not_applicable", "nonstandard_or_unfinished"
    if ctx.get("_tbt_termination"):
        return "not_applicable", "termination_marker"
    if row.get("status") not in {"finished", "completed"} or not row.get("winner_id"):
        return "unknown", "unconfirmed_result"
    if discipline == "doubles":
        return "not_applicable", "doubles"
    if discipline == "unknown":
        return "unknown", "unclassified"
    return "eligible", "finished_singles"


def vector(eligible, valid, null, invalid, na=0, unknown=0, quarantined=0, both=0):
    absent = eligible - valid - null - invalid
    if min(absent, eligible, na, unknown, quarantined, valid - both) < 0:
        raise ValueError("Field accounting mismatch")
    return [eligible, valid, absent, null, invalid, na, unknown, quarantined, both]


def metrics(values):
    out = dict(zip(COUNTS, values, strict=True))
    out["missing"] = out["absent"] + out["null"]
    out["populated"] = out["valid"] + out["invalid"]
    for key in ("valid", "missing"):
        out[key + "_pct"] = round(100 * out[key] / out["eligible"], 5) if out["eligible"] else None
    return out


def check_counts(stats):
    """Only consistent counts can prove an undefined rate. Never infer a missing count."""
    invalid, uncertain, undefined = set(), set(), set()
    for key in stats.keys() & COUNT_PAIRS.keys():
        total = stats[key]
        if total is None:
            continue
        rate, numerator, alias = COUNT_PAIRS[key]
        won = stats.get(numerator)
        other = stats.get(alias) if alias else None
        if (not stat_valid(key, total)
                or (other is not None and (not stat_valid(alias, other) or other != total))
                or (won is not None and (not stat_valid(numerator, won) or won > total))):
            invalid.add(key)
            if other is not None:
                invalid.add(alias)
            if won is not None and (not stat_valid(numerator, won)
                                    or (stat_valid(key, total) and won > total)):
                invalid.add(numerator)
            uncertain.add(rate)
        elif total == 0:
            undefined.add(rate)
    return invalid, uncertain, undefined - uncertain


class Cohort:
    def __init__(self):
        self.rows = self.complete = 0
        self.states, self.reasons = Counter(), Counter()
        self.valid, self.invalid, self.null, self.both = Counter(), Counter(), Counter(), Counter()
        self.na, self.unknown = Counter(), Counter()
        self.context, self.observed = Counter(), Counter()

    def add(self, row, discipline):
        self.rows += 1
        ctx = row["provider_context_json"] or {}
        stats = row["stats_json"] or {}
        state, why = reason(row, discipline)
        self.states[state] += 1
        self.reasons[why] += 1
        for key in COLUMNS:
            if key == "winner_id" and state == "not_applicable" and not row.get(key):
                self.na[key] += 1
            elif key in row:
                value = row[key]
                if value is None:
                    self.null[key] += 1
                elif column_valid(key, value, row):
                    self.valid[key] += 1
                else:
                    self.invalid[key] += 1
        for key in ctx.keys() & ALL_CONTEXT:
            if ctx[key] is not None:
                self.context[key] += 1
        self.observed.update(stats.keys() & STAT_KEYS)
        if state != "eligible":
            return

        # Whole-match stats and sets have different denominators. A missing
        # set count does not establish that a third or fifth set was played.
        sets, best = stats.get("total_sets"), row.get("best_of")
        if not column_valid("best_of", best, row):
            best = None
        if (not stat_valid("total_sets", sets)
                or (best is not None and not best // 2 + 1 <= sets <= best)):
            sets = None
        for n in range(1, 6):
            if (best in (1, 3, 5) and n > best) or (sets is not None and n > sets):
                self.na[n] += 1
            elif sets is None:
                self.unknown[n] += 1
        # score.py records a deciding match tiebreak as a 1–0 third
        # set. A regular third set does not imply missing tiebreak points.
        tiebreak_scope = None
        if sets is not None and sets >= 3:
            games = stats.get("p1_set3_games"), stats.get("p2_set3_games")
            if best == 5 or sets != 3:
                tiebreak_scope = self.na
            elif all(stat_valid(k, v) for k, v in zip(("p1_set3_games", "p2_set3_games"), games)):
                if games not in ((1, 0), (0, 1)):
                    tiebreak_scope = self.na
            else:
                tiebreak_scope = self.unknown
            if tiebreak_scope is not None:
                tiebreak_scope.update(MATCH_TIEBREAK)
        # Count 0/0 as an undefined rate, never a missing provider opportunity.
        invalid, uncertain, undefined = check_counts(stats)
        good = set()
        for key in stats.keys() | undefined | uncertain:
            if key not in UNITS:
                continue
            n = PERIOD[key]
            if n and (sets is None or n > sets):
                continue
            if tiebreak_scope is not None and key in MATCH_TIEBREAK:
                continue
            value = stats.get(key)
            if key in uncertain:
                self.unknown[key] += 1
            elif key in undefined:
                if value is None:
                    self.na[key] += 1
                else:
                    self.invalid[key] += 1
            elif value is None:
                self.null[key] += 1
            elif (key in invalid or (key == "total_sets" and sets is None)
                  or (key.endswith("_sets_won") and best is not None
                      and stat_valid(key, value) and value > best // 2 + 1)):
                self.invalid[key] += 1
            elif stat_valid(key, value):
                good.add(key)
            else:
                self.invalid[key] += 1
        self.valid.update(good)
        self.complete += CORE <= good
        for second in good & PAIRS.keys():
            if PAIRS[second] in good:
                self.both[second] += 1

    def result(self, dims):
        counts = {}
        for key in COLUMNS:
            counts[key] = vector(self.rows - self.na[key], self.valid[key], self.null[key],
                                 self.invalid[key], self.na[key])
        for key, period in PERIOD.items():
            na = self.na[period] + self.na[key]
            unknown = self.unknown[period] + self.unknown[key]
            counts["stats." + key] = vector(
                self.states["eligible"] - na - unknown, self.valid[key], self.null[key], self.invalid[key],
                self.states["not_applicable"] + na, self.states["unknown"] + unknown,
                self.states["quarantine"], self.both[key])
        if sum(self.states.values()) != self.rows or sum(self.reasons.values()) != self.rows:
            raise ValueError("Unreconciled cohort")
        return {"dimensions": list(dims), "rows": self.rows, "states": dict(self.states),
                "reasons": dict(self.reasons), "complete_10": self.complete,
                "context_present": dict(self.context), "observed": dict(self.observed),
                "fields": counts}


def register_identity(row, year, seen):
    stamp = row.get("scheduled_at")
    if (not isinstance(stamp, datetime) or stamp.utcoffset() is None
            or stamp.astimezone(timezone.utc).year != int(year)):
        raise ValueError("UTC partition mismatch")
    ctx = row["provider_context_json"] or {}
    events = positive_provider_aliases(ctx)
    if not events:
        # Preserve the existing historical non-numeric alias/fallback duplicate
        # check when the paid selector has no positive numeric provider ID.
        fallback = _provider_event_id(SimpleNamespace(provider_payload=ctx))
        if fallback:
            events.add(fallback)
    mid = row.get("match_id")
    if not identifier(mid) or mid in seen[0] or events & seen[1]:
        raise ValueError("Missing or duplicate match identity")
    seen[0].add(mid)
    # Register every conflicting claimed alias. An overlap with another row
    # fails closed rather than silently selecting the first alias by precedence.
    seen[1].update(events)


def scan(path, year, entry, seen, reuse=None):
    partition = pq.ParquetFile(path)
    if partition.metadata.num_rows != entry["rows"]:
        raise ValueError("Row count mismatch")
    groups = defaultdict(Cohort)
    drift = Counter()
    cols = partition.schema_arrow.names
    if not {"scheduled_at", "match_id", "provider_context_json", "stats_json"}.issubset(cols):
        raise ValueError("Missing required columns")
    columns = ["match_id", "scheduled_at", "provider_context_json"] if reuse else None
    for name in set(cols) - set(COLUMNS):
        drift["column:" + sha256(name.encode()).hexdigest()] = entry["rows"]
    for batch in partition.iter_batches(columns=columns, batch_size=2048):
        for row in batch.to_pylist():
            ctx = row["provider_context_json"] = decode(row["provider_context_json"])
            register_identity(row, year, seen)
            if reuse:
                continue
            stats = row["stats_json"] = decode(row["stats_json"])
            for namespace, obj, allowed in (("stats", stats, STAT_KEYS), ("context", ctx, ALL_CONTEXT)):
                if obj:
                    for key in obj.keys() - allowed:
                        drift[namespace + ":" + sha256(key.encode()).hexdigest()] += 1
            dims = dimensions(row)
            groups[dims].add(row, dims[2])
    if reuse:
        return reuse
    if sum(c.rows for c in groups.values()) != entry["rows"]:
        raise ValueError("Row loss in cohort aggregation")
    return {"sha256": entry["sha256"], "rows": entry["rows"], "schema_drift": dict(drift),
            "groups": [c.result(dims) for dims, c in sorted(groups.items())]}


def inventory(snapshot, *, subset=None):
    """Weighted totals. Pair completeness is stored on the p2 key only."""
    totals = defaultdict(lambda: [0] * len(COUNTS))
    rows = complete = 0
    states = Counter()
    for year, part in snapshot["years"].items():
        for group in part["groups"]:
            if subset and not subset(year, dict(zip(DIMENSIONS, group["dimensions"]))):
                continue
            rows += group["rows"]
            complete += group["complete_10"]
            states.update(group["states"])
            for key, counts in group["fields"].items():
                result = totals[key]
                for i, count in enumerate(counts):
                    result[i] += count
    core = [sum(totals["stats." + k][i] for k in CORE) for i in range(len(COUNTS))]
    return {"rows": rows, "states": dict(states), "complete_10": complete, "core_cells": metrics(core),
            "fields": {k: metrics(v) for k, v in sorted(totals.items())}}


def method_digest():
    paths = [Path(__file__), ROOT / "api/tbt/tour_scope.py", ROOT / "api/tbt/utils.py",
             ROOT / "api/tbt/data/history_snapshot.py"]
    paths.extend(ROOT / "api/tbt/services" / name for name in
                 ("tiers.py", "cdb_fill_fields.py", "statistics_gapfill.py"))
    return sha256("".join(digest(path) for path in paths).encode()).hexdigest()


def registry():
    return {key: {"unit": unit, "set": PERIOD[key], "core": key in CORE,
                  "grain": "side" if key.startswith(("p1_", "p2_")) else "match",
                  "scope": "post_match", "source_verified": None, "recoverable": None,
                  "type": "number" if unit == "ratio" else "integer",
                  "min": BOUNDS[key][0], "max": BOUNDS[key][1],
                  "zero_valid_in_scope": BOUNDS[key][0] == 0,
                  "consumer": "statistics_gapfill.MODEL_INPUT_FIELDS" if key in CORE else None,
                  "eligibility": ("deciding_match_tiebreak" if key in MATCH_TIEBREAK
                                  else "played_set" if PERIOD[key] else "finished_singles"),
                  "family": REGISTRY[key].report if key in REGISTRY else "other",
                  "paired_with": PAIRS.get(key)}
            for key, unit in sorted(UNITS.items())}


def write_report(result, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            with gzip.GzipFile(filename="", fileobj=tmp, mode="wb", mtime=0, compresslevel=5) as gz:
                with io.TextIOWrapper(gz, encoding="utf-8") as stream:
                    json.dump(result, stream, sort_keys=True, separators=(",", ":"), allow_nan=False)
            tmp.flush()
            os.fsync(tmp.fileno())
            name.replace(path)
        finally:
            name.unlink(missing_ok=True)


def audit(root, source, out, *, prior_sha=None):
    if out.resolve().is_relative_to(root.resolve()) or out.resolve() == source.resolve():
        raise ValueError("Output must be separate from the canonical snapshot")
    pin, stamp, years = checked_snapshot(root, source)
    method = method_digest()
    previous = {}
    if prior_sha:
        if digest(out) != prior_sha:
            raise ValueError("Previous private aggregate checksum mismatch")
        with gzip.open(out) as f:
            previous = json.load(f)
        if (previous.get("schema_version") != VERSION or previous.get("registry") != registry()
                or previous.get("method_sha256") != method):
            previous = {}
        if previous.get("manifest_sha256") == pin:
            return previous
    seen = (set(), set())
    result = {"schema_version": VERSION, "method_sha256": method, "manifest_sha256": pin,
              "as_of": stamp, "release_tag": "tbt-data-v1",
              "dimensions": list(DIMENSIONS), "counts": list(COUNTS), "registry": registry(),
              "sidecars_presence_only": sorted(ARCHIVE), "context_presence_only": sorted(CONTEXT),
              "provider_calls": 0, "production_writes": 0, "years": {}}
    for year, entry in sorted(years.items(), reverse=True):
        prior = previous.get("years", {}).get(year)
        if prior and (prior["sha256"] != entry["sha256"] or prior["rows"] != entry["rows"]):
            prior = None
        result["years"][year] = scan(root / entry["asset"], year, entry, seen, prior)
    result["summary"] = inventory(result)
    if (len(seen[0]) != result["summary"]["rows"] or
            method_digest() != method or checked_snapshot(root, source) != (pin, stamp, years)):
        raise ValueError("Snapshot changed or incomplete")
    write_report(result, out)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--prior-sha", help="Reuse a previously verified private aggregate only by SHA-256")
    args = parser.parse_args()
    report = audit(args.history, args.source, args.out, prior_sha=args.prior_sha)
    print(json.dumps({"years": len(report["years"]), "rows": report["summary"]["rows"],
                      "provider_calls": 0, "production_writes": 0, "sha256": digest(args.out)}))
