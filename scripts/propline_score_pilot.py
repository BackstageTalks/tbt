"""Single authorized supplemental 2026 score capture. Research staging only."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import os, json, time, gzip, base64
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import quote, urlencode
from urllib.error import HTTPError

import propline_nightly_cdb as cdb
import propline_nightly_closeout as n
from propline_evening_extra import accounts, store

DAY = "2026-12-12"
ROOT = "research/propline-score-weekly/" + DAY
norm = n.norm_text
FIELDS = [f"p{i}_set{j}_games" for i in (1, 2) for j in (1, 2)]


def read(path):
    obj = n.github(path)
    raw = base64.b64decode(obj["content"])
    if n.blob_sha(raw) != obj["sha"]:
        raise RuntimeError("archive checksum")
    return json.loads(gzip.decompress(raw))


def identity(e):
    dt = datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
    if not dt.tzinfo or dt > n.now() or e.get("status") != "final":
        return None
    return (dt.astimezone(timezone.utc).date().isoformat(),
            tuple(sorted((norm(e["home_team"]), norm(e["away_team"])))))


def additions(m, rows):
    names = [norm(m.player1_name), norm(m.player2_name)]
    scores = {}
    for r in rows:
        player = norm(r.get("player_name") or "")
        field = r.get("stat_type")
        if player not in names or field not in {f"set_{i}_games" for i in range(1, 6)}:
            continue
        key = (int(field[4]), names.index(player))
        value = r.get("stat_value")
        if type(value) not in (int, float) or not 0 <= value <= 7 or int(value) != value or key in scores:
            return {}
        scores[key] = int(value)
    sets = len(scores) // 2
    if sets not in (2, 3) or len(scores) != sets * 2 or m.best_of not in (3,None):
        return {}
    wins, games, stats = [0, 0], [0, 0], {}
    for j in range(1, sets + 1):
        a,b = (scores.get((j,i), -1) for i in (0,1))
        if min(a,b) < 0 or not ((max(a,b)==6 and min(a,b)<=4) or
                               (max(a,b)==7 and min(a,b) in (5,6))) or max(wins)>=2:
            return {}
        wins[int(b>a)] += 1
        for i,v in enumerate((a,b)):
            games[i] += v
            if j <= 2:
                stats[f"p{i+1}_set{j}_games"] = v
                label = "first" if j == 1 else "second"
                stats[f"p{i+1}_{label}_set_won"] = int(v == max(a,b))
    if max(wins)!=2 or (m.player1_id,m.player2_id)[wins.index(2)] != m.winner_id:
        return {}
    stats.update(total_sets=sets, total_games=sum(games), p1_games_won=games[0],
                 p2_games_won=games[1], p1_sets_won=wins[0], p2_sets_won=wins[1])
    old = m.stats or {}
    if any(old.get(k) is not None and old[k]!=v for k,v in stats.items()):
        return {}
    return {k:stats[k] for k in FIELDS if old.get(k) is None}


class Stop(Exception):
    pass


class Budget:
    def __init__(self, keys):
        self.keys = keys
        self.left = {"B":988, "M":991}
        self.calls = Counter()
        self.headers = {}
        self.errors=0
        self.paths = set()
        self.raw = defaultdict(list)
        self.run = os.environ["GITHUB_RUN_ID"] + "-" + os.environ["GITHUB_RUN_ATTEMPT"]

    def flush(self):
        for k, batch in self.raw.items():
            if batch:
                store(f"{ROOT}/{self.run}/{k}/{self.calls[k]}.json.gz", batch)
                batch.clear()

    def get(self,path):
        if path in self.paths:
            raise Stop("duplicate")
        self.paths.add(path)
        keys = [k for k in self.keys if self.left[k]>0]
        if not keys:
            raise Stop("limits")
        k = min(keys,key=lambda key:self.calls[key])
        time.sleep(0.25)
        now = n.now()
        if now.date().isoformat()!=DAY or not n.allowed(now):
            raise Stop("cutoff")
        self.calls[k]+=1
        self.left[k]-=1
        try:
            with urlopen(Request(n.API+"/sports/tennis/"+path, headers={
                    "X-API-Key":self.keys[k],"Accept":"application/json"}),timeout=25) as resp:
                left = int(resp.headers["X-Daily-Remaining"])
                reset = int(resp.headers["X-Daily-Reset"])
                if not 0<=left<=1000 or reset!=1797120000 or reset<=time.time()+300:
                    raise Stop("quota")
                self.headers[k]=left
                self.left[k]=min(left,self.left[k])
                data=json.load(resp)
        except HTTPError as exc:
            if exc.code in (500,502,503,504):
                self.errors+=1
                if self.errors>=3:
                    raise Stop("repeated_server_errors")
                return None,k
            if exc.code==404:
                return None,k
            raise Stop("http_"+str(exc.code)) from None
        self.raw[k].append(dict(path=path,captured_at=n.now().isoformat(),payload=data))
        if len(self.raw[k])>=40 or path.startswith("scores"):
            self.flush()
        return data,k


def main():
    keys=accounts(os.environ)
    if (set(keys)!={"B","M"} or n.REPO!="BackstageTalks/tbt-data" or
        n.now().date().isoformat()!=DAY or not n.allowed(n.now())):
        raise RuntimeError("scope")
    for k,used in (("B",11),("M",9)):
        prev=read(f"research/propline-evening-extra/{DAY}/{k}/49035784428-1/summary.json.gz")
        if prev["attempts"]!=used or prev["stop"]!="zero_yield_20":
            raise RuntimeError("prior budget")
    matches,sha=cdb.fetch_current(Path("history"))
    index=defaultdict(list)
    for m in matches:
        if m.is_completed:
            index[(m.scheduled_at.date().isoformat(),tuple(sorted(
                (norm(m.player1_name),norm(m.player2_name)))))].append(m)
    targets={key:ms[0] for key,ms in index.items() if len(ms)==1 and
             len(set(key[1]))==2 and all(cdb._valid_name(p) for p in key[1]) and
             (ms[0].best_of==3 or (ms[0].best_of is None and (ms[0].stats or {}).get("total_sets") in (2,3))) and cdb.api_pro_gap_reason(ms[0]) is not None and
             any((ms[0].stats or {}).get(f) is None for f in FIELDS)}
    print("targets",len(targets),flush=True)
    prior=read("research/propline-score-pilot/2026-12-12/49036515773-1/summary.json.gz")
    if prior["reason"]!="http_504" or prior["attempts"]!={"B":1}:
        raise RuntimeError("unexpected balance")
    b=Budget(keys)
    store(ROOT+"/claim.json.gz",dict(run=b.run,sha=sha,limits=b.left))
    staged={}
    counts=Counter()
    reason="completed"
    try:
        # Distinct historical date windows. No overlap with today's 3-day scan.
        ids=defaultdict(set)
        events={}
        start=datetime(2026,12,8,tzinfo=timezone.utc)
        for j in range(50):
            end=start-timedelta(days=7*j)
            first=max(end-timedelta(days=6),datetime(2026,1,1,tzinfo=timezone.utc))
            if first>end:
                break
            lo,hi=first.date().isoformat(),end.date().isoformat()
            data,k=b.get("scores?"+urlencode(dict(date_from=lo,date_to=hi)))
            if data is None:
                if b.errors>=2: break
                continue
            rows=n.unpack(data,("scores","events","data","results"))
            for e in rows:
                if not isinstance(e,dict) or not e.get("commence_time") or not str(e.get("id","")).isdigit():
                    continue
                key=identity(e)
                if key in targets and lo<=key[0]<=hi:
                    eid=str(e["id"])
                    ids[key].add(eid)
                    events[eid]=key
            print(lo,hi,len(rows),len(ids),flush=True)
            if j>=19 and not ids:
                break
        queue=[(key,next(iter(v))) for key,v in ids.items() if len(v)==1]
        queue.sort(key=lambda t: ((targets[t[0]].stats or {}).get("total_games") is not None,t[0]),reverse=True)
        misses=0
        for key,eid in queue:
            if events[eid]!=key:
                continue
            data,k=b.get(f"events/{eid}/stats")
            misses+=1
            if (isinstance(data,dict) and str(data.get("id"))==eid and
                identity(data)==key and isinstance(data.get("stats"),list)):
                m=targets[key]
                values=additions(m,data["stats"])
                if values:
                    staged[str(m.match_id)]=dict(match_id=str(m.match_id),stats=values,event_id=eid,lane=k)
                    counts[k]+=len(values)
                    misses=0
            if misses>=20:
                reason="20_without_verified_set_games"
                break
            if sum(b.calls.values())%100==0:
                print(dict(calls=b.calls,cells=counts),flush=True)
                store(f"{ROOT}/{b.run}/checkpoint-{sum(b.calls.values())}.json.gz",list(staged.values()))
        # Pull paired historical game logs in the most productive gaps.
        if not staged:
            used=set()
            paired=defaultdict(dict)
            history=Counter()
            names={}
            for key,m in targets.items():
                if key[0] >= "2026-12-01":
                    continue
                for name in (m.player1_name,m.player2_name):
                    history[norm(name)]+=1
                    names[norm(name)]=name
            misses=0
            priorities=[]
            while history and misses<20:
                player=priorities.pop() if priorities else history.most_common(1)[0][0]
                if player not in history:
                    continue
                del history[player]
                data,k=b.get("players/"+quote(names[player],safe="")+"/games?limit=100&before=2026-12-01T00:00:00Z")
                misses+=1
                if not data:
                    continue
                for game in data.get("games",[]):
                    if not game.get("commence_time") or not isinstance(game.get("stats"),dict):
                        continue
                    key=identity(game)
                    eid=str(game.get("event_id",""))
                    if key not in targets or player not in key[1] or not eid.isdigit():
                        continue
                    if not all(f"set_{j}_games" in game["stats"] for j in (1,2)):
                        continue
                    opposite=next(x for x in key[1] if x!=player)
                    if opposite in history:
                        priorities.append(opposite)
                    paired[key,eid][player]=game["stats"]
                    if len(paired[key,eid])==2:
                        rows=[dict(player_name=name,stat_type=f,stat_value=v)
                              for name,stats in paired[key,eid].items() for f,v in stats.items()]
                        m=targets[key]
                        values=additions(m,rows)
                        mid=str(m.match_id)
                        if values and mid not in staged:
                            staged[mid]=dict(match_id=mid,stats=values,event_id=eid,lane=k)
                            counts[k]+=len(values)
                            misses=0
    except Stop as exc:
        reason=str(exc)
    finally:
        b.flush()
        result=dict(sha=sha,attempts=b.calls,remaining=b.left,reported=b.headers,
                    reason=reason,matched=len(staged),candidate_cells=counts,cdb_writes=0)
        store(f"{ROOT}/{b.run}/stage.json.gz",list(staged.values()))
        store(f"{ROOT}/{b.run}/summary.json.gz",result)
        print(json.dumps(result),flush=True)


if __name__=="__main__":
    main()
