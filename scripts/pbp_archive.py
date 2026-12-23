"""Point-by-point of finished Challenger and ITF singles from API PRO: bounded private collector.

It asks only for matches that have serve statistics but no break point totals. Matches without statistics never had
points (5,598 asked, none found), so they are left out. The points go to tbt-data unchanged in content, in a shorter form.
No CDB write, no model input. The log is public and shows only counts. Every call is reserved in the shared budget.
"""
import _bootstrap  # noqa: F401
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import tempfile

from tbt.errors import ProviderError
from tbt.providers.budget import RequestBudgetExceeded
from tbt.providers.shared_budget import ITF_CANDIDATE
from tbt.providers.tennisapi_pbp_replay import replay_point_by_point

HOST = "tennisapi1.p.rapidapi.com"
LEVELS = {"Challenger": 0, "ITF Women": 1, "ITF Men": 1}   # lower number is asked first
COLUMNS = ["scheduled_at", "tournament_level", "status", "player1_id", "player2_id", "player1_name", "player2_name",
           "stats_json", "provider_context_json"]
CHUNK = 400         # matches in one private file; a crash loses at most this many paid answers
MAX_CALLS = 9000    # the shared daily limit of ITF calls
MAX_ERRORS = 5      # failed answers in a row that stop the run
BP = ("p1_break_point_serve_win_total_n", "p2_break_point_serve_win_total_n")


def candidate(row, now):
    """The identity needed to read the points later, or None."""
    level = row["tournament_level"]
    if level not in LEVELS or row["status"] != "finished" or row["scheduled_at"] >= now:
        return None
    if "/" in (row["player1_name"] or "") or "/" in (row["player2_name"] or ""):
        return None
    stats = json.loads(row["stats_json"] or "{}")
    if stats.get("p1_aces") is None or all(stats.get(name) is not None for name in BP):
        return None
    context = json.loads(row["provider_context_json"] or "{}")
    marker = context.get("_tbt_tennisapi_pbp") or {}
    if marker.get("status") == "unavailable":
        return None
    event, identity = str(context.get("_tbt_provider_event_id") or ""), context.get("_tbt_event_identity") or {}
    home, away = str(identity.get("home") or ""), str(identity.get("away") or "")
    if (not event.isascii() or not event.isdecimal() or str(identity.get("event_id")) != event or home == away
            or {home, away} != {str(row["player1_id"]), str(row["player2_id"])}):
        return None
    side = "p1" if home == str(row["player1_id"]) else "p2"
    other = "p2" if side == "p1" else "p1"
    return {"id": int(event), "start": row["scheduled_at"].isoformat(), "level": level, "home": home, "away": away,
            "serve": [stats.get(f"{name}_service_points_total_n") for name in (side, other)],
            "tiebreaks": stats.get("tiebreak_sets")}


def queue(paths, done, now):
    import pyarrow.parquet as pq
    found, seen = [], Counter()
    for path in paths:
        for batch in pq.ParquetFile(path).iter_batches(10_000, columns=COLUMNS):
            for row in batch.to_pylist():
                if item := candidate(row, now):
                    seen[item["id"]] += 1
                    found.append(item)
    # One provider match stored twice in the CDB has an unclear identity.
    found = [item for item in found if seen[item["id"]] == 1 and item["id"] not in done]
    found.sort(key=lambda item: item["start"], reverse=True)
    found.sort(key=lambda item: LEVELS[item["level"]])
    return found


def shorten(payload):
    """[[set, [[game, server, winner, home, away, "home:away:description:home type:away type ..."]]]]"""
    sets = payload.get("pointByPoint") if isinstance(payload, dict) else None
    if not isinstance(sets, list):
        raise ValueError("no point list")
    keys = ("homePoint", "awayPoint", "pointDescription", "homePointType", "awayPointType")
    out = []
    for one in sets:
        games = []
        for game in one["games"]:
            score = game.get("score") or {}
            points = " ".join(":".join(str(point.get(key, "")) for key in keys) for point in game.get("points") or [])
            games.append([game["game"], *(score.get(key) for key in ("serving", "scoring", "homeScore", "awayScore")), points])
        out.append([one["set"], games])
    return out


