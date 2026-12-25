"""Read-only breakpoint-feature diagnostic; no provider/model/CDB writes.
Run manually with a clean, pinned source checkout, a local immutable CDB
release, a trusted frozen champion feature JSON, and a fresh scratch --out.
No artifact pickle is loaded. A positive diagnostic never starts a pilot.
Missing production contract or canonical snapshot is a HOLD, not a result.
"""
from __future__ import annotations
from collections import defaultdict, deque
from datetime import datetime, timezone
import argparse, hashlib, json, math, re, sys, tempfile
from pathlib import Path
import numpy as np
import pandas as pd

BASE = "bd15c662a7271e7f51f5f85aa1b33bd59cd8bcdb"
EXTRAS = ["bp_faced_mean_diff", "bp_created_mean_diff", "bp_saved_mean_diff"]
TRAIN_START = "2024-01-01"
CAL_START = "2025-07-01"
TEST_START = "2026-01-01"
TEST_END = "2026-12-25"
MIN_HISTORY = 5
WINDOW = 20
MIN_COUNTS = (1000, 300, 400)
MIN_WEEKS = 20
BOOTSTRAP = 2000
SEED = 260125


def count(s, k):
    v = s.get(k)
    if type(v) not in (int, float) or not math.isfinite(v) or v < 0 or int(v) != v:
        return None
    return int(v)


def observed(s):
    """Own faced, opponent faced (created), own saved; zero is meaningful."""
    f = [count(s, f"p{i}_break_point_serve_win_total_n") for i in (1, 2)]
    w = [count(s, f"p{i}_break_point_serve_win_won_n") for i in (1, 2)]
    if None in f: return False, None
    # Zero faced proves zero saved, even when provider omits numerator.
    w = [0 if fn == 0 and wn is None else wn for fn, wn in zip(f, w)]
    if any(wn is None or wn > fn for fn, wn in zip(f, w)): return True, None
    # When redundant created totals / converted counts exist, they must agree.
    for j in (0, 1):
        for suffix, expected in (("break_point_return_win_total_n", f[1-j]),
                                 ("break_point_return_win_won_n", f[1-j]-w[1-j])):
            k = f"p{j+1}_{suffix}"
            if k in s and s[k] is not None and count(s, k) != expected: return True, None
    return True, [(f[0], f[1], w[0]), (f[1], f[0], w[1])]


def group(m):
    t = m.tour.lower().strip()
    l = str(m.tournament_level or "").lower().strip()
    if "challenger" in t or "challenger" in l or l == "wta 125": return "Challenger"  # WTA 125 analogous tier
    if "itf" in t or "itf" in l or "futures" in l: return "ITF"
    if t in ("atp", "wta") and any(k in l for k in ("atp", "wta", "grand slam", "masters", "slam")):
        return "ATP/WTA"
    return "UNKNOWN"


def historical_rows(matches, orient):
    """Never use current-day observations. Retain all finished matches in chronological replay."""
    state = defaultdict(lambda: deque(maxlen=WINDOW))
    data = []
    matches = sorted((m for m in matches if m.is_completed), key=lambda m: (m.scheduled_at, m.match_id))
    if len({m.match_id for m in matches}) != len(matches): raise ValueError("duplicate IDs")
    from itertools import groupby
    for date, daily in groupby(matches, key=lambda m: m.scheduled_at.astimezone(timezone.utc).date()):
        batch = list(daily)
        for m in batch:
            oriented, y = orient(m)
            key = lambda p: (m.tour.lower(), str(p))
            a,b = [state[key(p)] for p in (oriented.player1_id, oriented.player2_id)]
            x = np.mean(a, axis=0)-np.mean(b, axis=0) if min(len(a),len(b)) >= MIN_HISTORY else [np.nan]*3
            totals, complete = observed(m.stats or {})
            data.append(dict(match_id=m.match_id, audit_target=y, date=str(date), raw_tour=m.tour, segment=group(m),
                             totals_present=totals, oriented_complete=complete is not None,
                             prior_complete=min(len(a),len(b)) >= MIN_HISTORY, **dict(zip(EXTRAS,x))))
        for m in batch:
            _, complete = observed(m.stats or {})
            if complete is not None:
                for p, values in zip((m.player1_id,m.player2_id), complete):
                    state[(m.tour.lower(),str(p))].append(values)
    return pd.DataFrame(data)


