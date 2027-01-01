"""Cito RapidAPI: at most six isolated, aggregate-only historical proof calls.

No importer, canonical writes, or model changes. Native Cito identifiers are a
different namespace; exact contextual matches are candidates, never a crosswalk.
"""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import urlencode

from scripts import lta_archive_gap_pilot as common

HOST = "tennis-atp-wta-itf-live-scores-and-point-by-point-stats.p.rapidapi.com"
APPROVAL = "CITO CDB GAP 6"
BULK_APPROVAL = "CITO RAPIDAPI BULK 2"
BULK_IDS = ("atp_2020_520_1503", "atp_2022_7339_272")
MAX = 6
PLAN = ((2020, (("ATP","G"),("CHALLENGER","C"))),
        (2021, (("WTA","G"),("CHALLENGER","C"))),
        (2022, (("CHALLENGER","C"),)))
SIDES = ("player1", "player2")
ID = re.compile(r"(?:atp|wta)_[A-Za-z0-9_]{1,90}")
REPO = "BackstageTalks/tbt-data"
S = common.Stop
COUNT_FIELDS = frozenset(("aces","double_faults","service_points_total","return_points_total",
    "service_points_total_n","return_points_total_n","service_points_won_n","return_points_won_n",
    "first_serve_win_won_n","first_serve_win_total_n","second_serve_win_won_n","second_serve_win_total_n",
    "break_point_serve_win_won_n","break_point_serve_win_total_n","break_point_return_win_won_n","break_point_return_win_total_n"))
ALL_FIELDS = COUNT_FIELDS | set(common.FIELDS)
ALL_KEYS = {f"p{i}_{f}" for i in (1,2) for f in ALL_FIELDS}


def ident(value):
    return value if isinstance(value, str) and ID.fullmatch(value) else None


def source_context(row, *, listing=True):
    if not isinstance(row, dict):
        return None
    ids = tuple(ident(row.get(x+"_id") or common.obj(row.get(x)).get("id")) for x in SIDES)
    w, l = ident(row.get("winner_id")), ident(row.get("loser_id"))
    native = ident(row.get("id") if listing else row.get("match_id"))
    canonical = ident(row.get("canonical_id"))
    o = common.obj(row.get("score_orientation"))
    if (not all(ids) or ids[0] == ids[1] or {w,l} != set(ids)
            or not native or not canonical or native != canonical
            or row.get("status") != "COMPLETED" or row.get("is_final") is not True
            or row.get("outcome", "COMPLETED") != "COMPLETED"):
        return None
    side = ids.index(w)
    names = tuple(common.name_norm(common.obj(row.get(SIDES[i])).get("name")) for i in (side,1-side))
    if any("name" in common.obj(row.get(SIDES[i])) and not names[j] for j,i in enumerate((side,1-side))):
        return None
    for label,i in (("winner",side),("loser",1-side)):
        duplicate=common.obj(row.get(label))
        if duplicate.get("id") is not None and duplicate["id"]!=ids[i]:
            return None
    if (o.get("winner_side") != SIDES[side] or not isinstance(o.get("score_winner"),str)
            or o.get("score_winner") != row.get("score_winner")
            or o.get("score_player1") != row.get("score_player1")
            or not ident(row.get("tournament_id"))):
        return None
    wins = [o.get("player1_sets"),o.get("player2_sets")]
    if not all(type(v) is int and 0 <= v <= 3 for v in wins) or wins[side] not in (2,3):
        return None
    best = 2*wins[side]-1
    score = common.exact_score(o["score_winner"],best)
    if not score or len(score) != sum(wins):
        return None
    # Player-1 score must agree with winner orientation, not a display string.
    ordered = " ".join(f"{a}-{b}" if side==0 else f"{b}-{a}" for a,b in score)
    raw = re.sub(r"\(\d{1,2}\)", "", o["score_player1"] or "")
    if raw != ordered or (listing and not all(names)) or not all(common.obj(row.get(x)).get("id")==ids[i] for i,x in enumerate(SIDES)):
        return None
    result = dict(id=native,tournament_id=row["tournament_id"],ids=ids,side=side,names=names,
                  score=score,best=best,round=common.ROUNDS.get(common.norm(row.get("round"))))
    if not result["round"]:
        return None
    if listing:
        if (row.get("match_type") != "singles" or row.get("is_doubles") is not False
                or row.get("date_is_tournament_start") is not False):
            return None
        try:
            from datetime import date
            day = date.fromisoformat(row.get("match_date"))
        except (ValueError,TypeError):
            return None
        result.update(day=day,tour=common.norm(row.get("tour")),level=row.get("level"),
                      tournament=common.name_norm(row.get("tournament_name") or row.get("tournament_display_name")),
                      surface=common.norm(row.get("surface")))
        if (not result["tournament"] or result["surface"] not in common.SURFACES
                or row.get("year") != day.year):
            return None
    return result


