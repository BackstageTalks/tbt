"""Read-only daily quality availability and ledger-proxy statistics.

The manifest proves the input bytes, not historical issuance or settlement
authority. No proxy statistic is strict CLV, edge, or production health proof.
"""
import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path

from scripts import blinq_blend_shadow as shadow
from scripts import blinq_daily_blend as daily
from scripts import blinq_scorecard as scorecard

MIN_MATCHES = 50
MIN_DAYS = 10
WINDOW_DAYS = 30
MATURITY_DAYS = 2


def unique_matches(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["match_cluster"]].append(row)
    # Opposite selections, ambiguous re-issues, or cross-version duplicates
    # are not a second event and must not bias the overall report.
    return ([v[0] for _, v in sorted(groups.items()) if len(v) == 1],
            sum(len(v) for v in groups.values() if len(v) != 1))


def summary(rows, *, replicates=2000):
    n = len(rows)
    days = len({r["day"] for r in rows})
    groups = []
    m_loss, k_loss, profits = [], [], []
    bins = defaultdict(list)
    for r in rows:
        m = daily.losses(r, "champion", 1e-6)
        k = daily.losses(r, "market", 1e-6)
        m_loss.append(m)
        k_loss.append(k)
        groups.append((1, m[0]-k[0], m[1]-k[1]))
        odds = r["original_pair"][r["selected_index"]]
        profits.append(odds-1 if r["y"] else -1)
        bins[min(9, int(r["champion"]*10))].append(r)
    enough = n >= MIN_MATCHES and days >= MIN_DAYS
    def avg(vals):
        return math.fsum(vals)/n if n else None
    ci_b, ci_l = daily.paired_ci(groups, replicates=replicates) if enough else (None,None)
    return {
        "status": "NOT_MEASURED" if not n else "ORIENTATIVE_ONLY" if enough else "INSUFFICIENT_SAMPLE",
        "matches": n, "betting_days": days,
        "accuracy": avg([r["y"] for r in rows]), "unit_stake_roi":avg(profits),
        "model": {"brier":avg([v[0] for v in m_loss]),"logloss":avg([v[1] for v in m_loss])},
        "market": {"brier":avg([v[0] for v in k_loss]),"logloss":avg([v[1] for v in k_loss])},
        "model_minus_market": {
            "comparison": "DESCRIPTIVE_ONLY",
            "brier":avg([g[1] for g in groups]),"logloss":avg([g[2] for g in groups]),
            "exploratory_bootstrap95_brier":ci_b,"exploratory_bootstrap95_logloss":ci_l},
        "calibration": [{"bin":i,"n":len(group),"mean_probability":math.fsum(r["champion"] for r in group)/len(group),
                         "observed_rate":sum(r["y"] for r in group)/len(group)}
                        for i,group in sorted(bins.items())]
    }


def compare_windows(rows, end, *, replicates=2000):
    split = end-timedelta(days=WINDOW_DAYS)
    start = split-timedelta(days=WINDOW_DAYS)
    recent = summary([r for r in rows if split <= date.fromisoformat(r["day"]) < end],replicates=replicates)
    prior = summary([r for r in rows if start <= date.fromisoformat(r["day"]) < split],replicates=replicates)
    enough = all(x["status"]=="ORIENTATIVE_ONLY" for x in (recent,prior))
    return {"recent":recent,"prior":prior,
            "temporal_comparison":{"status":"DESCRIPTIVE_ONLY" if enough else "NOT_MEASURED" if not (recent["matches"] and prior["matches"]) else "INSUFFICIENT_SAMPLE",
               "same_model_only":True,"alert":False,
               "brier_change":recent["model"]["brier"]-prior["model"]["brier"] if enough else None,
               "logloss_change":recent["model"]["logloss"]-prior["model"]["logloss"] if enough else None,
               "reason":"No predeclared sequential monitoring plan or independent terminal authority"}}


def considered_in_window(ledger, start, end):
    """Published match-winner tips of the report window; older admitted rows must not hide a zero here."""
    n=0
    for rec in ledger:
        pubs=rec.get("market_publications")
        for pub in pubs if isinstance(pubs,list) else []:
            if isinstance(pub,dict) and pub.get("publication_status")=="published" and pub.get("market")=="match_winner" and pub.get("section") in shadow.SECTIONS:
                d=shadow.day(pub.get("betting_day"))
                n+=d is not None and start<=d<end
    return n


def prior_window_evidence(ledger, start, end, rows):
    """Explain unavailable historical comparison without claiming missing rows are losses."""
    split=end-timedelta(days=WINDOW_DAYS)
    n=missing=0
    for rec in ledger:
        pubs=rec.get("market_publications")
        if not isinstance(pubs,list):
            continue
        for pub in pubs:
            if not isinstance(pub,dict) or pub.get("publication_status")!="published" or pub.get("market")!="match_winner" or pub.get("section") not in shadow.SECTIONS:
                continue
            d=shadow.day(pub.get("betting_day"))
            if d is None or not start<=d<split:
                continue
            n+=1
            snap=shadow.obj(pub.get("issued_snapshot"))
            if snap.get("schema")!=2 or snap.get("source")!="pre_deploy_feed_confirmed" or not shadow.stamp(snap.get("scheduled_at")):
                missing+=1
    admitted=sum(start<=date.fromisoformat(r["day"])<split for r in rows)
    return {"status":"AVAILABLE" if admitted else "NOT_MEASURED",
            "eligible_matches":admitted,"considered_publications":n,
            "missing_confirmed_snapshot_or_start":missing,
            "reason":None if admitted else ("Earlier 30-day window has no eligible matches; older publications lack confirmed snapshots or start times." if missing else "Earlier 30-day window has no eligible matches; temporal comparison is not measured.")}


