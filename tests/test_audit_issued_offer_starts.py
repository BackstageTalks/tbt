from datetime import date

from audit_issued_offer_starts import audit


def test_audit_uses_local_issuance_date_and_exact_immutable_start():
    day = date(2026, 11, 25)
    issued = "2026-11-24T23:30:00+00:00"
    pub = {"publication_status": "published", "issued_at": issued, "section": "top_daily",
           "market": "match_winner", "selection_id": "p"}
    def row(event, start, snapshot_event=None):
        frozen = {**pub, "event_id": snapshot_event or event, "scheduled_at": start}
        return {"event_id": event, "scheduled_at": "2026-11-26T14:00:00Z",
                "market_publications": [{**pub, "issued_snapshot": frozen}]}
    counts, findings = audit([row("early", "2026-11-25T10:00:00Z"), row("equal", issued),
                              row("late", "2026-11-24T23:00:00Z"), row("absent", None),
                              row("wrong", issued, "other")], day, day)
    assert counts["top_daily", "started_by_issuance"] == 2
    assert counts["top_daily", "before_start"] == 1
    assert {r["event_id"] for r in findings if r["status"] == "unknown"} == {"absent", "wrong"}