def same_context(a,c):
    return all(a[k]==c[k] for k in ("day","tour","level","round","best","score","names","tournament","surface"))


def find_list(payload,target,records):
    items=payload.get("items") if isinstance(payload,dict) else None
    if (not isinstance(items,list) or payload.get("success") is not True
            or type(payload.get("total")) is not int or payload["total"]!=len(items)
            or payload.get("page")!=1 or payload.get("page_size")!=100
            or payload.get("total_pages") not in (0,1) or payload.get("has_next") is not False):
        return None,"list_incomplete"
    raw=Counter(x.get("id") for x in items if isinstance(x,dict) and isinstance(x.get("id"),str))
    aliases=Counter(x.get("canonical_id") for x in items if isinstance(x,dict) and isinstance(x.get("canonical_id"),str))
    rows=[a for item in items if (a:=source_context(item))]
    matches=[a for a in rows if same_context(a,target)]
    if not matches:
        return None,"no_exact_context"
    if (len(matches)!=1 or raw[matches[0]["id"]]!=1 or aliases[matches[0]["id"]]!=1
            or sum(same_context(matches[0],c) for c in records)!=1):
        return None,"identity_ambiguity"
    return matches[0],""


MAPPING = {"aces":"aces","double_faults":"double_faults","serve_points":"serve_points",
           "first_serves_in":"first_in","first_serves_won":"first_won",
           "second_serves_won":"second_won","service_games_played":"serve_games",
           "break_points_saved":"bp_saved","break_points_faced":"bp_faced"}
ALIASES=(("serve_points","service_points_played"),("first_serves_won","first_serve_points_won"),
         ("second_serves_won","second_serve_points_won"))


