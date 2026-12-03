"""Read-only shadow evaluation: champion probability vs de-margined market (#2024).

Reads the private prediction ledger (release ``tbt-predictions-v1``), verifies
it against the bundle manifest (fail closed), and emits aggregates only: no
player names, no event identifiers, no row-level odds. No model, KPI or
publication logic is changed.

Privacy contract (Codex review of #2039):
* ``--out`` is the PRIVATE metrics JSON. The workflow persists it only to the
  private repo BackstageTalks/tbt-data and fails closed otherwise; it is never
  uploaded as an artifact of the public repo nor printed to logs.
* ``--public-out`` is the only public output: status, input digest and coarse
  admission counts (eligible / rejected by reason). No metric at all.
* Small cells: any metric group with n < 50 is replaced by "suppressed".
  Sections and competitions are overlapping filters of one population, so a
  segment is reported only if both it AND its complement (eligible rows outside
  it) have n >= 50; otherwise its metrics could be recovered by differencing
  the overall figures against the other segments.
* Holdout: split by whole betting days; the fit sees only results settled
  before the cut and no event shared with the test days; the TOP what-if runs
  on holdout rows only.
* Admission: a row is admitted only with a frozen issuance snapshot of the same
  event holding a complete two-way Match Winner pair from one source, captured
  at or before ``issued_at``, which is before the scheduled start. Fair
  probability and odds are re-derived from that pair, never trusted from the
  flat publication fields.
"""
import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import hashlib
import json
import math
from pathlib import Path
import random
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from issued_replay_aggregate import (  # noqa: E402  (shared private-read helpers)
    PREFIX, TAG, MANIFEST, AuditUnavailable, aggregate_schema, command, digest, get)

LEDGER = "ledger.json"
LIMITS = {MANIFEST: 100_000, LEDGER: 512 * 1024 * 1024}
SECTIONS = ("top_daily", "value", "prime")
WEIGHTS = (0.0, 0.1, 0.2, 0.3, 0.5, 1.0)
FIT_GRID = tuple(i / 20 for i in range(21))
HOLDOUT_TRAIN_FRACTION = 0.6
MIN_REPORTABLE_N = 50
EPS = 1e-6
COMPETITIONS = {"atp", "wta", "challenger", "wta_125", "itf_men", "itf_women",
                "utr_men", "utr_women"}


# ---------------------------------------------------------------- private input

