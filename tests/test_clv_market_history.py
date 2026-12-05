from datetime import datetime, timedelta, timezone

import pytest

from tbt.services import clv_market_history as clv


START = "2026-11-02T15:00:00Z"
FIRST = "2026-11-02T12:00:00Z"


def offer():
    return {
        "top_daily_picks": [{
            "event_id": "321",
            "scheduled_at": START,
            "player1": {"name": "Karolína Muchová", "id": "1"},
            "player2": {"name": "Rebecca Šramková", "id": "2"},
            "winner_id": "1",
        }],
        "daily_picks": [],
        "value_picks": [{
            "event_id": "654",
            "scheduled_at": START,
            "player1": {"name": "Anna Smith", "id": "11"},
            "player2": {"name": "Sara Jones", "id": "12"},
            "winner_id": "11",
        }],
        "prime_picks": [{
            "event_id": "888",
            "scheduled_at": START,
            "player1": {"name": "Prime A"},
            "player2": {"name": "Prime B"},
        }],
    }


def sample(*, p1="Karolina Muchova", p2="Rebecca Sramkova",
           source_event_id="123456", captured=FIRST, kickoff=START, books=None):
    if books is None:
        books = [{
            "key": "Book A",
            "markets": [{"key": "h2h", "outcomes": [
                {"name": p1, "price": 2.1},
                {"name": p2, "price": 1.8},
            ]}],
        }]
    for book in books:
        for market in book["markets"]:
            market.setdefault("last_update", captured)
    return {
        "schema": 1, "events": [{
            "event_id": source_event_id, "home_team": p1,
            "away_team": p2, "captured_at": captured, "observed_at": captured,
            "commence_time": kickoff, "bookmakers": books,
        }],
    }


class FakeTable:
    def __init__(self):
        self.rows = {}

    def create_entity(self, row):
        key = row["PartitionKey"], row["RowKey"]
        if key in self.rows:
            class Conflict(Exception):
                status_code = 409
            raise Conflict()
        self.rows[key] = dict(row)

    def get_entity(self, *, partition_key, row_key):
        return self.rows[partition_key, row_key]

    def query_entities(self, query_filter=None):
        partition = query_filter.split("'", 2)[1]
        return [r for (pk, _), r in self.rows.items() if pk == partition]


def test_top_matching_handles_accents_and_preserves_exact_source():
    quotes, rejected = clv.extract_verified_quotes(
        sample(), offer(), now=datetime(2026, 11, 2, 13, tzinfo=timezone.utc))
    assert rejected == 0
    assert len(quotes) == 1
    assert quotes[0]["event_id"] == "321"
    assert quotes[0]["source_event_id"] == "123456"
    assert quotes[0]["provider"] == "propline"


def test_provider_native_american_h2h_odds_are_real_decimal_prices():
    """Regression from the 2026-11-01 production archive (+150 / -222)."""
    assert clv._price(150) == 2.5
    assert clv._price(-222) == 1.4505
    assert clv._price(-100) == 2.0
    assert clv._price(2.1) == 2.1
    assert clv._price(0) is None
    assert clv._price("nan") is None
    assert clv._price(1_000_000) is None
    now = datetime(2026, 11, 2, 13, tzinfo=timezone.utc)
    american = sample(books=[{"key": "AdmiralBet", "markets": [
        {"key": "h2h", "outcomes": [
            {"name": "Karolina Muchova", "price": 150},
            {"name": "Rebecca Sramkova", "price": -222},
        ]}
    ]}])
    quotes, rejected = clv.extract_verified_quotes(american, offer(), now=now)
    assert rejected == 0
    assert len(quotes) == 1
    assert quotes[0]["odds1"] == 2.5
    assert quotes[0]["odds2"] == 1.4505
    assert quotes[0]["bookmaker"] == "AdmiralBet"


