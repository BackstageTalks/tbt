"""Common-cutoff receipts and read-only paired scoring."""

from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta
import gzip
import json
from types import SimpleNamespace

import pytest

from paired_market_shadow import FIELD, build_capture, compare, verified_captures
from test_market_rank_shadow import DAY, HASH, NOW, src
from test_remaining_regressions import fake_release
from tbt.schemas import MatchRecord


CANDIDATE_HASH = "b" * 64


def fixture(*, event="a", p=.70, odds=1.6, opposite=2.4, tour="ATP"):
    champion = src(event, p=p, odds=odds, opponent=opposite)
    champion.update(tour=tour, blinq_probability=.5 + (max(p, 1 - p) - .5) * .9)
    champion["match_winner_market"]["captured_at"] = champion["betting"]["captured_at"]
    candidate = deepcopy(champion)
    candidate["model_version"] = "candidate"
    candidate["player1"]["probability"] = .77
    return champion, candidate


def capture(champion, candidate, *, history=None, sections=None, clock=NOW,
            candidate_hash=CANDIDATE_HASH):
    return build_capture(
        history or {"snapshots": []}, champion, candidate, sections or {},
        observed_at=clock, public_offer_day=DAY, champion_sha256=HASH,
        candidate_sha256=candidate_hash,
    )


def outcome(row, **changes):
    start = NOW + timedelta(hours=3)
    match = MatchRecord(
        match_id=row["id"], tour=row["tour"].lower(), scheduled_at=start,
        player1_id="p1", player1_name="Alpha", player2_id="p2", player2_name="Beta",
        winner_id="p1", status="finished",
    )
    return replace(match, **changes)


def test_capture_reads_both_models_and_raw_two_way_odds_without_mutating_inputs():
    champion, candidate = fixture()
    before = deepcopy((champion, candidate))
    receipt, counts = capture([champion], [candidate], sections={"top_daily_picks": [champion]})
    assert (champion, candidate) == before
    assert counts["new_priced_pairs"] == 1
    assert receipt["research_only"] is True
    assert receipt["champion_sha256"] == HASH
    assert receipt["candidate_sha256"] == CANDIDATE_HASH
    row, = receipt["rows"]
    assert row["market_p1"] == pytest.approx(.6)
    assert row["production_player1_probability"] == .70
    assert row["challenger_player1_probability"] == .77
    assert row["sections"] == {"top": "p1"}
    assert "winner_id" not in row and "target_player1_win" not in row


@pytest.mark.parametrize("issue", ["late", "late_quote", "market_timestamp_mismatch",
                                   "wrong_price", "wrong_selected_price", "unknown_book", "reordered",
                                   "duplicate", "candidate_time", "next_day"])
def test_ineligible_or_ambiguous_rows_do_not_create_a_receipt(issue):
    champion, candidate = fixture()
    pairs = [candidate]
    clock = NOW
    if issue == "late":
        clock += timedelta(hours=2, minutes=55)
    elif issue == "late_quote":
        captured = (NOW + timedelta(minutes=1)).isoformat()
        champion["match_winner_market"]["captured_at"] = captured
        champion["betting"]["captured_at"] = captured
    elif issue == "market_timestamp_mismatch":
        champion["match_winner_market"]["captured_at"] = NOW.isoformat()
    elif issue == "wrong_price":
        champion["match_winner_market"]["player2_odds"] = 1.22
    elif issue == "wrong_selected_price":
        champion["betting"]["odds"] = 1.22
    elif issue == "unknown_book":
        champion["match_winner_market"]["source_id_known"] = False
    elif issue == "reordered":
        candidate["player1"], candidate["player2"] = candidate["player2"], candidate["player1"]
    elif issue == "duplicate":
        pairs.append(candidate)
    elif issue == "candidate_time":
        candidate["created_at"] = NOW.isoformat()
    else:
        champion["scheduled_at"] = candidate["scheduled_at"] = "2026-09-08T12:00:00Z"
    receipt, counts = capture([champion], pairs, clock=clock)
    assert receipt is None and counts["new_priced_pairs"] == 0


