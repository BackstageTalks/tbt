"""Aggregate-only scoring for the frozen chronological Ace projection study."""
from collections import defaultdict
import numpy as np
from scipy.special import ndtr
from scipy.stats import nbinom

LINES = np.arange(2.5, 13., .5)[::2]  # 2.5, 3.5, ..., 12.5
METHODS=("production","rate","surface","length","recency","venue","overdispersed")
DISPERSION=.15  # fixed a priori; not tuned on confirmation
EPS=1e-8
BOOTSTRAPS=1000


def _safe(p):
    return np.clip(p,EPS,1-EPS)


def _logloss(y,p):
    p=_safe(p)
    return -(y*np.log(p)+(1-y)*np.log1p(-p))


def normal_over(mean,lines=LINES):
    """Same as production ace_ou_evidence.win_push_loss for half lines."""
    return ndtr((mean[...,None]-lines)/np.sqrt(np.maximum(1.2**2,.90*mean[...,None])))


def nb_over(mean,lines=LINES):
    size=1./DISPERSION
    return nbinom.sf(np.floor(lines),size,size/(size+mean[...,None]))


def nb_most(means):
    """Conditional P(player 1 has more aces | no tie); chunked finite tail."""
    size=1./DISPERSION
    output=[]
    k=np.arange(501)[None,:]
    for i in range(0,len(means),1000):
        batch=means[i:i+1000]
        p=size/(size+batch)
        pmf1=nbinom.pmf(k,size,p[:,0,None])
        cdf2=nbinom.cdf(k-1,size,p[:,1,None])
        pmf2=nbinom.pmf(k,size,p[:,1,None])
        tie=np.sum(pmf1*pmf2,axis=1)
        win=np.sum(pmf1*cdf2,axis=1)
        denom=1.-tie
        output.append(np.divide(win,denom,out=np.full_like(win,.5),where=denom>EPS))
    return np.clip(np.concatenate(output),.07,.93) if output else np.array([])


def _mean(values):
    return round(float(np.mean(values)),8) if len(values) else None


def _calibration(y,p):
    y=np.asarray(y).ravel()
    p=np.asarray(p).ravel()
    idx=np.minimum(9,np.maximum(0,(10*p).astype(int)))
    return [
        {"bin":float(k)/10,"n":int((idx==k).sum()),"predicted":_mean(p[idx==k]),"observed":_mean(y[idx==k])}
        for k in range(10)
    ]


def _paired_day_ci(delta, days):
    """Resample UTC days, keeping the paired records and counts together."""
    delta=np.asarray(delta)
    days=np.asarray(days)
    if len(delta)!=len(days) or not len(delta):
        return {"delta":None,"ci95":None,"days":0}
    uniq,idx=np.unique(days,return_inverse=True)
    total=np.bincount(idx,weights=delta)
    count=np.bincount(idx)
    observed=round(float(total.sum()/count.sum()),8)
    if len(uniq)<2:
        return {"delta":observed,"ci95":None,"days":len(uniq)}
    rng=np.random.default_rng(20261228)
    indices=rng.integers(0,len(uniq),size=(BOOTSTRAPS,len(uniq)))
    values=total[indices].sum(axis=1)/count[indices].sum(axis=1)
    lo,hi=np.quantile(values,[.025,.975])
    return {"delta":observed,"ci95":[round(float(lo),8),round(float(hi),8)],"days":len(uniq)}


def _most_top5(p,means,actual,days):
    """Statistical ranking, not published bets; ties are refunded."""
    by_day=defaultdict(list)
    for i,d in enumerate(days):
        conf=max(p[i],1.-p[i])
        if conf>=.60 and abs(means[i,0]-means[i,1])>=.85:
            by_day[d].append(i)
    picks=[]
    for d,items in by_day.items():
        picks.extend(sorted(items,key=lambda i:(-max(p[i],1-p[i]),-abs(means[i,0]-means[i,1]),i))[:5])
    if not picks:
        return {"selected":0,"wins":0,"losses":0,"ties":0,"hit_excluding_ties":None}
    pick=np.array(picks)
    target=actual[pick,0]>actual[pick,1]
    ties=actual[pick,0]==actual[pick,1]
    wins=int(np.sum(((p[pick]>.5)==target)&~ties))
    losses=int(np.sum(((p[pick]>.5)!=target)&~ties))
    return {"selected":len(picks),"wins":wins,"losses":losses,"ties":int(ties.sum()),
            "hit_excluding_ties":round(wins/(wins+losses),8) if wins+losses else None}


