"""Private archive to digest-pinned ACE/DF proposals. No provider or CDB writes."""
import argparse
import base64
import datetime as dt
import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple

from cdb_matchstat_batch import RAPTOR_SCHEMA, digest, preflight, unique_object
from matchstat_draws_pair import norm
from raptor_priority import pairable, round_code
from raptor_replay import fields, history_rows, reasons
from tennis_collect import SEGMENTS, full, gaps, index_of, pair
from tennis_state import ROOT, State, blob_sha, github


class Anchor(NamedTuple):
    row: dict
    side: int
    event: tuple
    rnd: str
    canonical: str
    refs: tuple
    pids: tuple
    edition_id: object


def archive():
    State("nightly")  # mandatory private repository check
    tree = "main"
    for part in [*ROOT.split("/"), "pages", None]:
        status, data = github("GET", "/git/trees/" + tree)
        if status != 200 or data.get("truncated") is not False:
            raise RuntimeError("Archive index unavailable or truncated")
        if part:
            tree, = [e["sha"] for e in data["tree"] if e["path"] == part and e["type"] == "tree"]
    for entry in data["tree"]:
        name = entry["path"]
        if not re.search(r"-raptor-(main|B)-.*\.json\.gz$", name):
            continue
        status, blob = github("GET", "/git/blobs/" + entry["sha"])
        if status != 200:
            raise RuntimeError("Missing Raptor archive blob")
        raw = base64.b64decode(blob["content"])
        if blob_sha(raw) != entry["sha"]:
            raise RuntimeError("Archive integrity mismatch")
        page = json.loads(gzip.decompress(raw), object_pairs_hook=unique_object)
        if page.get("account") != ("raptor:main" if "-raptor-main-" in name else "raptor:B"):
            raise ValueError("Archive account mismatch")
        yield page


def event_key(item, row):
    event = item["tournament"]
    day = dt.date.fromisoformat(item["date"][:10])
    surface = str(event.get("surface") or "").lower()
    if (surface not in ("hard", "clay", "grass", "carpet") or surface != str(row["surface"]).lower()
            or day.year != row["day"].year or abs((row["day"] - day).days) > 1):
        return None
    city = re.sub(r"^challenger | \((?:hard|clay|grass|carpet)\)$| (?:ch|125)$",
                  "", str(event.get("name") or "").lower())
    # Do not collapse consecutively numbered events at the same venue.
    if any(c.isdigit() for c in city) or any(c.isdigit() for c in str(row["tournament"]).split(",")[0]):
        return None
    name = tuple(norm(city))
    if not name or name != tuple(norm(str(row["tournament"] or "").split(",")[0])):
        return None
    rnd = round_code(item.get("round"))
    qualifying = rnd in ("q_sf", "q_final", "q1", "q2", "q3")
    return row["tour"], name, surface, day.year, qualifying


def evidence(pages, slot):
    listings, details = {}, {}
    blocked = set()
    for page in pages:
        if page["account"] != "raptor:" + slot:
            continue
        for key, response in page["responses"].items():
            data = response.get("data")
            if key.startswith("matches/") and isinstance(data, list):
                target, records = listings, data
            elif key.startswith("stats/") and isinstance(data, dict):
                target, records = details, [data]
            else:
                continue
            for record in records:
                if not isinstance(record, dict):
                    continue
                mid = record.get("id" if target is listings else "match_id")
                if type(mid) is not int or mid <= 0:
                    continue
                if target is details and key != f"stats/{mid}":
                    blocked.add(mid)
                # Repeated fetch timestamps have no bearing on the evidence.
                value = {k: v for k, v in record.items() if k != "fetched_at"}
                if target.setdefault(mid, value) != value:
                    blocked.add(mid)
    return listings, details, blocked


def valid_counts(stats, st):
    """Check that the complete raw service card belongs to a possible match."""
    games = 0
    for role in ("winner", "loser"):
        card = stats[role]
        total, first, served = (card.get(k) for k in ("serve_points", "first_serves_in", "service_games"))
        if any(type(n) is not int or n < 0 for n in (total, first, served)):
            return False
        if not served or total < 4 * served or card["aces"] > total or card["double_faults"] > total - first:
            return False
        games += served
    tiebreaks = sum({st[f"p1_set{n}_games"], st[f"p2_set{n}_games"]} == {6, 7}
                    for n in range(1, int(st["total_sets"]) + 1))
    return games + tiebreaks == st["p1_games_won"] + st["p2_games_won"]


