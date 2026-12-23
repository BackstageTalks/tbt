"""bet365 break-point conversion from the private PulseScore archive: preflight for the guarded CDB import.

Selects NULL break-point rates only where both players, the time and the full score agree with one CDB
match. Writes a local staging file. The staged-stats workflow owns the lock, backup, write and readback.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import gzip
import json
import os
from pathlib import Path
import re
import subprocess
import unicodedata

REPO = "BackstageTalks/tbt-data"
FOLDER = "research/tennis-jobs/pulse-results/"
FILE = re.compile(re.escape(FOLDER) + r"(\d{4}-\d{2}-\d{2})-\d{6}-bet365-\d{3}\.json\.gz")
DAYS = 40            # the provider keeps 30 days
NEAR = timedelta(hours=36)
ROUNDED = 0.0051     # the provider rounds to whole percent
MIN_CHECKED = 100    # matches where both sources have the value
MIN_AGREEMENT = 0.90
RETURN, SERVE, COUNT = "break_point_return_win", "break_point_serve_win", "return_break_points_converted_count"


def gh(*args):
    return subprocess.check_output(["gh", "api", *args])


def archive(now, call=gh):
    """(commit, rows by event). The newest copy of an event wins."""
    commit = json.loads(call(f"repos/{REPO}/commits/main"))["sha"]
    tree = json.loads(call(f"repos/{REPO}/git/trees/{commit}?recursive=1"))
    if tree.get("truncated"):
        raise ValueError("Archive listing is incomplete")
    first = (now - timedelta(days=DAYS)).date().isoformat()
    names = sorted(item["path"] for item in tree["tree"]
                   if (found := FILE.fullmatch(item["path"])) and found[1] >= first)
    events = {}
    for name in names:
        page = json.loads(gzip.decompress(call("-H", "Accept: application/vnd.github.raw",
                                               f"repos/{REPO}/contents/{name}?ref={commit}")))
        if page.get("book") != "bet365" or page.get("feed") != "results":
            raise ValueError("Unexpected archive file")
        for part in page["pages"]:
            events.update({str(row["eventId"]): row for row in part["rows"]})
    return commit, len(names), events


def name_key(name):
    text = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    return frozenset(re.findall("[a-z]+", text))


def pair_key(one, two):
    one, two = name_key(one), name_key(two)
    return frozenset((one, two)) if one and two and one != two else None


def same_score(row, stats, sides):
    sets = (row.get("statistics") or {}).get("sets") or {}
    home, away = sets.get("home") or [], sets.get("away") or []
    if len(home) != len(away) or len(home) < 2 or len(home) != stats.get("total_sets"):
        return False
    known = [stats.get(f"p{side}_set{number}_games") for number in (1, 2) for side in sides]
    games = [stats.get(f"p{side}_games_won") for side in sides]  # each player's games settle the last set too
    return (known == [home[0], away[0], home[1], away[1]] and games == [sum(home), sum(away)]
            and stats.get("total_games") == sum(games))


def evidence(stats, side, other):
    """Every stored form of one conversion rate: legacy alias, exact counts and the opponent's saved points."""
    get = stats.get
    known = [get(f"p{side}_break_points_won"), get(f"p{side}_{RETURN}")]
    if (saved := get(f"p{other}_{SERVE}")) is not None:
        known.append(1 - saved)
    if total := get(f"p{side}_{RETURN}_total_n"):
        known.append(get(f"p{side}_{COUNT}") / total)
    if (total := get(f"p{other}_{SERVE}_total_n")) and (saved := get(f"p{other}_{SERVE}_won_n")) is not None:
        known.append(1 - saved / total)
    return [value for value in known if value is not None]


def additions(rates, stats, sides):
    """NULL-only values of one match. Zero is never used: it can also mean that there was no break point."""
    new = {}
    for rate, side, other in zip(rates, sides, reversed(sides)):
        won, faced = f"p{side}_{RETURN}", f"p{other}_{SERVE}"
        converted = stats.get(f"p{side}_{COUNT}") or 0
        if not rate or not converted > 0:
            continue
        # The stored number of breaks must give this rate for some whole number of break points.
        if abs(converted / max(converted, round(converted / rate)) - rate) > ROUNDED:
            continue
        if any(abs(known - rate) > ROUNDED for known in evidence(stats, side, other)):
            continue
        new.update({field: round(value, 2) for field, value in ((won, rate), (faced, 1 - rate))
                    if stats.get(field) is None})
    return new