def test_retries_preserve_first_prices_and_a_new_hash_starts_its_own_cohort():
    champion, candidate = fixture()
    first, _ = capture([champion], [candidate])
    history = {"snapshots": [{FIELD: first}]}
    next_receipt, counts = capture([champion], [candidate], history=history)
    assert next_receipt is None and counts["already_captured"] == 1
    new, _ = capture([champion], [candidate], history=history, candidate_hash="c" * 64)
    assert new["candidate_sha256"] != first["candidate_sha256"]
    assert list(verified_captures(history)) == [first]


def test_report_is_paired_void_safe_and_keeps_original_immutable_receipt():
    top, top_challenger = fixture()
    other, other_challenger = fixture(event="b", p=.25, odds=2.4, opposite=1.6, tour="WTA")
    missing, missing_candidate = fixture(event="c")
    receipt, _ = capture(
        [top, other, missing], [top_challenger, other_challenger, missing_candidate],
        sections={"top_daily_picks": [top, other], "prime_picks": [missing]},
    )
    history = {"snapshots": [{FIELD: receipt}]}
    before = deepcopy(history)
    clock = NOW + timedelta(hours=6)
    results = [
        outcome(top),
        outcome(other, status="finished", provider_payload={"_tbt_termination": {"reason": "retired"}}),
        outcome(missing, player2_id="different"),
    ]
    report = compare([history, history], results, asof=clock)
    assert report["automatic_promotion"] is False
    cohort, = report["cohorts"]
    assert cohort["outcomes"] == {"settled": 1, "void": 1, "pending": 1}
    assert cohort["all"]["n"] == cohort["issued_policy_cohorts"]["top"]["n"] == 1
    assert cohort["by_tour"]["WTA"]["n"] == 0
    assert cohort["top_veto_no_refill"]["0.6"]["kept"] == 1
    assert cohort["top_veto_no_refill"]["0.6"]["flat_stake_roi"] == pytest.approx(.6)
    assert cohort["minimum_400_met"] is False
    assert history == before
    json.dumps(report, allow_nan=False)

    receipt["rows"][0]["market_p1"] = .51
    with pytest.raises(ValueError, match="digest"):
        compare([history], results, asof=clock)


def test_refresh_uploads_and_independently_reads_private_capture_without_changing_feed(
    monkeypatch, tmp_path, capsys,
):
    import pipeline
    import prepare_feed

    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    monkeypatch.setattr(pipeline, "datetime", FrozenClock)
    monkeypatch.setattr(prepare_feed, "_read_confirmed_telegram_state",
                        lambda _: {"schema": 1, "attempts": {}})
    monkeypatch.setenv("TBT_OFFER_SHADOW_DISABLED", "true")
    monkeypatch.setenv("TBT_MARKET_RANK_SHADOW_ENABLED", "false")
    champion, candidate = fixture()
    upcoming = outcome(champion, winner_id=None, status="scheduled",
                       provider_payload={"id": champion["event_id"]})
    model = SimpleNamespace(version=champion["model_version"])
    artifact = tmp_path / "candidate.joblib"
    artifact.write_bytes(b"test candidate bytes")
    store, assets = fake_release(monkeypatch, tmp_path)
    def reader(repository, tag, directory):
        instance = object.__new__(type(store))
        instance.repository, instance.tag, instance.directory = repository, tag, directory
        return instance

    monkeypatch.setattr(pipeline, "ReleaseStore", reader)
    args = (store, [], [champion], [], model, {}, [upcoming])
    monkeypatch.delenv("TBT_PAIRED_MARKET_SHADOW_ENABLED", raising=False)
    monkeypatch.delenv("BLINQ_POINT_SG_SHADOW", raising=False)
    baseline = pipeline._publish_predictions(*args)
    baseline_bytes = bytes(assets["feed.json"])
    monkeypatch.setenv("BLINQ_POINT_SG_SHADOW", "true")
    monkeypatch.setenv("TBT_PAIRED_MARKET_SHADOW_ENABLED", "true")
    status = {}
    enabled = pipeline._publish_predictions(
        *args, champion_sha256=HASH, paired_candidate_predictions=[candidate],
        paired_candidate_path=artifact, paired_status_out=status,
    )
    assert status["status"] == "PREPARED"
    assert status["readback_status"] == "PRIVATE_READBACK_VERIFIED"
    assert status["counts"]["new_priced_pairs"] == 1
    assert assets["feed.json"] == baseline_bytes
    assert enabled == baseline
    assert not any(FIELD in assets[name].decode() for name in ("feed.json", "ledger.json"))
    history = json.loads(gzip.decompress(assets["selection_candidates_2026-09.json.gz"]))
    receipt, = verified_captures(history)
    assert len(receipt["rows"]) == 1
    assert "PRIVATE_READBACK_VERIFIED" in capsys.readouterr().out


