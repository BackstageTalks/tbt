"""Post-publish paired champion/candidate/market capture on a fresh runner.

The morning refresh skips the candidate pass (memory guard, OOM 29.11.2026).
It leaves a handoff (exact champion rows, public sections, clocks, upcoming
fixtures). This job re-scores the same fixtures with the private candidate at
the same prediction clock and freezes the paired receipt. Research only: no
provider requests, no change to the public feed or the champion.
"""
from __future__ import annotations

import argparse
import gzip
import json
import pickle
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from _bootstrap import ROOT
from download_tennis_history import read_json, write_json
from release_store import ReleaseStore
from rank_feature_inputs import load_rank_feature_inputs
from tbt.data.history_snapshot import load_partitions
from tbt.data.history_safety import sanitize_history_identities
from tbt.data.atp_leaderboards import ATPLeaderboardPriors
from tbt.data.wta_season_stats import WTASeasonPriors
from tbt.models.artifact import load_model
from tbt.services.engine import predict
from paired_market_shadow import FIELD, build_capture, verified_captures

TAG = "tbt-paired-shadow-v1"
ATP_ASSET = "atp_leaderboards_1991_2026_52week_career.csv"
WTA_ASSET = "wta_stats_2010_2026_serving_returning.csv"


def _emit(status, **extra):
    print(json.dumps({"paired_post_publish": {"status": status, **extra}},
                     sort_keys=True, default=str), flush=True)


def _optional_prior(repo, cache, tag, asset, loader):
    directory = cache / tag
    store = ReleaseStore(repo, tag, directory)
    if asset not in store._asset_names():
        return None
    store.download(extra_names=(asset,), required_names=(asset,), require_bundle_manifest=True)
    return loader(directory / asset)


def run(handoff_dir: Path, repo: str) -> dict:
    handoff = read_json(handoff_dir / "handoff.json", None)
    if not isinstance(handoff, dict) or handoff.get("schema") != 1:
        return {"status": "NO_HANDOFF"}
    with open(handoff_dir / "upcoming.pkl", "rb") as fh:
        frozen = pickle.load(fh)
    cache = ROOT / ".cache/tbt"

    candidate_dir = cache / "candidate-shadow"
    candidate_store = ReleaseStore(repo, "tbt-model-candidate-v1", candidate_dir)
    if "model.joblib" not in candidate_store._asset_names():
        return {"status": "NO_ACTIVE_CANDIDATE"}
    candidate_store.download(extra_names=("model.joblib",), required_names=("model.joblib",))
    candidate_path = candidate_dir / "model.joblib"
    candidate = load_model(str(candidate_path))
    champion_versions = {str(r.get("model_version") or "") for r in handoff["champion_predictions"]}
    if str(getattr(candidate, "version", "") or "") in champion_versions:
        return {"status": "CANDIDATE_EQUALS_CHAMPION"}

    history_dir = cache / "history"
    ReleaseStore(repo, "tbt-data-v1", history_dir).download()
    matches, _ = sanitize_history_identities(load_partitions(history_dir))
    atp = _optional_prior(repo, cache, "tbt-atp-leaderboards-v1", ATP_ASSET, ATPLeaderboardPriors.from_csv)
    wta = _optional_prior(repo, cache, "tbt-wta-season-stats-v1", WTA_ASSET, WTASeasonPriors.from_csv)
    from pipeline import _model_requires_rank_history
    atp_rank = wta_rank = None
    if _model_requires_rank_history(candidate):
        inputs = load_rank_feature_inputs(repo, cache / "rank-feature-inputs", matches)
        atp_rank, wta_rank = inputs.atp, inputs.wta

    candidate_rows = predict(
        candidate, matches, frozen["upcoming"], now=frozen["prediction_now"],
        atp_leaderboards=atp, atp_rank_history=atp_rank,
        wta_rank_history=wta_rank, wta_season_stats=wta,
    )
    del matches

    observed = datetime.fromisoformat(handoff["observed_at"])
    store_dir = cache / "paired-shadow"
    store = ReleaseStore(repo, TAG, store_dir)
    name = f"paired_market_shadow_{observed:%Y-%m}.json.gz"
    history = {"schema": 1, "month": f"{observed:%Y-%m}", "snapshots": []}
    if name in store._asset_names():
        store.download(extra_names=(name,), required_names=(name,))
        with gzip.open(store_dir / name, "rt", encoding="utf-8") as fh:
            history = json.load(fh)
        list(verified_captures(history))  # fail closed on tampered receipts

    capture, counts = build_capture(
        history, handoff["champion_predictions"], candidate_rows, handoff["sections"],
        observed_at=observed, public_offer_day=handoff["public_offer_day"],
        champion_sha256=handoff["champion_sha256"],
        candidate_sha256=sha256(candidate_path.read_bytes()).hexdigest(),
    )
    if capture is None:
        return {"status": "NO_NEW_VERIFIED_PRICE_PAIRS", "counts": dict(counts)}
    history["snapshots"].append({"captured_at": observed.isoformat(), FIELD: capture})
    store_dir.mkdir(parents=True, exist_ok=True)
    local = store_dir / name
    with gzip.open(local, "wt", encoding="utf-8", compresslevel=6) as fh:
        json.dump(history, fh, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    digest = sha256(local.read_bytes()).hexdigest()
    store.upload_bundle([local])

    # Independent read-back of the persisted receipt.
    verify_dir = cache / "paired-shadow-readback"
    ReleaseStore(repo, TAG, verify_dir).download(extra_names=(name,), required_names=(name,))
    if sha256((verify_dir / name).read_bytes()).hexdigest() != digest:
        raise RuntimeError("Paired shadow archive byte mismatch")
    with gzip.open(verify_dir / name, "rt", encoding="utf-8") as fh:
        remote = json.load(fh)
    if capture not in list(verified_captures(remote)):
        raise RuntimeError("Paired receipt missing from remote archive")
    return {"status": "PRIVATE_READBACK_VERIFIED", "rows": len(capture.get("rows", [])),
            "counts": dict(counts), "archive_sha256": digest,
            "snapshots": len(remote["snapshots"])}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--handoff-dir", required=True)
    parser.add_argument("--data-repository", required=True)
    args = parser.parse_args()
    result = run(Path(args.handoff_dir), args.data_repository)
    _emit(**result)
    write_json(Path(args.handoff_dir) / "post_publish_result.json", result)


if __name__ == "__main__":
    main()
