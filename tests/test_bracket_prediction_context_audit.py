from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from scripts import audit_bracket_prediction_context as audit

NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)


def fixture():
    return {
        "event_id": "987654321", "scheduled_at": "2026-11-30T12:00:00Z",
        "player1": {"id": "12345", "name": "PRIVATE PLAYER ONE"},
        "player2": {"id": "67890", "name": "PRIVATE PLAYER TWO"},
        "tour": "ATP", "surface": "hard", "best_of": 3,
        "best_of_source": "inferred_atp_standard", "competition": "ATP",
        "tournament": "PRIVATE TOURNAMENT", "tournament_logo_id": "999999",
        "round": "Final", "PRIVATE FIELD": "PRIVATE VALUE",
    }


def event():
    return {
        "id": 987654321, "homeTeam": {"id": 12345, "name": "PRIVATE PLAYER ONE"},
        "awayTeam": {"id": 67890, "name": "PRIVATE PLAYER TWO"},
        "groundType": "Hardcourt outdoor", "bestOf": 3,
        "tournament": {"name": "PRIVATE TOURNAMENT", "category": {"name": "ATP"},
                       "uniqueTournament": {"id": 999999}},
        "season": {"id": 777777},
    }


def test_normalized_rows_do_not_fabricate_provider_context_and_output_is_private():
    source = {"upcoming": [fixture()]}
    before = deepcopy(source)
    report = audit.aggregate_context(source, now=NOW)
    assert source == before
    assert report["upcoming_count"] == 1
    assert report["strict_provider_context"] == {"raw_provider_event_unavailable": 1}
    assert report["normalized_context"]["complete_reproducible_inference"] == 1
    assert report["identity"]["event_and_pair_valid"] == 1
    assert report["identity"]["tournament_logo_id_native"] == 1
    assert report["fixture_key_counts"]["best_of_source"] == 1
    assert report["categories_known_only"] == {"atp": 1}
    text = json.dumps(report)
    for private in ("PRIVATE", "987654321", "12345", "67890", "999999", "777777"):
        assert private not in text


def test_real_raw_context_uses_strict_check_and_reports_only_rejection_dimensions():
    good = fixture()
    good["provider_payload"] = event()
    missing = deepcopy(good)
    missing["provider_payload"].pop("bestOf")
    missing["provider_payload"]["_tbt_match_format"] = {
        "status": "inferred", "best_of": 3, "source": "inferred_atp_standard",
    }
    report = audit.aggregate_context({"upcoming": [good, missing]}, now=NOW)
    strict = report["strict_provider_context"]
    assert strict["pass"] == 1 and strict["rejected"] == 1
    assert strict["missing_explicit_best_of"] == 1
    assert report["rows"]["raw_explicit_best_of"] == 1
    assert report["match_format_markers"]["raw_provider:source:inferred_atp_standard"] == 1
    assert report["identity"]["raw_and_fixture_event_match"] == 2
    assert report["identity"]["raw_and_fixture_pair_match"] == 2


@pytest.mark.parametrize("source,expected", [
    (None, "malformed_feed"), ([], "malformed_feed"), ({}, "missing_upcoming"),
    ({"upcoming": {}}, "malformed_upcoming"),
])
def test_missing_or_malformed_root_is_explicit(source, expected):
    assert audit.aggregate_context(source, now=NOW) == {"status": expected, "upcoming_count": 0}


def test_malformed_and_nested_rows_are_counted_without_leaking_unknown_values():
    nested = fixture()
    nested.update({"tour": "PRIVATE", "best_of_source": "PRIVATE", "competition": "PRIVATE",
                   "best_of": True, "player2": [], "tournament_logo_id": "PRIVATE",
                   "_tbt_match_format": {"status": "PRIVATE", "source": "PRIVATE", "best_of": "PRIVATE"},
                   "provider_payload": {"tournament": "PRIVATE", "homeTeam": []}})
    report = audit.aggregate_context({"upcoming": [None, "PRIVATE", {"fixture": nested}, {"fixture": []}]}, now=NOW)
    assert report["upcoming_count"] == 4
    assert report["rows"]["malformed_rows"] == 2
    assert report["rows"]["wrapped_fixture"] == 1
    assert report["rows"]["malformed_fixture"] == 1
    assert report["strict_provider_context"]["malformed_provider_context"] == 1
    assert report["identity"]["pair_missing_or_invalid"] == 2
    assert "PRIVATE" not in json.dumps(report)


