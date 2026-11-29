"""A pinned incident repair must not become an automatic publication bypass."""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import reconcile_current_published_offer as repair
from test_audit_current_publication_readonly import DAY, NOW, PRIVATE, inputs
from test_r55_daily_offer_snapshot import publication_for, winner_row


def repair_inputs():
    feed, ledger, snapshot, state = inputs()
    for row in ledger:
        row["scheduled_at"] = f"{DAY}T14:00:00+00:00"
    feed["results"] = [{"event_id": PRIVATE, "raw_result": "retain even if normal sanitizer quarantines"}]
    feed["metadata"] = {"thresholds": {"fixed": 0.73}, "raw_marker": PRIVATE}
    return feed, ledger, snapshot, state


class Remote:
    """In-memory GitHub double. No real connector, token, or remote write runs."""
    def __init__(self, monkeypatch):
        self.feed, self.ledger, self.snapshot, self.state = repair_inputs()
        self.bodies = {name: (json.dumps(value, indent=2) + "\n").encode()
                       for name, value in zip(repair.HASH_KEYS[:3], (self.feed, self.ledger, self.snapshot))}
        self.bodies["comparator.json.gz"] = b"opaque-unrelated-asset"
        self.sequence = 1
        self.ids = {name: n + 10 for n, name in enumerate((*self.bodies, repair.audit.MANIFEST))}
        self.write_count = 0
        self.paths = []
        self.before_write = None
        self.after_write = None
        self.commit_manifest()
        monkeypatch.setattr(repair.audit, "collect_inputs", self.collect)
        remote = self
        class Store:
            def __init__(self, directory):
                self.directory = directory
            def _release_asset_inventory(self):
                return remote.inventory()
            def upload_bundle(self, paths, *, before_upload):
                assert [path.name for path in paths] == ["feed.json"]
                # The real writer downloads the old manifest before its hook.
                (self.directory / repair.audit.MANIFEST).write_bytes(remote.bodies[repair.audit.MANIFEST])
                if remote.before_write:
                    remote.before_write()
                before_upload()
                remote.write_count += 1
                remote.paths.append(paths[0])
                remote.bodies["feed.json"] = paths[0].read_bytes()
                remote.ids["feed.json"] += 100
                remote.commit_manifest()
                if remote.after_write:
                    remote.after_write()
        monkeypatch.setattr(repair, "_store", Store)
        class FixedDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return NOW
        monkeypatch.setattr(repair, "datetime", FixedDatetime)
        def main_ref(*args):
            assert args == ("api", "repos/BackstageTalks/tbt/git/ref/heads/main")
            return json.dumps({"object": {"sha": "a" * 40}})
        monkeypatch.setattr(repair.audit, "gh", main_ref)
        monkeypatch.setenv("GH_TOKEN", "unit-test-token")
        for key, value in {"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "BackstageTalks/tbt",
                           "GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/main",
                           "GITHUB_RUN_ID": "12345", "GITHUB_SHA": "a" * 40,
                           "BLINQ_PUBLICATION_RECONCILE_LOCK": "tbt-production-deploy:12345"}.items():
            monkeypatch.setenv(key, value)

    def commit_manifest(self):
        files = {name: {"sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}
                 for name, body in self.bodies.items() if name != repair.audit.MANIFEST}
        self.bodies[repair.audit.MANIFEST] = json.dumps({"schema": 1, "files": files,
            "generated_at": f"test-generation-{self.sequence}"}, sort_keys=True).encode()
        self.ids[repair.audit.MANIFEST] += 100
        self.sequence += 1

    def inventory(self):
        return {name: {"id": self.ids[name], "name": name, "state": "uploaded", "size": len(body),
                       "digest": "sha256:" + hashlib.sha256(body).hexdigest()}
                for name, body in self.bodies.items()}

    def evidence(self):
        raw = json.dumps(self.state).encode()
        return {"assets": repair.audit._inventory_signature(self.inventory()),
                "telegram_state": {"sha256": hashlib.sha256(raw).hexdigest(),
                                   "git_blob_sha": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()},
                "same_generation": True, "manifest_verified": True}

    def collect(self, repository, directory):
        assert repository == repair.REPOSITORY
        for name in repair.audit.LIMITS:
            (directory / name).write_bytes(self.bodies[name])
        evidence = self.evidence()
        repair.audit.verify_bundle(directory, evidence["assets"])
        return deepcopy(self.state), evidence

    def arguments(self):
        values = repair._hashes(self.evidence())
        arguments = ["--expected-day", DAY, "--expected-late-top-count", "3"]
        for flag, key in zip(("feed", "ledger", "snapshot", "manifest", "state"), repair.HASH_KEYS):
            arguments.extend((f"--expected-{flag}-sha256", values[key]))
        return arguments


def invoke(arguments, capsys):
    code = repair.main(arguments)
    text = capsys.readouterr().out
    assert PRIVATE not in text and "unit-test-token" not in text
    return code, json.loads(text)


def test_dry_run_preserves_raw_results_and_every_unrelated_field(tmp_path, monkeypatch, capsys):
    remote = Remote(monkeypatch)
    original = deepcopy((remote.feed, remote.ledger, remote.snapshot, remote.state))
    raw, proof = repair.prepare_candidate(*original, now=NOW, late_top_count=3, directory=tmp_path)
    candidate = json.loads(raw)
    assert len(candidate["top_daily_picks"]) == 1
    assert candidate["top_daily_picks"] == remote.snapshot["top_daily_picks"]
    assert {key: value for key, value in candidate.items() if key != "top_daily_picks"} == {
        key: value for key, value in remote.feed.items() if key != "top_daily_picks"}
    assert proof["normal_result_sanitizer_rows"] == 1
    assert proof["confirmation_simulation"]["new_predictions"] == 0
    assert proof["confirmation_simulation"]["new_markets"] == 0
    code, report = invoke(remote.arguments(), capsys)
    assert code == 0 and report["status"] == "prepared"
    assert report["candidate_sha256"] == hashlib.sha256(raw).hexdigest()
    assert report["raw_inputs_cleaned"] is True
    assert remote.write_count == 0
    assert (remote.feed, remote.ledger, remote.snapshot, remote.state) == original


def test_apply_rechecks_and_reads_back_then_retry_is_noop(monkeypatch, capsys):
    remote = Remote(monkeypatch)
    original = deepcopy(remote.bodies)
    arguments = remote.arguments()
    _, dry_run = invoke(arguments, capsys)
    apply = arguments + ["--apply", "--expected-candidate-sha256", dry_run["candidate_sha256"]]
    code, report = invoke(apply, capsys)
    assert code == 0 and report["status"] == "verified"
    assert report["ledger_snapshot_state_byte_identical"] is True
    assert report["full_manifest_readback_verified"] is True
    assert remote.write_count == 1
    for name in ("ledger.json", "daily_offer_snapshot.json", "comparator.json.gz"):
        assert remote.bodies[name] == original[name]
    assert all(not path.exists() for path in remote.paths)
    code, retry = invoke(apply, capsys)
    assert code == 0 and retry["status"] == "already_correct"
    assert retry["production_write_attempted"] is False
    assert remote.write_count == 1


@pytest.mark.parametrize("changed", ["feed.json", "ledger.json", "daily_offer_snapshot.json", "telegram_state"])
def test_stale_input_pins_never_write(monkeypatch, capsys, changed):
    remote = Remote(monkeypatch)
    arguments = remote.arguments()
    if changed == "telegram_state":
        remote.state["unrelated_change"] = True
    else:
        remote.bodies[changed] += b" "
        remote.commit_manifest()
    code, report = invoke(arguments, capsys)
    assert code == 2 and report["status"] == "blocked"
    assert report["production_write_attempted"] is False
    assert remote.write_count == 0


def test_retained_unrelated_manifest_corruption_is_rejected_before_writer(monkeypatch, capsys):
    remote = Remote(monkeypatch)
    arguments = remote.arguments()
    remote.bodies["comparator.json.gz"] = b"changed-without-manifest-commit"
    code, report = invoke(arguments, capsys)
    assert code == 2 and report["error_code"] == "retained_asset_digest_mismatch"
    assert remote.write_count == 0


@pytest.mark.parametrize("race", ["before", "after"])
def test_state_race_stops_without_retry_or_stale_rollback(monkeypatch, capsys, race):
    remote = Remote(monkeypatch)
    arguments = remote.arguments()
    _, dry_run = invoke(arguments, capsys)
    def change_state():
        remote.state["concurrent_change"] = True
    setattr(remote, race + "_write", change_state)
    code, report = invoke(arguments + ["--apply", "--expected-candidate-sha256", dry_run["candidate_sha256"]], capsys)
    if race == "before":
        assert code == 2 and report["status"] == "blocked"
        assert report["production_write_attempted"] is False and remote.write_count == 0
    else:
        assert code == 3 and report["status"] == "persisted_unverified"
        assert report["production_write_attempted"] is True and remote.write_count == 1
    assert report["raw_inputs_cleaned"] is True


@pytest.mark.parametrize("condition", ["missing_candidate_pin", "wrong_candidate_pin", "no_lock", "wrong_run", "pr_context", "day_changed", "stale_main"])
def test_apply_is_explicitly_scoped_and_pinned(monkeypatch, capsys, condition):
    remote = Remote(monkeypatch)
    arguments = remote.arguments()
    _, dry_run = invoke(arguments, capsys)
    apply = arguments + ["--apply"]
    if condition != "missing_candidate_pin":
        apply += ["--expected-candidate-sha256", "0" * 64 if condition == "wrong_candidate_pin" else dry_run["candidate_sha256"]]
    if condition == "no_lock":
        monkeypatch.delenv("BLINQ_PUBLICATION_RECONCILE_LOCK")
    elif condition == "wrong_run":
        monkeypatch.setenv("GITHUB_RUN_ID", "54321")
    elif condition == "pr_context":
        monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    elif condition == "day_changed":
        apply[apply.index("--expected-day") + 1] = "2026-11-30"
    elif condition == "stale_main":
        monkeypatch.setattr(repair.audit, "gh", lambda *args: json.dumps({"object": {"sha": "b" * 40}}))
    code, report = invoke(apply, capsys)
    assert code == 2 and report["production_write_attempted"] is False
    assert remote.write_count == 0


def test_noncurrent_rows_are_preserved_but_new_issuance_blocks_reconciliation(monkeypatch, capsys):
    remote = Remote(monkeypatch)
    future = winner_row("private-future", "2026-11-30T14:00:00+00:00",
                        selection=PRIVATE, odds=1.70, day="2026-11-30")
    remote.feed["top_daily_picks"].append(future)
    remote.ledger.append({"event_id": future["event_id"], "scheduled_at": future["scheduled_at"],
                          "market_publications": [publication_for(future, "top_daily", issued=False)]})
    for name, value in (("feed.json", remote.feed), ("ledger.json", remote.ledger)):
        remote.bodies[name] = json.dumps(value).encode()
    remote.commit_manifest()
    code, report = invoke(remote.arguments(), capsys)
    assert code == 2 and report["error_code"] == "normal_deploy_would_issue_new_contracts"
    assert report["proof"]["candidate"]["counts"]["top_daily_picks"]["rows"] == 2
    assert report["proof"]["confirmation_simulation"]["new_markets"] == 1
    assert remote.write_count == 0


def test_new_upcoming_prediction_is_detected_without_ledger_mutation(monkeypatch):
    remote = Remote(monkeypatch)
    candidate = deepcopy(remote.feed)
    candidate["top_daily_picks"] = deepcopy(remote.snapshot["top_daily_picks"])
    row = deepcopy(candidate["top_daily_picks"][0])
    row.update(event_id="unissued-upcoming", winner_id=row["player1"]["id"], model_version="test-model")
    candidate["upcoming"] = [row]
    ledger = remote.ledger + [deepcopy(row)]
    original = deepcopy(ledger)
    simulation = repair.simulate_confirmation(candidate, ledger, remote.state, NOW)
    assert simulation["new_predictions"] == 1 and simulation["new_markets"] == 0
    assert ledger == original
