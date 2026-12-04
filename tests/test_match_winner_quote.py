from copy import deepcopy
from datetime import datetime, timedelta, timezone
from tbt.services.match_winner_quote import representative_h2h, shadow_record, refresh_stale_h2h

NOW = datetime(2026, 11, 29, 6, 1, tzinfo=timezone.utc)


def fixture(name, opponent, event_id):
    return {"event_id": event_id, "scheduled_at": (NOW + timedelta(hours=10)).isoformat(),
            "player1": {"id": "a", "name": opponent}, "player2": {"id": "b", "name": name}, "winner_id": "b"}


def book(key, row, odds1, odds2, reverse=False, when=NOW):
    sides = [{"name": row["player1"]["name"], "price": odds1, "side": "home", "last_seen_at": when.isoformat()},
             {"name": row["player2"]["name"], "price": odds2, "side": "away", "last_seen_at": when.isoformat()}]
    if reverse:
        sides.reverse()
        for side in sides:
            side["side"] = "away" if side["side"] == "home" else "home"
    return {"key": key, "markets": [{"key": "h2h", "outcomes": sides}]}


def resolve(row, books):
    return representative_h2h({"bookmakers": books}, row, captured_at=NOW, provider_event_id=row["event_id"])


def test_voelzke_polymarket_outlier():
    row = fixture("Voelzke", "Beltran Rubio", "922690")
    q, reason = resolve(row, [book("polymarket_us", row, 2.3, 1.72), book("pinnacle", row, 7.2, 1.08), book("betmgm", row, 7.0, 1.07)])
    assert reason is None
    assert abs(q["provenance"]["odds_market_median"]["player2"] - 1.075) < 1e-9
    assert q["provenance"]["odds_bookmaker_count"] == 2
    assert q["provenance"]["odds_price_at"] == NOW.isoformat()


def test_zeballos_outlier_and_reversed_sides():
    row = fixture("Zeballos", "Fradkin", "922011")
    q, reason = resolve(row, [book("kalshi", row, 2.0, 1.85), book("admiralbet", row, 2.5, 1.43, True), book("betmgm", row, 2.55, 1.43)])
    assert reason is None
    assert q["provenance"]["odds_market_median"] == {"player1": 2.525, "player2": 1.43}
    assert q["payload"]["markets"][0]["choices"][1]["choiceName"] == "Zeballos"


def test_one_classical_book_against_all_median():
    row = fixture("Beta", "Alpha", "123")
    q, _ = resolve(row, [book("pinnacle", row, 2.0, 1.8)])
    assert q["provenance"]["odds_bookmaker"] == "pinnacle"
    q, reason = resolve(row, [book("pinnacle", row, 2.0, 1.8), book("kalshi", row, 3, 1.2), book("polymarket", row, 3, 1.2)])
    assert q is None and reason == "single_book_market_deviation"
    assert resolve(row, [book("kalshi", row, 2.0, 1.8)])[1] == "no_classical_bookmaker"


def test_dispersion_both_sides_and_boundary():
    row = fixture("Beta", "Alpha", "123")
    q, reason = resolve(row, [book("a", row, 2.0, 1.5), book("b", row, 2.1, 1.81)])
    assert q is None and reason == "classical_bookmaker_dispersion"
    assert resolve(row, [book("a", row, 2, 1.5), book("b", row, 2.4, 1.8)])[0] is not None


def test_missing_timestamp_is_not_invented_and_future_timestamp_rejected():
    row = fixture("Beta", "Alpha", "123")
    b = book("pinnacle", row, 2, 1.8)
    b["markets"][0]["outcomes"][0].pop("last_seen_at")
    assert resolve(row, [b])[0]["provenance"]["odds_price_at"] is None
    assert resolve(row, [book("pinnacle", row, 2, 1.8, when=NOW+timedelta(seconds=1))])[0] is None


