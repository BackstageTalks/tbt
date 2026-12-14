from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import confirm_prediction_publication as confirm
import prepare_feed
from tbt.services.feed import empty_feed


@pytest.fixture(autouse=True)
def isolated_unreserved_telegram_state(monkeypatch):
    # These fixtures model an unpublished offer, not a live private receipt.
    # The fence became active on 2026-11-18; keep it enabled and provide its input.
    def unreserved(_repository):
        return {"schema": 1, "attempts": {}}
    monkeypatch.setattr(prepare_feed, "_read_confirmed_telegram_state", unreserved)
    monkeypatch.setattr(confirm, "_read_confirmed_telegram_state", unreserved)


def _valid_feed(event_id="event-1"):
    now = datetime.now(timezone.utc)
    future = (now + timedelta(days=2)).isoformat()
    row = {
        "id": "match-1",
        "event_id": event_id,
        "tour": "ATP",
        "scheduled_at": future,
        "tournament": "Test Open",
        "surface": "hard",
        "round": "R1",
        "competition": "atp",
        "quality": {},
        "player1": {"id": "A", "name": "A", "probability": 0.7},
        "player2": {"id": "B", "name": "B", "probability": 0.3},
        "winner_id": "A",
        "confidence": 0.7,
        "data_depth": 10,
        "stats_available": False,
        "signals": [],
        "model_version": "test",
        "created_at": now.isoformat(),
        "issued_at": None,
        "publication_status": "pending",
        "result": None,
    }
    return {
        "schema": 1,
        "generated_at": now.isoformat(),
        "model": {"version": "test"},
        "upcoming": [row],
        "results": [],
        "performance": {},
        "history": {},
        "ready": True,
    }


def _ledger_for_feed(feed):
    return [dict(row) for row in feed["upcoming"]]


def test_prepare_feed_with_no_candidate_overwrites_stale_checked_in_feed(monkeypatch, tmp_path):
    target = tmp_path / "api/data/feed.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(_valid_feed("stale")))

    monkeypatch.setattr(prepare_feed, "ROOT", tmp_path)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.setenv("BLINQ_ALLOW_EMPTY_PREDICTION_BOOTSTRAP", "true")
    prepare_feed.main()
    assert json.loads(target.read_text()) == empty_feed()



def test_prepare_feed_fails_closed_on_absent_private_candidate_in_production(monkeypatch, tmp_path):
    target = tmp_path / "api/data/feed.json"
    target.parent.mkdir(parents=True)
    previous = _valid_feed("last-valid-release")
    target.write_text(json.dumps(previous))

    class Store:
        def __init__(self, *args, **kwargs):
            pass

        def _asset_names(self):
            return set()

        def download(self, *args, **kwargs):
            raise AssertionError("No verified assets should be downloaded")

    monkeypatch.setattr(prepare_feed, "ROOT", tmp_path)
    monkeypatch.setattr(prepare_feed, "ReleaseStore", Store)
    monkeypatch.setenv("GH_TOKEN", "token")
    monkeypatch.delenv("BLINQ_ALLOW_EMPTY_PREDICTION_BOOTSTRAP", raising=False)

    with pytest.raises(RuntimeError, match="refusing an empty production feed"):
        prepare_feed.main()

    # A failed build cannot overwrite the previously verified local snapshot.
    assert json.loads(target.read_text()) == previous


