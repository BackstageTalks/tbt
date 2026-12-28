"""One-shot private in-memory CDB marginal-yield check; aggregate stdout only."""
from __future__ import annotations
import collections as C, datetime as dt, json, os, re, sys, time, unicodedata
from pathlib import Path
from urllib.request import build_opener,Request,HTTPRedirectHandler
from urllib.parse import urlencode
from urllib.error import HTTPError
HOST='scoraline-tennis-esports-api.p.rapidapi.com'
CAP=30; LIMIT=500
MET=('aces','double_faults')
UTC=dt.timezone.utc
class Stop(Exception):pass
class NoRedirect(HTTPRedirectHandler):
 def redirect_request(self,*a,**k):return None
def check(ok,why):
 if not ok:raise Stop(why)
def norm(s):
 if not isinstance(s,str):return ()
 t=''.join(c for c in unicodedata.normalize('NFKD',s.casefold().replace('ł','l')) if not unicodedata.combining(c))
 return tuple(sorted(re.findall(r'[^\W_]+',t,re.UNICODE)))
def ts(v):
 t=dt.datetime.fromisoformat(str(v).replace('Z','+00:00'))
 return t.astimezone(UTC) if t.tzinfo else None
def names_key(d,names):
 n=[norm(x) for x in names]
 return (d,tuple(sorted(n))) if len(n)==2 and all(len(x)>=2 and all(len(y)>1 for y in x) for x in n) and n[0]!=n[1] else None
def val(v):
 if type(v) in (int,float) and v>=0 and int(v)==v:return int(v)
 if isinstance(v,str) and v.isdigit():return int(v)
 return None
def valid_score(a,b):return a in (0,1,2,3) and b in (0,1,2,3) and max(a,b) in (2,3) and min(a,b)<max(a,b)
def cdb_score(st):
 a,b=val(st.get('p1_sets_won')),val(st.get('p2_sets_won'))
 if valid_score(a,b) if a is not None and b is not None else False:return a,b
 pairs=[(val(st.get(f'p1_set{i}_games')),val(st.get(f'p2_set{i}_games'))) for i in range(1,6)]
 pairs=[(a,b) for a,b in pairs if a is not None and b is not None]
 if not pairs or any(not(max(a,b)==6 and min(a,b)<=4 or max(a,b)==7 and min(a,b) in (5,6)) for a,b in pairs):return None
 a,b=sum(x>y for x,y in pairs),sum(y>x for x,y in pairs)
 return (a,b) if valid_score(a,b) else None
def tour_norm(s):
 return set(norm(s)) - {'itf','men','women','singles','mens','womens','tournament','atp','wta','challenger','qualifying','qualification'}
def tournament_agree(a,b):
 x,y=tour_norm(a),tour_norm(b)
 return bool(x and y and (x<=y or y<=x))
def group_rows(path):
 import pandas as pd
 from tbt.services.tiers import tier_of
 rows=pd.read_parquet(path).to_dict('records');by=C.defaultdict(list);counts=C.Counter()
 for r in rows:
  try:
   tier=tier_of(r)
   if tier in ('doubles','unclassified'):continue
   if str(r.get('status','')).lower() not in ('finished','completed'):continue
   ids=[str(r.get('player1_id')),str(r.get('player2_id'))]
   winner=str(r.get('winner_id'))
   if ids[0]==ids[1] or winner not in ids:continue
   t=ts(r['scheduled_at'])
   if t is None or t.year!=2026 or t>=dt.datetime.now(UTC):continue
   d=t.date().isoformat()
   nm=[r['player1_name'],r['player2_name']]
   k=names_key(d,nm)
   if not k:continue
   st=json.loads(r.get('stats_json') or '{}')
   sc=cdb_score(st)
   if not sc or ids[int(sc[1]>sc[0])]!=winner:continue
   miss=[f'p{i}_{field}' for i in (1,2) for field in MET if st.get(f'p{i}_{field}') is None]
   o={'key':k,'names':nm,'tournament':r.get('tournament'),'score':sc,'winner':winner,'ids':ids,'tier':tier,'st':st,'missing':miss}
   by[d].append(o)
   if tier in ('ITF-M','ITF-W') and miss:counts[d]+=1
  except Exception:continue
 # Six deterministic, spread dates. At least one date per July-Dec month, others by gaps.
 chosen=[]
 for month in ('2026-07','2026-08','2026-09','2026-10','2026-11','2026-12'):
  c=[d for d in counts if d.startswith(month)]
  if c:chosen.append(max(c,key=lambda d:(counts[d],d)))
 for d,_ in counts.most_common():
  if len(chosen)==6:break
  if d not in chosen:chosen.append(d)
 return by,chosen,counts
