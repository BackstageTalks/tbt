from dataclasses import replace
from datetime import datetime, timedelta, timezone
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace
import copy
import hashlib
import json

import httpx
import numpy as np
import pandas as pd
import pytest

import pipeline
import release_store
from tbt.data.history_snapshot import (
    merge_matches,
    _merge_record,
    write_snapshot,
    write_year_partition,
    load_snapshot,
    load_partitions,
    load_manifest,
)
from tbt.data.provider_context import minimize_provider_payload, merge_provider_context
from tbt.models.feature_builder import FeatureBuilder
from tbt.providers.rapidapi import RapidTennisClient
from tbt.errors import ProviderError
from tbt.services import backtest_service, training
from tbt.services.engine import predict, reconcile_ledger, confirm_publication


def test_conflicting_provider_events_never_collapse(match_factory):
    a = replace(match_factory('a', 'A', 'B', 'A'), provider_payload={'id': 1})
    b = replace(a, match_id='b', provider_payload={'id': 2})
    c = replace(b, tournament='Other Open', scheduled_at=b.scheduled_at + timedelta(hours=3))
    for right in (b, c, replace(b, match_id=a.match_id)):
        for order in permutations([a, right]):
            assert len(merge_matches(order)) == 2


def test_synthetic_match_id_never_overrides_time_or_tournament_conflict(match_factory):
    base = match_factory('collision', 'A', 'B', 'A')
    other = replace(base, tournament='Other Open',
                    scheduled_at=base.scheduled_at + timedelta(hours=3),
                    provider_payload={})
    assert len(merge_matches([base, other])) == 2
    known = replace(other, provider_payload={'id': 222})
    assert len(merge_matches([base, known])) == 2


def test_fallback_requires_time_tournament_and_unique_match(match_factory):
    a = match_factory('a', 'A', 'B', 'A')
    assert len(merge_matches([a, replace(a, match_id='b')])) == 1
    for changes in ({'tournament': ''}, {'tournament': 'Other'},
                    {'scheduled_at': a.scheduled_at + timedelta(minutes=1)}):
        assert len(merge_matches([a, replace(a, match_id='b', **changes)])) == 2
    known1 = replace(a, match_id='known1', provider_payload={'id': 1})
    known2 = replace(a, match_id='known2', provider_payload={'id': 2})
    for order in permutations([a, known1, known2]):
        assert len(merge_matches(order)) == 3


@pytest.mark.parametrize('incoming_richer', [False, True])
def test_reversed_merge_keeps_statistics_and_ranks_with_player(match_factory, incoming_richer):
    a = replace(match_factory('a', 'A', 'B', 'A'), player1_rank=10, player2_rank=80,
                stats={'p1_aces': 10, 'p2_aces': 2, 'p1_double_faults': 3})
    b = replace(a.swapped(), player1_rank=None, player2_rank=None, stats={})
    if incoming_richer:
        b.provider_payload = {'_tbt_environment': {'venue_resolved': True}}
    result = _merge_record(a, b)
    assert result.player1_id == ('B' if incoming_richer else 'A')
    rank_by_player = {result.player1_id: result.player1_rank, result.player2_id: result.player2_rank}
    aces_by_player = {result.player1_id: result.stats['p1_aces'], result.player2_id: result.stats['p2_aces']}
    assert rank_by_player == {'A': 10, 'B': 80}
    assert aces_by_player == {'A': 10, 'B': 2}
    assert a.stats['p1_aces'] == 10
    with pytest.raises(ValueError, match='incompatible'):
        _merge_record(a, replace(b, player2_id='C'))


def test_newer_winner_correction_overrides_richer_old_result(match_factory):
    old = replace(
        match_factory("winner-correction", "A", "B", "A"),
        stats={"p1_aces": 12, "p2_aces": 3},
        provider_payload={"_tbt_provider_event_id": "event-1"},
    )
    corrected = replace(
        old.swapped(),
        winner_id="B",
        stats={},
        provider_payload={"_tbt_provider_event_id": "event-1"},
    )

    merged = merge_matches([old], [corrected])
    assert len(merged) == 1
    assert merged[0].winner_id == "B"
    aces = {
        merged[0].player1_id: merged[0].stats["p1_aces"],
        merged[0].player2_id: merged[0].stats["p2_aces"],
    }
    assert aces == {"A": 12, "B": 3}


def test_rank_provenance_survives_parquet_and_does_not_certify_other_ranks(match_factory, tmp_path):
    marker = {'point_in_time': True, 'source': 'historical', 'as_of': '2024-12-30T00:00:00+00:00'}
    a = replace(match_factory('a', 'A', 'B', 'A'), player1_rank=10, player2_rank=80,
                provider_payload={'_tbt_rank_provenance': marker, 'large_raw_response': [1, 2, 3]})
    path = tmp_path / 'history.parquet'
    write_snapshot([a], path)
    restored = load_snapshot(path)[0]
    assert restored.provider_payload['_tbt_rank_provenance'] == marker
    assert 'large_raw_response' not in restored.provider_payload
    cleaned, report = training._enforce_rank_provenance([restored])
    assert report['verified_rows'] == 1 and cleaned[0].player1_rank == 10
    b = replace(a, player1_rank=99, player2_rank=None,
                provider_payload={'_tbt_environment': {'venue_resolved': True}})
    merged = _merge_record(a, b)
    assert '_tbt_rank_provenance' not in merged.provider_payload
    assert training._enforce_rank_provenance([merged])[0][0].player1_rank is None
    merged_context = merge_provider_context(a.provider_payload, {'_tbt_rank_provenance': {'source': 'current'}})
    assert merged_context['_tbt_rank_provenance'] == {'source': 'current'}


def test_training_replay_order_and_whole_utc_day_snapshots(match_factory):
    early = replace(match_factory('z', 'A', 'B', 'A'), scheduled_at=datetime(2025, 1, 1, 8, tzinfo=timezone.utc))
    late = replace(match_factory('a', 'A', 'B', 'B'), scheduled_at=early.scheduled_at + timedelta(hours=10))
    # A different timezone must not split the same UTC day.
    late.scheduled_at = late.scheduled_at.astimezone(timezone(timedelta(hours=8)))
    training_builder, replay_builder = FeatureBuilder(), FeatureBuilder()
    frame = training_builder.build_training_frame([late, early])
    replay_builder.replay([late, early])
    assert list(frame.match_id) == ['z', 'a']
    assert (frame.data_depth == 0).all()
    future = match_factory('future', 'A', 'B', None, day=3)
    assert training_builder.snapshot(future) == replay_builder.snapshot(future)


def test_backtest_rejects_duplicate_event_before_features(match_factory):
    a = replace(match_factory('a', 'A', 'B', 'A'), provider_payload={'id': 1})
    with pytest.raises(ValueError, match='Duplicate'):
        backtest_service.walk_forward_backtest([a, replace(a, match_id='b')])


def test_backtest_enforces_training_eligibility_and_rank_policy(monkeypatch, match_factory):
    a = replace(match_factory('a', 'A', 'B', 'A'), player1_rank=10, player2_rank=80)
    b = replace(a, match_id='invalid', stats={'p1_aces': 'bad'})
    c = replace(a, match_id='future', scheduled_at=datetime.now(timezone.utc) + timedelta(days=1))
    expected = training._enforce_rank_provenance(training.audit_history([a, b, c])[0])[0]
    def capture(self, matches):
        assert matches == expected
        assert matches[0].player1_rank is None
        raise RuntimeError('policy_checked')
    monkeypatch.setattr(FeatureBuilder, 'build_training_frame', capture)
    with pytest.raises(RuntimeError, match='policy_checked'):
        backtest_service.walk_forward_backtest([a, b, c])


