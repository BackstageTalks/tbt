"""Historical statistics cohorts entered only after verified primary collection."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

from _bootstrap import ROOT
from tbt.providers.quota_clock import daytime_history_cutoff, history_window, nightly_history_window
from tbt.services.statistics_gapfill import event_id, missing_fields, retry_due, identity_quarantined
from tbt.tour_scope import match_is_250_plus

SERVE = ("p1_service_points_won", "p2_service_points_won", "p1_return_points_won", "p2_return_points_won")
STATE_BLOB = "admin/hourly-state/statistics-cohorts-v1.json"


def deadline(now, cutoff):
    if now.tzinfo is None or cutoff.tzinfo is None:
        raise ValueError("Timezone-aware clocks required")
    phase = history_window(now)
    if phase == "night":
        expected_stop = nightly_history_window(now)[1]
    elif phase == "day":
        expected_stop = daytime_history_cutoff(now)
    else:
        return None
    # The dispatcher supplies only the already verified phase's deadline;
    # neither a stale earlier phase nor a worker-supplied extension is valid.
    return expected_stop if cutoff == expected_stop and now < expected_stop else None


def family(match):
    raw = match.provider_payload or {}
    tournament = raw.get("tournament") or {}
    category = tournament.get("category") or {} if isinstance(tournament, dict) else {}
    cid = str(raw.get("_tbt_source_category_id") or category.get("id") or "")
    label = (match.tournament_level or "").casefold().replace("-", " ")
    if any(token in label for token in ("itf", "junior", "utr", "doubles", "wheelchair", "exhibition")):
        return ""
    if match.tour == "atp" and cid in ("", "3", "72") and (cid == "72" or "challenger" in label):
        return "challenger"
    if match.tour == "wta" and cid in ("", "6", "871") and (cid == "871" or label == "wta 125"):
        return "wta125"
    if match_is_250_plus(match):
        return match.tour.lower()
    return ""


def keys(match, oldest_primary_year, *, now=None):
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    level = family(match)
    year = match.scheduled_at.astimezone(timezone.utc).year
    if not 2016 <= year <= now.year:
        return
    missing_serve = any((match.stats or {}).get(k) is None for k in SERVE)
    if level in ("atp", "wta", "challenger", "wta125") and missing_serve:
        yield f"serve:{level}:{year}"
    if level in ("atp", "wta", "challenger", "wta125"):
        # Primary statistics do not target BP. Its lookback must not exclude
        # newer BP gaps (or allow pre-2016 BP spending). Challenger/WTA 125
        # hold the largest verified BP gap (2026 audit: 74 %/85 % missing);
        # they enter as ordinary pilots and cool down on low yield.
        if missing_fields(match, break_points_focus=True):
            yield f"bp:{level}:{year}"


def headroom(report, remaining):
    header = report.get("provider_remaining")
    if header is None:
        return remaining
    reserve = max(500,int(os.getenv("BLINQ_PROVIDER_REQUEST_RESERVE","500")))
    return min(remaining,max(0,int(header)-reserve))


def allowance(download, proof, evidence, limit, run_id):
    paid = download["requests_including_retries"]
    fields = evidence["paid_new_statistic_values"]
    if (not 1 <= limit <= 5000 or not 0 <= paid <= limit or evidence["run_id"] != run_id
            or evidence["status"] not in ("VERIFIED_CDB_GAIN","VERIFIED_NO_GAIN")
            or proof["status"] not in ("VERIFIED","VERIFIED_NO_NEW_FIELDS")
            or paid != evidence["requests_including_retries"]
            or not 0 <= fields <= proof["persisted_new_statistic_values"]
            or evidence["persisted_new_statistic_values"] != proof["persisted_new_statistic_values"]):
        raise ValueError("Invalid primary readback")
    if download.get("budget_stopped") or download["statistics_adaptive_priority"].get("priority_remaining",0):
        return 0
    empty = download["statistics_adaptive_priority"]["remaining_rows"] == 0
    return headroom(download,limit-paid) if empty or (paid and fields < paid) else 0


# Owner decision (2026-12-08): break-point cohorts are not collected. An
# offline ATP 2010-2022 test showed no accuracy gain over serve/return totals,
# so the paid quota goes to serve/return/aces/double-fault cohorts only.
COLLECT_BREAK_POINTS = False


def collectable(counts):
    return {k: v for k, v in counts.items() if COLLECT_BREAK_POINTS or not k.startswith("bp:")}


def choose(counts, state, visited, now):
    def rank(key):
        kind, level, year = key.split(":")
        tier = (0 if kind == "serve" else 1) if level in ("atp", "wta") else 2
        # Owner priority (2026-12-08): the current season is collected first
        # within each tier; older seasons keep the yield-then-recency order.
        current = 0 if int(year) == now.year else 1
        return tier, current, -(state.get(key, {}).get("yield") or 0), -int(year), level
    for key in sorted(counts, key=rank):
        until = state.get(key, {}).get("cooldown_until")
        if counts[key] and key not in visited and (not until or datetime.fromisoformat(until) <= now):
            return key
    return None


def batch_limit(key, record, remaining):
    if record.get("status") == "productive":
        return min(remaining, 500 if key.startswith("bp:") else 5000)
    return min(remaining, 100 - record.get("pilot_calls", 0))


def measure(prior, calls, paid_fields, bad, responses, now, purpose="serve"):
    from tbt.services.collection_yield import TARGETS
    target = TARGETS[purpose]
    if not 0 <= bad <= responses <= calls or paid_fields < 0:
        raise ValueError("Invalid paid outcome counters")
    pilot = prior.get("status") != "productive"
    total = calls + (prior.get("pilot_calls", 0) if pilot else 0)
    fields = paid_fields + (prior.get("pilot_fields", 0) if pilot else 0)
    bad += prior.get("pilot_bad", 0) if pilot else 0
    responses += prior.get("pilot_responses", 0) if pilot else 0
    rate = fields/total if total else None
    row = {"purpose":purpose, "target":target, "yield":rate, "calls":total, "paid_fields":fields, "bad_responses":bad,
           "responses":responses, "measured_at":now.isoformat(), "cooldown_until":None}
    if (total and rate < 1) or 2*bad > responses:
        row.update(status="cooldown", cooldown_until=(now+timedelta(days=7)).isoformat())
    elif pilot and total < 100:
        row.update(status="pilot", pilot_calls=total, pilot_fields=fields, pilot_bad=bad, pilot_responses=responses)
    else:
        row["status"] = "productive" if total and rate >= target else "pilot_next_run"
    return row


def seed_november_cooldown(state, now):
    # Operator batch 46057600627: EVERY paid outcome was empty or conflicting.
    # This negative coverage evidence can suppress spending, never authorize it.
    observed = datetime(2026, 11, 27, 19, 51, 3, tzinfo=timezone.utc)
    if observed <= now < observed + timedelta(days=7):
        for level, calls in (("wta",393),("atp",107)):
            key = f"bp:{level}:2023"
            if not state.get(key, {}).get("measured_at"):
                state[key] = {**measure({},calls,0,calls,calls,observed,"bp"),
                              "source_run":"46057600627"}


def primary_priority(candidates, repo):
    """Read the issued ledger locally before selecting any older, unissued gaps."""
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as tmp:
        subprocess.run(["gh","release","download","tbt-predictions-v1","--repo",repo,
                        "--pattern","ledger.json","--dir",tmp], check=True)
        ledger = read(Path(tmp),"ledger.json")
    issued = {str(row["event_id"]) for row in ledger if row.get("event_id") and
              any(p.get("publication_status") == "published" for p in row.get("market_publications") or ())}
    recent = datetime.now(timezone.utc)-timedelta(days=30)
    return {id(m) for m in candidates if m.scheduled_at >= recent or event_id(m) in issued}


def inventory(root, now, oldest):
    from tbt.data.history_snapshot import load_snapshot
    from tbt.services.statistics_enrichment import STATISTICS_SCHEMA_VERSION
    now = now.astimezone(timezone.utc)
    counts = Counter()
    for path in sorted(root.glob("history-*.parquet")):
        year = int(path.stem.split("-")[-1])
        if not 2016 <= year <= now.year:
            continue
        for level in ("atp", "wta", "challenger", "wta125"):
            counts[f"serve:{level}:{year}"] = 0
        for level in ("atp", "wta", "challenger", "wta125"):
            counts[f"bp:{level}:{year}"] = 0
        for match in load_snapshot(path):
            if not match.is_completed or match.scheduled_at.astimezone(timezone.utc).date() >= now.date() or not event_id(match):
                continue
            if identity_quarantined(match):
                continue
            for key in keys(match, oldest, now=now):
                counts.setdefault(key, 0)
                if retry_due(match, STATISTICS_SCHEMA_VERSION, now, break_points_focus=key.startswith("bp:")):
                    counts[key] += 1
    return counts


def read(root, name):
    return json.loads((root/name).read_bytes())


def collect(root, key, cap, cutoff, oldest):
    kind, level, year = key.split(":")
    last = min(f"{year}-12-31", (datetime.now(timezone.utc).date()-timedelta(days=1)).isoformat())
    cmd = [sys.executable, str(ROOT/"scripts/download_tennis_history.py"), "--publish", "--targeted-statistics",
           "--mode", "statistics", "--start", f"{year}-01-01", "--end", last, "--max-requests", str(cap),
           "--history-dir", str(root), "--data-repository", os.environ["TBT_DATA_REPOSITORY"]]
    if kind == "bp":
        cmd.append("--break-points-focus")
    env = dict(os.environ, BLINQ_AUTOFILL_HIGH_YIELD="false", BLINQ_HOURLY_COLLECTION_PHASE="historical",
               BLINQ_HISTORICAL_COHORT=key, BLINQ_PRIMARY_OLDEST_YEAR=str(oldest),
               BLINQ_API_AUTOFILL_STOP_AT_UTC=cutoff.isoformat())
    subprocess.run(cmd, env=env, check=True)
    subprocess.run([sys.executable, str(ROOT/"scripts/verify_targeted_statistics.py"),
                    "--history-dir", str(root), "--data-repository", env["TBT_DATA_REPOSITORY"]], check=True)
    report = read(root,"download_report.json")
    proof = read(root,"statistics_readback.json")
    http = read(root,"hourly_historical_collection.json")
    calls = report["requests_including_retries"]
    if (not 0 <= calls <= cap or proof["status"] not in ("VERIFIED","VERIFIED_NO_NEW_FIELDS")
            or http["attempts"] != calls or sum(sum(v.values()) for v in http["endpoints"].values()) != calls
            or proof["persisted_new_statistic_values"] != report["statistics_data_value"].get("new_statistic_values",0)
            or not 0 <= http["paid_statistic_values"] <= proof["persisted_new_statistic_values"]):
        raise ValueError("Historical batch readback mismatch")
    from tbt.services.collection_yield import verified_stat_ids
    identifiers = verified_stat_ids(read(root, "statistics_expected.json"), proof)
    phase = {**http, "verified":True, "match_keys": identifiers, "gain":{"fields":proof["persisted_new_values_by_field"],
             "paid_fields":http["paid_statistic_values"], "new_matches":0, "extras_markers":0,
             "enriched_matches":proof["persisted_enriched_matches"]}}
    return report, phase


def main():
    from azure.core.exceptions import ResourceNotFoundError
    from tbt.services.media_storage import _blob_service, _container_name
    from cdb_global_writer_lock import verify
    root = ROOT/".cache/tbt/history"
    now = lambda: datetime.now(timezone.utc)
    cutoff = datetime.fromisoformat(os.environ["BLINQ_API_AUTOFILL_STOP_AT_UTC"].replace("Z","+00:00"))
    download = read(root,"download_report.json")
    remaining = allowance(download,read(root,"statistics_readback.json"),read(root,"adaptive_cdb_evidence.json"),
                          int(os.environ["MAX_REQUESTS"]),os.environ["GITHUB_RUN_ID"])
    if not remaining or not deadline(now(),cutoff):
        reason = "no_verified_allowance" if not remaining else "outside_history_window"
        print(json.dumps({"historical_statistics_exit": reason, "attempts": 0}), flush=True)
        return
    oldest = (now().date()-timedelta(days=int(os.environ.get("LOOKBACK_DAYS") or 1095))).year
    verify(os.environ["TBT_DATA_REPOSITORY"], ROOT/".cdb-global-writer-lock.json")
    # Persist an explicit incomplete receipt before accessing durable state.
    # Missing storage must not silently look like a successful zero-gain phase
    # or authorize paid probes without the cross-run cooldown evidence.
    phases = {"historical_state": {"verified": False, "attempts": 0,
                                   "reason": "historical_state_not_verified"}}
    visited = set()
    bp_remaining = 500
    # Preserve the primary evidence consumed by the existing extras planner and quality report.
    names = ("download_report.json","statistics_readback.json","statistics_expected.json","statistics_gap_plan.json")
    primary = {name:(root/name).read_bytes() for name in names}
    log = {"phases":phases, "attempts":0, "run_id":os.environ["GITHUB_RUN_ID"]}
    path = root/"historical_collection.json"
    path.write_text(json.dumps(log), encoding="utf-8")
    with _blob_service() as service:
        counts = inventory(root, now(), oldest)
        blob = service.get_blob_client(_container_name(), STATE_BLOB)
        try:
            state = json.loads(blob.download_blob().readall())
        except ResourceNotFoundError:
            state = {}
        seed_november_cooldown(state,now())
        for key in counts.keys() | state.keys():
            record = state.setdefault(key,{})
            if record and not record.get("purpose") and record.get("status") != "cooldown":
                # Pre-v2 pilots measured all fields, not the cohort's intended gain.
                state[key] = record = {}
            record["candidates"] = counts.get(key,0)
        log["cohorts"] = state
        def save():
            body = json.dumps(state)
            blob.upload_blob(body,overwrite=True)
            if json.loads(blob.download_blob().readall()) != state:
                raise ValueError("Historical cohort state readback failed")
            path.write_text(json.dumps(log),encoding="utf-8")
        try:
            phases.pop("historical_state")
            save()
            while remaining and (stop := deadline(now(),cutoff)):
                key = choose(collectable(counts),state,visited,now())
                if key is None:
                    log["exit_reason"] = "no_ready_historical_cohort"
                    log["remaining"] = remaining
                    path.write_text(json.dumps(log), encoding="utf-8")
                    break
                cap = batch_limit(key,state[key],remaining)
                if key.startswith("bp:"):
                    cap = min(cap,bp_remaining)
                    if not cap:
                        # The BP cap is not a cap on other eligible cohorts.
                        visited.update(k for k in counts if k.startswith("bp:"))
                        continue
                label = f"historical_{len(phases)+1}"
                phases[label] = {"verified":False}
                path.write_text(json.dumps(log),encoding="utf-8")
                report, phase = collect(root,key,cap,stop,oldest)
                calls = phase["attempts"]
                phases[label] = phase
                remaining = headroom(report,remaining-calls)
                log["remaining"] = remaining
                if key.startswith("bp:"):
                    bp_remaining -= calls
                log["attempts"] += calls
                purpose = key.split(":")[0]
                target_fields = phase["paid_by_purpose"].get(purpose, 0)
                row = measure(state[key],calls,target_fields,
                              report.get("historical_paid_bad",0),report.get("historical_paid_responses",0),now(),purpose)
                counts[key] = max(0, report["statistics_candidate_rows"] - report.get("historical_processed",0))
                row["candidates"] = counts[key]
                state[key] = row
                save()
                if row["status"] != "productive" or not calls:
                    visited.add(key)
                if report.get("budget_stopped") and not (calls == cap and report.get("historical_batch_cap_stop")):
                    log["remaining"] = 0
                    path.write_text(json.dumps(log),encoding="utf-8")
                    break
        finally:
            print(json.dumps({"historical_statistics_exit": log.get("exit_reason", "limit_deadline_or_error"),
                              "attempts": log["attempts"]}), flush=True)
            for name, body in primary.items():
                (root/name).write_bytes(body)


if __name__ == "__main__":
    main()
