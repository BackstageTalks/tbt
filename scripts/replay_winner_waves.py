"""Private, read-only replay on frozen morning observations, never ledger prices.

No historical holdout, training data, network clients or persistence. Only
aggregate metrics leave this process. This retrospective is not a blind test.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
import gzip
import json
import math
from pathlib import Path
from statistics import median

import numpy as np

from replay_selection_reliability import LOCAL, dt, load_snapshots, sha
from tbt.services.market_selection import _belongs_to_public_offer_day
from tbt.services.match_winner_quote import aware_time
from tbt.services.winner_wave import choose, identity, model_for, number, observed_pair, start_time, two_wave
from winner_price_waves import context, event_id, pulse_pairs

SINCE, UNTIL = "2026-10-16", "2026-12-27"
SEED, REPLICATES, MIN_GROUP = 20261228, 10000, 50
SLOTS = ("player1", "player2")


@dataclass
class Morning:
    key: str
    observed: datetime
    rows: list
    # Intraday candidate files supply clocks only. Their prices and predictions
    # are never substituted for morning observations.
    refresh: list
    pages: list


def inputs(root):
    paths = [root / f"selection_candidates_2026-{m}.json.gz" for m in (10, 11, 12)]
    ledger = root / "ledger.json"
    manifest = json.loads((root / "_tbt_bundle_manifest.json").read_text("utf8"))["files"]
    for path in [*paths, ledger]:
        if sha(path) != manifest[path.name]["sha256"]:
            raise ValueError(f"unverified private input: {path.name}")
    return paths, ledger


def pages(pages_dir, provenance):
    """Use first private commit time as a conservative availability bound."""
    if not provenance.is_file():
        raise ValueError("a local observation manifest is required")
    result = []
    for name, metadata in json.loads(provenance.read_text("utf8")).items():
        if Path(name).name != name or not name.endswith("-pulse-sk.json.gz"):
            raise ValueError("invalid page name")
        path = pages_dir / name
        if sha(path) != metadata["sha256"]:
            raise ValueError("page digest mismatch")
        with gzip.open(path, "rt", encoding="utf-8") as file:
            page = json.load(file)
        collected, available = dt(page["captured_at"]), dt(metadata["completed_at"])
        if collected > available or collected != dt(metadata["captured_at"]):
            raise ValueError("invalid collection clock")
        events = []
        for e in page["sections"].get("vitaz", []):
            active = [p for p in e["prices"] if p[:2] == ["MATCH_RESULT", "FULL_TIME"]]
            if len(active) != 2 or {p[2] for p in active} != {"HOME", "AWAY"}:
                continue
            if (not (updated := aware_time(e.get("updated_at"))) or updated > available
                    or available - updated > timedelta(hours=1)):
                continue
            # Earlier files recorded a scan clock, not the exact page read.
            # Do not place an offer on the board before its file existed.
            events.append({**e, "captured_at": available.isoformat(),
                           "source_updated_at": e.get("updated_at"),
                           "winner": {"0" if p[2] == "HOME" else "1": p[5] for p in active}})
        result.append((available, events))
    return sorted(result, key=lambda x: x[0])


def restore(raw, observed, day, *, legacy=False):
    """Only fields actually frozen at prediction time. No future rank or league substitution."""
    if (not event_id(raw) or not raw.get("model_version") or not _belongs_to_public_offer_day(raw, day)
            or not (start := start_time(raw)) or start <= observed
            or not (created := aware_time(raw.get("created_at"))) or created > observed):
        return None
    model, supplied = model_for(raw), number(raw.get("raw_model_probability"))
    if (model is None or supplied is None or abs(model - supplied) > .005
            or any(number((raw.get(k) or {}).get("probability")) is None for k in SLOTS)
            or abs(sum(float(raw[k]["probability"]) for k in SLOTS) - 1) > .005):
        return None
    samples = raw.get("samples") or {}
    row = {**raw, "confidence": model, "quality": {
        side: {"matches": samples.get(f"{side}_matches"),
               "surface_matches": samples.get(f"{side}_surface_matches")} for side in SLOTS}}
    b, m = raw.get("betting") or {}, raw.get("two_way_market") or {}
    if b and m and b.get("betting_day") == day and str(b.get("selection_id")) == str(raw["winner_id"]):
        row["match_winner_market"] = dict(m)
        row["betting"] = {**b, "market": "match_winner", "model_probability": model,
                          "blinq_probability": raw.get("blinq_probability")}
        # Sensitivity only. Pre-change PropLine normalized one book per market
        # but the snapshots omitted the name. Never use this for ticket joins.
        if (legacy and day <= "2026-11-29" and b.get("provider_id") == 2
                and not b.get("odds_price_basis") and not b.get("odds_bookmaker")):
            row["betting"]["odds_bookmaker"] = "legacy_unidentified"
    else:
        row.pop("betting", None)
    return row


def mornings(paths, pulse, *, legacy=False):
    by_day = defaultdict(list)
    for s in load_snapshots(paths):
        stamp = dt(s["generated_at"])
        local = stamp.astimezone(LOCAL)
        day = local.date().isoformat()
        if SINCE <= day <= UNTIL and local.hour * 60 + local.minute >= 330:
            by_day[day].append((stamp, s))
    result = []
    for day, snapshots in sorted(by_day.items()):
        observed, s = snapshots[0]
        if observed.astimezone(LOCAL).hour >= 12:
            continue
        duplicates = Counter(event_id(row) for row in s["rows"])
        rows = [r for raw in s["rows"] if duplicates[event_id(raw)] == 1
                and (r := restore(raw, observed, day, legacy=legacy)) is not None]
        refresh = [t for t, _ in snapshots if t > observed]
        usable = [(t, events) for t, events in pulse if t >= observed - timedelta(hours=8)
                  and t.astimezone(LOCAL).date().isoformat() <= day]
        result.append(Morning(day, observed, rows, refresh, usable))
    return result


def outcomes(path):
    """Only status, start, event and both player identities enter this index."""
    by_event = {}
    for item in json.loads(path.read_text("utf8")):
        event = event_id(item)
        if not event:
            continue
        result = item.get("result") or {}
        winner = str(result.get("winner_id") or "")
        pair = frozenset(identity(item))
        start = aware_time(result.get("scheduled_at") or item.get("scheduled_at"))
        if (event in by_event or len(pair) != 2 or not start or item.get("settlement_quarantine")
                or item.get("excluded_reason")):
            by_event[event] = None
        elif result.get("status") == "void":
            by_event[event] = (pair, start, "void")
        elif winner in pair and type(result.get("correct")) is bool:
            by_event[event] = (pair, start, winner)
        else:
            by_event[event] = None
    return by_event


def grade(observed, row, issued):
    final = observed.get(event_id(row))
    if not final:
        return None
    players, start, winner = final
    if (players != frozenset(identity(row)) or start <= issued
            or abs(start - start_time(row)) > timedelta(hours=24)):
        return None
    return "void" if winner == "void" else int(winner == str(row["winner_id"]))


def page_groups(day):
    """One local board per refresh, no future pages or rolling historical shopping."""
    result = {}
    for stamp in [day.observed, *day.refresh]:
        eligible = [(t, events) for t, events in day.pages if timedelta(0) <= stamp-t <= timedelta(hours=8)]
        if eligible:
            captured, events = eligible[-1]
            if captured not in result:
                result[captured] = (stamp, pulse_pairs(events, day.rows, stamp))
    return list(result.values())


def predictions(days):
    prepared = []
    for day in days:
        groups = page_groups(day)
        for row in day.rows:
            args = context(row, day.observed)
            first = choose([observed_pair(row)], **args)
            # A first (already attached) Pulse price counts as wave one.
            first_view = two_wave(model_for(row), first, **args)
            initial = first_view if first_view["wave"] else None
            late = []
            for stamp, links in groups:
                if stamp <= day.observed:
                    continue
                params = context(row, stamp)
                p = choose(links.get(event_id(row), ()), **params)
                if p is None:
                    continue
                v = two_wave(model_for(row), first, p, issued_at=day.observed, **params)
                if v and v["wave"] == 2:
                    late.append((stamp, v))
            updated, late_view = late[-1] if late else (None, None)
            prepared.append((day, row, initial, updated, late_view))
    return prepared


def losses(p, y):
    p = max(1e-12, min(1 - 1e-12, p))
    return (-math.log(p if y else 1 - p), (p - y)**2, int((p >= .5) == bool(y)))


def interval(daily, n_items=REPLICATES):
    """Paired bootstrap of day clusters. The same draw indexes both arms."""
    if len(daily) < 2:
        return None
    values = np.asarray(list(daily.values()), dtype=float)
    sampled = np.random.default_rng(SEED).integers(0, len(values), size=(n_items, len(values)))
    sums = values[sampled].sum(axis=1)
    valid = (sums[:, 1] > 0) & (sums[:, 3] > 0)
    if not valid.any():
        return None
    sums = sums[valid]
    delta = sums[:, 0] / sums[:, 1] - sums[:, 2] / sums[:, 3]
    return np.quantile(delta, [.025, .975]).tolist()


def paired(samples):
    if not samples:
        return {"settled": 0, "days": 0}
    labels = list(samples[0][2])
    report = {"settled": len(samples), "days": len(set(s[0] for s in samples)),
              "fixed_side_hit_rate": sum(y for _, y, _ in samples) / len(samples),
              "scores": {}, "differences": {}}
    grouped = {label: defaultdict(lambda: np.zeros(3)) for label in labels}
    for label in labels:
        bands = defaultdict(list)
        for day, outcome, values in samples:
            p = values[label]
            grouped[label][day] += losses(p, outcome)
            bands[5*int(p*20)].append((p, outcome))
        metrics = sum(grouped[label].values()) / len(samples)
        report["scores"][label] = {
            **dict(zip(("log_loss", "brier", "accuracy"), metrics.tolist())),
            "calibration": {f"{k:02d}-{k+5:02d}": {"n": len(v), "predicted": float(np.mean([p for p,_ in v])),
                                                           "actual": float(np.mean([y for _,y in v]))}
                            for k, v in sorted(bands.items())}}
    counts = Counter(day for day, _, _ in samples)
    for a, b in (("wave1", "model"), ("wave1", "market"), ("wave2", "wave1"),
                 ("wave2", "market"), ("wave2", "model")):
        if a not in labels or b not in labels:
            continue
        diff = {}
        for i, label in enumerate(("log_loss", "brier", "accuracy")):
            daily = {day: (grouped[a][day][i], n, grouped[b][day][i], n) for day, n in counts.items()}
            diff[label] = {"change": report["scores"][a][label] - report["scores"][b][label],
                           "ci95": interval(daily)}
        report["differences"][a + "_minus_" + b] = diff
    return report


def summary(prepared, observed):
    matched, refined, added = [], [], []
    initial_ages, pulse_ages = [], []
    coverage = Counter()
    for day, row, first, updated, second in prepared:
        coverage["rows"] += 1
        model = model_for(row)
        y = grade(observed, row, day.observed)
        if first:
            coverage["first"] += 1
            coverage["first_" + first["source"]] += 1
            initial_ages.append((day.observed - dt(first["captured_at"])).total_seconds()/60)
            values = dict(model=model, market=first["market_probability"], wave1=first["probability"])
            if y in (0, 1):
                matched.append((day.key, y, values))
        elif row.get("priced"):
            coverage["unverified_or_stale"] += 1
        else:
            coverage["without_price"] += 1
        if second:
            pulse_ages.append((updated - dt(second["captured_at"])).total_seconds()/60)
            y = grade(observed, row, updated)
            if first:
                coverage["refined"] += 1
                if y in (0, 1):
                    refined.append((day.key, y, {**values, "wave2": second["probability"]}))
            elif not row.get("priced"):
                coverage["added"] += 1
                if y in (0, 1):
                    added.append((day.key, y, dict(model=model, market=second["market_probability"],
                                                   wave2=second["probability"])))
            else:
                coverage["pulse_after_unverified"] += 1
    pulse = paired(refined)
    ci = pulse.get("differences", {}).get("wave2_minus_wave1", {}).get("log_loss", {}).get("ci95")
    passed = len(refined) >= MIN_GROUP and ci and ci[1] < 0 and (
        pulse["differences"]["wave2_minus_wave1"]["log_loss"]["change"] < 0)
    return {"coverage": dict(coverage),
            "fractions": {k: coverage[k]/len(prepared) if prepared else None for k in ("first", "added", "refined")},
            "median_age_minutes": {"first": median(initial_ages) if initial_ages else None,
                                   "pulse": median(pulse_ages) if pulse_ages else None},
            "first": paired(matched), "refinement_matched": pulse, "pulse_only_addition": paired(added),
            "pulse_status": "PASS" if passed else "NOT_PROVEN"}


def parse():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("predictions", "pages", "provenance"):
        parser.add_argument("--"+key, type=Path, required=True)
    return parser.parse_args()


def main():
    args = parse()
    paths, ledger = inputs(args.predictions)
    pulse = pages(args.pages, args.provenance)
    report = {"period": [SINCE, UNTIL], "replicates": REPLICATES, "seed": SEED, "minimum_pairs": MIN_GROUP}
    for sensitivity in (False, True):
        days = mornings(paths, pulse, legacy=sensitivity)
        prepared = predictions(days)
        if not sensitivity:
            observed = outcomes(ledger)
        key = "including_unidentified_legacy_book_diagnostic" if sensitivity else "verified"
        report[key] = {"morning_days": len(days), "days_with_refresh": sum(bool(d.refresh) for d in days),
                       "all": summary(prepared, observed),
                       "v7.2.3": summary([x for x in prepared if x[1]["model_version"].startswith("v7.2.3")], observed)}
    print(json.dumps(report, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