def _offline_publish_fixture(monkeypatch, tmp_path):
    import pipeline
    import prepare_feed

    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    monkeypatch.setattr(pipeline, "datetime", FrozenClock)
    monkeypatch.setattr(prepare_feed, "_read_confirmed_telegram_state",
                        lambda _: {"schema": 1, "attempts": {}})
    monkeypatch.setenv("TBT_OFFER_SHADOW_DISABLED", "true")
    monkeypatch.setenv("TBT_MARKET_RANK_SHADOW_ENABLED", "false")
    monkeypatch.delenv("BLINQ_SELECTION_V2_SHADOW", raising=False)
    champion, candidate = fixture()
    upcoming = outcome(champion, winner_id=None, status="scheduled",
                       provider_payload={"id": champion["event_id"]})
    artifact = tmp_path / "candidate.joblib"
    artifact.write_bytes(b"test candidate bytes")
    store, assets = fake_release(monkeypatch, tmp_path)

    def reader(repository, tag, directory):
        instance = object.__new__(type(store))
        instance.repository, instance.tag, instance.directory = repository, tag, directory
        return instance

    monkeypatch.setattr(pipeline, "ReleaseStore", reader)
    return (store, [], [champion], [], SimpleNamespace(version=champion["model_version"]),
            {}, [upcoming]), {"champion_sha256": HASH, "paired_candidate_predictions": [candidate],
                              "paired_candidate_path": artifact}, assets


def test_high_memory_morning_status_exists_without_candidate_snapshot(monkeypatch, tmp_path, capsys):
    import paired_market_shadow
    import pipeline

    args, model_pair, assets = _offline_publish_fixture(monkeypatch, tmp_path)
    monkeypatch.setenv("MORNING_REFRESH", "true")
    memory_phases = []
    def memory_peak(phase, *, collect=False):
        memory_phases.append(phase)
        return 13_771

    def unexpected_call(*args, **kwargs):
        pytest.fail("high-memory handoff must not build the optional candidate archive or paired cohort")

    monkeypatch.setattr(pipeline, "_memory_checkpoint", memory_peak)
    # #1945: archive phases are judged on current headroom, not lifetime peak.
    monkeypatch.setattr(pipeline, "_available_mib", lambda: 900)
    monkeypatch.setattr(pipeline, "build_selection_candidate_snapshot", unexpected_call)
    monkeypatch.setattr(paired_market_shadow, "build_capture", unexpected_call)
    monkeypatch.setenv("TBT_PAIRED_MARKET_SHADOW_ENABLED", "false")
    baseline = {}
    pipeline._publish_predictions(*args, morning_refresh=True, paired_status_out=baseline, **model_pair)
    orig = {name: bytes(assets[name]) for name in ("feed.json", "ledger.json", "daily_offer_snapshot.json")}
    assert baseline["status"] == "DISABLED"
    capsys.readouterr()

    monkeypatch.setenv("TBT_PAIRED_MARKET_SHADOW_ENABLED", "true")
    receipt = {}
    pipeline._publish_predictions(*args, morning_refresh=True, paired_status_out=receipt, **model_pair)
    assert receipt["status"] == receipt["candidate_archive_status"] == "SKIPPED_MORNING_MEMORY_BUDGET"
    assert receipt["phase"] == "paired_capture" and receipt["readback_status"] == "NOT_ATTEMPTED"
    assert receipt["counts"] == {}
    assert memory_phases[-2:] == ["paired_capture", "selection_diagnostics"]
    assert not any(name.startswith("selection_candidates_") for name in assets)
    assert {name: bytes(assets[name]) for name in orig} == orig
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    captured = [x["paired_market_shadow_status"] for x in lines if "paired_market_shadow_status" in x]
    assert captured == [receipt]
    assert len(json.dumps(receipt)) < 500


