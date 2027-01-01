"""Network-free exact receipt, window, writer, and one-shot claim contracts."""
from pathlib import Path


def test_night_followup_contract(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import copy, hashlib, json
    from datetime import datetime, timedelta
    from urllib.error import HTTPError
    import cdb_night_followup as m
    N=0
    def eq(g,w,label):
        nonlocal N
        assert g==w,(label,g,w)
        N+=1
    def reject(fn,label):
        nonlocal N
        try:fn()
        except (ValueError,HTTPError,KeyError,TypeError):N+=1;return
        raise AssertionError(label)
    def ts(s):return datetime.fromisoformat(s+'+00:00')
    now=ts('2026-12-26T02:25:00');head='a'*40
    parent=dict(id=101,path=m.PATH,head_branch='main',head_sha=head,display_title=m.PARENT_NAME,event='workflow_dispatch',run_attempt=1,status='completed',conclusion='success',created_at='2026-12-26T02:05:08Z',updated_at='2026-12-26T02:24:00Z')
    steps=[{'name':n,'conclusion':'success'} for n in ['Collect and verify under the canonical writer lock','Release owned canonical writer lock','Archive usage for the existing provider-day report']]
    jobs={'total_count':1,'jobs':[dict(name='auto',conclusion='success',started_at='2026-12-26T02:05:40Z',completed_at='2026-12-26T02:23:50Z',steps=steps)]}
    days=['2022-01-03','2022-01-04'];progress=json.dumps({'completed_days':days}).encode()
    manifest={'history-2022.parquet':{'sha256':'1'*64},'download_progress.json':{'sha256':hashlib.sha256(progress).hexdigest()}}
    report=dict(lane='auto',collection_error=None,completed_days=2,used_calls=2,reserved_calls=3,allocated_requests=3000,requests_including_retries=2,statistics_data_value={'new_statistic_values':10})
    proof=dict(status='VERIFIED',persisted_new_statistic_values=10,persisted_new_per_set_matches=0,persisted_enriched_matches=2,persisted_new_values_by_field={'a':10},repeat_new_values=0,partition_sha256={'history-2022.parquet':'1'*64})
    summary={**report,'opening_budget':{'phase':'night'},'persisted_new_values_by_field':proof['persisted_new_values_by_field']}
    budget=dict(schema=2,window=m.PROVIDER_BUDGET_WINDOW,provider_plan_limit=m.PROVIDER_PLAN_LIMIT,global_limit=m.GLOBAL_CEILING,reserved_provider_headroom=m.PROVIDER_RESERVE,next_reset_utc=m.next_provider_reset(now).isoformat(),global_spent=500,global_remaining=14000,spent={'history':400},remaining={'history':14000})
    shard=[dict(id=f'{i:032x}',attempted_at='2026-12-26T02:06:00+00:00',provider_day=m.day_key(now),workflow=m.PARENT_NAME,run_id=101,run_attempt=1,job='auto',provider='tennisapi1',endpoint='/api/tennis/event/{event}/statistics',event_id=str(i+1),status=200,cache_hit=False,outcome='data',rate_limit_remaining=14000,missing_rate_limit_header=False) for i in range(2)]
    eq(m.slot(now).phase,'night','slot')
    for t in ['2026-12-26T02:19:59','2026-12-26T02:35:00','2026-12-26T03:00:00']:eq(m.slot(ts(t)),None,t)
    eq(m.slot(ts('2026-07-26T01:20:00')).phase,'night','summer')
    eq(m.parent_info(parent,now,head),101,'parent')
    for k,v in [('path','other.yml'),('head_sha','b'*40),('head_branch','dev'),('event','push'),('display_title',m.CHILD_PREFIX+'x'),('run_attempt',2),('status','in_progress'),('conclusion','failure'),('created_at','2026-12-25T02:05:00Z'),('created_at','2026-12-26T02:04:59Z')]:reject(lambda:m.parent_info({**parent,k:v},now,head),k)
    m.parent_jobs(jobs,parent,now);N+=1
    bad=copy.deepcopy(jobs);bad['jobs'][0]['steps'].pop();reject(lambda:m.parent_jobs(bad,parent,now),'missing archive step')
    eq(m.receipt_values(report,proof,summary,manifest,2),(2,3),'receipt')
    for k,v in [('budget_stopped',1),('collection_error','Aborted'),('backfill_provider_error',1),('itf_daily_limit_reached',1),('reserved_calls',1),('allocated_requests',3001),('completed_days',3)]:
        rr={**report,k:v};ss={**summary,k:v};reject(lambda:m.receipt_values(rr,proof,ss,manifest,2),k)
    reject(lambda:m.receipt_values(report,proof,{**summary,'used_calls':3},manifest,2),'summary mismatched')
    reject(lambda:m.receipt_values(report,proof,summary,{'history-2022.parquet':{'sha256':'2'*64}},2),'drift')
    reject(lambda:m.receipt_values(report,{**proof,'repeat_new_values':False},summary,manifest,2),'boolean repeat')
    zero={**report,'statistics_data_value':{'new_statistic_values':0}}
    zero_proof={**proof,'status':'VERIFIED_NO_NEW_FIELDS','persisted_new_statistic_values':0,'persisted_enriched_matches':0,'persisted_new_values_by_field':{}}
    zero_sum={**zero,'opening_budget':{},'persisted_new_values_by_field':{}}
    reject(lambda:m.receipt_values(zero,zero_proof,zero_sum,manifest,2),'no useful')
    positive={**zero,'backfill_new_matches':8579,'backfill_days':80};positive_sum={**positive,'opening_budget':{},'persisted_new_values_by_field':{}}
    eq(m.receipt_values(positive,zero_proof,positive_sum,manifest,2),(2,3),'verified calendar')
    m.checked_shard(shard,day=m.day_key(now),run_id=101,used=2);N+=1
    for sh,used in [(shard[:1],2),([*shard,shard[0]],3),([{**shard[0],'provider':'other_rapidapi'},shard[1]],2),([{**shard[0],'run_id':102},shard[1]],2)]:reject(lambda:m.checked_shard(sh,day=m.day_key(now),run_id=101,used=used),'bad shard')
    eq(m.capacity(budget,now,3),600,'normal cap')
    b={**budget,'global_spent':4000,'global_remaining':10500,'spent':{'history':3900},'remaining':{'history':10500}}
    eq(m.capacity(b,now,2990),10,'chain cap')
    b={**budget,'global_spent':9990,'global_remaining':4510,'spent':{'history':9990},'remaining':{'history':4510}}
    eq(m.capacity(b,now,3),10,'night/day reserve cap')
    for k,v in [('global_remaining',1),('next_reset_utc','2026-12-25T22:09:00Z'),('schema',1),('global_limit',15000),('reserved_provider_headroom',0)]:reject(lambda:m.capacity({**budget,k:v},now,3),k)
    class G:
        def __init__(self):self.claims={};self.dispatches=[];self.rows=[parent];self.b=copy.deepcopy(budget);self.busy=False;self.calls=0;self.uncertain=False;self.stale=False
        def assert_head(self,h):assert h==head
        def public_get(self,path):
            if 'jobs?' in path:return jobs
            if path=='actions/runs/101':return parent
            if path=='actions/runs/202':return child_run
            raise AssertionError(path)
        def cdb_runs(self,now):return self.rows
        def check_runs(self,now,allowed):m.require({r['id'] for r in self.rows}==set(allowed),'duplicate')
        def check_writers(self,own=None,lock_owned=False):m.require(not self.busy,'busy')
        def archive_bytes(self,tag,names,immutable):
            if tag=='blinq-cdb-fill-auto-101-1':
                assert immutable is True
                return {k:json.dumps(v).encode() for k,v in zip(names,[proof,report,summary])}
            assert tag=='tbt-data-v1' and immutable is False
            return {'_tbt_bundle_manifest.json':json.dumps({'files':manifest}).encode(),'download_progress.json':progress}
        def shard(self,day,run_id):return shard
        def budget(self):
            self.calls+=1
            if self.stale and self.calls>=2:return {**self.b,'global_remaining':7}
            return self.b
        def atomic_claim(self,name,claim):
            m.require(name not in self.claims,'duplicate_claim')
            self.claims[name]=claim
        def read_claim(self,name):return self.claims[name]
        def dispatch(self,marker,cap):
            self.dispatches.append((marker,cap))
            if self.uncertain:raise ValueError('unknown_dispatch')
    def run(g,dry=False,override=None):return m.wrapper(g,parent_id=override,wrapper_id=303,head=head,dry=dry,clock=lambda:now,pause=lambda _:None)
    g=G();eq(run(g,True)['child_cap'],600,'dry cap');eq(len(g.claims),0,'dry no claim');eq(len(g.dispatches),0,'dry no dispatch')
    g=G();r=run(g);eq(len(g.claims),1,'apply atomic claim');eq(len(g.dispatches),1,'apply one')
    marker=r['marker'];eq(marker,'20261225-101-303','marker')
    reject(lambda:run(g),'duplicate wrapper');eq(len(g.dispatches),1,'no duplicate')
    g=G();g.uncertain=True;reject(lambda:run(g),'ambiguous dispatch');reject(lambda:run(g),'no repeat unknown');eq(len(g.dispatches),1,'unknown POST one only')
    g=G();g.stale=True;reject(lambda:run(g),'fresh budget drift after atomic claim');eq(len(g.dispatches),0,'claim but no dispatch')
    g=G();g.busy=True;reject(lambda:run(g),'writer busy');eq(len(g.claims),0,'no claim busy')
    g=G();g.rows.append({**parent,'id':102});reject(lambda:run(g),'two parents')
    reject(lambda:run(G(),override=102),'override mismatch')
    class Waiting(G):
        def __init__(self):super().__init__();self.t=ts('2026-12-26T02:05:00')
        def cdb_runs(self,n):
            if self.t < now:return [{**parent,'status':'in_progress','conclusion':None}]
            return [parent]
        def pause(self,_):self.t+=timedelta(minutes=5)
    g=Waiting();eq(m.wait_parent(g,None,head,lambda:g.t,g.pause),101,'waits for parent and window');eq(g.t,now,'no early dispatch')
    g=G();r=run(g);marker=r['marker']
    child_run={**parent,'id':202,'display_title':m.CHILD_PREFIX+marker,'created_at':'2026-12-26T02:25:00Z','status':'in_progress','conclusion':None};g.rows.append(child_run)
    eq(m.child(g,marker=marker,run_id=202,head=head,cap=600,execute=False,clock=lambda:now)['execute'],False,'child preflight')
    # A CDB publication after the wrapper's verified claim forces child HOLD.
    original_archive = g.archive_bytes
    def drifted(tag, names, immutable):
        data = original_archive(tag, names, immutable)
        if tag == 'tbt-data-v1':
            dirty = copy.deepcopy(manifest)
            dirty['history-2022.parquet']['sha256'] = '2'*64
            data['_tbt_bundle_manifest.json'] = json.dumps({'files':dirty}).encode()
        return data
    g.archive_bytes = drifted
    reject(lambda:m.child(g,marker=marker,run_id=202,head=head,cap=600,execute=True,clock=lambda:now,budget=budget),'parent bundle drift')
    eq(len(g.claims),1,'no execution claim on drift')
    g.archive_bytes = original_archive
    eq(m.child(g,marker=marker,run_id=202,head=head,cap=600,execute=True,clock=lambda:now,budget=budget)['execute'],True,'child execution claim')
    reject(lambda:m.child(g,marker=marker,run_id=202,head=head,cap=600,execute=True,clock=lambda:now,budget=budget),'repeat child blocked')
    reject(lambda:m.child(g,marker=marker,run_id=202,head=head,cap=601,execute=False,clock=lambda:now),'child extra cap')
    reject(lambda:m.child(g,marker=marker,run_id=202,head=head,cap=600,execute=False,clock=lambda:ts('2026-12-26T02:35:00')),'child cutoff')
    class Private(m.Gateway):
        def __init__(self):self.refs={};self.tags={};self.posts=[]; self.private=True
        def private_get(self,path):
            if path=='':return {'full_name':m.PRIVATE,'private':self.private,'visibility':'private' if self.private else 'public','default_branch':'main'}
            if path=='git/ref/heads/main':return {'object':{'sha':'a'*40}}
            if path.startswith('git/ref/tags/'):return self.refs[path.split('/')[-1]]
            return self.tags[path.split('/')[-1]]
        def private_post(self,path,body):
            self.posts.append((path,body))
            if path=='git/tags':
                sha=f'{len(self.posts):040x}';self.tags[sha]={'sha':sha,**body,'object':{'type':'commit'}};return {'sha':sha}
            name=body['ref'].split('/')[-1]
            if name in self.refs:raise HTTPError('https://synthetic.invalid',422,'occupied',None,None)
            ref={'ref':body['ref'],'object':{'sha':body['sha'],'type':'tag'}};self.refs[name]=ref;return ref
    p=Private();p.private=False;reject(lambda:p.atomic_claim(m.claim_name(marker),{'test':1}),'public claim blocked');eq(len(p.posts),0,'public no post')
    p=Private();p.atomic_claim(m.claim_name(marker),{'test':1});eq(p.read_claim(m.claim_name(marker)),{'test':1},'actual claim readback')
    reject(lambda:p.atomic_claim(m.claim_name(marker),{'test':2}),'actual duplicate ref');eq(p.read_claim(m.claim_name(marker)),{'test':1},'atomic first wins')
    import types
    sample=b'{"synthetic":true}'
    meta={'tag_name':'example','draft':False,'immutable':True,'assets':[{'name':'p.json','size':len(sample),'digest':'sha256:'+hashlib.sha256(sample).hexdigest()}]}
    class Temp:
        def __enter__(self):return '/synthetic'
        def __exit__(self,*a):pass
    class FakePath:
        def __init__(self,path):self.path=path
        def __truediv__(self,p):return FakePath(self.path+'/'+p)
        def read_bytes(self):return sample
    class Archive(m.Gateway):
        def __init__(self,metadata,rc=0):self.metadata=metadata;self.rc=rc;self.downloads=0
        def private_get(self,path):return self.metadata
        def private_runner(self,*a,**kw):self.downloads+=1;return types.SimpleNamespace(returncode=self.rc)
    old_temp=m.tempfile.TemporaryDirectory;old_path=m.Path;m.tempfile.TemporaryDirectory=Temp;m.Path=FakePath
    try:
        a=Archive(meta);eq(a.archive_bytes('example',['p.json'],True),{'p.json':sample},'exact asset digest')
        for bad in [{**meta,'draft':True},{**meta,'immutable':False},{**meta,'tag_name':'other'},{**meta,'assets':[]},{**meta,'assets':[meta['assets'][0]]*2},{**meta,'assets':[{**meta['assets'][0],'size':2*1024*1024+1}]}]:
            a=Archive(bad);reject(lambda:a.archive_bytes('example',['p.json'],True),'bad metadata');eq(a.downloads,0,'guard before download')
        for bad in [{**meta,'assets':[{**meta['assets'][0],'digest':'sha256:'+'0'*64}]},{**meta,'assets':[{**meta['assets'][0],'size':1}]}]:reject(lambda:Archive(bad).archive_bytes('example',['p.json'],True),'digest or size')
        reject(lambda:Archive(meta,1).archive_bytes('example',['p.json'],True),'download unavailable')
    finally:m.tempfile.TemporaryDirectory=old_temp;m.Path=old_path
    assert N == 91


def test_private_repository_metadata_url_has_no_trailing_slash(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import cdb_night_followup as m
    calls = []
    gateway = m.Gateway('fake-public', 'fake-private', 'fake-worker',
                        'https://synthetic.invalid/api/v1/internal/api-budget/reserve')
    monkeypatch.setattr(gateway, 'request', lambda url, token, **kw: calls.append((url, token)) or {})
    gateway.private_get('')
    gateway.private_get('git/ref/heads/main')
    assert calls == [('https://api.github.com/repos/BackstageTalks/tbt-data', 'fake-private'),
                     ('https://api.github.com/repos/BackstageTalks/tbt-data/git/ref/heads/main', 'fake-private')]


def test_verified_backfill_continuation():
    import cdb_night_followup as m
    report = dict(lane="auto", backfill_days=80, backfill_new_matches=11974)
    created = m.instant("2026-12-26T02:05:23Z")
    now = m.instant("2026-12-26T02:20:24Z")
    assert m.should_continue(created, now, report)
    assert not m.should_continue(created, m.instant("2026-12-26T02:35:00Z"), report)
    assert not m.should_continue(m.instant("2026-12-26T01:05:00Z"), now, report)
    for k, v in (("backfill_new_matches", 0), ("budget_stopped", 1),
                 ("backfill_provider_error", 1), ("lane", "itf")):
        assert not m.should_continue(created, now, {**report, k: v})


def test_planner_requires_verified_receipt_even_on_successful_cutoff():
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/cdb-fill.yml").read_text()
    collect = workflow.split("id: collect\n", 1)[1].split("- name: Release owned", 1)[0]
    assert collect.rindex("exit 0") < collect.index('python scripts/cdb_fill_proof.py') < collect.index('echo "verified=true"')
    assert "steps.collect.outputs.verified == 'true'" in workflow.split("id: continue_plan", 1)[1]


def test_active_inventory_bounded_and_stable():
    import cdb_night_followup as m
    from unittest import TestCase
    check = TestCase()
    status = "in_progress"
    path = f"actions/runs?status={status}&per_page=100"
    rows = [{"id": i, "status": status, "path": ".github/workflows/test.yml"}
            for i in range(1, 202)]

    def responder(entries, override=None):
        calls = []
        def get(url):
            calls.append(url)
            page = int(url.split("&page=")[-1]) if "&page=" in url else 1
            reply = {"total_count": len(entries),
                     "workflow_runs": entries[(page - 1) * 100:page * 100]}
            return override(reply, page, len(calls)) if override else reply
        return get, calls

    get, calls = responder(rows)
    assert m.active_inventory(get, status) == rows
    assert calls == [path, path + "&page=2", path + "&page=3"] * 2
    for n in (0, 100):
        get, calls = responder(rows[:n])
        assert m.active_inventory(get, status) == rows[:n]
        assert calls == [path]

    def change_total(reply, page, n):
        if page == 2:
            reply["total_count"] += 1
        return reply

    def missing_row(reply, page, n):
        if page == 2:
            reply["workflow_runs"] = reply["workflow_runs"][:-1]
        return reply

    def repeat_id(reply, page, n):
        if page == 2:
            reply["workflow_runs"][0] = rows[0]
        return reply

    def moving_path(reply, page, n):
        if n == 4:
            reply["workflow_runs"][0] = {**rows[0], "path": ".github/workflows/data.yml"}
        return reply

    def moving_identity(reply, page, n):
        if n == 4:
            reply["workflow_runs"][0] = {**rows[0], "id": 999}
        return reply

    def wrong_status(reply, page, n):
        reply["workflow_runs"][0] = {**rows[0], "status": "queued"}
        return reply

    for override, label in ((change_total, "incomplete"), (missing_row, "incomplete"),
                            (repeat_id, "invalid"), (moving_path, "moving"),
                            (moving_identity, "moving"), (wrong_status, "invalid")):
        get, calls = responder(rows, override)
        with check.assertRaisesRegex(ValueError, f"{label}_active_in_progress_inventory"):
            m.active_inventory(get, status)

    get, calls = responder(rows, lambda r, p, n: {**r, "total_count": 301})
    with check.assertRaisesRegex(ValueError, "incomplete_active_in_progress_inventory"):
        m.active_inventory(get, status)
    assert calls == [path]


def test_inventory_diagnostics_do_not_relax_parent_guards():
    import cdb_night_followup as m
    from unittest import TestCase
    check = TestCase()
    for key, scope in (("jobs", "parent_jobs"), ("workflow_runs", "night_parent")):
        with check.assertRaisesRegex(ValueError, f"incomplete_{scope}_inventory"):
            m.records({"total_count": 101, key: [{}] * 100}, key, scope)
        with check.assertRaisesRegex(ValueError, f"invalid_{scope}_inventory"):
            m.records({"total_count": 1, key: [None]}, key, scope)
    assert m.records({"total_count": 0, "workflow_runs": []},
                     "workflow_runs", "night_parent") == []


def test_active_writer_on_second_page_blocks_gateway(monkeypatch):
    import cdb_night_followup as m
    from unittest import TestCase
    monkeypatch.setattr(m, "read_cdb_writer_lock", lambda *args: [])
    rows = [{"id": i, "status": "queued", "path": ".github/workflows/test.yml"}
            for i in range(1, 102)]
    rows[-1]["path"] = ".github/workflows/cdb-fill.yml"

    class Fake(m.Gateway):
        def __init__(self):
            self.private = "synthetic"

        def public_get(self, path):
            if "status=queued" not in path:
                return {"total_count": 0, "workflow_runs": []}
            return {"total_count": len(rows),
                    "workflow_runs": rows[100:] if "&page=2" in path else rows[:100]}

    with TestCase().assertRaisesRegex(ValueError, "queued_or_active_writer"):
        Fake().check_writers()
    rows[-1]["path"] = ".github/workflows/test.yml"
    Fake().check_writers()