def select(events, matches):
    """`matches`: dicts with match_id, scheduled_at, player names and stats."""
    index = defaultdict(list)
    for match in matches:
        if key := pair_key(match["player1_name"], match["player2_name"]):
            index[key].append(match)
    counts, found = Counter(events=len(events)), defaultdict(list)
    for row in events.values():
        key = None if "/" in f"{row.get('home')}{row.get('away')}" else pair_key(row.get("home"), row.get("away"))
        rates = (row.get("metrics") or {}).get("breakPointConversionPct") or {}
        rates = [rates.get("home"), rates.get("away")]
        if key is None or not all(type(rate) in (int, float) and 0 <= rate <= 100 for rate in rates):
            counts["not_usable"] += 1
            continue
        seen = datetime.fromisoformat(row["createdAt"].replace("Z", "+00:00"))
        near = [match for match in index[key] if abs(match["scheduled_at"] - seen) < NEAR]
        if len(near) != 1:
            counts["no_single_match"] += 1
            continue
        match = near[0]
        sides = (1, 2) if name_key(match["player1_name"]) == name_key(row["home"]) else (2, 1)
        if not same_score(row, match["stats"], sides):
            counts["score_not_confirmed"] += 1
            continue
        found[match["match_id"]].append((match, [rate / 100 for rate in rates], sides))
    rows = []
    for match_id, hits in sorted(found.items()):
        if len(hits) != 1:
            counts["repeated_match"] += 1
            continue
        match, rates, sides = hits[0]
        known = [match["stats"].get(f"p{side}_{RETURN}") for side in sides]
        if None not in known:
            counts["checked"] += 1
            counts["agree"] += all(abs(a - b) <= ROUNDED for a, b in zip(known, rates))
        if new := additions(rates, match["stats"], sides):
            rows.append({"match_id": match_id, "stats": new})
    counts["confirmed"] = len(found)
    if counts["checked"] < MIN_CHECKED:
        counts["held_back"], rows = len(rows), []  # too little proof today: add nothing, do not fail
    elif counts["agree"] < MIN_AGREEMENT * counts["checked"]:
        raise ValueError(f"bet365 agrees with the CDB in {counts['agree']} of {counts['checked']} matches only")
    return rows, dict(counts)


def load(history, now):
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    first = now - timedelta(days=DAYS)
    columns = ["match_id", "scheduled_at", "player1_name", "player2_name", "stats_json"]
    matches = []
    for year in sorted({first.year, now.year}):
        path = history / f"history-{year:04d}.parquet"
        if not path.is_file():
            continue
        table = pq.read_table(path, columns=columns)
        table = table.filter(pc.greater_equal(table["scheduled_at"], first))
        for row in table.to_pylist():
            matches.append({**row, "match_id": str(row["match_id"]), "year": year,
                            "stats": json.loads(row.pop("stats_json") or "{}")})
    return matches


def main():
    args = argparse.ArgumentParser()
    for name in ("--history-dir", "--staged", "--expected", "--provenance"):
        args.add_argument(name, type=Path, required=True)
    args = args.parse_args()
    now = datetime.now(timezone.utc)
    commit, files, events = archive(now)
    matches = load(args.history_dir, now)
    rows, counts = select(events, matches)
    years = {match["match_id"]: match["scheduled_at"].year for match in matches}
    args.staged.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
    args.expected.write_text(json.dumps({
        "staged_matches": len(rows), "new_stat_values": sum(len(row["stats"]) for row in rows),
        "changed_years": sorted({years[row["match_id"]] for row in rows})}), encoding="utf-8")
    args.provenance.write_text(json.dumps({
        "source": "pulsescore_bet365_break_points_v1", "archive_commit": commit, "archive_files": files,
        "precision": "whole percent; saved = 1 - opponent conversion", "run_id": os.environ.get("GITHUB_RUN_ID"),
        "counts": counts}, sort_keys=True), encoding="utf-8")
    print(json.dumps({"files": files, "staged_matches": len(rows), **counts}, sort_keys=True))


if __name__ == "__main__":
    main()