def test_prediction_requires_post_deploy_confirmation(match_factory):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    soon = replace(match_factory('soon', 'A', 'B', None), scheduled_at=start + timedelta(seconds=5))
    later = replace(soon, match_id='later', scheduled_at=start + timedelta(hours=1))
    model = SimpleNamespace(version='test', predict_proba=lambda frame: np.full(len(frame), .7))
    drafts = predict(model, [], [soon, later], start)
    records = reconcile_ledger([], drafts, [], start)
    assert all(row['issued_at'] is None for row in records)
    publication = start + timedelta(seconds=10)
    confirmed = confirm_publication(records, copy.deepcopy(records), publication)
    by_id = {row['id']: row for row in confirmed}
    assert by_id['soon']['issued_at'] is None
    assert by_id['soon']['excluded_reason'] == 'not_confirmed_before_start'
    assert by_id['later']['issued_at'] == publication.isoformat()
    again = confirm_publication(confirmed, [copy.deepcopy(next(row for row in records if row['id'] == 'later'))], publication + timedelta(seconds=5))
    assert next(row for row in again if row['id'] == 'later')['issued_at'] == publication.isoformat()


def test_refresh_checkpoints_before_next_day_failure(match_factory, tmp_path):
    calls, published = [], []
    def fetch(tour, day, historical):
        calls.append((tour, day))
        if day.day == 2:
            raise RuntimeError('later day failed')
        return [match_factory(tour, 'A', 'B', 'A', tour=tour)]
    def upload(paths):
        published.append({p.name: p.read_bytes() for p in paths})
    with pytest.raises(RuntimeError, match='later day failed'):
        pipeline._refresh_history(SimpleNamespace(matches_for_day=fetch), [], tmp_path,
                                  SimpleNamespace(upload_bundle=upload),
                                  datetime(2025, 1, 1).date(), datetime(2025, 1, 2).date())
    # Already-validated rows are still checkpointed before the failure escapes,
    # but the same year is serialized/uploaded only once for the batch.
    assert len(published) == 1
    assert len(load_partitions(tmp_path)) == 2
    assert 'history_manifest.json' in published[-1]


@pytest.mark.parametrize(
    "old_time,new_time",
    [
        (
            datetime(2024, 12, 31, 23, tzinfo=timezone.utc),
            datetime(2025, 1, 1, 1, tzinfo=timezone.utc),
        ),
        (
            datetime(2025, 1, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 12, 31, 23, tzinfo=timezone.utc),
        ),
    ],
)
def test_refresh_quarantines_cross_year_provider_correction_without_cdb_mutation(
    match_factory, tmp_path, old_time, new_time
):
    old = replace(
        match_factory("old-id", "A", "B", "A"),
        scheduled_at=old_time,
        provider_payload={"_tbt_provider_event_id": "event-123"},
    )
    incoming = replace(
        old,
        match_id="new-id",
        scheduled_at=new_time,
        provider_payload={"_tbt_provider_event_id": "event-123"},
    )

    # Seed the exact old on-disk state.
    from tbt.data.history_snapshot import write_year_partition
    write_year_partition([old], tmp_path, old_time.year)

    class Provider:
        def matches_for_day(self, tour, day, historical):
            return [incoming] if tour == "atp" else []

    uploads = []

    class Store:
        def upload_bundle(self, paths, **kwargs):
            uploads.append(
                (
                    [Path(path).name for path in paths],
                    tuple(kwargs.get("remove_names", ())),
                )
            )

    merged = pipeline._refresh_history(
        Provider(),
        [old],
        tmp_path,
        Store(),
        new_time.date(),
        new_time.date(),
    )

    # Normal refresh must never shift a frozen match into another year, even
    # when the provider supplies a matching event ID. No asset is republished.
    assert len(merged) == 1
    assert merged[0].match_id == old.match_id
    assert merged[0].scheduled_at == old_time
    assert merged[0].player1_id == old.player1_id
    assert merged[0].player2_id == old.player2_id
    assert uploads == []
    assert (tmp_path / f"history-{old_time.year}.parquet").is_file()
    assert not (tmp_path / f"history-{new_time.year}.parquet").exists()
    reloaded = load_partitions(tmp_path)
    assert len(reloaded) == 1
    assert reloaded[0].match_id == old.match_id
    assert reloaded[0].scheduled_at == old_time
    manifest = load_manifest(tmp_path)
    assert str(old_time.year) in manifest["years"]
    assert str(new_time.year) not in manifest["years"]


def fake_release(monkeypatch, tmp_path):
    assets = {}
    def gh(*args):
        if args[:2] == ('release', 'view'):
            return json.dumps({'assets': [{'name': name} for name in assets]})
        if args[:2] == ('release', 'download'):
            name = args[args.index('--pattern') + 1]
            destination = Path(args[args.index('--dir') + 1])
            destination.mkdir(parents=True, exist_ok=True)
            (destination / name).write_bytes(assets[name])
        elif args[:2] == ('release', 'upload'):
            for path in args[3:args.index('--repo')]:
                path = Path(path)
                assets[path.name] = path.read_bytes()
        elif args[:2] == ('release', 'delete-asset'):
            assets.pop(str(args[3]), None)
        else:
            raise AssertionError(args)
        return ''
    monkeypatch.setattr(release_store, 'gh', gh)
    store = object.__new__(release_store.ReleaseStore)
    store.directory, store.repository, store.tag = tmp_path, 'test/private', 'test-v1'
    return store, assets


def test_partial_bundle_preserves_remote_checksums_and_required_download(monkeypatch, tmp_path):
    store, assets = fake_release(monkeypatch, tmp_path)
    model, ledger = tmp_path / 'model.joblib', tmp_path / 'ledger.json'
    model.write_bytes(b'model')
    ledger.write_bytes(b'ledger')
    store.upload_bundle([model])
    # A stale local manifest must never overwrite another release's entries.
    (tmp_path / store.BUNDLE_MANIFEST).write_text('{"files": {"alien": {}}}')
    store.upload_bundle([ledger])
    manifest = json.loads(assets[store.BUNDLE_MANIFEST])
    assert set(manifest['files']) == {'model.joblib', 'ledger.json'}
    model.unlink()
    store.download(required_names=('model.joblib',))
    assert model.read_bytes() == b'model'
    assets['model.joblib'] = b'corrupt'
    with pytest.raises(RuntimeError, match='checksum mismatch'):
        store.download(required_names=('model.joblib',))


