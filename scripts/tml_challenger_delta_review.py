#!/usr/bin/env python3
"""Read-only, exact-source TML Challenger 2022/23 delta review.

No provider request or writer. Run only on a fresh download_stable_cdb
snapshot, with independently verified existing ATP player links; even a
full-score match is not an independent provider event-ID witness.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import zipfile

from prepare_tml_atp_cdb import valid_tourney_season_start, verified_links
from review_tml_cc0_current_cdb_events import (
    read_jsonl, score_event_candidates, valid_candidate_edges, sha_file,
)
from tbt.data.sackmann_stats import additions, source_score, source_statistics

BUNDLE_SHA = "1bf903f7d65b298bb51d2b9e50aeebb691b6d9465274549d7c6e1f7c7fa5ac53"
MANIFEST_SHA = "5debd0e1d575510bfe3e63ea9674a2c76bf015ffa55681b9d272b108fc48595b"
PINS = {
    2022: ("1ad4d99d12a5ae6161191d531403f3c0667b62dd22d7320d4e1a88621f7639a8",
           "e67750b2972e8c3b45dc0fcd5e4094250bf8be5b259a8496ba2d25fb228acbf5", 406),
    2023: ("8e08e1fed13dda5e810aea75e03b4872b96829b165eb3309b96a7d2791d78e40",
           "f73e1b4942505df68218057c17b123792ca164d4e9e8b9fef5d5847e66f067b4", 431),
}
YEARS = tuple(PINS)
MAX_BUNDLE = 128 * 1024
MAX_MEMBER = 256 * 1024


def digest(b):
    return hashlib.sha256(b).hexdigest()


def strict_json(data):
    def pairs(items):
        result = {}
        for k, v in items:
            if k in result:
                raise ValueError("duplicate JSON key")
            result[k] = v
        return result
    return json.loads(data, object_pairs_hook=pairs, parse_constant=lambda _: (
        _ for _ in ()).throw(ValueError("nonfinite JSON")))


def observation(row, year, source_sha, delta_sha, index):
    w, l = row.get("winner_id"), row.get("loser_id")
    native = (row.get("tourney_id"), row.get("match_num"))
    if (row.get("tourney_level") != "C" or not all(native)
            or not str(native[1]).isdecimal() or not w or not l or w == l
            or not valid_tourney_season_start(row, year)
            or source_score(row) is None):
        raise ValueError("invalid pinned Challenger source context")
    # Use the same typed field registry as the existing safe historical intake.
    source_statistics(row, winner_is_p1=True)
    return {
        "schema": 1, "source_namespace": "tml_challenger_20270101",
        "source_native_event_key": list(native), "source_winner_id": w,
        "source_loser_id": l, "source_date": row["tourney_date"],
        "source_round": row["round"], "source_file": f"{year}_challenger.csv", "source_year":year,
        "source_sha256": source_sha, "delta_sha256": delta_sha,
        "raw_row_sha256": digest(json.dumps(row, sort_keys=True,
            ensure_ascii=False, separators=(",", ":")).encode()),
        "source_row": index, "source_row_kind": "pinned_delta_ordinal",
        "linkage_status": "SOURCE_UNLINKED_ORIGINAL_IDS_PRESENT", "tour": "atp",
        "canonical_match_id": None, "write_authorized": False,
        "import_ready": False, "raw_columns": row,
    }


def load_delta(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BUNDLE:
        raise ValueError("missing or oversized private delta")
    blob = path.read_bytes()
    if digest(blob) != BUNDLE_SHA:
        raise ValueError("private delta SHA mismatch")
    expected = {"manifest.json", *(f"atp-challenger-{y}.csv" for y in YEARS)}
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        members = archive.infolist()
        if ({m.filename for m in members} != expected or len(members) != len(expected)
                or any(m.is_dir() or m.flag_bits & 1 or m.file_size > MAX_MEMBER for m in members)):
            raise ValueError("invalid private delta members")
        raw_manifest = archive.read("manifest.json")
        if digest(raw_manifest) != MANIFEST_SHA:
            raise ValueError("private manifest SHA mismatch")
        manifest = strict_json(raw_manifest)
        if (manifest["candidate_rows"] != 837 or manifest["held_changed_valid"] != 11
                or manifest["canonical_write_authorized"] is not False):
            raise ValueError("unexpected private delta manifest")
        result = []
        seen_native, seen_context = set(), set()
        for year, (delta_sha, source_sha, count) in PINS.items():
            name = f"atp-challenger-{year}.csv"
            raw = archive.read(name)
            if digest(raw) != delta_sha:
                raise ValueError("private member SHA mismatch")
            entry = manifest["seasons"][str(year)]
            if (entry["delta_rows"],entry["delta_sha256"],entry["current_sha256"]) != (count,delta_sha,source_sha):
                raise ValueError("private member manifest mismatch")
            reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))
            header = reader.fieldnames or []
            if len(header) != len(set(header)):
                raise ValueError("duplicate CSV header")
            rows = list(reader)
            if len(rows) != count:
                raise ValueError("private member row count mismatch")
            for index, row in enumerate(rows,1):
                if None in row or any(v is None for v in row.values()):
                    raise ValueError("malformed pinned CSV")
                obs = observation(row,year,source_sha,delta_sha,index)
                native = tuple(obs["source_native_event_key"])
                context = tuple(row[k] for k in ("tourney_id","winner_id","loser_id","round","score"))
                if native in seen_native or context in seen_context:
                    raise ValueError("ambiguous pinned source context")
                seen_native.add(native); seen_context.add(context); result.append(obs)
    return result


def compare_review(observations, matches, links):
    """Reuse existing TML context review and typed NULL-only field comparator.

    A source coordinate is not canonical event identity. Provisional values
    remain review-only and are never emitted in an importer-ready form.
    """
    candidates, counters = score_event_candidates(observations, matches, links)
    counters = Counter(counters)
    originals = {tuple(r["source_native_event_key"]):r for r in observations}
    canonical = {r["match_id"]:r for r in matches}
    if len(canonical) != len(matches):
        raise ValueError("duplicate canonical IDs")
    private = []
    for c in candidates:
        row = canonical[c["candidate_canonical_match_id"]]
        source = originals[tuple(c["source_native_event_key"])]
        if (row.get("_review_canonical_tier") != "Challenger"
                or str(row.get("scheduled_day",""))[:4] != str(source["source_year"])):
            counters["held_canonical_tier_mismatch"] += 1
            continue
        if c.get("score_attested") is not True:
            counters["held_no_full_score"] += 1
            continue
        raw = source["raw_columns"]
        old = row["stats_json"]
        if not isinstance(old,dict):
            counters["held_malformed_canonical_stats"] += 1
            continue
        try:
            values=source_statistics(raw,winner_is_p1=c["current_canonical_winner_id"]==row["player1_id"])
            add, conflicts=additions(old,values)
        except (ValueError,TypeError):
            counters["held_invalid_typed_stats"] += 1
            continue
        if conflicts:
            counters["held_any_populated_conflict"] += 1
            continue
        # The existing helper's NULL-only policy is also checked explicitly.
        if any(old.get(k) is not None for k in add):
            raise ValueError("populated canonical cell in NULL-only review")
        counters["score_and_stats_review_matches"] += 1
        counters["typed_null_cells_review_only"] += len(add)
        if add:
            counters["matches_with_typed_nulls_review_only"] += 1
            # IDs/digests only in private output, no stat values. This cannot
            # be consumed by the existing import_ready writer.
            private.append({
                "source_namespace":source["source_namespace"],
                "source_native_event_key":source["source_native_event_key"],
                "source_sha256":source["source_sha256"],
                "delta_sha256":source["delta_sha256"],
                "raw_row_sha256":source["raw_row_sha256"],
                "candidate_canonical_match_id":row["match_id"],
                "provisional_null_field_names":sorted(add),
                "score_attested":True,
                "independent_event_id_attested":False,
                "write_authorized":False, "import_ready":False,
            })
    return private,dict(counters)


def current_rows(history, receipt, expected_current_manifest_sha):
    # All partitions participate in identity checks, even outside source scope.
    from cdb_coverage_inventory import checked_snapshot, COLUMNS, decode, dimensions, reason, register_identity
    import pyarrow.parquet as pq
    pin, stamp, years = checked_snapshot(history, receipt)
    if pin != expected_current_manifest_sha:
        raise ValueError("snapshot does not match independently read current manifest SHA")
    if not {str(y) for y in YEARS} <= years.keys():
        raise ValueError("missing canonical Challenger years")
    all_atp, matches, seen = [], [], (set(),set())
    counts = Counter()
    for year, meta in sorted(years.items()):
        partition=pq.ParquetFile(history/meta["asset"])
        if partition.metadata.num_rows!=meta["rows"]:
            raise ValueError("canonical row count mismatch")
        selected=int(year) in YEARS
        fields=(None if selected else ["match_id","scheduled_at","provider_context_json"])
        for batch in partition.iter_batches(columns=fields,batch_size=2048):
            for row in batch.to_pylist():
                row["provider_context_json"]=decode(row["provider_context_json"])
                register_identity(row,year,seen)
                counts["canonical_identity_rows_checked"] += 1
                if not selected or row.get("tour")!="atp":
                    continue
                counts["canonical_target_atp_rows"] += 1
                when=row.get("scheduled_at")
                if not isinstance(when,datetime) or when.utcoffset() is None:
                    raise ValueError("invalid canonical UTC date")
                row["scheduled_day"]=when.astimezone(timezone.utc).date().isoformat()
                all_atp.append({k:row.get(k) for k in ("player1_id","player2_id","player1_name","player2_name")})
                row["stats_json"]=decode(row["stats_json"])
                if not isinstance(row["provider_context_json"],dict):
                    counts["held_canonical_malformed_or_absent_context"]+=1
                    continue
                if not isinstance(row["stats_json"],dict):
                    counts["held_canonical_malformed_or_absent_stats"]+=1
                    continue
                _,tier,discipline,_,_=dimensions(row)
                state,why=reason(row,discipline)
                counts["canonical_tier_"+tier]+=1
                counts["canonical_eligibility_"+state+"_"+why]+=1
                # Preserve eligible/unclassified cross-tier controls before
                # context matching; never hide an ambiguity via tier filtering.
                if state=="eligible" or (state,why)==("unknown","unclassified"):
                    row["_review_canonical_tier"]=tier
                    matches.append(row)
    if len(seen[0])!=sum(v["rows"] for v in years.values()):
        raise ValueError("canonical inventory row accounting mismatch")
    return all_atp,matches,pin,stamp,dict(counts)


def run(bundle, history, receipt, crosswalk, crosswalk_sha, expected_current_manifest_sha, out):
    if out.resolve().is_relative_to(history.resolve()):
        raise ValueError("private review cannot write into canonical history")
    observations=load_delta(bundle)
    sha_file(crosswalk,crosswalk_sha)
    links, quality=verified_links(crosswalk,crosswalk_sha)
    names,matches,pin,stamp,canonical_counts=current_rows(history,receipt,expected_current_manifest_sha)
    current, recheck=valid_candidate_edges([],read_jsonl(crosswalk),[],names)
    normalized={}
    for sid,cid in links.items():
        key=sid.upper()
        if key in normalized and normalized[key]!=cid:
            raise ValueError("case-ambiguous verified ATP source IDs")
        normalized[key]=cid
    links={sid:cid for sid,cid in current.items() if normalized.get(sid)==cid}
    private,counts=compare_review(observations,matches,links)
    # Verify snapshot bytes remain unchanged at every boundary before output.
    from cdb_coverage_inventory import checked_snapshot
    if checked_snapshot(history,receipt)[0]!=pin:
        raise ValueError("canonical manifest moved during review")
    out.mkdir(mode=0o700,parents=False,exist_ok=False)
    target=out/"tml-challenger-review-private.jsonl"
    with target.open("x",encoding="utf-8") as f:
        target.chmod(0o600)
        for row in private:
            f.write(json.dumps(row,sort_keys=True,allow_nan=False)+"\n")
    report={"status":"READ_ONLY_TML_CHALLENGER_NULL_REVIEW","source_bundle_sha256":BUNDLE_SHA,
        "canonical_manifest_sha256":pin,"canonical_generated_utc":stamp,
        "verified_crosswalk_sha256":crosswalk_sha,
        "verified_links_current":len(links),"canonical_context_rows":len(matches),
        "canonical_scope_counts":canonical_counts,
        "source_observations":len(observations),"counts":counts,
        "private_review_sha256":digest(target.read_bytes()),"verified_canonical_new_cells":0,
        "ready_for_cdb_write":0,"canonical_mutated":False,"provider_api_requests":0}
    p=out/"report.json"
    with p.open("x",encoding="utf-8") as f:
        p.chmod(0o600);json.dump(report,f,sort_keys=True,indent=2)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("bundle","history","receipt","crosswalk","out"):
        parser.add_argument("--"+name,required=True,type=Path)
    parser.add_argument("--crosswalk-sha256",required=True)
    parser.add_argument("--expected-current-manifest-sha",required=True,
                        help="independently read CURRENT remote manifest SHA after stable download")
    args=parser.parse_args()
    print(json.dumps(run(args.bundle,args.history,args.receipt,args.crosswalk,args.crosswalk_sha256,args.expected_current_manifest_sha,args.out),sort_keys=True))


if __name__=="__main__":
    main()
