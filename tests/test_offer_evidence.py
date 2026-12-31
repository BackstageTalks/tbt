from datetime import date
import json

from ace_contract_report import grade, price
from closing_observations import strict_order
from issued_replay_evidence import stamp
from morning_diagnostics import report, annotate
from offer_operations import impact, readback_lines, failures


def test_void_push_and_side():
    row = dict(market="most_aces", result={"actual_count": 4., "opponent_actual_count": 4., "correct": False})
    assert grade(row) == "push"
    row["result"]["opponent_actual_count"] = 5.
    assert grade(row) == 0
    assert grade(dict(row, market="aces", market_line=4.5, ou_side="under")) == "conflict"
    assert grade(dict(row, market="aces", market_line=4.5, ou_side="over")) == 0
    assert grade(dict(row, result=dict(status="void"))) == "void"


def test_sk_contract_must_match():
    at = "2027-01-03T08:00:00Z"
    start = "2027-01-03T12:00:00Z"
    pub = dict(market="aces", selection_id="x", odds_source="pulse_sk", provider_id=5, odds_bookmaker="synthetic",
               odds_provider_event_id="test", odds_contract_version="ace_df_real_api_v1",
               price_status="priced_projection", captured_at=at, odds=1.75, price_contract="player_total_ou",
               market_line=4.5, ou_side="over")
    snap = dict(event_id="fx", selection_id="x", feed_generated_at=at, market_captured_at=at, scheduled_at=start,
                odds=1.75, projection=dict(ou_side="over", market_line=4.5),
                ace_ou_probability_evidence=dict(side="over", line=4.5, selection_id="x", event_id="fx",
                    scheduled_at=start, quote=dict(source="pulse_sk", captured_at=at, decimal_odds=1.75)))
    assert price(pub, snap, stamp(at)) == 1.75
    for change in (dict(ou_side="under"), dict(market_line=5.5), dict(odds=1.8), dict(captured_at=start)):
        assert price({**pub, **change}, snap, stamp(at)) is None


def test_no_alias_or_replaced_player():
    row = dict(player1=dict(id="1",name="A"), player2=dict(id="2",name="B"))
    proof = dict(players=row)
    assert strict_order(["B","A"], proof, row) == {0:1, 1:0}
    assert strict_order(["A","B."], proof, row) is None
    assert strict_order(["A","B"], proof, dict(row,player2=dict(id="3",name="B"))) is None
    assert strict_order(["A","B"], {}, row) is None


def test_no_snapshot_vs_unrecoverable():
    day = date(2027,1,1)
    first = dict(generated_at="2027-01-01T08:00:00Z",rows=[dict(event_id="x")])
    annotate(first)
    later = dict(first, generated_at="2027-01-01T09:00:00Z", rows=[])
    out = report([later, first], {}, day, day.replace(day=2))
    assert out["days"] == {"unrestorable":1, "missing":1}
    assert out["gates"] == {"missing_created_at":1}


def test_readback_not_echo_or_other_attempt():
    digest = "d"*64
    line = "BLINQ_SERVING_READBACK " + json.dumps(dict(status="verified", target_offer_day="2027-01-01", stale=False, file_sha256=digest))
    receipts = [dict(schema=1, stage="prepared", target_offer_day="2027-01-01", run="7", attempt="2", file_sha256=digest, source="admin")]
    proofs = list(readback_lines(7, 2, ["echo "+line, "2027-01-01T09:00:00Z "+line]))
    assert len(proofs) == 1
    assert list(impact(receipts, proofs))[0]["confirmed"]
    for change in (dict(stale=True),dict(target_offer_day="2026-12-31"),dict(attempt="3"),dict(file_sha256="a"*64)):
        assert not list(impact(receipts, [{**proofs[0], **change}]))[0]["confirmed"]
    assert not list(impact(receipts, proofs*2))[0]["confirmed"]
    assert not list(impact(receipts*2, proofs))[0]["confirmed"]
    assert list(impact([], proofs))[0]["issues"] == ["missing_receipt"]
    assert failures([[1,"p","a","failure","push",1,"x"],[2,"p","b","success","push",1,"y"]]) == {"other_sha":1}

