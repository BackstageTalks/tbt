"""Reduce existing private model evidence to one read-only operator digest.

No provider, training, scheduler, state writer or promotion integration. The
caller must independently verify provenance of the three source reports.
The output is intentionally not a promotion authorization or a new experiment.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import re
from pathlib import Path

TT_CHAMPION = "p72-m50-o150-v3-restored"
TT_SHADOW = "p60-m50-o150-v5-shadow"


def _count(x):
    if type(x) is not int or not 0 <= x <= 5_000_000:
        raise ValueError("invalid count")
    return x


def _metric(x, high=1.0):
    if type(x) not in (int, float) or not math.isfinite(x) or not 0 <= x <= high:
        raise ValueError("invalid metric")
    return float(x)


def _version(x):
    if not isinstance(x, str) or not re.fullmatch(r"[A-Za-z0-9_.:+-]{1,120}", x):
        raise ValueError("invalid version")
    return x


def _fresh(stamp, now, seconds):
    try:
        t = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        return t.tzinfo is not None and -60 <= (now - t).total_seconds() <= seconds
    except (ValueError, TypeError, AttributeError):
        return False


def _empty(sport, reason="missing_evidence"):
    return dict(sport=sport, decision="KEEP", reason=reason, champion=None,
                candidate=None, metrics=None, review_required=False)


def tennis(report, now):
    """Already normalized private model-calibration status (not raw shadow)."""
    if not isinstance(report, dict):
        return _empty("TEN")
    if report.get("schema") != 1 or report.get("source") != "private_github_releases_and_readiness_audit":
        return _empty("TEN", "unrecognized_evidence")
    if (report.get("stale") is not False or report.get("health_warnings") != []
            or not all(_fresh(report.get(k), now, 8 * 3600) for k in
                       ("updated_at", "source_generated_at", "shadow_generated_at"))):
        return _empty("TEN", "stale_or_unhealthy_evidence")
    champion = _version(report.get("production_version"))
    out = dict(_empty("TEN", "no_current_candidate"), champion=champion)
    if report.get("shadow_pair_state") != "current" or report.get("candidate_active") is not True:
        return out
    challenger = _version(report.get("candidate_version"))
    if challenger == champion:
        raise ValueError("same version")
    s = report["shadow"]
    n, days = _count(s["settled"]), _count(s["settled_utc_days"])
    minimum, min_days = _count(s["minimum_for_review"]), _count(s["minimum_days_for_review"])
    if minimum < 1 or min_days < 1 or n > _count(s["captured"]) or days > n:
        raise ValueError("invalid cohort")
    metrics = {side: {key: _metric(s[side][key], 100 if key == "log_loss" else 1)
                      for key in ("accuracy", "log_loss", "brier_score", "ece_10")}
               for side in ("production", "candidate")} if n else None
    out.update(candidate=challenger, metrics=metrics, settled=n, minimum=minimum,
               settled_days=days, minimum_days=min_days, comparison="paired_forward")
    if not n or n < minimum or days < min_days:
        out["reason"] = "awaiting_existing_sample"
    elif s.get("gate", {}).get("ready_for_promotion_review") is True:
        # It's only an existing gate for *review*. Rollback and exact owner
        # approval are separate requirements; never generate a deploy command.
        out.update(decision="REVIEW", reason="existing_gate_ready", review_required=True)
    else:
        out["reason"] = "existing_gate_not_met"
    return out


def table_tennis(report, observed_at, now):
    """Current TTBT2 private rule-score.json; cohorts are NOT paired."""
    if not isinstance(report, dict):
        return _empty("TT")
    if not _fresh(observed_at, now, 24 * 3600):
        return _empty("TT", "stale_or_unverified_report_time")
    rules = report.get("rules")
    if not isinstance(rules, dict) or not all(k in rules for k in (TT_CHAMPION, TT_SHADOW)):
        return _empty("TT", "current_rule_pair_missing")
    minimum = _count(report["review_after"])
    if minimum < 1:
        raise ValueError("invalid review minimum")
    metrics = {}
    for side, name in (("production", TT_CHAMPION), ("candidate", TT_SHADOW)):
        row = rules[name]
        n, wins = _count(row["n"]), _count(row["wins"])
        if wins > n:
            raise ValueError("wins exceed settled")
        metrics[side] = {"settled": n, "wins": wins, "accuracy": wins/n if n else None,
                         "pending": _count(row["pending"])}
    # Existing V5 shadow code currently uses 60%, V3 uses 72%. Separate
    # selection cohorts cannot prove paired model quality, at any sample size.
    return dict(_empty("TT", "different_rules_unpaired"), champion=TT_CHAMPION,
                candidate=TT_SHADOW, metrics=metrics, minimum=minimum,
                comparison="separate_selection_cohorts", thresholds={"production": .72, "candidate": .60})


def handball(report, observed_at, now):
    """Existing hbt.py evaluate baseline output, never current model proof."""
    if not isinstance(report, dict):
        return _empty("HB")
    if not _fresh(observed_at, now, 7 * 24 * 3600):
        return _empty("HB", "stale_or_unverified_report_time")
    if report.get("offline_only") is not True or report.get("published") is not False:
        return _empty("HB", "unrecognized_evidence")
    n = _count(report["eligible_matches"])
    d = _count(report["test_draws"])
    if d > n:
        raise ValueError("invalid draws")
    metric = {"evaluated_version": _version(report["model_version"]), "sample": n,
              "accuracy": _metric(report["accuracy_1x2"]) if n else None,
              "log_loss": _metric(report["log_loss_1x2"], 100) if n else None,
              "brier_score": _metric(report["brier_1x2"], 2) if n else None,
              "goals_mae": _metric(report["goals_mae"], 200) if n else None}
    # Offline baseline is not proof of serving version, paired candidate or readiness.
    return dict(_empty("HB", "offline_baseline_only"), metrics={"offline_baseline": metric},
                comparison="offline_baseline_only")


def build(ten=None, tt=None, hb=None, *, tt_observed_at=None, hb_observed_at=None, now=None):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("UTC-aware current time required")
    results = []
    for sport, fn, args in (("TEN", tennis, (ten, now)),
                            ("TT", table_tennis, (tt, tt_observed_at, now)),
                            ("HB", handball, (hb, hb_observed_at, now))):
        try:
            results.append(fn(*args))
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            results.append(_empty(sport, "invalid_evidence"))
    return {"schema": 1, "as_of": now.astimezone(timezone.utc).isoformat(),
            "promotion_authorized": False, "sports": results}



REASONS = {
    "missing_evidence": "chýba overené meranie",
    "unrecognized_evidence": "neznámy formát merania",
    "stale_or_unhealthy_evidence": "neaktuálne alebo neúplné meranie",
    "stale_or_unverified_report_time": "neoverený čas merania",
    "no_current_candidate": "bez aktívneho porovnateľného kandidáta",
    "awaiting_existing_sample": "čaká na existujúcu vzorku",
    "existing_gate_ready": "existujúca brána splnená; preveriť presný switch a rollback",
    "existing_gate_not_met": "existujúca brána nesplnená",
    "current_rule_pair_missing": "chýba aktuálna dvojica pravidiel",
    "different_rules_unpaired": "odlišné výbery (72 % vs. 60 %); neporovnateľné",
    "offline_baseline_only": "len historický offline test, nie overený živý model",
    "invalid_evidence": "neplatné meranie",
}


def render_text(report):
    """One line per sport, intended for the existing private weekly summary."""
    def pct(v):
        return "—" if v is None else f"{100*v:.1f} %"
    lines = ["BlinQ | stav modelov"]
    for r in report["sports"]:
        label = "NA KONTROLU" if r["decision"] == "REVIEW" else "PONECHAŤ"
        details = ""
        m = r.get("metrics")
        if m and "production" in m and "candidate" in m:
            a, b = m["production"], m["candidate"]
            if r["sport"] == "TEN":
                details = f" | {r['settled']}/{r['minimum']} párov; {pct(a['accuracy'])} → {pct(b['accuracy'])}; log loss {a['log_loss']:.3f} → {b['log_loss']:.3f}"
            else:
                details = f" | samostatne V3 {a['wins']}/{a['settled']}, V5 {b['wins']}/{b['settled']}"
        elif r["reason"] == "offline_baseline_only":
            a = m["offline_baseline"]
            details = f" | offline {pct(a['accuracy'])}, n={a['sample']}"
        lines.append(f"{r['sport']}: {label} | {REASONS[r['reason']]}{details}")
    return "\n".join(lines)

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for sport in ("ten", "tt", "hb"):
        p.add_argument(f"--{sport}", type=Path, help="existing verified private JSON")
    p.add_argument("--tt-observed-at", help="verified producer UTC timestamp; not file mtime")
    p.add_argument("--hb-observed-at", help="verified producer UTC timestamp; not file mtime")
    p.add_argument("--format", choices=("text", "json"), default="text")
    args = p.parse_args(argv)
    def read(path):
        if path is None:
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError):
            return {"invalid": True}
    report = build(read(args.ten), read(args.tt), read(args.hb),
                   tt_observed_at=args.tt_observed_at, hb_observed_at=args.hb_observed_at)
    print(render_text(report) if args.format == "text" else json.dumps(report, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