def raw_facts(payload, a):
    """Use only counts; validate alias equality, never provider percent strings."""
    d=source_context(payload, listing=False)
    if d is None or any(d[k]!=a[k] for k in ("id","tournament_id","ids","side","round","score","best")) or any(provided and provided!=expected for provided,expected in zip(d["names"],a["names"])):
        return None,"detail_identity_held"
    stats=common.obj(payload.get("stats"))
    if payload.get("success") is not True or payload.get("stats_available") is not True or stats.get("scope")!="individual":
        return None,"stats_unavailable"
    out={}
    for i,side in enumerate(SIDES):
        v=common.obj(stats.get(side))
        top=common.obj(payload.get(side))
        dup=common.obj(stats.get("winner" if i==a["side"] else "loser"))
        if v.get("player_id")!=a["ids"][i]:
            return None,"stats_side_id_held"
        for other in (top,dup):
            if "player_id" in other and other["player_id"]!=a["ids"][i]:
                return None,"stats_side_id_held"
            if any(k in v and k in other and v[k]!=other[k] for k in MAPPING):
                return None,"duplicate_disagreement"
        if any(v.get(k) is not None and not common.count(v[k]) for k in MAPPING):
            return None,"invalid_counts"
        if any(v.get(x) is not None and v.get(y) is not None and v[x]!=v[y] for x,y in ALIASES):
            return None,"alias_disagreement"
        out["winner" if i==a["side"] else "loser"]={dst:v[src] for src,dst in MAPPING.items() if v.get(src) is not None}
    values=common.facts(out)
    if values is None:
        return None,"invalid_counts"
    # Check direct point totals/won counts against integer derivations before
    # reporting the canonical count aliases. Never treat percentages as counts.
    for i,side in enumerate(("winner","loser")):
        v=out[side]
        opp=out["loser" if i==0 else "winner"]
        src=common.obj(stats[SIDES[a["side"] if i==0 else 1-a["side"]]])
        def both(keys,data):
            return set(keys)<=data.keys()
        def counts(stem,n,d,legacy=None):
            if not (common.count(n) and common.count(d) and n<=d):
                raise ValueError("invalid count")
            if d==0: return  # zero opportunities: no denominator evidence to promote
            values[i,stem+"_won_n"]=n
            values[i,stem+"_total_n"]=d
            if legacy: values[i,legacy]=d
        def verify(key,n):
            x=src.get(key)
            if x is not None and (not common.count(x) or x!=n):
                raise ValueError("direct count disagreement")
        try:
            if both(("serve_points","first_won","second_won"),v):
                n=v["first_won"]+v["second_won"];d=v["serve_points"]
                verify("service_points_won",n);verify("service_points_played",d)
                counts("service_points",n,d,"service_points_total")
            if both(("serve_points","first_won","second_won"),opp):
                d=opp["serve_points"];n=d-opp["first_won"]-opp["second_won"]
                verify("return_points_won",n);verify("return_points_played",d)
                counts("return_points",n,d,"return_points_total")
            if both(("first_won","first_in"),v):
                counts("first_serve_win",v["first_won"],v["first_in"])
            if both(("second_won","first_in","serve_points"),v):
                counts("second_serve_win",v["second_won"],v["serve_points"]-v["first_in"])
            if both(("bp_saved","bp_faced"),v):
                counts("break_point_serve_win",v["bp_saved"],v["bp_faced"])
            if both(("bp_saved","bp_faced"),opp):
                d=opp["bp_faced"];n=d-opp["bp_saved"]
                verify("break_points_converted",n);verify("break_point_opportunities",d)
                counts("break_point_return_win",n,d)
        except ValueError:
            return None,"direct_or_derived_count_disagreement"
    return values,""


def compare(payload, a, c):
    values,reason=raw_facts(payload,a)
    if values is None:
        return {reason:1}
    counts=Counter(observed_core_cells=len(values))
    core_controls=0
    for (i,key),val in values.items():
        side=c["side"] if i==0 else 1-c["side"]
        old=c["prior"][f"p{side+1}_{key}"]
        integer=key in COUNT_FIELDS
        if old is None:
            counts["provisional_null_cells"]+=1
        elif (type(old) not in (int,float) or not math.isfinite(old)
              or (integer and (old<0 or int(old)!=old))
              or (not integer and not 0<=old<=1)
              or abs(old-val)>(0 if integer else 0.005+1e-12)):
            counts["conflicts"]+=1
        else:
            counts["matching_controls"]+=1
            if key in common.FIELDS: core_controls+=1
    if counts["conflicts"] or core_controls<2:
        counts["provisional_null_cells"]=0
        counts["controls_or_conflict_held"]=1
    # Native IDs establish only source-side identity. CDB has no verified
    # Cito alias crosswalk; never claim even exact context as canonical gain.
    return dict(counts)


def targets(records):
    ids=Counter(r["id"] for r in records)
    for year,cohorts in PLAN:
        for group,level in cohorts:
            selected=[c for c in records if c["day"].year==year and c["group"]==group and c["level"]==level
                    and ids[c["id"]]==1 and 0<c["gaps"] and sum(c["prior"].get(k) is not None for k in common.KEYS)>=2]
            selected.sort(key=lambda c:(-c["gaps"],c["day"],c["id"]))
            if selected:
                yield f"{year}-{group}-{level}",selected[0]
                break
        else:
            yield f"{year}-nonITF",None


def mode_config(env):
    mode=env.get("CITO_MODE","gap")
    if mode=="gap": return mode,MAX,APPROVAL,"CITO_GAP_ENABLED"
    if mode=="bulk_probe": return mode,2,BULK_APPROVAL,"CITO_BULK_ENABLED"
    raise S("unknown_mode")


