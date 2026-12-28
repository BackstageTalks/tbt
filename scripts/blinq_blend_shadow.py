#!/usr/bin/env python3
"""Offline, private-only fixed-coefficient issued Match Winner shadow report.

No network, no model fitting, no publication/KPI writes. Supply a local ledger
and its manifest; the manifest binds local bytes but does not establish remote
freshness. Frozen scheduled start is explicitly distinguished from actual start.
"""
import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re

CONFIG = Path(__file__).with_name("blend_shadow_config.json")
MIN_GROUP = 50
SECTIONS = {"top_daily", "value", "prime"}
UTC = timezone.utc


def obj(x):
    return x if isinstance(x, dict) else {}


def stamp(x):
    try:
        d = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
        return d.astimezone(UTC) if d.tzinfo is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def day(x):
    try:
        return date.fromisoformat(x)
    except (TypeError, ValueError):
        return None


def num(x):
    try:
        return float(x) if type(x) in (float, int) and math.isfinite(x) else None
    except OverflowError:
        return None


def prob(x):
    v = num(x)
    return v if v is not None and 0 < v < 1 else None


def price(x):
    v = num(x)
    return v if v is not None and 1 < v <= 100 else None


def ident(x):
    return str(x).strip() if type(x) in (str, int) else ""


def match_ident(rec):
    """Canonical match ID. The production ledger stores it as ``id``."""
    return ident(rec.get("match_id")) or ident(rec.get("id"))


def unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def invalid_constant(_):
    raise ValueError("Non-finite JSON constant")


def read(path):
    raw = Path(path).read_bytes()
    return json.loads(raw, object_pairs_hook=unique_object, parse_constant=invalid_constant), hashlib.sha256(raw).hexdigest(), len(raw)


def checked_ledger(path, manifest_path):
    ledger, digest, size = read(path)
    manifest, manifest_digest, _ = read(manifest_path)
    entry = obj(obj(obj(manifest).get("files")).get("ledger.json"))
    if entry.get("sha256") != digest or entry.get("bytes") != size:
        raise ValueError("Ledger manifest mismatch")
    if not isinstance(ledger, list) or any(not isinstance(r, dict) for r in ledger):
        raise ValueError("Invalid ledger shape")
    return ledger, {"ledger_sha256": digest, "manifest_sha256": manifest_digest}


def validate_config(c):
    if not isinstance(c, dict):
        raise ValueError("Invalid configuration")
    w = obj(c.get("coefficients"))
    p = obj(c.get("provenance"))
    ds = obj(p.get("dataset"))
    train, first, last = day(p.get("train_through")), day(ds.get("first_day")), day(ds.get("last_day"))
    if (c.get("schema") != 1 or not ident(c.get("version"))
            or set(w) != {"model", "market", "intercept"}
            or any(num(v) is None or abs(v) > 20 for v in w.values())
            or not (num(c.get("logit_epsilon")) is not None and 0 < c["logit_epsilon"] < .01)
            or not all((day(p.get("date")), train, first, last))
            or not first <= train <= last or not ident(p.get("method"))
            or not ident(p.get("issue_comment"))
            or not re.fullmatch(r"[a-f0-9]{64}", str(ds.get("ledger_sha256") or ""))):
        raise ValueError("Invalid fixed-coefficient provenance")
    return c


def blend(pm, market, config):
    eps = config["logit_epsilon"]
    def logit(p):
        p = min(1 - eps, max(eps, p))
        return math.log(p / (1 - p))
    w = config["coefficients"]
    z = w["model"] * logit(pm) + w["market"] * logit(market) + w["intercept"]
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1 + ez)


def actual_start(rec, status_snapshot, as_of):
    """Optional exact provider match-status evidence; never infer actual kickoff."""
    if not status_snapshot:
        return None, False
    if status_snapshot.get("schema") != 1:
        return None, False
    updated = stamp(status_snapshot.get("updated_at"))
    s = obj(obj(status_snapshot.get("statuses")).get(ident(rec.get("event_id"))))
    if not s:
        return None, False
    if s.get("actual_started_at") is None:
        return None, False
    p = {ident(obj(rec.get(k)).get("id")) for k in ("player1", "player2")}
    q = {ident(s.get("provider_home_id")), ident(s.get("provider_away_id"))}
    checked, start = stamp(s.get("checked_at")), stamp(s.get("actual_started_at"))
    if (len(p) != 2 or "" in p or p != q or not all((updated, checked, start))
            or not start <= checked <= updated <= as_of):
        return None, True
    return start, False


