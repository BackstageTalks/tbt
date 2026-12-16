import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from scripts import verify_tennisapi_extras as verify
from tbt.data import history_snapshot
from tbt.services.collection_yield import PRIVATE_EXTRAS_EXPECTED
from tbt.services.hourly_collection import build_run


def test_private_receipt_is_not_in_the_public_artifact_manifest():
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github/workflows/data.yml").read_text()
    upload = workflow.split("name: Upload history/statistics run report", 1)[1].split(
        "name: Upload production prediction audit", 1)[0]
    assert PRIVATE_EXTRAS_EXPECTED not in upload
    assert "extras_readback.json" in upload
    assert "extras_expected.json" not in (root / "scripts/download_tennis_history.py").read_text()
    assert "extras_rejected_match_id" not in (root / "scripts/download_tennis_history.py").read_text()


@pytest.mark.parametrize("market_available", [True, False])
def test_readback_only_outputs_counts_and_distinguishes_unavailable(tmp_path, monkeypatch, capsys, market_available):
    markets = {"status": "available" if market_available else "unavailable",
               "pre_match_asof_verified": False}
    if market_available:
        markets["quotes"] = [{"synthetic_private_quote": 1.99}]
    markers = {"_tbt_tennisapi_markets": markets, "_tbt_tennisapi_pbp": {
        "status": "unavailable", "eligible_for_cdb_point_features": False}}
    mid = "synthetic-private-match"
    write = lambda name, data: (tmp_path / name).write_text(json.dumps(data))
    write(PRIVATE_EXTRAS_EXPECTED, {"years": [2026], "markers": {mid: markers}})
    partition = "history-2026.parquet"
    data = b"synthetic remote partition"
    (tmp_path / partition).write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()

    def pretend_download(cmd, *, check):
        name = cmd[cmd.index("--pattern") + 1]
        local = Path(cmd[cmd.index("--dir") + 1]) / name
        payload = data if name == partition else json.dumps(
            {"files": {partition: {"sha256": sha}}}).encode()
        local.write_bytes(payload)

    monkeypatch.setattr(verify.subprocess, "run", pretend_download)
    monkeypatch.setattr(history_snapshot, "load_snapshot",
                        lambda _: [SimpleNamespace(match_id=mid, provider_payload=markers)])
    monkeypatch.setattr(sys, "argv", ["verify_tennisapi_extras.py",
                        "--history-dir", str(tmp_path), "--data-repository", "test/private"])
    verify.main()
    stdout = capsys.readouterr().out
    assert mid not in stdout and "synthetic_private_quote" not in stdout
    proof = (tmp_path / "extras_readback.json").read_text()
    assert mid not in proof and "synthetic_private_quote" not in proof
    report = json.loads(proof)
    assert report["persisted_new_marker_count"] == 2
    assert report["persisted_by_endpoint_and_status"] == {
        "markets": {"available" if market_available else "unavailable": 1},
        "point_by_point": {"unavailable": 1},
    }
    write("hourly_primary_collection.json", {"attempts": 2, "endpoints": {"markets": {"ok": 2}}})
    from datetime import datetime, timezone
    hourly = build_run(tmp_path, "1", 1, datetime.now(timezone.utc), False, primary_mode="extras")
    assert hourly["phases"]["primary"]["verified"]
    assert hourly["phases"]["primary"]["gain"]["extras_markers"] == 2