def _score_group(mask,actual,means,ou,most,days,reliable):
    ids=np.flatnonzero(mask)
    if not len(ids):
        return {"matches":0,"methods":{}}
    y=actual[ids]
    day=days[ids]
    over=y[...,None]>LINES
    no_tie=y[:,0]!=y[:,1]
    target=(y[:,0]>y[:,1])[no_tie]
    result={"matches":len(ids),"player_counts":2*len(ids),"non_ties":int(no_tie.sum()),
            "native_prior_players":int(reliable[ids].sum()),"methods":{}}
    base_abs=abs(means[ids,:,0]-y).mean(axis=1)
    base_ou=_logloss(over,ou[ids,:,:,0]).mean(axis=(1,2))
    base_most=_logloss(target,most[ids,0][no_tie])
    for j,name in enumerate(METHODS):
        mu=means[ids,:,j]
        op=ou[ids,:,:,j]
        mp=most[ids,j]
        pa=abs(mu-y).mean(axis=1)
        po=_logloss(over,op)
        pm=_logloss(target,mp[no_tie])
        score={
            "mae":_mean(pa),"mean_projection":_mean(mu.ravel()),"mean_actual":_mean(y.ravel()),
            "bias":_mean((mu-y).ravel()),
            "ou_logloss":_mean(po.ravel()),"ou_brier":_mean(((op-over)**2).ravel()),
            "ou_calibration":_calibration(over,op),
            "ou_lines":[{"line":float(line),"logloss":_mean(po[:,:,k].ravel()),
                         "brier":_mean(((op[:,:,k]-over[:,:,k])**2).ravel()),
                         "observed":_mean(over[:,:,k].ravel()),"forecast":_mean(op[:,:,k].ravel())}
                        for k,line in enumerate(LINES)],
            "most_logloss":_mean(pm),"most_brier":_mean((mp[no_tie]-target)**2),
            "most_calibration":_calibration(target,mp[no_tie]),
            "most_top5_per_day":_most_top5(mp,mu,y,day),
        }
        if j:
            score["paired_mae_vs_production"]=_paired_day_ci(pa-base_abs,day)
            score["paired_ou_logloss_vs_production"]=_paired_day_ci(po.mean(axis=(1,2))-base_ou,day)
            score["paired_most_logloss_vs_production"]=_paired_day_ci(pm-base_most,day[no_tie])
        result["methods"][name]=score
    return result


def assess(rows):
    # Only aggregate output. Rows exist in memory, never serialized or printed.
    pairs=list(rows)
    if not pairs:
        return {"status":"NOT_MEASURED","reason":"no eligible paired matches"}
    days=np.asarray([r[0].toordinal() for r in pairs])
    years=np.asarray([r[0].year for r in pairs])
    tours=np.asarray([r[1] for r in pairs])
    surfaces=np.asarray([r[2] for r in pairs])
    genders=np.asarray([r[3] for r in pairs])
    actual=np.asarray([r[4] for r in pairs],dtype=float)
    means=np.asarray([r[5] for r in pairs],dtype=float)
    most=np.asarray([r[6] for r in pairs],dtype=float)
    reliable=np.asarray([r[7] for r in pairs],dtype=bool)
    del pairs
    if not np.all(np.isfinite(means)) or not np.all(np.isfinite(most)):
        raise ValueError("nonfinite model output")
    ou=np.stack([normal_over(means[:,:,j]) for j in range(len(METHODS))],axis=-1)
    # This candidate changes only count distribution on the same venue mean.
    # Fall back to the baseline when point-exposure history is unavailable.
    ou[:,:,:,-1]=np.where(reliable[...,None],nb_over(means[:,:,-1]),ou[:,:,:,0])
    most[:,-1]=np.where(reliable.all(axis=1),nb_most(means[:,:,-1]),most[:,0])
    phases={}
    for year,phase in ((2024,"development_2024"),(2025,"confirmation_2025")):
        mask=years==year
        result={"all":_score_group(mask,actual,means,ou,most,days,reliable)}
        for key,labels in (("tour",tours),("surface",surfaces),("gender",genders)):
            result[key]={v:_score_group(mask&(labels==v),actual,means,ou,most,days,reliable)
                         for v in sorted(set(labels[mask]))}
        phases[phase]=result
    decision=decide(phases)
    return {"status":"MEASURED_OFFLINE" if phases["confirmation_2025"]["all"]["methods"] else "NOT_MEASURED",
            "protocol":{"history":"2018–2025 only","development":2024,"confirmation":2025,
                        "line_grid":[float(x) for x in LINES],"nb_alpha":DISPERSION,
                        "bootstrap_days":BOOTSTRAPS,"no_market_odds":True,"no_actual_roi":True,
                        "baseline":"production count formula on same bounded history; prior-day-only historical calibration",
                        "top5_is_research_not_issuance":True},
            "phases":phases,"decision":decision,"production_changed":False}


def decide(phases):
    """Select on development only, then make one independent confirmation."""
    dev=phases["development_2024"]["all"]["methods"]
    if not dev:
        return {"status":"NOT_MEASURED","candidate":None}
    b=dev["production"]
    eligible=[]
    for name in METHODS[1:]:
        score=dev.get(name)
        if (score and score["mae"]<b["mae"] and score["ou_logloss"]<b["ou_logloss"]
                and score["most_logloss"] is not None and b["most_logloss"] is not None
                and score["most_logloss"]<b["most_logloss"]):
            eligible.append((score["ou_logloss"]+score["most_logloss"],name))
    if not eligible:
        return {"status":"NO_GO_NO_DEVELOPMENT_CANDIDATE","candidate":None}
    _,name=min(eligible)
    # All other confirmation results are diagnostic, never used to choose.
    confirm=phases["confirmation_2025"]["all"]["methods"]
    if name not in confirm:
        return {"status":"NOT_MEASURED","candidate":name}
    score=confirm[name]
    intervals=[score.get(k,{}).get("ci95") for k in
               ("paired_ou_logloss_vs_production","paired_most_logloss_vs_production")]
    passed=(all(i is not None and i[1]<0 for i in intervals)
            and score["mae"]<confirm["production"]["mae"])
    return {"status":"GO_RESEARCH_ONLY" if passed else "NO_GO_CONFIRMATION",
            "candidate":name,"all_other_confirmation_results_diagnostic":True}
