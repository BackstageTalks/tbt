from propline_score_pilot import (cdb,n,DAY,accounts,identity,norm,quote,read,store,Stop,
                                   Path,Counter,defaultdict,json,gzip,os,time,FIELDS,additions)
import httpx
from propline_serve_pilot import SOURCE
SERVE="research/propline-serve-pilot/2026-12-12/49037517713-1"
ROOT="research/propline-paired-sets/2026-12-12"


def main():
    keys=accounts(os.environ)
    if (set(keys)!={"B","M"} or n.REPO!="BackstageTalks/tbt-data" or
        n.now().date().isoformat()!=DAY or not n.allowed(n.now())):
        raise RuntimeError("scope")
    previous=read(SERVE+"/summary.json.gz")
    left=previous["remaining"]
    if left!={"B":638,"M":642} or previous["errors"]:
        raise RuntimeError("prior stop")
    matches,sha=cdb.fetch_current(Path("history"))
    index=defaultdict(list)
    for m in matches:
        if m.is_completed:
            index[(m.scheduled_at.date().isoformat(),tuple(sorted(
                (norm(m.player1_name),norm(m.player2_name)))))].append(m)
    targets={key:ms[0] for key,ms in index.items() if len(ms)==1 and
             len(set(key[1]))==2 and all(cdb._valid_name(p) for p in key[1]) and
             ms[0].best_of in (3,None) and cdb.api_pro_gap_reason(ms[0]) is not None and
             any((ms[0].stats or {}).get(f) is None for f in FIELDS) and
             "2026-05-21"<=key[0]<"2026-12-01"}
    known={r["match_id"] for r in read(SOURCE+"/stage.json.gz")}
    targets={key:m for key,m in targets.items() if str(m.match_id) not in known}
    pairs=defaultdict(dict)
    ids=defaultdict(set)
    queried=set()
    pending=[]
    staged={}
    def accept(record):
        player=norm(record["player_name"])
        queried.add(player)
        for g in record["payload"].get("games",[]):
            if not g.get("commence_time") or not isinstance(g.get("stats"),dict):
                continue
            key=identity(g)
            eid=str(g.get("event_id") or "")
            if key not in targets or player not in key[1] or not eid.isdigit():
                continue
            m=targets[key]
            if (m.stats or {}).get("total_games") is None:
                continue
            if not all(f"set_{i}_games" in g["stats"] for i in (1,2)):
                continue
            ids[key].add(eid)
            pairs[key][player]=g["stats"]
            if len(pairs[key])==1:
                pending.append(next(x for x in key[1] if x!=player))
            else:
                rows=[dict(player_name=p,stat_type=f,stat_value=v) for p,s in pairs[key].items()
                      for f,v in s.items()]
                delta=additions(m,rows)
                if delta and len(ids[key])==1:
                    staged[str(m.match_id)]=dict(match_id=str(m.match_id),stats=delta,event_id=eid)
                else:
                    staged.pop(str(m.match_id),None)
    for entry in n.github(SERVE):
        if entry["name"].startswith(("B-","M-")):
            for record in read(entry["path"])["records"]:
                accept(record)
    print("prior pairs",len(staged),flush=True)
    weights=Counter()
    names={}
    for key,m in targets.items():
        if (m.stats or {}).get("total_games") is None:
            continue
        for name in (m.player1_name,m.player2_name):
            player=norm(name)
            names[player]=name
            if player not in queried:
                weights[player]+=1+3*str(m.tournament_level).lower().startswith(("atp","wta","challenger"))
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
            while weights and misses<20:
                player=pending.pop() if pending else weights.most_common(1)[0][0]
                if player not in weights:continue
                del weights[player]
                if player in queried:continue
                name=names[player]
                data,k=request("players/"+quote(name,safe="")+"/games?limit=100&before=2026-12-01T00:00:00Z")
                misses+=1
                if data:
                    record=dict(stage="player_game_stats_probe",player_name=name,
                                captured_at_utc=n.now().isoformat(),payload=data)
                    raw[k].append(record)
                    before=len(staged)
                    accept(record)
                    if len(staged)>before:misses=0
                    if len(raw[k])>=25:flush(k)
            print("paired",len(staged),dict(calls),flush=True)
            # Distinct unqueried fixtures after the prior score run stopped in May.
            misses=0
            seen=set()
            for lane in ("B","M"):
                if misses>=20:break
                for num in range(1,5):
                    batch=read(f"{SOURCE}/{lane}/{num}.json.gz")
                    for e in batch[0]["payload"]:
                        if not e.get("commence_time"):continue
                        key=identity(e)
                        eid=str(e["id"])
                        if (key not in targets or not eid.isdigit() or eid in seen or
                            key[0]<"2026-11-01" or (targets[key].stats or {}).get("total_games") is not None):
                            continue
                        if misses>=20:raise Stop("no_gain")
                        seen.add(eid)
                        data,k=request("events/"+eid+"/stats")
                        misses+=1
                        if data and identity(data)==key and str(data.get("id"))==eid:
                            raw[k].append(dict(stage="event_stats_probe",payload=data,
                                               captured_at_utc=n.now().isoformat()))
                            m=targets[key]
                            delta=additions(m,data.get("stats") or [])
                            if delta:
                                staged[str(m.match_id)]=dict(match_id=str(m.match_id),stats=delta,event_id=eid)
                                misses=0
                            if len(raw[k])>=25:flush(k)
        except Stop as exc:
            reason=str(exc)
        finally:
            for k in keys:flush(k)
            summary=dict(sha=sha,attempts=calls,remaining=left,reported=reported,
                         reason=reason,errors=errors,cdb_writes=0,paired=len(staged))
            store(f"{ROOT}/{run}/stage.json.gz",list(staged.values()))
            store(f"{ROOT}/{run}/summary.json.gz",summary)
            print(json.dumps(summary),flush=True)

if __name__=="__main__":
    main()
