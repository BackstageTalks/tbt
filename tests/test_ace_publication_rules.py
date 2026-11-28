from tbt.services.ace_selection import eligible_projection
from tbt.services.offer_flags import as_env


def test_depth_and_scope(monkeypatch):
    row = dict(tournament_level="ATP", tour="ATP")
    assert not eligible_projection(row, "aces", (10, 9))
    assert eligible_projection(row, "aces", (10, 10))
    assert not eligible_projection(row, "double_faults", (10, 10))
    assert eligible_projection(row, "double_faults", (10, 10), shadow=True)
    assert eligible_projection(dict(row, tournament_level="Challenger"), "double_faults", (10,10))
    for key,value in as_env({"TBT_ACE_MIN_STAT_MATCHES":{"value":9.0}, "TBT_DF_ATP_WTA_ENABLED":{"value":True}}).items():
        monkeypatch.setenv(key, value)
    assert eligible_projection(row, "double_faults", (9,10))
