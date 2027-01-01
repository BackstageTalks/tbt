#!/usr/bin/env python3
"""Read-only, pinned TML historical delta review (2020–21, 2024–26).

This is a distinct source bundle from #2827 Challenger 2022–23. No provider
transport, writer, workflow or imported data. The core event/score and typed
NULL-only comparator is the same existing pure implementation used by #2827.
WTA is explicitly held until a separately verified WTA-native player registry
and event-link method exists. A metadata/full-score link never proves an
independent canonical event identity.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

from prepare_tml_atp_cdb import STATS, valid_tourney_season_start, verified_links
from review_tml_cc0_current_cdb_events import (
    canonical_round, read_jsonl, score_event_candidates, valid_candidate_edges, sha_file,
)
from tbt.data.sackmann_stats import additions, source_score, source_statistics
from tbt.services.statistics_gapfill import MODEL_INPUT_FIELDS

BUNDLE_SHA = "6af6e261fbf1c0508e36c18af8d2440dac5a83ca39c6a88cd74ae0e4c3fc9fb3"
MANIFEST_SHA = "8d31ba00e8cf37a0a5cb53fdb0e6547798d15e6b7bfc96613c4b20957f7b0199"
PINS = {
    "research-only/atp-2020.csv": ("3a32f2875638f67cbd326e562aaa182eb49fe3d6c76d4306354b8ecffe3b1650", "dcaffb1223ff41715b21ff031831007cb8700f93038c237e56f765c128223a76", 30),
    "research-only/atp-2021.csv": ("dc6c70c43c660aa69273d111764e02194ef6fa67f956e4f8b634b263f67d68ac", "8acace297dfebc484294d600be19a0fe76f24682f33c44fd6f584f8b5bdc4dae", 74),
    "research-only/atp-2024.csv": ("230dc10753f693b9ac705862a7cbd94409fdc25f857b6058aebb7b4a0c726bca", "c2e1c125d89c749088584cc22f83cc3dbb11dfb51e48294e16225699e5aab4a3", 7),
    "research-only/atp-2025.csv": ("28e2f72830c560f7c83dc5f1cae125925c77a9878cb7bc825898f059e958a00a", "a5d3e86ebe3108c928ab1d5a40f7b55f2d1dfd338c5d7f318874b217faa54d1d", 164),
    "research-only/atp-2026.csv": ("52cbae57000e986d0fa032ff2d430f747d751f2d59624e9d5fa0ea6ea3209c81", "c42e14a12ac1ee9667dcfe4722bde9e6cd28234cd6d1f13b3c314d01fd73c14d", 71),
    "research-only/atp-challenger-2020.csv": ("b52ec664ba7d51ca50112c494c93c93593a64e972f228ab90df490cbea72edd0", "c6a2b002b8b9733ee9e31351ae6fbc72738add5d1a52cda685b06b6cbedd4923", 79),
    "research-only/atp-challenger-2021.csv": ("b5d187cf4cee67e7ee5f1e0e7f8684db876a127c57180e0096ec460d434dccad", "76ab599188041c2aebec84ac2daa4f47417ad7911c99c01cabeec24ac942393f", 415),
    "research-only/atp-challenger-2024.csv": ("50f18db0c970f302d1fe9053bf2150a0ebbf2e2807c51c75e689286a23333e1b", "a9b87ec2ebc98e907e0908033835cc22db7c9c26c015a00dfb16beb155a9d327", 488),
    "research-only/atp-challenger-2025.csv": ("b6684ea6e3f0598e66ded8b4a41c62c64b128009864f8d01235653fc113261d7", "a89e525b21403a4b2219233b6857ae69ca6ee203fd6166657ee077ad4cad8eb2", 327),
    "research-only/atp-challenger-2026.csv": ("06cd7f78831e68a8cb4c786f9b3d91391132d5cfab95224f854e07e88ae6d7aa", "2bba9fc05da948e891081fa180283abc4a76c0cee5e72546f9e18e9206748d7e", 944),
    "research-only/atp-qualifying-2025.csv": ("95082273af13d4d47403757e08b6f103367644ac5ccf2e961ffd1f36a879c041", "bcba9fecdba4897dc06fda668e59550ff02ffe43095172253263189c90bee0b8", 1),
    "research-only/atp-qualifying-2026.csv": ("eaf2950871adf0696d6ea1252214db40568b8239994eb874849091a21f009cfb", "603ea2bdf1826e5dd3fdede52bd628a30b90d8f30c2e1b9623bc94ce559256b8", 2),
    "research-only/wta-2021.csv": ("5d617e97e8494f0adb67e875270aedf1e6fac89677ba79eb835924ef822c8131", "086cfe065bb55ad7537b13bde1e6ee8fc6400b5cc2ecb274dedab5d9f595543b", 84),
    "research-only/wta-2024.csv": ("d64dc8fef1fa7130f3fed34d27c8238b322078b22088aa609f59c084bc594633", "2f16e5e2b1f1cffedf20f12f736430e4ce1343f19d3b3e17de57e03ab9349d36", 48),
    "research-only/wta-2025.csv": ("8ddeacb83aecd67c56de25d5bfcf508f318b8df0cd5c7b23198d59debd40e910", "e3ee9de4686d147d3e62dab5bf104f272a530824ca31f8931634b4eb79fc840f", 13),
    "research-only/wta-2026.csv": ("172d294bd1e5d89083a8429a1b156834aaa56942dd1a804d809a8af955a2cee2", "1310fd0deac6f26cc122adca95285e3540bdf7df26546baa94b4183e5c8af780", 68),
}
YEARS = (2020, 2021, 2024, 2025, 2026)
MAX_BUNDLE = 256 * 1024
MAX_MEMBER = 1024 * 1024
SOURCE_ROWS = 2815
TARGET_ROWS = 2353
ATP_TARGET = 2287
WTA_TARGET = 66
TIER_HELD = 462
ATP_TIER = {
    "G": "ATP Grand Slam", "M": "Masters 1000", "1000": "Masters 1000",
    "500": "ATP 500", "250": "ATP 250",
}
ARTIFACT_TARGET_LEVELS = {"C","250","500","1000","125","G","M"}
QUAL_ROUNDS = {"q1", "q2", "q3"}
MAIN_ROUNDS = {"f", "sf", "qf", "r128", "r64", "r32", "r16", "rr"}
CORE = frozenset(MODEL_INPUT_FIELDS)
ID = re.compile(r"[A-Za-z0-9]+\Z")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def strict_json(data):
    def pairs(items):
        result = {}
        for k, v in items:
            if k in result:
                raise ValueError("duplicate manifest JSON key")
            result[k] = v
        return result
    return json.loads(data, object_pairs_hook=pairs, parse_constant=lambda _: (
        _ for _ in ()).throw(ValueError("nonfinite JSON")))


def family_and_year(path):
    match = re.fullmatch(r"research-only/(atp-challenger|atp-qualifying|atp|wta)-(2020|2021|2024|2025|2026)\.csv", path)
    if not match:
        raise ValueError("source outside immutable years/families")
    return match[1], int(match[2])


def classify(family, row):
    """Return exact ATP canonical tier or a hold. Never route WTA via ATP."""
    level = row["tourney_level"]
    if level not in ARTIFACT_TARGET_LEVELS:
        return None, "tier_unclassified"
    if family == "wta":
        return None, "wta_native_crosswalk_required"
    rnd = canonical_round(row["round"])
    if family == "atp-challenger":
        if level != "C":
            return None, "source_family_tier_conflict"
        return ("Challenger", None) if rnd in MAIN_ROUNDS | QUAL_ROUNDS else (None, "round_unverified")
    if family not in {"atp", "atp-qualifying"} or level not in ATP_TIER:
        return None, "source_family_tier_conflict"
    if family == "atp-qualifying" and rnd not in QUAL_ROUNDS:
        return None, "qualifying_round_unverified"
    if family == "atp" and rnd in QUAL_ROUNDS:
        return None, "main_draw_qualifying_conflict"
    if family == "atp" and rnd not in MAIN_ROUNDS:
        return None, "round_unverified"
    return ATP_TIER[level], None


def source_observation(row, member, source_sha, delta_sha, index):
    family, year = family_and_year(member)
    w, l = row.get("winner_id"), row.get("loser_id")
    native = (row.get("tourney_id"), row.get("match_num"))
    scope_hold = row.get("source_scope_hold")
    expected = ("UNCLASSIFIED_TIER_HOLD" if row.get("tourney_level") not in ARTIFACT_TARGET_LEVELS
                else "WTA_CROSSWALK_HOLD" if family == "wta" else "UNLINKED_EVENT_HOLD")
    if (scope_hold != expected or row.get("source_delta_class") not in
            {"new_composite", "newly_filled_counts"} or not all(native)
            or not str(native[1]).isascii() or not str(native[1]).isdecimal()
            or not all(isinstance(v, str) and ID.fullmatch(v) for v in (w,l))
            or w == l or not valid_tourney_season_start(row, year)
            or not all(isinstance(row.get(k),str) and row[k].strip() for k in
                       ("round","tourney_name","score","winner_name","loser_name"))):
        raise ValueError("invalid pinned source context")
    raw = {k:v for k,v in row.items() if k not in ("source_scope_hold","source_delta_class")}
    tier, hold = classify(family, raw)
    # Pinned source audit admitted only original complete numeric boxscores.
    # Typed ingestion review is intentionally stricter than public source QA;
    # overlong/invalid stats or nonconventional full set tapes stay held.
    if not hold:
        if not isinstance(raw.get("surface"),str) or not raw["surface"].strip():
            hold = "missing_source_surface"
        elif source_score(raw) is None:
            hold = "unsupported_full_score"
        elif not all(isinstance(raw.get(k),str) and raw[k].isascii() and raw[k].isdecimal() for k in STATS):
            hold = "incomplete_native_boxscore"
        else:
            try:
                source_statistics(raw, winner_is_p1=True)
            except (TypeError, ValueError):
                hold = "invalid_typed_boxscore"
    identity = tuple(raw[k] for k in ("tourney_id","winner_id","loser_id","round","score"))
    return {
        "schema": 1, "source_namespace": "tml_broad_20270101:" + family,
        "source_native_event_key": list(native), "source_winner_id": w,
        "source_loser_id": l, "source_date": raw["tourney_date"],
        "source_round": raw["round"], "source_file": member,
        "source_sha256": source_sha, "delta_sha256": delta_sha,
        "raw_row_sha256": digest(json.dumps(raw,sort_keys=True,ensure_ascii=False,
            separators=(",",":")).encode()), "source_row": index,
        "source_row_kind": "pinned_delta_ordinal", "source_year": year,
        "source_family": family, "expected_canonical_tier": tier, "hold": hold,
        "source_tier_raw": raw["tourney_level"], "source_composite": identity,
        "linkage_status": "SOURCE_UNLINKED_ORIGINAL_IDS_PRESENT",
        "tour": "wta" if family == "wta" else "atp",
        "canonical_match_id": None, "write_authorized": False, "import_ready": False,
        "raw_columns": raw,
    }


def load_delta(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BUNDLE:
        raise ValueError("missing or oversized private source delta")
    blob = path.read_bytes()
    if digest(blob) != BUNDLE_SHA:
        raise ValueError("private source bundle SHA mismatch")
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        members = archive.infolist()
        expected = {"manifest.json", *PINS}
        if ({m.filename for m in members} != expected or len(members) != len(expected)
                or any(m.is_dir() or m.flag_bits & 1 or m.file_size > MAX_MEMBER for m in members)):
            raise ValueError("invalid private delta members")
        raw_manifest = archive.read("manifest.json")
        if digest(raw_manifest) != MANIFEST_SHA:
            raise ValueError("private source manifest SHA mismatch")
        manifest = strict_json(raw_manifest)
        if (manifest["retained_private_candidate_rows"] != SOURCE_ROWS
                or manifest["prior_source_candidate_rows"] != SOURCE_ROWS
                or manifest["held_cross_family_or_year_ambiguity"] != 0
                or manifest["coverage_years"] != list(YEARS)
                or manifest["canonical_write_authorized"] is not False
                or manifest["canonical_verified_new_cells"] is not None
                or set(manifest["files"]) != set(PINS)):
            raise ValueError("unexpected private delta manifest")
        rows = []
        for name,(delta_sha,source_sha,n) in sorted(PINS.items()):
            raw = archive.read(name)
            item = manifest["files"][name]
            if (digest(raw) != delta_sha or (item["delta_sha256"],item["source_current_sha256"],
                    item["delta_rows"]) != (delta_sha,source_sha,n)):
                raise ValueError("private delta member SHA/manifest mismatch")
            reader = csv.DictReader(io.StringIO(raw.decode("utf-8"),newline=""))
            header = reader.fieldnames or []
            if len(header) != len(set(header)):
                raise ValueError("duplicate source CSV header")
            entries = list(reader)
            if len(entries) != n:
                raise ValueError("private delta member row count mismatch")
            for i,row in enumerate(entries,1):
                if None in row or any(v is None for v in row.values()):
                    raise ValueError("malformed pinned CSV")
                rows.append(source_observation(row,name,source_sha,delta_sha,i))
    if len(rows) != SOURCE_ROWS:
        raise ValueError("private source total row mismatch")
    return select_observations(rows)


def select_observations(rows):
    counts = Counter()
    native=Counter((r["tour"],tuple(r["source_native_event_key"])) for r in rows)
    semantic=Counter((r["tour"],tuple(r["source_composite"])) for r in rows)
    selected=[]
    for row in rows:
        counts["input_rows"] += 1
        counts["family_" + row["source_family"]] += 1
        if row["source_tier_raw"] not in ARTIFACT_TARGET_LEVELS:
            counts["source_tier_held"] += 1
        else:
            counts["source_target_rows"] += 1
            counts["source_target_"+row["tour"]] += 1
        why=row["hold"]
        if native[(row["tour"],tuple(row["source_native_event_key"]))]>1 or semantic[(row["tour"],tuple(row["source_composite"]))]>1:
            why="duplicate_native_or_composite_context"
        if why:
            counts["held_"+why] += 1
        else:
            if row["tour"] != "atp" or row["expected_canonical_tier"] is None:
                raise ValueError("unscoped source observation")
            selected.append(row)
    if (counts["input_rows"] != SOURCE_ROWS or counts["source_target_rows"] != TARGET_ROWS
            or counts["source_tier_held"]!=TIER_HELD or counts["source_target_atp"]!=ATP_TARGET
            or counts["source_target_wta"]!=WTA_TARGET
            or len(selected)+sum(v for k,v in counts.items() if k.startswith("held_"))!=SOURCE_ROWS):
        raise ValueError("source scope accounting mismatch")
    counts["atp_typed_review_rows"]=len(selected)
    return selected,dict(counts)


def current_rows(history,receipt,expected_current_manifest_sha):
    from cdb_coverage_inventory import checked_snapshot, decode, dimensions, reason, register_identity
    import pyarrow.parquet as pq
    pin,stamp,years=checked_snapshot(history,receipt)
    if pin != expected_current_manifest_sha:
        raise ValueError("fresh canonical snapshot pin mismatch")
    if not {str(y) for y in YEARS} <= years.keys():
        raise ValueError("missing targeted canonical years")
    all_atp,matches=[],[]
    seen=(set(),set())
    for y,meta in sorted(years.items()):
        p=pq.ParquetFile(history/meta["asset"])
        if p.metadata.num_rows!=meta["rows"]:
            raise ValueError("canonical partition row count mismatch")
        for batch in p.iter_batches(columns=None if int(y) in YEARS else
                    ["match_id","scheduled_at","provider_context_json"],batch_size=2048):
            for row in batch.to_pylist():
                row["provider_context_json"]=decode(row["provider_context_json"])
                register_identity(row,y,seen)
                if int(y) not in YEARS or row.get("tour")!="atp":
                    continue
                when=row.get("scheduled_at")
                if not isinstance(when,datetime) or when.utcoffset() is None:
                    raise ValueError("invalid canonical UTC date")
                row["scheduled_day"]=when.astimezone(timezone.utc).date().isoformat()
                all_atp.append({k:row.get(k) for k in ("player1_id","player2_id","player1_name","player2_name")})
                row["stats_json"]=decode(row["stats_json"])
                if not isinstance(row["provider_context_json"],dict) or not isinstance(row["stats_json"],dict):
                    continue
                _,tier,discipline,_,_=dimensions(row)
                # Retain ALL eligible ATP tiers as comparison controls so we
                # cannot hide a cross-tier ambiguity by prefiltering to target.
                classification=reason(row,discipline)
                if classification[0]=="eligible" or classification==("unknown","unclassified"):
                    row["_review_canonical_tier"]=tier
                    matches.append(row)
    if len(seen[0])!=sum(x["rows"] for x in years.values()):
        raise ValueError("canonical inventory row accounting mismatch")
    return all_atp,matches,pin,stamp


def compare_review(observations,matches,links):
    # Existing #2827 uses these same guarded pure helpers rather than a writer.
    candidates, raw_counts=score_event_candidates(observations,matches,links)
    counts=Counter({"pre_scope_"+k:v for k,v in raw_counts.items()})
    originals={(r["source_namespace"],tuple(r["source_native_event_key"])):r for r in observations}
    canonical={r["match_id"]:r for r in matches}
    if len(canonical)!=len(matches) or len(originals)!=len(observations):
        raise ValueError("duplicate review identities")
    private=[];per_cohort=defaultdict(Counter)
    for c in candidates:
        source=originals[(c["source_namespace"],tuple(c["source_native_event_key"]))]
        row=canonical[c["candidate_canonical_match_id"]]
        cohort=per_cohort[(str(source["source_year"]),source["source_family"])]
        if (row.get("_review_canonical_tier")!=source["expected_canonical_tier"]
                or str(row.get("tour"))!="atp"
                or str(row.get("scheduled_day",""))[:4]!=str(source["source_year"])):
            counts["held_canonical_tier_mismatch"]+=1
            cohort["held_canonical_tier_mismatch"]+=1
            continue
        if c.get("score_attested") is not True:
            counts["held_no_full_score"]+=1
            cohort["held_no_full_score"]+=1
            continue
        try:
            values=source_statistics(source["raw_columns"],winner_is_p1=c["current_canonical_winner_id"]==row["player1_id"])
            add,conflicts=additions(row["stats_json"],values)
        except (ValueError,TypeError):
            counts["held_invalid_typed_stats"]+=1
            cohort["held_invalid_typed_stats"]+=1
            continue
        if conflicts:
            counts["held_any_populated_conflict"]+=1
            cohort["held_any_populated_conflict"]+=1
            continue
        if any(row["stats_json"].get(k) is not None for k in add):
            raise ValueError("populated canonical cell in NULL-only review")
        core=set(add)&CORE
        counts["score_and_typed_review_matches"]+=1
        cohort["score_and_typed_review_matches"]+=1
        counts["typed_null_cells_review_only"]+=len(add)
        counts["core_null_cells_review_only"]+=len(core)
        cohort["typed_null_cells_review_only"]+=len(add)
        cohort["core_null_cells_review_only"]+=len(core)
        for field in sorted(core):
            counts["core_null_field_"+field]+=1
            cohort["core_null_field_"+field]+=1
        if add:
            private.append({"source_namespace":source["source_namespace"],
                "source_native_event_key":source["source_native_event_key"],
                "source_sha256":source["source_sha256"],"delta_sha256":source["delta_sha256"],
                "raw_row_sha256":source["raw_row_sha256"],
                "candidate_canonical_match_id":row["match_id"],
                "canonical_tier":row["_review_canonical_tier"],
                "provisional_null_field_names":sorted(add),
                "provisional_core_null_field_names":sorted(core),
                "score_attested":True,"independent_event_id_attested":False,
                "write_authorized":False,"import_ready":False})
    # Subset totals are provisional, never claim a canonical gain.
    return private,dict(counts),{f"{y}:{f}":dict(c) for (y,f),c in sorted(per_cohort.items())}


def run(bundle,history,receipt,crosswalk,crosswalk_sha,expected_current_manifest_sha,out):
    if (out.resolve().is_relative_to(history.resolve())
            or out.resolve() in (p.resolve() for p in (receipt,crosswalk,bundle))):
        raise ValueError("review output cannot enter canonical/input paths")
    sources,scope=load_delta(bundle)
    sha_file(crosswalk,crosswalk_sha)
    links,quality=verified_links(crosswalk,crosswalk_sha)
    names,matches,pin,stamp=current_rows(history,receipt,expected_current_manifest_sha)
    current,recheck=valid_candidate_edges([],read_jsonl(crosswalk),[],names)
    normalized={}
    for sid,cid in links.items():
        key=sid.upper()
        if key in normalized and normalized[key]!=cid:
            raise ValueError("case-ambiguous verified ATP source IDs")
        normalized[key]=cid
    links={sid:cid for sid,cid in current.items() if normalized.get(sid)==cid}
    private,counts,cohorts=compare_review(sources,matches,links)
    from cdb_coverage_inventory import checked_snapshot
    if checked_snapshot(history,receipt)[0]!=pin:
        raise ValueError("canonical manifest moved during review")
    sha_file(crosswalk,crosswalk_sha)
    if digest(bundle.read_bytes())!=BUNDLE_SHA:
        raise ValueError("private source bundle changed during review")
    out.mkdir(mode=0o700,parents=False,exist_ok=False)
    target=out/"tml-broad-review-private.jsonl"
    with target.open("x",encoding="utf-8") as f:
        target.chmod(0o600)
        for row in private:
            f.write(json.dumps(row,sort_keys=True,allow_nan=False)+"\n")
    report={"status":"READ_ONLY_TML_BROAD_NULL_REVIEW","source_bundle_sha256":BUNDLE_SHA,
        "source_manifest_sha256":MANIFEST_SHA,"canonical_manifest_sha256":pin,
        "canonical_generated_utc":stamp,"verified_crosswalk_sha256":crosswalk_sha,
        "source_scope":scope,"verified_atp_links_current":len(links),
        "canonical_atp_rows_reviewed":len(matches),"counts":counts,"cohorts":cohorts,
        "private_review_sha256":digest(target.read_bytes()),"verified_canonical_new_cells":0,
        "ready_for_cdb_write":0,"canonical_mutated":False,"provider_api_requests":0,
        "model_trained":False,"wta_policy":"held until independently verified WTA-native crosswalk"}
    p=out/"report.json"
    with p.open("x",encoding="utf-8") as f:
        p.chmod(0o600);json.dump(report,f,sort_keys=True,allow_nan=False,indent=2)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("bundle","history","receipt","crosswalk","out"):
        parser.add_argument("--"+name,required=True,type=Path)
    parser.add_argument("--crosswalk-sha256",required=True)
    parser.add_argument("--expected-current-manifest-sha",required=True)
    parser.add_argument("--confirm-read-only",action="store_true")
    args=parser.parse_args()
    if not args.confirm_read_only:
        parser.error("Explicit read-only confirmation required")
    print(json.dumps(run(args.bundle,args.history,args.receipt,args.crosswalk,args.crosswalk_sha256,
        args.expected_current_manifest_sha,args.out),sort_keys=True))


if __name__=="__main__":
    main()
