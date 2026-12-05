"""C-041 with synthetic payloads and an in-memory GitHub API double; no network."""

from copy import deepcopy
from io import BytesIO
from pathlib import Path
import urllib.error

import pytest
import yaml

import archive_c041_bulk_odds as runner


@pytest.fixture
def synthetic(monkeypatch):
    zipped = b"PK\x03\x04synthetic-fixture-not-a-production-archive"
    monkeypatch.setattr(runner, "ZIP_SIZE", len(zipped))
    monkeypatch.setattr(runner, "ZIP_SHA256", runner.sha256(zipped))
    return zipped


class Source:
    def __init__(self, data):
        self.data = data
        self.calls = []
        self.meta = {
            "id": runner.ARTIFACT_ID, "workflow_run": {"id": runner.SOURCE_RUN_ID},
            "name": runner.SOURCE_NAME, "expired": False, "size_in_bytes": runner.ZIP_SIZE,
            "digest": "sha256:" + runner.ZIP_SHA256,
        }

    def json(self, path):
        self.calls.append(("json", path))
        assert path == runner.SOURCE_PREFIX
        return deepcopy(self.meta)

    def download(self, path, size):
        self.calls.append(("download", path))
        assert path == runner.SOURCE_PREFIX + "/zip"
        assert size == runner.ZIP_SIZE
        return self.data


class Target:
    def __init__(self):
        self.repo = {"id": runner.TARGET_REPO_ID, "full_name": runner.TARGET_REPO,
                     "private": True, "visibility": "private"}
        self.releases = []
        self.assets = {}
        self.reads = []
        self.writes = []
        self.corrupt_readback = None
        self.publish_after_create = False

    def json(self, path, payload=None):
        if path == runner.TARGET_PREFIX:
            assert payload is None
            return deepcopy(self.repo)
        if path.startswith(runner.RELEASES_PATH + "?"):
            assert payload is None
            return deepcopy(self.releases)
        if path == runner.RELEASES_PATH:
            assert payload == {"tag_name": runner.TAG, "target_commitish": "main", "name": runner.TAG,
                               "body": runner.RELEASE_BODY, "draft": True, "prerelease": True}
            self.writes.append(("create", runner.TAG))
            release = {**payload, "id": 789}
            self.releases.append({**release, "draft": not self.publish_after_create})
            return release
        if path == runner.RELEASES_PATH + "/789":
            assert payload is None
            return deepcopy(self.releases[0])
        if path == runner.RELEASES_PATH + "/789/assets?per_page=100":
            assert payload is None
            return [deepcopy(meta) for meta, _ in self.assets.values()]
        raise AssertionError(path)

    def upload(self, release_id, name, data):
        assert release_id == 789
        assert name not in self.assets  # API never clobbers.
        self.writes.append(("upload", name))
        meta = {"id": 90 + len(self.assets), "name": name, "state": "uploaded",
                "size": len(data), "digest": "sha256:" + runner.sha256(data)}
        self.assets[name] = (deepcopy(meta), data)
        return meta

    def download(self, path, size):
        ident = int(path.removeprefix(runner.RELEASES_PATH + "/assets/"))
        name, data = next((name, body) for name, (meta, body) in self.assets.items() if meta["id"] == ident)
        assert size == len(data)
        self.reads.append(name)
        return data if name != self.corrupt_readback else b"x" * len(data)


def test_archive_creates_unpublished_draft_and_reads_both_identical_assets(synthetic, capsys):
    source, target = Source(synthetic), Target()

    assert runner.archive(source, target) == 789

    assert target.writes == [("create", runner.TAG), ("upload", runner.ARCHIVE_NAME), ("upload", runner.SUMS_NAME)]
    assert target.releases[0]["draft"] is target.releases[0]["prerelease"] is True
    assert target.assets[runner.ARCHIVE_NAME][1] == synthetic
    assert target.assets[runner.SUMS_NAME][1] == runner.expected_sums()
    assert target.reads == [runner.ARCHIVE_NAME, runner.SUMS_NAME]
    assert capsys.readouterr() == ("", "")


def test_existing_verified_archive_is_idempotent_without_source_lookup(synthetic):
    target = Target()
    runner.archive(Source(synthetic), target)
    source = Source(b"unavailable")
    target.writes.clear()
    target.reads.clear()

    assert runner.archive(source, target) == 789
    assert target.writes == source.calls == []
    assert target.reads == [runner.ARCHIVE_NAME, runner.SUMS_NAME]


def test_resume_partial_draft_reads_zip_and_only_adds_missing_manifest(synthetic):
    target = Target()
    runner.archive(Source(synthetic), target)
    del target.assets[runner.SUMS_NAME]
    target.writes.clear()
    target.reads.clear()
    source = Source(b"unavailable")

    assert runner.archive(source, target) == 789
    assert target.writes == [("upload", runner.SUMS_NAME)]
    assert source.calls == []
    assert target.reads == [runner.ARCHIVE_NAME, runner.ARCHIVE_NAME, runner.SUMS_NAME]