def test_prepare_and_confirm_restore_same_issued_market_snapshot(monkeypatch, tmp_path):
    from test_market_snapshot_restore import artifacts
    from tbt.services.publication import validate_market_publication_candidate
    market_feed, market_ledger = artifacts()
    feed = _valid_feed('16983980')
    feed.update(market_feed, market_selection={'publication_schema': 1})
    ledger = _ledger_for_feed(feed)
    ledger[0]['market_publications'] = market_ledger[0]['market_publications']
    original_publications = json.dumps(ledger[0]['market_publications'], sort_keys=True)
    uploaded = []

    class Store:
        def __init__(self, repository, tag, directory, **kwargs):
            self.directory = Path(directory)
        def _asset_names(self):
            return {'feed.json', 'ledger.json', '_tbt_bundle_manifest.json'}
        def download(self, extra_names=(), required_names=()):
            self.directory.mkdir(parents=True, exist_ok=True)
            (self.directory / 'feed.json').write_text(json.dumps(feed))
            (self.directory / 'ledger.json').write_text(json.dumps(ledger))
        def upload_bundle(self, paths):
            uploaded.extend(Path(p).name for p in paths)

    monkeypatch.setattr(prepare_feed, 'ROOT', tmp_path)
    monkeypatch.setattr(prepare_feed, 'ReleaseStore', Store)
    monkeypatch.setattr(prepare_feed, '_attach_player_assets', lambda payload, repository, assets_dir: payload)
    monkeypatch.setenv('GH_TOKEN', 'test-token')
    prepare_feed.main()
    deployed = tmp_path / 'api/data/feed.json'
    restored = json.loads(deployed.read_text())
    assert validate_market_publication_candidate(restored, ledger) == 1
    assert not (tmp_path / 'api/data/ledger.json').exists()
    monkeypatch.setattr(confirm, 'ROOT', tmp_path)
    monkeypatch.setattr(confirm, 'ReleaseStore', Store)
    # In-memory fake Store intentionally does not implement private release readback.
    monkeypatch.setattr(
        confirm, 'verify_uploaded_offer_snapshot',
        lambda _repo, snapshot: confirm.summarize_confirmed_offer_snapshot(snapshot),
    )
    confirm.main(['--data-repository', 'test/private', '--deployed-feed', str(deployed)])
    confirmed = json.loads((tmp_path / '.cache/tbt/predictions-confirm/ledger.json').read_text())
    assert json.dumps(confirmed[0]['market_publications'], sort_keys=True) == original_publications
    assert uploaded == ['ledger.json', 'daily_offer_snapshot.json']
    # Do not silently normalize an actually deployed, inconsistent snapshot.
    deployed.write_text(json.dumps(feed))
    # The released but non-restored market snapshot must still be rejected.
    # Candidate validation may reject it either at the candidate gate or at
    # the exact frozen market/ledger consistency gate.
    with pytest.raises(RuntimeError, match='does not match|Market feed/ledger mismatch'):
        confirm.main(['--data-repository', 'test/private', '--deployed-feed', str(deployed)])


def test_prepare_feed_requires_prediction_asset_pair_and_keeps_ledger_out_of_api(monkeypatch, tmp_path):
    class Store:
        def __init__(self, repository, tag, directory, **kwargs):
            self.directory = Path(directory)
        def _asset_names(self):
            return {"feed.json", "ledger.json", "_tbt_bundle_manifest.json"}
        def download(self, extra_names=(), required_names=()):
            assert set(required_names) == {"feed.json", "ledger.json"}
            self.directory.mkdir(parents=True, exist_ok=True)
            feed = _valid_feed()
            (self.directory / "feed.json").write_text(json.dumps(feed))
            (self.directory / "ledger.json").write_text(json.dumps(_ledger_for_feed(feed)))

    monkeypatch.setattr(prepare_feed, "ROOT", tmp_path)
    monkeypatch.setattr(prepare_feed, "ReleaseStore", Store)
    monkeypatch.setenv("GH_TOKEN", "token")
    prepare_feed.main()
    assert (tmp_path / "api/data/feed.json").is_file()
    assert not (tmp_path / "api/data/ledger.json").exists()


def test_prepare_feed_fails_closed_on_half_prediction_release(monkeypatch, tmp_path):
    class Store:
        def __init__(self, *args, **kwargs):
            pass
        def _asset_names(self):
            return {"feed.json"}

    monkeypatch.setattr(prepare_feed, "ROOT", tmp_path)
    monkeypatch.setattr(prepare_feed, "ReleaseStore", Store)
    monkeypatch.setenv("GH_TOKEN", "token")
    with pytest.raises(FileNotFoundError, match="ledger.json"):
        prepare_feed.main()


