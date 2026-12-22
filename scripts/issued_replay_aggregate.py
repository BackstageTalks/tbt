"""Private, read-only aggregate replay of confirmed BlinQ issues #2008 and #2009.

CLI downloads fixed inputs only. Never pass through provider strings or records.
"""
import argparse
import base64
from datetime import date, datetime, timedelta, timezone
import gzip
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from issued_replay_clv import summarize_clv
from issued_replay_combo import COMBO_AGGREGATE_FIELDS, combo_report
from issued_replay_evidence import normalized_rows, proven_offer_days

REPO = "BackstageTalks/tbt-data"
PREFIX = f"repos/{REPO}"
TAG = "tbt-predictions-v1"
MANIFEST = "_tbt_bundle_manifest.json"
FINAL_OFFER = "daily_offer_snapshot.json"
ASSET_LIMITS = {MANIFEST:100_000, "ledger.json":512*1024*1024, FINAL_OFFER:12*1024*1024}
ARCHIVE_LIMIT = 1024 * 1024
MAX_ARCHIVES = 1500
ARCHIVE_PATHS = {"propline": "research/propline_clv", "the_odds": "research/the_odds_clv"}


class AuditUnavailable(Exception):
    """Fixed diagnostic only; never prints provider/tool response bodies."""


class UnresolvedTransaction(AuditUnavailable):
    """A publication is being swapped in, or was left half done."""


def command(args, *, missing=False):
    result = subprocess.run(["gh", *args], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=150, check=False)
    if result.returncode:
        if missing and re.search(rb"\bHTTP 404\b", result.stderr):
            return None
        raise AuditUnavailable("Private read-only GitHub request failed")
    return result.stdout


def get(path, *, missing=False):
    if not path.startswith(PREFIX + "/") and path != PREFIX:
        raise AuditUnavailable("Unexpected GitHub request")
    data = command(["api", "--hostname", "github.com", "--method", "GET", path],
                   missing=missing)
    return json.loads(data) if data is not None else None


def private_head():
    repo = get(PREFIX)
    if (repo.get("full_name") != REPO or repo.get("private") is not True
            or repo.get("visibility") != "private"):
        raise AuditUnavailable("Not the authorized private repository")
    branch = repo.get("default_branch")
    if branch != "main":
        raise AuditUnavailable("Unexpected private data branch")
    data = get(f"{PREFIX}/commits/{branch}")
    sha = data.get("sha")
    if not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise AuditUnavailable("Could not pin private archive commit")
    return sha


def assets():
    release = get(f"{PREFIX}/releases/tags/{TAG}")
    entries = release.get("assets")
    if not isinstance(entries, list) or release.get("tag_name") != TAG:
        raise AuditUnavailable("Unexpected prediction release")
    if any(str(x.get("name") or "").startswith(("blinq-candidate-", "blinq-rollback-", "blinq-txn-"))
           for x in entries if isinstance(x, dict)):
        raise UnresolvedTransaction("Prediction release has unresolved transaction state")
    pinned = {}
    for entry in entries:
        name = entry.get("name") if isinstance(entry, dict) else None
        if name not in set(ASSET_LIMITS):
            continue
        if name in pinned:
            raise AuditUnavailable("Multiple assets match requested filename")
        size = entry.get("size")
        digest = entry.get("digest")
        if (type(size) is not int or size < 1
                or size > ASSET_LIMITS[name]
                or not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
                or type(entry.get("id")) is not int or entry.get("state") != "uploaded"):
            raise AuditUnavailable("Prediction asset metadata could not be verified")
        pinned[name] = (entry["id"], size, digest[7:])
    if set(pinned) != set(ASSET_LIMITS):
        raise AuditUnavailable("Prediction release input missing")
    return pinned


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_ledger(directory):
    before = assets()
    for name in ASSET_LIMITS:
        command(["release", "download", TAG, "--repo", REPO,
                 "--pattern", name, "--dir", str(directory)])
        path = directory / name
        _, size, sha = before[name]
        if path.stat().st_size != size or digest(path) != sha:
            raise AuditUnavailable("Release asset changed or checksum mismatch")
    if assets() != before:
        raise AuditUnavailable("Prediction generation moved during readback")
    manifest = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
    for name in ("ledger.json", FINAL_OFFER):
        meta = manifest.get("files", {}).get(name)
        _, size, sha = before[name]
        if not isinstance(meta, dict) or meta.get("sha256") != sha or meta.get("bytes") != size:
            raise AuditUnavailable("Input is not in the committed bundle")
    with (directory / "ledger.json").open(encoding="utf-8") as stream:
        return json.load(stream), json.loads((directory / FINAL_OFFER).read_text(encoding="utf-8"))


def days_since(first, last):
    for i in range((last - first).days + 1):
        yield (first + timedelta(days=i)).isoformat()


