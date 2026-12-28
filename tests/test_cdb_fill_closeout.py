"""Pure policy and iterator regressions; no API/provider or canonical I/O."""
from datetime import datetime
from types import SimpleNamespace
import pytest
from tbt.providers.quota_clock import daytime_history_cutoff
from scripts.api_hourly_evening import closeout_budget_remaining, day_calendar_limit
from scripts.empty_event_order import EmptyEventOrder


def now(utc):
    return datetime.fromisoformat(utc + '+00:00')


def decide(utc='2026-12-25T20:30:00', **kw):
    d = now(utc)
    opts = dict(cutoff=daytime_history_cutoff(d).isoformat(), morning_confirmed=True,
                queue_exhausted=True, itf_denied=False, unsafe_attempt=False,
                useful_gain=False, has_block=True, paid=20, allocation=3000, remaining=4000)
    opts.update(kw)
    return day_calendar_limit(d, **opts)


@pytest.mark.parametrize('utc, expected', [
    ('2026-12-25T10:10:00', 620), ('2026-12-25T13:10:00', 620),    # 11:10 and 14:10 Bratislava
    ('2026-12-25T11:10:00', None), ('2026-12-25T10:45:00', 620),   # tennis refresh at 12:15
    ('2026-12-25T10:45:01', None), ('2026-12-25T17:10:00', None),  # and at 18:15
    ('2026-07-25T10:10:00', None), ('2026-07-25T09:10:00', 620),   # the same local times in summer
    ('2026-12-25T20:30:00', 620), ('2026-12-25T22:06:59', 620),
    ('2026-12-25T22:07:00', None), ('2026-12-26T02:05:00', None),
])
def test_exact_window(utc, expected):
    assert decide(utc) == expected


@pytest.mark.parametrize('key, value', [
    ('morning_confirmed', False), ('queue_exhausted', False), ('itf_denied', True),
    ('unsafe_attempt', True), ('useful_gain', True), ('has_block', False),
    ('remaining', None), ('remaining', 0), ('remaining', True), ('cutoff', ''),
    ('cutoff', '2026-12-26T22:07:00+00:00'), ('paid', 3000),
])
def test_fail_closed(key, value):
    assert decide(**{key: value}) is None


@pytest.mark.parametrize('overrides, expected', [
    ({'allocation': 100}, 100), ({'remaining': 40}, 60),
    ({'paid': 2900}, 3000), ({'paid': 0}, 600),
])
def test_cap(overrides, expected):
    assert decide(**overrides) == expected


MISS = {'reason': 'empty_whole_match_statistics', 'status': 'unavailable'}
def row(i, marker=None, event='e'):
    return SimpleNamespace(tournament='Tour', tournament_id=event, round_name='1',
        tournament_level='challenger', tour='atp', scheduled_at=now('2026-11-01T10:00:00'),
        provider_payload={'_tbt_statistics': marker} if marker else {})

def order_for(rows):
    return EmptyEventOrder(rows, [row(-1, MISS), row(-2, MISS), row(-3, MISS)],
                           now('2026-12-25T20:30:00'))


def test_empty_probe_stops_without_marking_untouched_rows():
    order = order_for([row(i) for i in range(25)])
    for x in order:
        x.provider_payload['_tbt_statistics'] = MISS
    assert (order.deferred, order.deferred_asked, order.not_asked, order.ordinary_scan_complete) == (25,20,5,True)


def test_twentieth_hit_continues():
    order = order_for([row(i) for i in range(25)])
    for i, x in enumerate(order):
        x.provider_payload['_tbt_statistics'] = {'status':'available'} if i == 19 else MISS
    assert (order.deferred_asked, order.not_asked) == (25,0)


def test_early_abort_lower_bound():
    order = order_for([row(0, event='fresh'), row(1)])
    next(iter(order))
    assert not order.ordinary_scan_complete


def test_deferred_transfer_scans_full_ordinary_queue():
    order = order_for([row(i) for i in range(25)])
    next(iter(order))
    assert order.ordinary_scan_complete and order.deferred == 25


@pytest.mark.parametrize('utc, expected', [('2026-12-25T20:30:00',1000),('2026-12-25T21:00:00',4000)])
def test_daytime_reserve_is_preserved_in_planning(utc, expected):
    d=now(utc)
    from tbt.providers.quota_clock import next_provider_reset
    receipt={'next_reset_utc':next_provider_reset(d).isoformat(),'global_limit':14500,
             'global_spent':10500,'global_remaining':4000,'remaining':{'history':4000}}
    assert closeout_budget_remaining(d,receipt)==expected
    receipt['remaining']['history']=50
    assert closeout_budget_remaining(d,receipt)==50
    receipt['next_reset_utc']='wrong'
    assert closeout_budget_remaining(d,receipt) is None


@pytest.mark.parametrize('key, value',[('global_spent',True),('global_remaining',3999),('global_limit',15000),('remaining',None)])
def test_bad_budget_receipt_fails_closed(key,value):
    d=now('2026-12-25T21:00:00')
    from tbt.providers.quota_clock import next_provider_reset
    receipt={'next_reset_utc':next_provider_reset(d).isoformat(),'global_limit':14500,
             'global_spent':10500,'global_remaining':4000,'remaining':{'history':4000}}
    receipt[key]=value
    assert closeout_budget_remaining(d,receipt) is None