def scores(p,y):
    p=np.clip(np.asarray(p,dtype=float),1e-8,1-1e-8);y=np.asarray(y,dtype=int)
    if len(p)==0:return None
    bins=np.minimum((p*10).astype(int),9)
    ece=sum(abs(float((p[bins==i]-y[bins==i]).sum())) for i in range(10))/len(p)
    return dict(n=len(p),ece10=float(ece),logloss=float(np.mean(-y*np.log(p)-(1-y)*np.log(1-p))),
                brier=float(np.mean((p-y)**2)), calibration=[
                dict(lo=float(lo),hi=float(hi),n=int(mask.sum()),pred=float(p[mask].mean()),actual=float(y[mask].mean()))
                for lo,hi in zip(np.linspace(0,1,11)[:-1],np.linspace(0,1,11)[1:])
                if (mask := ((p>=lo)&((p<hi) if hi<1 else (p<=hi)))).any()])


def week_ci(g):
    """Paired week block bootstrap of incremental log-loss (candidate - baseline)."""
    if len(g)==0:return None
    p=np.clip(g.baseline.to_numpy(),1e-8,1-1e-8);q=np.clip(g.candidate.to_numpy(),1e-8,1-1e-8);y=g.target.to_numpy()
    d=-y*np.log(q/p)-(1-y)*np.log((1-q)/(1-p))
    week=pd.to_datetime(g.date).dt.to_period("W-SUN")
    unique=np.unique(week.to_numpy()); idx={k:i for i,k in enumerate(unique)}
    a=np.zeros((len(unique),23))
    for k,dp,base,cand,label in zip(week,d,p,q,y):
        row=a[idx[k]]
        row[0]+=dp;row[1]+=1;row[2]+=(cand-label)**2-(base-label)**2
        row[3+min(int(base*10),9)]+=base-label
        row[13+min(int(cand*10),9)]+=cand-label
    rng=np.random.default_rng(SEED)
    sample=rng.integers(0,len(a),size=(BOOTSTRAP,len(a)))
    v=a[sample].sum(axis=1)
    ci=lambda x:[float(k) for k in np.quantile(x,[.025,.975])]
    ece_d=(np.abs(v[:,13:23]).sum(axis=1)-np.abs(v[:,3:13]).sum(axis=1))/v[:,1]
    allv=a.sum(axis=0)
    return dict(weeks=len(a),delta=float(d.mean()),ci95=ci(v[:,0]/v[:,1]),
                brier_delta=float(allv[2]/allv[1]),brier_ci95=ci(v[:,2]/v[:,1]),
                ece10_delta=float((np.abs(allv[13:23]).sum()-np.abs(allv[3:13]).sum())/allv[1]),ece10_ci95=ci(ece_d))


def report_group(g):
    result={}
    for label, h in [("totals_present",g[g.totals_present]), ("totals_missing",g[~g.totals_present])]:
        result[label]={"baseline":scores(h.baseline,h.target),"candidate":scores(h.candidate,h.target),"paired":week_ci(h)}
    return result


def eligible(df):
    return df[df.prior_complete].copy()


def partitions(df):
    d=df.date
    return (df[(d>=TRAIN_START)&(d<CAL_START)],df[(d>=CAL_START)&(d<TEST_START)],df[(d>=TEST_START)&(d<TEST_END)])


def gates(reports, sizes):
    verdict={}
    for g in ("ATP/WTA","Challenger","ITF"):
        r=reports[g]["totals_present"]; n=sizes[g]; p=r["paired"]
        if any(v<limit for v,limit in zip(n,MIN_COUNTS)) or not p or p["weeks"]<MIN_WEEKS:
            verdict[g]="INSUFFICIENT_COVERAGE"
        elif p["ci95"][1] < -.001 and r["candidate"]["brier"] <= r["baseline"]["brier"] and p["ece10_ci95"][1] <= .01:
            verdict[g]="POSITIVE_DIAGNOSTIC_ONLY"
        elif p["ci95"][0] >= 0:
            verdict[g]="NO_GAIN"
        else: verdict[g]="INCONCLUSIVE"
    return verdict



