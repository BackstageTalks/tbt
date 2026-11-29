"""Offline verification of exact bracket asset/API deployment evidence."""
import json
import urllib.request

import pytest

import verify_bracket_deployment as readback


REVISION = "a" * 40


def report(**changes):
    return {"ok": True, "implementation": readback.IMPLEMENTATION,
            "snapshot_available": True, "date": "2026-11-29", "editions": 1, "recorded": 6,
            "summary": {"correct": 3, "incorrect": 1, "evaluated": 4, "pending": 1, "excluded": 1},
            **changes}


def test_exact_deployment_checks_both_assets_and_sends_token_only_to_protected_api(tmp_path):
    for name in readback.ASSETS:
        (tmp_path / name).write_text("tested:" + name)
    calls = []

    def fake(path, revision, attempt, token=""):
        calls.append((path, revision, attempt, token))
        if path == "/deployment.json":
            return json.dumps({"git_sha": REVISION}).encode()
        if path == "/":
            return b'<link href="/bracket.css?v=9"><script src="/bracket.js?v=9"></script>'
        if path.startswith("/api/"):
            return json.dumps(report(private_names="must not be returned")).encode()
        return (tmp_path / path.lstrip("/")).read_bytes()

    result = readback.verify_once(REVISION, tmp_path, "test-only-token", read=fake)
    assert result["recorded"] == 6 and result["summary"]["evaluated"] == 4
    assert set(result["assets"]) == set(readback.ASSETS)
    assert "private_names" not in result
    assert [(path, token) for path, _, _, token in calls if token] == [
        ("/api/v1/internal/bracket-readback", "test-only-token")]


@pytest.mark.parametrize("change", [
    {"ok": False}, {"implementation": "old"}, {"recorded": True}, {"editions": -1},
    {"recorded": 7}, {"snapshot_available": None},
    {"summary": {"correct": 3, "incorrect": 1, "evaluated": 6, "pending": 1, "excluded": 1}},
])
def test_malformed_or_inconsistent_runtime_evidence_is_rejected(change):
    with pytest.raises(ValueError):
        readback.validate_tracking(report(**change))


def test_ready_empty_snapshot_does_not_claim_that_predictions_exist():
    result = readback.validate_tracking(report(snapshot_available=False, date=None, editions=0, recorded=0,
        summary={"correct": 0, "incorrect": 0, "evaluated": 0, "pending": 0, "excluded": 0}))
    assert result["snapshot_available"] is False and result["recorded"] == 0


def test_stale_revision_and_stale_asset_fail_before_the_protected_request(tmp_path):
    for name in readback.ASSETS:
        (tmp_path / name).write_text("tested")
    for stale in ("manifest", "asset"):
        def fake(path, *args):
            if path == "/deployment.json":
                return json.dumps({"git_sha": "b" * 40 if stale == "manifest" else REVISION}).encode()
            if path == "/":
                return b'<link href="/bracket.css?v=9"><script src="/bracket.js?v=9"></script>'
            assert not path.startswith("/api/"), "Do not accept old UI with a new backend marker"
            return b"old asset"
        with pytest.raises(ValueError):
            readback.verify_once(REVISION, tmp_path, "test-only-token", read=fake)


def test_worker_credential_cannot_be_attached_to_static_content_or_a_redirect():
    with pytest.raises(ValueError):
        readback.read_resource("/bracket.js", REVISION, 1, "test-only-token")
    with pytest.raises(ValueError):
        readback.read_resource("https://other.invalid/", REVISION, 1, "test-only-token")
    request = urllib.request.Request(readback.ORIGIN + "/api/v1/internal/bracket-readback")
    assert readback.NoRedirects().redirect_request(request, None, 302, "", {}, "https://other.invalid/") is None
