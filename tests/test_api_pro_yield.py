import api_pro_yield as a
from datetime import datetime, timedelta, timezone
from dataclasses import replace
import json
import pytest
from empty_event_order import EmptyEventOrder, EMPTY
from download_tennis_history import auto_statistics_order

NOW = datetime(2026, 12, 27, tzinfo=timezone.utc)


def row(factory, event="1", tour="atp", itf=True):
    return replace(factory(event, "p", "q", "p"), scheduled_at=NOW-timedelta(days=90),
                   tour=tour, tournament_id=event, tournament="M15 X" if itf else "Open",
                   tournament_level="ITF Men" if itf else tour.upper()+" 250",
                   round_name="1", stats={}, provider_payload={})


def key(m):
    return a.bucket(m) + ":" + a.event(m)


def receipt(factory):
    m = row(factory)
    policy = a.YieldPolicy("night", set())
    m.stats = {"p1_aces": 0, "archive": 9, "p2_aces": 2}
    policy.record(m, {"p2_aces": 1}, 2)
    policy.record(m, {"p1_aces": 0}, 0)
    return dict(lane="auto", api_pro=policy.report(5), used_calls=5, backfill_requests=3,
                persisted_new_values_by_field={"p1_aces": 1, "p2_aces": 1, "archive": 1})


PROOF = dict(status="VERIFIED", repeat_new_values=0, persisted_new_statistic_values=3,
             persisted_new_values_by_field={"p1_aces": 1, "p2_aces": 1, "archive": 1})


def test_per_100_paid_retries_calendar_local_and_archive(match_factory):
    data = a.validated(receipt(match_factory), PROOF)
    assert data["paid_model_fields"] == data["local"] == 1
    assert data["fields_per_100_statistics_calls"] == 50
    assert data["fields_per_100_total_calls"] == 20
    assert a.YieldPolicy("day", set()).report(0)["fields_per_100_total_calls"] is None


@pytest.mark.parametrize("change", [dict(used_calls=6), dict(lane="other"),
    dict(collection_error="partial"), dict(used_calls=-1),
    dict(persisted_new_values_by_field={}), dict(backfill_requests=-1)])
def test_bad_proof_rejected(match_factory, change):
    with pytest.raises(ValueError):
        a.validated(receipt(match_factory) | change, PROOF)


def test_only_verified_recent_unique_assets(monkeypatch, match_factory):
    raw = json.dumps(receipt(match_factory)).encode()
    asset = dict(id=1, name="summary.json", size=len(raw), digest="sha256:"+a.sha256(raw).hexdigest())
    proof = json.dumps(PROOF).encode()
    proof_asset = dict(id=2, name="statistics_readback.json", size=len(proof),
                       digest="sha256:"+a.sha256(proof).hexdigest())
    def release(n, **kwargs):
        return dict(tag_name=f"blinq-cdb-fill-auto-{n}-1", immutable=True,
                    published_at=NOW.isoformat(), assets=[asset, proof_asset]) | kwargs
    releases = [release(1), release(1), release(2, immutable=False),
                release(3, assets=[asset | dict(digest="wrong")]),
                release(4, published_at=(NOW-timedelta(days=15)).isoformat())]
    monkeypatch.setattr(a.subprocess, "check_output", lambda cmd, **kw:
                        (proof if cmd[2].endswith("/2") else raw) if "/assets/" in cmd[2] else json.dumps(releases).encode())
    assert a.fetch(NOW) == [["1", "night", receipt(match_factory)["api_pro"]["events"], []]]


def test_active_players_event_and_draw_isolation(match_factory):
    good, bad, active = [row(match_factory, str(i)) for i in range(3)]
    active.player1_id = "live"
    samples = [(i, "day", {key(good): [10, 30], key(bad): [10, 0]}, []) for i in range(2)]
    p = a.YieldPolicy("night", {"live"}, samples)
    assert p.weight("itf:atp") == 1
    assert p.weight(a.event(replace(good, round_name="Qualification"))) == 1
    assert list(auto_statistics_order([bad, good, active], set(), NOW, policy=p)) == [active, good, bad]
    assert a.YieldPolicy("night", set(), samples[:1]).weight(a.event(good)) == 1


@pytest.mark.parametrize("itf", [True, False])
@pytest.mark.parametrize("phase", ["day", "night"])
def test_shift_attempts_and_keep_exploration(match_factory, itf, phase):
    x, y = [row(match_factory, "same", tour, itf) for tour in ("atp", "wta")]
    p = a.YieldPolicy(phase, set(), [(i, phase, {key(x): [10, 0], key(y): [10, 30]}, [])
                                    for i in range(2)])
    assert p.weight(a.bucket(x)) == .75 and p.weight(a.bucket(y)) == 1.25
    calls = 0
    queue = auto_statistics_order([x, y]*60, set(), NOW, lambda: calls, policy=p)
    first = []
    for m in queue:
        calls += 2 if m is x else 1
        first.append(m.tour)
        if len(first) == 40:
            break
    assert 0 < first.count("atp") < first.count("wta")
    assert len(list(queue)) == 80