def archive_inputs(since, until, sha, counts):
    if since > until:
        return
    for source, folder in ARCHIVE_PATHS.items():
        stats = counts[source]
        for day in days_since(since - timedelta(days=1), until + timedelta(days=1)):
            path = f"{folder}/{day}"
            directory = get(f"{PREFIX}/contents/{path}?ref={sha}", missing=True)
            if directory is None:
                stats["missing_days"] += 1
                continue
            if not isinstance(directory, list) or len(directory) >= 1000:
                raise AuditUnavailable("Archive index is invalid or truncated")
            stats["days_read"] += 1
            by_path = set()
            for item in directory:
                name = item.get("name") if isinstance(item, dict) else None
                if not isinstance(name, str) or not re.fullmatch(r"[0-9]{6}-[0-9]+-(?:calls|credits)-[0-9]+\.json\.gz", name):
                    continue
                full = f"{path}/{name}"
                size = item.get("size")
                sha1 = item.get("sha")
                if (item.get("type") != "file" or item.get("path") != full or full in by_path
                        or type(size) is not int or not 1 <= size <= ARCHIVE_LIMIT
                        or not isinstance(sha1,str) or not re.fullmatch(r"[0-9a-f]{40}", sha1)):
                    raise AuditUnavailable("Archive metadata inconsistent")
                by_path.add(full)
                if sum(src["archives_read"] for src in counts.values()) >= MAX_ARCHIVES:
                    raise AuditUnavailable("Archive bound exceeded; select a smaller date range")
                entry = get(f"{PREFIX}/contents/{full}?ref={sha}")
                if entry.get("encoding") != "base64" or entry.get("sha") != sha1:
                    raise AuditUnavailable("Archive version not pinned")
                raw = base64.b64decode("".join(entry.get("content", "").split()), validate=True)
                observed = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
                if len(raw) != size or observed != sha1:
                    raise AuditUnavailable("Archive integrity mismatch")
                with gzip.GzipFile(fileobj=BytesIO(raw), mode="rb") as stream:
                    expanded = stream.read(8 * ARCHIVE_LIMIT + 1)
                if len(expanded) > 8 * ARCHIVE_LIMIT:
                    raise AuditUnavailable("Archive expansion bound exceeded")
                archive = json.loads(expanded)
                if not isinstance(archive,dict) or archive.get("schema") != 1 or not isinstance(archive.get("events"),list):
                    raise AuditUnavailable("Unexpected CLV snapshot shape")
                # This filename is assigned in both collectors after the
                # provider reads. Add a conservative upper bound for the
                # capture (filename clock is only exact to a second).
                finished = datetime.strptime(day + name[:6], "%Y-%m-%d%H%M%S")
                archive["_archive_finished_at"] = (
                    finished.replace(tzinfo=timezone.utc) + timedelta(seconds=1)
                ).isoformat()
                stats["archives_read"] += 1
                yield source, archive


def aggregate_schema(value, keys, depth=0):
    """A second guard, independent of upstream data collection."""
    if depth > 12:
        raise AuditUnavailable("Unexpected aggregate nesting")
    if isinstance(value, dict):
        for key, child in value.items():
            if key not in keys:
                raise AuditUnavailable("Unexpected aggregate field")
            aggregate_schema(child, keys, depth+1)
    elif value is None or type(value) is bool:
        return
    elif type(value) in {int,float} and math.isfinite(value) and abs(value) < 100_000_000:
        return
    else:
        raise AuditUnavailable("Raw or out-of-range value in aggregate report")


