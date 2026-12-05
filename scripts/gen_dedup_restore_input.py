"""Generate private, score-only NULL additions from the 24 Nov dedup sources."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import json
import math
from pathlib import Path
import unicodedata

from _bootstrap import ROOT  # noqa: F401
from offline_exact_cdb_write import SCORE_FIELDS
from tbt.data.history_snapshot import load_snapshot, partition_path
from tbt.services.statistics_enrichment import conflict_family


def _norm(name):
    return " ".join(unicodedata.normalize("NFKD", str(name or "")).encode(
        "ascii", "ignore").decode().lower().split())


def _orientation_pair(left, right):
    if not all(left + right) or left[0] == left[1] or right[0] == right[1]:
        return None
    if left == right:
        return False
    if left == right[::-1]:
        return True
    return None


def _orientation(source, keeper):
    def ids(row):
        return tuple(str(v or "").strip() for v in (row.player1_id, row.player2_id))

    def names(row):
        return _norm(row.player1_name), _norm(row.player2_name)

    left, right = names(source), names(keeper)
    if left[0] == left[1] or right[0] == right[1]:
        return None
    id_flip = _orientation_pair(ids(source), ids(keeper))
    name_flip = _orientation_pair(left, right)
    if id_flip is not None and name_flip is not None and id_flip != name_flip:
        return None
    return id_flip if id_flip is not None else name_flip


def _swap(key):
    if key.startswith("p1_"):
        return "p2" + key[2:]
    if key.startswith("p2_"):
        return "p1" + key[2:]
    return key


def read_dedup_stage(path):
    with path.open(encoding="utf-8") as file:
        rows = [json.loads(line) for line in file if line.strip()]
    if any(type(r["utc_year"]) is not int or
           not all(isinstance(r[k], str) and r[k] for k in ("remove_id", "keep_id")) or
           r["remove_id"] == r["keep_id"] for r in rows):
        raise ValueError("Invalid dedup identity mapping")
    if len({r["remove_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate removed identity in dedup mapping")
    return rows


def _match_index(directory, year, needed):
    # The prewrite backup contains only affected partitions: do not require or
    # fabricate files for the other years listed in its untouched manifest.
    selected = {}
    for match in load_snapshot(partition_path(directory, year)):
        mid = str(match.match_id)
        if mid in needed:
            if mid in selected:
                raise ValueError("Duplicate identity in history partition")
            selected[mid] = match
    return selected


def restore_rows(before, current, mapping):
    per_year = defaultdict(list)
    for row in mapping:
        per_year[row["utc_year"]].append(row)
    counts, result, seen_keepers = Counter(), [], set()
    for year, pairs in sorted(per_year.items()):
        source = _match_index(before, year, {r["remove_id"] for r in pairs})
        keepers = _match_index(current, year, {r["keep_id"] for r in pairs})
        proposed, blocked = {}, set()
        for row in pairs:
            kid = row["keep_id"]
            if kid in blocked:
                continue
            r, k = source.get(row["remove_id"]), keepers.get(kid)
            if r is None or k is None:
                counts["missing_row"] += 1
                continue
            flip = _orientation(r, k)
            if flip is None:
                counts["orientation_unproven"] += 1
                continue
            kept = {key for key, value in (k.stats or {}).items() if value is not None}
            offer = {}
            for key, value in (r.stats or {}).items():
                key = _swap(key) if flip else key
                if key not in SCORE_FIELDS or value is None or key in kept:
                    continue
                if conflict_family(key) & kept:
                    counts["family_partial_on_keeper"] += 1
                    continue
                if (type(value) not in (int, float) or not math.isfinite(value)
                        or value < 0 or int(value) != value):
                    raise ValueError("Invalid score input")
                offer[key] = value
            if not offer:
                counts["nothing_to_restore"] += 1
                continue
            previous = proposed.setdefault(kid, {})
            if any(key in previous and previous[key] != value for key, value in offer.items()):
                counts["keeper_conflicting_sources"] += 1
                blocked.add(kid)
                del proposed[kid]
                continue
            previous.update(offer)
            counts["flipped"] += int(flip)
        if seen_keepers & proposed.keys():
            raise ValueError("Keeper appears across history partitions")
        seen_keepers.update(proposed)
        result.extend({"match_id": kid, "stats": offer} for kid, offer in proposed.items())
        counts[f"year_{year}_matches"] = len(proposed)
    counts["matches"] = len(result)
    counts["values"] = sum(len(row["stats"]) for row in result)
    return sorted(result, key=lambda row: row["match_id"]), dict(counts)


def generate(before, current, output, mapping):
    rows, counts = restore_rows(before, current, mapping)
    with output.open("wb") as file, gzip.GzipFile(
        filename="", mode="wb", fileobj=file, mtime=0
    ) as zipped:
        for row in rows:
            zipped.write((json.dumps(row, sort_keys=True, allow_nan=False) + "\n").encode())
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("before", "current", "output", "stage"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(generate(args.before, args.current, args.output, read_dedup_stage(args.stage)),
                     sort_keys=True))


if __name__ == "__main__":
    main()
