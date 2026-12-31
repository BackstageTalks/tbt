"""Read-only, private morning diagnostics. No provider, fitting or selection changes."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
import argparse
import json
import re

import replay_winner_waves as waves
from tbt.services.market_blend import blend, VERSION
from tbt.services.market_selection import _market_card, top_market_side_violation
from tbt.services.top_policy import competition_group

ALLOWED = {"ATP", "WTA", "Challenger", "WTA 125", "BJK Cup", "Davis Cup"}


def provenance(row, at):
    if not row.get("priced"):
        return "absent_unknown_coverage"
    pair = waves.observed_pair(row)
    if pair is None:
        return "unverified_pair"
    if pair.captured > at:
        return "late"
    if not waves.choose([pair], **waves.context(row, at)):
        return "stale_or_invalid"
    return "median" if pair.consensus else "single"


def reason(row, card, live=False):
    if row.get("selected_section") == "top_daily":
        return "filled" if row.get("selection_tier") == "emergency_fill" else "selected"
    if competition_group(row) not in ALLOWED:
        return "competition"
    if not card:
        return "price"
    if card["odds"] < 1.50:
        return "minimum_price"
    if card["probability"] < .60:
        return "model"
    if live and top_market_side_violation(card):
        return "market_veto"
    if row.get("selected_section") == "value":
        return "other_section"
    if row.get("top_rejection_reasons"):
        return "quality"
    return "remaining" if live else "historical_gate_unknown"


def annotate(snapshot):
    """First eligible observation may be a refresh after the early morning job."""
    at = waves.dt(snapshot["generated_at"])
    day = at.astimezone(waves.LOCAL).date().isoformat()
    if not 330 <= at.astimezone(waves.LOCAL).hour * 60 + at.astimezone(waves.LOCAL).minute < 720:
        return
    annotations = []
    for raw in snapshot["rows"]:
        row = waves.restore(raw, at, day)
        if not row:
            annotations.append(None)
            continue
        category = provenance(row, at)
        card = _market_card(row)
        evidence = {"gate": reason(row, card, True), "source": category}
        if (row.get("selected_section") == "prime" and category in {"median", "single"}
                and locks_band((row.get("betting") or {}).get("odds")) == "current"):
            fair = waves.number(row["betting"].get("fair_implied_probability"))
            if fair is not None and 0 < fair < 1:
                evidence.update(version=VERSION, candidate=blend(waves.model_for(row), fair))
        annotations.append(evidence)
    for raw, evidence in zip(snapshot["rows"], annotations):
        if evidence:
            raw["morning_evidence"] = evidence


def score(samples):
    result = waves.paired(samples)
    for label in ("model", "wave1"):
        result["scores"][label]["calibration_bias"] = sum(
            values[label] - y for _, y, values in samples) / len(samples)
    return result


def model_release(value):
    # Only emit a numeric release, never arbitrary snapshot text.
    match = re.fullmatch(r"v?(\d+(?:\.\d+){1,3})(?:-v[0-9]+-[0-9]{8}T[0-9]{6,12}Z)?", str(value))
    return "v" + match[1] if match else "other"


def locks_band(value):
    price = waves.number(value)
    if price is None or not 1 < price < float("inf"):
        return "missing_price"
    if price < 1.20:
        return "below_floor"
    return "current" if price <= 1.49 else "above_ceiling"


def report(snapshots, outcomes, first, last):
    if last < first or (last-first).days > 366:
        raise ValueError("invalid study period")
    chosen = {}
    for snap in sorted(snapshots, key=lambda x: waves.dt(x["generated_at"])):
        at = waves.dt(snap["generated_at"])
        local = at.astimezone(waves.LOCAL)
        if first <= local.date() <= last and 330 <= local.hour*60 + local.minute < 720:
            chosen.setdefault(local.date().isoformat(), (at, snap))
    declared = Counter()
    days = Counter(missing=(last-first).days+1-len(chosen))
    gates, prices, samples = Counter(), defaultdict(Counter), defaultdict(list)
    rejected = defaultdict(Counter)
    for day, (at, snap) in chosen.items():
        rows = snap["rows"]
        ids = Counter(waves.event_id(row) for row in rows)
        restored = picks = eligible = 0
        for raw in rows:
            if ids[waves.event_id(raw)] != 1:
                gates["duplicate"] += 1
                continue
            row = waves.restore(raw, at, day)
            if not row:
                gates["missing_created_at" if not raw.get("created_at") else "unrestorable"] += 1
                continue
            restored += 1
            if row.get("selected_section") == "prime":
                declared["prime"] += 1
                declared["frozen" if (raw.get("morning_evidence") or {}).get("candidate") else "no_candidate"] += 1
            group = competition_group(row)
            eligible += group in ALLOWED
            source = provenance(row, at)
            prices[group][source] += 1
            proof = raw.get("morning_evidence") or {}
            gate = proof.get("gate") or reason(row, _market_card(row))
            gates[gate] += 1
            picks += row.get("selected_section") == "top_daily"
            result = waves.grade(outcomes, row, at)
            rejected[gate][{1: "win", 0: "loss", "void": "void"}.get(result, "unknown")] += 1
            if (row.get("selected_section") != "prime" or result not in (0, 1)
                    or source not in ("median", "single")):
                continue
            band = locks_band(row["betting"].get("odds"))
            declared[f"paired_{band}"] += 1
            if band != "current":
                continue  # all performance and prospective groups use the current card only
            baseline = waves.number(row.get("blinq_probability"))
            fair = waves.number(row["betting"].get("fair_implied_probability"))
            if not (baseline and 0 < baseline < 1 and fair and 0 < fair < 1):
                continue
            candidate = blend(waves.model_for(row), fair)
            if proof and (proof.get("version") != VERSION or proof.get("candidate") != candidate
                          or proof.get("source") != source):
                raise ValueError("frozen candidate mismatch")
            mode = "frozen" if proof else "reconstructed"
            version = model_release(row["model_version"])
            for segment in ("current", group, version, day[:7], source, f"{version}/{group}/{day[:7]}"):
                samples[f"{mode}/{segment}"].append((day, result, {"model": baseline, "wave1": candidate}))
        status = ("empty_input" if not rows else "unrestorable" if not restored else
                  "top" if picks else "no_eligible_competition" if not eligible else "no_selection")
        days[status] += 1
    if sum(gates.values()) != sum(len(s["rows"]) for _,s in chosen.values()):
        raise ValueError("unaccounted candidates")
    return {"days": days, "gates": gates, "outcomes": rejected, "price": prices,
            "coverage": declared, "locks": {k: score(v) for k,v in samples.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("first", type=date.fromisoformat)
    parser.add_argument("last", type=date.fromisoformat)
    args = parser.parse_args()
    files = json.loads((args.root / "_tbt_bundle_manifest.json").read_bytes())["files"]
    ledger = args.root / "ledger.json"
    paths = sorted(args.root.glob("selection_candidates_????-??.json.gz"))
    if not paths or any(waves.sha(p) != files[p.name]["sha256"] for p in [ledger, *paths]):
        raise ValueError("unverified release")
    print(json.dumps(report(waves.load_snapshots(paths), waves.outcomes(ledger), args.first, args.last),
                     allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
