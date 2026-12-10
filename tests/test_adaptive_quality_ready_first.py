from datetime import datetime, timezone
from types import SimpleNamespace

from adaptive_statistics_queue import AdaptiveStatisticsQueue


def _row(tour, year, n):
    return SimpleNamespace(tour=tour, scheduled_at=datetime(year, 3, 1, n % 24, tzinfo=timezone.utc),
                           stats={}, match_id=f"{tour}{year}{n}")


def test_one_quality_ready_transition_outscores_bulk_set_cells():
    old = [_row("atp", 2025, n) for n in range(40)]
    new = [_row("atp", 2026, n) for n in range(40)]
    q = AdaptiveStatisticsQueue(old + new, {"atp:2025": {"quality_ready_rate": 0.99},
                                            "atp:2026": {"quality_ready_rate": 0.75}})
    for _ in range(80):
        m = next(q)
        if m.scheduled_at.year == 2025:
            q.record(m, 1, {"new_statistic_values": 110, "new_quality_ready_rows": 0, "new_ace_df_values": 0})
        else:
            q.record(m, 1, {"new_statistic_values": 20, "new_quality_ready_rows": 1, "new_ace_df_values": 0})
    assert q._score("atp:2026:serve_return") > 5 * q._score("atp:2025:serve_return")
