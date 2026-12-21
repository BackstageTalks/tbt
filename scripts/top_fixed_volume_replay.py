"""Offline TOP audit and fixed-volume replay. Prints aggregate JSON only."""

import argparse
from collections import defaultdict
from datetime import date
import gzip
import json
import math
from pathlib import Path
import random
import re
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
from tbt.services.market_blend import blend
from tbt.services.top_policy import competition_group, number, timestamp

FIRST, CUT, LAST = "2026-10-10", "2026-11-30", "2026-12-20"
TIERS = {"ATP": 0, "WTA": 0, "Challenger": 1, "WTA 125": 1,
         "BJK Cup": 1, "Davis Cup": 1}


def ids(row):
    return frozenset(str((row.get(side) or {}).get("id") or "")
                     for side in ("player1", "player2"))


def identity(row):
    return str(row.get("event_id") or ""), ids(row)


def earliest_start(row, result):
    return min(filter(None, (timestamp(row.get("scheduled_at")),
                            timestamp(row.get("original_scheduled_at")),
                            timestamp(result.get("scheduled_at")))), default=None)


def bucket(value, bounds, labels):
    if value is None:
        return "missing"
    return next((label for bound, label in zip(bounds, labels) if value < bound), labels[-1])


def market_probability(row):
    fair = number(row.get("fair_implied_probability"))
    return fair if fair is not None and 0 < fair < 1 else None


def segments(row, publication, lead):
    group = competition_group(row)
    if group == "ITF":
        label = " ".join(str(row.get(key) or "") for key in
                         ("competition", "tournament_level", "tournament"))
        grade = re.search(r"\b([MW])[ -]?(15|25|35|50|60|75|80|100)\b", label, re.I)
        group += " " + ("".join(grade.groups()).upper() if grade else "grade unknown")
    model = number(publication.get("model_probability"))
    fair = market_probability(publication)
    return {
        "competition": group,
        "surface": str(row.get("surface") or "missing").strip().lower(),
        "odds": bucket(number(publication.get("odds")), [1.50, 1.60, 1.80],
                       ["<1.50", "[1.50,1.60)", "[1.60,1.80)", "1.80+"]),
        "depth": bucket(number(row.get("data_depth")), [.5, .8, 1],
                        ["<.50", "[.50,.80)", "[.80,1)", "1"]),
        "raw_model_minus_market": bucket(
            round(model - fair, 10) if model is not None and fair is not None else None,
            [0, .05, .10, .20], ["negative", "[0,5)pp", "[5,10)pp", "[10,20)pp", "20pp+"]),
        "prediction_to_start": bucket(lead, [1, 4, 12, 24],
                                      ["<1h", "[1,4)h", "[4,12)h", "[12,24)h", "24h+"]),
    }


def wilson(wins, count):
    if not count:
        return None
    z = 1.959963984540054
    p = wins / count
    center = p + z*z / (2*count)
    margin = z * math.sqrt(p*(1-p)/count + z*z/(4*count*count))
    denominator = 1 + z*z/count
    return [max(0, (center-margin)/denominator), min(1, (center+margin)/denominator)]


def metrics(outcomes):
    settled = [(win, odds) for win, odds in outcomes if win is not None]
    wins = sum(win for win, _ in settled)
    count = len(settled)
    priced = [(win, odds) for win, odds in settled if odds is not None and odds > 1]
    return {"selected": len(outcomes), "settled": count, "wins": wins,
            "losses": count - wins, "accuracy": wins / count if count else None,
            "wilson95": wilson(wins, count), "roi_sample": len(priced),
            "roi": sum(odds*win - 1 for win, odds in priced) / len(priced) if priced else None}