def test_confirm_no_candidate_is_noop_only_for_empty_deployment(monkeypatch, tmp_path):
    class Store:
        def __init__(self, *args):
            pass
        def _asset_names(self):
            return set()
        def download(self, *args, **kwargs):
            raise AssertionError("download must not run without a candidate")

    monkeypatch.setattr(confirm, "ROOT", tmp_path)
    monkeypatch.setattr(confirm, "ReleaseStore", Store)
    # In-memory fake Store intentionally does not implement private release readback.
    monkeypatch.setattr(
        confirm, 'verify_uploaded_offer_snapshot',
        lambda _repo, snapshot: confirm.summarize_confirmed_offer_snapshot(snapshot),
    )
    deployed = tmp_path / "empty.json"
    deployed.write_text(json.dumps(empty_feed()))
    confirm.main(["--data-repository", "test/private", "--deployed-feed", str(deployed)])

    deployed.write_text(json.dumps(_valid_feed("unverifiable")))
    with pytest.raises(RuntimeError, match="No private prediction candidate"):
        confirm.main(["--data-repository", "test/private", "--deployed-feed", str(deployed)])


def test_confirm_complete_candidate_requires_exact_non_presentation_feed(monkeypatch, tmp_path):
    feed = _valid_feed()
    ledger = _ledger_for_feed(feed)
    uploaded = []

    class Store:
        def __init__(self, repository, tag, directory):
            self.directory = Path(directory)
        def _asset_names(self):
            return {"feed.json", "ledger.json", "_tbt_bundle_manifest.json"}
        def download(self, extra_names=(), required_names=()):
            self.directory.mkdir(parents=True, exist_ok=True)
            (self.directory / "feed.json").write_text(json.dumps(feed))
            (self.directory / "ledger.json").write_text(json.dumps(ledger))
        def upload_bundle(self, paths):
            uploaded.extend(Path(p).name for p in paths)

    monkeypatch.setattr(confirm, "ROOT", tmp_path)
    monkeypatch.setattr(confirm, "ReleaseStore", Store)
    # In-memory fake Store intentionally does not implement private release readback.
    monkeypatch.setattr(
        confirm, 'verify_uploaded_offer_snapshot',
        lambda _repo, snapshot: confirm.summarize_confirmed_offer_snapshot(snapshot),
    )
    deployed = tmp_path / "deployed.json"
    deployed.write_text(json.dumps(feed))
    confirm.main(["--data-repository", "test/private", "--deployed-feed", str(deployed)])
    assert uploaded == ["ledger.json", "daily_offer_snapshot.json"]
    confirmed = json.loads((tmp_path / ".cache/tbt/predictions-confirm/ledger.json").read_text())
    assert confirmed[0]["issued_at"] is not None

    changed = dict(feed)
    changed["generated_at"] = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
    deployed.write_text(json.dumps(changed))
    with pytest.raises(RuntimeError, match="does not match"):
        confirm.main(["--data-repository", "test/private", "--deployed-feed", str(deployed)])



def test_confirm_allows_player_presentation_enrichment_only(monkeypatch, tmp_path):
    feed = _valid_feed()
    ledger = _ledger_for_feed(feed)
    uploaded = []

    class Store:
        def __init__(self, repository, tag, directory):
            self.directory = Path(directory)
        def _asset_names(self):
            return {"feed.json", "ledger.json", "_tbt_bundle_manifest.json"}
        def download(self, extra_names=(), required_names=()):
            self.directory.mkdir(parents=True, exist_ok=True)
            (self.directory / "feed.json").write_text(json.dumps(feed))
            (self.directory / "ledger.json").write_text(json.dumps(ledger))
        def upload_bundle(self, paths):
            uploaded.extend(Path(p).name for p in paths)

    monkeypatch.setattr(confirm, "ROOT", tmp_path)
    monkeypatch.setattr(confirm, "ReleaseStore", Store)
    # In-memory fake Store intentionally does not implement private release readback.
    monkeypatch.setattr(
        confirm, 'verify_uploaded_offer_snapshot',
        lambda _repo, snapshot: confirm.summarize_confirmed_offer_snapshot(snapshot),
    )

    deployed = json.loads(json.dumps(feed))
    deployed["player_assets"] = {
        "schema": 1,
        "profiles_cached": 727,
        "photos_deployed": 727,
        "presentation_only": True,
    }
    deployed["tournament_assets"] = {
        "schema": 1,
        "profiles_cached": 310,
        "logos_deployed": 64,
        "presentation_only": True,
    }
    deployed["upcoming"][0]["tournament_logo_url"] = "/assets/tournaments/42.webp"
    deployed["upcoming"][0]["player1"].update({
        "rank": 4,
        "country_code": "US",
        "country_code3": "USA",
        "country_name": "United States",
        "photo_url": "/assets/players/A.webp",
    })
    deployed["upcoming"][0]["player2"].update({
        "rank": 8,
        "country_code": "ES",
        "photo_url": "/assets/players/B.webp",
    })

    deployed_path = tmp_path / "deployed-enriched.json"
    deployed_path.write_text(json.dumps(deployed))
    confirm.main(["--data-repository", "test/private", "--deployed-feed", str(deployed_path)])
    assert uploaded == ["ledger.json", "daily_offer_snapshot.json"]


