"""Second duplicate rule: the same match stored under two player-ID namespaces.

The first rule in ``cdb_dedupe_hist_js`` needs identical player IDs, so it cannot
see a legacy row whose player has a ``hist-js`` ID and the native row of the same
match. Here a legacy row is a duplicate only when ALL of these agree with exactly
one native row of the same UTC year, and that native row with exactly one legacy row:
tour, both full names, winner, games won by each player, the score of every set, round, tournament place and dates of one edition.
Anything ambiguous stays. ``player_links`` keeps the proven legacy -> native IDs,
because the removed row is their only proof. Pure planning: nothing is written here.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

import pandas as pd

from tbt.data.player_identity import normalize_player_name

POLICY = "hist_js_score_proven_duplicate_removal_v1"
EXTRA_COLS = ["tour", "player1_name", "player2_name", "round_name", "tournament", "tournament_level"]
EVENT_MATCHES = 3  # matches that must link the same two tournament IDs
EDITION_DAYS = 14  # a longer span of one ID means several editions
ROUND_DAYS = 3
PAIR_MAX_HOURS = 48  # no week-shifted match may prove an edition
MAX_DAYS = 14
# One week apart, the same pair can meet again in the same town at the next event.
WEEK_DAYS = 6
TWO_WEEK_LEVELS = {"grand slam", "masters 1000"}
GENERIC = set("""open masters itf atp wta men women singles main qualifying qual round final challenger
    international championships tour cup club great britain the""".split())
MAIN = {"round of 128": "r128", "round of 64": "r64", "round of 32": "r32", "round of 16": "r16",
        "quarterfinals": "qf", "quarterfinal": "qf", "semifinals": "sf", "semifinal": "sf", "final": "f"}


def round_key(value):
    """Comparable round, or None when unknown. 'q?' and 'qf?' are numberless qualifying."""
    text = re.sub(r"\s+", " ", str(value or "").strip().lower())
    if re.fullmatch(r"r(128|64|32|16)|qf|sf|f|q[1-4]", text):
        return text
    if text in MAIN:
        return MAIN[text]
    if match := re.fullmatch(r"qualification round ([1-4])", text):
        return "q" + match.group(1)
    if text == "qualification final":
        return "q-final"
    return "q-any" if text in {"qualification", "qualifications"} else None


def rounds_agree(legacy, native):
    if not legacy or not native:
        return False
    if native == "q-any":
        return bool(re.fullmatch(r"q[1-4]", legacy))
    if native == "q-final":
        return legacy in {"q2", "q3", "q4"}
    return legacy == native


def event_agrees(old, new):
    """The same event: a shared place name and dates of one edition."""
    # "Antalya, Turkey": the country after the comma proves nothing.
    names = [normalize_player_name(str(row.tournament or "").split(",")[0]) for row in (old, new)]
    places = [{w for w in name.split() if len(w) > 2 and w.isalpha() and w not in GENERIC} for name in names]
    if not places[0] & places[1] and not all(name.startswith("us open") for name in names):
        return False
    gap = abs(pd.Timestamp(old.scheduled_at) - pd.Timestamp(new.scheduled_at))
    long_event = str(old.tournament_level or "").strip().lower() in TWO_WEEK_LEVELS
    return long_event or gap <= pd.Timedelta(days=WEEK_DAYS)


def edition_differs(old, new):
    """Different prize levels (M15, M25) or numbers (Antalya 1, Antalya 2) name different events.

    A number that only one name carries leaves the edition open, so it counts as a difference. A missing prize
    level does not: one source writes "M15 Antalya", the other "Antalya, Singles Main, M-ITF".
    """
    names = [str(row.tournament or "") for row in (old, new)]
    levels = [set(re.findall(r"\b[MW](\d{2,3})\b", name, re.I)) for name in names]
    # Behind the comma stand draws and dates as well, so only a named edition counts there.
    numbers = [set(re.findall(r"\b\d{1,2}\b", name.split(",")[0]))
               | set(re.findall(r"\bedition\s*(\d{1,2})\b", name, re.I)) for name in names]
    return bool(all(levels) and levels[0] != levels[1] or numbers[0] != numbers[1])


def _name(value):
    parts = normalize_player_name(value).split()
    # An initial is not proof of a person.
    if len(parts) < 2 or min(map(len, (parts[0], parts[-1]))) < 2:
        return ""
    return " ".join(sorted(parts))


def _key(row, stats):
    a, b = _name(row.player1_name), _name(row.player2_name)
    winner = {str(row.player1_id): a, str(row.player2_id): b}.get(str(row.winner_id))
    games = (stats or {}).get("p1_games_won"), (stats or {}).get("p2_games_won")
    if not a or not b or a == b or not winner or None in games or sum(games) < 12:
        return None
    return (str(row.tour).lower(), winner, *sorted(((a, float(games[0])), (b, float(games[1])))))


def set_scores(stats):
    """Stored games of both players set by set, or None without the first two sets.

    Many rows keep only two sets. The third then follows from the total games, which must agree as well.
    """
    sets = {}
    for n in range(1, 6):
        pair = stats.get(f"p1_set{n}_games"), stats.get(f"p2_set{n}_games")
        if None not in pair:
            sets[n] = float(pair[0]), float(pair[1])
        elif pair != (None, None):
            return None
    return sets if {1, 2} <= set(sets) else None


def unproven(old, new, old_stats, new_stats):
    """Why two rows of the same players are not surely one match, or None. The stats list the players alike."""
    if not rounds_agree(round_key(old.round_name), round_key(new.round_name)):
        return "round_unproven"
    if not event_agrees(old, new):
        return "event_unproven"
    if edition_differs(old, new):
        return "edition_differs"
    # Equal totals can hide another meeting of the same two players.
    scores = set_scores(old_stats), set_scores(new_stats)
    if None in scores:
        return "sets_unproven"
    games = [[s.get(f"p{p}_games_won") for p in (1, 2)] for s in (old_stats, new_stats)]
    return "sets_differ" if scores[0] != scores[1] or games[0] != games[1] else None


def witnessed(rows, frame):
    """Pairs whose two tournament IDs are proven to be one edition; every other pair stays.

    Both IDs must cover a single edition in this partition, belong to each other only, and be linked by at least
    three matches. Matches of one round must also be close in time.
    """
    if not rows:
        return [], {}
    def key(tour, value):
        text = "" if value is None or pd.isna(value) else str(value).strip()
        return (str(tour).lower(), text) if text else None
    ids = frame["match_id"].astype(str)
    wanted = {r[k] for r in rows for k in ("remove_id", "keep_id")}
    by_id, first, last = {}, {}, {}
    for mid, tour, event, at, name in zip(ids, frame["tour"], frame["tournament_id"],
                                          pd.to_datetime(frame["scheduled_at"], utc=True), frame["round_name"]):
        if edition := key(tour, event):
            side = mid.startswith("hist-js"), edition
            first[side], last[side] = min(first.get(side, at), at), max(last.get(side, at), at)
        if mid in wanted:
            by_id[mid] = edition, at, round_key(name)
    links, partners = defaultdict(list), defaultdict(set)
    for row in rows:
        old, new = by_id[row["remove_id"]][0], by_id[row["keep_id"]][0]
        if old and new:
            links[old, new].append(row)
            partners[True, old].add(new)
            partners[False, new].add(old)
    good = set()
    for (old, new), group in links.items():
        sides = (True, old), (False, new)
        rounds = defaultdict(list)
        time_ok = True
        for row in group:
            _, old_at, old_round = by_id[row["remove_id"]]
            _, at, name = by_id[row["keep_id"]]
            time_ok &= (not pd.isna(old_at) and not pd.isna(at)
                        and abs(old_at-at) <= pd.Timedelta(hours=PAIR_MAX_HOURS))
            rounds[False, name].append(at)
            rounds[True, old_round].append(old_at)
        if (time_ok and len(group) >= EVENT_MATCHES and all(len(partners[s]) == 1 for s in sides)
                and all(last[s] - first[s] <= pd.Timedelta(days=EDITION_DAYS) for s in sides)
                and all(max(v) - min(v) <= pd.Timedelta(days=ROUND_DAYS) for v in rounds.values())):
            good |= {row["remove_id"] for row in group}
    kept = [r for r in rows if r["remove_id"] in good]
    return kept, {"left_event_unproven": len(rows) - len(kept)} if len(kept) < len(rows) else {}


def plan_year(frame, year, *, skip=(), parse, swap, valid):
    rows, counts, groups = [], Counter(), defaultdict(lambda: ([], []))
    for row in frame.itertuples(index=False):
        mid = str(row.match_id)
        if mid in skip:
            continue
        stats = parse(row.stats_json)
        if (key := _key(row, stats)) is not None:
            groups[key][0 if mid.startswith("hist-js") else 1].append((row, stats))
    for legacy, native in groups.values():
        if not legacy or not native:
            continue
        pairs = [(a, b) for a in legacy for b in native
                 if abs(pd.Timestamp(a[0].scheduled_at) - pd.Timestamp(b[0].scheduled_at)) <= pd.Timedelta(days=MAX_DAYS)]
        left, right = Counter(a[0].match_id for a, _ in pairs), Counter(b[0].match_id for _, b in pairs)
        for (old, old_stats), (new, new_stats) in pairs:
            if left[old.match_id] != 1 or right[new.match_id] != 1:
                counts["score_twin_ambiguous"] += 1
                continue
            same = _name(old.player1_name) == _name(new.player1_name)
            old_stats = old_stats if same else swap(old_stats)
            if reason := unproven(old, new, old_stats, new_stats):
                counts["score_twin_" + reason] += 1
                continue
            # It is the same match, so every value the kept row lacks moves with it.
            missing = {k: v for k, v in sorted(old_stats.items()) if v is not None and new_stats.get(k) is None}
            if not all(map(valid, missing.values())):
                counts["score_twin_unmovable_value"] += 1
                continue
            ids = (new.player1_id, new.player2_id) if same else (new.player2_id, new.player1_id)
            links = [[str(a), str(b)] for a, b in zip((old.player1_id, old.player2_id), ids) if str(a) != str(b)]
            rows.append({"schema": 1, "policy": POLICY, "utc_year": year, "tour": str(old.tour).lower(),
                         "remove_id": str(old.match_id), "keep_id": str(new.match_id), "player_links": links,
                         "stat_additions": {k: float(v) for k, v in missing.items()}})
    return rows, dict(counts)