def test_paired_failure_never_exports_raw_exception(monkeypatch, tmp_path, capsys):
    import paired_market_shadow
    import pipeline

    args, model_pair, assets = _offline_publish_fixture(monkeypatch, tmp_path)
    monkeypatch.setenv("TBT_PAIRED_MARKET_SHADOW_ENABLED", "true")
    monkeypatch.delenv("MORNING_REFRESH", raising=False)
    sensitive = "raw-private-error-example"
    def fail(*args, **kwargs):
        raise RuntimeError(sensitive)

    monkeypatch.setattr(paired_market_shadow, "build_capture", fail)
    receipt = {}
    pipeline._publish_predictions(*args, paired_status_out=receipt, **model_pair)
    assert receipt["status"] == "FAILED"
    assert receipt["phase"] == "paired_capture"
    assert "detail" not in receipt
    blob = assets["selection_candidates_2026-09.json.gz"]
    archived = json.loads(gzip.decompress(blob))["snapshots"][-1]
    assert archived["paired_market_shadow_status"] == {"status": "FAILED", "counts": {}}
    assert FIELD not in archived
    assert sensitive not in capsys.readouterr().out
    assert sensitive.encode() not in gzip.decompress(blob)


def test_paired_status_accepts_only_bounded_aggregate_counters(monkeypatch, tmp_path, capsys):
    import paired_market_shadow
    import pipeline

    args, model_pair, assets = _offline_publish_fixture(monkeypatch, tmp_path)
    monkeypatch.setenv("TBT_PAIRED_MARKET_SHADOW_ENABLED", "true")
    monkeypatch.delenv("MORNING_REFRESH", raising=False)
    monkeypatch.setattr(paired_market_shadow, "build_capture", lambda *a, **k: (
        None, {"offer_day_fixtures": 8, "new_priced_pairs": 0, "invalid_probability": "unknown text",
               "already_captured": 99_999_999_999, "missing_or_ambiguous_pair": True,
               "untrusted_private_rows": ["test-private-data"]}))
    receipt = {}
    pipeline._publish_predictions(*args, paired_status_out=receipt, **model_pair)
    assert receipt["status"] == "NO_NEW_VERIFIED_PRICE_PAIRS"
    assert receipt["readback_status"] == "ARCHIVE_VERIFIED_NO_NEW_CAPTURE"
    assert receipt["counts"] == {"offer_day_fixtures": 8, "new_priced_pairs": 0}
    assert "test-private-data" not in capsys.readouterr().out
    asset = gzip.decompress(assets["selection_candidates_2026-09.json.gz"])
    assert b"test-private-data" not in asset


def test_status_names_later_memory_gate_without_claiming_private_readback(monkeypatch, tmp_path, capsys):
    import pipeline
    import paired_market_shadow

    args, model_pair, assets = _offline_publish_fixture(monkeypatch, tmp_path)
    monkeypatch.setenv("MORNING_REFRESH", "true")
    monkeypatch.setenv("TBT_PAIRED_MARKET_SHADOW_ENABLED", "true")
    monkeypatch.setattr(pipeline, "_memory_checkpoint",
                        lambda phase, **_: 12_500 if phase == "selection_diagnostics" else 10_000)
    # #1945: headroom is sufficient at paired_capture, exhausted at selection_diagnostics.
    headroom = iter([4_000, 900])
    monkeypatch.setattr(pipeline, "_available_mib", lambda: next(headroom))

    def unexpected_call(*args, **kwargs):
        pytest.fail("the later budget gate must still prevent capture")

    monkeypatch.setattr(paired_market_shadow, "build_capture", unexpected_call)
    receipt = {}
    pipeline._publish_predictions(*args, morning_refresh=True, paired_status_out=receipt, **model_pair)
    assert receipt["status"] == "SKIPPED_MORNING_MEMORY_BUDGET"
    assert receipt["phase"] == "selection_diagnostics"
    assert receipt["readback_status"] == "NOT_ATTEMPTED"
    assert "feed.json" in assets and not any(x.startswith("selection_candidates_") for x in assets)


