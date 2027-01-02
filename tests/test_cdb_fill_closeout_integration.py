"""Exercise exact downloader queue-handover block without provider or storage calls."""
import ast, os, json, textwrap
from pathlib import Path
from collections import Counter
from types import SimpleNamespace
from datetime import datetime, timezone
from tbt.providers import quota_clock as qm
from scripts.empty_event_order import EmptyEventOrder, selected_priority_year
from scripts.itf_enrichment_budget import ItfEnrichmentBudget, ItfEnrichmentCapReached
from tbt.providers.budget import RequestBudgetExceeded
from tbt.tour_scope import match_is_itf_like
import pytest
from scripts.download_tennis_history import critical_model_target

# The downloader is executed as a script in production (scripts/ on sys.path).
# The fixture executes the exact block and mocks the surrounding I/O.
s=Path(__file__).resolve().parents[1].joinpath('scripts/download_tennis_history.py').read_text();a=s.index('            queue_done = False');b=s.index('                if backfill_due and task == "rescan":',a)
source=textwrap.dedent(s[a:b])
# Compile the exact production construction of the deferred order, not a
# reimplemented test predicate, to ensure the new behavior is actually wired.
tree = ast.parse(s)
constructor = next(
    node for node in ast.walk(tree)
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
    and isinstance(node.value.func, ast.Name) and node.value.func.id == "EmptyEventOrder")
year_assignment = next(
    node for node in ast.walk(tree)
    if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
        and target.id == "selected_year" for target in node.targets)
    and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
    and node.value.func.id == "selected_priority_year")
target_assignment = next(
    node for node in ast.walk(tree)
    if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
        and target.id == "target_floor" for target in node.targets))
order_source = compile(ast.Module(body=[year_assignment, target_assignment, constructor], type_ignores=[]),
                       "<downloader order construction>", "exec")
# Execute the actual caller predicate (not a test-only lambda). Its only
# dependency is the real tour classifier.
continuation = next(
    node for node in tree.body if isinstance(node, ast.FunctionDef)
    and node.name == "_continue_regular_after_itf_cap")
exec(compile(ast.Module(body=[continuation], type_ignores=[]),
             "<downloader local ITF cap continuation>", "exec"), globals())

def exact_order(rows, stored, instant):
    namespace = dict(os=os, EmptyEventOrder=EmptyEventOrder,
                     selected_priority_year=selected_priority_year,
                     statistics_candidates=rows, matches=stored, clock=instant,
                     provider_history_phase=qm.history_window, target_model_only=False)
    exec(order_source, namespace)
    return namespace["paid_statistics"]

def val(before,after):
 n=len(set(after)-set(before));return dict(new_statistic_values=n,new_quality_ready_rows=n)
def row(i,marker=None,event='e',outcome='miss',itf=False,year=2026):
 return SimpleNamespace(match_id=str(i),stats={},outcome=outcome,tournament='Tour',tournament_id=event,round_name='1',tournament_level='ITF Men' if itf else 'challenger',tour='atp',scheduled_at=datetime.fromisoformat(f'{year}-11-01T10:00:00+00:00'),provider_payload={'_tbt_statistics':marker} if marker else {})
miss={'reason':'empty_whole_match_statistics','status':'unavailable'}
witness=[row(-1,miss),row(-2,miss),row(-3,miss)]
class Provider:
 def __init__(self):self.request_count=0;self.request_limit=3000;self._shared_reservation=SimpleNamespace(last_budget={'global_remaining':4000})