def evidence(rec, pub, status_snapshot, as_of):
    snap = obj(pub.get("issued_snapshot"))
    event = ident(rec.get("event_id"))
    selection = ident(pub.get("selection_id"))
    issued, scheduled = stamp(pub.get("issued_at")), stamp(snap.get("scheduled_at"))
    if (snap.get("schema") != 2 or snap.get("source") != "pre_deploy_feed_confirmed"
            or not issued or stamp(snap.get("confirmed_at")) != issued):
        return None, "unconfirmed_snapshot"
    if (not event or not selection or ident(snap.get("event_id")) != event
            or ident(snap.get("selection_id")) != selection
            or snap.get("section") != pub.get("section")
            or snap.get("market") != "match_winner"):
        return None, "identity_mismatch"
    pair = obj(snap.get("two_way_match_winner"))
    left, right = price(pair.get("player1_odds")), price(pair.get("player2_odds"))
    if left is None or right is None:
        return None, "missing_market"
    provider = pair.get("provider_id")
    if type(provider) is not int or provider <= 0 or provider != snap.get("provider_id") or provider != pub.get("provider_id", provider):
        return None, "source_mismatch"
    cap = stamp(pair.get("captured_at"))
    # A moved match keeps its first announced time in original_scheduled_at.
    # The tip must precede both the first and the current start.
    current = stamp(rec.get("scheduled_at"))
    original = stamp(rec["original_scheduled_at"]) if rec.get("original_scheduled_at") else current
    if (not cap or cap != stamp(snap.get("market_captured_at")) or not scheduled
            or not current or not original or scheduled not in (current, original)
            or not cap <= issued < min(scheduled, current, original) or issued > as_of):
        return None, "timing_invalid"
    actual, conflict = actual_start(rec, status_snapshot, as_of)
    if conflict or (actual is not None and issued >= actual):
        return None, "actual_start_invalid"
    players = obj(snap.get("players"))
    ids = [ident(obj(players.get(k)).get("id")) for k in ("player1", "player2")]
    rec_ids = [ident(obj(rec.get(k)).get("id")) for k in ("player1", "player2")]
    if "" in ids or len(set(ids)) != 2 or ids != rec_ids or selection not in ids:
        return None, "player_mismatch"
    selected = (left, right)[ids.index(selection)]
    if price(pub.get("odds")) != selected or price(snap.get("odds")) != selected:
        return None, "price_mismatch"
    pm = prob(pub.get("model_probability"))
    if pm is None or prob(snap.get("model_probability")) != pm:
        return None, "model_probability_mismatch"
    market = (1 / selected) / (1 / left + 1 / right)
    stated = prob(pub.get("fair_implied_probability"))
    if stated is None or abs(stated - market) > .005:
        return None, "fair_mismatch"
    version = ident(snap.get("model_version"))
    if not version or (ident(rec.get("model_version")) and ident(rec.get("model_version")) != version):
        return None, "model_version_mismatch"
    return {"pm": pm, "market": market, "issued": issued,
            "scheduled": scheduled, "actual": actual, "model_version": version,
            "pair": (left, right), "selected_index": ids.index(selection)}, None


def tour(rec):
    comp = re.sub(r"[^a-z0-9]+", "_", str(rec.get("competition") or "").lower()).strip("_")
    mapping = {"atp": "ATP", "wta": "WTA", "challenger": "Challenger",
               "wta_125": "WTA125", "itf_men": "ITF-M", "itf_women": "ITF-W"}
    return mapping.get(comp, "OTHER_OR_UNKNOWN")


def outcome(pub, proof, as_of):
    res = obj(pub.get("result"))
    if not res:
        return None, "pending"
    if res.get("status") == "void":
        return None, "void"
    correct = res.get("correct")
    if type(correct) is not bool:
        return None, "ungraded"
    if (res.get("status") not in (None, "hit", "miss")
            or res.get("status") == "hit" and not correct
            or res.get("status") == "miss" and correct):
        return None, "result_conflict"
    settled = stamp(res.get("settled_at"))
    start = proof["actual"] or proof["scheduled"]
    if not settled or not start <= settled <= as_of:
        return None, "settlement_time_unverified"
    return int(correct), "decided"


