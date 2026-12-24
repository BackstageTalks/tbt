"""Point-by-point of finished Challenger and ITF singles from API PRO: bounded private collector.

It asks only for matches that have serve statistics but no break point totals. Matches without statistics never had
points (5,598 asked, none found), so they are left out. The points go to tbt-data unchanged in content, in a shorter form,
each with the result of the comparison with the CDB. Only "agrees" is verified; everything else is kept for review.
It works only from 22:00 Bratislava to 22:05 UTC, so it uses what the day leaves and never touches the next provider day.
No CDB write, no model input. The log is public and shows only counts. Every call is reserved in the shared budget.
"""
import _bootstrap  # noqa: F401
import argparse
from collections import Counter
from datetime import datetime, time, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import tempfile

from tbt.errors import ProviderError
from tbt.providers.budget import RequestBudgetExceeded
from tbt.providers.quota_clock import BRATISLAVA, next_provider_reset
from tbt.providers.shared_budget import ITF_CANDIDATE
from tbt.providers.tennisapi_pbp_replay import replay_point_by_point

HOST = "tennisapi1.p.rapidapi.com"
LEVELS = {"Challenger": 0, "ITF Women": 1, "ITF Men": 1}   # lower number is asked first
COLUMNS = ["scheduled_at", "tournament_level", "status", "player1_id", "player2_id", "winner_id", "player1_name", "player2_name",
           "stats_json", "provider_context_json"]
CHUNK = 400         # matches in one private file; a crash loses at most this many paid answers
MAX_CALLS = 9000    # the shared daily limit of ITF calls
MAX_ERRORS = 5      # failed answers in a row that stop the run
EVENING = time(22)                      # Bratislava
STOP_BEFORE = timedelta(minutes=4)      # 22:05 UTC; the shared guard itself stops at 22:07
BP = ("p1_break_point_serve_win_total_n", "p2_break_point_serve_win_total_n")


def in_window(instant):
    reset = next_provider_reset(instant)
    start = datetime.combine((reset - STOP_BEFORE).astimezone(BRATISLAVA).date(), EVENING, BRATISLAVA)
    if start > reset:       # in summer the reset is after local midnight
        start = datetime.combine(start.date() - timedelta(days=1), EVENING, BRATISLAVA)
    return start <= instant < reset - STOP_BEFORE


def set_scores(stats, side, other, home_won):
    """The final games of every set as (home, away) from the CDB, or None when they are missing or contradict each other."""
    def whole(name):
        value = stats.get(name)
        return int(value) if isinstance(value, (int, float)) and value >= 0 and value == int(value) else None
    count, games = whole("total_sets"), [whole(f"{name}_games_won") for name in (side, other)]
    if count is None or not 2 <= count <= 5 or None in games:
        return None
    sets = [[whole(f"{name}_set{n}_games") for name in (side, other)] for n in range(1, count + 1)]
    missing = [n for n, pair in enumerate(sets) if pair == [None, None]]
    if len(missing) == 1:       # the total gives the one set that is not stored
        sets[missing[0]] = [total - sum(pair[i] for pair in sets if pair[i] is not None) for i, total in enumerate(games)]
    if any(None in pair or min(pair) < 0 or pair[0] == pair[1] for pair in sets):
        return None
    won = sum(home > away for home, away in sets)
    if [sum(pair[i] for pair in sets) for i in (0, 1)] != games or (won > count - won) is not home_won:
        return None
    if [won, count - won] != [whole(f"{name}_sets_won") for name in (side, other)]:
        return None
    return [tuple(pair) for pair in sets]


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
    if any(stats.get(f"{name}_service_points_total_n") is None for name in ("p1", "p2")):
        return None     # nothing to verify the points against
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
    winner = str(row["winner_id"] or "")
    score = set_scores(stats, side, other, winner == home) if winner in (home, away) else None
    if not score or stats.get("tiebreak_sets") != 0:
        return None     # its points could not be verified, so they are not bought
    return {"id": int(event), "start": row["scheduled_at"].isoformat(), "level": level, "home": home, "away": away,
            "serve": [stats.get(f"{name}_service_points_total_n") for name in (side, other)],
            "tiebreaks": stats.get("tiebreak_sets"),
            "score": score}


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
    """"agrees" only when the points give every set score and both serve totals that the CDB already has."""
    if item["tiebreaks"] != 0:
        return "tiebreak"       # the replay does not support it yet
    if any(type(n) not in (int, float) or n <= 0 or n != int(n) for n in item["serve"]):
        return "no_serve_total"
    if not item["score"]:
        return "no_set_score"
    try:
        counts = replay_point_by_point(payload, event_id=item["id"], expected_sets=item["score"])["counts"]
    except ProviderError:
        return "not_replayed"   # also when the points end in another score, for example with the players swapped
    same = [counts.get(f"p{side}_service_points_played", 0) for side in (1, 2)] == [int(n) for n in item["serve"]]
    return "agrees" if same else "differs"


