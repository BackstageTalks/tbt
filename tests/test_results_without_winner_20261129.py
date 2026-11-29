"""29.11 deploy failure: void-only winner-less rows must not reach Results."""
from copy import deepcopy

import pytest

from tbt.services.feed import is_void_only_without_match_result, sanitize_public_results


def publication(reason):
    return {"market": "aces", "section": "ace", "issued_at": "2026-11-21T05:00:00Z",
            "result": {"reason": reason}}


@pytest.mark.parametrize("reason", ["match_not_found_7d", "stats_unavailable_7d"])
def test_public_results_skip_rows_without_decided_winner(reason, monkeypatch):
    void_only = {"event_id": "void", "market_publications": [publication(reason)]}
    decided = {"event_id": "decided", "result": {"winner_id": "A", "correct": True},
               "market_publications": [publication(reason)]}
    mixed = {"event_id": "mixed", "market_publications": [publication(reason),
             {"market": "aces", "result": {"correct": True}}]}
    empty = {"event_id": "empty", "market_publications": []}
    pending = {"event_id": "pending", "market_publications": [publication(reason),
               {"market": "aces", "result": None}]}
    assert is_void_only_without_match_result(void_only)
    assert not is_void_only_without_match_result(decided)
    assert not is_void_only_without_match_result(mixed)
    assert not is_void_only_without_match_result(empty)
    assert not is_void_only_without_match_result(pending)
    rows = [void_only, decided, mixed, empty, pending]
    original = deepcopy(rows)
    import tbt.services.feed as feed_module
    monkeypatch.setattr(feed_module, "_validate_prediction_row", lambda *a, **k: None)
    feed = {"results": list(rows)}
    assert sanitize_public_results(feed) == 1
    assert feed["results"] == original[1:]
    assert rows == original  # the publication/ledger evidence is immutable
    assert sanitize_public_results(feed) == 0  # idempotent
