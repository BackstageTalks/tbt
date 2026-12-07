from pathlib import Path
import pytest

from cdb_sackmann_csv_stage import (
    PILOT_PATHS, SEASON_SCOPES, previous_scope, season_parts, season_scope,
    selected_source_files, source_files,
)


def test_season_partition_covers_pinned_archive_without_overlap():
    root = Path("archive")
    selected = [p for scope in SEASON_SCOPES for p in selected_source_files(root, scope)]
    pilot = {root / p for p in PILOT_PATHS}
    assert len(SEASON_SCOPES) == 22
    assert len(selected) == len(set(selected)) == 53
    assert set(selected) | pilot == set(source_files(root))
    assert not set(selected) & pilot
    assert [p.name for p in selected_source_files(root, "season-atp-2026")] == [
        "atp_matches_2026.csv", "atp_matches_qual_chall_2026.csv", "atp_matches_futures_2026.csv"]
    assert [p.name for p in selected_source_files(root, "season-wta-2026")] == ["wta_matches_2026.csv"]
    assert [p.name for p in selected_source_files(root, "season-wta-2025")] == ["wta_matches_2025.csv"]
    assert [p.name for p in selected_source_files(root, "season-wta-2024")] == [
        "wta_matches_2024.csv", "wta_matches_qual_itf_2024.csv"]


def test_season_order_and_immediate_predecessor():
    assert SEASON_SCOPES[0] == "season-atp-2026"
    assert SEASON_SCOPES[-1] == "season-wta-2016"
    assert previous_scope(SEASON_SCOPES[0]) == "pilot-expanded"
    assert previous_scope("season-wta-2026") == "season-atp-2016"
    for i, scope in enumerate(SEASON_SCOPES[1:], 1):
        assert previous_scope(scope) == SEASON_SCOPES[i-1]
        assert season_scope(*season_parts(scope)) == scope


@pytest.mark.parametrize("tour,year", [("bad",2026), ("atp",2015), ("wta",2027), (None,2026), ("atp",None)])
def test_invalid_season(tour, year):
    with pytest.raises(ValueError):
        season_scope(tour, year)
