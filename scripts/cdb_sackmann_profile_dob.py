#!/usr/bin/env python3
"""Checksum-pinned, NULL-only DOB backfill for the existing private player asset.

No match history, provider API, player identity map or model is written.
The offline planner is deterministic. The private publisher is deliberately
limited to the reviewed main-branch workflow and a successful dry-run receipt.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import csv
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from _bootstrap import ROOT  # noqa: F401
from tbt.data.player_identity import comparator_name_key
from tbt.services.countries import ALPHA3_TO2, PROVIDER_TO2, COUNTRY_NAME_TO2, normalize_country_code

REPO = "BackstageTalks/tbt-data"
PUBLIC = "BackstageTalks/tbt"
TAG = "tbt-player-assets-v1"
PROFILE = "player_profiles.json"
BUNDLE = "_tbt_bundle_manifest.json"
WORKFLOW = ".github/workflows/cdb-sackmann-profile-dob.yml"
ARCHIVE = "83733587353df8a41f2fd4f516147d5aa83f5a8d"
TOURS = ("atp", "wta")
DATE_FIELDS = ("birth_date", "date_of_birth", "dateOfBirth", "birthDate", "dob")
TIMESTAMP_FIELDS = ("birth_timestamp", "dateOfBirthTimestamp", "birthTimestamp")
COUNTRIES = set(ALPHA3_TO2.values()) | set(PROVIDER_TO2.values()) | set(COUNTRY_NAME_TO2.values())
PROOF_FILES = ("report.json", "plan.json", "quarantine.json")
MARKER_PREFIX = "blinq-profile-dob-inflight-"


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def write_json(path, value):
    Path(path).write_bytes(json_bytes(value))


def strict_json(path):
    def pairs(items):
        result = {}
        for k, v in items:
            require(k not in result, "duplicate_json_key_in_input")
            result[k] = v
        return result
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=pairs)


def name_key(value):
    if not isinstance(value, str):
        return ""
    normalized = comparator_name_key(value)
    # No initials-only matches, token sorting, fuzzy names or nationality guesses.
    tokens = normalized.split()
    return normalized if len(tokens) >= 2 and sum(len(t) >= 2 for t in tokens) >= 2 else ""


def exact_dob(value):
    if isinstance(value, bool):
        return ""
    raw = str(value or "").strip()
    if not re.fullmatch(r"[0-9]{8}|[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
        return ""
    try:
        d = datetime.strptime(raw, "%Y%m%d" if len(raw) == 8 else "%Y-%m-%d").date()
        return d.isoformat() if date(1900, 1, 1) <= d <= date(2026, 12, 31) else ""
    except ValueError:
        return ""


def country_keys(values):
    raw = [v for v in values if v not in (None, "")]
    normalized = [normalize_country_code(v) for v in raw]
    codes = {c for c in normalized if c in COUNTRIES}
    return codes, bool(raw) and all(c in COUNTRIES for c in normalized) and len(codes) == 1


def profile_countries(row):
    values = [row.get(k) for k in ("country_code", "country_code2", "country_code3",
                                   "countryAlpha2", "countryAlpha3", "country_alpha3")]
    country = row.get("country")
    if isinstance(country, dict):
        values.extend(country.get(k) for k in ("alpha2", "alpha3", "code"))
    else:
        values.append(country)
    return country_keys(values)


def existing_dob(row):
    """Any non-NULL date representation is protected, including invalid data."""
    values = []
    for key in DATE_FIELDS:
        if row.get(key) is not None:
            values.append(exact_dob(row[key]))
    for key in TIMESTAMP_FIELDS:
        value = row.get(key)
        if value is not None:
            result = ""
            if type(value) is int and value > 0:
                try:
                    result = exact_dob(datetime.fromtimestamp(value, tz=timezone.utc).date().isoformat())
                except (ValueError, OverflowError, OSError):
                    pass
            values.append(result)
    if not values:
        return "missing", ""
    if "" in values or len(set(values)) != 1:
        return "conflicting_or_invalid_existing_dob", ""
    return "populated", values[0]


def read_source(root, hashes):
    records, pins = [], {}
    for tour in TOURS:
        rel = f"{tour}/{tour}_players.csv"
        path = Path(root) / rel
        actual = sha(path)
        require(actual == hashes.get(rel), "pinned_player_csv_checksum_mismatch")
        pins[rel] = actual
        with path.open(encoding="utf-8-sig", newline="") as fp:
            reader = csv.DictReader(fp)
            columns = set(reader.fieldnames or [])
            require("player_id" in columns and bool(columns & {"dob", "birth_date"})
                    and bool(columns & {"ioc", "country_code", "country"})
                    and bool(columns & {"name_first", "first_name"})
                    and bool(columns & {"name_last", "last_name"}), "unexpected_player_csv_schema")
            for number, row in enumerate(reader, 2):
                first = row.get("name_first") or row.get("first_name") or ""
                last = row.get("name_last") or row.get("last_name") or ""
                names = {name_key(first + " " + last)} - {""}
                codes, valid_country = country_keys(row.get(k) for k in ("ioc", "country_code", "country"))
                dates = [exact_dob(row[k]) for k in ("dob", "birth_date") if row.get(k) not in (None, "")]
                birth = dates[0] if dates and "" not in dates and len(set(dates)) == 1 else ""
                pid = str(row.get("player_id") or "").strip()
                records.append({"tour":tour, "id":pid, "row":number, "names":names,
                                "countries":codes, "country_ok":valid_country, "dob":birth})
    return records, pins


def build_plan(payload, source):
    require(type(payload) is dict and payload.get("schema") == 1
            and isinstance(payload.get("players"), dict), "unexpected_player_profile_schema")
    players = payload["players"]
    profiles = {}
    owners = Counter()
    for key, row in sorted(players.items()):
        require(isinstance(key, str) and isinstance(row, dict), "invalid_player_profile_row")
        pid = str(row.get("id") or row.get("player_id") or key).strip()
        owners[pid] += 1
        raw_tour = str(row.get("tour") or "").strip().lower()
        aliases = row.get("aliases")
        alias_ok = aliases is None or (isinstance(aliases, list) and all(isinstance(a, str) for a in aliases))
        names = {name_key(row.get(k)) for k in ("name", "display_name", "canonical_name", "player_name")}
        if isinstance(aliases, list):
            names.update(name_key(a) for a in aliases)
        names.discard("")
        codes, country_ok = profile_countries(row)
        explicit_ids = {str(row[k]).strip() for k in ("id", "player_id", "api_team_id", "team_id")
                        if row.get(k) is not None}
        profiles[key] = {"id":pid, "tour":raw_tour, "names":names, "countries":codes,
                         "country_ok":country_ok, "id_ok":bool(key) and pid == key and explicit_ids <= {key},
                         "alias_ok":alias_ok}
    # All rows participate in the graph BEFORE filtering missing DOB, invalid
    # rows or existing values. A duplicate with no DOB still blocks its rival.
    source_ids = Counter((s["tour"], s["id"]) for s in source)
    source_index = defaultdict(set)
    for i, s in enumerate(source):
        for name in s["names"]:
            for code in s["countries"]:
                source_index[s["tour"], name, code].add(i)
    forward, reverse = defaultdict(set), defaultdict(set)
    for key, p in profiles.items():
        tours = (p["tour"],) if p["tour"] in TOURS else TOURS
        for tour in tours:
            for name in p["names"]:
                for code in p["countries"]:
                    forward[key].update(source_index[tour, name, code])
        for i in forward[key]:
            reverse[i].add(key)
    counts, by_tour, plan, quarantine = Counter(), defaultdict(Counter), [], []
    def reject(key, reason, candidates):
        counts["quarantined_profiles"] += 1
        by_tour[profiles[key]["tour"] if profiles[key]["tour"] in TOURS else "unknown"]["quarantined_profiles"] += 1
        quarantine.append({"profile_id":key, "reason":reason,
                           "source_rows":[{"tour":source[i]["tour"],"source_id":source[i]["id"],
                                           "row":source[i]["row"]} for i in sorted(candidates)]})
    for key, p in profiles.items():
        group = p["tour"] if p["tour"] in TOURS else "unknown"
        counts["profiles"] += 1
        by_tour[group]["profiles"] += 1
        state, old = existing_dob(players[key])
        counts["profiles_with_dob"] += state == "populated"
        by_tour[group]["profiles_with_dob"] += state == "populated"
        options = forward[key]
        if not p["id_ok"] or owners[p["id"]] != 1:
            reject(key, "duplicate_or_conflicting_profile_id", options)
        elif not p["alias_ok"]:
            reject(key, "invalid_profile_aliases", options)
        elif p["tour"] not in TOURS:
            reject(key, "unconfirmed_profile_tour", options)
        elif not p["names"] or not p["country_ok"]:
            reject(key, "missing_or_conflicting_profile_name_country", options)
        elif len(options) > 1:
            reject(key, "ambiguous_source_name_country", options)
        elif not options:
            if state == "conflicting_or_invalid_existing_dob":
                reject(key, state, options)
            else:
                counts["no_exact_name_country"] += 1
        else:
            i = next(iter(options))
            s = source[i]
            if len(reverse[i]) != 1:
                reject(key, "ambiguous_reverse_profile_name_country", options)
            elif not s["id"] or source_ids[s["tour"], s["id"]] != 1:
                reject(key, "duplicate_or_invalid_source_id", options)
            elif not s["country_ok"] or not s["dob"]:
                reject(key, "missing_or_conflicting_source_dob_country", options)
            elif state == "conflicting_or_invalid_existing_dob" or (state == "populated" and old != s["dob"]):
                reject(key, "existing_dob_conflict", options)
            elif state == "populated":
                counts["already_present"] += 1
            else:
                plan.append({"profile_id":key, "tour":p["tour"], "source_id":s["id"], "birth_date":s["dob"]})
                by_tour[group]["new_dobs"] += 1
    counts["new_dobs"] = len(plan)
    counts["source_rows"] = len(source)
    counts["duplicate_source_rows"] = sum(n for n in source_ids.values() if n > 1)
    return plan, quarantine, dict(counts), {k:dict(v) for k,v in sorted(by_tour.items())}


def apply_plan(payload, plan):
    candidate = deepcopy(payload)
    seen = set()
    for entry in plan:
        key = entry["profile_id"]
        require(key not in seen and key in candidate["players"], "duplicate_or_missing_staged_profile")
        seen.add(key)
        row = candidate["players"][key]
        require(existing_dob(row)[0] == "missing" and row.get("birth_date") is None
                and exact_dob(entry["birth_date"]) == entry["birth_date"], "non_null_or_invalid_dob_write")
        row["birth_date"] = entry["birth_date"]
    return candidate


def verify_diff(before, after, plan):
    require(json_bytes(apply_plan(before, plan)) == json_bytes(after), "unexpected_profile_or_metadata_change")
    return {"new_dobs":len(plan), "existing_values_overwritten":0, "profiles_created":0, "profiles_removed":0}


def stage(snapshot, source, pins, output):
    output.mkdir(parents=True, exist_ok=True)
    before = strict_json(snapshot / PROFILE)
    plan, quarantine, counts, by_tour = build_plan(before, source)
    candidate = apply_plan(before, plan)
    verification = verify_diff(before, candidate, plan)
    repeated, _, _, _ = build_plan(candidate, source)
    require(not repeated, "local_repeat_not_zero")
    write_json(output / "plan.json", plan)
    write_json(output / "quarantine.json", quarantine)
    write_json(output / PROFILE, candidate)
    report = {"policy":"sackmann_profile_dob_null_only_v1", "archive_sha":ARCHIVE,
              "source_sha256":pins, "baseline_profile_sha256":sha(snapshot / PROFILE),
              "baseline_bundle_sha256":sha(snapshot / BUNDLE),
              "candidate_profile_sha256":sha(output / PROFILE),
              "plan_sha256":sha(output / "plan.json"), "quarantine_sha256":sha(output / "quarantine.json"),
              "counts":counts, "by_tour":by_tour,
              "quarantine_reasons":dict(Counter(q["reason"] for q in quarantine)),
              "verification":verification, "local_repeat_new_dobs":0, "provider_requests":0}
    write_json(output / "report.json", report)
    return report


def gh(*args, public=False):
    env = dict(os.environ)
    if public:
        env["GH_TOKEN"] = env["PUBLIC_REPO_TOKEN"]
    # No private profile data or signed links in public workflow logs.
    proc = subprocess.run(["gh", *map(str,args)], env=env, capture_output=True, timeout=300)
    require(proc.returncode == 0, "private_github_operation_failed")
    return proc.stdout


def check_inventory(store, snapshot):
    manifest = strict_json(snapshot / BUNDLE)
    require(isinstance(manifest.get("files"), dict) and PROFILE in manifest["files"], "profile_not_manifest_covered")
    current = store._release_asset_inventory()
    for name, metadata in manifest["files"].items():
        a = current.get(name, {})
        require(a.get("digest") == "sha256:" + metadata["sha256"]
                and a.get("size") == metadata["bytes"], "inconsistent_player_assets_bundle")
    for name in (PROFILE, BUNDLE):
        require(store._verified_asset(current, name, snapshot / name), "player_assets_changed_or_bad_checksum")
    return current


def assert_idle(assets):
    require(not any(n.startswith((MARKER_PREFIX,"blinq-txn-","blinq-candidate-","blinq-rollback-")) for n in assets),
            "player_assets_pending_transaction_manual_review")


def snapshot(directory, *, allow_marker=False):
    from release_store import ReleaseStore
    directory.mkdir(parents=True, exist_ok=True)
    store = ReleaseStore(REPO, TAG, directory, require_existing=True)
    store.download(required_names=(PROFILE,), require_bundle_manifest=True)
    inventory = check_inventory(store, directory)
    if not allow_marker:
        assert_idle(inventory)
    return store, inventory


def verify_checksums(directory, names):
    expected = {}
    for line in (directory / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        digest, name = line.split(maxsplit=1)
        require(name in names and name not in expected and re.fullmatch(r"[0-9a-f]{64}", digest),
                "bad_proof_checksum_inventory")
        expected[name] = digest
    require(set(expected) == set(names) and all(sha(directory / n) == h for n,h in expected.items()),
            "proof_checksum_mismatch")


def load_receipt(tag, directory, names):
    release = json.loads(gh("api", f"repos/{REPO}/releases/tags/{tag}"))
    require(release.get("tag_name") == tag and release.get("immutable") is True
            and release.get("draft") is False, "receipt_not_immutable")
    directory.mkdir(parents=True, exist_ok=False)
    gh("release", "download", tag, "--repo", REPO, "--dir", directory)
    verify_checksums(directory, names)


def immutable_receipt(tag, directory, names):
    (directory / "SHA256SUMS").write_text("".join(f"{sha(directory / n)}  {n}\n" for n in names), encoding="ascii")
    gh("release", "create", tag, *(directory/n for n in (*names,"SHA256SUMS")),
       "--repo", REPO, "--target", "main", "--prerelease", "--title", "Private Sackmann DOB evidence")
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp) / "readback"
        load_receipt(tag, target, names)
        require(all(sha(target / n) == sha(directory / n) for n in (*names,"SHA256SUMS")),
                "immutable_receipt_readback_mismatch")


def verify_dry_run(tag, directory, current_report, revision, run):
    match = re.fullmatch(r"blinq-sackmann-dob-dryrun-([1-9][0-9]*)-([1-9][0-9]*)", tag or "")
    require(match is not None, "invalid_dry_run_receipt_tag")
    rid, attempt = map(int, match.groups())
    previous = strict_json(directory / "report.json")
    require((run.get("id"),run.get("run_attempt"),run.get("head_sha"),run.get("head_branch"),run.get("event"),
             run.get("status"),run.get("conclusion"),run.get("path")) ==
            (rid,attempt,revision,"main","workflow_dispatch","completed","success",WORKFLOW),
            "dry_run_original_attempt_not_successful")
    require(previous.pop("execution",None) == {"mode":"dry-run","workflow_sha":revision,
                                               "run_id":rid,"run_attempt":attempt},
            "dry_run_receipt_execution_mismatch")
    require(previous == current_report and previous["plan_sha256"] == sha(directory / "plan.json")
            and previous["quarantine_sha256"] == sha(directory / "quarantine.json"),
            "dry_run_receipt_or_snapshot_drift")


def current_execution(mode):
    revision = os.environ.get("GITHUB_SHA","")
    require(os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("GITHUB_REPOSITORY") == PUBLIC
            and os.environ.get("GITHUB_REF") == "refs/heads/main"
            and os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and re.fullmatch(r"[0-9a-f]{40}",revision), "private_profile_workflow_main_only")
    return {"mode":mode,"workflow_sha":revision,"run_id":int(os.environ["GITHUB_RUN_ID"]),
            "run_attempt":int(os.environ["GITHUB_RUN_ATTEMPT"])}


def publish(root, source, pins, mode, reviewed, receipt, approved):
    from cdb_global_writer_lock import verify
    execution = current_execution(mode)
    lock = Path(".cdb-global-writer-lock.json")
    if mode == "write":
        require(approved == "true" and reviewed == execution["workflow_sha"], "missing_exact_operator_approval")
        verify(REPO, lock)
    before = root / "before"
    store, original_inventory = snapshot(before)
    out = root / "stage"
    report = stage(before, source, pins, out)
    rid, attempt = execution["run_id"],execution["run_attempt"]
    suffix = f"{rid}-{attempt}"
    if mode == "dry-run":
        write_json(out / "report.json", {**report,"execution":execution})
        tag = "blinq-sackmann-dob-dryrun-" + suffix
        immutable_receipt(tag, out, PROOF_FILES)
        print(json.dumps({**report,"receipt":tag},sort_keys=True))
        return
    require(receipt and re.fullmatch(r"blinq-sackmann-dob-dryrun-[1-9][0-9]*-[1-9][0-9]*",receipt),
            "missing_reviewed_receipt")
    match = re.fullmatch(r"blinq-sackmann-dob-dryrun-([0-9]+)-([0-9]+)",receipt)
    previous = root / "reviewed"
    load_receipt(receipt, previous, PROOF_FILES)
    run = json.loads(gh("api",f"repos/{PUBLIC}/actions/runs/{match[1]}/attempts/{match[2]}",public=True))
    verify_dry_run(receipt, previous, report, reviewed, run)
    if not report["counts"]["new_dobs"]:
        print(json.dumps({"status":"skip_no_null_dobs","repeat_new_dobs":0,"provider_requests":0}))
        return
    # Private immutable prewrite backup, including the exact original manifest.
    immutable_receipt("blinq-sackmann-dob-backup-"+suffix,before,(PROFILE,BUNDLE))
    verify(REPO, lock)
    def cas():
        verify(REPO, lock)
        latest = check_inventory(store, before)
        for name in (PROFILE,BUNDLE):
            require(latest[name]["id"] == original_inventory[name]["id"], "profile_asset_cas_failed")
        return latest
    cas()
    marker = out / (MARKER_PREFIX + suffix + ".json")
    write_json(marker,{"execution":execution,"dry_run_receipt":receipt,
                       "baseline_profile_sha256":report["baseline_profile_sha256"],
                       "candidate_profile_sha256":report["candidate_profile_sha256"]})
    # Any uncertain publication retains the global lock and a private in-flight
    # marker blocking ordinary player-asset publication until manual recovery.
    (root / "publication-started").touch()
    store.upload([marker])
    require(store._verified_asset(store._release_asset_inventory(), marker.name, marker), "inflight_marker_not_verified")
    # Use the existing guarded bundle transaction rather than a destructive
    # --clobber on the only copy of player_profiles.json.
    from release_store import ReleaseStore
    writer = ReleaseStore(REPO,TAG,root/"writer",require_existing=True)
    writer.upload_bundle([out / PROFILE],before_upload=cas,profile_dob_marker=marker)
    _, persisted = snapshot(root/"persisted",allow_marker=True)
    require(sha(root/"persisted"/PROFILE) == report["candidate_profile_sha256"],"live_profile_readback_mismatch")
    old_manifest, new_manifest = strict_json(before/BUNDLE),strict_json(root/"persisted"/BUNDLE)
    require(set(old_manifest["files"]) == set(new_manifest["files"]), "profile_manifest_inventory_changed")
    require(all(old_manifest["files"][n] == new_manifest["files"][n]
                for n in old_manifest["files"] if n != PROFILE), "unrelated_asset_changed")
    old, new = strict_json(before/PROFILE),strict_json(root/"persisted"/PROFILE)
    proof = verify_diff(old,new,strict_json(out/"plan.json"))
    repeated, _, _, _ = build_plan(new,source)
    require(not repeated, "live_repeat_not_zero")
    proof_dir = root/"proof"
    proof_dir.mkdir()
    write_json(proof_dir/"publication.json",{**proof,**execution,"dry_run_receipt":receipt,
               "baseline_profile_sha256":report["baseline_profile_sha256"],
               "persisted_profile_sha256":sha(root/"persisted"/PROFILE),
               "persisted_bundle_sha256":sha(root/"persisted"/BUNDLE),"repeat_new_dobs":0,
               "provider_requests":0})
    tag = "blinq-sackmann-dob-readback-"+suffix
    immutable_receipt(tag,proof_dir,("publication.json",))
    verify(REPO,lock)
    require(store._verified_asset(persisted, marker.name, marker), "inflight_marker_drift")
    current = check_inventory(store,root/"persisted")
    require(store._verified_asset(current,marker.name,marker)
            and current[marker.name]["id"] == persisted[marker.name]["id"],"inflight_marker_changed")
    store._asset_api("DELETE",int(current[marker.name]["id"]))
    require(marker.name not in store._release_asset_inventory(),"inflight_marker_cleanup_failed")
    (root/"publication-verified").touch()
    print(json.dumps({**proof,"repeat_new_dobs":0,"receipt":tag,"provider_requests":0},sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode",choices=("dry-run","write"),required=True)
    parser.add_argument("--source",type=Path,required=True)
    parser.add_argument("--root",type=Path,required=True)
    parser.add_argument("--reviewed-sha",default="")
    parser.add_argument("--dry-run-receipt",default="")
    parser.add_argument("--approved",default="false")
    args = parser.parse_args()
    args.root.mkdir(parents=True,exist_ok=True)
    hashes = strict_json(Path(__file__).with_name("sackmann_source_sha256.json"))
    source,pins = read_source(args.source,hashes)
    publish(args.root,source,pins,args.mode,args.reviewed_sha,args.dry_run_receipt,args.approved)


if __name__ == "__main__":
    main()
