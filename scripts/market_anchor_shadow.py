"""Read-only shadow evaluation: champion probability vs de-margined market (#2024).

Reads the private prediction ledger (release ``tbt-predictions-v1``), verifies
it against the bundle manifest (fail closed), and emits aggregates only: no
player names, no event identifiers, no row-level odds. Nothing is written
anywhere except ``--out``; no model, KPI or publication logic is changed.
"""
import argparse
from collections import defaultdict
from datetime import date, datetime, timezone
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
            pm, pk, odds = (_prob(pub.get("model_probability")),
                            _prob(pub.get("fair_implied_probability")), pub.get("odds"))
            if pm is None or pk is None or type(odds) not in (int, float) or not odds > 1:
                counts["missing_probability_or_odds"] += 1
                continue
            counts["eligible"] += 1
            rows.append({"day": d.toordinal(), "t": str(pub.get("issued_at") or day),
                         "section": pub["section"], "comp": competition_key(rec.get("competition")),
                         "pm": pm, "pk": pk, "odds": float(odds), "y": 1 if res["correct"] else 0})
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


def holdout(rows):
    cut = int(len(rows) * HOLDOUT_TRAIN_FRACTION)
    train, test = rows[:cut], rows[cut:]
    if not train or not test:
        return {"train_n": len(train), "test_n": len(test), "fitted_w_model": None}
    w = fit_weight(train)
    return {"train_n": len(train), "test_n": len(test), "fitted_w_model": w,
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
           "roi_day_bootstrap_95": day_bootstrap(rows, seed),
           "sufficient_sample": len(rows) >= MIN_REPORTABLE_N}
    out["brier_model"] = scores(rows, 1.0)["brier"]
    out["brier_market"] = scores(rows, 0.0)["brier"]
    return out


def top_what_if(rows, w):
    """Within each day's *published* TOP rows only: which rank-1 choice would hit."""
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


def report(rows, counts, seed):
    w_fit = holdout(rows)
    w = w_fit["fitted_w_model"] if w_fit["fitted_w_model"] is not None else 0.0
    return {"schema": 1, "admission": counts, "overall": blends(rows), "holdout": w_fit,
            "sections": {s: group([r for r in rows if r["section"] == s], seed) for s in SECTIONS},
            "competitions": {c: group([r for r in rows if r["comp"] == c], seed)
                             for c in sorted({r["comp"] for r in rows})},
            "top_what_if": top_what_if(rows, w), "bootstrap_seed": seed}


REPORT_FIELDS = {
    "schema", "admission", "overall", "holdout", "sections", "competitions", "top_what_if",
    "bootstrap_seed", "considered", "pending", "void", "eligible", "missing_probability_or_odds",
    "missing_betting_day", "duplicate_or_unkeyed", "n", "brier", "log_loss", "accuracy",
    *(f"w_{w:.1f}" for w in WEIGHTS), "train_n", "test_n", "fitted_w_model", "model", "market",
    "fitted_blend", "blend", *SECTIONS, *COMPETITIONS, "other", "unknown", "wins", "losses", "days",
    "hit_rate", "mean_model_p", "mean_market_p", "flat_roi", "roi_day_bootstrap_95", "lower", "upper",
    "sufficient_sample", "brier_model", "brier_market", "blend_w_model",
    "actual_hit_rate_all_published", "rank1_hit_rate", "limitation_published_rows_only",
}


def markdown(rep, model_version, since, until, sha_prefix):
    f = lambda v: "–" if v is None else (f"{v:.4f}" if isinstance(v, float) else str(v))
    lines = [f"## Market-anchor shadow (read-only)",
             f"Model `{model_version}` · {since}–{until} · ledger sha256 `{sha_prefix}…` (manifest-verified)",
             f"Admission: {json.dumps(rep['admission'], sort_keys=True)}", "",
             "| blend (w_model) | n | Brier | log-loss | accuracy |", "|---|---|---|---|---|"]
    for k, s in rep["overall"].items():
        lines.append(f"| {k} | {s['n']} | {f(s['brier'])} | {f(s['log_loss'])} | {f(s['accuracy'])} |")
    h = rep["holdout"]
    lines += ["", f"**Holdout** (fit first 60 %, test last 40 %): train {h['train_n']}, test {h['test_n']}, "
              f"fitted w_model={f(h['fitted_w_model'])}"]
    for k in ("model", "market", "fitted_blend"):
        if k in h:
            lines.append(f"- {k}: Brier {f(h[k]['brier'])}, log-loss {f(h[k]['log_loss'])}")
    lines += ["", "| group | n | W-L | hit | model p | market p | ROI 1u | 95 % day-CI |",
              "|---|---|---|---|---|---|---|---|"]
    for title in ("sections", "competitions"):
        for k, g in rep[title].items():
            ci = g["roi_day_bootstrap_95"]
            ci = f"{ci['lower']:+.3f}…{ci['upper']:+.3f}" if ci else "–"
            flag = "" if g["sufficient_sample"] else " (n<50)"
            lines.append(f"| {title[:4]}:{k}{flag} | {g['n']} | {g['wins']}-{g['losses']} | {f(g['hit_rate'])} | "
                         f"{f(g['mean_model_p'])} | {f(g['mean_market_p'])} | {f(g['flat_roi'])} | {ci} |")
    t = rep["top_what_if"]
    lines += ["", f"**TOP what-if** ({t['days']} days, published TOP rows only — the unpublished candidate "
              f"universe is not in the ledger): all published hit {f(t['actual_hit_rate_all_published'])}; "
              f"rank-1 hit model {f(t['rank1_hit_rate']['model'])}, market {f(t['rank1_hit_rate']['market'])}, "
              f"blend(w={f(t['blend_w_model'])}) {f(t['rank1_hit_rate']['blend'])}."]
    return "\n".join(lines)


def build(ledger, model_version, since, until, seed):
    rows, counts = settled_rows(ledger, model_version, since, until)
    rep = report(rows, counts, seed)
    aggregate_schema(rep, REPORT_FIELDS)
    return rep


def cli(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-version", required=True)
    p.add_argument("--since", type=date.fromisoformat, required=True)
    p.add_argument("--until", type=date.fromisoformat, required=True)
    p.add_argument("--out", type=Path, required=True)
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
    output = json.dumps(rep, ensure_ascii=True, sort_keys=True, allow_nan=False)
    args.out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    args.out.write_text(output + "\n", encoding="utf-8")
    print(markdown(rep, args.model_version, args.since, args.until, sha[:12]))


if __name__ == "__main__":
    try:
        cli()
    except Exception as exc:
        raise SystemExit(str(exc) if isinstance(exc, AuditUnavailable) else "Market-anchor shadow unavailable") from None