def test_bundle_removal_deletes_remote_asset_and_checksum_entry(monkeypatch, tmp_path):
    store, assets = fake_release(monkeypatch, tmp_path)
    old_partition = tmp_path / "history-2024.parquet"
    manifest_file = tmp_path / "history_manifest.json"
    old_partition.write_bytes(b"old")
    manifest_file.write_text('{"years":{"2024":{"asset":"history-2024.parquet"}}}')
    store.upload_bundle([old_partition, manifest_file])

    old_partition.unlink()
    manifest_file.write_text('{"years":{"2025":{"asset":"history-2025.parquet"}}}')
    new_partition = tmp_path / "history-2025.parquet"
    new_partition.write_bytes(b"new")
    store.upload_bundle(
        [new_partition, manifest_file],
        remove_names=("history-2024.parquet",),
    )

    assert "history-2024.parquet" not in assets
    bundle = json.loads(assets[store.BUNDLE_MANIFEST])
    assert "history-2024.parquet" not in bundle["files"]
    assert "history-2025.parquet" in bundle["files"]


@pytest.mark.parametrize('manifest', [None, {'files': {}}, {'files': {'model.joblib': {'sha256': ''}}}])
def test_required_assets_require_checksum_coverage(monkeypatch, tmp_path, manifest):
    store, assets = fake_release(monkeypatch, tmp_path)
    assets['model.joblib'] = b'model'
    if manifest is not None:
        assets[store.BUNDLE_MANIFEST] = json.dumps(manifest).encode()
    with pytest.raises((RuntimeError, FileNotFoundError), match='manifest|checksum coverage'):
        store.download(required_names=('model.joblib',))


@pytest.mark.parametrize('delay', ['120', '75.5'])
def test_retry_after_full_delay_precedes_retry(monkeypatch, delay):
    elapsed, requests = [], []
    def transport(request):
        requests.append(sum(elapsed))
        if len(requests) == 1:
            return httpx.Response(429, headers={'Retry-After': delay})
        assert sum(elapsed) >= float(delay)
        return httpx.Response(200, json={'ok': True})
    provider = RapidTennisClient(replace(pipeline.settings, rapidapi_key='test'))
    provider.client.close()
    provider.client = httpx.Client(transport=httpx.MockTransport(transport))
    monkeypatch.setattr(provider, '_throttle', lambda: None)
    monkeypatch.setattr('tbt.providers.rapidapi.time.sleep', elapsed.append)
    try:
        assert provider._get('/test') == {'ok': True}
        assert requests == [0, float(delay)]
    finally:
        provider.client.close()


def gate_report():
    candidate_tours = {
        'atp': {'n': 125, 'accuracy': .70, 'log_loss': .55, 'brier_score': .19, 'ece_10': .04},
        'wta': {'n': 125, 'accuracy': .69, 'log_loss': .56, 'brier_score': .20, 'ece_10': .05},
    }
    production_tours = {
        'atp': {'n': 125, 'accuracy': .70, 'log_loss': .56, 'brier_score': .19, 'ece_10': .04},
        'wta': {'n': 125, 'accuracy': .69, 'log_loss': .57, 'brier_score': .20, 'ece_10': .05},
    }
    return {'holdout': {'n': 250},
            'delta_vs_elo': {'accuracy': .01, 'log_loss': -.02, 'brier_score': -.01, 'ece_10': -.01},
            'production_holdout': {'n': 250},
            'delta_vs_production': {'accuracy': 0, 'log_loss': -.01, 'brier_score': 0, 'ece_10': 0},
            'subgroups': {'tour': candidate_tours},
            'production_subgroups': {'tour': production_tours},
            'evaluation_governance': {'production_present': True}}


def test_gate_blocks_worse_than_champion_even_when_better_than_elo():
    report = gate_report()
    assert pipeline._promotion_metric_gate(report)[0]
    report['delta_vs_production']['log_loss'] = .01
    ok, reasons = pipeline._promotion_metric_gate(report)
    assert not ok and 'log_loss_gain_vs_production_below_minimum' in reasons
    report['production_holdout']['n'] = 249
    assert 'production_evaluation_set_mismatch' in pipeline._promotion_metric_gate(report)[1]


def test_evaluation_excludes_champion_seen_days_and_overlapping_decisions():
    frame = pd.DataFrame({'match_id': ['a', 'b', 'c'], 'scheduled_at': pd.to_datetime(
        ['2025-01-01T20:00Z', '2025-01-02T20:00Z', '2025-01-03T20:00Z'])})
    champion = SimpleNamespace(metadata={'history_end': '2025-01-01T12:00Z'})
    previous = [{'holdout_fingerprint': 'different', 'holdout_period': {'end': '2025-01-02T12:00Z'}}]
    eligible, reason = training._eligible_evaluation(frame, champion, previous)
    # One eligible UTC date cannot be promoted; the 3-day window is mandatory.
    assert eligible.empty and reason == 'no_eligible_unseen_evaluation_rows'
    assert training._eligible_evaluation(frame, SimpleNamespace(metadata={}))[0].empty
    assert training._eligible_evaluation(frame, champion, [{}])[0].empty


@pytest.mark.parametrize('promote,passing', [(False, False), (False, True)])
def test_only_requested_holdout_decisions_persist_before_promotion(monkeypatch, tmp_path, promote, passing):
    published, sealed = [], []
    class Store:
        BUNDLE_MANIFEST = '_tbt_bundle_manifest.json'
        def __init__(self, repository, tag, directory, *, draft=False):
            assert draft is tag.startswith('blinq-candidate-frozen-')
            self.tag, self.directory = tag, directory
            directory.mkdir(parents=True, exist_ok=True)
        def _asset_names(self):
            return set()
        def download(self, *args, **kwargs):
            pass
        def upload_bundle(self, paths):
            history = json.loads(next(p for p in paths if p.name == 'promotion_history.json').read_text())
            published.append((self.tag, history))
            (self.directory / self.BUNDLE_MANIFEST).write_text('{}')
    def seal(tag, expected):
        assert published, 'the locked release must be sealed only after upload'
        sealed.append((tag, set(expected)))
    monkeypatch.setattr('guarded_candidate_backup.publish_verified_draft', seal)
    report = gate_report()
    report['evaluation_governance'].update(holdout_fingerprint='fingerprint', production_present=False)
    report['periods'] = {'holdout': {'start': '2025-01-01T00:00Z', 'end': '2025-02-01T00:00Z'}}
    if not passing:
        report['delta_vs_elo']['log_loss'] = .1
    monkeypatch.setattr(pipeline, 'ROOT', tmp_path)
    # Unit-test only: all release/model operations are mocked. The real
    # candidate-training backup gate remains fail-closed in production.
    monkeypatch.setattr(
        pipeline, '_require_training_backup_gate', lambda: {
            'backup_tag': 'blinq-full-training-backup-unit-test',
            'champion_sha256': 'a' * 64,
            'application_sha': 'b' * 40,
            'all_assets_remotely_verified': 100,
            'candidate_tag': 'blinq-candidate-frozen-unit-test',
        },
    )
    monkeypatch.setattr(pipeline, 'ReleaseStore', Store)
    monkeypatch.setattr(pipeline, 'load_partitions', lambda path: [])
    monkeypatch.setattr(
        pipeline,
        'load_rank_feature_inputs',
        lambda *args, **kwargs: SimpleNamespace(atp=None, wta=None, report={}),
    )
    candidate_model = SimpleNamespace(
        version='candidate',
        metadata={'evaluation_end': '2025-02-01T00:00Z'},
        blend_weight=.5,
        elo_weight=0.,
        calibrator=SimpleNamespace(kind='identity'),
    )
    serving_model = SimpleNamespace(
        version='serving',
        metadata={
            'history_end': '2025-02-01T00:00Z',
            'production_train_matches': 1000,
            'production_calibration_matches': 200,
        },
        blend_weight=.5,
        elo_weight=0.,
        calibrator=SimpleNamespace(kind='identity'),
    )
    monkeypatch.setattr(
        pipeline, 'train_from_matches',
        lambda *args, **kwargs: SimpleNamespace(model=candidate_model, report=report),
    )
    monkeypatch.setattr(pipeline, 'refit_serving_model', lambda result: serving_model)
    monkeypatch.setattr(pipeline, 'save_model', lambda model, path: Path(path).write_bytes(b'model'))
    monkeypatch.setattr('sys.argv', ['pipeline', 'train'] + (['--promote'] if promote else []))
    if promote and not passing:
        with pytest.raises(SystemExit, match='refused'):
            pipeline.main()
    else:
        pipeline.main()
    assert published[0][0] == 'blinq-candidate-frozen-unit-test'
    assert sealed == [('blinq-candidate-frozen-unit-test', {
        'model.joblib', 'training_report.json', 'promotion_history.json', Store.BUNDLE_MANIFEST})]
    if promote:
        decision = published[0][1][0]
        assert decision['eligible'] is passing
        assert pipeline._holdout_already_used(published[0][1], 'fingerprint')
    else:
        # Preview report is still saved, but no promotion decision is consumed.
        assert published[0][1] == []
        assert not pipeline._holdout_already_used(published[0][1], 'fingerprint')
    assert len(published) == (2 if promote and passing else 1)



