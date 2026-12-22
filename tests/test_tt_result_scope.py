"""Regression cases for authorized TT history scope and daily isolation."""
from datetime import datetime, timezone
from tbt.services.tt_board import validate, results_view


def test_results_window():
    now=datetime(2026,12,22,12,tzinfo=timezone.utc)
    def row(day):
        return dict(players=['a','b'],rank=1,side=1,price=1.6,probability=.65,score=[1,3],
                    start=day+'T10:00:00Z',observed=day+'T08:00:00Z',book='Niké SK')
    payload=dict(day='2026-12-22',generated=now.isoformat(),items=[row('2026-12-22')],
                 history={'2026-12-21':[row('2026-12-21')]})
    assert validate(payload,now)==payload
    assert len(results_view(payload,now,None)['items'])==2
    assert results_view(payload,now,24)['items']==payload['items']
    payload['history']['2026-12-21'].append(row('2026-12-21'))
    try:
        validate(payload,now)
    except ValueError:
        return
    raise AssertionError('duplicate daily rank accepted')
