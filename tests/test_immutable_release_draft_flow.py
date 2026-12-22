"""tbt-data locks releases on publication: upload to a draft, publish last."""
import hashlib
import json
from pathlib import Path

import pytest
import guarded_candidate_backup as backup
import release_store

ROOT = Path(__file__).resolve().parents[1]


def _digest(data):
    return hashlib.sha256(data).hexdigest()


class FakeGitHub:
    """Behaves like a repository with immutable releases switched on."""

    def __init__(self, *, fail_edit=()):
        self.draft, self.assets, self.edits, self.fail_edit = True, {}, 0, list(fail_edit)

    def run(self, *args):
        action = args[:3]
        if action == ("gh", "release", "view"):
            return json.dumps({"isDraft": self.draft, "assets": [
                {"name": n, "size": len(b), "digest": "sha256:" + _digest(b)}
                for n, b in self.assets.items()]})
        if action == ("gh", "release", "upload"):
            if not self.draft:
                raise RuntimeError("HTTP 422: Cannot upload assets to an immutable release.")
            for path in args[4:-2]:
                self.assets[Path(path).name] = Path(path).read_bytes()
            return ""
        assert action == ("gh", "release", "edit") and "--draft=false" in args
        self.edits += 1
        mode = self.fail_edit.pop(0) if self.fail_edit else None
        if mode != "before":
            self.draft = False
        if mode:
            raise RuntimeError("HTTP 502 while publishing")
        return ""


@pytest.fixture
def github(monkeypatch):
    def install(**kwargs):
        fake = FakeGitHub(**kwargs)
        monkeypatch.setattr(backup, "run", fake.run)
        monkeypatch.setattr(backup.time, "sleep", lambda _: None)
        return fake
    return install


def _stage(tmp_path):
    (tmp_path / "a.parquet").write_bytes(b"alpha")
    (tmp_path / backup.ASSET_MANIFEST).write_text("{}")
    rows = [{"asset": "a.parquet", "bytes": 5, "sha256": _digest(b"alpha")}]
    return rows, {"a.parquet": _digest(b"alpha"), backup.ASSET_MANIFEST: _digest(b"{}")}


def test_backup_is_uploaded_as_draft_then_locked(tmp_path, github):
    fake = github()
    rows, expected = _stage(tmp_path)
    backup.upload_immutable_backup("run-1", rows, tmp_path)
    assert fake.draft is True
    backup.publish_verified_draft("run-1", expected)
    assert fake.draft is False and fake.edits == 1
    with pytest.raises(RuntimeError, match="immutable release"):
        backup.run("gh", "release", "upload", "run-1", str(tmp_path / "a.parquet"), "-R", backup.REPO)


@pytest.mark.parametrize("failure, edits", [("before", 2), ("after", 1)])
def test_uncertain_publication_is_reread_before_retry(tmp_path, github, failure, edits):
    fake = github(fail_edit=[failure])
    rows, expected = _stage(tmp_path)
    backup.upload_immutable_backup("run-1", rows, tmp_path)
    backup.publish_verified_draft("run-1", expected)
    assert fake.draft is False and fake.edits == edits


def test_wrong_missing_or_empty_content_is_never_published(tmp_path, github):
    fake = github()
    rows, expected = _stage(tmp_path)
    backup.upload_immutable_backup("run-1", rows, tmp_path)
    for bad in ({**expected, "a.parquet": "0" * 64}, {**expected, "extra": "0" * 64}):
        with pytest.raises(ValueError, match="differ"):
            backup.publish_verified_draft("run-1", bad)
    with pytest.raises(RuntimeError, match="empty"):
        backup.publish_verified_draft("run-1", {})
    assert fake.draft is True and fake.edits == 0


def test_reserved_candidate_draft_never_creates_a_second_release(tmp_path, monkeypatch):
    calls, state = [], {"isDraft": True}

    def fake_gh(*args):
        calls.append(args)
        return json.dumps({"visibility": "PRIVATE"} if args[0] == "repo" else state)
    monkeypatch.setattr(release_store, "gh", fake_gh)
    monkeypatch.setattr(release_store, "_run_gh", lambda *a, **k: pytest.fail("tag lookup hides drafts"))
    release_store.ReleaseStore("BackstageTalks/tbt-data", "candidate-1", tmp_path / "m", draft=True)
    assert not any("create" in call for call in calls)
    state["isDraft"] = False
    with pytest.raises(RuntimeError, match="already published"):
        release_store.ReleaseStore("BackstageTalks/tbt-data", "candidate-1", tmp_path / "m", draft=True)


def test_training_reserves_drafts_and_publishes_the_model_after_upload():
    source = (ROOT / "scripts/guarded_candidate_backup.py").read_text(encoding="utf-8")
    assert source.count('"release", "create"') == source.count('"--draft", "--latest=false"') == 2
    pipeline = (ROOT / "scripts/pipeline.py").read_text(encoding="utf-8")
    assert "draft=True)" in pipeline
    assert pipeline.index("candidate.upload_bundle(candidate_files)") < pipeline.index("publish_verified_draft(training_certificate")
