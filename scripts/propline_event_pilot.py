from propline_score_pilot import (cdb,n,DAY,accounts,identity,norm,quote,read,store,Stop,
                                   Path,Counter,defaultdict,json,gzip,os,time,FIELDS,additions)
import httpx
from propline_serve_pilot import SOURCE
SERVE="research/propline-serve-pilot/2026-12-12/49037517713-1"
PREV="research/propline-serve-targets/2026-12-12/49039334907-1"
ROOT="research/propline-event-ids/2026-12-12"


def main():
    keys=accounts(os.environ)
    if (set(keys)!={"B","M"} or n.REPO!="BackstageTalks/tbt-data" or
        n.now().date().isoformat()!=DAY or not n.allowed(n.now())):
        raise RuntimeError("scope")
    from datetime import date,timedelta
    previous=read("research/propline-player-ids/2026-12-12/49040010191-1/summary.json.gz")
    left=previous["remaining"]
    if left!={"B":526,"M":530}:raise RuntimeError("prior stop")
    queue=read(ROOT+"/targets.json.gz")
    if len(queue)!=9:raise RuntimeError("queue")
    sha=previous["sha"]
    staged=set()
    run=os.environ["GITHUB_RUN_ID"]+"-"+os.environ["GITHUB_RUN_ATTEMPT"]
    store(ROOT+"/claim.json.gz",dict(run=run,sha=sha,limits=left))
    calls=Counter()
    reported={}
    raw=defaultdict(list)
    errors=0
    reason="queue"
    def flush(k):
        if raw[k]:
            store(f"{ROOT}/{run}/{k}-{calls[k]}.json.gz",dict(research_only=True,records=raw[k]))
            raw[k].clear()
    def request(path):
        nonlocal errors
        active=[k for k in keys if left[k]>0]
        if not active:raise Stop("limits")
        if errors>=3:raise Stop("errors")
        time.sleep(0.35)
        now=n.now()
        if now.date().isoformat()!=DAY or not n.allowed(now):raise Stop("cutoff")
        k=min(active,key=lambda k:calls[k])
        calls[k]+=1
        left[k]-=1
        try:
            resp=client.get(n.API+"/sports/tennis/"+path,headers={"X-API-Key":keys[k]})
        except httpx.TransportError:
            errors+=1
            return None,k
        if resp.status_code==404:return None,k
        if resp.status_code>=500:
            errors+=1
            return None,k
        if resp.status_code!=200:raise Stop("http_"+str(resp.status_code))
        remaining=int(resp.headers["X-Daily-Remaining"])
        if not 0<=remaining<=1000 or int(resp.headers["X-Daily-Reset"])!=1797120000:
            raise Stop("quota")
        left[k]=min(left[k],remaining)
        reported[k]=remaining
        return resp.json(),k

    with httpx.Client(timeout=20,follow_redirects=False) as client:
        try:
            for row in queue:
                eid=row["event_id"]
                if not eid.isdigit() or eid in staged:continue
                data,k=request("events/"+eid+"/stats")
                if data and str(data.get("id"))==eid and identity(data)==(row["date"],tuple(row["pair"])):
                    raw[k].append(dict(stage="event_stats_probe",payload=data,
                                       captured_at_utc=n.now().isoformat()))
                    staged.add(eid)
            for k in keys:flush(k)
            end=date(2026,12,12)
            misses=0
            linked=set()
            for j in range(31):
                hi=end-timedelta(days=7*j)
                lo=hi-timedelta(days=6)
                data,k=request(f"ids?from={lo}&to={hi}")
                misses+=1
                if data:
                    raw[k].append(dict(stage="event_ids",start=str(lo),end=str(hi),
                                       captured_at_utc=n.now().isoformat(),payload=data))
                    flush(k)
                    rows=data if isinstance(data,list) else data.get("events",data.get("data",data.get("results",[])))
                    for e in rows or []:
                        if not isinstance(e,dict):continue
                        eid=str(e.get("event_id") or e.get("id") or "")
                        if eid.isdigit() and eid not in linked and any(
                                v for field,v in e.items() if "book" in field or "external" in field):
                            linked.add(eid)
                            misses=0
                if misses>=20:raise Stop("no_event_mapping")
        except Stop as exc:
            reason=str(exc)
        finally:
            for k in keys:flush(k)
            summary=dict(sha=sha,attempts=calls,remaining=left,reported=reported,
                         reason=reason,errors=errors,cdb_writes=0,stats_records=len(staged))
            store(f"{ROOT}/{run}/stage.json.gz",sorted(staged))
            store(f"{ROOT}/{run}/summary.json.gz",summary)
            print(json.dumps(summary),flush=True)

if __name__=="__main__":
    main()
