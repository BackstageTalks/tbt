import pytest
from scripts.morning_offer_flags import resolve


@pytest.mark.parametrize("failures", [0, 1, 3])
def test_flags_recovery(failures):
    live = {"ok": True, "env": {"TBT_SETS_SUSPENDED": "true"}}
    cached = {"ok": True, "env": {"TBT_SETS_SUSPENDED": "false"}}
    responses = iter([None] * failures + [live])
    saved, delays = [], []

    def fetch():
        value = next(responses)
        if value is None:
            raise TimeoutError()
        return value

    result = resolve(fetch, lambda: cached, saved.append, delays.append)
    assert result == (cached if failures == 3 else live)["env"]
    assert saved == ([] if failures == 3 else [live])
    assert delays == [2, 5][:failures]