def event(x):
 try:
  if x.get('sport') not in ('tennis',None) or x.get('status')!='finished' or x.get('status_detail') in ('walkover','retired','cancelled','canceled'):return None
  p={z['side']:z for z in x['participants']}
  if len(x['participants'])!=2 or set(p)!= {'home','away'} or any(z.get('type') not in ('player',None) for z in p.values()):return None
  h,a=p['home'],p['away']
  t=ts(x['scheduled_start'])
  if t is None:return None
  k=names_key(t.date().isoformat(),[h.get('name'),a.get('name')])
  sc=val(h.get('score')),val(a.get('score'))
  if not k or None in sc or not valid_score(*sc):return None
  eid=x['id'];ids=[h['participant_id'],a['participant_id']]
  if type(eid)is not int or eid<=0 or ids[0]==ids[1] or any(type(v)is not int or v<=0 for v in ids):return None
  if x.get('winner_participant_id')!=ids[int(sc[1]>sc[0])]:return None
  return {'id':eid,'key':k,'names':[h['name'],a['name']],'ids':ids,'score':sc,'tournament':x.get('tournament'),'detail':x.get('has_match_detail') is True or x.get('has_detail') is True}
 except Exception:return None
def align(o,e):
 rev=norm(o['names'][0])==norm(e['names'][1])
 if e['key']!=o['key'] or tuple(o['score'])!=(e['score'][::-1] if rev else e['score']):return None
 if not tournament_agree(o['tournament'],e['tournament']):return None
 return rev
def stats_pairs(doc):
 result=C.defaultdict(set);recognized=C.Counter()
 allowed={'aces':'aces','ace':'aces','doublefaults':'double_faults','doublefault':'double_faults','firstserve':'first_serve','firstservepointswon':'first_serve_points_won','secondservepointswon':'second_serve_points_won','breakpointssaved':'break_points_saved','breakpointsconverted':'break_points_converted','returnpointswon':'return_points_won','servicepointswon':'service_points_won','totalpointswon':'total_points_won'}
 def walk(node,scope=None):
  if isinstance(node,list):
   for item in node:walk(item,scope)
  elif isinstance(node,dict):
   period=node.get('period',scope)
   if isinstance(period,str) and period.lower() not in ('all','match','total','fulltime','full time','overall'):return
   if period is not None and not isinstance(period,str):return
   label=next((node.get(k) for k in ('name','label','key','statistic','stat_type','type') if isinstance(node.get(k),str)),None)
   m=allowed.get(re.sub(r'[^a-z]','',label.lower())) if label else None
   if m:
    recognized[m]+=1
    if m in MET:
     h,a=node.get('home'),node.get('away')
     if h is None:h=node.get('homeValue',node.get('home_value'))
     if a is None:a=node.get('awayValue',node.get('away_value'))
     hv,av=val(h),val(a)
     if hv is not None and av is not None:result[m].add((hv,av))
   for v in node.values():
    if isinstance(v,(list,dict)):walk(v,period)
 walk(doc.get('statistics',[]))
 return {k:next(iter(v)) for k,v in result.items() if len(v)==1},set(recognized),sum(len(v)>1 for v in result.values())
class Client:
 def __init__(self,k):
  self.k=k;self.op=build_opener(NoRedirect());self.calls=0;self.remaining=None
 def get(self,path,q=None):
  check(self.calls<CAP and (self.remaining is None or self.remaining>0),'cap_or_remaining_stop')
  if self.calls:time.sleep(1)
  self.calls+=1
  u='https://'+HOST+path+('?' + urlencode(q) if q else '')
  try:
   with self.op.open(Request(u,headers={'Accept':'application/json','X-RapidAPI-Key':self.k,'X-RapidAPI-Host':HOST}),timeout=20) as r:
    check(r.status==200,'unexpected_http');check(r.headers.get('x-rapidapi-mock-response','false').lower()=='false','mock_response')
    lim,rem=r.headers.get('x-ratelimit-requests-limit',''),r.headers.get('x-ratelimit-requests-remaining','')
    check(lim.isdigit() and rem.isdigit() and int(lim)==LIMIT and 0<=int(rem)<LIMIT,'quota_header_unverified')
    check(self.remaining is None or int(rem)<self.remaining,'quota_not_decremented')
    self.remaining=int(rem)
    for p in ('x-rate-limit-rapid-free-plans-hard-limit',):
     a,b=r.headers.get(p+'-limit'),r.headers.get(p+'-remaining')
     if a is not None or b is not None:
      check(a is not None and b is not None and a.isdigit() and b.isdigit() and 0<=int(b)<=int(a),'free_header_unverified')
      self.remaining=min(self.remaining,int(b))
    raw=r.read(8_000_001);check(len(raw)<=8_000_000,'oversize');return json.loads(raw)
  except HTTPError as e:raise Stop('http_'+str(e.code)) from None
  except Stop:raise
  except Exception:raise Stop('transport_schema_error') from None