def cli():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--since", type=date.fromisoformat, required=True)
    p.add_argument("--until", type=date.fromisoformat, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    now = datetime.now(timezone.utc)
    if args.since > args.until or args.until > now.date() or (args.until - args.since).days > 92:
        raise AuditUnavailable("Date bounds invalid")
    sha = private_head()
    with TemporaryDirectory(prefix="issued-audit-") as work:
        ledger, offer = read_ledger(Path(work))
        rows, evidence_counts = normalized_rows(ledger, args.since, args.until, now=now)
        del ledger
        archive_counts = {k: {"days_read":0,"missing_days":0,"archives_read":0}
                          for k in ARCHIVE_PATHS}
        clv = summarize_clv(rows, archive_inputs(max(date(2026,11,1),args.since), args.until, sha, archive_counts))
        combo = combo_report(rows, covered_days=proven_offer_days(offer, rows, args.since, args.until))
    report = {"schema":1,"admission":evidence_counts,"archives":archive_counts,
              "clv":clv,"combos":combo}
    aggregate_schema(report, REPORT_FIELDS)
    output = json.dumps(report, ensure_ascii=True, sort_keys=True, allow_nan=False)
    if len(output) > 500_000:
        raise AuditUnavailable("Aggregate exceeds output bound")
    args.out.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    args.out.write_text(output + "\n", encoding="utf-8")
    print(json.dumps({"eligible":evidence_counts["eligible"],"considered":evidence_counts["considered"],
                      "clv_archives_read":sum(v["archives_read"] for v in archive_counts.values())}))


# Fixed keys only: untrusted event/participant/book/date/market strings may
# neither appear as leaves nor be used as keys in the uploaded artifact.
REPORT_FIELDS = {
    *COMBO_AGGREGATE_FIELDS,
    "schema","admission","archives","clv","combos","propline","the_odds",
    "days_read","missing_days","archives_read","considered","legacy_or_unproven",
    "identity_or_contract","time_or_day_conflict","duplicate_conflict","duplicate_exact",
    "eligible","raw_settled_time_missing",
    "missing_actual_start",
    "propline_freshness_120s", "T-10", "T-2", "issued", "unknown_start", "not_yet_issued",
    "no_fresh_evidence", "unverified_contract", "fresh", "ambiguous",
    "method","overall","groups","gaps","archive_inventory","t24",
    "section","tour","odds_band","tier","period","source","top_daily","prime","value","ace",
    "atp","wta","atp_challenger","wta_125","itf","itf_men","itf_women","other",
    "below_1_40_or_unpriced","1_40_to_1_59","1_60_to_1_79","1_80_to_2_19","2_20_plus",
    "explicit_top_fallback","market_favorite","market_even","market_outsider","unverified",
    "before_2026_12_01","on_after_2026_12_01","unknown_day",
    "issued_n","decided_n","close_n","verified_actual_start_n","scheduled_start_buffered_n",
    "exact_event_capture_n","archive_finish_bound_n","metrics","clv_pct","fair_clv_pp",
    "t24_to_issue_pct","t24_to_close_pct","positive_clv","nonpositive_clv",
    "decided","mean","positive_rate","negative_rate","unchanged_rate","hit_rate",
    "minimum_decided","closing_near_start_minutes","scheduled_fallback_buffer_minutes",
    "t24_tolerance_hours","archive_finish_bound_allowed","native_t24_arrays_used","closing_is_observed_proxy",
    "invalid_archive","propline_archives","the_odds_archives","propline_event_capture_missing",
    "the_odds_event_capture_missing","propline_market_clock_unverified","the_odds_market_clock_unverified",
    "matched_physical","no_comparable_physical_t24",
    "invalid_issued_row","duplicate_issued_identity","missing_issued_identity","source_not_archived",
    "missing_exact_book_or_event","invalid_actual_start","invalid_issued_clock_or_price",
    "conflicting_issued_provenance","missing_immutable_participants","conflicting_or_missing_issued_pair",
    "unsupported_exact_market","ambiguous_book_identity","ambiguous_close","no_comparable_close",
    "missing_preissue_quote_clock","no_clock_proof",
    "basis","coverage","calibration","portfolio","match_winner","aces_over","aces_under",
    "nominal","chronological","frozen_rank_calibrated_only","brier","log_loss","wins","wilson_95",
    "mean_probability","lower","upper","n","common_n","common_model_p_ge_075_n","sources",
    "on_common_model_p_ge_075","probability_bands_pct","model","market_no_vig","public_shrunk","rank",
    "input_records","proved_records","unique_contracts","missing_settlement_availability","missing_model_version",
    "missing_tournament","missing_model_probability","missing_public_probability","missing_market_pair",
    "missing_frozen_rank","covered_days","explicit_covered_days_provided",
    "selection_local_hour","selection_local_minute","odds_lower","odds_upper",
    "minimum_independence_estimate","minimum_reportable_sample","rank_used_for_nomination","joint_probability_is_estimate",
    "primary_top_locks_2","primary_top_locks_3","primary_top_locks_mix","top_locks_plus_aces",
    "one_aces_two_legs","one_aces_three_legs","top_and_locks_required",
    "calibrated_control_2","calibrated_control_3","calibrated_control_4",
    "market_favorites_control_2","market_favorites_control_3","market_favorites_control_4",
    "days_with_n","0","1","2","3","4","zero_reason_days",
    "no_asof_rows","no_stable_tournament","no_calibrated_legs","no_qualifying_portfolio",
    "search_limit_days_not_scored","all","by_legs","nominated","win","loss","void","pending",
    "repriced_decided","sufficient_descriptive_sample","mean_original_odds","mean_effective_odds","flat_roi",
    "daily_bootstrap_95","full_nonvoid_probability_comparison",
    *(f"{i*5:02d}-{(i+1)*5:02d}" for i in range(20)),

}


if __name__ == "__main__":
    try:
        cli()
    except Exception as exc:
        # Never render repr or tracebacks for archive/ledger decoding.
        raise SystemExit(str(exc) if isinstance(exc,AuditUnavailable) else "Aggregate replay unavailable") from None