@pytest.mark.parametrize("passing", [False, True])
def test_legacy_promotion_flag_fails_before_any_release_access(monkeypatch, capsys, passing):
    def no_release_access(*args, **kwargs):
        raise AssertionError("Promotion flag must fail before any release access")
    monkeypatch.setattr(pipeline, "ReleaseStore", no_release_access)
    monkeypatch.setattr('sys.argv', ['pipeline', 'train', '--promote'])
    with pytest.raises(SystemExit) as exc:
        pipeline.main()
    assert exc.value.code == 2
    assert "verified isolated champion rollback evidence" in capsys.readouterr().err

def test_release_upload_does_not_backdate_issuance(monkeypatch, tmp_path, match_factory):
    import prepare_feed
    monkeypatch.setattr(prepare_feed, "_read_confirmed_telegram_state",
                        lambda _repository: {"schema": 1, "attempts": {}})
    start = datetime.now(timezone.utc)
    later = replace(match_factory('later', 'A', 'B', None), scheduled_at=start + timedelta(hours=1))
    model = SimpleNamespace(version='test', predict_proba=lambda frame: np.full(len(frame), .7))
    drafts = predict(model, [], [later], start)
    store, assets = fake_release(monkeypatch, tmp_path)
    feed = pipeline._publish_predictions(store, [], drafts, [], model, {}, [later])
    records = json.loads(assets['ledger.json'])
    assert records[0]['issued_at'] is None
    assert records[0]['publication_status'] == 'pending'
    assert feed['upcoming'][0]['issued_at'] is None


