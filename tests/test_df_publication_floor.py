"""DF pricing must apply the existing publication floor before ranking.
No quote may be invented, no paid requests, no ACES changes.
"""
from copy import deepcopy
from unittest.mock import patch
from tbt.services.projection_odds import (
    _attach_ace, _player_ou_probability, enrich_projection_odds,
)

CAP = "2026-12-25T04:00:00+00:00"

def card(market="double_faults", mean=2.5):
    return {"event_id": "123", "market": market, "selection_id": "1",
            "player1": {"id": "1", "name": "First Player"},
            "player2": {"id": "2", "name": "Second Player"},
            "scheduled_at": "2026-12-25T12:00:00+00:00", "projection": mean,
            "projection_confidence": .75, "price_status": "projection_only"}

def total(line, over, under, stat="Double Faults", player="First Player"):
    return [{"marketName": f"{player} Total {stat}", "choiceName": side, "line": line,
             "decimalOdds": odds} for side, odds in [("Over", over), ("Under", under)]]

def most(odds):
    return [{"marketName": "Most Double Faults", "choiceName": name, "decimalOdds": price}
            for name, price in [("First Player", odds), ("Second Player", 2.4)]]

def attach(rows, c=None):
    return _attach_ace(c or card(), {"rows": rows}, CAP, 1)

class NeverProvider:
    def event_odds(self, *args, **kwargs):
        raise AssertionError("Cache-only DF attachment must not call a provider")

def test_df_valid_second_line_survives_subfloor_higher_ev():
    assert _player_ou_probability(2.5, "double_faults", .5)*1.49 > _player_ou_probability(2.5, "double_faults", 1.5)*1.7
    candidate = card()
    original = deepcopy(candidate)
    out, ok, reason = attach(total(.5, 1.49, 3.0) + total(1.5, 1.7, 2.0), candidate)
    assert candidate == original
    assert ok and reason == "priced_player_total_ou"
    assert out["odds"] == 1.7 and out["market_line"] == 1.5 and out["ou_side"] == "over"
    assert out["selection_id"] == "1" and out["projection"] == 2.5
    assert out["model_probability"] >= .60 and out["expected_value"] >= 0
    assert out["price_contract"] == "player_total_ou"
    assert out["odds_contract_version"] == "ace_df_real_api_v1"

def test_df_primary_subfloor_uses_already_captured_exact_propline():
    primary = {"123": {"rows": total(.5, 1.49, 3.0)}}
    alternate = {"123": {"double_faults": {"payload": {"rows": total(1.5, 1.7, 2.0)},
                    "source": "propline", "provider_id": 2, "bookmaker": "book",
                    "provider_event_id": "exact-event", "captured_at": CAP}}}
    rows, _, report = enrich_projection_odds(NeverProvider(), [card()], [], max_events=0,
        prefetched_payloads=primary, alternate_market_payloads=alternate)
    out = rows[0]
    assert out["odds"] == 1.7 and out["provider_id"] == 2 and out["odds_source"] == "propline"
    assert out["odds_bookmaker"] == "book" and out["odds_provider_event_id"] == "exact-event"
    assert out["captured_at"] == CAP and out["market_line"] == 1.5
    assert report["priced_cards"]["double_faults"] == 1
    assert report["attached_by_provider"] == {"rapidapi": 0, "propline": 1}

def test_df_primary_eligible_unchanged_and_not_overridden():
    primary = {"123": {"rows": total(.5, 1.5, 3.0)}}
    alternate = {"123": {"double_faults": {"payload": {"rows": total(1.5, 2.2, 1.4)},
                    "source": "propline", "provider_id": 2, "bookmaker": "book",
                    "captured_at": CAP}}}
    rows, _, report = enrich_projection_odds(NeverProvider(), [card()], [], max_events=0,
        prefetched_payloads=primary, alternate_market_payloads=alternate)
    assert rows[0]["odds"] == 1.5 and rows[0]["odds_source"] == "rapidapi"
    assert report["attached_by_provider"] == {"rapidapi": 1, "propline": 0}

def test_df_subfloor_superiority_cannot_suppress_valid_ou():
    out, ok, _ = attach(most(1.49) + total(1.5, 1.7, 2.0))
    assert ok and out["price_contract"] == "player_total_ou" and out["odds"] == 1.7

def test_df_existing_superiority_at_floor_preserved():
    out, ok, reason = attach(most(1.5) + total(1.5, 1.7, 2.0))
    assert ok and reason == "priced"
    assert out["price_contract"] == "player_superiority" and out["odds"] == 1.5

def test_df_subfloor_only_and_missing_price_fail_closed():
    for payload in [total(.5, 1.49, 3.0), most(1.49)]:
        out, ok, reason = attach(payload)
        assert not ok and reason == "df_price_below_publication_floor"
        assert out["price_status"] == "projection_only" and "odds" not in out
    out, ok, reason = attach([total(.5, 1.8, 2.0)[0]])
    assert not ok and reason == "no_exact_player_total_ou_market" and "odds" not in out

