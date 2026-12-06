import json
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from scripts import verify_primary_pilot_archive as gate


TAG = "blinq-primary-totals-pilot-12345-1"
PRIVATE = {"full_name": "BackstageTalks/tbt-data", "private": True, "visibility": "private"}
PUBLISHED = {"tag_name": TAG, "draft": False, "prerelease": True, "immutable": True}


def github(monkeypatch, *replies):
    pending = iter(replies)
    endpoints = []

    def call(command, **kwargs):
        assert command[:2] == ["gh", "api"]
        assert kwargs["capture_output"] and kwargs["timeout"] == 20
        endpoints.append(command[-1])
        reply = next(pending)
        if isinstance(reply, bytes):
            return CompletedProcess(command, 1, b"", reply)
        return CompletedProcess(command, 0, json.dumps(reply).encode(), b"")

    monkeypatch.setattr(gate.subprocess, "run", call)
    return endpoints


def test_private_destination_and_actual_release_need_no_admin_endpoint(monkeypatch):
    calls = github(monkeypatch, PRIVATE, PUBLISHED)
    gate.verify_release(TAG)
    assert calls == ["repos/BackstageTalks/tbt-data", f"repos/BackstageTalks/tbt-data/releases/tags/{TAG}"]


@pytest.mark.parametrize("override", [
    {"private": False}, {"visibility": "public"}, {"full_name": "example/fork"},
])
def test_preflight_halts_before_release_lookup_for_wrong_destination(monkeypatch, override):
    calls = github(monkeypatch, {**PRIVATE, **override})
    with pytest.raises(gate.ArchiveUnavailable, match="destination not verified private"):
        gate.verify_release(TAG)
    assert len(calls) == 1


@pytest.mark.parametrize("override", [
    {"immutable": False}, {"immutable": None}, {"draft": True},
    {"prerelease": False}, {"tag_name": "other"},
])
def test_mutable_or_wrong_release_never_passes(monkeypatch, override):
    github(monkeypatch, PRIVATE, {**PUBLISHED, **override})
    with pytest.raises(gate.ArchiveUnavailable, match="not a published immutable prerelease"):
        gate.verify_release(TAG)


def test_403_names_safe_phase_without_response_or_credentials(monkeypatch):
    github(monkeypatch, b"secret upstream data (HTTP 403)")
    with pytest.raises(gate.ArchiveUnavailable) as err:
        gate.verify_repo()
    assert str(err.value) == "private_repository: GitHub HTTP 403"


def test_invalid_tag_is_not_used_for_gh(monkeypatch):
    calls = github(monkeypatch)
    with pytest.raises(gate.ArchiveUnavailable, match="invalid tag"):
        gate.verify_release("../somewhere")
    assert not calls


def test_workflow_preflight_has_no_provider_key_and_pilot_checks_exact_bytes():
    workflow = (Path(__file__).resolve().parents[1]
                / ".github/workflows/tennisapi-point-totals-pilot.yml").read_text()
    preflight, paid = workflow.split("- name: Verify the private GitHub destination without provider credentials")[1].split(
        "- name: Pin private snapshot and stage only verified NULL values")
    assert "verify_primary_pilot_archive.py" in preflight
    assert "RAPIDAPI_KEY" not in preflight and "inputs.preflight_only == false" in paid
    assert "/immutable-releases" not in workflow
    assert paid.index('--release "$tag"') < paid.index("gh release download")
    assert 'cmp "$root/SHA256SUMS" "$root/readback/SHA256SUMS"' in paid
