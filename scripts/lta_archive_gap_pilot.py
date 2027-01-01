"""Read-only, aggregate-only Free LTA 2020-2022 archive gap proof.

Never confuse the archive tournament start with canonical match kickoff.
Archive namespace is distinct and context linkage only provisional.
No provider traffic on import, no files written, no CDB stage/writer.
"""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

BASE = "https://api.livetennisapi.com/api/public/v1"
APPROVAL = "LTA CDB ARCHIVE 8"
HISTORY_CAP = 8
DATA_CAP = 100
PLAN = ((2020, "ATP", "gap"), (2021, "WTA", "gap"),
        (2022, "CHALLENGER", "gap"), (2022, "CHALLENGER", "control"))
FIELDS = ("aces", "double_faults", "first_serve_win", "second_serve_win",
          "service_points_won", "return_points_won", "break_point_serve_win",
          "break_point_return_win")
KEYS = {f"p{i}_{f}" for i in (1, 2) for f in FIELDS}
COUNT = ("aces", "double_faults", "serve_points", "first_in", "first_won",
         "second_won", "serve_games", "bp_saved", "bp_faced")
ROUNDS = {"f":"F", "final":"F", "sf":"SF", "semifinal":"SF", "semi-final":"SF",
          "qf":"QF", "quarterfinal":"QF", "quarter-final":"QF",
          **{f"r{i}":f"R{i}" for i in (16,32,64,128)},
          **{f"round of {i}":f"R{i}" for i in (16,32,64,128)},
          **{f"q{i}":f"Q{i}" for i in (1,2,3,4)}, "rr":"RR", "round robin":"RR"}
SURFACES = {"hard", "clay", "grass", "carpet"}