def pinned_assets():
    release = get(f"{PREFIX}/releases/tags/{TAG}")
    entries = release.get("assets") if isinstance(release, dict) else None
    if not isinstance(entries, list) or release.get("tag_name") != TAG:
        raise AuditUnavailable("Unexpected prediction release")
    if any(str(x.get("name") or "").startswith(("blinq-candidate-", "blinq-rollback-", "blinq-txn-"))
           for x in entries if isinstance(x, dict)):
        raise AuditUnavailable("Prediction release has unresolved transaction state")
    pinned = {}
    for entry in entries:
        name = entry.get("name") if isinstance(entry, dict) else None
        if name not in LIMITS:
            continue
        if name in pinned:
            raise AuditUnavailable("Multiple assets match requested filename")
        size, dig = entry.get("size"), entry.get("digest")
        if (type(size) is not int or not 1 <= size <= LIMITS[name]
                or not isinstance(dig, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", dig)
                or type(entry.get("id")) is not int or entry.get("state") != "uploaded"):
            raise AuditUnavailable("Prediction asset metadata could not be verified")
        pinned[name] = (entry["id"], size, dig[7:])
    if set(pinned) != set(LIMITS):
        raise AuditUnavailable("Prediction release input missing")
    return pinned


def verify_bundle(directory, pinned):
    """Fail closed unless both files match release digests and the manifest."""
    for name, (_, size, sha) in pinned.items():
        path = Path(directory) / name
        if not path.is_file() or path.stat().st_size != size or digest(path) != sha:
            raise AuditUnavailable("Release asset changed or checksum mismatch")
    try:
        manifest = json.loads((Path(directory) / MANIFEST).read_text(encoding="utf-8"))
    except ValueError:
        raise AuditUnavailable("Manifest unreadable") from None
    meta = manifest.get("files", {}).get(LEDGER) if isinstance(manifest, dict) else None
    _, size, sha = pinned[LEDGER]
    if not isinstance(meta, dict) or meta.get("sha256") != sha or meta.get("bytes") != size:
        raise AuditUnavailable("Ledger is not in the committed bundle manifest")
    return sha


def download(directory):
    before = pinned_assets()
    for name, (asset_id, _, _) in before.items():
        data = command(["api", "--hostname", "github.com", "--method", "GET",
                        "-H", "Accept: application/octet-stream",
                        f"{PREFIX}/releases/assets/{asset_id}"])
        (Path(directory) / name).write_bytes(data)
        del data
    if pinned_assets() != before:
        raise AuditUnavailable("Prediction generation moved during readback")
    verify_bundle(directory, before)
    with (Path(directory) / LEDGER).open(encoding="utf-8") as stream:
        return json.load(stream), before[LEDGER][2]


# ---------------------------------------------------------------- normalisation

def competition_key(value):
    slug = re.sub(r"[^a-z0-9]+", "_", str(value or "").lower()).strip("_")
    return slug if slug in COMPETITIONS else ("unknown" if not slug else "other")


def _utc(value):
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t.astimezone(timezone.utc) if t.tzinfo is not None else None


def _odds(x):
    return float(x) if type(x) in (int, float) and math.isfinite(x) and x > 1 else None


FAIR_TOLERANCE = 0.005
REJECTIONS = ("no_issuance_snapshot", "event_mismatch", "incomplete_pair", "source_mismatch",
              "capture_mismatch", "timing_invalid", "selection_not_in_pair", "fair_mismatch",
              "missing_model_probability")


def market_evidence(rec, pub):
    """(fair_probability, odds) re-derived from proven pre-start pair evidence, or a reason."""
    # Only the immutable issuance snapshot is accepted. ``prepared_snapshot`` has no
    # proven binding to the confirmed issued record (Codex re-review of #2040), so a
    # publication carrying only that is rejected rather than trusted.
    snap = pub.get("issued_snapshot")
    if not isinstance(snap, dict):
        return "no_issuance_snapshot"
    event = str(rec.get("event_id") or "").strip()
    if not event or str(snap.get("event_id") or "").strip() != event:
        return "event_mismatch"
    pair = snap.get("two_way_match_winner")
    if not isinstance(pair, dict):
        return "incomplete_pair"
    o1, o2 = _odds(pair.get("player1_odds")), _odds(pair.get("player2_odds"))
    if o1 is None or o2 is None:
        return "incomplete_pair"
    source = pair.get("provider_id")
    if (type(source) is not int or snap.get("provider_id") != source
            or pub.get("provider_id", source) != source):
        return "source_mismatch"
    capture = _utc(pair.get("captured_at"))
    if capture is None or _utc(snap.get("market_captured_at")) != capture:
        return "capture_mismatch"
    issued, start = _utc(pub.get("issued_at")), _utc(snap.get("scheduled_at"))
    record_start = _utc(rec.get("scheduled_at"))
    if (issued is None or start is None or (record_start is not None and record_start != start)
            or not capture <= issued < start):
        return "timing_invalid"
    # Admission is read-only. The ordinary offer day opens at 06:00 local.
    # A declared future offer day alone is insufficient proof of early issuance.
    local_issue = issued.astimezone(ZoneInfo("Europe/Bratislava"))
    if pub.get("betting_day") != (local_issue - timedelta(hours=6)).date().isoformat():
        return "timing_invalid"
    settled_value = (pub.get("result") or {}).get("settled_at")
    if settled_value is not None:
        settled = _utc(settled_value)
        if settled is None or settled < start:
            return "timing_invalid"
    players = snap.get("players") if isinstance(snap.get("players"), dict) else {}
    ids = [str((players.get(s) or {}).get("id") or "") for s in ("player1", "player2")]
    picked = str(snap.get("selection_id") or "")
    if not picked or not all(ids) or ids[0] == ids[1] or ids.count(picked) != 1:
        return "selection_not_in_pair"
    odds = (o1, o2)[ids.index(picked)]
    if _odds(pub.get("odds")) != odds or _odds(snap.get("odds")) not in (None, odds):
        return "selection_not_in_pair"
    fair = (1 / odds) / (1 / o1 + 1 / o2)
    stated = _prob(pub.get("fair_implied_probability"))
    if stated is None or abs(stated - fair) > FAIR_TOLERANCE:
        return "fair_mismatch"
    return fair, odds


def _prob(x):
    return x if type(x) in (int, float) and math.isfinite(x) and 0 < x < 1 else None


def settled_rows(ledger, model_version, since, until):
    """Published, decided match_winner picks; void/pending/missing are only counted."""
    counts = defaultdict(int)
    seen, rows = set(), []
    if not isinstance(ledger, list):
        raise AuditUnavailable("Unexpected ledger shape")
    for rec in ledger:
        if not isinstance(rec, dict) or rec.get("model_version") != model_version:
            continue
        for pub in rec.get("market_publications") or ():
            if (not isinstance(pub, dict) or pub.get("market") != "match_winner"
                    or pub.get("section") not in SECTIONS
                    or pub.get("publication_status") != "published"):
                continue
            day = pub.get("betting_day")
            try:
                d = date.fromisoformat(day)
            except (TypeError, ValueError):
                counts["missing_betting_day"] += 1
                continue
            if not since <= d <= until:
                continue
            key = pub.get("publication_key")
            if not isinstance(key, str) or key in seen:
                counts["duplicate_or_unkeyed"] += 1
                continue
            seen.add(key)
            counts["considered"] += 1
            res = pub.get("result")
            if not isinstance(res, dict):
                counts["pending"] += 1
                continue
            if type(res.get("correct")) is not bool:
                counts["void"] += 1
                continue
            evidence = market_evidence(rec, pub)
            pm = _prob(pub.get("model_probability"))
            if isinstance(evidence, str) or pm is None:
                reason = evidence if isinstance(evidence, str) else "missing_model_probability"
                counts["rejected_" + reason] += 1
                continue
            pk, odds = evidence
            counts["eligible"] += 1
            rows.append({"day": d.toordinal(), "event": str(rec.get("event_id")).strip(),
                         "settled": _utc(res.get("settled_at")), "t": _utc(pub["issued_at"]).isoformat(),
                         "section": pub["section"], "comp": competition_key(rec.get("competition")),
                         "pm": pm, "pk": pk, "odds": odds, "y": 1 if res["correct"] else 0})
    rows.sort(key=lambda r: (r["t"], r["day"]))
    return rows, dict(counts)


# ---------------------------------------------------------------- statistics

def logit(p):
    p = min(1 - EPS, max(EPS, p))
    return math.log(p / (1 - p))


def blend(pm, pk, w):
    z = w * logit(pm) + (1 - w) * logit(pk)
    return 1 / (1 + math.exp(-z))


def scores(rows, w):
    if not rows:
        return {"n": 0, "brier": None, "log_loss": None, "accuracy": None}
    b = ll = acc = 0.0
    for r in rows:
        p = min(1 - EPS, max(EPS, blend(r["pm"], r["pk"], w)))
        b += (p - r["y"]) ** 2
        ll -= math.log(p if r["y"] else 1 - p)
        acc += (p >= 0.5) == bool(r["y"])
    n = len(rows)
    return {"n": n, "brier": round(b / n, 5), "log_loss": round(ll / n, 5), "accuracy": round(acc / n, 4)}


def blends(rows):
    return {f"w_{w:.1f}": scores(rows, w) for w in WEIGHTS}


def fit_weight(rows):
    return min(FIT_GRID, key=lambda w: (scores(rows, w)["log_loss"] or 0.0, w))


def split(rows):
    """Chronological split by whole betting days and canonical events.

    Train: days before the cut day whose result was provably settled before the
    cut (00:00 UTC of the cut day). Test: days from the cut on, minus any event
    already present in train. Rows without a settlement time never enter the fit.
    """
    days = sorted({r["day"] for r in rows})
    if len(days) < 2:
        return [], [], {"train_days": 0, "test_days": 0, "excluded_unsettled_before_cut": 0,
                        "excluded_event_overlap": 0}
    cut = days[max(1, int(len(days) * HOLDOUT_TRAIN_FRACTION))]
    boundary = datetime.fromordinal(cut).replace(tzinfo=timezone.utc)
    before = [r for r in rows if r["day"] < cut]
    train = [r for r in before if r["settled"] is not None and r["settled"] < boundary]
    seen = {r["event"] for r in train}
    after = [r for r in rows if r["day"] >= cut]
    test = [r for r in after if r["event"] not in seen]
    return train, test, {"train_days": len({r["day"] for r in train}),
                         "test_days": len({r["day"] for r in test}),
                         "excluded_unsettled_before_cut": len(before) - len(train),
                         "excluded_event_overlap": len(after) - len(test)}


def holdout(train, test, info):
    if not train or not test:
        return {"train_n": len(train), "test_n": len(test), "fitted_w_model": None, **info}
    w = fit_weight(train)
    return {"train_n": len(train), "test_n": len(test), "fitted_w_model": w, **info,
            "model": scores(test, 1.0), "market": scores(test, 0.0), "fitted_blend": scores(test, w)}


def roi(rows):
    stake = len(rows)
    return sum((r["odds"] - 1) if r["y"] else -1.0 for r in rows) / stake if stake else None


def day_bootstrap(rows, seed, reps=2000):
    by_day = defaultdict(list)
    for r in rows:
        by_day[r["day"]].append(r)
    days = sorted(by_day)
    if len(days) < 2:
        return None
    rng = random.Random(seed)
    stats = []
    for _ in range(reps):
        sample = [r for _ in days for r in by_day[days[rng.randrange(len(days))]]]
        stats.append(roi(sample))
    stats.sort()
    return {"lower": round(stats[int(0.025 * reps)], 4), "upper": round(stats[int(0.975 * reps) - 1], 4)}


def group(rows, seed):
    wins = sum(r["y"] for r in rows)
    out = {"n": len(rows), "wins": wins, "losses": len(rows) - wins,
           "days": len({r["day"] for r in rows}),
           "hit_rate": round(wins / len(rows), 4) if rows else None,
           "mean_model_p": round(sum(r["pm"] for r in rows) / len(rows), 4) if rows else None,
           "mean_market_p": round(sum(r["pk"] for r in rows) / len(rows), 4) if rows else None,
           "flat_roi": round(roi(rows), 4) if rows else None,
           "roi_day_bootstrap_95": day_bootstrap(rows, seed)}
    out["brier_model"] = scores(rows, 1.0)["brier"]
    out["brier_market"] = scores(rows, 0.0)["brier"]
    return out


def top_what_if(rows, w):
    """Holdout days only, published TOP rows only: which rank-1 choice would hit."""
    by_day = defaultdict(list)
    for r in rows:
        if r["section"] == "top_daily":
            by_day[r["day"]].append(r)
    hits = {"model": 0, "market": 0, "blend": 0}
    for day_rows in by_day.values():
        for name, ww in (("model", 1.0), ("market", 0.0), ("blend", w)):
            best = max(day_rows, key=lambda r: (blend(r["pm"], r["pk"], ww), r["pk"]))
            hits[name] += best["y"]
    days = len(by_day)
    top = [r for rs in by_day.values() for r in rs]
    return {"days": days, "blend_w_model": w,
            "actual_hit_rate_all_published": round(sum(r["y"] for r in top) / len(top), 4) if top else None,
            "rank1_hit_rate": {k: (round(v / days, 4) if days else None) for k, v in hits.items()},
            "limitation_published_rows_only": True}


SUPPRESSED = "suppressed"
PUBLIC_COUNT_FIELDS = ("considered", "pending", "void", "missing_betting_day", "duplicate_or_unkeyed")


def publishable_segment(n, total):
    """A segment and its complement must both reach the threshold (anti-differencing)."""
    return n >= MIN_REPORTABLE_N and total - n >= MIN_REPORTABLE_N


def segment(rows, subset, seed):
    return group(subset, seed) if publishable_segment(len(subset), len(rows)) else SUPPRESSED


def report(rows, counts, seed):
    """Private metrics; every cell below the threshold is the string "suppressed"."""
    base = {"schema": 2, "admission": counts, "bootstrap_seed": seed,
            "min_reportable_n": MIN_REPORTABLE_N}
    if len(rows) < MIN_REPORTABLE_N:
        return {**base, **{k: SUPPRESSED for k in
                           ("overall", "holdout", "sections", "competitions", "top_what_if")}}
    train, test, info = split(rows)
    w_fit = holdout(train, test, info)
    w = w_fit["fitted_w_model"]
    fit_ok = w is not None and min(w_fit["train_n"], w_fit["test_n"]) >= MIN_REPORTABLE_N
    if not fit_ok:
        w_fit = SUPPRESSED
    top = sum(r["section"] == "top_daily" for r in test)
    return {**base, "overall": blends(rows), "holdout": w_fit,
            "sections": {s: segment(rows, [r for r in rows if r["section"] == s], seed)
                         for s in SECTIONS},
            "competitions": {c: segment(rows, [r for r in rows if r["comp"] == c], seed)
                             for c in sorted({r["comp"] for r in rows})},
            # Uses the train-fitted weight on holdout rows only (no in-sample what-if).
            "top_what_if": (top_what_if(test, w) if fit_ok and publishable_segment(top, len(test))
                            else SUPPRESSED)}


def public_summary(counts, sha_prefix):
    """The only public payload: status, digest, coarse admission counts. No metric."""
    return {"status": "computed_private_only", "ledger_sha256_prefix": sha_prefix,
            "eligible": counts.get("eligible", 0),
            "rejected_by_reason": {r: counts.get("rejected_" + r, 0) for r in REJECTIONS},
            "not_admitted": {k: counts.get(k, 0) for k in PUBLIC_COUNT_FIELDS}}


def public_markdown(pub, model_version, since, until):
    lines = ["## Market-anchor shadow (read-only)",
             f"Model `{model_version}` · {since}–{until} · ledger sha256 "
             f"`{pub['ledger_sha256_prefix']}…` (manifest-verified)",
             f"Status: `{pub['status']}` — metrics go only to the private data repo; "
             "none are published here.",
             f"Eligible rows: {pub['eligible']}", "", "| admission | count |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in pub["not_admitted"].items()]
    lines += [f"| rejected: {k} | {v} |" for k, v in pub["rejected_by_reason"].items()]
    return "\n".join(lines)


REPORT_FIELDS = {
    "schema", "admission", "overall", "holdout", "sections", "competitions", "top_what_if",
    "bootstrap_seed", "min_reportable_n", "considered", "pending", "void", "eligible",
    *(f"rejected_{r}" for r in REJECTIONS),
    "missing_betting_day", "duplicate_or_unkeyed", "n", "brier", "log_loss", "accuracy",
    *(f"w_{w:.1f}" for w in WEIGHTS), "train_n", "test_n", "fitted_w_model",
    "train_days", "test_days", "excluded_unsettled_before_cut", "excluded_event_overlap", "model", "market",
    "fitted_blend", "blend", *SECTIONS, *COMPETITIONS, "other", "unknown", "wins", "losses", "days",
    "hit_rate", "mean_model_p", "mean_market_p", "flat_roi", "roi_day_bootstrap_95", "lower", "upper",
    "brier_model", "brier_market", "blend_w_model",
    "actual_hit_rate_all_published", "rank1_hit_rate", "limitation_published_rows_only",
}


def build(ledger, model_version, since, until, seed):
    rows, counts = settled_rows(ledger, model_version, since, until)
    rep = report(rows, counts, seed)
    aggregate_schema(_unsuppress(rep), REPORT_FIELDS)
    return rep


def _unsuppress(value):
    """aggregate_schema rejects strings; only the exact suppression marker is allowed."""
    if isinstance(value, str) and value == SUPPRESSED:
        return None
    if isinstance(value, dict):
        return {k: _unsuppress(v) for k, v in value.items()}
    return value


def cli(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-version", required=True)
    p.add_argument("--since", type=date.fromisoformat, required=True)
    p.add_argument("--until", type=date.fromisoformat, required=True)
    p.add_argument("--out", type=Path, required=True, help="PRIVATE metrics JSON; never publish")
    p.add_argument("--public-out", type=Path, required=True,
                   help="public markdown: status, input digest, admission counts only")
    p.add_argument("--seed", type=int, default=2024)
    p.add_argument("--ledger-dir", type=Path, help="pre-downloaded ledger+manifest (still verified)")
    args = p.parse_args(argv)
    if args.since > args.until or args.until > datetime.now(timezone.utc).date():
        raise AuditUnavailable("Date bounds invalid")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", args.model_version):
        raise AuditUnavailable("Model version invalid")
    if args.ledger_dir:
        pinned = pinned_assets()
        verify_bundle(args.ledger_dir, pinned)
        with (args.ledger_dir / LEDGER).open(encoding="utf-8") as s:
            ledger, sha = json.load(s), pinned[LEDGER][2]
    else:
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(prefix="market-anchor-") as work:
            ledger, sha = download(work)
    rep = build(ledger, args.model_version, args.since, args.until, args.seed)
    del ledger
    private = {**rep, "model_version": args.model_version, "since": args.since.isoformat(),
               "until": args.until.isoformat(), "ledger_sha256": sha}
    output = json.dumps(private, ensure_ascii=True, sort_keys=True, allow_nan=False)
    for path in (args.out, args.public_out):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    args.out.write_text(output + "\n", encoding="utf-8")
    args.public_out.write_text(public_markdown(public_summary(rep["admission"], sha[:12]),
                                               args.model_version, args.since, args.until) + "\n",
                               encoding="utf-8")
    # Deliberately nothing on stdout: public-repo logs carry no metric.


if __name__ == "__main__":
    try:
        cli()
    except Exception as exc:
        raise SystemExit(str(exc) if isinstance(exc, AuditUnavailable) else "Market-anchor shadow unavailable") from None