def test_private_ingestion_preserves_next_day_issued_offer_before_public_display():
    # Historical quotes must be collected BEFORE tomorrow's betting day is
    # visible; this does not authorize a member to see tomorrow's picks.
    from tbt.services.feed import visible_feed
    from pathlib import Path

    now = datetime(2026, 11, 1, 13, tzinfo=timezone.utc)
    issued = offer()
    issued["upcoming"] = []
    issued["generated_at"] = "2026-11-01T06:00:00Z"
    archived = sample(captured="2026-11-01T12:00:00Z")
    early, rejected = clv.extract_verified_quotes(archived, issued, now=now)
    assert rejected == 0
    assert len(early) == 1
    public_today = visible_feed(issued, now=now)
    assert public_today["top_daily_picks"] == []
    assert public_today["value_picks"] == []
    source = (Path(__file__).resolve().parents[1] / "api/function_app.py").read_text()
    endpoint = source.split('def internal_clv_snapshot(req):', 1)[1].split(
        'def _membership_allowed(', 1)[0]
    assert 'issued_feed = read_feed(FEED)' in endpoint
    assert 'visible_feed(read_feed(FEED))' not in endpoint


def test_value_is_in_scope_but_prime_is_not():
    now = datetime(2026, 11, 2, 13, tzinfo=timezone.utc)
    v, _ = clv.extract_verified_quotes(
        sample(p1="Anna Smith", p2="Sara Jones"), offer(), now=now)
    p, rejected = clv.extract_verified_quotes(
        sample(p1="Prime A", p2="Prime B"), offer(), now=now)
    assert len(v) == 1 and v[0]["event_id"] == "654"
    assert not p and rejected == 1


def test_wrong_event_time_identity_and_odds_fail_closed():
    now = datetime(2026, 11, 2, 13, tzinfo=timezone.utc)
    for bad in [
        sample(source_event_id="bad"),
        sample(captured="2026-11-02T15:00:00Z"),
        sample(kickoff="2026-11-03T15:00:00Z"),
        sample(books=[{"key": "A", "markets": [{"key": "h2h",
            "outcomes": [{"name": "Karolina Muchova", "price": 2},
                         {"name": "Unmatched", "price": 3}]}]}]),
        sample(books=[{"key": "A", "markets": [{"key": "totals",
            "outcomes": [{"name": "Over", "price": 2},
                         {"name": "Under", "price": 2}]}]}]),
    ]:
        quotes, _ = clv.extract_verified_quotes(bad, offer(), now=now)
        assert not quotes


def test_ambiguous_issued_identity_rejected():
    duplicated = offer()
    duplicated["value_picks"].append({
        "event_id": "777", "scheduled_at": START,
        "player1": {"name": "Karolina Muchova"},
        "player2": {"name": "Rebecca Sramkova"},
    })
    quotes, rejected = clv.extract_verified_quotes(
        sample(), duplicated,
        now=datetime(2026, 11, 2, 13, tzinfo=timezone.utc))
    assert quotes == [] and rejected == 1


def test_append_only_idempotent_verified_and_single_book(monkeypatch):
    table = FakeTable()
    monkeypatch.setattr(clv, "_table", lambda *_: table)
    now = datetime(2026, 11, 2, 13, tzinfo=timezone.utc)
    first, _ = clv.extract_verified_quotes(sample(), offer(), now=now)
    result = clv.persist_quotes(first)
    assert result == {"written": 1, "already_present": 0, "verified": 1}
    assert clv.persist_quotes(first)["already_present"] == 1
    second, _ = clv.extract_verified_quotes(
        sample(captured="2026-11-02T12:30:00Z"), offer(), now=now)
    clv.persist_quotes(second)
    different, _ = clv.extract_verified_quotes(sample(
        captured="2026-11-02T12:40:00Z",
        books=[{"key": "Book B", "markets": [{"key": "h2h",
            "outcomes": [{"name": "Karolina Muchova", "price": 2.9},
                         {"name": "Rebecca Sramkova", "price": 1.4}]}]}]),
        offer(), now=now)
    clv.persist_quotes(different)
    history = clv.read_event_history("321", now=now)
    assert history["bookmaker"] == "Book A"
    assert len(history["history"]) == 2
    direct_read = clv.read_event_history
    monkeypatch.setattr(clv, "read_event_history",
                        lambda eid: direct_read(eid, now=now))
    rendered = clv.attach_offer_clv(offer())
    assert rendered["top_daily_picks"][0]["market_movement"]["verified"]
    assert "market_movement" not in rendered["prime_picks"][0]
    assert "market_movement" not in rendered["value_picks"][0]