def test_df_reject_nonqualifying_ou_wrong_player_and_missing_fallback_pair():
    for rows in [total(2.5, 2.0, 2.0), total(1.5, 1.7, 2.0, player="Second Player")]:
        out, ok, _ = attach(rows)
        assert not ok and "odds" not in out
    alternate = {"123": {"double_faults": {"payload": {"rows": [total(1.5, 1.7, 2.0)[0]]},
                    "source": "propline", "provider_id": 2, "bookmaker": "book",
                    "captured_at": CAP}}}
    rows, _, report = enrich_projection_odds(NeverProvider(), [card()], [], max_events=0,
        prefetched_payloads={"123": {"rows": total(.5, 1.49, 3.0)}}, alternate_market_payloads=alternate)
    assert rows[0]["price_status"] == "projection_only" and "odds" not in rows[0]
    assert report["priced_cards"]["double_faults"] == 0

def test_aces_existing_pair_path_not_affected():
    with patch.dict("os.environ", {"TBT_ACES_CUSHION_RULE": "false"}):
        out, ok, reason = attach(total(.5, 1.49, 3.0, stat="Aces"), card("aces", mean=3.0))
    assert ok and reason == "priced_player_total_ou"
    assert out["odds"] == 1.49


def test_df_cross_book_flat_and_nested_cannot_rescue_subfloor_superiority():
    mixed = total(1.5, 1.7, 2.0)
    mixed[0]['bookmaker'], mixed[1]['bookmaker'] = 'A', 'B'
    assert not attach(most(1.49) + mixed)[1]
    nested = [{'bookmaker': 'A', 'rows': [total(1.5, 1.7, 2.0)[0]]},
              {'bookmaker': 'B', 'rows': [total(1.5, 1.7, 2.0)[1]]}]
    assert not attach(most(1.49) + nested)[1]
    assert not attach(mixed + total(1.5, 1.7, 2.0))[1]
    for r in mixed: r['bookmaker'] = 'A'
    assert attach(most(1.49) + mixed)[1]


def test_df_scopes_receipts_structural_markets_and_most_df_do_not_cross():
    for key, left, right in [('bookmakerId','b1','b2'),('captured_at','2026-12-25T01:00:00Z','2026-12-25T02:00:00Z'),('marketId','m1','m2'),('source_id','s1','s2')]:
        rows = total(1.5, 1.7, 2.0)
        rows[0][key], rows[1][key] = left, right
        assert not attach(rows)[1], key
        rows[1][key] = left
        assert attach(rows)[1], key
    nested = [{'marketName':'First Player Total Double Faults','bookmaker':'A','choices':[total(1.5,1.7,2.0)[0]]},
              {'marketName':'First Player Total Double Faults','bookmaker':'A','choices':[total(1.5,1.7,2.0)[1]]}]
    assert not attach(nested)[1]
    rows = total(1.5,1.7,2.0)
    rows[0]['sourceId'], rows[1]['sourceId'] = 'sel1','sel2'
    assert attach([{'marketName':'First Player Total Double Faults','bookmaker':'A','choices':rows}])[1]
    rows = most(1.8)
    rows[0]['bookmaker'], rows[1]['bookmaker'] = 'A','B'
    assert not attach(rows)[1]


def test_df_flat_requires_concrete_provider_or_certified_outer_book():
    rows = total(1.5, 1.7, 2.0)
    assert not _attach_ace(card(), {'rows':rows}, CAP, 2)[1]
    assert _attach_ace(card(), {'rows':rows}, CAP, 2, certified_book='A')[1]
    for r in rows: r['bookmaker'] = 'B'
    assert not _attach_ace(card(), {'rows':rows}, CAP, 2, certified_book='A')[1]


def test_slovak_df_complete_native_pair_book_and_market_id():
    from datetime import datetime, timezone
    import pulse_sk_offer as sk
    now = datetime(2026, 12, 25, 4, 5, tzinfo=timezone.utc)
    c = card(mean=5.5)
    order = {0:0, 1:1}
    def event(book, lines):
        return {"book":book,"event_id":book+"-event","captured_at":CAP,
                "scheduled_at":c["scheduled_at"],"double_faults":lines}
    def line(mid, **extra): return {"player":0,"line":3.5,"market_id":mid,**extra}
    a=event("nike-sk",[line("nike",over=1.7,under=2.1)])
    b=event("tipsport",[line("incomplete",over=1.8),line("complete",over=1.8,under=2.1)])
    out,offered=sk.price_double_faults(c,[(a,order),(b,order)],now)
    assert offered and out["odds_bookmaker"]=="Tipsport" and out["odds"]==1.8
    assert out["odds_market_id"]=="complete" and out["market_line"]==3.5 and out["ou_side"]=="over"
    assert sk.verified_contract(out)
    split=event("nike-sk",[line("over-only",over=1.8),line("under-only",under=2.1)])
    assert sk.price_double_faults(c,[(split,order)],now)==(None,True)