def test_shadow_default_off_and_no_mutation(monkeypatch):
    row = fixture("Beta", "Alpha", "123")
    row["betting"] = {"market": "match_winner", "selection_id": "b", "odds": 1.72, "provider_id": 1}
    original = deepcopy(row)
    monkeypatch.delenv("BLINQ_ODDS_MARKET_GUARD_SHADOW", raising=False)
    assert shadow_record(row, {"player2": 1.08}) is None
    monkeypatch.setenv("BLINQ_ODDS_MARKET_GUARD_SHADOW", "true")
    assert shadow_record(row, {"player2": 1.08})["would_block_top"] is True
    assert row == original


def test_refresh_never_overrides_primary_or_issued():
    class Client:
        calls = 0
        def get(self, *a, **kw):
            raise AssertionError("no paid call allowed")
    rows = [fixture("Beta", "Alpha", "123"), fixture("Delta", "Gamma", "124")]
    for row, provider in zip(rows, [1, 2]):
        row["betting"] = {"market": "match_winner", "provider_id": provider, "odds": 1.72, "odds_provider_event_id": row["event_id"], "captured_at": (NOW-timedelta(hours=4)).isoformat()}
    ledger = [{"event_id": "124", "market_publications": [{"market": "match_winner", "issued_at": NOW.isoformat(), "odds": 1.72}]}]
    before = deepcopy(ledger)
    output, report = refresh_stale_h2h(Client(), rows, ledger, {}, now=NOW, attach=None, extract=None)
    assert output == rows and ledger == before and report["attempts"] == 0


def test_refresh_cap_and_fail_closed():
    class Client:
        calls = 0
        max_calls = 1000
        remaining = 900
        min_remaining = 150
        def get(self, *a, **kw):
            self.calls += 1
            raise RuntimeError("fake failure")
    rows = []
    for i in range(151):
        row = fixture("Beta", "Alpha", str(100+i))
        row["betting"] = {"market": "match_winner", "provider_id": 2, "odds": 1.72, "odds_provider_event_id": row["event_id"], "captured_at": (NOW-timedelta(hours=4)).isoformat()}
        rows.append(row)
    output, report = refresh_stale_h2h(Client(), rows, [], {}, now=NOW, attach=None, extract=None)
    assert report["attempts"] == 150 and report["removed_stale"] == 151
    assert all("betting" not in r for r in output)
    assert all("betting" in r for r in rows)


def test_real_archive_reduced_pair_replay():
    import json
    from pathlib import Path
    data = json.loads((Path(__file__).parent / "fixtures/match_winner_20261129_h2h.json").read_text())
    expected = {"921352": 1.833333, "920938": 1.591716, "920943": 2.75,
                "922690": 1.08, "922011": 1.429185}
    for e in data["events"]:
        row = fixture(e["player2"], e["player1"], e["event_id"])
        books = [book(key, row, a, b) for key, a, b in e["pairs"]]
        q, why = resolve(row, books)
        assert why is None
        assert abs(q["provenance"]["odds_market_median"]["player2"] - expected[e["event_id"]]) < 1e-6


def test_stale_refresh_success_and_reserve_preservation():
    row = fixture("Beta", "Alpha", "123")
    row["betting"] = {"market": "match_winner", "provider_id": 2, "odds": 1.72,
                      "odds_provider_event_id": "123", "captured_at": (NOW-timedelta(hours=4)).isoformat()}
    class Client:
        calls = 0
        max_calls = 800
        remaining = 151
        min_remaining = 150
        def get(self, path, params):
            assert path == "/sports/tennis/events/123/odds" and params == {"markets": "h2h"}
            self.calls += 1
            self.remaining -= 1
            return {"bookmakers": [book("pinnacle", row, 2.1, 1.8), book("betmgm", row, 2.1, 1.8)]}
    def extract(payload, *args):
        return {"player1_odds": payload["markets"][0]["choices"][0]["decimalOdds"],
                "player2_odds": payload["markets"][0]["choices"][1]["decimalOdds"]}
    def attach(row, market, **kw):
        result = deepcopy(row)
        result["betting"]["odds"] = market["player2_odds"]
        return result
    client = Client()
    out, report = refresh_stale_h2h(client, [row], [], {}, now=NOW, attach=attach, extract=extract, clock=lambda: NOW)
    assert out[0]["betting"]["odds"] == 1.8
    assert row["betting"]["odds"] == 1.72
    assert report["attempts"] == report["refreshed"] == 1
    assert client.remaining == 150