def publication_audit(ledger, through, settle_through, first=FIRST):
    seen = set()
    groups = defaultdict(list)
    for row in ledger:
        for pub in row.get("market_publications") or []:
            day = str(pub.get("betting_day") or "")
            if not first <= day <= through or pub.get("section") != "top_daily":
                continue
            if pub.get("market") != "match_winner" or pub.get("publication_status") != "published":
                continue
            key = pub.get("publication_key")
            if not key or key in seen:
                continue
            seen.add(key)
            result = pub.get("result") or {}
            win = result.get("correct")
            settled = timestamp(result.get("settled_at"))
            if not settled or settled.date().isoformat() > settle_through:
                win = None
            start = earliest_start(row, result)
            created = timestamp(row.get("created_at"))
            lead = (start - created).total_seconds() / 3600 if start and created and created < start else None
            value = (win if isinstance(win, bool) else None, number(pub.get("odds")),
                     market_probability(pub))
            groups["all", "all"].append(value)
            for name, label in segments(row, pub, lead).items():
                groups[name, label].append(value)
    report = defaultdict(dict)
    for (name, label), values in sorted(groups.items()):
        comparable = [(win, fair) for win, _, fair in values if win is not None and fair is not None]
        size = len(comparable)
        observed = sum(win for win, _ in comparable) / size if size else None
        expected = sum(fair for _, fair in comparable) / size if size else None
        report[name][label] = {
            **metrics([(win, odds) for win, odds, _ in values]),
            "market_sample": size, "market_expected": expected,
            "vs_market": observed - expected if size else None,
            "market_subset_wilson95": wilson(sum(win for win, _ in comparable), size),
        }
    return report


def ledger_index(ledger, through):
    winners = defaultdict(set)
    starts = {}
    for row in ledger:
        result = row.get("result") or {}
        key = identity(row)
        start = earliest_start(row, result)
        if start:
            starts[key] = min(start, starts.get(key, start))
        winner = str(result.get("winner_id") or "")
        settled = timestamp(result.get("settled_at"))
        if (key[0] and len(key[1]) == 2 and "" not in key[1] and winner in key[1]
                and isinstance(result.get("correct"), bool) and settled
                and settled.date().isoformat() <= through):
            winners[key].add(winner)
    return winners, starts


def eligible(row, decision, day, starts):
    # Archive reasons attest to the default gates before section assignment.
    # Production switches and full section state cannot be recovered here.
    if row.get("top_rejection_reasons") != [] or row.get("selected_section") in {"value", "prime"}:
        return None
    group = competition_group(row)
    quote = row.get("betting") or {}
    key = identity(row)
    side = str(row.get("winner_id") or "")
    odds = number(quote.get("odds"))
    model = number(row.get("raw_model_probability"))
    fair = market_probability(quote)
    quote_time, created, start = map(timestamp, (quote.get("captured_at"),
                                                 row.get("created_at"), row.get("scheduled_at")))
    if not (group in TIERS and key[0] and len(key[1]) == 2 and "" not in key[1]
            and side in key[1] and side == str(quote.get("selection_id") or "")
            and odds is not None and odds >= 1.50 and model is not None and .5 <= model < 1
            and fair is not None and fair >= .50 and quote.get("betting_day") == day
            and quote_time and created and start and max(quote_time, created) <= decision
            < min(start, starts.get(key, start))):
        return None
    return key, side, odds, TIERS[group], model, fair


def ranking(pick, rule):
    key, _, _, tier, model, fair = pick
    if rule == "baseline":
        return tier, -blend(model, fair), key[0]
    if rule == "market_within_tier":
        return tier, -fair, key[0]
    if rule == "market_across_tiers":
        return -fair, tier, key[0]
    raise ValueError(f"Unknown rule {rule}")


def selections(pool, rule):
    selected = {}
    for pick in sorted(pool, key=lambda pick: ranking(pick, rule)):
        selected.setdefault(pick[0][0], pick)
        if len(selected) == 5:
            break
    return list(selected.values())