def collect(state, client, items, now, calls, clock=lambda: datetime.now(timezone.utc)):
    known = {name: set(state.data.get(name, [])) for name in ("verified", "review", "empty")}
    tally, chunk, files, errors, reason = Counter(), [], 0, 0, "queue_done"

    def flush():
        nonlocal chunk, files
        if chunk:
            state.archive(f"pbp/{now:%Y-%m-%d-%H%M%S}-{files:03d}", {"schema": 1, "source": "tennisapi1", "matches": chunk})
            files += 1
            for row in chunk:
                known["verified" if row["check"] == "agrees" else "review"].add(row["id"])
            chunk = []
        state.data.update({name: sorted(ids) for name, ids in known.items()})
        state.save()

    def ask(item):
        """(answer or None, stop reason or None). A paid answer that came with a stop is kept and counted."""
        before, answer, stop = client.attempts, None, None
        token = ITF_CANDIDATE.set(item["level"].startswith("ITF"))
        try:
            answer = client.get(f"https://{HOST}/api/tennis/event/{item['id']}/point-by-point")
        except RequestBudgetExceeded as error:
            answer, stop = getattr(error, "response", None), "daily_budget"
        except Exception as error:  # network: the answer is unknown, the match stays in the queue
            tally[type(error).__name__] += 1
        finally:
            ITF_CANDIDATE.reset(token)
            tally["calls"] += client.attempts - before
        return answer, stop

    def keep(item, answer):
        """True when the answer is settled, False when the match must be asked again."""
        if answer.status_code == 204:
            known["empty"].add(item["id"])
            tally["empty"] += 1
            return True
        try:
            if answer.status_code != 200:
                raise ValueError("no data")
            payload = answer.json()
            claimed = payload.get("eventId", payload.get("event_id"))
            if claimed is not None and str(claimed) != str(item["id"]):
                raise ValueError("other match")
            points = shorten(payload)
            if not any(game[5] for _, games in points for game in games):
                raise ValueError("no points")
        except (ValueError, KeyError, TypeError, AttributeError):
            tally[f"unreadable_{answer.status_code}"] += 1
            return False
        verdict = check(payload, item)
        tally["stored"] += 1
        tally[verdict] += 1
        chunk.append({key: item[key] for key in ("id", "start", "level", "home", "away")}
                     | {"received_at": clock().isoformat(), "check": verdict, "sets": points})
        return True

    try:
        for item in items:
            if tally["calls"] >= calls:
                reason = "run_cap"
                break
            if not in_window(clock()):
                reason = "outside_window"
                break
            answer, stop = ask(item)
            if answer is not None and answer.status_code == 429:
                tally["limited_429"] += 1
                reason = "rate_limited"
                break
            errors = 0 if answer is not None and keep(item, answer) else errors + 1
            if stop or errors >= MAX_ERRORS:
                reason = stop or "provider_errors"
                break
            if len(chunk) >= CHUNK:
                flush()
    finally:
        flush()
    return {"status": reason, "queue": len(items), "left": len(items) - tally["stored"] - tally["empty"],
            "verified_total": len(known["verified"]), "review_total": len(known["review"]), "files": files,
            **dict(sorted(tally.items()))}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--calls", type=int, default=3000)
    parser.add_argument("--seasons", type=int, default=1, help="this year and the years before it")
    args = parser.parse_args()
    if not 1 <= args.calls <= MAX_CALLS or not 1 <= args.seasons <= 3:
        raise SystemExit("Invalid limits")
    from tbt.providers.guarded_rapidapi import GuardedRapidApiHttp
    from tennis_state import REPO, State
    now = datetime.now(timezone.utc)
    if not in_window(now):
        print('BLINQ_PBP_ARCHIVE {"status": "outside_window", "calls": 0}')
        return
    state = State("pbp")
    with tempfile.TemporaryDirectory() as folder:
        for year in range(now.year, now.year - args.seasons, -1):
            subprocess.run(["gh", "release", "download", "tbt-data-v1", "-R", REPO, "-p", f"history-{year}.parquet", "-D", folder],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        items = queue(sorted(Path(folder).glob("*.parquet")), {i for name in ("verified", "review", "empty") for i in state.data.get(name, [])}, now)
    with GuardedRapidApiHttp(os.environ.get("RAPIDAPI_KEY", ""), HOST) as client:
        report = collect(state, client, items, now, args.calls)
    print("BLINQ_PBP_ARCHIVE " + json.dumps(report))
    if report["status"] in ("provider_errors", "rate_limited"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
