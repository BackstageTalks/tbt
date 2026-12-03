"""Read back the comparator already published by the main pipeline step (#1974).

The morning pipeline builds the Match Comparator from the same in-memory
canonical history and champion it used for predictions and uploads it in the
checksum-covered prediction bundle. Rebuilding it in a second process cost ~7
minutes on the critical path before ``prepare_feed.py``. This script performs
the independent persisted read-back instead: fresh download with bundle
checksum coverage, schema, champion identity, today's UTC cutoff, the
zero-provider contract, required rank sources and an indexing test.

Exit 0: verified for reuse. Exit 2: read-back failed (caller may rebuild).
No provider/API requests; no writes to any release.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from _bootstrap import ROOT

COMPARATOR_ASSET = "comparator.json.gz"
# Degradation policy (#1974): with --allow-stale-cutoff a same-champion
# artifact may be served with an older cutoff, but only a parsed, timezone-
# aware UTC midnight cutoff that is not in the future and at most this old.
STALE_CUTOFF_MAX_AGE_DAYS = 7


def _cutoff_ok(value, today_utc: datetime, allow_stale: bool) -> bool:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        return False
    if (parsed.hour, parsed.minute, parsed.second, parsed.microsecond) != (0, 0, 0, 0):
        return False
    today = today_utc.astimezone(timezone.utc).date()
    age_days = (today - parsed.date()).days
    if not allow_stale:
        return age_days == 0
    return 0 <= age_days <= STALE_CUTOFF_MAX_AGE_DAYS


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def evaluate(payload, *, champion_version, rank_required, today_utc,
             manifest_sha256, local_sha256, index_test, allow_stale_cutoff=False):
    """Pure read-back checks; returns {check: bool}. ``index_test`` builds the
    serving index from ``payload`` and returns its report (raises on failure)."""
    payload = payload if isinstance(payload, dict) else {}
    model = payload.get("model") if isinstance(payload.get("model"), dict) else {}
    source = payload.get("source") if isinstance(payload.get("source"), dict) else {}
    checks = {
        "checksum": bool(manifest_sha256) and manifest_sha256 == local_sha256,
        "schema": int(payload.get("schema") or 0) == 1 and int(model.get("schema") or 0) == 1
        and isinstance(payload.get("feature_state"), dict)
        and isinstance(payload.get("players"), list) and bool(payload.get("players"))
        and bool(payload.get("generated_at")),
        "champion": bool(champion_version)
        and str(model.get("model_version") or "") == str(champion_version),
        "cutoff_today_utc": _cutoff_ok(payload.get("cutoff_utc"), today_utc, allow_stale_cutoff),
        "zero_provider_per_compare": int(source.get("provider_requests_per_user_compare", -1)) == 0,
        "rank_sources": not rank_required or (
            isinstance(payload.get("atp_rank_history"), dict)
            and isinstance(payload.get("wta_rank_history"), dict)),
    }
    try:
        checks["index"] = bool(all(checks.values()) and index_test(payload) is not None)
    except Exception:
        checks["index"] = False
    return checks


def _champion(repository: str, directory: Path):
    from release_store import ReleaseStore
    from tbt.data.atp_rank_history import ATP_RANK_HISTORY_FEATURE_NAMES
    from tbt.data.wta_rank_history import WTA_RANK_HISTORY_FEATURE_NAMES
    from tbt.models.artifact import load_model

    store = ReleaseStore(repository, "tbt-model-production-v1", directory)
    store.download(extra_names=("model.joblib",), required_names=("model.joblib",),
                   require_bundle_manifest=True)
    model = load_model(str(directory / "model.joblib"))
    features = set(getattr(model, "feature_names", None) or ())
    rank_required = bool(features & (set(ATP_RANK_HISTORY_FEATURE_NAMES)
                                     | set(WTA_RANK_HISTORY_FEATURE_NAMES)))
    return str(getattr(model, "version", "") or ""), rank_required


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-repository",
                        default=os.getenv("TBT_DATA_REPOSITORY", "BackstageTalks/tbt-data"))
    parser.add_argument("--allow-stale-cutoff", action="store_true",
                        help="Degradation check: accept an older UTC-midnight cutoff of the same "
                             f"champion, at most {STALE_CUTOFF_MAX_AGE_DAYS} days old, never future.")
    parser.add_argument("--emit-env", type=Path, default=None,
                        help="On success append COMPARATOR_VERIFIED_SHA256=<sha> to this file "
                             "(GITHUB_ENV), binding prepare_feed to the exact verified bytes.")
    args = parser.parse_args(argv)

    from release_store import ReleaseStore
    from tbt.services.comparator_index import build_comparator_index

    started = time.monotonic()
    cache = ROOT / ".cache" / "tbt" / "comparator-readback"
    verify_dir = cache / f"predictions-{os.getpid()}"
    status = {"status": "failed", "provider_api_requests": 0,
              "mode": "degradation" if args.allow_stale_cutoff else "reuse"}
    try:
        champion_version, rank_required = _champion(args.data_repository, cache / "model")
        store = ReleaseStore(args.data_repository, "tbt-predictions-v1", verify_dir)
        store.download(extra_names=(COMPARATOR_ASSET,), required_names=(COMPARATOR_ASSET,),
                       require_bundle_manifest=True)
        manifest = json.loads((verify_dir / store.BUNDLE_MANIFEST).read_text(encoding="utf-8"))
        manifest_sha = str(((manifest.get("files") or {}).get(COMPARATOR_ASSET) or {}).get("sha256") or "")
        local_sha = _sha256(verify_dir / COMPARATOR_ASSET)
        with gzip.open(verify_dir / COMPARATOR_ASSET, "rt", encoding="utf-8") as handle:
            payload = json.load(handle)

        def index_test(artifact):
            with tempfile.TemporaryDirectory(prefix="blinq-comparator-index-") as temp:
                return build_comparator_index(artifact, Path(temp) / "index.sqlite3")

        checks = evaluate(payload, champion_version=champion_version, rank_required=rank_required,
                          today_utc=datetime.now(timezone.utc), manifest_sha256=manifest_sha,
                          local_sha256=local_sha, index_test=index_test,
                          allow_stale_cutoff=args.allow_stale_cutoff)
        status.update(
            status="verified" if all(checks.values()) else "failed",
            persisted_readback=checks, sha256=local_sha, model_version=champion_version,
            generated_at=payload.get("generated_at"), cutoff_utc=payload.get("cutoff_utc"),
            players=len(payload.get("players") or []),
        )
    except Exception as exc:
        status["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
    status["elapsed_s"] = round(time.monotonic() - started, 1)
    if status["status"] == "verified" and args.emit_env is not None:
        with args.emit_env.open("a", encoding="utf-8") as handle:
            handle.write(f"COMPARATOR_VERIFIED_SHA256={status['sha256']}\n")
    print(json.dumps({"comparator_readback": status}, ensure_ascii=False, sort_keys=True), flush=True)
    return 0 if status["status"] == "verified" else 2


if __name__ == "__main__":
    sys.exit(main())