def test_detects_mutated_readback(monkeypatch):
    table = FakeTable()
    monkeypatch.setattr(clv, "_table", lambda *_: table)
    quotes, _ = clv.extract_verified_quotes(
        sample(), offer(), now=datetime(2026, 11, 2, 13, tzinfo=timezone.utc))
    original = table.get_entity
    def corrupted(**kwargs):
        row = dict(original(**kwargs))
        row["payload"] = "{}"
        return row
    monkeypatch.setattr(table, "get_entity", corrupted)
    with pytest.raises(clv.AdminStorageUnavailable, match="mismatch"):
        clv.persist_quotes(quotes)


@pytest.mark.parametrize("layer,field,value", [
    ("event", "isLive", True),
    ("book", "active", False),
    ("market", "suspended", True),
    ("market", "live", True),
    ("choice", "active", False),
    ("choice", "suspended", "true"),
])
def test_unavailable_quote_is_not_verified(layer, field, value):
    body = sample()
    event = body["events"][0]
    book = event["bookmakers"][0]
    market = book["markets"][0]
    {"event": event, "book": book, "market": market, "choice": market["outcomes"][0]}[layer][field] = value
    quotes, _ = clv.extract_verified_quotes(body, offer(),
                                           now=datetime(2026, 11, 2, 15, 5, tzinfo=timezone.utc))
    assert quotes == []


@pytest.mark.parametrize("observed", [None, "2026-11-02T15:00:07Z", "2026-11-02T15:00:00Z",
                                      "2026-11-02T14:59:57Z"])
def test_acceptance_rejects_late_missing_and_inverted_receipt(observed):
    body = sample(captured="2026-11-02T14:59:58Z")
    body["events"][0]["observed_at"] = observed
    quotes, _ = clv.extract_verified_quotes(body, offer(),
                                           now=datetime(2026, 11, 2, 15, 5, tzinfo=timezone.utc))
    assert quotes == []


def test_source_is_history_time_and_legacy_rows_are_not_verified(monkeypatch):
    table = FakeTable()
    monkeypatch.setattr(clv, "_table", lambda *_: table)
    now = datetime(2026, 11, 2, 13, tzinfo=timezone.utc)
    body = sample()
    body["events"][0]["observed_at"] = "2026-11-02T12:00:07Z"
    quotes, _ = clv.extract_verified_quotes(body, offer(), now=now)
    record, = quotes
    assert record["captured_at"] == record["source_updated_at"] == "2026-11-02T12:00:00+00:00"
    assert record["observed_at"] == "2026-11-02T12:00:07+00:00"
    legacy = {key: value for key, value in record.items()
              if key not in {"observed_at", "source_updated_at", "scheduled_cutoff_at"}}
    table.create_entity(clv._entity(legacy))
    assert clv.read_event_history("321", now=now) is None
    clv.persist_quotes([record])
    assert len(table.rows) == 2
    assert clv.read_event_history("321", now=now)["history"] == [record]


def test_conflicting_same_time_points_and_ambiguous_source_are_not_stitched(monkeypatch):
    table = FakeTable()
    monkeypatch.setattr(clv, "_table", lambda *_: table)
    now = datetime(2026, 11, 2, 13, tzinfo=timezone.utc)
    quotes, _ = clv.extract_verified_quotes(sample(), offer(), now=now)
    quote, = quotes
    clv.persist_quotes([quote, {**quote, "odds1": 2.2}])
    assert clv.read_event_history("321", now=now) is None
    later = "2026-11-02T12:01:00+00:00"
    clv.persist_quotes([{**quote, "captured_at": later, "source_updated_at": later, "observed_at": later, "source_event_id": "654321"}])
    assert clv.read_event_history("321", now=now) is None


