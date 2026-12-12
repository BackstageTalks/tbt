"""Private, read-only canonical comparison of pre-December player logs."""
from propline_score_pilot import (cdb,n,DAY,accounts,identity,norm,quote,read,store,Stop,
                                   Path,Counter,defaultdict,json,gzip,os,time)
import httpx

SOURCE="research/propline-score-weekly/2026-12-12/49036707538-1"
ROOT="research/propline-serve-pilot/2026-12-12"


def new_fields(m,player,stats):
    side=1 if player==norm(m.player1_name) else 2
    old=m.stats or {}
    missing=set()
    for prefix,i in (("",side),("opp_",3-side)):
        for f,field in zip(cdb.PROVIDER_COUNT_FIELDS,cdb.STAT_FIELDS):
            value=cdb._number(stats.get(prefix+f))
            if value is None:
                continue
            key=f"p{i}_{field}"
            if old.get(key) is None:
                missing.add((str(m.match_id),key))
            elif old[key]!=value:
                return set()
    return missing


def main():
    keys=accounts(os.environ)
    if (set(keys)!={"B","M"} or n.REPO!="BackstageTalks/tbt-data" or
        n.now().date().isoformat()!=DAY or not n.allowed(n.now())):
        raise RuntimeError("scope")
    previous=read(SOURCE+"/summary.json.gz")
    if previous["reason"] not in ("completed","20_without_verified_set_games","repeated_server_errors"):
        raise RuntimeError("prior stop")
    left={k:min(previous["remaining"][k],cap-previous["attempts"].get(k,0))
          for k,cap in (("B",988),("M",991))}
    matches,sha=cdb.fetch_current(Path("history"))
    index=defaultdict(list)
    for m in matches:
        if m.is_completed:
            index[(m.scheduled_at.date().isoformat(),tuple(sorted(
                (norm(m.player1_name),norm(m.player2_name)))))].append(m)
    targets={key:ms[0] for key,ms in index.items() if len(ms)==1 and
             len(set(key[1]))==2 and cdb._is_target(ms[0],n.now()) and
             cdb.api_pro_gap_reason(ms[0]) is not None and key[0]<"2026-12-01"}
    # Prioritize singles with known service coverage and missing converted counts.
    weights=Counter()
    names={}
    for key,m in targets.items():
        old=m.stats or {}
        for i,name in enumerate((m.player1_name,m.player2_name),1):
            player=norm(name)
            names[player]=name
            if old.get(f"p{i}_return_break_points_converted_count") is None:
                weights[player]+=1+3*(old.get(f"p{i}_aces") is not None)+25*(
                    str(m.tournament_level or "").lower().startswith(("atp","wta","grand slam")))
    run=os.environ["GITHUB_RUN_ID"]+"-"+os.environ["GITHUB_RUN_ATTEMPT"]
    store(ROOT+"/claim.json.gz",dict(run=run,sha=sha,limits=left))
    calls=Counter()
    reported={}
    raw=defaultdict(list)
    seen=set()
    misses=errors=0
    reason="queue"
    reports=Path("serve")
    reports.mkdir(exist_ok=True)

    def flush(k):
        if not raw[k]:
            return
        obj=dict(research_only=True,records=raw[k])
        filename=f"{k}-{calls[k]}.json.gz"
        store(f"{ROOT}/{run}/{filename}",obj)
        (reports/filename).write_bytes(gzip.compress(json.dumps(obj).encode()))
        raw[k].clear()

    with httpx.Client(timeout=20,follow_redirects=False) as client:
        try:
            for player,_ in weights.most_common():
                active=[k for k in keys if left[k]>0]
                if not active:
                    reason="limits"
                    break
                if misses>=20 or errors>=3:
                    reason="no_gain_or_errors"
                    break
                time.sleep(0.35)
                now=n.now()
                if now.date().isoformat()!=DAY or not n.allowed(now):
                    raise Stop("cutoff")
                k=min(active,key=lambda k:calls[k])
                name=names[player]
                calls[k]+=1
                left[k]-=1
                misses+=1
                try:
                    resp=client.get(n.API+"/sports/tennis/players/"+quote(name,safe="")+"/games",
                        params={"limit":100,"before":"2026-12-01T00:00:00Z"},
                        headers={"X-API-Key":keys[k]})
                except httpx.TransportError:
                    errors+=1
                    continue
                if resp.status_code==404:
                    continue
                if resp.status_code>=500:
                    errors+=1
                    continue
                if resp.status_code!=200:
                    raise Stop("http_"+str(resp.status_code))
                remaining=int(resp.headers["X-Daily-Remaining"])
                if not 0<=remaining<=1000 or int(resp.headers["X-Daily-Reset"])!=1797120000:
                    raise Stop("quota")
                left[k]=min(left[k],remaining)
                reported[k]=remaining
                data=resp.json()
                raw[k].append(dict(stage="player_game_stats_probe",player_name=name,
                                    captured_at_utc=n.now().isoformat(),payload=data))
                for g in data.get("games") or []:
                    if not g.get("commence_time") or not str(g.get("event_id") or "").isdigit():
                        continue
                    key=identity(g)
                    if key not in targets or player not in key[1]:
                        continue
                    gain=new_fields(targets[key],player,g.get("stats") or {})-seen
                    if gain:
                        misses=0
                        seen.update(gain)
                if len(raw[k])>=25:
                    flush(k)
                    print(dict(calls=calls,candidate_fields=len(seen)),flush=True)
        except Stop as exc:
            reason=str(exc)
        finally:
            for k in keys:
                flush(k)
            summary=dict(sha=sha,attempts=calls,remaining=left,reported=reported,
                         reason=reason,errors=errors,cdb_writes=0)
            store(f"{ROOT}/{run}/budget.json.gz",summary)
            stage,counts=cdb.stage_additions(matches,reports,n.now())
            store(f"{ROOT}/{run}/stage.json.gz",stage)
            summary.update(counts=counts)
            store(f"{ROOT}/{run}/summary.json.gz",summary)
            print(json.dumps(summary),flush=True)


if __name__=="__main__":
    main()

