from propline_score_pilot import (cdb,n,DAY,accounts,identity,norm,quote,read,store,Stop,
                                   Path,Counter,defaultdict,json,gzip,os,time,FIELDS,additions)
import httpx
from propline_serve_pilot import SOURCE
SERVE="research/propline-serve-pilot/2026-12-12/49037517713-1"
PREV="research/propline-serve-targets/2026-12-12/49039334907-1"
ROOT="research/propline-player-ids/2026-12-12"


def main():
    keys=accounts(os.environ)
    if (set(keys)!={"B","M"} or n.REPO!="BackstageTalks/tbt-data" or
        n.now().date().isoformat()!=DAY or not n.allowed(n.now())):
        raise RuntimeError("scope")
    previous=read("research/propline-paired-sets/2026-12-12/49038926426-1/summary.json.gz")
    left=dict(previous["remaining"])
    for k in keys:
        receipts=[read(f"{PREV}/{k}-{i}.json.gz") for i in (25,50,75,78)]
        if sum(len(r["records"]) for r in receipts)!=78:
            raise RuntimeError("unverified prior usage")
        left[k]-=78
    if left!={"B":536,"M":540}:
        raise RuntimeError("prior stop")
    import hashlib
    queue=read(ROOT+"/people.json.gz")
    if hashlib.sha256(json.dumps(queue).encode()).hexdigest()!="59124583525744346e6352c4ddeb768e27163119baf3bf6031517a6fcaae5e6b":
        raise RuntimeError("queue mismatch")
    sha=previous["sha"]
    staged={}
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
            misses=0
            for row in queue:
                if misses>=20:raise Stop("no_gain")
                name=row["name"]
                if row["matches"]<2 or not cdb._valid_name(name):continue
                data,k=request("players?search="+quote(name,safe="")+"&limit=25")
                misses+=1
                if data:
                    raw[k].append(dict(stage="player_registry",target=row,
                                       captured_at_utc=n.now().isoformat(),payload=data))
                    entries=data if isinstance(data,list) else data.get("players",data.get("results",data.get("data",[])))
                    matches=set()
                    for obj in entries or []:
                        if not isinstance(obj,dict) or not obj.get("player_id"):continue
                        labels=[obj.get(key) for key in ("name","player_name","display_name","canonical_name")]
                        for key in ("aliases","spellings","names","known_names","variants"):
                            if isinstance(obj.get(key),list):labels.extend(obj[key])
                        if norm(name) in {norm(v) for v in labels if isinstance(v,str)}:
                            matches.add(str(obj["player_id"]))
                    if len(matches)==1:
                        staged[row["mid"]]=next(iter(matches))
                        misses=0
                    if len(raw[k])>=25:flush(k)
        except Stop as exc:
            reason=str(exc)
        finally:
            for k in keys:flush(k)
            summary=dict(sha=sha,attempts=calls,remaining=left,reported=reported,
                         reason=reason,errors=errors,cdb_writes=0,preliminary_ids=len(staged))
            store(f"{ROOT}/{run}/stage.json.gz",staged)
            store(f"{ROOT}/{run}/summary.json.gz",summary)
            print(json.dumps(summary),flush=True)

if __name__=="__main__":
    main()
