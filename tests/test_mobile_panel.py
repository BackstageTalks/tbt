import pytest
from tbt.services.admin_storage import validate_mobile_panel

OK = {"order": ["tt", "live", "upgrade", "info"], "hidden": ["live"], "locked": ["live", "upgrade"]}


def test_valid():
    validate_mobile_panel({})
    validate_mobile_panel({"elite": {**OK, "hidden": ["upgrade"]}, "rookie": OK, "expired": OK})
    validate_mobile_panel({"elite": {**OK, "order": ["tt", "hb", "live", "upgrade", "info"], "hidden": ["hb"]}})


@pytest.mark.parametrize("bad", [None, [], {"gold": OK}, {"elite": []}, {"elite": {}},
    {"elite": {**OK, "order": ["tt"]}}, {"elite": {**OK, "order": ["tt", "live", "upgrade", "hb"]}}, {"elite": {**OK, "hidden": ["admin"]}}, {"elite": {**OK, "locked": ["tt", "tt"]}},
    {"elite": {**OK, "locked": [{}]}}, {"rookie": {**OK, "hidden": ["upgrade"]}}, {"expired": {**OK, "hidden": ["upgrade"]}}])
def test_invalid(bad):
    with pytest.raises(ValueError):
        validate_mobile_panel(bad)