def test_shadow_after_refresh_compares_the_new_capture(monkeypatch):
    monkeypatch.setenv("BLINQ_ODDS_MARKET_GUARD_SHADOW", "true")
    row = fixture("Beta", "Alpha", "123")
    row["betting"] = {
        "market": "match_winner", "selection_id": "b", "provider_id": 2,
        "odds": 1.8, "captured_at": NOW.isoformat(),
        "odds_market_median": {"player1": 2.1, "player2": 1.8},
        "odds_price_at": NOW.isoformat(),
    }
    old = {"by_player_id": {"a": 7.0, "b": 1.08},
           "captured_at": (NOW - timedelta(hours=4)).isoformat()}
    original = deepcopy(row)
    result = shadow_record(row, old)
    assert result["reference"] == 1.8
    assert result["reference_captured_at"] == NOW.isoformat()
    assert result["would_block_top"] is False
    assert row == original


def test_shadow_preserves_independent_primary_reference(monkeypatch):
    monkeypatch.setenv("BLINQ_ODDS_MARKET_GUARD_SHADOW", "true")
    row = fixture("Beta", "Alpha", "123")
    row["betting"] = {"market": "match_winner", "selection_id": "b", "provider_id": 1,
                      "odds": 1.72, "captured_at": NOW.isoformat()}
    reference = {"by_player_id": {"a": 7.0, "b": 1.08}, "captured_at": NOW.isoformat()}
    result = shadow_record(row, reference)
    assert result["reference"] == 1.08
    assert result["would_block_top"] is True
    assert result["reference_basis"] == "propline_observation"


def test_shadow_keeps_later_independent_propline_observation(monkeypatch):
    monkeypatch.setenv("BLINQ_ODDS_MARKET_GUARD_SHADOW", "true")
    row = fixture("Beta", "Alpha", "123")
    row["betting"] = {"market": "match_winner", "selection_id": "b", "provider_id": 2,
                      "odds": 1.8, "captured_at": NOW.isoformat(),
                      "odds_market_median": {"player1": 2.1, "player2": 1.8}}
    later = {"by_player_id": {"a": 7.0, "b": 1.08},
             "captured_at": (NOW + timedelta(hours=1)).isoformat()}
    result = shadow_record(row, later)
    assert result["reference"] == 1.08
    assert result["would_block_top"] is True
    assert result["reference_basis"] == "propline_observation"


def test_public_shadow_counts_drop_all_row_details():
    from tbt.services.match_winner_quote import public_shadow_counts

    private = {"player": "Fixture Player", "event_id": "private-event",
               "selection_id": "private-player", "odds": 2.37, "reference": 1.84,
               "comparable": True, "would_block_top": False}
    assert public_shadow_counts([None, private]) == {
        "observed": 1, "comparable": 1, "would_block_top": 0}

def test_source_times_observed_before_filter_without_changing_quote():
    import json
    from tbt.services.match_winner_quote import source_time_status
    row = fixture("Beta", "Alpha", "123")
    for left, right, expected in [
        (NOW, NOW - timedelta(hours=3), "all_fresh"),
        (NOW, NOW - timedelta(hours=3, seconds=1), "mixed_stale_fresh"),
        (NOW - timedelta(days=1), NOW - timedelta(hours=4), "all_stale"),
        (None, NOW, "missing"),
        ("broken", None, "future_or_invalid"),
        (NOW + timedelta(seconds=1), NOW, "future_or_invalid"),
    ]:
        b = book("pinnacle", row, 2, 1.8)
        for side, stamp in zip(b["markets"][0]["outcomes"], (left, right)):
            side["last_seen_at"] = stamp.isoformat() if isinstance(stamp, datetime) else stamp
        payload = {"bookmakers": [b]}
        baseline = resolve(row, [b])
        observations = []
        observed = representative_h2h(payload, row, captured_at=NOW, provider_event_id="123",
                                      observations=observations)
        assert json.dumps(observed).encode() == json.dumps(baseline).encode()
        assert source_time_status(observations, NOW) == expected