def validate_paths(source, history, contract, out):
    if Path(out).is_symlink():
        raise ValueError("report path cannot be a symbolic link")
    source, history, contract, out = [Path(p).resolve() for p in (source,history,contract,out)]
    if (out == contract or out == source or out == history
            or source in out.parents or history in out.parents):
        raise ValueError("report must be outside source checkout, history and frozen contract")
    # Reject symlinks, and never replace an existing report/model/other input.
    if out.exists():
        raise ValueError("report path already exists; choose a fresh scratch path")


def validate_contract(contract):
    must={"artifact_sha256","feature_names","excluded_features","independent_serve_return",
          "independent_direct_rates","point_weighted_quality","objective"}
    flags=("independent_serve_return","independent_direct_rates","point_weighted_quality")
    if (not isinstance(contract,dict) or not must<=contract.keys()
            or not isinstance(contract["artifact_sha256"],str)
            or not re.fullmatch(r"[a-fA-F0-9]{64}",contract["artifact_sha256"])
            or any(type(contract[k]) is not bool for k in flags)
            or contract["objective"] not in ("accuracy","log_loss")):
        raise ValueError("missing or invalid frozen production feature semantics; HOLD")
    names=contract["feature_names"]; masked=contract["excluded_features"]
    if (not isinstance(names,list) or not names or not isinstance(masked,list)
            or any(not isinstance(k,str) or not k for k in names+masked)
            or len(set(names))!=len(names) or len(set(masked))!=len(masked)
            or set(names)&set(EXTRAS)):
        raise ValueError("invalid or contaminated production feature contract; HOLD")
    return contract


def validate_source(source):
    import subprocess
    def git(*args):
        return subprocess.check_output(["git","-C",str(source),*args],text=True).strip()
    if Path(git("rev-parse","--show-toplevel")).resolve()!=Path(source).resolve() or git("rev-parse","HEAD")!=BASE or git("status","--porcelain","--untracked-files=all"):
        raise ValueError("wrong or non-clean pinned source checkout; HOLD")