def bootstrap(baseline, variant, repetitions=10000):
    """Paired calendar-day resampling, with pooled settled-pick rates."""
    daily = []
    for left, right in zip(baseline, variant, strict=True):
        summaries = [metrics(day) for day in (left, right)]
        daily.append(tuple(s[key] for s in summaries for key in ("wins", "settled")))
    if not daily:
        return None
    rng = random.Random(2505)
    differences = []
    for _ in range(repetitions):
        lw, ln, rw, rn = map(sum, zip(*rng.choices(daily, k=len(daily))))
        if ln and rn:
            differences.append(rw/rn - lw/ln)
    if len(differences) < .95 * repetitions:
        return None
    differences.sort()
    return [differences[math.floor(q * (len(differences)-1))] for q in (.025, .975)]


def replay(snapshots, ledger, first, last, rules):
    zone = ZoneInfo("Europe/Bratislava")
    days = {}
    for snapshot in sorted(snapshots, key=lambda s: timestamp(s["generated_at"])):
        decision = timestamp(snapshot["generated_at"])
        day = decision.astimezone(zone).date().isoformat()
        if first <= day <= last and any("top_rejection_reasons" in row for row in snapshot["rows"]):
            days.setdefault(day, (decision, snapshot["rows"]))

    winners, starts = ledger_index(ledger, "2026-12-21" if first > CUT else CUT)
    outcomes = defaultdict(list)
    changed = defaultdict(int)
    ambiguous_events = 0
    for day, (decision, rows) in sorted(days.items()):
        by_event = defaultdict(set)
        for row in rows:
            pick = eligible(row, decision, day, starts)
            if pick:
                by_event[pick[0][0]].add(pick)
        ambiguous_events += sum(len(picks) > 1 for picks in by_event.values())
        pool = [next(iter(picks)) for picks in by_event.values() if len(picks) == 1]
        reference = {(p[0], p[1]) for p in selections(pool, "baseline")}
        for rule in rules:
            selected = selections(pool, rule)
            assert len(selected) == len(reference)
            changed[rule] += len({(p[0], p[1]) for p in selected} - reference)
            scored = []
            for key, side, odds, *_ in selected:
                result = winners.get(key, set())
                scored.append((side in result if len(result) == 1 else None, odds))
            outcomes[rule].append(scored)

    report = {}
    baseline = metrics([pick for day in outcomes["baseline"] for pick in day])
    for rule in rules:
        daily = outcomes[rule]
        summary = metrics([pick for day in daily for pick in day])
        a, b = summary["accuracy"], baseline["accuracy"]
        counts = [len(day) for day in daily]
        delta = a-b if a is not None and b is not None else None
        ci = bootstrap(outcomes["baseline"], daily) if rule != "baseline" else None
        report[rule] = {
            **summary, "top_per_day": sum(counts)/len(counts) if counts else None,
            "zero_days": counts.count(0), "days_3_to_5": sum(3 <= n <= 5 for n in counts),
            "replaced_picks": changed[rule], "accuracy_delta": delta, "paired_day_ci95": ci,
            "passes": bool(delta is not None and delta >= .02 and ci and ci[0] > 0),
        }
    return {"calendar_days": (date.fromisoformat(last)-date.fromisoformat(first)).days + 1,
            "archived_days": len(days), "ambiguous_event_days": ambiguous_events, "rules": report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("--phase", choices=["design", "holdout"], required=True)
    args = parser.parse_args()
    with (args.data / "ledger.json").open(encoding="utf-8") as file:
        ledger = json.load(file)
    holdout = args.phase == "holdout"
    months = (12,) if holdout else (10, 11)
    snapshots = []
    for month in months:
        with gzip.open(args.data / f"selection_candidates_2026-{month:02}.json.gz", "rt",
                       encoding="utf-8") as file:
            snapshots.extend(json.load(file)["snapshots"])
    rules = ["baseline", "market_within_tier", "market_across_tiers"] if holdout else ["baseline"]
    first, last = ("2026-12-01", LAST) if holdout else (FIRST, CUT)
    settle_through = "2026-12-21" if holdout else CUT
    print(json.dumps({"replay": replay(snapshots, ledger, first, last, rules),
                      "published_top": publication_audit(ledger, last, settle_through),
                      "published_top_period": publication_audit(
                          ledger, last, settle_through, first)}, indent=2))


if __name__ == "__main__":
    main()