def proposals(pages, rows, slot):
    tour, _, group = SEGMENTS[slot]
    rows = [r for r in rows if r["tour"] == tour and r["group"] == group]
    index = index_of(rows)
    names, refs = defaultdict(set), defaultdict(set)
    for row in rows:
        for pid, name in row["p"]:
            names[full(name)].add(pid)
    listings, details, blocked = evidence(pages, slot)
    anchors, targets, editions = {}, defaultdict(set), defaultdict(list)
    players, reverse, event_ids = defaultdict(set), defaultdict(set), defaultdict(set)
    report = Counter(listings=len(listings), details=len(details), conflicting_copies=len(blocked))
    source_names = defaultdict(set)
    for item in listings.values():
        for role in ("winner", "loser"):
            person = item.get(role)
            if isinstance(person, dict) and person.get("player_id") and isinstance(person.get("name"), str):
                source_names[str(person["player_id"])].add(full(person["name"]))
    for mid, item in listings.items():
        if mid in blocked or item.get("score_status") != "completed":
            continue
        try:
            hit = pair(item, tour, group, index)
            if not hit:
                continue
            r, side = hit
            if r["status"] != "finished" or not r["tournament_id"] or not pairable(r, full):
                continue
            targets[r["id"]].add(mid)
            key = event_key(item, r)
            if not key:
                continue
            rejects = set(reasons(item, r, side, {}))
            if rejects - {"player_ids", "edition", "round"}:
                continue
            rnd, canonical = round_code(item.get("round")), round_code(r["round_name"])
            if rnd not in {"q1", "q2", "q3", "q_sf", "q_final", "r32", "r16", "qf", "sf", "final"} or not canonical:
                continue
            ids = tuple(str(item[who].get("player_id") or "") for who in ("winner", "loser"))
            pids = tuple(r["p"][s-1][0] for s in (side, 3-side))
            if (any(not ref.strip() or ref.lower() in ("nan", "none", "null") for ref in ids)
                    or len(set(ids)) != 2 or len(set(pids)) != 2
                    or any(pid in ("", "None", "nan") or names[full(name)] != {pid} for pid, name in r["p"])):
                continue
            eid = item["tournament"].get("edition_id")
            if eid is not None and not str(eid).strip():
                continue
            if eid is not None:
                event_ids[str(eid), key[-1]].add((key, r["tournament_id"]))
            anchors[mid] = Anchor(r, side, key, rnd, canonical, ids, pids, eid)
            editions[key].append(mid)
            for ref, pid in zip(ids, pids):
                players[ref].add(pid)
                reverse[pid].add(ref)
                if rnd == canonical and not gaps(r):
                    refs[ref].add(r["id"])
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            report["malformed"] += 1
    out = []
    for mid, stats in details.items():
        if mid not in anchors:
            report["no_exact_anchor"] += 1
            continue
        r, side, key, rnd, canonical, ids, pids, eid = anchors[mid]
        if len(targets[r["id"]]) != 1 or listings[mid].get("has_stats") is not True:
            report["ambiguous_target"] += 1
            continue
        missing = gaps(r)
        if not missing:
            report["already_complete"] += 1
            continue
        if stats.get("source_derived") is not False or not stats.get("source"):
            report["derived_or_unknown"] += 1
            continue
        # Both bindings must also be witnessed in a different exact match.
        if any(len(source_names[ref]) != 1 or players[ref] != {pid} or reverse[pid] != {ref}
               or not any(len(targets[other]) == 1 for other in refs[ref] - {r["id"]})
               for ref, pid in zip(ids, pids)):
            report["unconfirmed_players"] += 1
            continue
        # Qualifying and main draws can have different canonical tournament IDs.
        peers = [anchors[m] for m in editions[key] if m != mid
                 and abs((anchors[m].row["day"] - r["day"]).days) <= 10]
        tids = {a.row["tournament_id"] for a in peers}
        eids = {str(a.edition_id) for a in peers if a.edition_id is not None}
        if eid is not None:
            eids.add(str(eid))
        support = [a for a in peers if len(targets[a.row["id"]]) == 1 and not gaps(a.row)
                   and (a.rnd == a.canonical or (a.rnd, a.canonical) == ("q_sf", "q1"))]
        if (len({a.row["id"] for a in support}) < 2 or tids != {r["tournament_id"]}
                or len(eids) > 1 or any(len(event_ids[e, key[-1]]) != 1 for e in eids)):
            report["unconfirmed_edition"] += 1
            continue
        # q_sf is not universally round 1. Require independent same-draw
        # examples plus a separately matched qualifying final.
        if rnd != canonical:
            same = [a for a in support if a.rnd == rnd]
            if ((rnd, canonical) != ("q_sf", "q1") or len({a.row["id"] for a in same}) < 2
                    or any(a.canonical != canonical for a in peers if a.rnd == rnd)
                    or not any(a.rnd == a.canonical == "q_final" for a in support)):
                report["unconfirmed_round"] += 1
                continue
        if any(not isinstance(stats.get(role), dict)
               or ("player_id" in stats[role] and str(stats[role]["player_id"]) != ref)
               for role, ref in zip(("winner", "loser"), ids)):
            report["detail_identity"] += 1
            continue
        values = fields(stats, side)
        if (len(values) != 4 or any(r["st"].get(k) not in (None, v) for k, v in values.items())
                or not valid_counts(stats, r["st"])):
            report["detail_conflict"] += 1
            continue
        out.append({"match_id": r["id"], "stats": {k: values[k] for k in missing}})
    report["matches"] = len(out)
    report["fields"] = sum(len(row["stats"]) for row in out)
    return out, dict(report)


def build(pages, history):
    pages, rows = list(pages), list(history_rows(history))
    if not pages or not rows:
        raise ValueError("Missing archive or history")
    output, report = [], {}
    for slot in ("main", "B"):
        additions, report[slot] = proposals(pages, rows, slot)
        output.extend(additions)
    ids = {x["match_id"] for x in output}
    selected = [r for r in rows if r["id"] in ids]
    if len(ids) != len(output) or len(selected) != len(ids):
        raise ValueError("Ambiguous canonical ID")
    years = {r["partition"] for r in selected}
    pins = {year: digest(history / f"history-{year}.parquet") for year in years}
    return {"source": RAPTOR_SCHEMA, "rows": output, "year_digests": pins}, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.exists():
        raise ValueError("Refusing to reuse a batch path")
    batch, report = build(archive(), args.history)
    if batch["rows"]:
        args.out.write_text(json.dumps(batch, sort_keys=True), encoding="utf-8")
        preflight(args.out, digest(args.out), args.history)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
