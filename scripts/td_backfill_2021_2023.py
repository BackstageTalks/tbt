"""Pinned TennisData.App inputs for the 2021–2023 offline backfill."""
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from cdb_vendor_season_candidate_audit import ALLOWED_STATS, TOUR_CODE_LABELS, _norm

from cdb_wta_pinned_preflight import fetch_pinned


SOURCES = (
    ("2021-atp-season.csv", "1v-hyb3kzyYjA5NYBV_6Rw0pDzIUMpcgK",
     "823125b27fd7c8530492dc2e875cda6d352026b8baed2e0006790ece32ed67bb"),
    ("2021-wta-season.csv", "1LqiYRtVeNgcCUq71em5ILmzbe_rksZj3",
     "9012c37a689bdb617ced873b83187cbcbc7c5258bb3494fdadd71d64846695c3"),
    ("2022-atp-season.csv", "1OQDvg7Xu16lfV29BWpL7jssBm-f9IzOw",
     "820d9723863cff2df65b8bbace4e0f9f42591c2f371fb8af526ce1d9efd547f8"),
    ("2022-wta-season.csv", "15Uhy3qKzikP4lNsRXpm1fx_gW6B4LM14",
     "6638fbc41a8e5ed275f17cff03acc3a6df85399ba99e12be73fc89cc23185e81"),
    ("2023-atp-season.csv", "1iVCT0ngvXgAfP9gqQvJJ3cMXPi_wBpsX",
     "bba6a2a2c2a9a6d6e0a7a6655fe09bdda1915cb60def7fc4253a12e559c1eece"),
    ("2023-wta-season.csv", "1Q0CI6YGySNzCUmvw4DmvSLesG6R0u1Ga",
     "6025591c5c1a5a1fbbfa0b9bbbf3bf4cb5d7e86a8da47c115c0a795b866c4859"),
)


def fetch_sources(directory: Path) -> None:
    for filename, file_id, digest in SOURCES:
        size = fetch_pinned(directory / filename, file_id=file_id, expected_sha256=digest)
        print(f"{filename} sha256={digest} bytes={size}", flush=True)


@lru_cache(maxsize=None)
def agrees(short, full):
    parts = _norm(short).split()
    if len(parts) < 2 or len(parts[-1]) != 1:
        return False
    surname, initial = parts[:-1], parts[-1]
    words = _norm(full).split()
    n = len(surname)
    return ((words[:n] == surname and any(w.startswith(initial) for w in words[n:]))
            or (words[-n:] == surname and any(w.startswith(initial) for w in words[:-n])))


def valid_stats(row):
    values = {}
    try:
        for side in ("home", "away"):
            for field in ALLOWED_STATS:
                rate = field.endswith("points_won")
                value = float(row[side + "_" + field + ("_perc" if rate else "")])
                if rate and not 0 <= value <= 100:
                    return None
                if not rate and not (value >= 0 and value.is_integer()):
                    return None
                values[side, field] = value / 100 if rate else int(value)
    except (ValueError, TypeError):
        return None
    for side, other in (("home", "away"), ("away", "home")):
        if abs(values[side, "service_points_won"] + values[other, "return_points_won"] - 1) > .0110000001:
            return None
    return values


def run(directory, snapshot):
    import pandas as pd

    by_day = defaultdict(list)
    columns = ["match_id", "scheduled_at", "tour", "player1_id", "player2_id",
               "player1_name", "player2_name", "winner_id", "stats_json"]
    for path in sorted(snapshot.glob("history-*.parquet")):
        frame = pd.read_parquet(path, columns=columns)
        for match in frame.itertuples(index=False):
            day = pd.to_datetime(match.scheduled_at, utc=True).date()
            by_day[str(match.tour).lower(), day].append(match)

    rows = []
    for filename, _, _ in SOURCES:
        with (directory / filename).open(encoding="utf-8-sig", newline="") as stream:
            rows.extend((filename, row) for row in csv.DictReader(stream))
    ids = Counter(row["match_id"] for _, row in rows)
    votes = defaultdict(Counter)
    eligible = []
    categories = defaultdict(Counter)
    for filename, row in rows:
        tour = filename.split("-")[1]
        if (not row["match_id"] or ids[row["match_id"]] != 1
                or any(row[k].strip().upper() != "FINISHED" for k in ("status", "status_extra"))
                or row["winner_code"] not in ("1", "2")
                or TOUR_CODE_LABELS.get((row["tour_type"], _norm(row["tour_type_human"]))) != tour
                or not row["home_id"] or not row["away_id"] or row["home_id"] == row["away_id"]
                or valid_stats(row) is None):
            categories[filename]["excluded"] += 1
            continue
        day = datetime.fromtimestamp(int(row["date_timestamp"]), timezone.utc).date()
        if day.year != int(filename[:4]):
            categories[filename]["excluded"] += 1
            continue
        window = [m for delta in range(-3, 4)
                  for m in by_day[tour, day + timedelta(days=delta)]]
        eligible.append((filename, row, window))
        candidates = []
        for m in window:
            for a, b, x, y in ((m.player1_name, m.player2_name, m.player1_id, m.player2_id),
                               (m.player2_name, m.player1_name, m.player2_id, m.player1_id)):
                if agrees(row["home_name"], a) and agrees(row["away_name"], b):
                    candidates.append((x, y))
        if len(candidates) == 1:
            for side, player in zip(("home", "away"), candidates[0]):
                if pd.notna(player):
                    votes[row[side + "_id"]][str(player)] += 1
    mapping = {}
    for vendor, counts in votes.items():
        player, count = counts.most_common(1)[0]
        if count >= 2 and count >= .95 * counts.total():
            mapping[vendor] = player
    collisions = Counter(mapping.values())
    mapping = {k: v for k, v in mapping.items() if collisions[v] == 1}
    linked = defaultdict(list)
    for filename, row, window in eligible:
        a, b = (mapping.get(row[k]) for k in ("home_id", "away_id"))
        if a is None or b is None:
            categories[filename]["unknown_player"] += 1
            continue
        matches = [m for m in window if {str(m.player1_id), str(m.player2_id)} == {a, b}]
        if len(matches) == 1:
            linked[matches[0].match_id].append((filename, row, matches[0], a, b))
        else:
            categories[filename]["ambiguous" if matches else "not_in_cdb"] += 1
    null_matches = 0
    for group in linked.values():
        for filename, row, match, home, away in group:
            if len(group) > 1:
                categories[filename]["ambiguous"] += 1
            elif str(match.winner_id) != (home if row["winner_code"] == "1" else away):
                categories[filename]["matched_score_conflict"] += 1
            else:
                categories[filename]["matched"] += 1
                stats = json.loads(match.stats_json) if pd.notna(match.stats_json) else {}
                if any((stats or {}).get(side + "_" + field) is None
                       for side in ("p1", "p2") for field in ALLOWED_STATS):
                    null_matches += 1
    missing = sum(c["not_in_cdb"] for c in categories.values())
    print(json.dumps(dict(categories), sort_keys=True))
    print(f"null_matches={null_matches} not_in_cdb={missing}")
    if abs(null_matches - 1141) > 11.41 or abs(missing - 7371) > 73.71:
        raise SystemExit("Dry-run reference tolerance exceeded")