def test_candidate_freeze_uses_only_strict_prime(monkeypatch):
    import morning_diagnostics as diag
    from tbt.services.market_blend import blend
    row = dict(selected_section="prime", betting={"fair_implied_probability": .7, "odds": 1.495})
    monkeypatch.setattr(diag.waves, "restore", lambda raw, at, day: raw)
    monkeypatch.setattr(diag.waves, "model_for", lambda row: .8)
    monkeypatch.setattr(diag, "provenance", lambda row, at: "single")
    monkeypatch.setattr(diag, "_market_card", lambda row: None)
    snap = dict(generated_at="2027-01-03T08:00:00Z", rows=[
        row, dict(row, selected_section="value"),
        dict(row, betting=dict(row["betting"], odds=1.19)),
        dict(row, betting=dict(row["betting"], odds=1.50))])
    diag.annotate(snap)
    assert row["morning_evidence"]["candidate"] == blend(.8,.7)
    assert all("candidate" not in r["morning_evidence"] for r in snap["rows"][1:])
    assert row["selected_section"] == "prime"


def test_repeated_receipt_does_not_replace_first(tmp_path, monkeypatch):
    import offer_receipt
    import pytest
    monkeypatch.setenv("GITHUB_RUN_ID","100")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT","1")
    monkeypatch.setenv("RUNNER_TEMP",str(tmp_path))
    offer_receipt.main("flags","cache")
    with pytest.raises(FileExistsError):
        offer_receipt.main("flags","admin")
    assert json.loads((tmp_path/"offer-100-1.json").read_text())["source"] == "cache"


def test_strict_book_requires_unique_preissue_snapshot(monkeypatch):
    from closing_observations import _book_contract
    monkeypatch.setenv("BLINQ_STRICT_PULSE_IDENTITY","true")
    at = stamp("2027-01-03T08:00:00Z")
    start = stamp("2027-01-03T12:00:00Z")
    players = dict(player1=dict(id="1",name="A"), player2=dict(id="2",name="B"))
    row = dict(event_id="one", **players)
    pub = dict(market="match_winner",selection_id="1",odds=1.75)
    frozen = dict(event_id="one", players=players, scheduled_at=start.isoformat(), odds_source="pulse_sk",
                  odds_bookmaker="Tipsport", odds_provider_event_id="native", odds=1.75,
                  market_captured_at=at.isoformat(),
                  two_way_match_winner=dict(captured_at=at.isoformat(),player1_odds=1.75,player2_odds=2.1))
    common = dict(provider="pulse_sk",bookmaker="Tipsport",event_id="native", market="MATCH_RESULT",
                  line=None,home="B",away="A",captured_at=at,completed_at=at,scheduled_at=start,per_event=True)
    pair = [dict(common,selection="AWAY",odds=1.75),dict(common,selection="HOME",odds=2.1)]
    assert _book_contract(row,pub,frozen,[pair],start,at)["side"] == "A"
    for frames in ([], [pair,pair], [[dict(q,home="C") for q in pair]], [[dict(q,completed_at=start) for q in pair]]):
        assert _book_contract(row,pub,frozen,frames,start,at) is None


def test_current_locks_release_and_boundaries():
    from morning_diagnostics import model_release, locks_band
    for release in ("v7.2.1", "v7.2.3"):
        assert model_release(release + "-v201-20261223T014825921034Z") == release
        assert model_release(release) == release
    assert model_release("v7.2.3-unverified") == "other"
    assert [locks_band(x) for x in (None, 1.19, 1.20, 1.49, 1.495, 1.50)] == [
        "missing_price", "below_floor", "current", "current", "current", "above_ceiling"]
