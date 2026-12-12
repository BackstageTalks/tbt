from propline_score_pilot import (cdb,n,DAY,accounts,identity,norm,quote,read,store,Stop,
                                   Path,Counter,defaultdict,json,gzip,os,time,FIELDS,additions)
import httpx
from propline_serve_pilot import SOURCE
SERVE="research/propline-serve-pilot/2026-12-12/49037517713-1"
PREV="research/propline-paired-sets/2026-12-12/49038926426-1"
ROOT="research/propline-serve-targets/2026-12-12"


def main():
    keys=accounts(os.environ)
    if (set(keys)!={"B","M"} or n.REPO!="BackstageTalks/tbt-data" or
        n.now().date().isoformat()!=DAY or not n.allowed(n.now())):
        raise RuntimeError("scope")
    previous=read(PREV+"/summary.json.gz")
    left=previous["remaining"]
    if left!={"B":614,"M":618} or previous["errors"]:
        raise RuntimeError("prior stop")
    matches,sha=cdb.fetch_current(Path("history"))
    index=defaultdict(list)
    for m in matches:
        if m.is_completed:
            index[(m.scheduled_at.date().isoformat(),tuple(sorted(
                (norm(m.player1_name),norm(m.player2_name)))))].append(m)
    from propline_serve_pilot import new_fields
    import hashlib
    queue=read(ROOT+"/queue.json.gz")
    if hashlib.sha256(json.dumps(queue).encode()).hexdigest()!="6e1673023f5c347ad4822e588e428e67c6336ee8fa45f86915d39e6edded312b":
        raise RuntimeError("queue mismatch")
    targets={key:ms[0] for key,ms in index.items() if len(ms)==1 and
             cdb._is_target(ms[0],n.now()) and cdb.api_pro_gap_reason(ms[0]) is not None}
    staged=set()
    ids=set()
    players=set()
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
            for row in queue["events"]:
                if misses>=20:break
                key=(row["date"],tuple(row["pair"]))
                eid=row["event_id"]
                if key not in targets or eid in ids or not eid.isdigit():continue
                m=targets[key]
                if str(m.match_id)!=row["mid"]:continue
                ids.add(eid)
                data,k=request("events/"+eid+"/stats")
                misses+=1
                if data and data.get("commence_time") and identity(data)==key and str(data.get("id"))==eid:
                    raw[k].append(dict(stage="event_stats_probe",payload=data,
                                       captured_at_utc=n.now().isoformat()))
                    for player in key[1]:
                        stats={t["stat_type"]:t["stat_value"] for t in (data.get("stats") or [])
                               if norm(t.get("player_name") or "")==player}
                        fresh=new_fields(m,player,stats)-staged
                        if fresh:
                            staged.update(fresh)
                            misses=0
                    if len(raw[k])>=25:flush(k)
            print("event gains",len(staged),dict(calls),flush=True)
            misses=0
            for name in queue["players"]:
                if misses>=20:raise Stop("no_gain")
                player=norm(name)
                if player in players or not cdb._valid_name(name):continue
                players.add(player)
                data,k=request("players/"+quote(name,safe="")+"/games?limit=100&before=2026-12-01T00:00:00Z")
                misses+=1
                if data:
                    raw[k].append(dict(stage="player_game_stats_probe",player_name=name,
                                        captured_at_utc=n.now().isoformat(),payload=data))
                    for g in data.get("games") or []:
                        if not g.get("commence_time"):continue
                        key=identity(g)
                        if key not in targets or player not in key[1]:continue
                        fresh=new_fields(targets[key],player,g.get("stats") or {})-staged
                        if fresh:
                            staged.update(fresh)
                            misses=0
                    if len(raw[k])>=25:flush(k)
        except Stop as exc:
            reason=str(exc)
        finally:
            for k in keys:flush(k)
            summary=dict(sha=sha,attempts=calls,remaining=left,reported=reported,
                         reason=reason,errors=errors,cdb_writes=0,preliminary_fields=len(staged))
            store(f"{ROOT}/{run}/stage.json.gz",list(staged.values()))
            store(f"{ROOT}/{run}/summary.json.gz",summary)
            print(json.dumps(summary),flush=True)

if __name__=="__main__":
    main()