def guard(env,now):
    mode,cap,approval,flag=mode_config(env)
    if (env.get("GITHUB_REPOSITORY")!="BackstageTalks/tbt"
            or env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME")!="workflow_dispatch"
            or env.get("GITHUB_RUN_ATTEMPT")!="1" or env.get(flag)!="on"
            or env.get("CITO_APPROVAL")!=approval or env.get("CITO_FREE_NO_CONCURRENT")!="true"
            or not re.fullmatch(r"[a-f0-9]{40}",env.get("GITHUB_SHA",""))
            or env.get("CITO_APPROVED_SHA")!=env.get("GITHUB_SHA")):
        raise S("not_approved_isolated_main")
    alias=env.get("CITO_KEY_ALIAS","CITO_RAPIDAPI_KEY")
    if alias not in ("CITO_RAPIDAPI_KEY","RAPIDAPI_KEY") or (alias=="RAPIDAPI_KEY" and env.get("CITO_SELECTED_ACCOUNT_CONFIRMED")!="true"):
        raise S("selected_key_account_unverified")
    key=env.get("CITO_RAPIDAPI_KEY","")
    if not key or key.strip()!=key or any(x in key for x in "\r\n"):
        raise S("missing_selected_secret")
    try:
        proof=common.utc_stamp(env.get("CITO_PROOF_UTC"))
        reset=common.utc_stamp(env.get("CITO_RESET_UTC"))
        remaining=int(env.get("CITO_REMAINING",""))
    except (ValueError,TypeError):
        raise S("account_proof_unverified") from None
    if (now.utcoffset()!=timedelta(0) or not timedelta(0)<=now-proof<=timedelta(minutes=10)
            or not timedelta(minutes=15)<reset-now<timedelta(days=32)
            or not cap<=remaining<=500):
        raise S("account_proof_unverified")
    return key,remaining,reset


def reserve(reset,env):
    """Immutable single per-mode reservation (2 or 6 calls) for provider reset date.
    Never retry a failed create, never delete/reuse. A crash forfeits capacity.
    External consumers must be explicitly quiescent and share the attested budget.
    """
    if not env.get("GH_TOKEN"):
        raise S("private_reservation_unavailable")
    mode,cap,_,_=mode_config(env)
    tag=f"refs/tags/blinq-cito-rapidapi-{mode.replace('_','-')}-budget{cap}-reset-"+reset.date().isoformat()
    def gh(*args):
        try:
            return json.loads(subprocess.run(["gh","api",*args],env={k:v for k,v in env.items() if k!="CITO_RAPIDAPI_KEY"},
                capture_output=True,text=True,check=True,timeout=25).stdout,object_pairs_hook=common.strict_json)
        except Exception:
            raise S("private_reservation_failed") from None
    meta=gh("repos/"+REPO)
    if meta.get("full_name")!=REPO or meta.get("private") is not True or meta.get("default_branch")!="main":
        raise S("private_destination_unverified")
    sha=common.obj(gh("repos/"+REPO+"/git/ref/heads/main").get("object")).get("sha","")
    if not re.fullmatch(r"[a-f0-9]{40}",sha):
        raise S("private_ref_unverified")
    made=gh("repos/"+REPO+"/git/refs","-X","POST","-f","ref="+tag,"-f","sha="+sha)
    check=gh("repos/"+REPO+"/git/ref/"+tag.removeprefix("refs/"))
    if any(v.get("ref")!=tag or common.obj(v.get("object")).get("sha")!=sha for v in (made,check)):
        raise S("private_reservation_unverified")
    return True


def fetch(client,path,params):
    """Only the existing guarded RapidAPI transport may authenticate."""
    if not (path in ("/matches","/matches/stats") or re.fullmatch(r"/matches/(?:atp|wta)_[A-Za-z0-9_]{1,90}/stats",path)):
        raise S("route_not_allowed")
    url="https://"+HOST+path+("?"+urlencode(params) if params else "")
    try:
        res=client.get(url)
        if res.status_code in (401,403,429):
            raise S("provider_access_or_limit")
        if res.status_code!=200:
            raise S(f"provider_http_{res.status_code}")
        if str(res.url)!=url:
            raise S("http_unverified")
        if len(res.content)>4_000_000:
            raise S("response_too_large")
        h=[res.headers.get_list("x-ratelimit-requests-"+k) for k in ("limit","remaining","reset")]
        if any(len(v)!=1 or not v[0].isdigit() for v in h):
            raise S("quota_headers_unverified")
        return json.loads(res.content,object_pairs_hook=common.strict_json),tuple(int(v[0]) for v in h)
    except S:
        raise
    except Exception:
        raise S("guarded_transport_or_response_unverified") from None


