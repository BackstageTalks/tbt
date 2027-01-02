#!/usr/bin/env python3
"""Read-only Cito rolling Challenger boxscore comparison; no API, writer or dispatch.

CC BY 4.0 source: Cito / aidancoit9203, Hugging Face
atp-challenger-tennis-stats-dataset, revision 2a0dd113da323861e660efa4b14545b9836cfa64.
Only original counts, no ELO or inferred values from source percentages.
A unique exact context and score is NOT cross-provider native identity.
Outputs aggregates only, never import-ready rows.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
from pathlib import Path

from _bootstrap import ROOT
from review_tml_cc0_current_cdb_events import (
    canonical_round, corroborate_complete_set_score, norm,
)
from tbt.data.sackmann_stats import additions, source_score, source_statistics
from tbt.services.statistics_gapfill import MODEL_INPUT_FIELDS

REVISION = "2a0dd113da323861e660efa4b14545b9836cfa64"
SOURCE = "https://huggingface.co/datasets/aidancoit9203/atp-challenger-tennis-stats-dataset"
PINS = {
    "matches": ("challenger_matches_30d.csv", "e1ade5a460cb0f307da2a34a3a029260be37dd11df27778e74416b63cb84bbcf", 1061),
    "box": ("challenger_match_stats_30d.csv", "0e1a40bdec54c62a3b3181acb6c7fd8146e66ac383f1900e053a30ebc37d405c", 1041),
    "sets": ("challenger_match_sets_30d.csv", "0a0ae1ed4417825e9f5080bba2b8ce1a79e59a299efc115f905295f231efa109", 2447),
    "set_stats": ("challenger_set_stats_30d.csv", "4f3f95f6af1b6199a6c274fdc217ccb118419ee707c9e8220caaedf3158f118e", 6812),
}
FIRST, LAST = "2026-11-21", "2026-12-20"
CATEGORY = {"Challenger 50", "Challenger 75", "Challenger 125"}
RAW = {"ace":"ace", "df":"df", "svpt":"svpt", "1st_in":"1stIn",
       "1st_won":"1stWon", "2nd_won":"2ndWon", "sv_gms":"SvGms",
       "bp_saved":"bpSaved", "bp_faced":"bpFaced"}
CORE = set(MODEL_INPUT_FIELDS)


def rows(path, digest, count):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("Pinned source missing/oversized")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Pinned source digest mismatch")
    reader = csv.DictReader(io.StringIO(data.decode("utf-8"), newline=""))
    names = reader.fieldnames or []
    if not names or len(names) != len(set(names)):
        raise ValueError("Invalid CSV header")
    result = list(reader)
    if len(result) != count or any(None in r or None in r.values() for r in result):
        raise ValueError("Invalid source row accounting")
    return result


def bykey(seq, *fields):
    out = {}
    for row in seq:
        key = tuple(row[f] for f in fields)
        if not all(key) or key in out:
            raise ValueError("Duplicate/missing source key")
        out[key] = row
    return out


def integer(v):
    # Native CSV includes integral decimal tokens (22.0). Never round.
    if not isinstance(v, str) or not v or len(v) > 16:
        raise ValueError("missing source count")
    import re
    if not re.fullmatch(r"[0-9]+(?:\.0+)?", v):
        raise ValueError("invalid source count")
    n = Decimal(v)
    if not n.is_finite() or not 0 <= n <= 2000:
        raise ValueError("source count bounds")
    return int(n)


def source_box(m, b, tapes, totals):
    match_id = m["match_id"]
    date.fromisoformat(m["match_date"])
    if (not FIRST <= m["match_date"] <= LAST or m["outcome"] != "COMPLETED"
            or m["challenger_category"] not in CATEGORY or m["best_of"] != "3"
            or not m["winner_id"] or not m["loser_id"] or m["winner_id"] == m["loser_id"]
            or not norm(m["winner_name"]) or norm(m["winner_name"]) == norm(m["loser_name"])):
        raise ValueError("source context")
    if any(b.get(k) != m[k] for k in (
        "match_id","match_date","tournament_name","challenger_category","surface",
        "winner_id","winner_name","loser_id","loser_name")):
        raise ValueError("source box identity")
    raw = {"score": m["score_raw"], "best_of": "3"}
    score = source_score(raw)
    if score is None or integer(m["winner_sets_won"]) != sum(a>b for a,b in score) or integer(m["loser_sets_won"]) != sum(b>a for a,b in score):
        raise ValueError("source score")
    if set(tapes) != {str(i) for i in range(1,len(score)+1)}:
        raise ValueError("incomplete source tape")
    for i,pair in enumerate(score,1):
        t=tapes[str(i)]
        if (t["match_id"]!=match_id or t["match_date"]!=m["match_date"]
             or t["is_super_tiebreak"]!="False" or
             (integer(t["winner_games"]),integer(t["loser_games"]))!=pair):
            raise ValueError("source tape conflict")
    for side, name, idx in (("w","winner",0),("l","loser",1)):
        for native, mapped in RAW.items():
            raw[side+"_"+mapped] = str(integer(b[side+"_"+native]))
        t=totals[side]
        if any(t[k]!=v for k,v in {"match_id":match_id,"match_date":m["match_date"],"set_num":"0","side":side,
                                   "player_id":m[name+"_id"],"player_name":m[name+"_name"]}.items()):
            raise ValueError("source set0 identity")
        expected={"aces":"ace","double_faults":"df","service_points_played":"svpt",
                  "bp_saved":"bpSaved","bp_faced":"bpFaced"}
        if any(integer(t[k])!=int(raw[side+"_"+v]) for k,v in expected.items()):
            raise ValueError("source set0 counts disagree")
        if (integer(t["service_points_won"]) != int(raw[side+"_1stWon"])+int(raw[side+"_2ndWon"])
                or integer(t["games_won"]) != sum(p[idx] for p in score)):
            raise ValueError("source set0 totals disagree")
    # Validate every derived typed field using the shared registry.
    source_statistics(raw,winner_is_p1=True)
    return raw


def source_observations(root):
    data={key:rows(root/name,digest,count) for key,(name,digest,count) in PINS.items()}
    matches=bykey(data["matches"],"match_id")
    boxes=bykey(data["box"],"match_id")
    tapes=bykey(data["sets"],"match_id","set_num")
    totals=bykey(data["set_stats"],"match_id","set_num","side")
    if any(k[:1] not in matches for group in (boxes,tapes,totals) for k in group):
        raise ValueError("orphan source row")
    tape_index=defaultdict(dict)
    for (mid,num),r in tapes.items():
        tape_index[mid][num]=r
    counts=Counter(source_matches=len(matches),source_box_rows=len(boxes))
    out=[]
    # Retain all source names for uniqueness and native-name ambiguity
    # before rejecting individual source box candidates.
    assoc=defaultdict(set)
    reverse=defaultdict(set)
    all_pairs=Counter(key(m["match_date"],m["winner_name"],m["loser_name"]) for m in matches.values())
    for r in matches.values():
        for side in ("winner","loser"):
            n=norm(r[side+"_name"]); p=r[side+"_id"]
            assoc[n].add(p); reverse[p].add(n)
    for (mid,),m in matches.items():
        if (mid,) not in boxes:
            counts["held_missing_source_box"]+=1; continue
        pair=key(m["match_date"],m["winner_name"],m["loser_name"])
        if not pair or all_pairs[pair]!=1:
            counts["held_source_pair_date_collision"]+=1; continue
        if any(len(assoc[norm(m[s+"_name"])])!=1 or len(reverse[m[s+"_id"]])!=1 for s in ("winner","loser")):
            counts["held_source_name_ambiguity"]+=1; continue
        try:
            raw=source_box(m,boxes[(mid,)],tape_index[mid],
                {s:totals[(mid,"0",s)] for s in ("w","l")})
        except (ValueError,KeyError,InvalidOperation):
            counts["held_source_box_or_score_witness"]+=1; continue
        counts["source_box_set0_score_eligible"]+=1
        out.append((m,raw))
    return out,counts


def key(day,a,b):
    pair=tuple(sorted((norm(a),norm(b))))
    return (day,pair) if pair[0] and pair[0]!=pair[1] else None


def compare(observations, canonical):
    """Unique exact same-day names across all canonical tiers, then strict context.
    Reject collisions before tier/context filtering; never infer a native ID.
    """
    index=defaultdict(list)
    source_keys=Counter(key(m["match_date"],m["winner_name"],m["loser_name"]) for m,_ in observations)
    for c in canonical:
        index[key(c["scheduled_day"],c["player1_name"],c["player2_name"])].append(c)
    cnt=Counter(); held=[]; player_links=defaultdict(set); reverse=defaultdict(set)
    for m,raw in observations:
        k=key(m["match_date"],m["winner_name"],m["loser_name"])
        if not k or source_keys[k]!=1:
            cnt["held_source_pair_date_collision"]+=1; continue
        found=index[k]
        if len(found)!=1:
            cnt["held_no_unique_canonical_pair_date"]+=1; continue
        c=found[0]
        if c["_review_canonical_tier"]!="Challenger" or c["_review_eligible"] is not True or c["tour"]!="atp":
            cnt["held_canonical_tier_status_or_identity"]+=1;continue
        if (norm(m["tournament_name"])!=norm(c["tournament"])
                or canonical_round(m["round"])!=canonical_round(c["round_name"])
                or norm(m["surface"])!=norm(c["surface"])
                or c["best_of"]!=3):
            cnt["held_tournament_round_surface_or_format"]+=1;continue
        w_on_p1=norm(m["winner_name"])==norm(c["player1_name"])
        wid,lid=(str(c["player1_id"]),str(c["player2_id"])) if w_on_p1 else (str(c["player2_id"]),str(c["player1_id"]))
        if corroborate_complete_set_score(raw,c,wid,lid)!="exact_full_set_score_review_only":
            cnt["held_canonical_score_or_winner"]+=1;continue
        for sid,cid in ((m["winner_id"],wid),(m["loser_id"],lid)):
            player_links[sid].add(cid); reverse[cid].add(sid)
        held.append((m,raw,c,w_on_p1,wid,lid))
    cells=Counter()
    for m,raw,c,w_on_p1,wid,lid in held:
        if any(len(player_links[sid])!=1 or len(reverse[cid])!=1
               for sid,cid in ((m["winner_id"],wid),(m["loser_id"],lid))):
            cnt["held_provisional_player_crosswalk_collision"]+=1;continue
        old=c["stats_json"]
        if not isinstance(old,dict):
            cnt["held_malformed_canonical_stats"]+=1;continue
        try:
            add,conflicts=additions(old,source_statistics(raw,winner_is_p1=w_on_p1))
        except (ValueError,TypeError):
            cnt["held_invalid_typed_stats"]+=1;continue
        if conflicts:
            cnt["held_any_populated_conflict"]+=1;continue
        if any(old.get(field) is not None for field in add):
            raise ValueError("NULL-only review violated")
        cnt["exact_context_and_stats_review_matches"]+=1
        cnt["potential_null_cells_review_only"]+=len(add)
        cnt["potential_core_null_cells_review_only"]+=len(CORE & add.keys())
        cnt["matches_with_potential_core_nulls_review_only"]+=bool(CORE & add.keys())
        cells.update(CORE & add.keys())
    return dict(cnt),dict(cells)


def run(source, history, receipt, expected_manifest_sha):
    from cdb_coverage_inventory import checked_snapshot, COLUMNS, decode, dimensions, reason, register_identity
    import pyarrow.parquet as pq
    observations,counts=source_observations(source)
    pin,stamp,years=checked_snapshot(history,receipt)
    if pin!=expected_manifest_sha or "2026" not in years:
        raise ValueError("Current verified manifest required")
    seen=(set(),set()); canonical=[]
    for year,meta in sorted(years.items()):
        partition=pq.ParquetFile(history/meta["asset"])
        if partition.metadata.num_rows!=meta["rows"]:
            raise ValueError("Canonical row count mismatch")
        columns=list(COLUMNS) if year=="2026" else ["match_id","scheduled_at","provider_context_json"]
        for batch in partition.iter_batches(columns=columns,batch_size=2048):
            for row in batch.to_pylist():
                row["provider_context_json"]=decode(row["provider_context_json"])
                register_identity(row,year,seen)
                if year!="2026":
                    continue
                day=row["scheduled_at"].astimezone(timezone.utc).date().isoformat()
                if not FIRST<=day<=LAST:
                    continue
                row["scheduled_day"]=day
                row["stats_json"]=decode(row["stats_json"])
                if not isinstance(row["provider_context_json"],dict):
                    row["_review_canonical_tier"]="unknown"
                    row["_review_eligible"]=False
                else:
                    _,tier,discipline,_,_=dimensions(row)
                    row["_review_canonical_tier"]=tier
                    row["_review_eligible"]=reason(row,discipline)[0]=="eligible"
                canonical.append(row)
    if len(seen[0])!=sum(m["rows"] for m in years.values()):
        raise ValueError("Identity accounting mismatch")
    result,cells=compare(observations,canonical)
    if checked_snapshot(history,receipt)[0]!=pin:
        raise ValueError("Snapshot moved")
    return {"status":"READ_ONLY_REVIEW","source_url":SOURCE,"source_license":"CC BY 4.0",
            "source_revision":REVISION,"source_sha256":{k:v[1] for k,v in PINS.items()},
            "source_counts":dict(counts),"canonical_counts":result,
            "potential_core_null_fields_review_only":cells,"canonical_manifest_sha256":pin,
            "canonical_generated_utc":stamp,"canonical_identity_rows_checked":len(seen[0]),
            "canonical_date_scope_rows":len(canonical),"native_identity_attested":False,
            "verified_canonical_new_cells":0,"ready_for_cdb_write":0,
            "canonical_mutated":False,"provider_api_requests":0}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("source","history","receipt"):
        ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--expected-current-manifest-sha",required=True)
    a=ap.parse_args()
    print(json.dumps(run(a.source,a.history,a.receipt,a.expected_current_manifest_sha),sort_keys=True))


if __name__=="__main__":
    main()
