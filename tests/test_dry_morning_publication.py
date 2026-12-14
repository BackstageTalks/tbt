import json
from datetime import datetime, timezone
from types import SimpleNamespace

import confirm_prediction_publication as confirm
import prepare_prediction_publication as prepare
import prepare_feed as package
from tbt.services.engine import serving_feed
from tbt.services.feed import read_feed
from tbt.services.engine import predict
from pipeline import _publish_predictions
from dataclasses import replace
from datetime import timedelta
import numpy as np
import pytest


@pytest.mark.parametrize("failure", ["normal", "at_cap", "over_cap", "peak_rss", "shadow_oom", "primary_budget", "primary_error", "market_outlier", "late_start", "settlement_budget", "settlement_error"])
def test_dry_morning(tmp_path, monkeypatch, match_factory, failure):
    import pipeline
    from scripts import cdb_global_writer_lock as lock
    if failure == "lock_422":
        from test_cdb_global_writer_lock import configure
        configure(monkeypatch)
        original_api = lock._api
        attempts = []
        def flaky(repo, endpoint, **kwargs):
            if endpoint == "git/refs":
                attempts.append(endpoint)
                if len(attempts) == 1:
                    raise RuntimeError("HTTP 422 transient")
            return original_api(repo, endpoint, **kwargs)
        monkeypatch.setattr(lock, "_api", flaky)
        monkeypatch.setattr(lock.time, "sleep", lambda _: None)
        lock.acquire(lock.DEFAULT_REPOSITORY, tmp_path / "lock")
        assert len(attempts) == 2
    monkeypatch.setenv("MORNING_REFRESH", "true")
    def oom(*args, **kwargs):
        raise MemoryError()
    if failure == "peak_rss":
        monkeypatch.setattr(pipeline, "_memory_checkpoint", lambda _: 11000)
        # #1945: the archive gate uses current headroom; simulate none left.
        monkeypatch.setattr(pipeline, "_available_mib", lambda: 900)
        monkeypatch.setattr(pipeline, "build_selection_candidate_snapshot",
                            lambda *a, **kw: pytest.fail("diagnostics ran above budget"))
    if failure == "shadow_oom":
        monkeypatch.setattr(pipeline, "build_selection_candidate_snapshot", oom)
    clock = datetime.now(timezone.utc)
    void = {"event_id": "void-aces", "scheduled_at": clock.isoformat(),
            "market_publications": [{"market": "aces", "section": "aces",
                                     "issued_at": clock.isoformat(),
                                     "result": {"reason": "stats_unavailable_7d"}}]}
    model = SimpleNamespace(version="smoke", predict_proba=lambda frame: np.full(len(frame), .7))
    fixture = replace(match_factory("offer", "A", "B", None), scheduled_at=clock + timedelta(days=1))
    predictions = predict(model, [], [fixture], clock)
    if failure in {"primary_budget", "primary_error", "market_outlier", "late_start"}:
        from tbt.providers.budget import RequestBudgetExceeded
        from tbt.services.market_selection import enrich_current_betting_day_odds
        from morning_prices import source_summary
        from morning_recovery import action, ZONE
        from test_match_winner_quote import book
        from tbt.services.match_winner_quote import representative_h2h
        if failure == "late_start":
            late = clock.astimezone(ZONE).replace(hour=6, minute=51)
            assert action(late, {}, {}) == "force-refresh"
        target = predictions[0]
        target["quality"] = {"player1": {"matches": 40, "surface_matches": 12},
                             "player2": {"matches": 40, "surface_matches": 12}}
        target["data_depth"] = 1.
        target["blinq_probability"] = .7
        class Prices:
            def event_odds(self, event_id, provider_id):
                if failure == "primary_budget":
                    raise RequestBudgetExceeded("fixture")
                if failure == "primary_error":
                    raise RuntimeError("HTTP 503")
                return {"markets": [{"marketName": "Full time", "choices": [
                    {"choiceName": fixture.player1_name, "fractionalValue": "4/5"},
                    {"choiceName": fixture.player2_name, "fractionalValue": "3/2"}]}]}
        prices_now = fixture.scheduled_at - timedelta(hours=1)
        predictions, diag = enrich_current_betting_day_odds(Prices(), predictions, now=prices_now,
                                                             start_hour=prices_now.astimezone(ZONE).hour)
        if failure.startswith("primary_"):
            assert diag["stopped_on_budget"] or diag["errors"] == 1
            assert "primary coverage below 20%" in source_summary(predictions, {}, [], {})["alerts"]
        else:
            assert predictions[0]["betting"]["provider_id"] == 1
            assert predictions[0]["betting"]["odds"] == 1.8
            if failure == "market_outlier":
                books = [book("polymarket_us", target, 4., 1.20, when=clock),
                         book("pinnacle", target, 1.81, 2.40, when=clock),
                         book("betmgm", target, 1.79, 2.50, when=clock)]
                quote, why = representative_h2h({"bookmakers": books}, target,
                                                captured_at=clock, provider_event_id="123")
                assert why is None and quote["provenance"]["odds_market_median"]["player1"] == 1.8
    assets = {}

    class LocalRelease:
        def __init__(self, repo, tag, directory, **kwargs):
            self.repository = repo
            self.directory = directory
            directory.mkdir(parents=True, exist_ok=True)

        def _asset_names(self):
            return set(assets)

        def download(self, **kwargs):
            for name, data in assets.items():
                (self.directory / name).write_text(data)

        def upload_bundle(self, paths, before_upload=None, **kwargs):
            if before_upload:
                before_upload()
            assets.update({p.name: p.read_text() for p in paths if p.suffix == ".json"})

    monkeypatch.setenv("GH_TOKEN", "local-fixture")
    monkeypatch.setattr(package, "ROOT", tmp_path)
    monkeypatch.setattr(package, "ReleaseStore", LocalRelease)
    monkeypatch.setattr(package, "_read_confirmed_telegram_state", lambda repo: {"schema": 1, "attempts": {}})
    monkeypatch.setattr(package, "_attach_player_assets", lambda feed, repo, assets_dir: feed)
    path = tmp_path / "api/data/feed.json"
    store = LocalRelease("local", "fixture", tmp_path / "morning")
    ledger = [void]
    settlement_attempts = None
    if failure.startswith("settlement_"):
        from test_settlement_safeguard import Provider, row
        from tbt.errors import ProviderError
        from tbt.services import settlement_safeguard

        class Detail(Provider):
            def _get(self, path, *, enrichment):
                if failure == "settlement_error":
                    self.request_count += 1
                    raise ProviderError("synthetic endpoint failure")
                return super()._get(path, enrichment=enrichment)

        stale = row(age=80)
        ledger.append(stale)
        _, settlement_attempts, diag = settlement_safeguard.collect(
            Detail(exhausted=True), [stale], [], datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        )
        assert diag["requests_used"] == int(failure == "settlement_error")
    if failure in {"at_cap", "over_cap"}:
        from tbt.services.feed import MAX_FEED_BYTES
        annotate = pipeline.annotate_feed_indicative_odds

        def boundary_fixture(feed):
            decorated, audit = annotate(feed)
            decorated["indicative_odds_audit"] = audit
            decorated["padding"] = "Ž"
            size = len(json.dumps(decorated, ensure_ascii=False, separators=(",", ":")).encode())
            decorated["padding"] += "x" * (MAX_FEED_BYTES - size + (failure == "over_cap"))
            return decorated, audit

        monkeypatch.setattr(pipeline, "annotate_feed_indicative_odds", boundary_fixture)
        if failure == "over_cap":
            with pytest.raises(ValueError, match="Serving feed exceeds the 32 MB cap"):
                _publish_predictions(store, ledger, predictions, [], model, {}, [fixture], morning_refresh=True)
            assert "feed.json" not in assets
            return
    _publish_predictions(store, ledger, predictions, [], model, {}, [fixture],
                         morning_refresh=True, settlement_backfill_attempts=settlement_attempts)
    if failure == "at_cap":
        assert len(assets["feed.json"].encode()) == MAX_FEED_BYTES
        assert read_feed(store.directory / "feed.json") == json.loads(assets["feed.json"])
        return
    if settlement_attempts is not None:
        stored_stale = next(r for r in json.loads(assets["ledger.json"]) if r["event_id"] == "123")
        result = stored_stale["result"]
        if failure == "settlement_budget":
            assert result is None
        else:
            assert result["reason"] == "void_unresolved"
    feed = json.loads(assets["feed.json"])
    assert feed["results"] == [] and len(feed["upcoming"]) == 1
    feed["results"].extend([void, {"event_id": "broken", "result": {}}])
    assets["feed.json"] = json.dumps(feed)
    package.main()
    assert read_feed(path)["results"] == []
    for module, probe in [(prepare, "_asset_state"), (confirm, "_prediction_asset_state")]:
        monkeypatch.setattr(module, "ROOT", tmp_path)
        monkeypatch.setattr(module, "ReleaseStore", LocalRelease)
        monkeypatch.setattr(module, probe, lambda store: "present")
    monkeypatch.setattr(confirm, "_read_confirmed_telegram_state", lambda *args: {"schema": 1, "attempts": {}})
    def readback(repo, snapshot):
        assert json.loads(assets["daily_offer_snapshot.json"]) == snapshot
    monkeypatch.setattr(confirm, "verify_uploaded_offer_snapshot", readback)
    original = path.read_bytes()
    changed = json.loads(original)
    changed["upcoming"][0]["confidence"] = .99
    path.write_text(json.dumps(changed))
    with pytest.raises(RuntimeError, match="differs from private candidate"):
        prepare.main(["--prepared-feed", str(path)])
    path.write_bytes(original)
    prepare.main(["--prepared-feed", str(path)])
    confirm.main(["--deployed-feed", str(path), "--require-prepared-evidence"])
    assert any(row.get("issued_at") for row in json.loads(assets["ledger.json"]))