def test_negative_memory_expires_and_positive_overrides(match_factory):
    m = row(match_factory)
    def check(age, hit=False):
        marker = {"reason": EMPTY, "fetched_at": (NOW-timedelta(days=age)).isoformat()}
        stored = [replace(m, provider_payload={"_tbt_statistics": marker}) for _ in range(3)]
        if hit:
            stored.append(replace(m, provider_payload={"_tbt_statistics": {"status":"available"}}))
        order = EmptyEventOrder([m], stored, NOW, stop_empty_day=True)
        order.policy = a.YieldPolicy("day", set())
        result = list(order)
        assert order.cooldown_held == order.not_asked == int(not result)
        return result
    assert check(1) == []
    assert check(14) == check(1, True) == check(-1) == [m]
    assert not m.provider_payload


@pytest.mark.parametrize("proof", [dict(repeat_new_values=1), dict(status="FAILED"),
                       dict(persisted_new_statistic_values=1)])
def test_independent_readback_required(match_factory, proof):
    with pytest.raises(ValueError):
        a.validated(receipt(match_factory), PROOF | proof)


def test_dry_calendar_preserves_phase_and_recovers():
    samples = [["1", "night", {}, [30, 0]], ["2", "night", {}, [30, 0]]]
    assert a.YieldPolicy("night", set(), samples).trial_days(10) == 5
    assert a.YieldPolicy("day", set(), samples).trial_days(10) == 10
    samples.insert(0, ["3", "night", {}, [20, 1]])
    assert a.YieldPolicy("night", set(), samples).trial_days(10) == 10


def test_corrupt_input_keeps_baseline_weights(monkeypatch, tmp_path):
    p = tmp_path / "cache"
    p.write_text("invalid")
    monkeypatch.setenv("CDB_YIELD_INPUT", str(p))
    policy = a.load("night", set())
    assert policy.weight("main:atp") == 1 and not policy.runs


@pytest.mark.parametrize("field,invalid", [("version", True), ("statistics_calls", 2.0),
                                           ("paid_model_fields", True)])
def test_receipt_requires_strict_integers(match_factory, field, invalid):
    summary = receipt(match_factory)
    summary["api_pro"][field] = invalid
    with pytest.raises(ValueError):
        a.validated(summary, PROOF)


def test_reject_boolean_independent_count(match_factory):
    proof = PROOF | {"persisted_new_values_by_field":
                     PROOF["persisted_new_values_by_field"] | {"p1_aces": True}}
    with pytest.raises(ValueError):
        a.validated(receipt(match_factory), proof)


def test_day_burst_keeps_night_evidence_and_requires_explicit_calendar_counts(monkeypatch, match_factory):
    blobs = {}
    fetched = []
    def asset(name, data):
        ident = len(blobs) + 1
        raw = blobs[ident] = json.dumps(data).encode()
        return dict(id=ident, name=name, size=len(raw), digest="sha256:"+a.sha256(raw).hexdigest())

    def release(n, stamp, phase, **calendar):
        sample = receipt(match_factory) | dict(backfill_requests=30, used_calls=32) | calendar
        sample["api_pro"]["phase"] = phase
        return dict(tag_name=f"blinq-cdb-fill-auto-{n}-1", immutable=True,
                    published_at=stamp.isoformat(),
                    assets=[asset("summary.json", sample), asset("statistics_readback.json", PROOF)])

    day = NOW - timedelta(hours=8)
    releases = [release(i, day-timedelta(minutes=i), "day", backfill_days=1)
                for i in range(14)]
    # No proof of new-match count, no proof of completed days, and a
    # malformed day count must all stay out of dry-calendar history.
    releases += [release(14, day-timedelta(minutes=14), "day", backfill_new_matches=0),
                 release(15, day-timedelta(minutes=15), "day", backfill_new_matches=0, backfill_days=True)]
    nights = [release(i, NOW-timedelta(hours=23, minutes=i), "night",
                      backfill_days=2, backfill_new_matches=0) for i in (20, 21)]
    # A child with no yield metadata consumes a slot but contributes no evidence.
    child = release(19, NOW-timedelta(hours=23), "night")
    child["assets"] = [asset("summary.json", {})]
    releases = [child] + nights[::-1] + [releases[0]] + releases[::-1]
    def api(cmd, **kwargs):
        if "/assets/" not in cmd[2]:
            return json.dumps(releases).encode()
        ident = int(cmd[2].rsplit("/", 1)[1])
        fetched.append(ident)
        return blobs[ident]
    monkeypatch.setattr(a.subprocess, "check_output", api)
    samples = a.fetch(NOW)
    assert [s[0] for s in samples] == [str(i) for i in range(9)] + ["20", "21"]
    assert len(fetched) == 23
    assert a.YieldPolicy("night", set(), samples).trial_days(10) == 5
    assert a.YieldPolicy("day", set(), samples).calendar == []
    # Publication window must never relabel an authenticated receipt.
    releases[:] = [release(22, day, "night", backfill_days=1, backfill_new_matches=0),
                   release(23, day, "day", backfill_new_matches=0),
                   release(24, day, "day", backfill_days=True, backfill_new_matches=0)]
    samples = a.fetch(NOW)
    assert samples[0][1] == "night"
    assert a.YieldPolicy("day", set(), samples).calendar == []
