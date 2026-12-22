"""Offline Raptor audit. Reads private local archives and prints aggregate counts only.

Optional --links JSON must come from an independently verified identity registry.
Per circuit (atp/wta), players maps Raptor player_id to CDB player_id and
editions maps edition_id to [CDB tournament_id, year]. No name-based ID inference.
"""
import argparse
import datetime as dt
import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from raptor_priority import consistent_listing, pairable, round_code, windows
from tennis_collect import FIELDS, SEGMENTS, full, gaps, index_of, months, pair


def history_rows(history):
    import pyarrow.parquet as pq
    from apish_cdb_pilot import COLUMNS, slim

    for path in sorted(history.glob("history-????.parquet")):
        if path.name < "history-2024.parquet":
            continue
        table = pq.ParquetFile(path)
        cols = [k for k in (*COLUMNS, "round_name", "surface") if k in table.schema_arrow.names]
        for batch in table.iter_batches(columns=cols):
            for raw in batch.to_pylist():
                row = slim(raw)
                if row and row["group"] == SEGMENTS["main"][2]:
                    yield dict(row, tournament_id=raw.get("tournament_id"), round_name=raw.get("round_name"),
                               tournament=raw.get("tournament"), surface=raw.get("surface"),
                               status=raw.get("status"), partition=path.stem[-4:])


def reasons(item, row, side, registry):
    event = item.get("tournament") or {}
    if (event.get("circuit"), event.get("level")) != (row["tour"], "challenger"):
        yield "level"
    refs = [str(item[who].get("player_id") or "") for who in ("winner", "loser")]
    ids = [row["p"][s - 1][0] for s in (side, 3 - side)]
    if (not all(refs) or len(set(refs)) < 2 or len(set(ids)) < 2
            or any(pid in ("", "None", "nan") for pid in ids)
            or [registry.get("players", {}).get(ref) for ref in refs] != ids):
        yield "player_ids"
    edition = str(event.get("edition_id") or "")
    if (not edition or not row.get("tournament_id")
            or registry.get("editions", {}).get(edition) != [str(row["tournament_id"]), row["day"].year]):
        yield "edition"
    rnd = round_code(item.get("round"))
    if not rnd or rnd != round_code(row.get("round_name")):
        yield "round"
    sets = item["score"].replace(",", " ").split()
    st = row["st"]
    if (item.get("score_status") != "completed" or len(sets) not in (2, 3)
            or st.get("total_sets") != len(sets)
            or any(not re.fullmatch(r"(?:6-[0-4]|[0-4]-6|7-5|5-7|(?:7-6|6-7)(?:\(\d+\))?)", t)
                   for t in sets)
            or sum(t[0] > t[2] for t in sets) != 2 or sets[-1][0] < sets[-1][2]
            or any(st.get(f"p{s}_set{n}_games") not in (None, int(t[pos]))
                   for n, t in enumerate(sets, 1) for s, pos in ((side, 0), (3 - side, 2)))):
        yield "score"
    elif any(st.get(f"p{s}_set{n}_games") is None for n in range(1, len(sets) + 1) for s in (1, 2)):
        yield "missing_set_score"


def fields(detail, side):
    return {f"p{s}_{key}": val for who, s in (("winner", side), ("loser", 3 - side))
            for key in FIELDS if isinstance(detail.get(who), dict)
            and type(val := detail[who].get(key)) is int and val >= 0}


