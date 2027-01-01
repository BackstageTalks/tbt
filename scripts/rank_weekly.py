"""Weekly ATP and WTA singles rankings from the free Matchstat plan, kept privately in tbt-data.

The model reads rankings only from lists published strictly before a match and at most 14 days old. The
pinned archives end on 8 June 2026 (ATP) and 21 September 2026 (WTA). This collector stores every later
Monday list once: about nine calls a week. No CDB write, no paid call. The public log shows only counts.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import json
import os
import re

import _bootstrap  # noqa: F401
from matchstat_bulk_collect import Client, KeyPool, Stop, accounts, rows_of, build_pool
from tennis_state import State, StateError

# The last pinned list of each tour is read again once: it proves both sources agree.
FIRST = {"atp": date(2026, 6, 8), "wta": date(2026, 9, 21)}
PAGE, MAX_PAGES = 500, 30
MIN_ROWS = 800  # the provider lists ranks 1 to 900 of each tour (run 51198915037)
SETTLE = timedelta(days=4)  # a Monday without a new list (second week of a Slam) is final after this


def mondays(tour, today):
    day = FIRST[tour]
    while day <= today:
        yield day
        day += timedelta(days=7)


def parse_day(value):
    text = str(value or "")
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return datetime.strptime(text, "%d.%m.%Y").date()
        except ValueError:
            return None


def integer(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and not value.is_integer():
        return None
    text = str(value if not isinstance(value, float) else int(value)).replace(",", "").strip()
    return int(text) if re.fullmatch(r"\d{1,6}", text) else None


def parse(rows):
    """(list date, [[provider id, name, country, rank, points]]) of one page; anything unclear is refused."""
    days, out = set(), []
    for row in rows:
        player = row.get("player") if isinstance(row, dict) else None
        if not isinstance(player, dict):
            raise ValueError("ranking row without a player")
        rank, name = integer(row.get("position")), " ".join(str(player.get("name") or "").split())
        points = integer(row.get("pts") if row.get("pts") is not None else row.get("point"))
        if not rank or not name or not str(player.get("id") or "").isdigit():
            raise ValueError("ranking row without rank or identity")
        days.add(parse_day(row.get("date")))
        out.append([int(player["id"]), name, str(player.get("countryAcr") or ""), rank, points])
    if len(days) != 1 or None in days:
        raise ValueError("one page mixes ranking dates")
    return days.pop(), out


def core(tour, day, page):
    """The main list; it says itself whether another page follows."""
    return f"/{tour}/ranking/singles", {"filter": f"RankingDate:{day}", "pageSize": PAGE, "pageNo": page}


def dated(tour, day, page):
    """The dated snapshot, the same list by another route."""
    return f"/ranking/{tour}", {"group": "singles", "date": day.strftime("%d.%m.%Y"), "page": page, "limit": PAGE}


def read_list(client, tour, day, routes=(core, dated)):
    """The whole singles list valid on `day`, or None when the provider has none."""
    refused = []
    for route in routes:
        try:
            found = read_route(client, tour, day, route)
        except ValueError as exc:
            refused.append(f"{route.__name__}: {exc}")
            continue
        if found:
            return found
    if refused:
        raise ValueError("; ".join(refused))
    return None


def read_route(client, tour, day, route):
    listed, rows, size, seen = None, {}, None, []
    for page in range(1, MAX_PAGES + 1):
        payload = client.get("ranking", *route(tour, day, page))
        if not isinstance(payload, list) and not (isinstance(payload, dict) and isinstance(payload.get("data"), list)):
            raise ValueError(f"unreadable ranking page after {seen}")  # never the end of a list
        found = rows_of(payload)
        if not found:
            break
        stamp, parsed = parse(found)
        if listed is not None and stamp != listed:
            raise ValueError("ranking date changed between pages")
        listed, before = stamp, len(rows)
        for row in parsed:
            if rows.setdefault(row[0], row)[3] != row[3]:
                raise ValueError("one player with two ranks")
        seen.append(f"{len(found)}:{min(row[3] for row in parsed)}-{max(row[3] for row in parsed)}")
        size = size or len(found)
        if len(rows) == before:
            break
        if isinstance(payload, dict) and isinstance(payload.get("hasNextPage"), bool):
            if not payload["hasNextPage"]:
                break
        elif len(found) < size:
            break
    else:
        raise ValueError("ranking list has too many pages")
    if listed is None:
        return None
    if listed > day:
        raise ValueError(f"ranking list from the future ({listed})")
    if len(rows) < MIN_ROWS:
        raise ValueError(f"ranking list has only {len(rows)} players, pages {seen}")
    ranks = sorted(row[3] for row in rows.values())
    if ranks[0] != 1 or max(after - before for before, after in zip(ranks, ranks[1:])) > 10 or ranks[-1] > len(ranks) + 25:
        raise ValueError(f"ranking list has gaps, pages {seen}")  # ties leave small gaps only
    return listed, sorted(rows.values(), key=lambda row: (row[3], row[0]))


def collect(state, client, today, weeks):
    checked = state.data.setdefault("checked", {})   # "tour:Monday" -> date of the list valid that day
    stored = state.data.setdefault("lists", {})      # "tour:list date" -> number of players
    report = {"new_lists": {}, "errors": {}, "waiting": []}
    todo = sorted(((day, tour) for tour in FIRST for day in mondays(tour, today)
                   if f"{tour}:{day}" not in checked), reverse=True)  # newest first: it feeds the next predictions
    for day, tour in todo[:weeks]:
        key = f"{tour}:{day}"
        try:
            found = read_list(client, tour, day)
        except Stop as exc:
            if str(exc)=="target_skipped":continue
            report["stop_reason"] = str(exc)
            break
        except ValueError as exc:
            report["errors"][key] = str(exc)
            continue
        if found is None:
            report["errors"][key] = "no list"
            continue
        listed, rows = found
        if f"{tour}:{listed}" not in stored:
            # No capture time inside: after an interrupted run the same list gives the same file.
            try:
                state.archive(f"rank-weekly/{tour}-{listed}", {
                    "schema": 1, "source": "matchstat", "tour": tour, "date": str(listed),
                    "columns": ["player_id", "name", "country", "rank", "points"], "rows": rows})
            except StateError as exc:
                report["errors"][key] = str(exc)
                continue
            stored[f"{tour}:{listed}"] = report["new_lists"][f"{tour}:{listed}"] = len(rows)
        if listed == day or day + SETTLE <= today:
            checked[key] = str(listed)
        else:
            report["waiting"].append(key)
        state.save()
    report["left"] = len([1 for day, tour in todo if f"{tour}:{day}" not in checked])
    report["newest"] = {tour: max((k.split(":")[1] for k in stored if k.startswith(tour)), default=None) for tour in FIRST}
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weeks", type=int, default=80, help="lists to read at most in this run")
    ap.add_argument("--max-requests", type=int, default=50, help="calls per key")
    args = ap.parse_args()
    if not 1 <= args.weeks <= 200 or not 1 <= args.max_requests <= 50:
        raise SystemExit("weeks must be 1..200 and max-requests 1..50")
    today = datetime.now(timezone.utc).date()
    client = build_pool(accounts(os.environ), args.max_requests, 0)
    try:
        report = collect(State("rank-weekly"), client, today, args.weeks)
    finally:
        client.close()
    report["requests"] = client.attempts
    print(json.dumps(report, sort_keys=True, indent=1))
    stale = [tour for tour, day in report["newest"].items()
             if day is None or (today - date.fromisoformat(day)).days > 14]
    if stale:  # the model ignores older lists, so this must not pass silently
        raise SystemExit("Newest ranking list is older than 14 days: " + ", ".join(stale))


if __name__ == "__main__":
    main()