@pytest.mark.parametrize("source,best_of,key", [
    ("provider_payload", 3, "complete_provider_format"),
    ("inferred_wta_standard", 3, "inferred_provenance_mismatch"),
    ("unknown", 3, "complete_values_without_accepted_source"),
    (None, 3, "complete_values_without_accepted_source"),
    ("provider_payload", "3", "incomplete_values"),
])
def test_normalized_source_does_not_mask_invalid_provenance(source, best_of, key):
    row = fixture()
    row.update({"best_of_source": source, "best_of": best_of})
    result = audit.aggregate_context({"upcoming": [row]}, now=NOW)
    assert result["normalized_context"][key] == 1


def test_unsupported_doubles_format_is_counted():
    row = fixture()
    row["tournament"] = "Offline Doubles"
    result = audit.aggregate_context({"upcoming": [row]}, now=NOW)
    assert result["normalized_context"]["unsupported_or_unknown_format"] == 1
    assert result["normalized_context"]["inferred_provenance_mismatch"] == 1


def fake_release(tmp_path, *, corrupt=False):
    data = json.dumps({"upcoming": [fixture()]}).encode()
    digest = hashlib.sha256(data).hexdigest()
    manifest = json.dumps({"files": {audit.FEED: {"sha256": digest}}}).encode()
    commands = []

    def runner(command, **kwargs):
        commands.append(command)
        assert command[:2] == ["gh", "release"]
        assert command[2] in {"view", "download"}
        assert kwargs == {"check": True, "capture_output": True, "text": True, "timeout": 35}
        if command[2] == "view":
            return SimpleNamespace(stdout=json.dumps({"assets": [{"name": audit.FEED}, {"name": audit.MANIFEST}]}))
        assert command[command.index("--repo") + 1] == audit.REPOSITORY
        name = command[command.index("--pattern") + 1]
        assert name in {audit.FEED, audit.MANIFEST}
        content = manifest if name == audit.MANIFEST else (b"corrupt" if corrupt else data)
        (Path(command[command.index("--dir") + 1]) / name).write_bytes(content)
        return SimpleNamespace(stdout="")

    return data, digest, commands, runner


def test_downloads_only_required_assets_and_checks_canonical_sha(tmp_path):
    data, digest, commands, runner = fake_release(tmp_path)
    feed, evidence = audit.verified_release_feed(tmp_path, runner=runner)
    assert feed == json.loads(data)
    assert evidence["feed_sha256"] == digest
    assert evidence["reused_verified_cache"] is False
    assert [cmd[2] for cmd in commands] == ["view", "download", "download"]


def test_checksum_verified_cached_feed_avoids_repeat_download(tmp_path):
    data, _, commands, runner = fake_release(tmp_path)
    (tmp_path / audit.FEED).write_bytes(data)
    _, evidence = audit.verified_release_feed(tmp_path, runner=runner)
    assert evidence["reused_verified_cache"] is True
    assert [cmd[2] for cmd in commands] == ["view", "download"]
    assert commands[1][commands[1].index("--pattern") + 1] == audit.MANIFEST


def test_mismatching_release_feed_fails_closed(tmp_path):
    _, _, _, runner = fake_release(tmp_path, corrupt=True)
    with pytest.raises(ValueError, match="checksum mismatch"):
        audit.verified_release_feed(tmp_path, runner=runner)


def test_missing_release_never_falls_back_to_create(tmp_path):
    commands = []

    def runner(command, **kwargs):
        commands.append(command)
        raise subprocess.CalledProcessError(1, command, stderr="PRIVATE 404")

    with pytest.raises(subprocess.CalledProcessError):
        audit.verified_release_feed(tmp_path, runner=runner)
    assert len(commands) == 1 and commands[0][2] == "view"


def test_cli_errors_log_class_only(monkeypatch, capsys):
    def failure(*args, **kwargs):
        raise RuntimeError("PRIVATE PLAYER 987654321")

    monkeypatch.setattr(audit, "verified_release_feed", failure)
    assert audit.main([]) == 1
    report = json.loads(capsys.readouterr().out.split(" ", 1)[1])
    assert report == {"status": "error", "error_type": "RuntimeError"}