def check(payload, item):
    """Do the points give the serve totals the CDB already has? Only matches without a tie-break can be compared."""
    if item["tiebreaks"] != 0 or None in item["serve"]:
        return "not_compared"
    try:
        counts = replay_point_by_point(payload, event_id=item["id"])["counts"]
    except ProviderError:
        return "not_replayed"
    same = [counts.get(f"p{side}_service_points_played", 0) for side in (1, 2)] == [int(n) for n in item["serve"]]
    return "agrees" if same else "differs"


def collect(state, client, items, now, calls):
    done, empty = set(state.data.get("done", [])), set(state.data.get("empty", []))
    tally, chunk, files, errors, reason = Counter(), [], 0, 0, "queue_done"

    def flush():
        nonlocal chunk, files
        if chunk:
            state.archive(f"pbp/{now:%Y-%m-%d-%H%M%S}-{files:03d}", {"schema": 1, "source": "tennisapi1", "matches": chunk})
            files += 1
            done.update(row["id"] for row in chunk)
            chunk = []
        state.data.update(done=sorted(done), empty=sorted(empty))
        state.save()

    try:
        for item in items:
            if tally["calls"] >= calls:
                reason = "run_cap"
                break
            token = ITF_CANDIDATE.set(item["level"].startswith("ITF"))
            try:
                tally["calls"] += 1
                answer = client.get(f"https://{HOST}/api/tennis/event/{item['id']}/point-by-point")
            except RequestBudgetExceeded:
                tally["calls"] -= 1
                reason = "daily_budget"
                break
            except Exception as error:  # network; the answer is unknown and the match stays in the queue
                tally[type(error).__name__] += 1
                errors += 1
                if errors >= MAX_ERRORS:
                    reason = "provider_errors"
                    break
                continue
            finally:
                ITF_CANDIDATE.reset(token)
            if answer.status_code in (204, 404):
                empty.add(item["id"])
                tally["empty"] += 1
                errors = 0
                continue
            try:
                if answer.status_code != 200:
                    raise ValueError(f"HTTP_{answer.status_code}")
                payload = answer.json()
                claimed = payload.get("eventId", payload.get("event_id"))
                if claimed is not None and str(claimed) != str(item["id"]):
                    raise ValueError("other match")
                points = shorten(payload)
            except (ValueError, KeyError, TypeError, AttributeError):
                tally[f"unreadable_{answer.status_code}"] += 1
                errors += 1
                if errors >= MAX_ERRORS:
                    reason = "provider_errors"
                    break
                continue
            errors = 0
            if not any(game[5] for _, games in points for game in games):
                empty.add(item["id"])
                tally["empty"] += 1
                continue
            tally["stored"] += 1
            tally[check(payload, item)] += 1
            chunk.append({key: item[key] for key in ("id", "start", "level", "home", "away")}
                         | {"received_at": datetime.now(timezone.utc).isoformat(), "sets": points})
            if len(chunk) >= CHUNK:
                flush()
    finally:
        flush()
    return {"status": reason, "queue": len(items), "left": len(items) - tally["stored"] - tally["empty"],
            "stored_total": len(done), "files": files, **dict(sorted(tally.items()))}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--calls", type=int, default=3000)
    parser.add_argument("--seasons", type=int, default=2, help="this year and the years before it")
    args = parser.parse_args()
    if not 1 <= args.calls <= MAX_CALLS or not 1 <= args.seasons <= 3:
        raise SystemExit("Invalid limits")
    from tbt.providers.guarded_rapidapi import GuardedRapidApiHttp
    from tennis_state import REPO, State
    now = datetime.now(timezone.utc)
    state = State("pbp")
    with tempfile.TemporaryDirectory() as folder:
        for year in range(now.year, now.year - args.seasons, -1):
            subprocess.run(["gh", "release", "download", "tbt-data-v1", "-R", REPO, "-p", f"history-{year}.parquet", "-D", folder],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        items = queue(sorted(Path(folder).glob("*.parquet")), set(state.data.get("done", [])) | set(state.data.get("empty", [])), now)
    with GuardedRapidApiHttp(os.environ.get("RAPIDAPI_KEY", ""), HOST) as client:
        report = collect(state, client, items, now, args.calls)
    print("BLINQ_PBP_ARCHIVE " + json.dumps(report))
    if report["status"] == "provider_errors":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