def report(ledger, config, now, *, replicates=2000):
    if now.tzinfo is None:
        raise ValueError("timezone required")
    shadow.validate_config(config)
    now = now.astimezone(timezone.utc)
    end=(now.astimezone(scorecard.ZONE)-timedelta(hours=6)).date()-timedelta(days=MATURITY_DAYS)
    start=end-timedelta(days=2*WINDOW_DAYS)
    # Existing collector verifies frozen snapshot, capture, pair price, player
    # identities, model revision and ledger outcome. It never authenticates the
    # historical publication or result independently in this path.
    results={}
    for section in ("overall","top_daily","value","prime"):
        data=ledger if section=="overall" else [{**r,"market_publications":[p for p in (r.get("market_publications") if isinstance(r.get("market_publications"),list) else []) if isinstance(p,dict) and p.get("section")==section]} for r in ledger]
        rows,counts=shadow.collect(data,config,date.min,end-timedelta(days=1),now,
                                   settlement_since=datetime.combine(start,datetime.min.time(),timezone.utc))
        rows=[r for r in rows if start<=date.fromisoformat(r["day"])<end]
        considered=considered_in_window(data,start,end)
        zero_admission=considered>=50 and not rows
        rows,ambiguous=unique_matches(rows)
        by_version=defaultdict(list)
        for r in rows:
            by_version[r["model_version"]].append(r)
        results[section]={"admission_counts_all_issue_history":counts,
                          "excluded_ambiguous_match_rows_in_window":ambiguous,
                          "proxy_matches_in_window":len(rows),
                          "considered_publications_in_window":considered,
                          "zero_admission_warning":zero_admission,
                          "prior_window":prior_window_evidence(data,start,end,rows),
                          "models":{v:compare_windows(rr,end,replicates=replicates) for v,rr in sorted(by_version.items())}}
    enough=any(w["recent"]["status"]=="ORIENTATIVE_ONLY" or w["prior"]["status"]=="ORIENTATIVE_ONLY" for w in results["overall"]["models"].values())
    proxy_status="ORIENTATIVE_ONLY" if enough else "INSUFFICIENT_SAMPLE" if results["overall"]["proxy_matches_in_window"] else "NOT_MEASURED"
    return {"schema":1,"as_of":now.isoformat(),
            "strict":{"status":"NOT_MEASURED","reason":"No independent immutable issued identity, actual start and canonical terminal input supplied"},
            "strict_clv":{"status":"NOT_MEASURED","reason":"No independently verified closing receipt supplied"},
            "provider_schedule_proxy":{"status":proxy_status,
                "basis":"manifest-bound frozen scheduled start and ledger terminal result; not actual kickoff or canonical outcome",
                "start_day":start.isoformat(),"end_exclusive":end.isoformat(),
                "minimum_matches":MIN_MATCHES,"minimum_days":MIN_DAYS,"sections":results},
            "promotion_allowed":False,"degradation_alert_allowed":False}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ledger",type=Path,required=True)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--config",type=Path,default=shadow.CONFIG)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--as-of")
    p.add_argument("--persist-private", action="store_true")
    a=p.parse_args(argv)
    try:
        # A production invocation must be explicitly enabled and authenticated
        # before even reading the manifest or private ledger. Offline local
        # diagnostics without --persist-private remain permitted.
        if a.persist_private and (os.environ.get("BLINQ_GUARDIAN_PRIVATE_ARCHIVE_ENABLED") != "true"
                or os.environ.get("GITHUB_REPOSITORY") != "BackstageTalks/tbt"
                or os.environ.get("GITHUB_REF") != "refs/heads/main"
                or not os.environ.get("GH_TOKEN", "").strip()):
            raise ValueError("private archive not enabled or authenticated")
        now=shadow.stamp(a.as_of) if a.as_of else datetime.now(timezone.utc)
        ledger,source=shadow.checked_ledger(a.ledger,a.manifest)
        config,_,_=shadow.read(a.config)
        result=report(ledger,config,now)
        result["input_digests"]=source
        # Exclusive local file; never print private data or upload it.
        scorecard.private_write(a.out,json.dumps(result,allow_nan=False,sort_keys=True)+"\n")
        archive="DISABLED"
        if a.persist_private:
            from scripts.blinq_guardian_archive import persist
            persist(result,run_id=os.environ.get("GITHUB_RUN_ID",""),
                    attempt=os.environ.get("GITHUB_RUN_ATTEMPT",""),
                    source_sha=os.environ.get("GITHUB_SHA",""))
            archive="VERIFIED"
        print("GUARDIAN_DIAGNOSTIC_READY strict=NOT_MEASURED proxy="+result["provider_schedule_proxy"]["status"]+" private_archive="+archive+" zero_admission="+("WARN" if result["provider_schedule_proxy"]["sections"]["overall"]["zero_admission_warning"] else "NO"))
        return 0
    except (OSError,ValueError,TypeError,KeyError,OverflowError,AttributeError,RuntimeError):
        p.exit(2,"Guardian diagnostic unavailable; no evidence or private data exported\n")


if __name__=="__main__":
    raise SystemExit(main())
