#!/usr/bin/env python3
"""Read-only TEN prediction-input source coverage (not an accuracy backtest).

Pin both the actual serving champion and canonical snapshot. Report historical
source-field evidence and fitted feature mask separately; never equate a filled
provider field, fallback, or a historical row with a publishable prediction.
No provider transport, model training, predictions, workflow or canonical writes.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
from pathlib import Path

import _bootstrap  # noqa: F401
import pyarrow.parquet as pq

from cdb_coverage_inventory import (checked_snapshot, check_counts, column_valid, decode,
    dimensions, positive_provider_aliases, reason, register_identity, stat_valid)
from tbt.match_format import exact_best_of_from_score_stats, provider_best_of_from_context
from tbt.services.cdb_fill_fields import TOLERANCE

YEARS = tuple(str(y) for y in range(2020, 2027))
SERVING_SHA = "fa4f0d0758804b133b04b4c0a791b0b7a224a70970de838a2accbc35ccac7c5b"
SERVING_VERSION = "v7.2.3-v201-20261223T014825921034Z"
TIERS = {"ATP Grand Slam", "Masters 1000", "ATP 500", "ATP 250", "ATP Tour (historical)",
         "WTA Grand Slam", "WTA 1000", "WTA 500", "WTA 250", "WTA 125", "WTA International",
         "WTA Premier", "WTA Premier Mandatory", "WTA Premier 5", "Challenger"}
SIDES = ("p1","p2")
DIRECT = tuple(f"{p}_{k}_points_won" for p in SIDES for k in ("service","return"))
WEIGHTS = tuple(f"{p}_{k}_points_total" for p in SIDES for k in ("service","return"))
FALLBACK = tuple(f"{p}_{k}" for p in SIDES for k in
                 ("first_serve_win","second_serve_win","ace_rate","break_points_won"))
ACE = tuple(f"{p}_aces" for p in SIDES)
DF = tuple(f"{p}_double_faults" for p in SIDES)
SCORE = ("total_sets","total_games","deciding_set",*(f"{p}_{k}" for p in SIDES for k in
         ("sets_won","first_set_won","second_set_won")))
META = ("surface","tournament","round_name","best_of","indoor","player1_rank","player2_rank")
FIELDS = DIRECT + WEIGHTS + FALLBACK + ACE + DF + SCORE
FAMILIES = ("direct_serve_return_both","serve_return_with_legacy_fallback_both",
            "direct_positive_weighted_serve_return_both", "direct_count_corroborated_serve_return_both",
            "surface_known",
            "tournament_round_format_known","score_workload","score_full_flags",
            "raw_cdb_rank_both","ace_pair","df_pair","sets_games_score_format",
            "native_provider_event_pair")


def inspect_pinned_champion(path):
    from review_tml_cc0_current_cdb_events import sha_file
    from inspect_champion_inputs import inspect
    from tbt.models.artifact import load_model
    sha_file(path,SERVING_SHA)
    model = load_model(str(path))
    report = inspect(model)
    if report["model_version"] != SERVING_VERSION:
        raise ValueError("Unexpected serving version")
    inputs=report["inputs"]
    if len({r["feature"] for r in inputs})!=len(inputs):
        raise ValueError("Duplicate fitted feature schema")
    learned={r["feature"] for r in inputs if r["learned_linear_or_boost_effect"]}
    quality={n for n in learned if "serve_quality" in n or "return_quality" in n or "stats_known_both" in n}
    workload={n for n in learned if ("sets_" in n or "games_" in n or "score_workload" in n
                  or n.startswith(("deciding_set_","lost_set1_","closing_")))}
    return {"source_family_feature_links":{
                "direct_or_fallback_quality":sorted(quality),
                "point_weighted_quality":sorted(quality) if model.metadata.get("point_weighted_quality") else [],
                "score_workload_and_set_flags":sorted(workload),
                "surface_context":sorted(n for n in learned if "surface" in n),
                "rank_raw_plus_verified_sidecar":sorted(n for n in learned if "rank" in n)},
            "artifact_sha256":SERVING_SHA,"model_version":report["model_version"],
            "fitted_input_names":[r["feature"] for r in inputs],
            "masked":[r["feature"] for r in inputs if r["masked"]],
            "learned_linear_or_boost_effect":[r["feature"] for r in inputs
                                            if r["learned_linear_or_boost_effect"]],
            "constant_training_features":[r["feature"] for r in inputs if r["constant_during_training"]],
            "elo_blend_weight":report["elo_weight"],
            "independent_direct_rates":bool(model.metadata.get("independent_direct_rates",False)),
            "independent_serve_return":bool(model.metadata.get("independent_serve_return",False)),
            "point_weighted_quality":bool(model.metadata.get("point_weighted_quality",False)),
            "archive_or_derived_presence_not_actual_prematch_depth":True}


def native_pair(row):
    ctx=row["provider_context_json"] or {}
    events=positive_provider_aliases(ctx)
    marker=ctx.get("_tbt_event_identity")
    return (len(events)==1 and isinstance(marker,dict)
            and str(marker.get("event_id")) in events and marker.get("status")=="finished"
            and {str(marker.get("home")),str(marker.get("away"))}
                == {str(row["player1_id"]),str(row["player2_id"])})


def historical_evidence(row, champion):
    """Strictly valid observed values, no estimates or future inference."""
    stats=row["stats_json"] or {}
    invalid,uncertain,undefined=check_counts(stats)
    # Legacy rates and weights can coexist without exact count pairs. Keep
    # their internally consistent presence separate from count corroboration.
    # A contradictory raw observation must not count as strict evidence.
    count_pairs={}
    for p in SIDES:
        for kind in ("service","return"):
            stem=f"{p}_{kind}_points"
            rate=stem+"_won"; weight=stem+"_total"
            n=stem+"_won_n"; d=stem+"_total_n"
            w,t=stats.get(n),stats.get(d)
            legacy=stats.get(weight); r=stats.get(rate)
            denominator=t if t is not None else legacy
            if (w is not None and not stat_valid(n,w)
                    or t is not None and not stat_valid(d,t)):
                uncertain.add(rate)
            elif w is not None and denominator is not None:
                if (not stat_valid(weight,denominator) or w>denominator
                        or (denominator>0 and r is not None
                            and (not stat_valid(rate,r)
                                 or abs(r-w/denominator)>TOLERANCE+1e-12))):
                    uncertain.add(rate)
                elif denominator>0 and t is not None and rate not in uncertain:
                    count_pairs[rate]=(w,t)
    for p,q in (("p1","p2"),("p2","p1")):
        a=f"{p}_service_points"; b=f"{q}_return_points"
        ar,br=a+"_won",b+"_won"
        x,y=stats.get(ar),stats.get(br)
        ax=stats.get(a+"_total_n",stats.get(a+"_total"))
        by=stats.get(b+"_total_n",stats.get(b+"_total"))
        if ax is None:ax=stats.get(a+"_total")
        if by is None:by=stats.get(b+"_total")
        aw,bw=stats.get(a+"_won_n"),stats.get(b+"_won_n")
        conflict=(stat_valid(ar,x) and stat_valid(br,y)
                  and abs(x+y-1)>2*TOLERANCE+1e-12)
        if ax is not None and by is not None:
            if (not stat_valid(a+"_total",ax) or not stat_valid(b+"_total",by) or ax!=by):
                conflict=True
            elif (aw is not None and bw is not None and stat_valid(a+"_won_n",aw)
                  and stat_valid(b+"_won_n",bw) and aw+bw!=ax):
                conflict=True
        if conflict:
            uncertain.update((ar,br))
    def good(k):
        val=stats.get(k)
        if k in invalid or k in uncertain or k in undefined or not stat_valid(k,val):
            return False
        return k not in WEIGHTS or 0 < val <= 3000
    cells={k:("valid" if good(k) else "unknown" if k in uncertain else
              "undefined" if k in undefined else "missing" if stats.get(k) is None else "invalid")
           for k in FIELDS}
    def observed(k):
        return cells[k]=="valid"
    def effective(side):
        srv=f"{side}_service_points_won"; ret=f"{side}_return_points_won"
        if observed(srv) and observed(ret):
            return True
        first=any(observed(f"{side}_{k}") for k in ("first_serve_win","second_serve_win","ace_rate"))
        second=observed(ret) or observed(f"{side}_break_points_won")
        if champion["independent_direct_rates"]:
            first=first or observed(srv)
        return first and second
    meta={k:("missing" if row.get(k) is None else "valid" if column_valid(k,row[k],row)
              else "invalid") for k in META}
    def known(k):
        return meta[k]=="valid"
    try:
        best,_=exact_best_of_from_score_stats(stats)
        provider_best=provider_best_of_from_context(row["provider_context_json"] or {})
    except (ValueError,TypeError):
        best=provider_best=None
    winner_side=("p1" if row.get("winner_id")==row.get("player1_id") else
                 "p2" if row.get("winner_id")==row.get("player2_id") else None)
    loser_side="p2" if winner_side=="p1" else "p1"
    raw_best=row.get("best_of")
    if raw_best is not None and best in {3,5} and raw_best!=best:
        meta["best_of"]="invalid"
    score_eligible=(all(observed(k) for k in ("total_sets","total_games","p1_sets_won","p2_sets_won"))
                    and best in {3,5} and winner_side is not None
                    and best//2+1<=stats["total_sets"]<=best and stats["total_games"]>=12
                    and stats[f"{winner_side}_sets_won"]==best//2+1
                    and stats[f"{loser_side}_sets_won"]<best//2+1
                    and stats["p1_sets_won"]+stats["p2_sets_won"]==stats["total_sets"]
                    and (raw_best is None or (known("best_of") and raw_best==best))
                    and (provider_best not in {3,5} or provider_best==best))
    families={
        "direct_serve_return_both":all(observed(k) for k in DIRECT),
        "serve_return_with_legacy_fallback_both":all(effective(p) for p in SIDES),
        "direct_positive_weighted_serve_return_both":all(observed(k) for k in DIRECT+WEIGHTS),
        "direct_count_corroborated_serve_return_both":all(observed(k) and k in count_pairs for k in DIRECT),
        "surface_known":known("surface"),
        "tournament_round_format_known":all(known(k) for k in ("tournament","round_name","best_of")),
        "score_workload":observed("total_sets") and observed("total_games"),
        "score_full_flags":all(observed(k) for k in SCORE),
        "raw_cdb_rank_both":known("player1_rank") and known("player2_rank"),
        "ace_pair":all(observed(k) for k in ACE),"df_pair":all(observed(k) for k in DF),
        "sets_games_score_format":bool(score_eligible),
        "native_provider_event_pair":bool(native_pair(row)),
    }
    return cells,meta,families


class Cohort:
    def __init__(self):
        self.rows=0
        self.states=Counter()
        self.reasons=Counter()
        self.fields=defaultdict(Counter)
        self.meta=defaultdict(Counter)
        self.families=Counter()
    def add(self,row,discipline,champion):
        self.rows+=1
        state,why=reason(row,discipline)
        self.states[state]+=1
        self.reasons[why]+=1
        if state!="eligible":
            return
        cells,meta,families=historical_evidence(row,champion)
        for k,v in cells.items():self.fields[k][v]+=1
        for k,v in meta.items():self.meta[k][v]+=1
        for k,v in families.items():self.families[k]+=int(v)
    def merge(self,other):
        self.rows+=other.rows
        self.states.update(other.states);self.reasons.update(other.reasons)
        self.families.update(other.families)
        for k,v in other.fields.items():self.fields[k].update(v)
        for k,v in other.meta.items():self.meta[k].update(v)
    def result(self):
        n=self.states["eligible"]
        def field_result(table,keys):
            out={}
            for k in keys:
                counts=table[k]
                if sum(counts.values())!=n:
                    raise ValueError("Field denominator mismatch")
                out[k]={"eligible_finished_singles":n,**dict(counts),
                        "valid_pct":round(100*counts["valid"]/n,5) if n else None}
            return out
        if sum(self.states.values())!=self.rows:
            raise ValueError("Scope denominator mismatch")
        return {"source_rows":self.rows,"states":dict(self.states),"reasons":dict(self.reasons),
            "fields":field_result(self.fields,FIELDS),"raw_metadata":field_result(self.meta,META),
            "source_families":{k:{"n":n,"observed":self.families[k],
              "observed_pct":round(100*self.families[k]/n,5) if n else None} for k in FAMILIES}}


def audit(history,receipt,model_path,expected_snapshot):
    from review_tml_cc0_current_cdb_events import sha_file
    champion=inspect_pinned_champion(model_path)
    pin,stamp,years=checked_snapshot(history,receipt)
    if pin!=expected_snapshot or not set(YEARS)<=years.keys():
        raise ValueError("Expected complete canonical snapshot mismatch")
    seen=(set(),set());groups=defaultdict(Cohort);scope={y:Counter() for y in YEARS}
    for y,meta in sorted(years.items()):
        p=pq.ParquetFile(history/meta["asset"])
        if p.metadata.num_rows!=meta["rows"]:
            raise ValueError("Partition row count mismatch")
        for batch in p.iter_batches(columns=None if y in YEARS else
                    ["match_id","scheduled_at","provider_context_json"],batch_size=2048):
            for row in batch.to_pylist():
                row["provider_context_json"]=decode(row["provider_context_json"])
                register_identity(row,y,seen)
                if y not in YEARS:continue
                scope[y]["scanned"]+=1
                row["stats_json"]=decode(row["stats_json"])
                if row["provider_context_json"] is False or row["stats_json"] is False:
                    scope[y]["held_malformed"]+=1;continue
                tour,tier,discipline,*_=dimensions(row)
                if tier=="unclassified" or tour=="unknown":
                    scope[y]["held_unclassified"]+=1
                elif tier in {"ITF-M","ITF-W"}:
                    scope[y]["excluded_itf"]+=1
                elif tier=="doubles":
                    scope[y]["excluded_doubles"]+=1
                elif tier not in TIERS:
                    scope[y]["excluded_other_tier"]+=1
                else:
                    scope[y]["classified_target"]+=1
                    groups[(y,tour,tier)].add(row,discipline,champion)
    if (len(seen[0])!=sum(x["rows"] for x in years.values())
            or checked_snapshot(history,receipt)!=(pin,stamp,years)):
        raise ValueError("Canonical snapshot changed or incomplete")
    sha_file(model_path,SERVING_SHA)
    for y in YEARS:
        if (scope[y]["scanned"]!=years[y]["rows"]
                or sum(v for k,v in scope[y].items() if k!="scanned")!=scope[y]["scanned"]
                or sum(c.rows for key,c in groups.items() if key[0]==y)!=scope[y]["classified_target"]):
            raise ValueError("Historical row accounting mismatch")
    annual={y:Cohort() for y in YEARS}
    for (y,_,_),cohort in groups.items():annual[y].merge(cohort)
    return {"schema":1,"canonical_manifest_sha256":pin,"data_as_of_utc":stamp,
            "champion_fitted_mask":champion,"historical_years":list(YEARS),
            "scope":{y:dict(c) for y,c in scope.items()},
            "cohorts":{":".join(k):v.result() for k,v in sorted(groups.items())},
            "year_totals":{y:c.result() for y,c in annual.items()},
            "live_2027":{"status":"NOT_MEASURED_BY_HISTORICAL_AUDIT",
                "existing_consumer":"prediction_quality.coverage retained PREMATCH state; persisted feed/ledger market audit",
                "odds":"separate publication/market eligibility, not winner-champion input"},
            "limitations":["Strict finished singles denominator; source corpus coverage not completeness versus external fixture universe.",
                "Raw CDB ratings/ranks/metadata are not point-in-time sidecar or effective feature-state availability.",
                "Direct weighted presence requires reciprocal rate/total consistency, not exact counts; count-corroborated is separately reported.",
                "ACE/DF and sets/games source observations are specialist inputs, not winner-model requirements.",
                "Native provider event claim aids ingestion/settlement, not a requirement for archived Elo math.",
                "Per-set extras and excluded or masked features are not prediction coverage; no model accuracy replay.",
                "No single overall model-ready percentage inferred from unrelated denominators."],
            "provider_calls":0,"canonical_writes":0,"model_trained":False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("history","receipt","model"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--expected-snapshot-sha",required=True)
    parser.add_argument("--confirm-read-only",action="store_true")
    args=parser.parse_args()
    if not args.confirm_read_only:
        parser.error("Explicit read-only confirmation required")
    print(json.dumps(audit(args.history,args.receipt,args.model,args.expected_snapshot_sha),sort_keys=True,allow_nan=False))


if __name__=="__main__":
    main()
