"""Combined TOP/VALUE accuracy on checksum-pinned published match-winner contracts."""
import argparse
from collections import Counter, defaultdict
from datetime import date
import json
import math
from pathlib import Path
from statistics import NormalDist
from tempfile import TemporaryDirectory

from market_anchor_shadow import download, _odds, _utc

SECTIONS = {"top_daily": "TOP", "value": "VALUE"}
BANDS = ("1.40–1.49", "1.50–1.69", "1.70+")


def metrics(rows):
    n = len(rows)
    wins = sum(y for y, _ in rows)
    hit = wins / n if n else None
    hit_ci = None
    if n:
        z = NormalDist().inv_cdf(.975)
        den = 1 + z*z/n
        center = (hit + z*z/(2*n))/den
        half = z*math.sqrt(hit*(1-hit)/n + z*z/(4*n*n))/den
        hit_ci = [max(0., center-half), min(1., center+half)]
    losses = [(p-y)**2 for y, p in rows if p is not None]
    brier = sum(losses)/len(losses) if losses else None
    brier_ci = None
    if losses:
        radius = math.sqrt(math.log(40)/(2*len(losses)))
        brier_ci = [max(0., brier-radius), min(1., brier+radius)]
    return dict(n=n, wins=wins, hit_rate=hit, hit_ci95=hit_ci,
                n_brier=len(losses), brier=brier, brier_ci95=brier_ci)


def report(ledger, digest):
    groups = defaultdict(list)
    status = Counter()
    admitted = Counter()
    seen = {}
    days = []
    for record in ledger:
        for pub in record.get("market_publications") or []:
            section = SECTIONS.get(pub.get("section"))
            if not section or pub.get("market") != "match_winner" or pub.get("publication_status") != "published":
                continue
            if not _utc(pub.get("issued_at")) or not record.get("event_id") or not pub.get("selection_id"):
                status["missing_identity_or_issuance"] += 1
                continue
            day = date.fromisoformat(pub["betting_day"])
            key = (str(record["event_id"]), section, day, str(pub["selection_id"]))
            frozen = pub.get("issued_snapshot") or {}
            for field in ("event_id", "section", "market", "selection_id", "model_probability", "odds"):
                expected = record["event_id"] if field == "event_id" else pub.get(field)
                if frozen.get(field) is not None and str(frozen[field]) != str(expected):
                    raise ValueError("Frozen snapshot and issued publication disagree")
            result = pub.get("result") or {}
            p = pub.get("model_probability")
            if type(p) not in (int, float) or not 0 <= p <= 1:
                p = None
            odds = _odds(pub.get("odds"))
            y = result.get("correct")
            outcome = "void" if result.get("status") == "void" else "graded" if type(y) is bool else "ungraded"
            signature = (p, odds, y, outcome)
            if key in seen:
                if seen[key] != signature:
                    raise ValueError("Conflicting outcomes or evidence for one published pick")
                status["duplicate"] += 1
                continue
            seen[key] = signature
            days.append(day)
            status[f"{section}_{outcome}"] += 1
            cohorts = ["all"]
            if odds is not None and odds >= 1.4:
                cohorts.append(BANDS[0] if odds < 1.5 else BANDS[1] if odds < 1.7 else BANDS[2])
            elif outcome == "graded":
                status["graded_missing_price" if odds is None else "graded_below_1.40"] += 1
            if date(2026, 12, 1) <= day <= date(2026, 12, 7):
                cohorts.append("#1972")
            if section == "TOP" and day == date(2026, 12, 2):
                cohorts.append("#2029")
            for cohort in cohorts:
                admitted[section, cohort, outcome] += 1
                if outcome == "graded":
                    groups[section, cohort].append((int(y), p))
    if not days:
        raise ValueError("No verifiable issued TOP/VALUE records")
    keys = [(s, band) for s in SECTIONS.values() for band in ("all", *BANDS, "#1972")]
    keys.append(("TOP", "#2029"))
    from offer_quality import quality
    return {"offer_quality": quality(ledger), "ledger_sha256": digest, "first_day": min(days).isoformat(), "last_day": max(days).isoformat(),
            "counts": dict(status), "rows": [dict(category=s, cohort=b, void=admitted[s,b,"void"],
                       ungraded=admitted[s,b,"ungraded"], **metrics(groups[s,b])) for s,b in keys]}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        ledger, sha = download(tmp)
    args.out.write_text(json.dumps(report(ledger, sha), allow_nan=False, indent=2), encoding="utf-8")