def test_archive_upload_failure_observed_without_failing_public_bundle(monkeypatch, tmp_path, capsys):
    import pipeline

    args, model_pair, assets = _offline_publish_fixture(monkeypatch, tmp_path)
    monkeypatch.setenv("MORNING_REFRESH", "true")
    monkeypatch.setenv("TBT_PAIRED_MARKET_SHADOW_ENABLED", "true")
    monkeypatch.setattr(pipeline, "_memory_checkpoint", lambda phase, **_: 4_000)
    monkeypatch.setattr(pipeline, "_available_mib", lambda: 4096)
    store = args[0]
    real_upload = store.upload_bundle

    def selective_upload(paths, **kwargs):
        if any(p.name.startswith("selection_candidates_") for p in paths):
            raise RuntimeError("private-storage-failure-detail")
        return real_upload(paths, **kwargs)

    monkeypatch.setattr(store, "upload_bundle", selective_upload)
    receipt = {}
    pipeline._publish_predictions(*args, morning_refresh=True, paired_status_out=receipt, **model_pair)
    assert receipt["status"] == "PREPARED"
    assert receipt["candidate_archive_status"] == "UPLOAD_FAILED"
    assert receipt["readback_status"] == "NOT_ATTEMPTED"
    assert "feed.json" in assets and not any(x.startswith("selection_candidates_") for x in assets)
    assert "private-storage-failure-detail" not in capsys.readouterr().out


def test_observed_morning_peak_no_longer_blocks_archive_when_headroom_exists(monkeypatch, tmp_path):
    """#1945: VmHWM 13,994 MiB (run 46801318871) with real free memory archives."""
    import pipeline

    args, model_pair, assets = _offline_publish_fixture(monkeypatch, tmp_path)
    monkeypatch.setenv("MORNING_REFRESH", "true")
    monkeypatch.setenv("TBT_PAIRED_MARKET_SHADOW_ENABLED", "true")
    monkeypatch.setattr(pipeline, "_memory_checkpoint", lambda phase, **_: 13_994)
    monkeypatch.setattr(pipeline, "_available_mib", lambda: 2_400)
    receipt = {}
    pipeline._publish_predictions(*args, morning_refresh=True, paired_status_out=receipt, **model_pair)
    assert receipt["status"] == "PREPARED"
    assert receipt["candidate_archive_status"] == "UPLOADED_UNVERIFIED"
    assert receipt["readback_status"] == "PRIVATE_READBACK_VERIFIED"
    assert any(x.startswith("selection_candidates_") for x in assets)


def test_private_value_2266_does_not_change_feed(monkeypatch, tmp_path):
    import pipeline
    args, _, assets = _offline_publish_fixture(monkeypatch, tmp_path)
    monkeypatch.setenv("TBT_VALUE_SERVE_RETURN", "true")
    monkeypatch.setenv("TBT_VALUE_LEVELS", "ATP,ITF-M")
    args[2][0] = fixture(odds=1.85, opposite=1.88)[0]   # coin flip, gap <= 3 %
    pipeline._publish_predictions(*args)
    before = bytes(assets["feed.json"])
    monkeypatch.setenv("TBT_OFFER_SHADOW_DISABLED", "false")
    monkeypatch.setattr(pipeline, "_publish_offer_shadow", lambda *_: None)
    pipeline._publish_predictions(*args)
    assert assets["feed.json"] == before
    for name in ("feed.json", "ledger.json", "daily_offer_snapshot.json"):
        assert b"shadow_2266" not in assets[name]
    history = json.loads(gzip.decompress(assets["selection_candidates_2026-09.json.gz"]))
    assert history["snapshots"][-1]["shadow_2266_status"]["status"] == "already_recorded"
    assert "tier_baseline" in history["snapshots"][0]["offer_shadow"]["variants"]
    batch = history["snapshots"][0]["shadow_2266"]
    assert [r["variant"] for r in batch["rows"]] == ["shadow_2266"]


@pytest.mark.parametrize("disabled,allowed,status", [
    ("true", True, "no_eligible_value"), ("false", False, "memory_budget"),
    ("false", True, "no_eligible_value"),
])
def test_private_shadow_reason(monkeypatch, tmp_path, disabled, allowed, status):
    import pipeline
    args, _, assets = _offline_publish_fixture(monkeypatch, tmp_path)
    monkeypatch.setenv("TBT_OFFER_SHADOW_DISABLED", disabled)
    monkeypatch.setattr(pipeline, "_optional_allowed", lambda phase: phase != "offer_shadow" and (
        phase != "value_shadow_2266" or allowed))
    pipeline._publish_predictions(*args)
    history = json.loads(gzip.decompress(assets["selection_candidates_2026-09.json.gz"]))
    snap = history["snapshots"][-1]
    assert snap["shadow_2266_status"]["status"] == status
    assert "shadow_2266" not in snap
    assert b"shadow_2266" not in assets["feed.json"]