def test_explicit_decimal_longshot_and_conflicting_units():
    assert clv._price(11.0, "decimal") == 11.0
    assert clv._price(11.0) is None
    assert clv._price(150, "american") == 2.5
    body = sample()
    event = body["events"][0]
    event["odds_format"] = "decimal"
    market = event["bookmakers"][0]["markets"][0]
    market["odds_format"] = "american"
    assert not clv.extract_verified_quotes(body, offer(),
                                           now=datetime(2026, 11, 2, 13, tzinfo=timezone.utc))[0]


def test_five_hour_old_quote_is_rejected_even_when_downloaded_before_start():
    body = sample(captured="2026-11-02T14:58:58Z")
    event = body["events"][0]
    event["observed_at"] = "2026-11-02T14:59:00Z"
    event["bookmakers"][0]["markets"][0]["last_update"] = "2026-11-02T09:59:00Z"
    assert clv.extract_verified_quotes(body, offer(),
                                      now=datetime(2026, 11, 2, 15, 5, tzinfo=timezone.utc))[0] == []


@pytest.mark.parametrize("market_time,book_time,accepted", [
    ("missing", "2026-11-02T14:44:00Z", True),
    ("missing", "2026-11-02T14:43:59Z", False),
    ("missing", None, False),
    ("bad", "2026-11-02T14:58:00Z", False),
    (None, "2026-11-02T14:58:00Z", False),
    ("2026-11-02T14:59:01Z", None, False),
])
def test_source_clock_fallback_boundary_and_future(market_time, book_time, accepted):
    body = sample(captured="2026-11-02T14:58:58Z")
    event = body["events"][0]
    event["observed_at"] = "2026-11-02T14:59:00Z"
    book = event["bookmakers"][0]
    book["last_update"] = book_time
    market = book["markets"][0]
    if market_time == "missing":
        del market["last_update"]
    else:
        market["last_update"] = market_time
    quotes, _ = clv.extract_verified_quotes(body, offer(), now=datetime(2026, 11, 2, 15, 5, tzinfo=timezone.utc))
    assert bool(quotes) is accepted
    if accepted:
        assert quotes[0]["captured_at"] == "2026-11-02T14:44:00+00:00"
        assert quotes[0]["observed_at"] == "2026-11-02T14:59:00+00:00"


@pytest.mark.parametrize("clock,reason", [
    (None, "missing"),
    ("bad", "invalid"),
    ("2026-11-02T14:59:01Z", "future"),
    ("2026-11-02T09:59:00Z", "stale"),
    ("2026-11-02T14:56:00Z", None),
])
def test_diagnostics_distinguish_zero_due_to_clock_from_a_fresh_market(clock, reason):
    body = sample(captured="2026-11-02T14:58:58Z")
    event = body["events"][0]
    event["observed_at"] = "2026-11-02T14:59:00Z"
    event["bookmakers"][0]["markets"][0]["last_update"] = clock
    counts = {}
    quotes, rejected_events = clv.extract_verified_quotes(
        body, offer(), now=datetime(2026, 11, 2, 15, 5, tzinfo=timezone.utc),
        diagnostics=counts,
    )
    assert rejected_events == 0
    assert counts == {
        "h2h_total": 1,
        "accepted": 0 if reason else 1,
        "rejected_by_reason": {key: int(key == reason)
                               for key in ("missing", "invalid", "future", "stale")},
    }
    if reason:
        assert quotes == []
    else:
        assert quotes[0]["captured_at"] == "2026-11-02T14:56:00+00:00"
        assert quotes[0]["observed_at"] == "2026-11-02T14:59:00+00:00"