def test_confirm_still_rejects_non_presentation_change(monkeypatch, tmp_path):
    feed = _valid_feed()
    ledger = _ledger_for_feed(feed)

    class Store:
        def __init__(self, repository, tag, directory):
            self.directory = Path(directory)
        def _asset_names(self):
            return {"feed.json", "ledger.json", "_tbt_bundle_manifest.json"}
        def download(self, extra_names=(), required_names=()):
            self.directory.mkdir(parents=True, exist_ok=True)
            (self.directory / "feed.json").write_text(json.dumps(feed))
            (self.directory / "ledger.json").write_text(json.dumps(ledger))
        def upload_bundle(self, paths):
            raise AssertionError("mismatched deployment must not be confirmed")

    monkeypatch.setattr(confirm, "ROOT", tmp_path)
    monkeypatch.setattr(confirm, "ReleaseStore", Store)
    # In-memory fake Store intentionally does not implement private release readback.
    monkeypatch.setattr(
        confirm, 'verify_uploaded_offer_snapshot',
        lambda _repo, snapshot: confirm.summarize_confirmed_offer_snapshot(snapshot),
    )
    deployed = json.loads(json.dumps(feed))
    deployed["upcoming"][0]["tournament"] = "Wrong Open"
    deployed_path = tmp_path / "deployed-wrong.json"
    deployed_path.write_text(json.dumps(deployed))
    with pytest.raises(RuntimeError, match="does not match"):
        confirm.main(["--data-repository", "test/private", "--deployed-feed", str(deployed_path)])

def test_prepare_feed_rejects_same_event_with_different_pick(monkeypatch, tmp_path):
    feed = _valid_feed()
    ledger = _ledger_for_feed(feed)
    ledger[0]["winner_id"] = "B"
    ledger[0]["player1"] = {**ledger[0]["player1"], "probability": 0.2}
    ledger[0]["player2"] = {**ledger[0]["player2"], "probability": 0.8}

    class Store:
        def __init__(self, repository, tag, directory, **kwargs):
            self.directory = Path(directory)
        def _asset_names(self):
            return {"feed.json", "ledger.json", "_tbt_bundle_manifest.json"}
        def download(self, **kwargs):
            self.directory.mkdir(parents=True, exist_ok=True)
            (self.directory / "feed.json").write_text(json.dumps(feed))
            (self.directory / "ledger.json").write_text(json.dumps(ledger))

    monkeypatch.setattr(prepare_feed, "ROOT", tmp_path)
    monkeypatch.setattr(prepare_feed, "ReleaseStore", Store)
    monkeypatch.setenv("GH_TOKEN", "token")
    with pytest.raises(RuntimeError, match="feed/ledger mismatch"):
        prepare_feed.main()