def test_candidate_and_production_score_identical_unseen_rows_without_refit(monkeypatch, match_factory):
    fits, scored, candidates = [], {}, []
    class Candidate:
        version = 'candidate'
        blend_weight = .5
        calibrator = SimpleNamespace(kind='identity')
        def __init__(self):
            self.metadata = {}
            candidates.append(self)
        def fit(self, train, calibration):
            fits.append((train.copy(), calibration.copy()))
            return self
        def predict_proba(self, frame):
            scored['candidate'] = frame.copy()
            return np.full(len(frame), .6)
    class Champion:
        version = 'production'
        metadata = {'history_end': '2024-09-20T00:00:00Z'}
        def predict_proba(self, frame):
            scored['production'] = frame.copy()
            return np.full(len(frame), .55)
    monkeypatch.setattr(training, 'TennisEnsemble', Candidate)
    matches = [replace(match_factory(str(i), 'A', 'B', 'A' if i % 2 else 'B'),
                       scheduled_at=datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(days=i // 4))
               for i in range(1200)]
    result = training.train_from_matches(matches, min_matches=1000, production_model=Champion())
    assert len(candidates) == len(fits) == 1
    assert result.model is candidates[0]
    pd.testing.assert_frame_equal(scored['candidate'], scored['production'])
    evaluated = scored['candidate']
    assert len(evaluated) > 0
    assert evaluated.scheduled_at.min() > pd.Timestamp(Champion.metadata['history_end'])
    assert fits[0][1].scheduled_at.max() < evaluated.scheduled_at.min()
    assert not set(evaluated.match_id) & (set(fits[0][0].match_id) | set(fits[0][1].match_id))
    assert pd.Timestamp(result.model.metadata['history_end']) == fits[0][1].scheduled_at.max()


def test_no_unseen_rows_refuses_promotion_without_scoring_champion(monkeypatch, match_factory):
    class Candidate:
        version = 'candidate'
        blend_weight = .5
        calibrator = SimpleNamespace(kind='identity')
        metadata = {}
        def fit(self, train, calibration):
            return self
        def predict_proba(self, frame):
            assert frame.empty
            return np.array([])
    class Champion:
        version = 'production'
        metadata = {'history_end': '2025-01-01T00:00:00Z'}
        def predict_proba(self, frame):
            raise AssertionError('Seen data must not be scored')
    monkeypatch.setattr(training, 'TennisEnsemble', Candidate)
    matches = [replace(match_factory(str(i), 'A', 'B', 'A' if i % 2 else 'B'),
                       scheduled_at=datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(days=i // 4))
               for i in range(1200)]
    result = training.train_from_matches(matches, min_matches=1000, production_model=Champion())
    assert result.report['holdout'] == {}
    assert not pipeline._promotion_metric_gate(result.report)[0]


def test_history_rejects_missing_match_identity(match_factory):
    broken = replace(match_factory('x', 'A', 'B', 'A'), match_id='')
    with pytest.raises(ValueError, match='match identity'):
        training.audit_history([broken])



def test_historical_day_with_invalid_required_event_fails_instead_of_completing(
    match_factory,
):
    client = RapidTennisClient.__new__(RapidTennisClient)
    client.calendar_categories = lambda day: [{"id": 3, "name": "ATP"}]
    client._category_id = lambda category: 3
    client._category_tour = lambda category: "atp"
    client.category_events = lambda category_id, day: [
        {"id": 101},
        {"id": 202},
    ]
    client._is_singles_event = lambda raw: True
    client._event_tour = lambda raw, category_id, category_name: "atp"
    valid = match_factory("valid", "A", "B", "A")

    def normalize(raw, tour, historical):
        if str(raw["_tbt_provider_event_id"]) == "202":
            raise ValueError("TennisApi event has no startTimestamp")
        return replace(
            valid,
            provider_payload={
                "_tbt_provider_event_id": str(raw["_tbt_provider_event_id"])
            },
        )

    client.normalize_match = normalize
    with pytest.raises(ProviderError, match="Incomplete historical day"):
        client.matches_for_day("atp", valid.scheduled_at.date(), historical=True)

    # Live discovery stays tolerant: malformed upcoming events are skipped.
    live = client.matches_for_day("atp", valid.scheduled_at.date(), historical=False)
    assert len(live) == 1


def test_provider_daily_dedupe_preserves_conflicting_provider_events(monkeypatch, match_factory):
    client = RapidTennisClient.__new__(RapidTennisClient)
    client.calendar_categories = lambda day: [{"id": 3, "name": "ATP"}]
    client._category_id = lambda category: 3
    client._category_tour = lambda category: "atp"
    client.category_events = lambda category_id, day: [
        {"id": 101, "homeTeam": {"id": "A", "name": "A"}, "awayTeam": {"id": "B", "name": "B"}},
        {"id": 202, "homeTeam": {"id": "A", "name": "A"}, "awayTeam": {"id": "B", "name": "B"}},
    ]
    client._is_singles_event = lambda raw: True
    client._event_tour = lambda raw, category_id, category_name: "atp"
    base = match_factory("collision", "A", "B", "A")

    def normalize(raw, tour, historical):
        provider_id = str(raw["_tbt_provider_event_id"])
        return replace(
            base,
            tournament="One" if provider_id == "101" else "Two",
            scheduled_at=base.scheduled_at + (timedelta(hours=0) if provider_id == "101" else timedelta(hours=3)),
            provider_payload={"_tbt_provider_event_id": provider_id},
        )

    client.normalize_match = normalize
    rows = client.matches_for_day("atp", base.scheduled_at.date(), historical=True)
    assert len(rows) == 2
    assert len({row.match_id for row in rows}) == 2
    assert all(row.provider_payload["_tbt_canonical_match_id"] == "collision" for row in rows)
    assert {row.provider_payload["_tbt_provider_event_id"] for row in rows} == {"101", "202"}
    accepted, _ = training.audit_history(rows, now=base.scheduled_at + timedelta(days=1))
    assert len(accepted) == 2



def test_proven_distinct_collision_ids_are_stable_across_incremental_merge(match_factory):
    base = match_factory("collision", "A", "B", "A")
    one = replace(
        base,
        tournament="One Open",
        provider_payload={"_tbt_provider_event_id": "101"},
    )
    two = replace(
        base,
        tournament="Two Open",
        scheduled_at=base.scheduled_at + timedelta(hours=3),
        provider_payload={"_tbt_provider_event_id": "202"},
    )
    first = merge_matches([one, two])
    first_ids = {row.provider_payload["_tbt_provider_event_id"]: row.match_id for row in first}
    assert len(set(first_ids.values())) == 2
    assert all(row.provider_payload["_tbt_canonical_match_id"] == "collision" for row in first)

    # A later incremental fetch may contain only one side of the original
    # collision. Provider identity + persisted canonical marker must merge it
    # back into the same stored record instead of creating a third match.
    again = merge_matches(first, [one])
    again_ids = {row.provider_payload["_tbt_provider_event_id"]: row.match_id for row in again}
    assert again_ids == first_ids
    assert len(again) == 2


def test_history_downloader_quarantines_ambiguous_synthetic_id_collision(match_factory):
    import download_tennis_history as downloader

    base = match_factory("collision", "A", "B", "A")
    a = replace(base, provider_payload={"_tbt_provider_event_id": "101"})
    b = replace(base, provider_payload={"_tbt_provider_event_id": "202"})

    class Provider:
        request_count = 0
        def matches_for_day(self, tour, day, historical):
            return [a, b] if tour == "atp" else []

    matches = []
    progress = {"completed_days": []}
    quarantine = []
    checkpoints = []

    downloader.download_days(
        Provider(), matches, progress,
        base.scheduled_at.date(), base.scheduled_at.date(),
        lambda years, publish=False: checkpoints.append((set(years), publish)),
        quarantine,
    )

    # Ambiguous provider identities must not poison canonical history or block
    # the whole history run. They are quarantined for later diagnostics.
    assert matches == []
    assert progress["completed_days"] == [base.scheduled_at.date().isoformat()]
    assert len(quarantine) == 2
    assert {row["provider_event_id"] for row in quarantine} == {"101", "202"}
    assert {row["reason"] for row in quarantine} == {"incoming_ambiguous_identity_collision"}
    assert checkpoints == [(set(), False)]


def test_history_downloader_persists_proven_distinct_synthetic_id_collisions(
    monkeypatch, match_factory, tmp_path
):
    import download_tennis_history as downloader

    base = match_factory("collision", "A", "B", "A")

    class Provider:
        def __init__(self, request_budget):
            assert request_budget is None
            self.request_count = 0
            self.request_limit = None
            self.client = SimpleNamespace(close=lambda: None)

        def matches_for_day(self, tour, day, historical):
            self.request_count += 1
            if tour == "wta":
                return []
            one = replace(
                base,
                tournament="One Open",
                provider_payload={"_tbt_provider_event_id": "101"},
            )
            two = replace(
                base,
                tournament="Two Open",
                scheduled_at=base.scheduled_at + timedelta(hours=3),
                provider_payload={"_tbt_provider_event_id": "202"},
            )
            return merge_matches([one, two])

    monkeypatch.setattr(downloader, "RapidTennisClient", Provider)
    monkeypatch.setattr(
        downloader,
        "settings",
        replace(downloader.settings, rapidapi_key="test"),
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "download",
            "--start", "2025-01-01",
            "--end", "2025-01-01",
            "--history-dir", str(tmp_path),
            "--max-requests", "10",
        ],
    )
    downloader.main()
    restored = load_partitions(tmp_path)
    assert len(restored) == 2
    assert len({row.match_id for row in restored}) == 2
    assert {row.tournament for row in restored} == {"One Open", "Two Open"}


def test_settlement_rechecks_corrected_actual_start_after_result_exists(match_factory):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    fixture = replace(
        match_factory("event", "A", "B", None),
        scheduled_at=start + timedelta(hours=2),
        provider_payload={"id": "event"},
    )
    model = SimpleNamespace(
        version="test",
        predict_proba=lambda frame: np.full(len(frame), .7),
    )
    ledger = reconcile_ledger([], predict(model, [], [fixture], start), [], start)
    issued = start + timedelta(minutes=30)
    ledger = confirm_publication(ledger, copy.deepcopy(ledger), issued)

    completed = replace(fixture, winner_id="A", status="finished")
    settled = reconcile_ledger(ledger, [], [completed], start + timedelta(hours=3))
    assert settled[0]["result"] is not None

    corrected = replace(completed, scheduled_at=start + timedelta(minutes=15))
    corrected_ledger = reconcile_ledger(
        settled, [], [corrected], start + timedelta(hours=4)
    )
    row = corrected_ledger[0]
    assert row["scheduled_at"] == corrected.scheduled_at.isoformat()
    assert row["result"]["scheduled_at"] == corrected.scheduled_at.isoformat()
    assert row["excluded_reason"] == "issued_after_actual_start"


def test_release_download_fails_when_history_manifest_partition_is_missing(monkeypatch, tmp_path):
    store, assets = fake_release(monkeypatch, tmp_path)
    history_manifest = {
        "years": {
            "2024": {"asset": "history-2024.parquet"},
            "2025": {"asset": "history-2025.parquet"},
        }
    }
    assets["history_manifest.json"] = json.dumps(history_manifest).encode()
    assets["history-2024.parquet"] = b"present"
    bundle_manifest = {
        "files": {
            "history_manifest.json": {"sha256": hashlib.sha256(assets["history_manifest.json"]).hexdigest()},
            "history-2024.parquet": {"sha256": hashlib.sha256(assets["history-2024.parquet"]).hexdigest()},
        }
    }
    assets[store.BUNDLE_MANIFEST] = json.dumps(bundle_manifest).encode()
    with pytest.raises(FileNotFoundError, match="history-2025.parquet"):
        store.download()


def test_load_partitions_fails_closed_when_manifest_requires_missing_year(tmp_path):
    (tmp_path / "history_manifest.json").write_text(json.dumps({
        "years": {"2024": {"asset": "history-2024.parquet"}, "2025": {"asset": "history-2025.parquet"}}
    }))
    with pytest.raises(FileNotFoundError, match="history-2024.parquet"):
        load_partitions(tmp_path)


def test_live_prediction_rejects_duplicate_provider_event_history(match_factory):
    start = datetime(2025, 1, 3, 12, tzinfo=timezone.utc)
    historical = replace(
        match_factory("a", "A", "B", "A", day=1),
        provider_payload={"id": 77},
    )
    duplicate = replace(historical, match_id="b")
    future = replace(match_factory("future", "A", "B", None, day=4), scheduled_at=start + timedelta(hours=1))
    model = SimpleNamespace(version="test", predict_proba=lambda frame: np.full(len(frame), .7))
    with pytest.raises(ValueError, match="Duplicate"):
        predict(model, [historical, duplicate], [future], start)


def test_empty_first_history_download_publishes_progress_without_missing_bundle(monkeypatch, tmp_path):
    uploaded = []

    class Store:
        def __init__(self, *args):
            pass
        def download(self):
            pass
        def upload_bundle(self, paths):
            paths = list(paths)
            assert all(path.is_file() for path in paths)
            uploaded.append([path.name for path in paths])

    class Provider:
        def __init__(self, request_budget):
            assert request_budget is None
            self.request_count = 0
            self.request_limit = None
            self.client = SimpleNamespace(close=lambda: None)
        def matches_for_day(self, tour, day, historical):
            self.request_count += 1
            return []

    import download_tennis_history as downloader
    monkeypatch.setattr(downloader, "ReleaseStore", Store)
    monkeypatch.setattr(downloader, "RapidTennisClient", Provider)
    monkeypatch.setattr(downloader, "settings", replace(downloader.settings, rapidapi_key="test"))
    monkeypatch.setattr("sys.argv", ["download", "--start", "2025-01-01", "--end", "2025-01-01",
        "--history-dir", str(tmp_path), "--max-requests", "10", "--publish", "--data-repository", "test/private"])
    downloader.main()
    assert uploaded
    assert all("history-2025.parquet" not in batch for batch in uploaded)
    assert all("history_manifest.json" not in batch for batch in uploaded)
    assert "download_progress.json" in uploaded[-1]


def test_workflows_confirm_publication_and_keep_deploy_lock_separate():
    root = Path(__file__).resolve().parents[1]
    data = (root / ".github/workflows/data.yml").read_text()
    ci = (root / ".github/workflows/ci.yml").read_text()
    assert "download_environment.py" not in data
    assert "backfill_venue_context.py" not in data
    assert data.count("group: tbt-crossrepo-writer-${{ github.run_id }}") >= 1
    assert "group: tbt-production-deploy" in ci
    assert "group: tbt-history-data-writer" not in ci.split("  deploy:", 1)[1]
    assert "confirm_prediction_publication.py" in data
    assert "confirm_prediction_publication.py" in ci
    assert "--deployed-feed api/data/feed.json" in data
    assert "--deployed-feed api/data/feed.json" in ci
    assert "python -m compileall -q api scripts" in ci
    setup_block = ci.split("- name: Set up Python", 1)[1].split("- name: Compile API and scripts", 1)[0]
    assert "github.event_name != 'workflow_dispatch'" not in setup_block



def test_refresh_prediction_release_bootstraps_only_when_truly_empty(tmp_path):
    class Store:
        def __init__(self, assets):
            self.assets = set(assets)
            self.directory = tmp_path
            self.download_calls = []
        def _asset_names(self):
            return set(self.assets)
        def download(self, extra_names=(), required_names=()):
            self.download_calls.append((set(extra_names), set(required_names)))
            (self.directory / "feed.json").write_text('{"upcoming": []}')
            (self.directory / "ledger.json").write_text('[{"event_id":"old"}]')

    empty = Store(set())
    assert pipeline._load_prediction_ledger(empty) == []
    assert empty.download_calls == []

    half = Store({"feed.json"})
    with pytest.raises(FileNotFoundError, match="ledger.json"):
        pipeline._load_prediction_ledger(half)
    assert half.download_calls == []

    complete = Store({"feed.json", "ledger.json", "_tbt_bundle_manifest.json"})
    assert pipeline._load_prediction_ledger(complete) == [{"event_id": "old"}]
    assert complete.download_calls == [
        ({"feed.json", "ledger.json"}, {"feed.json", "ledger.json"})
    ]


def test_refresh_prediction_release_rejects_invalid_downloaded_ledger(tmp_path):
    class Store:
        directory = tmp_path
        def _asset_names(self):
            return {"feed.json", "ledger.json", "_tbt_bundle_manifest.json"}
        def download(self, **kwargs):
            (tmp_path / "feed.json").write_text("{}")
            (tmp_path / "ledger.json").write_text("{}")

    with pytest.raises(ValueError, match="Invalid prediction ledger"):
        pipeline._load_prediction_ledger(Store())


def test_release_download_requires_history_manifest_when_bundle_proves_history(monkeypatch, tmp_path):
    store, assets = fake_release(monkeypatch, tmp_path)
    assets["history-2024.parquet"] = b"2024"
    bundle_manifest = {
        "files": {
            "history_manifest.json": {"sha256": "0" * 64},
            "history-2024.parquet": {"sha256": hashlib.sha256(b"2024").hexdigest()},
            "history-2025.parquet": {"sha256": hashlib.sha256(b"2025").hexdigest()},
        }
    }
    assets[store.BUNDLE_MANIFEST] = json.dumps(bundle_manifest).encode()
    with pytest.raises(FileNotFoundError, match="history manifest"):
        store.download()


def test_load_partitions_requires_manifest_even_when_partition_file_exists(tmp_path):
    (tmp_path / "history-2024.parquet").write_bytes(b"not-read-because-manifest-is-required")
    with pytest.raises(FileNotFoundError, match="history manifest"):
        load_partitions(tmp_path)


def test_richer_old_history_cannot_hide_corrected_start_from_performance(match_factory):
    start = datetime(2025, 1, 1, 9, tzinfo=timezone.utc)
    fixture = replace(
        match_factory("event", "A", "B", None),
        scheduled_at=start + timedelta(hours=3),
        provider_payload={"_tbt_provider_event_id": "event"},
    )
    model = SimpleNamespace(
        version="test",
        predict_proba=lambda frame: np.full(len(frame), .7),
    )
    ledger = reconcile_ledger([], predict(model, [], [fixture], start), [], start)
    issued = start + timedelta(hours=2)
    ledger = confirm_publication(ledger, copy.deepcopy(ledger), issued)

    old_completed = replace(
        fixture,
        winner_id="A",
        status="finished",
        stats={"p1_aces": 12},
        provider_payload={
            "_tbt_provider_event_id": "event",
            "_tbt_environment": {"venue_resolved": True},
        },
    )
    settled = reconcile_ledger(ledger, [], [old_completed], start + timedelta(hours=4))
    assert settled[0]["result"] is not None

    corrected = replace(
        old_completed,
        scheduled_at=start + timedelta(hours=1),
        stats={},
        provider_payload={"_tbt_provider_event_id": "event"},
    )
    merged = merge_matches([old_completed], [corrected])
    assert len(merged) == 1
    assert merged[0].scheduled_at == corrected.scheduled_at
    assert merged[0].stats["p1_aces"] == 12

    reconciled = reconcile_ledger(settled, [], merged, start + timedelta(hours=5))
    assert reconciled[0]["excluded_reason"] == "issued_after_actual_start"
    feed = __import__("tbt.services.engine", fromlist=["serving_feed"]).serving_feed(
        reconciled, model, merged, {}, [], start + timedelta(hours=5)
    )
    assert feed["performance"] == {}


def test_settlement_reconciles_corrected_winner_without_rewriting_prediction(
    match_factory,
):
    start = datetime(2025, 1, 1, 9, tzinfo=timezone.utc)
    fixture = replace(
        match_factory("winner-fix", "A", "B", None),
        scheduled_at=start + timedelta(hours=3),
        provider_payload={"_tbt_provider_event_id": "winner-fix"},
    )
    model = SimpleNamespace(
        version="test",
        predict_proba=lambda frame: np.full(len(frame), .7),
    )
    ledger = reconcile_ledger([], predict(model, [], [fixture], start), [], start)
    ledger = confirm_publication(
        ledger, copy.deepcopy(ledger), start + timedelta(minutes=5)
    )
    issued_at = ledger[0]["issued_at"]
    probability = ledger[0]["player1"]["probability"]

    first_result = replace(fixture, winner_id="A", status="finished")
    settled = reconcile_ledger(
        ledger, [], [first_result], start + timedelta(hours=4)
    )
    original_settled_at = settled[0]["result"]["settled_at"]
    assert settled[0]["result"]["correct"] is True

    corrected = replace(first_result, winner_id="B")
    reconciled = reconcile_ledger(
        settled, [], [corrected], start + timedelta(hours=5)
    )
    assert reconciled[0]["issued_at"] == issued_at
    assert reconciled[0]["player1"]["probability"] == probability
    assert reconciled[0]["result"]["winner_id"] == "B"
    assert reconciled[0]["result"]["correct"] is False
    assert reconciled[0]["result"]["settled_at"] == original_settled_at
    assert reconciled[0]["result"]["corrected_at"] == (
        start + timedelta(hours=5)
    ).isoformat()


def test_primary_provider_error_survives_report_and_cleanup_failures(monkeypatch, tmp_path):
    import download_tennis_history as downloader

    original_write_json = downloader.write_json

    class Provider:
        def __init__(self, request_budget):
            self.request_count = 1
            self.request_limit = None
            self.client = SimpleNamespace(close=lambda: (_ for _ in ()).throw(RuntimeError("close-failed")))

    def fail_download(*args, **kwargs):
        raise RuntimeError("provider-primary-error")

    def write_json(path, value):
        if Path(path).name == "download_report.json":
            raise OSError("disk-full-report")
        return original_write_json(path, value)

    monkeypatch.setattr(downloader, "RapidTennisClient", Provider)
    monkeypatch.setattr(downloader, "download_days", fail_download)
    monkeypatch.setattr(downloader, "write_json", write_json)
    monkeypatch.setattr(downloader, "settings", replace(downloader.settings, rapidapi_key="test"))
    monkeypatch.setattr("sys.argv", [
        "download", "--start", "2025-01-01", "--end", "2025-01-01",
        "--history-dir", str(tmp_path), "--max-requests", "10",
    ])

    with pytest.raises(RuntimeError, match="provider-primary-error") as caught:
        downloader.main()
    assert isinstance(caught.value.__cause__, OSError)
    assert "disk-full-report" in str(caught.value.__cause__)
    assert any("close-failed" in note for note in getattr(caught.value, "__notes__", []))


def test_refresh_loader_rejects_feed_ledger_pick_mismatch(tmp_path):
    now = datetime.now(timezone.utc)
    row = {
        "id": "m", "event_id": "event", "scheduled_at": (now + timedelta(days=1)).isoformat(),
        "model_version": "test", "created_at": now.isoformat(),
        "player1": {"id": "A", "probability": .7},
        "player2": {"id": "B", "probability": .3},
        "winner_id": "A", "confidence": .7,
    }
    feed = {"upcoming": [row]}
    ledger = [copy.deepcopy(row)]
    ledger[0]["winner_id"] = "B"
    ledger[0]["player1"]["probability"] = .2
    ledger[0]["player2"]["probability"] = .8

    class Store:
        directory = tmp_path
        def _asset_names(self):
            return {"feed.json", "ledger.json", "_tbt_bundle_manifest.json"}
        def download(self, **kwargs):
            (tmp_path / "feed.json").write_text(json.dumps(feed))
            (tmp_path / "ledger.json").write_text(json.dumps(ledger))

    with pytest.raises(RuntimeError, match="feed/ledger mismatch"):
        pipeline._load_prediction_ledger(Store())


def test_history_integrity_repair_rebuilds_legacy_checksum_coverage(monkeypatch, tmp_path):
    import repair_history_bundle_integrity as integrity_repair

    store, assets = fake_release(monkeypatch, tmp_path)
    history_manifest = {
        "years": {
            "2024": {"asset": "history-2024.parquet"},
            "2025": {"asset": "history-2025.parquet"},
        }
    }
    assets["history_manifest.json"] = json.dumps(history_manifest).encode()
    assets["history-2024.parquet"] = b"2024-data"
    assets["history-2025.parquet"] = b"2025-data"
    assets["download_progress.json"] = b'{"schema":1}'
    # Legacy committed manifest intentionally lacks 2025 coverage.
    assets[store.BUNDLE_MANIFEST] = json.dumps({
        "schema": 1,
        "files": {
            "history_manifest.json": {
                "sha256": hashlib.sha256(assets["history_manifest.json"]).hexdigest()
            },
            "history-2024.parquet": {
                "sha256": hashlib.sha256(assets["history-2024.parquet"]).hexdigest()
            },
        },
    }).encode()

    before = {name: value for name, value in assets.items() if name != store.BUNDLE_MANIFEST}
    repaired = integrity_repair.repair_bundle_manifest(store)

    assert set(repaired["files"]) == set(before)
    assert {name: value for name, value in assets.items() if name != store.BUNDLE_MANIFEST} == before
    for name, payload in before.items():
        assert repaired["files"][name]["sha256"] == hashlib.sha256(payload).hexdigest()
    # A normal fail-closed reader now accepts the repaired release metadata.
    store.download()


def test_history_integrity_repair_refuses_manifest_remote_partition_mismatch(monkeypatch, tmp_path):
    import repair_history_bundle_integrity as integrity_repair

    store, assets = fake_release(monkeypatch, tmp_path)
    assets["history_manifest.json"] = json.dumps({
        "years": {"2024": {"asset": "history-2024.parquet"}}
    }).encode()
    assets["history-2024.parquet"] = b"2024-data"
    assets["history-2025.parquet"] = b"undeclared"

    with pytest.raises(RuntimeError, match="not declared"):
        integrity_repair.repair_bundle_manifest(store)


def test_data_workflow_exposes_explicit_history_integrity_repair_only():
    root = Path(__file__).resolve().parents[1]
    data = (root / ".github/workflows/data.yml").read_text()
    assert "history-integrity-repair" in data
    assert "repair_history_bundle_integrity.py" in data


def test_refresh_quarantines_new_ambiguous_identity_collision(match_factory, tmp_path, capsys):
    base = match_factory("collision", "A", "B", "A", tour="atp")
    one = replace(base, provider_payload={"_tbt_provider_event_id": "101"})
    two = replace(base, provider_payload={"_tbt_provider_event_id": "202"})

    class Provider:
        def matches_for_day(self, tour, day, historical):
            return [one, two] if tour == "atp" else []

    uploads = []
    class Store:
        def upload_bundle(self, paths, **kwargs):
            uploads.append([Path(path).name for path in paths])

    merged = pipeline._refresh_history(
        Provider(), [], tmp_path, Store(),
        base.scheduled_at.date(), base.scheduled_at.date(),
    )

    assert merged == []
    assert uploads == []
    out = capsys.readouterr().out
    assert "ambiguous_match_identity_quarantined" in out
    assert '"rows_skipped": 2' in out


def test_refresh_keeps_existing_row_when_ambiguous_new_collision_arrives(match_factory, tmp_path):
    base = replace(
        match_factory("collision", "A", "B", "A", tour="atp"),
        provider_payload={"_tbt_provider_event_id": "101"},
    )
    conflicting = replace(
        base,
        provider_payload={"_tbt_provider_event_id": "202"},
    )

    class Provider:
        def matches_for_day(self, tour, day, historical):
            return [base, conflicting] if tour == "atp" else []

    class Store:
        def upload_bundle(self, paths, **kwargs):
            pass

    merged = pipeline._refresh_history(
        Provider(), [base], tmp_path, Store(),
        base.scheduled_at.date(), base.scheduled_at.date(),
    )

    assert len(merged) == 1
    assert merged[0].provider_payload.get("_tbt_provider_event_id") == "101"


def test_missing_history_manifest_repair_reconstructs_valid_remote_inventory(monkeypatch, tmp_path, match_factory):
    pytest.importorskip("pyarrow")
    import repair_missing_history_manifest as manifest_repair

    store, assets = fake_release(monkeypatch, tmp_path)
    source = tmp_path / "source-history"
    source.mkdir()
    first = replace(
        match_factory("r2024", "A", "B", "A"),
        scheduled_at=datetime(2024, 6, 1, 12, tzinfo=timezone.utc),
        provider_payload={"_tbt_provider_event_id": "r2024"},
    )
    second = replace(
        match_factory("r2025", "C", "D", "C"),
        scheduled_at=datetime(2025, 6, 1, 12, tzinfo=timezone.utc),
        provider_payload={"_tbt_provider_event_id": "r2025"},
    )
    write_year_partition([first], source, 2024)
    write_year_partition([second], source, 2025)
    for year in (2024, 2025):
        path = source / f"history-{year}.parquet"
        assets[path.name] = path.read_bytes()
    assets[store.BUNDLE_MANIFEST] = json.dumps({
        "schema": 1,
        "files": {
            name: {"sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload)}
            for name, payload in assets.items()
            if name.startswith("history-")
        },
    }).encode()

    report = manifest_repair.repair_missing_manifest(store)

    assert report["status"] == "repaired"
    assert report["partition_count"] == 2
    assert report["verified_normal_download"] is True
    assert "history_manifest.json" in assets
    recovered = json.loads(assets["history_manifest.json"])
    assert set(recovered["years"]) == {"2024", "2025"}
    assert recovered["years"]["2024"]["rows"] == 1
    assert recovered["years"]["2025"]["rows"] == 1
    bundle = json.loads(assets[store.BUNDLE_MANIFEST])
    assert "history_manifest.json" in bundle["files"]


def test_data_workflow_exposes_missing_manifest_repair_mode():
    root = Path(__file__).resolve().parents[1]
    data = (root / ".github/workflows/data.yml").read_text()
    assert "history-manifest-repair" in data
    assert "repair_missing_history_manifest.py" in data

def test_balanced_gate_allows_small_tour_tradeoffs_but_requires_aggregate_proper_score_gain():
    report = gate_report()
    report['subgroups']['tour']['atp']['accuracy'] = .68  # -2pp, not catastrophic
    report['subgroups']['tour']['wta']['ece_10'] = .08  # ECE is a noisy diagnostic
    report['subgroups']['tour']['wta']['brier_score'] = .207  # bounded WTA tradeoff
    approved, blockers = pipeline._promotion_metric_gate(report)
    assert approved, blockers

    report['delta_vs_production']['log_loss'] = -.0001
    approved, blockers = pipeline._promotion_metric_gate(report)
    assert not approved
    assert 'log_loss_gain_vs_production_below_minimum' in blockers


def test_balanced_gate_rejects_large_tour_regression_or_missing_evidence():
    report = gate_report()
    report['subgroups']['tour']['wta']['log_loss'] = .67
    approved, blockers = pipeline._promotion_metric_gate(report)
    assert not approved
    assert 'wta_log_loss_material_regression' in blockers

    report = gate_report()
    report['subgroups']['tour']['atp']['brier_score'] = float('nan')
    approved, blockers = pipeline._promotion_metric_gate(report)
    assert not approved
    assert 'atp_candidate_brier_score' in blockers



def test_fallback_partitions_use_utc_year_and_preserve_ambiguity(match_factory):
    a = replace(match_factory('utc-a', 'A', 'B', 'A'), scheduled_at=datetime(2025, 1, 1, 0, 10, tzinfo=timezone.utc), provider_payload={}, stats={'p1_aces': 4})
    b = replace(a, match_id='utc-b', scheduled_at=a.scheduled_at.astimezone(timezone(timedelta(hours=-2))), stats={'p2_aces': 2})
    unrelated = replace(a, match_id='prior-year', scheduled_at=a.scheduled_at-timedelta(days=1), stats={})
    for order in permutations([a, b, unrelated]):
        merged = merge_matches(order)
        assert len(merged) == 2 and merged[0].match_id == 'prior-year'
        assert merged[1].stats == {'p1_aces': 4, 'p2_aces': 2}
    known1 = replace(a, match_id='known1', provider_payload={'id': 1})
    known2 = replace(b, match_id='known2', provider_payload={'id': 2})
    for order in permutations([replace(a, stats={}), known1, known2, unrelated]):
        merged = merge_matches(order)
        assert len(merged) == 4 and merged[0].match_id == 'prior-year'
        assert {m.match_id for m in merged[1:]} == {'utc-a', 'known1', 'known2'}
    assert merge_matches([]) == []


def test_direct_identity_index_retains_repeated_alias_indices(match_factory):
    a = replace(match_factory('a', 'A', 'B', 'A'), provider_payload={'id': 1}, stats={'p1_aces': 4})
    b = replace(a, match_id='b', stats={'p2_aces': 2})
    c = replace(b, stats={'p1_double_faults': 3})
    result = merge_matches([a], [b], [c])
    assert len(result) == 1
    assert result[0].stats == {'p1_aces': 4, 'p2_aces': 2, 'p1_double_faults': 3}