def collect(ledger, config, since, until, as_of, status_snapshot=None, *, settlement_since=None):
    counts, records, seen, key_owners = Counter(), [], {}, defaultdict(set)
    for rec in ledger:
        pubs = rec.get("market_publications") or []
        if not isinstance(pubs, list):
            counts["malformed_publications"] += 1
            continue
        for pub in pubs:
            if not isinstance(pub, dict):
                counts["malformed_publication"] += 1
                continue
            if (pub.get("publication_status") != "published" or pub.get("market") != "match_winner"
                    or pub.get("section") not in SECTIONS):
                continue
            d = day(pub.get("betting_day"))
            if d is None:
                counts["missing_betting_day"] += 1
                continue
            if since <= d <= until:
                counts["considered"] += 1
            event, selection, key = ident(rec.get("event_id")), ident(pub.get("selection_id")), pub.get("publication_key")
            match = match_ident(rec)
            # Daily cluster bootstrap requires both real match and event identity.
            # Never substitute a missing match ID with the event ID, or group
            # unidentified matches into a fabricated common cluster.
            if settlement_since is not None and (not match or not event):
                if since <= d <= until:
                    counts["missing_match_or_event_id"] += 1
                continue
            if not event or not selection or not isinstance(key, str) or not key.strip():
                if since <= d <= until:
                    counts["missing_identity"] += 1
                continue
            issued = stamp(pub.get("issued_at"))
            if issued is not None and issued > as_of:
                if since <= d <= until:
                    counts["future_issuance"] += 1
                continue
            canonical = match_ident(rec) or event
            identity = (canonical, selection)
            key_owners[key].add(identity)
            seen.setdefault(identity, []).append((rec, pub, d))
    # Exactly one earliest publication per match/selection across sections and days.
    # Do not silently substitute a later, more convenient quote when earliest fails.
    for candidates in seen.values():
        in_window = sum(since <= d <= until for _, _, d in candidates)
        if not in_window:
            continue
        if any(stamp(p.get("issued_at")) is None for _, p, _ in candidates):
            counts["unverifiable_earliest"] += in_window
            continue
        if any(len(key_owners[p["publication_key"]]) != 1 for _, p, _ in candidates):
            counts["conflicting_publication_key"] += in_window
            continue
        candidates.sort(key=lambda t: (stamp(t[1]["issued_at"]), t[1]["publication_key"]))
        rec, pub, d = candidates[0]
        tied = [t for t in candidates if stamp(t[1]["issued_at"]) == stamp(pub["issued_at"])]
        if any(t != candidates[0] for t in tied):
            counts["ambiguous_earliest"] += in_window
            continue
        if not since <= d <= until:
            counts["earlier_outside_window"] += in_window
            continue
        counts["duplicate_or_later"] += in_window - 1
        proof, reason = evidence(rec, pub, status_snapshot, as_of)
        if proof is None:
            counts["rejected_" + reason] += 1
            continue
        y, status = outcome(pub, proof, as_of)
        counts["admitted"] += 1
        counts["outcome_" + status] += 1
        if settlement_since is not None:
            settled = stamp(obj(pub.get("result")).get("settled_at"))
            if y is None or settled is None or not settlement_since <= settled <= as_of:
                counts["outside_decided_settlement_window"] += 1
                continue
        records.append({"day": d.isoformat(), "tour": tour(rec),
                        "model_version": proof["model_version"],
                        "timing_basis": "actual_start_verified" if proof["actual"] else "frozen_scheduled_start_only",
                        "champion": proof["pm"], "market": proof["market"],
                        "blend": blend(proof["pm"], proof["market"], config), "y": y,
                        "key": hashlib.sha256(pub["publication_key"].encode()).hexdigest()})
        if settlement_since is not None:
            # Internal only: cluster two selections of the same match together
            # during the paired bootstrap. Never exported by the daily report.
            records[-1]["match_cluster"] = match_ident(rec)
            # Internal only: verified original two-way pair (with margin) for
            # the market-favourite table. Never exported individually.
            records[-1]["original_pair"] = proof["pair"]
            records[-1]["selected_index"] = proof["selected_index"]
    return sorted(records, key=lambda x: (x["day"], x["key"])), dict(sorted(counts.items()))