def selftest():
 o={'key':('2026-12-01',( ('alice','example'),('bob','sample'))),'names':['Alice Example','Bob Sample'],'tournament':'ITF M15 City Men','score':(2,0)}
 e={'key':o['key'],'names':['Bob Sample','Alice Example'],'tournament':'M15 City','score':(0,2)}
 assert align(o,e) is True
 assert align(o,{**e,'score':(1,2)}) is None
 s={'statistics':[{'period':'ALL','groups':[{'statisticsItems':[{'name':'Aces','home':'4','away':6},{'name':'Double Faults','home':2,'away':1}]}]},{'period':'1ST','statisticsItems':[{'name':'Aces','home':2,'away':3}]}]}
 p,l,c=stats_pairs(s);assert p=={'aces':(4,6),'double_faults':(2,1)} and c==0
 assert cdb_score({'p1_set1_games':6,'p2_set1_games':4,'p1_set2_games':6,'p2_set2_games':2})==(2,0)
 print('SYNTHETIC PASS')
def main():
 if sys.argv[1:]==['--self-test']:selftest();return
 token=os.environ.get('RAPIDAPI_KEY');check(bool(token),'secret_missing')
 by,dates,counts=group_rows(Path(os.environ['RUNNER_TEMP'])/'scora-cdb'/'history-2026.parquet')
 check(bool(dates),'no_verified_target_dates')
 c=Client(token);summary=C.Counter();labels=C.Counter();adds=C.Counter();selected={};ids_seen=set();status=None
 try:
  for day in dates:
   # Request only public date windows, never private match records.
   d=c.get('/v1/events',{'sport':'tennis','status':'finished','date_from':day,'order':'asc','limit':200})
   check(isinstance(d,dict) and isinstance(d.get('events'),list) and len(d['events'])<=200,'invalid_list')
   i=C.defaultdict(list)
   for o in by[day]:i[o['key']].append(o)
   source=C.defaultdict(list)
   for x in d['events']:
    e=event(x)
    if e and e['key'][0]==day:source[e['key']].append(e)
   summary['discovery_calls']+=1;summary['date_gap_targets']+=counts[day]
   for k,m in source.items():
    if len(m)!=1 or len(i[k])!=1:continue
    e,o=m[0],i[k][0]
    rev=align(o,e)
    if rev is None:continue
    if e['id'] in ids_seen:continue
    ids_seen.add(e['id'])
    if o['tier'] in ('ITF-M','ITF-W') and o['missing']:
     summary['gap_linked']+=1;selected[e['id']]=(o,e,rev,'gap')
    elif not o['missing'] and o['tier'] in ('ITF-M','ITF-W','Challenger','ATP 250','WTA 250'):
     selected[e['id']]=(o,e,rev,'control')
  gaps=[z for z in selected.values() if z[3]=='gap']
  controls=[z for z in selected.values() if z[3]=='control']
  chosen=[]
  for t in ('ITF-M','ITF-W'):
   x=[z for z in gaps if z[0]['tier']==t]
   chosen+=x[:10]
  chosen+=controls[:4]
  for o,e,rev,kind in chosen[:24]:
   card=c.get('/v1/event/'+str(e['id']))
   summary[kind+'_details']+=1
   detail=event(card) if isinstance(card,dict) else None
   if not detail or detail['id']!=e['id'] or detail['ids']!=e['ids'] or detail['key']!=e['key'] or align(o,detail)!=rev:summary['detail_identity_rejected']+=1;continue
   p,l,amb=stats_pairs(card);summary['ambiguous_stat_fields']+=amb
   if l:summary['statistics_nonempty_recognized']+=1
   for v in l:labels[v]+=1
   if not p:summary[kind+'_empty_aces_df']+=1;continue
   conflict=False;new=[]
   for field,pair in p.items():
    if rev:pair=pair[::-1]
    for j,value in enumerate(pair,1):
     f=f'p{j}_{field}';old=o['st'].get(f)
     if old is None:new.append(f)
     elif val(old)!=value:conflict=True
   if conflict:summary[kind+'_count_conflict']+=1;continue
   summary[kind+'_verified_stats']+=1
   if new:
    summary['matches_with_new_values']+=1
    for f in new:adds[f.split('_',1)[1]]+=1
 except Stop as e:status=str(e)
 print(json.dumps({'calls':c.calls,'remaining':c.remaining,'stop':status,'counts':dict(summary),'recognized_fields':dict(labels),'new_null_cells':dict(adds),'read_only':True},sort_keys=True),flush=True)
if __name__=='__main__':
 try:main()
 except Stop as e:print(json.dumps({'stop':str(e),'calls':0}))
 except Exception:print('{"stop":"local_validation_error"}')