def run(rows,utc='2026-12-25T20:30:00+00:00',confirmed=True,explicit=False,night=False,cap_error=False,checkpoint_error=False,remaining=4000,itf_denied=False,stored=None,allocation=3000,start_requests=0,itf_cap=3000,deadline_after=None,target_model_only=False):
 instant=datetime.fromisoformat(utc)
 class Clock(datetime):
  @classmethod
  def now(cls,tz=None):return instant
 provider=Provider();provider.request_count=start_requests;provider.request_limit=allocation;provider._shared_reservation.last_budget={'next_reset_utc':qm.next_provider_reset(instant).isoformat(),'global_limit':14500,'global_spent':14500-remaining,'global_remaining':remaining,'remaining':{'history':remaining}}
 asked=[]
 def enrich(m):
  if deadline_after is not None and provider.request_count-start_requests>=deadline_after:
   raise RequestBudgetExceeded("Provider deadline reached")
  if cap_error or provider.request_count>=provider.request_limit:
   raise RequestBudgetExceeded("Per-run request limit exhausted")
  provider.request_count+=1;asked.append(m.match_id)
  if m.outcome=='gain':m.stats['a']=1;m.provider_payload['_tbt_statistics']={'status':'available'};return 'enriched'
  if m.outcome=='conflict':m.provider_payload['_tbt_statistics']={'status':'conflict','reason':'provider_identity_mismatch'};return 'conflict'
  if m.outcome=='malformed':m.provider_payload['_tbt_statistics']={'status':'unavailable','reason':'missing_unambiguous_all_period'};return 'unavailable'
  m.provider_payload['_tbt_statistics']=miss;return 'unavailable'
 def checkpoint(*a):
  if checkpoint_error:raise RuntimeError('checkpoint failed')
 # Construct the exact order under the same explicit-mode environment as
 # production. Restore every environment flag even if the body raises.
 with pytest.MonkeyPatch.context() as environment:
  environment.setenv('BLINQ_HISTORY_BACKFILL_NOW', 'true' if explicit else 'false')
  environment.delenv('BLINQ_CDB_PRIORITY_YEAR', raising=False)
  environment.delenv('BLINQ_CDB_TARGET_REGULAR_FIRST', raising=False)
  environment.setenv('BLINQ_API_AUTOFILL_STOP_AT_UTC', qm.daytime_history_cutoff(instant).isoformat())
  environment.setenv('BLINQ_CDB_FILL_MORNING_CONFIRMED', 'true' if confirmed else 'false')
  order=exact_order(rows,witness if stored is None else stored,instant)
  g=dict(globals(),auto=True,target_model_only=target_model_only,critical_model_target=critical_model_target,report=Counter(),empty_events=order,paid_statistics=order,allocation=allocation,remaining=remaining,backfill_due=explicit or night,phases={'night','day'} if explicit else {'night'},REQUEST_RESERVE=600,itf_denied=itf_denied,itf_run_cap_deferred=False,daytime_itf_probe=None,statistics_adaptive_queue=None,processed=0,provider=provider,enricher=SimpleNamespace(enrich=enrich),itf_budget=ItfEnrichmentBudget(itf_cap),endpoint_calls=lambda *a:0,STATS='x',deferred_started=0,deferred_processed=0,deferred_paid_requests=0,_only_itf_denied=lambda *a:False,historical_key=None,args=SimpleNamespace(targeted_statistics=True),value_change=None,statistics_value_change=val,expected_per_set={},expected_statistics={},statistics_value=Counter(),statistics_segments={},statistics_unavailable_reasons=Counter(),_record_targeted_statistics_outcome=lambda *a:None,statistics_changed_years=set(),pending_years=set(),changed=set(),checkpoint=checkpoint,hourly_phase=None,statistics_coverage_circuit=None,provider_history_phase=qm.history_window,datetime=Clock,timezone=timezone,block=[1],statistics_queue_checkpointed=False,asked=asked)
  try:exec(source,g)
  except (RequestBudgetExceeded,RuntimeError) as e:g['error']=type(e).__name__;g['error_message']=str(e)
 return g