def metrics(rows, config):
    decided = [r for r in rows if r["y"] is not None]
    n = len(decided)
    result = {"admitted": len(rows), "decided": n, "pending_or_unverified": len(rows) - n}
    if n < MIN_GROUP:
        return {**result, "status": "INSUFFICIENT_SAMPLE", "minimum": MIN_GROUP}
    result["status"] = "MEASURED"
    eps = config["logit_epsilon"]
    for field in ("champion", "market", "blend"):
        pairs = [(r[field], r["y"]) for r in decided]
        buckets = defaultdict(list)
        for p, y in pairs:
            buckets[min(9, int(p * 10))].append((p, y))
        bins = []
        ece = 0.
        for b, vals in sorted(buckets.items()):
            mp = math.fsum(p for p, _ in vals) / len(vals)
            hit = math.fsum(y for _, y in vals) / len(vals)
            ece += len(vals) / n * abs(mp - hit)
            bins.append({"bin": b, "n": len(vals), "mean_probability": mp, "hit_rate": hit})
        result[field] = {
            "brier": math.fsum((p - y) ** 2 for p, y in pairs) / n,
            "log_loss": -math.fsum(y * math.log(max(eps, min(1 - eps, p)))
                                  + (1 - y) * math.log(max(eps, min(1 - eps, 1 - p))) for p, y in pairs) / n,
            "mean_probability": math.fsum(p for p, _ in pairs) / n,
            "hit_rate": math.fsum(y for _, y in pairs) / n,
            "ece_10_equal_width": ece, "calibration_bins": bins,
        }
    return result


def report(ledger, config, since, until, as_of, sources, status_snapshot=None):
    validate_config(config)
    if as_of.tzinfo is None or since > until or until > as_of.date() + timedelta(days=1):
        raise ValueError("Invalid report cutoff")
    rows, counts = collect(ledger, config, since, until, as_of, status_snapshot)
    # A retrospective score is not a new independent test. Even the original
    # holdout is already known when these coefficients are adopted.
    last = config["provenance"]["dataset"]["last_day"]
    adoption = config["provenance"]["date"]
    cohorts = {"retrospective_not_new_validation": [r for r in rows if r["day"] <= last],
               "post_research_before_or_on_adoption": [r for r in rows if last < r["day"] <= adoption],
               "after_adoption_day": [r for r in rows if r["day"] > adoption]}
    summaries = {}
    for label, cohort in cohorts.items():
        by_tour = {t: metrics([r for r in cohort if r["tour"] == t], config)
                   for t in sorted({r["tour"] for r in cohort})}
        by_timing = {t: metrics([r for r in cohort if r["timing_basis"] == t], config)
                     for t in sorted({r["timing_basis"] for r in cohort})}
        summaries[label] = {"overall": metrics(cohort, config), "by_tour": by_tour,
                            "by_timing_basis": by_timing}
    return {"schema": 1, "private": True, "purpose": "shadow_only_no_promotion",
            "as_of": as_of.astimezone(UTC).isoformat(), "since": since.isoformat(), "until": until.isoformat(),
            "sources": sources, "configuration": config, "counts": counts, "cohorts": summaries,
            "notes": ["Scheduled-only admission does not prove actual kickoff.",
                      "No market evidence means no blend; no imputation.",
                      "Post-research observations through the adoption date remain retrospective; later dates are a prospective cohort only after independent time-valid readback.",
                      "No coefficient fitting or production ranking/selection changes."],
            # Private only, pseudonymous publication hash (not anonymous).
            "observations": rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--starts", type=Path)
    parser.add_argument("--since", type=date.fromisoformat, required=True)
    parser.add_argument("--until", type=date.fromisoformat, required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--out", type=Path, required=True, help="New PRIVATE local file, not a public artifact")
    args = parser.parse_args(argv)
    try:
        as_of = stamp(args.as_of)
        if as_of is None:
            raise ValueError("Timestamp required")
        ledger, sources = checked_ledger(args.ledger, args.manifest)
        config, sources["config_sha256"], _ = read(args.config)
        starts = None
        if args.starts:
            starts, sources["starts_sha256"], _ = read(args.starts)
            if not isinstance(starts, dict) or starts.get("schema") != 1:
                raise ValueError("Invalid optional status snapshot")
        data = report(ledger, config, args.since, args.until, as_of, sources, starts)
        # Exclusive private output only; no individual or aggregate stdout.
        fd = os.open(args.out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, sort_keys=True, indent=2, allow_nan=False)
            f.write("\n")
        return 0
    except (OSError, ValueError, TypeError, OverflowError, KeyError):
        parser.exit(2, "Private blend shadow unavailable: invalid or incomplete inputs/output\n")


if __name__ == "__main__":
    raise SystemExit(main())