def bulk_inline(payload):
    """Count only independently ID-bound, coherent two-side stats, not mere keys."""
    p=common.obj(payload)
    items=p.get("items")
    out=Counter()
    if (p.get("success") is not True or not isinstance(items,list) or len(items)>100
            or type(p.get("total")) is not int or p["total"]!=len(items)
            or p.get("page")!=1 or p.get("page_size")!=100 or p.get("has_next") is not False
            or p.get("total_pages") not in (0,1)):
        return {"list_shape_or_page_unverified":1,"verified_stats_rows":0}
    out["rows"]=len(items)
    ids=Counter(x.get("id") for x in items if isinstance(x,dict) and ident(x.get("id")))
    out["verified_stats_rows"]=0
    for row in items:
        if not isinstance(row,dict): out["held_rows"]+=1; continue
        if not row.get("stats"): out["no_inline_stats"]+=1; continue
        d=dict(row,match_id=row.get("id"),success=True)
        a=source_context(d,listing=False)
        if (not a or not all(a["names"]) or row.get("match_date")!="2022-10-10" or row.get("date_is_tournament_start") is not False
                or row.get("level")!="C" or row.get("is_doubles") is not False or row.get("match_type")!="singles" or ids[a["id"]]!=1):
            out["held_rows"]+=1; continue
        # The list itself binds the declared IDs/score; a stats object must bind
        # the same player IDs. Do not invent missing per-row stats availability.
        for side in SIDES:
            d[side]=dict(common.obj(row.get(side)))
        values,reason=raw_facts(d,a)
        if not values or not all((i,"aces") in values for i in (0,1)):
            out["held_rows"]+=1
            if reason: out[reason]+=1
            continue
        out["verified_stats_rows"]+=1;out["verified_count_cells"]+=sum(k in COUNT_FIELDS for _,k in values)
    return dict(out)


def bulk_batch(payload):
    """Exact two requested IDs. A new endpoint shape is held, never inferred."""
    p=common.obj(payload); rows=p.get("items")
    if (p.get("success") is not True or not isinstance(rows,list) or len(rows)!=2
            or p.get("total")!=2 or p.get("requested")!=2 or p.get("not_found")!=[]):
        return {"batch_shape_unverified":1,"verified_stats_rows":0}
    ids=[ident(x.get("match_id")) if isinstance(x,dict) else None for x in rows]
    if len(set(ids))!=2 or set(ids)!=set(BULK_IDS):
        return {"batch_id_set_unverified":1,"verified_stats_rows":0}
    out=Counter(rows=2,verified_stats_rows=0)
    for row in rows:
        a=source_context(row,listing=False)
        if a is None:
            out["held_rows"]+=1;continue
        d=dict(row,success=row.get("success",p["success"]))
        values,reason=raw_facts(d,a)
        if not values or not all((i,"aces") in values for i in (0,1)):
            out["held_rows"]+=1
            if reason: out[reason]+=1
            continue
        out["verified_stats_rows"]+=1;out["verified_count_cells"]+=sum(k in COUNT_FIELDS for _,k in values)
    return dict(out)