@pytest.mark.parametrize("change", [{"private": False}, {"visibility": "internal"}, {"id": 1},
                                    {"full_name": "BackstageTalks/not-the-intended-repository"}])
def test_not_exact_private_destination_stops_before_source_access(synthetic, change):
    source, target = Source(synthetic), Target()
    target.repo.update(change)
    with pytest.raises(runner.ArchiveError, match="expected private repository"):
        runner.archive(source, target)
    assert source.calls == target.writes == []


@pytest.mark.parametrize("change", [{"digest": "sha256:wrong"}, {"size_in_bytes": 1}, {"expired": True},
                                    {"workflow_run": {"id": 400}}, {"id": 123}])
def test_untrusted_source_metadata_blocks_all_destination_writes(synthetic, change):
    source, target = Source(synthetic), Target()
    source.meta.update(change)
    with pytest.raises(runner.ArchiveError, match="Source artifact identity"):
        runner.archive(source, target)
    assert not target.writes


def test_source_raw_digest_mismatch_blocks_all_destination_writes(synthetic):
    source, target = Source(b"X" * len(synthetic)), Target()
    with pytest.raises(runner.ArchiveError, match="Source ZIP bytes"):
        runner.archive(source, target)
    assert not target.writes


@pytest.mark.parametrize("name", [runner.ARCHIVE_NAME, runner.SUMS_NAME])
def test_remote_readback_mismatch_is_not_success(synthetic, name):
    source, target = Source(synthetic), Target()
    target.corrupt_readback = name
    with pytest.raises(runner.ArchiveError, match="Private asset readback differs"):
        runner.archive(source, target)
    existing = target.writes.copy()
    # A bad archive cannot be replaced by another attempt.
    with pytest.raises(runner.ArchiveError, match="Private asset readback differs"):
        runner.archive(source, target)
    assert target.writes == existing


@pytest.mark.parametrize("state", [False, "duplicate"])
def test_non_draft_or_duplicate_tag_never_receives_binary(synthetic, state):
    source, target = Source(synthetic), Target()
    row = {"id": 789, "tag_name": runner.TAG, "draft": state is not False,
           "prerelease": True, "body": runner.RELEASE_BODY}
    target.releases = [row] if state is False else [row, {**row, "id": 790}]
    with pytest.raises(runner.ArchiveError, match="unsafe|Duplicate"):
        runner.archive(source, target)
    assert not target.writes


def test_release_that_becomes_published_after_create_rejects_all_uploads(synthetic):
    source, target = Source(synthetic), Target()
    target.publish_after_create = True
    with pytest.raises(runner.ArchiveError, match="unsafe"):
        runner.archive(source, target)
    assert target.writes == [("create", runner.TAG)]


class FakeOpener:
    def __init__(self, redirect):
        self.calls = []
        self.redirect = redirect

    def open(self, request, timeout):
        self.calls.append((request, timeout))
        if len(self.calls) == 1:
            raise urllib.error.HTTPError(request.full_url, 302, "", {"Location": self.redirect}, BytesIO())
        result = BytesIO(b"payload")
        result.status = 200
        return result


def test_binary_redirect_never_forwards_authentication():
    opener = FakeOpener("https://release-assets.githubusercontent.com/object?sig=fake")
    client = runner.GitHub("fake-token-value", opener=opener)

    assert client.download("/asset", 7) == b"payload"
    first, second = [request for request, _ in opener.calls]
    assert first.get_header("Authorization") == "Bearer fake-token-value"
    assert second.get_header("Authorization") is None


@pytest.mark.parametrize("url", ["http://release-assets.githubusercontent.com/x",
                                 "https://githubusercontent.com.attacker.invalid/a",
                                 "https://someone@release-assets.githubusercontent.com/x",
                                 "https://release-assets.githubusercontent.com:8888/x"])
def test_untrusted_redirect_is_rejected_without_fetch(url):
    opener = FakeOpener(url)
    with pytest.raises(runner.ArchiveError, match="redirect not allowed"):
        runner.GitHub("fake-token-value", opener=opener).download("/asset", 7)
    assert len(opener.calls) == 1


def test_non_manual_main_attempt_cannot_instantiate_api(monkeypatch):
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setenv("GITHUB_REPOSITORY", runner.SOURCE_REPO)
    monkeypatch.setattr(runner, "GitHub", lambda *args: pytest.fail("Credentials accessed"))
    with pytest.raises(SystemExit, match="manual workflow run"):
        runner.main()


def test_workflow_does_not_expose_a_public_upload_or_auto_trigger():
    path = Path(__file__).resolve().parents[1] / ".github/workflows/c041-private-bulk-odds-archive.yml"
    body = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert set(body["on"]) == {"workflow_dispatch"}
    assert body["permissions"] == {}
    job = body["jobs"]["archive"]
    assert job["permissions"] == {"actions": "read", "contents": "read"}
    assert "github.ref == 'refs/heads/main'" in job["if"]
    assert "github.repository == 'BackstageTalks/tbt'" in job["if"]
    assert all("upload-artifact" not in step.get("uses", "") for step in job["steps"])
    assert job["steps"][0]["with"]["persist-credentials"] == "false"
