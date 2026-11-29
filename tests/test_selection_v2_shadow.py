from types import SimpleNamespace
from dataclasses import replace
import pytest
from scripts.selection_v2_shadow import choose, eligible


def row(event='x', **kw):
    fields=dict(event=event, fair=.60, edge=.05, odds=1.60, depth=.8,
                surface=8, median=1.60, group='ATP', section=None, model_p=.65)
    fields.update(kw)
    return SimpleNamespace(**fields)


@pytest.mark.parametrize('change',[{'fair':.549},{'edge':-.001},{'edge':.061},
    {'odds':1.29},{'depth':.49},{'surface':7},{'median':None},
    {'median':1.3},{'group':'ITF'},{'section':'value'}])
def test_rejects_unsupported(change):
    assert not eligible(row(**change))


def test_deterministic_capacity_and_duplicate():
    assert [c.event for c in choose([row(str(i)) for i in range(5)])] == ['0','1','2']
    assert not choose([row(),row()])
    assert eligible(row(fair=.55,edge=0,odds=1.3,median=1.3,depth=.5,surface=8))