def test_confirm_rejects_same_event_with_different_ledger_pick(monkeypatch, tmp_path):
    feed = _valid_feed()
    ledger = _ledger_for_feed(feed)
    ledger[0]["winner_id"] = "B"
    ledger[0]["player1"] = {**ledger[0]["player1"], "probability": 0.2}
    ledger[0]["player2"] = {**ledger[0]["player2"], "probability": 0.8}
    uploaded = []

    class Store:
        def __init__(self, repository, tag, directory):
            self.directory = Path(directory)
        def _asset_names(self):
            return {"feed.json", "ledger.json", "_tbt_bundle_manifest.json"}
        def download(self, **kwargs):
            self.directory.mkdir(parents=True, exist_ok=True)
            (self.directory / "feed.json").write_text(json.dumps(feed))
            (self.directory / "ledger.json").write_text(json.dumps(ledger))
        def upload_bundle(self, paths):
            uploaded.extend(paths)

    monkeypatch.setattr(confirm, "ROOT", tmp_path)
    monkeypatch.setattr(confirm, "ReleaseStore", Store)
    # In-memory fake Store intentionally does not implement private release readback.
    monkeypatch.setattr(
        confirm, 'verify_uploaded_offer_snapshot',
        lambda _repo, snapshot: confirm.summarize_confirmed_offer_snapshot(snapshot),
    )
    deployed = tmp_path / "deployed.json"
    deployed.write_text(json.dumps(feed))
    with pytest.raises(RuntimeError, match="feed/ledger mismatch"):
        confirm.main(["--data-repository", "test/private", "--deployed-feed", str(deployed)])
    assert uploaded == []


def test_confirm_retry_after_authority_sync_failure_is_idempotent(monkeypatch, tmp_path):
    """First attempt already persisted the ledger: a retry must not reissue bets."""
    from test_market_snapshot_restore import artifacts
    from tbt.services.publication import restore_published_market_snapshots
    market_feed, market_ledger = artifacts()
    released = _valid_feed('16983980')
    released.update(market_feed, market_selection={'publication_schema': 1})
    ledger = _ledger_for_feed(released)
    ledger[0]['market_publications'] = market_ledger[0]['market_publications']
    released = restore_published_market_snapshots(released, ledger)

    state = {'feed': released, 'ledger': ledger, 'uploads': 0}

    class Store:
        def __init__(self, repository, tag, directory):
            self.directory = Path(directory)
        def _asset_names(self):
            return {'feed.json', 'ledger.json', '_tbt_bundle_manifest.json'}
        def download(self, extra_names=(), required_names=()):
            self.directory.mkdir(parents=True, exist_ok=True)
            (self.directory / 'feed.json').write_text(json.dumps(state['feed']))
            (self.directory / 'ledger.json').write_text(json.dumps(state['ledger']))
        def upload_bundle(self, paths):
            state['uploads'] += 1
            state['ledger'] = json.loads(
                next(Path(p) for p in paths if Path(p).name == 'ledger.json').read_text()
            )

    monkeypatch.setattr(confirm, 'ROOT', tmp_path)
    monkeypatch.setattr(confirm, 'ReleaseStore', Store)
    # In-memory fake Store intentionally does not implement private release readback.
    monkeypatch.setattr(
        confirm, 'verify_uploaded_offer_snapshot',
        lambda _repo, snapshot: confirm.summarize_confirmed_offer_snapshot(snapshot),
    )
    attempts = []
    def sync_once_failed(_path, _feed, _ledger):
        attempts.append(True)
        if len(attempts) == 1:
            raise RuntimeError('transient authority service unavailable')
        return {'confirmed_keys': 1}
    monkeypatch.setattr(confirm, 'sync_confirmed_authority', sync_once_failed)
    deployed = tmp_path / 'deployed.json'
    deployed.write_text(json.dumps(released))
    args = [
        '--data-repository', 'test/private',
        '--deployed-feed', str(deployed), '--sync-serving-authority',
    ]

    with pytest.raises(RuntimeError, match='transient authority'):
        confirm.main(args)
    first_ledger = json.loads(json.dumps(state['ledger']))
    assert first_ledger[0]['issued_at']
    assert state['uploads'] == 1

    confirm.main(args)
    assert state['ledger'] == first_ledger
    assert state['uploads'] == 2
    assert len(attempts) == 2