def run(records,*,env=None,request=None,reservation=reserve,clock=None,pause=time.sleep):
    env=os.environ if env is None else env
    clock=clock or (lambda:datetime.now(timezone.utc))
    report={"attempts":0,"cohorts":{},"canonical_writes":0,"verified_canonical_new_cells":0}
    client=None
    try:
        mode,cap,_,_=mode_config(env)
        report["mode"]=mode
        key,left,reset=guard(env,clock())
        report["initial_remaining"]=left
        chosen=list(targets(records)) if mode=="gap" else []
        if mode=="gap" and not any(c for _,c in chosen):
            report["outcome"]="COMPLETE_AGGREGATE_ONLY"
            report["no_eligible_target"]=1
            return report
        if request is None:
            from tbt.providers.guarded_rapidapi import GuardedRapidApiHttp, CitoReservedWindowBudget
            budget=CitoReservedWindowBudget(cap,reset,clock,lambda:reservation(reset,env))
            client=GuardedRapidApiHttp(key,HOST,budget=budget,provider_reserve=0,timeout=20)
            request=lambda _key,path,params:fetch(client,path,params)
        elif not reservation(reset,env):
            raise S("private_reservation_unverified")
        def get(path,params):
            nonlocal left
            pause(2)
            before=clock()
            if before>=reset-timedelta(minutes=2) or report["attempts"]>=cap or left<=0:
                raise S("hard_cap_or_reset")
            report["attempts"]+=1
            payload,headers=request(key,path,params)
            if not (isinstance(headers,tuple) and len(headers)==3 and all(type(x) is int for x in headers)):
                raise S("quota_headers_unverified")
            limit,after,seconds=headers
            observed_reset=clock()+timedelta(seconds=seconds)
            if (limit!=500 or after!=left-1 or not 0<=after<500 or seconds<=0
                    or abs((observed_reset-reset).total_seconds())>60):
                raise S("quota_decrement_or_window_unverified")
            left=after
            report["remaining"]=left
            report["verified_quota_debits"]=report["initial_remaining"]-left
            return payload
        if mode=="bulk_probe":
            report["inline"]=bulk_inline(get("/matches",dict(date="2022-10-10",level="C",page=1,page_size=100,include="stats")))
            report["batch"]=bulk_batch(get("/matches/stats",dict(ids=",".join(BULK_IDS))))
            report["outcome"]="COMPLETE_AGGREGATE_ONLY"
            return report
        for label,c in chosen:
            r=report["cohorts"][label]={}
            if c is None:
                r["target_missing"]=1
                continue
            r["target_gap_cells"]=c["gaps"]
            payload=get("/matches",dict(date=c["day"].isoformat(),tour=c["tour"].upper(),level=c["level"],page=1,page_size=100))
            a,reason=find_list(payload,c,records)
            if a is None:
                r[reason]=1
                continue
            r["context_candidate"]=1
            r.update(compare(get("/matches/"+a["id"]+"/stats",{}),a,c))
        report["outcome"]="COMPLETE_AGGREGATE_ONLY"
    except S as e:
        report["outcome"],report["reason"]="STOPPED",str(e)
    except Exception:
        report["outcome"],report["reason"]="STOPPED","internal_error"
    finally:
        if client is not None:
            client.close()
    return report


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--history",type=Path)
    parser.add_argument("--snapshot-report",type=Path)
    a=parser.parse_args()
    try:
        guard(os.environ,datetime.now(timezone.utc))
        if mode_config(os.environ)[0]=="bulk_probe":
            report=run([])
            print(json.dumps(report,sort_keys=True))
            return 0 if report["outcome"]=="COMPLETE_AGGREGATE_ONLY" else 1
        if not a.history or not a.snapshot_report:
            raise S("snapshot_required")
        from scripts.cdb_coverage_inventory import checked_snapshot,dimensions
        from tbt.data.history_snapshot import load_partitions
        from tbt.services.statistics_gapfill import identity_quarantined
        checked_snapshot(a.history,a.snapshot_report)
        records=[]
        for m in load_partitions(a.history,years=[2020,2021,2022],compact=True):
            _,tier,_,_,_=dimensions({"tour":m.tour,"tournament":m.tournament,"tournament_id":m.tournament_id,
                                    "tournament_level":m.tournament_level,"provider_context_json":m.provider_payload,
                                    "surface":m.surface,"indoor":m.indoor})
            r=common.canonical_record(m,tier,identity_quarantined(m))
            if r:
                r["prior"]={k:common.obj(m.stats).get(k) for k in ALL_KEYS}
                r["gaps"]=sum(v is None for v in r["prior"].values())
                records.append(r)
        report=run(records)
    except Exception:
        report={"outcome":"STOPPED","reason":"snapshot_or_gate_unverified","canonical_writes":0,"verified_canonical_new_cells":0}
    print(json.dumps(report,sort_keys=True))
    return 0 if report["outcome"]=="COMPLETE_AGGREGATE_ONLY" else 1


if __name__=="__main__":
    sys.exit(main())
