"""Public PR dry-run log boundary. Never relay child output or raw report data."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

PHASES = ("snapshot", "stage", "rehearsal")
ERROR_CLASSES = frozenset({
    "AssertionError", "ValueError", "TypeError", "KeyError", "RuntimeError",
    "FileNotFoundError", "PermissionError", "OSError", "SystemExit",
    "JSONDecodeError", "MemoryError", "ArrowInvalid", "ArrowTypeError",
    "CalledProcessError", "TimeoutError", "InterruptError",
})
REASONS = {
    "round_unproven", "event_unproven", "edition_differs", "sets_unproven",
    "sets_differ", "ambiguous", "winner_unproven", "stat_lost", "unmovable_value",
}
LEFT = {"court_contradictory", "surface", "indoor", "indoor_unproven", "other_context",
        "status", "best_of", "rank", "event_unproven",
        "partial_market_history", "partial_match_winner_odds", "partial_environment"}
RETENTION = {"stats_invalid", "full_score_unproven", "stat_loss_or_conflict",
             "best_of_unproven", "tournament_level_unproven", "round_not_exact",
             "event_place_not_exact", "context_loss_or_conflict", "unknown_unaddressable_column",
             "rank_loss_or_conflict", "left_event_unproven"}
COUNTS = frozenset({
    "hist_js_rows", "ambiguous_native_keys", "invalid_stats_json", "removed_matches",
    "score_twin_removed", "player_links", "moved_stat_values", "moved_context_values",
    "moved_rank_values", "ace_or_double_fault_conflicts", "canonical_matches_after",
    "unplanned_changes", "moved_market_history", "moved_match_winner_odds",
    "moved_environment", "moved_rank_provenance",
    *{"first_rule_" + x for x in REASONS},
    *{"score_twin_" + x for x in REASONS},
    *{"left_" + x for x in LEFT},
    *{"retention_" + x for x in RETENTION},
    *{"rank_not_moved_" + x for x in ("unverified", "later_than_start", "conflict", "no_rank")},
    *{"conflict_supported_" + x for x in ("removed", "kept", "both_fit", "neither", "unknown")},
})
# Bound and type-check count values; never coerce a possibly data-bearing string.
MAX_COUNT = 100_000_000


def count(value):
    if type(value) is not int or not 0 <= value <= MAX_COUNT:
        raise ValueError("invalid aggregate count")
    return value


def safe_counts(raw):
    """Unknown values are never read, aggregated, or published."""
    if not isinstance(raw, dict):
        raise ValueError("invalid aggregate report")
    output = {}
    omitted = False
    for key in raw:
        if key in COUNTS:
            output[key] = count(raw[key])
        else:
            omitted = True
    return output, omitted


def error_class(log):
    """Class only from a fixed allowlist; never forward a log line."""
    log.seek(0, os.SEEK_END)
    log.seek(max(0, log.tell() - 65536), os.SEEK_SET)
    tail = log.read().decode("utf-8", errors="replace")
    found = re.findall(r"(?m)^(?:[A-Za-z0-9_.]+\.)?([A-Za-z][A-Za-z0-9_]*)(?::|$)", tail)
    return next((name for name in reversed(found) if name in ERROR_CLASSES), "NONZERO_EXIT")


def run(phase, command, *, env=None):
    if phase not in PHASES or not command:
        raise ValueError("invalid phase or command")
    child_env = dict(os.environ if env is None else env)
    # No raw child process output can become Actions commands or summary content.
    for name in ("GITHUB_STEP_SUMMARY", "GITHUB_ENV", "GITHUB_PATH"):
        child_env.pop(name, None)
    output_path = child_env.pop("GITHUB_OUTPUT", None)
    if phase == "stage" and not output_path:
        print(json.dumps({"phase": phase, "status": "FAILED", "reason": "MISSING_OUTPUT_CHANNEL"}))
        return 1
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile() as logs:
        # Never pass the actual Actions output file to the child. Stage is
        # allowed to return exactly one Boolean; private data is rejected.
        staged_output = Path(work) / "output"
        if phase == "stage":
            child_env["GITHUB_OUTPUT"] = str(staged_output)
        try:
            # stdin remains inherited for a shell heredoc. Both output streams
            # are private, even if a command prints a workflow annotation.
            result = subprocess.run(command, env=child_env, stdout=logs, stderr=logs, check=False)
        except (OSError, ValueError):
            print(json.dumps({"phase": phase, "status": "FAILED", "reason": "LAUNCH_ERROR"}))
            return 1
        if result.returncode:
            print(json.dumps({"phase": phase, "status": "FAILED", "reason": error_class(logs)}))
            return result.returncode if 1 <= result.returncode <= 125 else 1
        if phase == "stage":
            try:
                with staged_output.open("rb") as f:
                    status = f.read(32)
                if status not in (b"changes=true\n", b"changes=false\n"):
                    raise ValueError("invalid output")
                with Path(output_path).open("ab") as f:
                    f.write(status)
            except (OSError, ValueError):
                print(json.dumps({"phase": phase, "status": "FAILED", "reason": "UNSAFE_STAGE_OUTPUT"}))
                return 1
    print(json.dumps({"phase": phase, "status": "PASS"}))
    return 0


OUTCOMES = {"success", "failure", "cancelled", "skipped", ""}
STAGE_REQUIRED = {"hist_js_rows", "ambiguous_native_keys", "invalid_stats_json",
                  "removed_matches", "score_twin_removed", "player_links", "moved_stat_values"}
VERIFY_REQUIRED = {"removed_matches", "moved_stat_values", "moved_context_values",
                   "moved_rank_values", "unplanned_changes", "canonical_matches_after"}
STAGE_FIELDS = {"schema", "mode", "policy", "counts", "changed_years",
                "removals_by_year", "production_mutated", "provider_requests"}
SOURCE_FIELDS = {"schema", "status", "manifest_sha256", "attempt",
                 "provider_api_requests", "rate_limit_waits"}


def unique_pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate report key")
        result[key] = value
    return result


def read_report(path):
    if not path.is_file():
        raise ValueError("expected phase report missing")
    with path.open(encoding="utf-8") as f:
        data = json.load(f, object_pairs_hook=unique_pairs)
    if not isinstance(data, dict):
        raise ValueError("invalid report")
    return data


def summary(root, outcomes):
    """Only allowlisted aggregate fields; incomplete/invalid phases never pass."""
    if set(outcomes) != set(PHASES) or any(v not in OUTCOMES for v in outcomes.values()):
        raise ValueError("invalid phase outcomes")
    public = {"schema": 1, "mode": "dry-run", "publication": "NOT_PERFORMED",
              "status": "INCOMPLETE",
              "phase_status": {p: outcomes[p].upper() or "NOT_RECORDED" for p in PHASES}}
    omitted = False
    if outcomes["snapshot"] == "success":
        source = read_report(root / "source-snapshot.json")
        if (type(source.get("schema")) is not int or source["schema"] != 1
                or source.get("status") != "verified"
                or count(source.get("provider_api_requests")) != 0
                or count(source.get("attempt")) not in range(1, 7)
                or not isinstance(source.get("manifest_sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", source["manifest_sha256"])):
            raise ValueError("invalid snapshot report")
        if "rate_limit_waits" in source and count(source["rate_limit_waits"]) not in range(4):
            raise ValueError("invalid snapshot retry report")
        omitted |= bool(set(source) - SOURCE_FIELDS)
        public["snapshot"] = {"verified": True, "provider_requests": 0}
    if outcomes["stage"] != "success":
        if outcomes["rehearsal"] == "success":
            raise ValueError("inconsistent phase outcomes")
        if omitted:
            public["unknown_fields_omitted"] = True
        return public
    if outcomes["snapshot"] != "success":
        raise ValueError("inconsistent phase outcomes")
    stage = read_report(root / "stage" / "report.json")
    if (not STAGE_FIELDS <= set(stage)
            or type(stage.get("schema")) is not int or stage["schema"] != 1
            or stage.get("mode") != "stage"
            or stage.get("policy") != "hist_js_exact_duplicate_removal_v1"
            or stage.get("production_mutated") is not False
            or count(stage.get("provider_requests")) != 0):
        raise ValueError("invalid stage report")
    omitted |= bool(set(stage) - STAGE_FIELDS)
    counts, unknown_counts = safe_counts(stage["counts"])
    omitted |= unknown_counts
    if (not STAGE_REQUIRED <= set(counts) or counts["invalid_stats_json"] != 0
            or counts["removed_matches"] > counts["hist_js_rows"]
            or counts["score_twin_removed"] > counts["removed_matches"]):
        raise ValueError("invalid stage count relations")
    years = stage["changed_years"]
    by_year = stage["removals_by_year"]
    if (not isinstance(years, list) or not isinstance(by_year, dict)
            or any(type(y) is not int or not 2000 <= y <= 2099 for y in years)
            or years != sorted(set(years))
            or set(by_year) != {str(y) for y in years}):
        raise ValueError("invalid year map")
    clean_years = {str(y): count(by_year[str(y)]) for y in years}
    if any(n <= 0 for n in clean_years.values()) or sum(clean_years.values()) != counts["removed_matches"]:
        raise ValueError("inconsistent year counts")
    public["stage"] = {"counts": counts, "removals_by_year": clean_years,
                       "provider_requests": 0, "production_mutated": False}

    if counts["removed_matches"] == 0:
        if outcomes["rehearsal"] != "skipped":
            raise ValueError("unexpected zero-plan rehearsal state")
        public["phase_status"]["rehearsal"] = "NOT_REQUIRED"
        if not omitted:
            public["status"] = "COMPLETE"
    elif outcomes["rehearsal"] == "success":
        verified = read_report(root / "rehearsal-readback" / "report.json")
        if not VERIFY_REQUIRED <= set(verified) or verified.get("status") != "verified":
            raise ValueError("invalid rehearsal report")
        omitted |= bool(set(verified) - (VERIFY_REQUIRED | {"status"}))
        checked = {k: count(verified[k]) for k in sorted(VERIFY_REQUIRED)}
        if (checked["unplanned_changes"] != 0
                or any(checked[k] != counts.get(k, 0) for k in
                       ("removed_matches", "moved_stat_values", "moved_context_values", "moved_rank_values"))):
            raise ValueError("inconsistent rehearsal counts")
        public["rehearsal"] = {"verified": True, "counts": checked}
        if not omitted:
            public["status"] = "COMPLETE"
    if omitted:
        public["unknown_fields_omitted"] = True
    return public


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("invalid command arguments")


def main():
    parser = SafeParser()
    subs = parser.add_subparsers(dest="action", required=True)
    job = subs.add_parser("run")
    job.add_argument("--phase", choices=PHASES, required=True)
    job.add_argument("command", nargs=argparse.REMAINDER)
    publish = subs.add_parser("summary")
    publish.add_argument("--root", type=Path, required=True)
    for phase in PHASES:
        publish.add_argument("--"+phase+"-outcome", choices=sorted(OUTCOMES), required=True)
    try:
        args = parser.parse_args()
        if args.action == "run":
            cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
            return run(args.phase, cmd)
        out = args.root / "public-summary.json"
        # A previous artifact must never survive a failed attempt.
        out.unlink(missing_ok=True)
        result = summary(args.root, {p: getattr(args,p+"_outcome") for p in PHASES})
        # Write via fresh temp file and replace, so no stale or partial artifact.
        args.root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=args.root, delete=False, encoding="utf-8") as f:
            tmp = Path(f.name)
            json.dump(result, f, sort_keys=True, indent=2)
        tmp.replace(out)
        return 0
    except Exception:
        # Fixed reason: arbitrary exception arguments may contain private rows.
        print(json.dumps({"phase": "public_boundary", "status": "FAILED", "reason": "SANITIZATION_FAILED"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