@pytest.mark.parametrize("extra,enrich", [(0, False), (1, False), (0, True)])
def test_deploy_only_actual_byte_boundary(monkeypatch, tmp_path, extra, enrich):
    from tbt.services.feed import MAX_FEED_BYTES, read_feed

    feed = _valid_feed()
    feed["padding"] = "Ž"
    size = len(json.dumps(feed, ensure_ascii=False, separators=(",", ":")).encode())
    feed["padding"] += "x" * (MAX_FEED_BYTES - size + extra)
    legacy = json.dumps(feed, indent=2).encode()
    assert len(legacy) > MAX_FEED_BYTES

    class StoredRelease:
        def __init__(self, repository, tag, directory, **kwargs):
            self.directory = directory

        def _asset_names(self):
            return {"feed.json", "ledger.json", "_tbt_bundle_manifest.json"}

        def download(self, **kwargs):
            self.directory.mkdir(parents=True, exist_ok=True)
            (self.directory / "feed.json").write_bytes(legacy)
            (self.directory / "ledger.json").write_text(json.dumps(_ledger_for_feed(feed)))

    monkeypatch.setenv("GH_TOKEN", "fixture")
    monkeypatch.setattr(prepare_feed, "ROOT", tmp_path)
    monkeypatch.setattr(prepare_feed, "ReleaseStore", StoredRelease)
    def attach_assets(payload, repo, assets_dir):
        for name in ("players", "tournaments"):
            directory = assets_dir / name
            directory.mkdir(parents=True)
            (directory / "new.png").write_bytes(b"new image")
        return {**payload, "enriched": True} if enrich else payload

    monkeypatch.setattr(prepare_feed, "_attach_player_assets", attach_assets)
    target = tmp_path / "api/data/feed.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(empty_feed()))
    obsolete = ("comparator.json.gz", "comparator-players.json",
                "comparator-serving.sqlite3", "confirmed_aces_ou.json")
    for name in (*obsolete, "bracket-presentation.json", "unmanaged.json"):
        (target.parent / name).write_bytes(name.encode())
    for name in ("players", "tournaments", "unmanaged"):
        directory = tmp_path / "web/assets" / name
        directory.mkdir(parents=True)
        (directory / "old.png").write_bytes(name.encode())

    def package_files():
        return {path.relative_to(tmp_path).as_posix(): path.read_bytes()
                for tree in ("api", "web") for path in (tmp_path / tree).rglob("*")
                if path.is_file()}

    previous = package_files()
    if extra or enrich:
        with pytest.raises(ValueError, match="Serving feed exceeds the 32 MB cap"):
            prepare_feed.main()
        assert package_files() == previous
    else:
        prepare_feed.main()
        assert target.stat().st_size == MAX_FEED_BYTES
        assert read_feed(target) == feed
        expected = {
            "api/data/feed.json": json.dumps(feed, ensure_ascii=False, separators=(",", ":")).encode(),
            "api/data/bracket-presentation.json": json.dumps(
                prepare_feed.build_bracket_index({}, feed), separators=(",", ":")).encode(),
            "api/data/unmanaged.json": previous["api/data/unmanaged.json"],
            "web/assets/unmanaged/old.png": previous["web/assets/unmanaged/old.png"],
            "web/assets/players/new.png": b"new image",
            "web/assets/tournaments/new.png": b"new image",
        }
        assert package_files() == expected
    assert (tmp_path / ".cache/tbt/deploy-predictions/feed.json").read_bytes() == legacy


def test_package_install_restores_previous_files_after_move_error(tmp_path, monkeypatch):
    stage = tmp_path / "staging"
    root = tmp_path / "package"
    for directory in (stage, root):
        data = directory / "api/data"
        data.mkdir(parents=True)
        for name in ("feed.json", "bracket-presentation.json"):
            (data / name).write_bytes(directory.name.encode())
    (root / "api/data/comparator.json.gz").write_bytes(b"obsolete")
    replace = Path.replace

    def fail_last_move(path, target):
        if path == stage / "api/data/feed.json":
            raise OSError("fixture install failure")
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", fail_last_move)
    with pytest.raises(OSError, match="fixture install failure"):
        prepare_feed._install_package(stage, root)
    assert {p.name: p.read_bytes() for p in (root / "api/data").iterdir()} == {
        "feed.json": b"package", "bracket-presentation.json": b"package",
        "comparator.json.gz": b"obsolete",
    }