def save_report(out, result, *, initial=False):
    """First output is exclusive; later writes only replace our own report."""
    if initial:
        with out.open("x", encoding="utf-8") as f:
            json.dump(result,f,indent=2)
        return
    with tempfile.NamedTemporaryFile(mode="w",dir=out.parent,delete=False,encoding="utf-8") as f:
        temp=Path(f.name);json.dump(result,f,indent=2)
    temp.replace(out)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--source",type=Path,required=True,help="exact authorized detached BackstageTalks/tbt checkout")
    ap.add_argument("--history",type=Path,required=True,help="existing local immutable manifest and partitions")
    ap.add_argument("--contract",type=Path,required=True,help="frozen trusted production feature JSON; no pickle")
    ap.add_argument("--out",type=Path,required=True)
    a=ap.parse_args()
    validate_paths(a.source, a.history, a.contract, a.out)
    a.source,a.history,a.contract,a.out=(p.resolve() for p in (a.source,a.history,a.contract,a.out))
    # Inspect the frozen feature contract before touching the local history.
    contract_bytes=a.contract.read_bytes()
    contract=validate_contract(json.loads(contract_bytes))
    validate_source(a.source)
    manifest=a.history / "history_manifest.json"
    if not manifest.is_file():
        raise ValueError("immutable CDB manifest unavailable; HOLD")
    source_hash=hashlib.sha256(manifest.read_bytes()).hexdigest()
    a.out.parent.mkdir(parents=True,exist_ok=True)
    sys.dont_write_bytecode=True
    sys.path[:0]=[str(a.source/"api"),str(a.source/"scripts")]
    from tbt.data.history_snapshot import load_partitions
    from tbt.data.history_safety import sanitize_history_identities
    from tbt.services.data_quality import audit_history
    from tbt.services.training import _enforce_rank_provenance
    from tbt.models.feature_builder import FeatureBuilder
    from tbt.models.ensemble import TennisEnsemble
    from tbt.models.symmetry import MODEL_FEATURE_CONTRACT
    raw=load_partitions(a.history)
    raw,identity=sanitize_history_identities(raw)
    accepted,quality=audit_history(raw,now=datetime.fromisoformat(TEST_END).replace(tzinfo=timezone.utc))
    cleaned,ranks=_enforce_rank_provenance(accepted)
    del raw,accepted
    h=historical_rows(cleaned,FeatureBuilder.orient_for_training)
    coverage=(h.assign(month=h.date.str[:7]).groupby(["raw_tour","segment","month"]).agg(
        n=("match_id","size"),totals_present=("totals_present","sum"),oriented_complete=("oriented_complete","sum"),
        prior_complete=("prior_complete","sum")).reset_index())
    result={"source_sha":BASE,"manifest_sha256":source_hash,"contract_sha256":hashlib.sha256(contract_bytes).hexdigest(),
            "policy":{"train":[TRAIN_START,CAL_START],"cal":[CAL_START,TEST_START],"test":[TEST_START,TEST_END],"window":WINDOW,"min_prior_each":MIN_HISTORY},
            "coverage":coverage.to_dict("records"),"provider_calls":0,"production_mutated":False,"status":"HOLD"}
    save_report(a.out,result,initial=True)
    builder=FeatureBuilder(**{k:contract[k] for k in ("independent_serve_return","independent_direct_rates","point_weighted_quality")})
    frame=builder.build_training_frame(cleaned).merge(h,on="match_id",validate="one_to_one")
    if len(frame)!=len(h) or not (frame.target==frame.audit_target).all():raise ValueError("baseline orientation mismatch")
    names=contract["feature_names"]
    if not set(names)<=set(MODEL_FEATURE_CONTRACT) or not set(names)<=set(frame.columns):raise ValueError("production features unavailable in baseline frame; HOLD; coverage remains on disk")
    # Use exact production feature names/semantics and the same current ensemble implementation.
    # Research-only mutation of process-local symmetry contract; the new names are all signed differences.
    MODEL_FEATURE_CONTRACT.update(EXTRAS)
    train,cal,test=[x.copy() for x in partitions(eligible(frame))]
    # Both candidates receive identical train/cal/test rows; current-match data NOT input.
    # Primary result is present-current-total subset; missing-current-total subset is sensitivity.
    sizes={g:[int((x.segment.eq(g)&x.totals_present).sum()) for x in (train,cal,test)] for g in ("ATP/WTA","Challenger","ITF")}
    result["paired_sample_sizes"]=sizes
    if len(train)<MIN_COUNTS[0] or len(cal)<MIN_COUNTS[1] or len(test)<MIN_COUNTS[2]:
        result["status"]="HOLD_INSUFFICIENT_OVERALL"
        if hashlib.sha256(manifest.read_bytes()).hexdigest()!=source_hash or a.contract.read_bytes()!=contract_bytes: raise ValueError("frozen input changed; HOLD")
        save_report(a.out,result); return
    for name,features in (("baseline",names),("candidate",names+EXTRAS)):
        model=TennisEnsemble(list(features),objective=contract["objective"])
        model.excluded_features=set(contract["excluded_features"])
        model.fit(train,cal)
        test[name]=model.predict_proba(test)
    reports={g:report_group(test[test.segment.eq(g)]) for g in sizes}
    result["reports"]=reports
    result["unclassified_report"]=report_group(test[test.segment.eq("UNKNOWN")])
    result["decision"]=gates(reports,sizes)
    result["baseline_break_point_features"]=[k for k in names if "break_point" in k]
    result["baseline_break_point_rate_control"]=[k for k in names if "break_point" in k and k not in contract["excluded_features"]]
    result["status"]="HOLD_OFFLINE_DIAGNOSTIC_ONLY"
    if hashlib.sha256(manifest.read_bytes()).hexdigest()!=source_hash or a.contract.read_bytes()!=contract_bytes: raise ValueError("frozen input changed; HOLD")
    save_report(a.out,result)

if __name__=="__main__":main()