class Stop(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def strict_json(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def obj(v):
    return v if isinstance(v, dict) else {}


def positive(v):
    return type(v) is int and v > 0


def count(v):
    return type(v) is int and v >= 0


def utc_stamp(v):
    if not isinstance(v, str):
        raise Stop("clock_unverified")
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        if dt.utcoffset() != timedelta(0):
            raise ValueError()
        return dt.astimezone(timezone.utc)
    except ValueError:
        raise Stop("clock_unverified") from None


def norm(v):
    return " ".join(unicodedata.normalize("NFC", v).casefold().split()) if isinstance(v, str) else ""


def fold_accents(v):
    if not isinstance(v, str):
        return ""
    return "".join(ch for ch in unicodedata.normalize("NFD", v)
                   if unicodedata.category(ch) != "Mn")


def name_norm(v):
    return norm(fold_accents(v))


def exact_score(text, best):
    """Pure conventional completed singles sets; no retirements or match TB."""
    if type(best) is not int or best not in (3, 5) or not isinstance(text, str):
        return None
    won = [0, 0]
    sets = []
    for token in text.split():
        m = re.fullmatch(r"(\d{1,2})-(\d{1,2})(?:\((\d{1,2})\))?", token)
        if not m or max(won) == (best+1)//2:
            return None
        a, b = map(int,m.group(1,2))
        high, low = max(a,b), min(a,b)
        if not (high == 6 and low <= 4 or (high,low) in ((7,5),(7,6))
                or high >= 8 and high-low == 2):
            return None
        if m.group(3) is not None and (high,low) != (7,6):
            return None
        won[0 if a>b else 1] += 1
        sets.append((a,b))
    return tuple(sets) if won[0] == (best+1)//2 and won[1] < won[0] else None


def archive_level(tier, tour):
    if tour == "atp":
        if tier == "Challenger":
            return "CHALLENGER", "C"
        if tier == "ATP Grand Slam":
            return "ATP", "G"
        if tier == "Masters 1000":
            return "ATP", "M"
        if tier in ("ATP 250", "ATP 500", "ATP Tour (historical)"):
            return "ATP", "A"
    if tour == "wta":
        if tier == "WTA Grand Slam":
            return "WTA", "G"
        # WTA archival source codes may vary; list without level when not G.
        if tier in ("WTA 250", "WTA 500", "WTA 1000", "WTA International",
                    "WTA Premier", "WTA Premier 5", "WTA Premier Mandatory"):
            return "WTA", None
    return None, None


def canonical_record(m, tier, quarantined=False):
    """From verified CDB snapshot only; no inferred tiers, winner or date."""
    tour = norm(m.tour)
    group, level = archive_level(tier, tour)
    s = obj(m.stats)
    name = [m.player1_name, m.player2_name]
    n = tuple(map(name_norm, name))
    ids = tuple(map(str, (m.player1_id,m.player2_id)))
    cid = str(m.match_id)
    winner = str(m.winner_id)
    when = m.scheduled_at
    if (quarantined or not group or not cid or not m.is_completed
            or norm(m.status) not in ("finished","completed")
            or obj(m.provider_payload).get("_tbt_termination")
            or not getattr(m, "tournament_id", None)
            or not all(n) or n[0]==n[1] or any("/" in x or len(x.split())<2 for x in n)
            or not all(ids) or ids[0]==ids[1] or winner not in ids
            or not isinstance(when, datetime) or when.utcoffset() is None):
        return None
    d = when.astimezone(timezone.utc).date()
    if not 2020 <= d.year <= 2022:
        return None
    best = m.best_of
    if type(best) is not int or best not in (3, 5):
        return None
    surf, tournament, rd = norm(m.surface), name_norm(m.tournament), ROUNDS.get(norm(m.round_name))
    if surf not in SURFACES or not tournament or not rd or "doubles" in tournament:
        return None
    winner_side = ids.index(winner)
    sets = []
    ended = False
    for i in range(1,6):
        a,b = s.get(f"p1_set{i}_games"), s.get(f"p2_set{i}_games")
        if a is None and b is None:
            ended = True
            continue
        if ended or not all(type(v) in (float,int) and math.isfinite(v) and v == int(v) and 0 <= v <= 99 for v in (a,b)):
            return None
        sets.append((int(a),int(b)) if winner_side == 0 else (int(b),int(a)))
    score = exact_score(" ".join(f"{a}-{b}" for a,b in sets),best)
    if not score or s.get("total_sets") not in (None,len(score)):
        return None
    return dict(id=cid, group=group, level=level, tour=tour, day=d, tournament=tournament,
                surface=surf, round=rd, best=best, names=(n[winner_side],n[1-winner_side]),
                query_name=fold_accents(name[winner_side]), side=winner_side, score=score,
                prior={k:s.get(k) for k in KEYS}, gaps=sum(s.get(k) is None for k in KEYS))


def archive_record(row):
    if not isinstance(row, dict):
        return None
    w,l = obj(row.get("winner")), obj(row.get("loser"))
    names = (name_norm(w.get("name")),name_norm(l.get("name")))
    native = row.get("id")
    source = row.get("source_id")
    tour, level = row.get("tour"), row.get("level")
    best = row.get("best_of")
    score = exact_score(row.get("score"),best)
    tournament,surface = name_norm(row.get("tournament")),norm(row.get("surface"))
    rd = row.get("round")
    try:
        day = date.fromisoformat(row.get("event_date"))
    except (ValueError,TypeError):
        return None
    if (not positive(native) or not isinstance(source,str) or not source.strip()
            or tour not in ("atp","wta") or not isinstance(level,str)
            or row.get("outcome") != "completed" or not score
            or not positive(w.get("player_id")) or not positive(l.get("player_id")) or w["player_id"] == l["player_id"]
            or not all(names) or names[0]==names[1] or not tournament or surface not in SURFACES
            or rd not in set(ROUNDS.values()) or not 2019 <= day.year <= 2022):
        return None
    # Archive IDs are never compared to CDB IDs.
    return dict(native=native,source=source,tour=tour,level=level,day=day,
                tournament=tournament,surface=surface,round=rd,best=best,names=names,score=score,
                source_people=(w["player_id"],l["player_id"]))


def context_failures(a,c):
    if c["level"] is not None:
        level_ok = a["level"] == c["level"]
    else:
        # Never accept a futures code or Challenger in WTA group.
        level_ok = a["level"] in ("A","M","P","PM","P5","I")
    failed = [k for k in ("tour","tournament","surface","round","best","names","score")
              if a[k] != c[k]]
    if not level_ok:
        failed.append("level")
    if not 0 <= (c["day"]-a["day"]).days <= 14:
        failed.append("date")
    return failed


def same_context(a,c):
    return not context_failures(a,c)


def select_targets(records):
    ids=Counter(r["id"] for r in records)
    # A duplicate canonical identifier is never selected.
    seen=set()
    out=[]
    for year,group,kind in PLAN:
        candidates=[r for r in records if r["day"].year==year and r["group"]==group
                    and ids[r["id"]]==1 and r["id"] not in seen
                    and (0 < r["gaps"] <= len(KEYS)-4 if kind=="gap" else r["gaps"]==0)]
        candidates.sort(key=lambda r:(-r["gaps"],r["day"],r["id"]))
        found=candidates[0] if candidates else None
        if found:
            seen.add(found["id"])
        out.append((year,group,kind,found))
    return out


def find_archive(payload, target, records, diagnostics=None):
    rows = payload.get("data") if isinstance(payload,dict) else None
    meta = obj(obj(payload).get("meta"))
    if not isinstance(rows,list) or meta.get("has_more") is not False or meta.get("count") != len(rows):
        return None,"list_incomplete"
    raw_ids=Counter(r.get("id") for r in rows if isinstance(r,dict) and positive(r.get("id")))
    raw_sources=Counter(r.get("source_id") for r in rows if isinstance(r,dict) and isinstance(r.get("source_id"),str))
    matches=[]
    failures=Counter()
    for r in rows:
        a=archive_record(r)
        if a is None:
            failures["invalid_record"]+=1
            continue
        failed=context_failures(a,target)
        if failed:
            failures.update(failed)
        else:
            matches.append(a)
    if diagnostics is not None and not matches:
        diagnostics["list_rows"]=len(rows)
        diagnostics["list_mismatch_counts"]=dict(failures)
    if len(matches)!=1:
        return None,"list_unmatched" if not matches else "archive_ambiguity"
    a=matches[0]
    if raw_ids[a["native"]]!=1 or raw_sources[a["source"]]!=1 or sum(same_context(a,c) for c in records)!=1:
        return None,"context_ambiguity"
    return a,""


def observed_side(s):
    if not isinstance(s,dict):
        return {},False
    vals={}
    for k in COUNT:
        v=s.get(k)
        if v is not None:
            if not count(v):
                return {},True
            vals[k]=v
    # Each inequality is enforced whenever both operands are supplied.
    for a,b in (("aces","serve_points"),("double_faults","serve_points"),("bp_faced","serve_points"),
                ("first_in","serve_points"),("first_won","first_in"),("bp_saved","bp_faced")):
        if a in vals and b in vals and vals[a]>vals[b]:
            return {},True
    if "first_in" in vals and "serve_points" in vals:
        for k in ("second_won","double_faults"):
            if k in vals and vals[k]>vals["serve_points"]-vals["first_in"]:
                return {},True
        if {"second_won","double_faults"} <= vals.keys() and vals["second_won"]+vals["double_faults"]>vals["serve_points"]-vals["first_in"]:
            return {},True
    return vals,False


def facts(stats):
    """Map only measured integer counts; mathematical complements only.
    No rates from 0/0, no fill of missing counts, no estimates.
    """
    sides=[]
    for label in ("winner","loser"):
        v,bad=observed_side(obj(stats).get(label))
        if bad:
            return None
        sides.append(v)
    out={}
    def ratio(dst,n,d):
        if d and 0<=n<=d:
            out[dst]=n/d
    for i,(v,o) in enumerate(((sides[0],sides[1]),(sides[1],sides[0]))):
        for f in ("aces","double_faults"):
            if f in v: out[i,f]=v[f]
        if {"first_won","first_in"}<=v.keys():
            ratio((i,"first_serve_win"),v["first_won"],v["first_in"])
        if {"second_won","first_in","serve_points"}<=v.keys():
            ratio((i,"second_serve_win"),v["second_won"],v["serve_points"]-v["first_in"])
        if {"first_won","second_won","serve_points"}<=v.keys():
            if v["first_won"]+v["second_won"]>v["serve_points"]: return None
            ratio((i,"service_points_won"),v["first_won"]+v["second_won"],v["serve_points"])
        if {"first_won","second_won","serve_points"}<=o.keys():
            if o["first_won"]+o["second_won"]>o["serve_points"]: return None
            ratio((i,"return_points_won"),o["serve_points"]-o["first_won"]-o["second_won"],o["serve_points"])
        if {"bp_saved","bp_faced"}<=v.keys():
            ratio((i,"break_point_serve_win"),v["bp_saved"],v["bp_faced"])
        if {"bp_saved","bp_faced"}<=o.keys():
            ratio((i,"break_point_return_win"),o["bp_faced"]-o["bp_saved"],o["bp_faced"])
    return out


def compare(detail,a,c):
    if archive_record(detail)!=a:
        return {"detail_identity_held":1}
    raw=detail.get("stats")
    if raw is None:
        return {"stats_missing":1}
    if not isinstance(raw,dict) or not all(isinstance(raw.get(k),dict) for k in ("winner","loser")):
        return {"shape_held":1}
    values=facts(raw)
    if values is None:
        return {"invalid_counts":1}
    result=Counter(observed_core_cells=len(values))
    for (i,key),value in values.items():
        side = c["side"] if i==0 else 1-c["side"]
        old=c["prior"][f"p{side+1}_{key}"]
        if old is None:
            result["provisional_null_cells"]+=1
        elif (type(old) not in (int,float) or not math.isfinite(old)
              or (key in ("aces","double_faults") and (old<0 or int(old)!=old))
              or (key not in ("aces","double_faults") and not 0<=old<=1)
              or abs(old-value)>(0 if key in ("aces","double_faults") else 0.005+1e-12)):
            result["conflicts"]+=1
        else:
            result["matching_controls"]+=1
    if result["conflicts"] or result["matching_controls"]<2:
        result["provisional_null_cells"]=0
        result["controls_or_conflict_held"] = 1
    return dict(result)


def transport(key,path,params):
    if path not in ("/usage","/history/archive/matches") and not re.fullmatch(r"/history/archive/matches/[1-9][0-9]*",path):
        raise Stop("route_denied")
    url=BASE+path+("?" + urlencode(params) if params else "")
    try:
        req=Request(url,headers={"Authorization":"Bearer "+key,"Accept":"application/json","User-Agent":"BlinQ-Research-Pilot/1.0"})
        with build_opener(ProxyHandler({}),NoRedirect()).open(req, timeout=25) as response:
            if response.status!=200:
                raise Stop("unexpected_http")
            body=response.read(5_000_001)
        if len(body)>5_000_000:
            raise Stop("response_too_large")
        payload=json.loads(body,object_pairs_hook=strict_json)
        if not isinstance(payload,dict):
            raise Stop("shape_invalid")
        return payload
    except HTTPError as exc:
        # Never print bodies (or URLs), never retry even a 404.
        raise Stop(f"http_{exc.code}" if exc.code in (400,401,403,404,429) else "http_error") from None
    except (URLError,OSError,ValueError,UnicodeError):
        raise Stop("network_or_json_error") from None


def free_usage(p,now):
    if (not isinstance(p,dict) or p.get("tier")!="free" or p.get("base_tier")!="free"
            or p.get("channel")!="direct" or p.get("subscription_state")!="none"
            or "history_limits" not in p or p.get("history_limits") is not None
            or "tier_expires_at" not in p or p.get("tier_expires_at") is not None
            or p.get("paid_until") is not None):
        raise Stop("free_entitlement_unverified")
    limits,today=obj(p.get("limits")),obj(p.get("today"))
    if limits.get("per_day")!=100 or limits.get("per_minute")!=30:
        raise Stop("free_limits_unverified")
    calls,errors,left=(today.get(k) for k in ("calls","errors","remaining_day"))
    if not all(count(v) for v in (calls,errors,left)) or errors>calls or calls-errors+left!=DATA_CAP:
        raise Stop("day_budget_unverified")
    asof=utc_stamp(p.get("as_of"))
    if asof.date()!=now.date() or not -5 <= (now-asof).total_seconds() <= 120:
        raise Stop("usage_stale")
    return left


def monthly_bound(p,now):
    """Provider does not expose a history-specific month counter. When each day
    is explicitly present, ALL physical calls upper-bound used history. Missing
    days are never assumed zero. Today is authoritative from usage.today.
    """
    hist=p.get("history")
    if not isinstance(hist,list):
        return None
    start=now.date().replace(day=1)
    values={}
    for row in hist:
        if not isinstance(row,dict): return None
        try:d=date.fromisoformat(row.get("day"))
        except (ValueError,TypeError):return None
        if d in values or not count(row.get("calls")) or not count(row.get("errors")) or row["errors"]>row["calls"]:
            return None
        values[d]=row["calls"]
    required={start+timedelta(days=i) for i in range(now.day-1)}
    if not required<=values.keys():
        return None
    today=p["today"]
    used=sum(values[d] for d in required)+today["calls"]
    return max(0,20-used)


def dashboard_confirmation(env,now):
    token=env.get("LTA_MONTH_HISTORY_REMAINING","")
    stamp=env.get("LTA_MONTH_PROOF_UTC","")
    if not token and not stamp:
        return None
    if not re.fullmatch(r"(?:[0-9]|1[0-9]|20)",token):
        raise Stop("dashboard_proof_invalid")
    dt=utc_stamp(stamp)
    if dt.year!=now.year or dt.month!=now.month or not 0 <= (now-dt).total_seconds() <= 600:
        raise Stop("dashboard_proof_stale")
    return int(token)


def guard(env):
    sha=env.get("GITHUB_SHA","")
    if (env.get("GITHUB_REPOSITORY")!="BackstageTalks/tbt"
            or env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME")!="workflow_dispatch"
            or env.get("GITHUB_RUN_ATTEMPT")!="1" or not re.fullmatch(r"[a-f0-9]{40}",sha)
            or env.get("LTA_GAP_APPROVED_SHA")!=sha or env.get("LTA_GAP_APPROVAL")!=APPROVAL
            or env.get("LTA_GAP_ENABLED")!="on" or env.get("LTA_FREE_NO_CONCURRENT_CONFIRMED")!="true"
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}",env.get("LTA_DISPATCH_MONTH",""))):
        raise Stop("not_approved_isolated_main")
    key=env.get("LTA","")
    if not key or key.strip()!=key or any(c in key for c in "\r\n"):
        raise Stop("missing_or_invalid_lta_secret")
    return key


def never_started(row, jobs):
    """Only a first-attempt run whose sole job was skipped before any step."""
    rows=obj(jobs).get("jobs")
    if (row.get("status")!="completed" or row.get("conclusion")!="skipped"
            or type(row.get("run_attempt")) is not int or row["run_attempt"]!=1
            or type(obj(jobs).get("total_count")) is not int or jobs["total_count"]!=1
            or not isinstance(rows,list) or len(rows)!=1 or not isinstance(rows[0],dict)):
        return False
    job=rows[0]
    return (job.get("run_id")==row.get("id") and job.get("status")=="completed"
            and job.get("conclusion")=="skipped" and job.get("steps")==[]
            and "runner_id" in job and job["runner_id"] in (None,0))


def dispatch_witness(payload, env, now, jobs_for=None):
    """Read-only one-dispatch/month proof, including failed/cancelled runs.
    Only earlier runs proven never to have started a step are disregarded.
    Current run must be visible, exact, and earliest numbered this month.
    GH workflow serialization keeps later queued runs from racing.
    """
    if (env.get("GITHUB_REPOSITORY") != "BackstageTalks/tbt"
            or env.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or env.get("GITHUB_REF") != "refs/heads/main" or env.get("GITHUB_RUN_ATTEMPT") != "1"):
        raise Stop("dispatch_context_unverified")
    rows=obj(payload).get("workflow_runs")
    total=obj(payload).get("total_count")
    if not isinstance(rows,list) or not count(total) or total != len(rows) or not 1<=total<=100:
        raise Stop("dispatch_history_incomplete")
    runid=env.get("GITHUB_RUN_ID","")
    if not re.fullmatch(r"[1-9][0-9]*",runid):
        raise Stop("dispatch_context_unverified")
    month=now.strftime("%Y-%m")
    verified=[]
    for row in rows:
        if (not isinstance(row,dict) or not positive(row.get("id")) or not positive(row.get("run_number"))
                or row.get("event") != "workflow_dispatch"
                or utc_stamp(row.get("created_at")).strftime("%Y-%m") != month):
            raise Stop("dispatch_history_unverified")
        verified.append(row)
    if len({r["id"] for r in verified})!=total or len({r["run_number"] for r in verified})!=total:
        raise Stop("dispatch_history_ambiguous")
    current=[r for r in verified if str(r["id"])==runid]
    if (len(current)!=1 or current[0].get("head_sha")!=env.get("GITHUB_SHA")
            or current[0].get("head_branch")!="main"):
        raise Stop("current_dispatch_unverified")
    for earlier in verified:
        if earlier["run_number"]>=current[0]["run_number"]:
            continue
        if (earlier.get("conclusion")!="skipped" or jobs_for is None
                or not never_started(earlier,jobs_for(earlier["id"]))):
            raise Stop("earlier_month_dispatch_consumed_scope")
    return month


def verify_dispatch_main():
    try:
        now=datetime.now(timezone.utc)
        path="repos/BackstageTalks/tbt/actions/workflows/lta-free-archive-gap-pilot.yml/runs"
        query=["gh","api","-X","GET",path,"-f","event=workflow_dispatch",
               "-f","created=>="+now.strftime("%Y-%m")+"-01T00:00:00Z","-f","per_page=100"]
        raw=subprocess.run(query, capture_output=True, check=True, timeout=30, text=True).stdout
        def jobs_for(runid):
            jobs=subprocess.run(["gh","api","-X","GET",
                                 f"repos/BackstageTalks/tbt/actions/runs/{runid}/jobs",
                                 "-f","filter=all","-f","per_page=100"],
                                capture_output=True, check=True, timeout=30, text=True).stdout
            return json.loads(jobs,object_pairs_hook=strict_json)
        m=dispatch_witness(json.loads(raw,object_pairs_hook=strict_json),os.environ,now,jobs_for)
        # GitHub Actions step output only; no account or canonical data.
        with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as f:
            f.write("month="+m+"\n")
        print("dispatch_witness=verified")
        return 0
    except Stop as exc:
        print("dispatch_witness="+str(exc))
        return 1
    except Exception:
        print("dispatch_witness=unavailable")
        return 1


def run(records,*,env=None,request=transport,clock=None,pause=time.sleep):
    env=os.environ if env is None else env
    clock=clock or (lambda:datetime.now(timezone.utc))
    report={"history_attempts":0,"usage_attempts":0,"cohorts":{},"canonical_writes":0,
            "verified_canonical_new_cells":0,"identity_basis":"provisional_context_no_match_start"}
    try:
        key=guard(env)
        now=clock()
        if now.utcoffset()!=timedelta(0) or env.get("LTA_DISPATCH_MONTH")!=now.strftime("%Y-%m") or now.hour==23 and now.minute>=45:
            raise Stop("reset_unsafe")
        day=now.date()
        def checked_usage():
            pause(3)
            if clock().date()!=day or report["usage_attempts"]>=HISTORY_CAP+1:
                raise Stop("reset_or_usage_cap")
            report["usage_attempts"]+=1
            q=request(key,"/usage",{})
            left=free_usage(q,clock())
            return q,left
        q,left=checked_usage()
        auto=monthly_bound(q,clock())
        manual=dashboard_confirmation(env,clock())
        # Auto is conservative lower bound on headroom, not the exact history count.
        if auto is None and manual is None:
            raise Stop("monthly_history_headroom_unverified")
        available=manual if manual is not None else auto
        # A dashboard exact monthly balance can exceed the conservative lower
        # bound (non-history calls are included in the latter). No silent fallback.
        if available < HISTORY_CAP or left < HISTORY_CAP+1:
            raise Stop("insufficient_free_headroom")
        report["month_proof"]="dashboard_attested" if manual is not None else "all_calls_calendar_month_upper_bound"
        report["starting_daily_remaining"]=left

        def get(path,params):
            nonlocal left
            pause(3)
            t=clock()
            if t.date()!=day or t.hour==23 and t.minute>=59 or report["history_attempts"]>=HISTORY_CAP or left<=1:
                raise Stop("hard_cap_or_reset")
            report["history_attempts"]+=1
            result=request(key,path,params)
            _,after=checked_usage()
            if after!=left-1:
                raise Stop("day_budget_decrement_unverified")
            left=after
            report["remaining_daily"]=left
            return result

        for year,group,kind,c in select_targets(records):
            label=f"{year}-{group}-{kind}"
            r=report["cohorts"][label]={}
            if c is None:
                r["target_missing"]=1
                continue
            r["target_gap_cells"]=c["gaps"]
            params={"tour":c["tour"],"name":c["query_name"],"from":(c["day"]-timedelta(days=14)).isoformat(),
                    "to":c["day"].isoformat(),"round":c["round"],"limit":200}
            if c["level"] is not None:
                params["level"]=c["level"]
            listing=get("/history/archive/matches",params)
            a,reason=find_archive(listing,c,records,r)
            if a is None:
                r[reason]=1
                continue
            r["context_candidate"]=1
            detail=get(f"/history/archive/matches/{a['native']}",{})
            r.update(compare(detail,a,c))
        report["outcome"]="COMPLETE_AGGREGATE_ONLY"
    except Stop as exc:
        report["outcome"],report["reason"]="STOPPED",str(exc)
    except Exception:
        report["outcome"],report["reason"]="STOPPED","internal_error"
    # No canonical new cells: the archive lacks a match-start witness and
    # independent native identity. No follow-up/write gate is implied by counts.
    return report


def main():
    if sys.argv[1:]==["--verify-dispatch"]:
        return verify_dispatch_main()
    parser=argparse.ArgumentParser()
    parser.add_argument("--history",required=True,type=Path)
    parser.add_argument("--snapshot-report",required=True,type=Path)
    args=parser.parse_args()
    try:
        guard(os.environ)
        from scripts.cdb_coverage_inventory import checked_snapshot,dimensions
        from tbt.data.history_snapshot import load_partitions
        from tbt.services.statistics_gapfill import identity_quarantined
        checked_snapshot(args.history,args.snapshot_report)
        matches=load_partitions(args.history,years=[2020,2021,2022],compact=True)
        records=[]
        for m in matches:
            _,tier,_,_,_=dimensions({"tour":m.tour,"tournament":m.tournament,"tournament_id":m.tournament_id,
                                    "tournament_level":m.tournament_level,"provider_context_json":m.provider_payload,
                                    "surface":m.surface,"indoor":m.indoor})
            r=canonical_record(m,tier,identity_quarantined(m))
            if r: records.append(r)
        report=run(records)
    except Stop as exc:
        report={"outcome":"STOPPED","reason":str(exc),"canonical_writes":0,"verified_canonical_new_cells":0}
    except Exception:
        report={"outcome":"STOPPED","reason":"snapshot_or_internal_error","canonical_writes":0,"verified_canonical_new_cells":0}
    print(json.dumps(report,sort_keys=True))
    return 0 if report["outcome"]=="COMPLETE_AGGREGATE_ONLY" else 1


if __name__=="__main__":
    sys.exit(main())
