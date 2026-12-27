from datetime import datetime, timezone

import pytest

from scripts.charting_replay import verify, _signature
from tbt.data.history_snapshot import update_year_manifest, write_snapshot, load_snapshot
from tbt.schemas import MatchRecord


@pytest.fixture
def case(tmp_path):
    match = MatchRecord(
        match_id="first", tour="atp", scheduled_at=datetime(2023, 5, 1, tzinfo=timezone.utc),
        player1_id="1", player1_name="Alpha", player2_id="2", player2_name="Beta",
        tournament="Madrid", winner_id="2", status="completed", stats={"p1_net_points_win": 0.6},
    )
    path = tmp_path / "history-2023.parquet"
    update_year_manifest(tmp_path, 2023, write_snapshot([match], path))
    matches = load_snapshot(path)
    return matches, dict(schema=1, import_ready=True, match_id="first",
                         canonical=_signature(matches[0]), incoming_stats={"p2_net_points_win": 0.5})


def test_replay_is_scratch_only(tmp_path, case):
    matches, row = case
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    assert verify(tmp_path, 2023, matches, [row]) == dict(
        overwrites=0, replay_delta=0, added_values=1, canonical_rows_checked=1)
    assert before == {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    assert matches[0].stats == {"p1_net_points_win": 0.6}


@pytest.mark.parametrize("key", ["p1_net_points_win", "p2_attacking_points_rate",
                                 "p2_unforced_error_rate", "p2_aces", "p1_first_serve_win"])
def test_guard_rejects_overwrite_and_unapproved_fields(tmp_path, case, key):
    matches, row = case
    row["incoming_stats"][key] = 0.3
    with pytest.raises(ValueError):
        verify(tmp_path, 2023, matches, [row])
