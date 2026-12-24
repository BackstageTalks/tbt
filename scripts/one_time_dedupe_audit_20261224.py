import argparse, hashlib, json, random, shutil
from collections import Counter
from pathlib import Path
import pandas as pd
from cdb_dedupe_score_twins import _name, round_key, rounds_agree, event_agrees, set_scores
from cdb_dedupe_hist_js import _stats, _swap

p=argparse.ArgumentParser();p.add_argument('root',type=Path);args=p.parse_args();root=args.root
history=root/'history'; stage=root/'stage'; e=root/'evidence';e.mkdir(exist_ok=True)
report=json.loads((stage/'report.json').read_text()); rows=[json.loads(line) for line in (stage/'stage.jsonl').read_text().splitlines() if line.strip()]
counts=Counter(); samples=[]; rng=random.Random(24122026)
for year in report['changed_years']:
    plan=[x for x in rows if x['utc_year']==year]; frame=pd.read_parquet(history/f'history-{year:04d}.parquet',columns=['match_id','scheduled_at','tour','player1_id','player2_id','player1_name','player2_name','winner_id','round_name','tournament','tournament_level','stats_json','provider_context_json','player1_rank','player2_rank'])
    wanted={x[k] for x in plan for k in ('remove_id','keep_id')}; index={str(r.match_id):r for r in frame[frame.match_id.astype(str).isin(wanted)].itertuples(index=False)}
    random_ids={x['remove_id'] for x in rng.sample(plan,min(100,len(plan)))}
    for r in plan:
        a,b=index[r['remove_id']],index[r['keep_id']]; gap=abs(pd.Timestamp(a.scheduled_at)-pd.Timestamp(b.scheduled_at)); na=(_name(a.player1_name),_name(a.player2_name)); nb=(_name(b.player1_name),_name(b.player2_name)); reversed_names=na==nb[::-1]; names=bool(all(na) and na[0]!=na[1] and (na==nb or reversed_names)); sa,sb=_stats(a.stats_json) or {},_stats(b.stats_json) or {}; sa=_swap(sa) if reversed_names else sa
        A={str(a.player1_id):na[0],str(a.player2_id):na[1]}.get(str(a.winner_id)); B={str(b.player1_id):nb[0],str(b.player2_id):nb[1]}.get(str(b.winner_id)); scores=(set_scores(sa),set_scores(sb)); exact_sets=scores[0] is not None and scores[0]==scores[1]
        reasons=[]
        if not names or not A or A!=B:reasons.append('identity')
        if not exact_sets:reasons.append('set_scores')
        if not rounds_agree(round_key(a.round_name),round_key(b.round_name)):reasons.append('round')
        if not event_agrees(a,b):reasons.append('event')
        if gap>=pd.Timedelta(days=5):reasons.append('gap_ge_5d')
        # Do not infer editions from a matching place label. Keep raw source evidence for review.
        if str(a.tournament).strip().lower()!=str(b.tournament).strip().lower():reasons.append('edition_label_differs')
        if r.get('unmoved_context'):reasons.append('unmoved_context')
        key=str(year);counts[key+':pairs']+=1
        for reason in reasons:counts[key+':'+reason]+=1
        selected=r['remove_id'] in random_ids
        if selected:counts[key+':random_sample']+=1
        if selected or gap>=pd.Timedelta(days=5):
            def detail(x,stats):return dict(id=str(x.match_id),scheduled_at=str(x.scheduled_at),players=[str(x.player1_name),str(x.player2_name)],winner_id=str(x.winner_id),player_ids=[str(x.player1_id),str(x.player2_id)],tour=str(x.tour),tournament=str(x.tournament),round=str(x.round_name),sets=set_scores(stats))
            samples.append(dict(year=year,policy=r['policy'],random_sample=selected,gap_hours=gap.total_seconds()/3600,reasons=reasons,removed=detail(a,_stats(a.stats_json) or {}),kept=detail(b,sb)))
    del frame,index
# Exact source-partition restoration to disposable copy, not a backup in remote canonical release.
names=['history_manifest.json','_tbt_bundle_manifest.json']+[f'history-{y:04d}.parquet' for y in report['changed_years']]
def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
restore=root/'restore';restore.mkdir(exist_ok=True); restored={}
for name in names:
    a=history/name; b=restore/name
    shutil.copyfile(a,b); restored[name]=digest(a)==digest(b)
assert all(restored.values())
(e/'audit-summary.json').write_text(json.dumps({'counts':dict(counts),'sample_size':len(samples),'restore_match':restored,'production_mutated':False,'provider_requests':0,'source_manifest':digest(history/'_tbt_bundle_manifest.json')},sort_keys=True,indent=2))
(e/'sample.json').write_text(json.dumps(samples,ensure_ascii=False))
print(json.dumps({'counts':dict(counts),'sample_size':len(samples),'restore_match':all(restored.values()),'production_mutated':False,'provider_requests':0},sort_keys=True))
