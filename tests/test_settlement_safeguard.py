"""Synthetic exact-event replay; no real provider calls."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from tbt.providers.budget import RequestBudgetExceeded
from tbt.services import settlement_safeguard as s

NOW = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)


def row(key="123", age=40):
    scheduled = NOW - timedelta(hours=age)
    return {"event_id": key, "scheduled_at": scheduled.isoformat(),
            "issued_at": (scheduled - timedelta(hours=1)).isoformat(),
            "publication_status": "published", "tour": "ATP",
            "player1": {"id": "10"}, "player2": {"id": "20"},
            "result": None, "winner_id": "10"}


def completed(key="123", age=40):
    return SimpleNamespace(match_id=key, provider_payload={"id": key},
                           player1_id="10", player2_id="20", winner_id="10",
                           scheduled_at=NOW - timedelta(hours=age),
                           status="finished", is_completed=True, stats={})


class Provider:
    request_count = 0

    def __init__(self, *, exhausted=False, final=True):
        self.calls = []
        self.exhausted = exhausted
        self.final = final

    def _get(self, path, *, enrichment):
        assert enrichment
        if self.exhausted:
            raise RequestBudgetExceeded("shared budget")
        self.request_count += 1
        key = path.rsplit("/", 1)[-1]
        assert path == f"/api/tennis/event/{key}"
        self.calls.append(key)
        return {"event": {"id": key, "status": {"type": "finished" if self.final else "inprogress"},
                          "homeTeam": {"id": "10"}, "awayTeam": {"id": "20"}}}

    def normalize_match(self, raw, *, tour, historical):
        assert historical and tour == "atp"
        return completed(raw["id"])


def test_targeted_backfill_and_local_result():
    p = Provider()
    known = completed("456")
    e, reasons, report = s.collect(p, [row(), row(), row("456"), row("789", 36)], [known], NOW)
    assert p.calls == ["123"]
    assert report["eligible_events"] == 2
    assert report["attempted_events"] == 1
    assert report["verified_final_events"] == 2
    assert e["123"].winner_id == "10"
    assert e["456"] is not known
    assert len(s.settlement_history([known], e)) == 2
    print("synthetic: eligible=2 attempted=1 verified_final=2 local_reuse=1")


def test_cap_and_budget_fail_closed():
    p = Provider()
    rows = [row(str(i + 1000), 80) for i in range(205)]
    e, reasons, report = s.collect(p, rows, [], NOW)
    assert len(p.calls) == 200 and report["attempted_events"] == 200
    assert len(e) == 200 and list(reasons.values()).count("event_cap_reached") == 5
    p = Provider(exhausted=True)
    e, reasons, report = s.collect(p, rows, [], NOW)
    assert report["attempted_events"] == 1 and report["budget_stopped"]
    assert not p.calls and not e and set(reasons.values()) == {"shared_budget_exhausted"}
    print("synthetic: cap=200/205, budget_exhausted=fail_closed")


def test_void_boundary_no_invented_result_and_idempotence():
    older, edge, younger, settled = row("1", 73), row("2", 72), row("3", 71), row("4", 90)
    settled["result"] = {"correct": True, "winner_id": "10"}
    original = deepcopy(settled)
    rows = [older, edge, younger, settled]
    _, reasons, _ = s.collect(Provider(final=False), rows, [], NOW)
    assert s.void_unresolved(rows, NOW, reasons) == 2
    assert older["result"]["status"] == "void"
    assert older["result"]["reason"] == "void_unresolved"
    assert older["result"]["correct"] is None
    assert "winner_id" not in older["result"]
    assert younger["result"] is None and settled == original
    assert s.void_unresolved(rows, NOW, reasons) == 0
    print("synthetic: void_unresolved=2, already_settled_untouched=1, repeat=0")


def test_publications_and_conflict():
    r = row(age=80)
    r["result"] = {"correct": True}
    pub = {"market": "aces", "issued_at": r["issued_at"], "publication_status": "published",
           "result": None, "excluded_reason": "projection_result_unavailable"}
    r["market_publications"] = [pub, {**pub, "market": "games", "issued_at": None}]
    p = Provider(final=False)
    _, reasons, _ = s.collect(p, [r], [], NOW)
    assert s.void_unresolved([r], NOW, reasons) == 1
    assert pub["result"]["staked_units"] == 0
    assert "excluded_reason" not in pub
    assert r["market_publications"][1]["result"] is None
    bad = row()
    bad["player2"] = {"id": "30"}
    p = Provider()
    e, reasons, report = s.collect(p, [row(), bad], [], NOW)
    assert not e and not p.calls and reasons["123"] == "conflicting_identity_or_final_results"
