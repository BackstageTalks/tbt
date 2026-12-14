from tbt.services.entitlements import _cap_morning


def test_morning_cap_keeps_intraday_appends_visible():
    morning = [{"event_id": str(i)} for i in range(7)]
    extra = [{"event_id": "x", "publication_source": "intraday"}]
    out = _cap_morning(morning + extra, 5)
    assert [r["event_id"] for r in out] == ["0", "1", "2", "3", "4", "x"]