def replay(pages, rows, links=None, as_of=None):
    rows = list(rows)
    index = index_of(rows)
    result = {}
    for slot in ("main", "B"):
        tour, level, group = SEGMENTS[slot]
        c = Counter(listed=0, has_stats=0, legacy_gaps=0, legacy_fields=0, exact=0,
                    exact_details=0, new_fields=0, completed=0, matches_pages=0, stats_pages=0)
        result[slot] = c
        if as_of:
            targets = [row for row in rows if row["tour"] == tour and row["group"] == group
                       and gaps(row) and pairable(row, full)]
            eligible = {first.isoformat()[:7] for first, _ in windows(months(as_of), targets, gaps)}
            c.update(pairable_cards=len(targets), eligible_months=len(eligible),
                     retained_pages=0, retained_gap_fields=0, consistent_gap_fields=0)
        listings, details = defaultdict(list), defaultdict(list)
        for page in pages:
            if page["account"] != "raptor:" + slot:
                continue
            for key, response in page["responses"].items():
                data = response.get("data")
                if key.startswith("matches/") and isinstance(data, list):
                    c["matches_pages"] += 1
                    keep = as_of and key.split("/")[1] in eligible
                    if keep:
                        c["retained_pages"] += 1
                    for item in data:
                        c["listed"] += 1
                        if not isinstance(item, dict) or type(item.get("id")) is not int:
                            c["invalid_listing"] += 1
                            continue
                        event = item.get("tournament") or {}
                        observed = (event.get("circuit"), event.get("level"))
                        c[tour + "_" + level if observed == (tour, level) else "other_level"] += 1
                        if item.get("has_stats") is True:
                            c["has_stats"] += 1
                            listings[item["id"]].append(item)
                            if keep:
                                try:
                                    hit = pair(item, tour, group, index)
                                    if hit and pairable(hit[0], full):
                                        n = len(gaps(hit[0]))
                                        c["retained_gap_fields"] += n
                                        if n and consistent_listing(item, *hit, tour, level):
                                            c["consistent_gap_fields"] += n
                                except (TypeError, AttributeError, ValueError):
                                    c["invalid_pair"] += 1
                elif key.startswith("stats/") and isinstance(data, dict):
                    c["stats_pages"] += 1
                    if type(data.get("match_id")) is int and key == f"stats/{data['match_id']}":
                        details[data["match_id"]].append(data)
                    else:
                        c["invalid_detail"] += 1
                else:
                    c["invalid_response"] += 1
        pending = defaultdict(list)
        for mid, copies in listings.items():
            item = copies[0]
            if any(other != item for other in copies):
                c["listing_conflict"] += 1
                continue
            try:
                hit = pair(item, tour, group, index)
            except (TypeError, AttributeError, ValueError):
                hit = None
            if not hit:
                c["no_unique_pair"] += 1
                continue
            row, side = hit
            missing = set(gaps(row))
            if not missing:
                c["already_complete"] += 1
                if not details[mid]:
                    continue
            else:
                c["legacy_gaps"] += 1
            detail = details[mid][0] if details[mid] else {}
            values = fields(detail, side)
            c["legacy_fields"] += len(missing & values.keys())
            rejected = list(reasons(item, row, side, (links or {}).get(tour, {})))
            if detail:
                c["paired_details"] += 1
                c["detail_fields"] += len(values)
                c["existing_agree"] += sum(row["st"].get(k) == v for k, v in values.items())
                c["existing_conflict"] += sum(row["st"].get(k) is not None and row["st"][k] != v
                                              for k, v in values.items())
                c["score_agrees"] += "score" not in rejected and "missing_set_score" not in rejected
                c["round_agrees"] += "round" not in rejected
            if rejected:
                c.update("reject_" + reason for reason in rejected)
                continue
            c["exact"] += 1
            if not missing:
                continue
            pending[row["id"]].append((mid, detail, row, values, missing))
        for hits in pending.values():
            if len(hits) != 1:
                c["duplicate_target"] += 1
                continue
            mid, detail, row, values, missing = hits[0]
            if not detail:
                c["missing_detail"] += 1
                continue
            c["exact_details"] += 1
            if (detail.get("source_derived") is not False or len(values) != 4
                    or any(other != detail for other in details[mid])
                    or any(row["st"][k] != v for k, v in values.items() if k not in missing)):
                c["detail_rejected"] += 1
                continue
            c["new_fields"] += len(missing)
            c["completed"] += 1
        n = c["matches_pages"] + c["stats_pages"] + c["invalid_response"]
        for key in ("new_fields", "completed"):
            c[key + "_per_100_archived"] = round(c[key] * 100 / n, 2) if n else None
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=Path, required=True)
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--day")
    parser.add_argument("--links", type=Path)
    parser.add_argument("--as-of", type=dt.date.fromisoformat,
                        help="also count eligible archived listing pages and gap occurrences at this cutoff")
    args = parser.parse_args()
    pages = []
    for path in sorted(args.pages.glob("*-raptor-*.json.gz")):
        with gzip.open(path) as stream:
            page = json.load(stream)
        if not args.day or page["day"] == args.day:
            pages.append(page)
    rows = list(history_rows(args.history))
    if not pages or not rows:
        parser.error("Missing archive or CDB history")
    print(json.dumps(replay(pages, rows, json.loads(args.links.read_text()) if args.links else {}, args.as_of), sort_keys=True))


if __name__ == "__main__":
    main()