def test_actual_handover_block(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    for key in ('BLINQ_API_AUTOFILL_STOP_AT_UTC','BLINQ_CDB_FILL_MORNING_CONFIRMED'):
        monkeypatch.setenv(key, '')
    def eq(a,b,label): assert a==b,(label,a,b)
    g=run([row(i) for i in range(25)])
    for a,b in [(g['provider'].request_count,1),(g['provider'].request_limit,601),(g['report']['eligible_queue_empty'],0),(g['report']['closeout_calendar_fallback'],1),(g['statistics_queue_termination'],'prior_empty_probe_limit'),(g['deferred_started'],1),(g['deferred_paid_requests'],1)]:eq(a,b,'bounded queue')
    g=run([]);eq(g['provider'].request_limit,600,'true empty');eq(g['report']['eligible_queue_empty'],1,'true exhausted')
    for outcome in ['gain','conflict','malformed']:
     g=run([row(0,event='fresh',outcome=outcome)]+[row(i) for i in range(25)]);eq(g['report']['closeout_calendar_fallback'],0,outcome)
    g=run([row(i) for i in range(25)],confirmed=False);eq(g['report']['closeout_calendar_fallback'],0,'morning')
    g=run([row(i) for i in range(25)],utc='2026-12-25T11:10:00+00:00');eq(g['report']['closeout_calendar_fallback'],0,'tennis refresh')
    g=run([row(i) for i in range(25)],utc='2026-12-25T13:10:00+00:00');eq(g['report']['closeout_calendar_fallback'],1,'afternoon')
    g=run([row(i) for i in range(25)],remaining=5,utc='2026-12-25T21:01:00+00:00');eq(g['provider'].request_limit,6,'remaining bound')
    g=run([row(i) for i in range(25)],remaining=5);eq(g['report']['closeout_calendar_fallback'],0,'daytime reserve')
    g=run([row(0,event='fresh',itf=True)],itf_cap=0);eq(g['report']['closeout_calendar_fallback'],0,'ITF cap');eq(g['report']['eligible_queue_empty'],0,'ITF cap not exhausted')
    g=run([row(0,event='fresh')],cap_error=True);eq(g.get('error'),'RequestBudgetExceeded','budget');eq(g['report']['closeout_calendar_fallback'],0,'budget no fallback')
    g=run([row(0,event='fresh')],checkpoint_error=True);eq(g.get('error'),'RuntimeError','checkpoint');eq(g['report']['closeout_calendar_fallback'],0,'checkpoint no fallback')
    g=run([row(i) for i in range(25)],explicit=True);eq(g['provider'].request_count,0,'explicit backfill preprobe');eq(g['provider'].request_limit,3000,'manual cap unchanged');eq(g['report']['closeout_calendar_fallback'],0,'manual unchanged')


def test_night_child_never_transfers_to_calendar(monkeypatch):
    monkeypatch.setenv("NIGHT_FOLLOWUP_CLAIM", "verified-child")
    result = run([row(i) for i in range(25)], night=True, utc="2026-12-26T02:25:00+00:00")
    assert result["provider"].request_count == 20
    assert not result["backfill_due"]
    assert result["statistics_queue_termination"] == "prior_empty_probe_limit"


def test_night_parent_reaches_bounded_deferred_probes(monkeypatch):
    monkeypatch.delenv("NIGHT_FOLLOWUP_CLAIM", raising=False)
    g = run([row(i) for i in range(1000)], night=True, utc="2026-12-26T02:05:00+00:00")
    assert g["report"]["night_statistics_first"] == 1
    assert g["provider"].request_count == 1
    assert g["deferred_started"] == g["deferred_paid_requests"] == 1
    assert g["report"]["eligible_queue_empty"] == 0
    assert g["statistics_queue_termination"] == "prior_empty_probe_limit"
    assert g["empty_events"].not_asked == 999
    assert g["backfill_due"]  # existing calendar block may follow
    assert g["provider"].request_limit == 3000


def test_night_parent_release_only_proven_deferred_day(monkeypatch):
    monkeypatch.delenv("NIGHT_FOLLOWUP_CLAIM", raising=False)
    stored = [row(f"s-{event}-{i}", miss, event=event) for event in ("e","other") for i in range(3)]
    rows = [row(f"hit-{i}", outcome="gain") for i in range(30)]
    rows += [row(f"other-{i}", event="other") for i in range(40)]
    g = run(rows, stored=stored, night=True, utc="2026-12-26T02:05:00+00:00")
    assert all(r.stats for r in rows[:30])
    assert sum(bool(r.provider_payload) for r in rows[30:]) == 1
    assert g["deferred_paid_requests"] == 31
    assert g["statistics_value"]["new_statistic_values"] == 30
    assert g["empty_events"].not_asked == 39
    assert g["backfill_due"]


def test_night_parent_keeps_calendar_reserve_and_budget_guards(monkeypatch):
    monkeypatch.delenv("NIGHT_FOLLOWUP_CLAIM", raising=False)
    kw = dict(night=True, utc="2026-12-26T02:05:00+00:00")
    g = run([row(0), row(1, event="other")], start_requests=2399, **kw,
            stored=witness + [row(i, miss, event="other") for i in range(2)])
    assert g["provider"].request_count == 2400
    assert g["deferred_paid_requests"] == 1
    assert g["statistics_queue_termination"] == "backfill_transfer"
    assert g["backfill_due"]
    g = run([row(i) for i in range(25)], start_requests=2400, **kw)
    assert g["deferred_paid_requests"] == 0
    assert g["statistics_queue_termination"] == "backfill_transfer"
    g = run([row(0, itf=True)], itf_cap=0, **kw)
    assert g["statistics_queue_termination"] == "itf_run_cap"
    assert g["deferred_paid_requests"] == 0
    g = run([row(0)], cap_error=True, **kw)
    assert g["error"] == "RequestBudgetExceeded"
    g = run([row(0)], checkpoint_error=True, **kw)
    assert g["error"] == "RuntimeError"


def test_exact_order_enables_current_year_diversity_for_ordinary_day_and_night(monkeypatch):
    parent = datetime.fromisoformat("2026-12-26T02:05:00+00:00")
    evening = datetime.fromisoformat("2026-12-26T20:30:00+00:00")
    monkeypatch.delenv("NIGHT_FOLLOWUP_CLAIM", raising=False)
    monkeypatch.delenv("BLINQ_HISTORY_BACKFILL_NOW", raising=False)
    monkeypatch.delenv("BLINQ_CDB_PRIORITY_YEAR", raising=False)
    for instant in (parent, evening):
        order = exact_order([], [], instant)
        assert order.diverse_night_probe
        assert order.preferred_year == 2026
    rollover = datetime.fromisoformat("2027-01-01T02:05:00+00:00")
    assert exact_order([], [], rollover).preferred_year == 2027
    monkeypatch.setenv("BLINQ_CDB_PRIORITY_YEAR", "2024")
    assert exact_order([], [], evening).preferred_year == 2024
    monkeypatch.setenv("BLINQ_HISTORY_BACKFILL_NOW", "true")
    for instant in (parent, evening):
        order = exact_order([], [], instant)
        assert not order.diverse_night_probe
        assert order.preferred_year is None
    monkeypatch.setenv("BLINQ_HISTORY_BACKFILL_NOW", "false")
    monkeypatch.setenv("NIGHT_FOLLOWUP_CLAIM", "verified-child")
    for instant in (parent, evening):
        order = exact_order([], [], instant)
        assert not order.diverse_night_probe
        assert order.preferred_year is None


def test_auto_empty_prefix_only_stops_on_verified_misses(monkeypatch):
    monkeypatch.delenv("NIGHT_FOLLOWUP_CLAIM", raising=False)
    monkeypatch.delenv("BLINQ_HISTORY_BACKFILL_NOW", raising=False)
    stored = [row(f"s-{i}-{j}", miss, event=str(i)) for i in range(25) for j in range(2)]
    for utc in ("2026-12-26T02:05:00+00:00", "2026-12-26T20:30:00+00:00"):
        for outcome, expected in (("miss", 5), ("gain", 20), ("conflict", 20), ("malformed", 20)):
            rows = [row(i, event=str(i), outcome=outcome if i == 2 else "miss") for i in range(25)]
            g = run(rows, stored=stored, utc=utc, night="02:05" in utc)
            order = g["empty_events"]
            assert order.empty_prefix_stop == (expected == 5)
            assert order.not_asked == 25 - expected
            assert g["deferred_paid_requests"] == expected
            assert all(not m.provider_payload for m in rows[expected:])


def test_actual_local_itf_cap_reaches_regular_deferred_and_keeps_guards(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    monkeypatch.delenv("NIGHT_FOLLOWUP_CLAIM", raising=False)
    # Ordinary current ITF follows deferred historical regular candidates in
    # the ordinary scan. Each older regular event is already mature/empty.
    def fixture():
        regular = [row(f"r{i}", event=f"r{i}", year=2022,
                       outcome="gain" if i == 0 else "miss") for i in range(25)]
        itf = [row(f"i{i}", event=f"i{i}", itf=True) for i in range(25)]
        stored = [row(f"s{i}-{j}", miss, event=f"r{i}", year=2022)
                  for i in range(25) for j in range(2)]
        return regular + itf, stored
    for maximum in (0, 1):
        rows, stored = fixture()
        g = run(rows, stored=stored, itf_cap=maximum)
        assert g["asked"] == [f"i{i}" for i in range(maximum)] + [f"r{i}" for i in range(20)]
        assert g["itf_budget"].requests == maximum
        assert g["provider"].request_count == maximum + 20
        assert g["provider"].request_limit == 3000
        assert g["report"]["itf_enrichment_cap_reached"] == 1
        assert g["report"]["itf_run_cap_regular_continuation"] == 1
        assert g["report"]["itf_after_run_cap_skipped"] == 24 - maximum
        assert g["deferred_paid_requests"] == 20
        assert g["report"]["eligible_queue_empty"] == 0
        assert g["report"]["closeout_calendar_fallback"] == 0
        assert g["statistics_queue_termination"] == "itf_run_cap"
        for allocation, deadline, reason in ((3, None, "Per-run request limit exhausted"),
                                             (50, maximum + 1, "Provider deadline reached")):
            rows, stored = fixture()
            stopped = run(rows, stored=stored, itf_cap=maximum,
                          allocation=allocation, deadline_after=deadline)
            assert stopped["error"] == "RequestBudgetExceeded"
            assert stopped["error_message"] == reason
            assert stopped["provider"].request_count == (allocation if deadline is None else deadline)
            assert stopped["provider"].request_limit == allocation
            assert not stopped["statistics_queue_checkpointed"]
            assert stopped["report"]["closeout_calendar_fallback"] == 0


@pytest.mark.parametrize("existing", [None, "original"])
@pytest.mark.parametrize("failure", [False, True])
def test_simulated_handover_restores_environment(monkeypatch, existing, failure):
    keys = ("BLINQ_API_AUTOFILL_STOP_AT_UTC", "BLINQ_CDB_FILL_MORNING_CONFIRMED",
            "BLINQ_HISTORY_BACKFILL_NOW", "BLINQ_CDB_PRIORITY_YEAR")
    for key in keys:
        if existing is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, existing)
    g = run([row(0)], night=True, utc="2026-12-26T02:05:00+00:00",
            checkpoint_error=failure)
    assert g.get("error") == ("RuntimeError" if failure else None)
    assert all(os.environ.get(key) == existing for key in keys)


def test_exact_target_order_opt_in_isolated_from_explicit_backfill_and_child(monkeypatch):
    instant = datetime.fromisoformat("2027-01-01T13:00:00+00:00")
    for key in ("BLINQ_CDB_PRIORITY_YEAR","BLINQ_HISTORY_BACKFILL_NOW","NIGHT_FOLLOWUP_CLAIM",
                "BLINQ_CDB_TARGET_REGULAR_FIRST"):
        monkeypatch.delenv(key,raising=False)
    assert exact_order([],[],instant).target_regular_floor is None
    monkeypatch.setenv("BLINQ_CDB_TARGET_REGULAR_FIRST","on")
    assert exact_order([],[],instant).target_regular_floor == 2020
    monkeypatch.setenv("BLINQ_CDB_PRIORITY_YEAR","2019")
    assert exact_order([],[],instant).target_regular_floor is None
    monkeypatch.delenv("BLINQ_CDB_PRIORITY_YEAR")
    monkeypatch.setenv("BLINQ_HISTORY_BACKFILL_NOW","true")
    assert exact_order([],[],instant).target_regular_floor is None
    monkeypatch.delenv("BLINQ_HISTORY_BACKFILL_NOW")
    monkeypatch.setenv("NIGHT_FOLLOWUP_CLAIM","child")
    assert exact_order([],[],instant).target_regular_floor is None

def test_critical_target_only_never_spends_on_calendar_or_old_itf(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    monkeypatch.delenv("NIGHT_FOLLOWUP_CLAIM", raising=False)
    target = row(1,event='fresh',outcome='gain',year=2021)
    assert critical_model_target(target)
    assert not critical_model_target(row(2,year=2019))
    assert not critical_model_target(row(3,itf=True))
    unknown = row(4); unknown.tournament_level = 'unknown'
    assert not critical_model_target(unknown)
    double = row(5); double.tournament = 'Challenger Doubles'
    assert not critical_model_target(double)
    from tbt.services.statistics_gapfill import MODEL_INPUT_FIELDS, BREAK_POINT_FIELDS
    target.stats = {k: 0 for k in MODEL_INPUT_FIELDS if k not in BREAK_POINT_FIELDS}
    assert not critical_model_target(target)  # BP-only and archive-only gaps do not qualify
    target.stats = {}
    g = run([target],night=True,utc='2026-12-26T02:05:00+00:00',target_model_only=True)
    assert g['asked'] == ['1']
    assert not g['backfill_due'] and not g['report']['closeout_calendar_fallback']
    g = run([],night=True,utc='2026-12-26T02:05:00+00:00',target_model_only=True)
    assert g['provider'].request_count == 0 and not g['backfill_due']
    g = run([],target_model_only=True)
    assert not g['report']['closeout_calendar_fallback']
    g = run([row(99,year=2019,event='fresh')],target_model_only=True)
    assert g['error'] == 'RuntimeError' and not g['asked']
