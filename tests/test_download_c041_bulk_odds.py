import gzip
import io
from pathlib import Path
import stat
from zipfile import ZipFile, ZipInfo

import pytest

from scripts import download_c041_bulk_odds as runner
from archive_c041_bulk_odds import (
    ARCHIVE_NAME, RELEASES_PATH, SUMS_NAME, TAG, TARGET_PREFIX, TARGET_REPO,
    TARGET_REPO_ID, RELEASE_BODY, ArchiveError, sha256,
)


def make_zip(entries):
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        for name, body in entries:
            archive.writestr(name, body)
    return data.getvalue()


class FakeGitHub:
    def __init__(self, zipped, monkeypatch):
        self.zipped = zipped
        self.sums = f"{sha256(zipped)}  {ARCHIVE_NAME}\n".encode()
        self.private = True
        self.wrong_asset = False
        self.requests = []
        self.original = self.specs()
        monkeypatch.setattr(runner, "asset_specs", lambda: self.original)
        monkeypatch.setattr(runner, "expected_sums", lambda: self.sums)
        # Shared inventory also checks the fixed metadata (synthetic fixture only).
        import archive_c041_bulk_odds as shared
        monkeypatch.setattr(shared, "asset_specs", lambda: self.original)

    def specs(self):
        return {name: (len(data), sha256(data)) for name, data in
                [(ARCHIVE_NAME, self.zipped), (SUMS_NAME, self.sums)]}

    def json(self, path):
        self.requests.append(path)
        if path == TARGET_PREFIX:
            return dict(id=TARGET_REPO_ID, full_name=TARGET_REPO, private=self.private,
                        visibility="private" if self.private else "public")
        if path == f"{RELEASES_PATH}/{runner.RELEASE_ID}":
            return dict(id=runner.RELEASE_ID, tag_name=TAG, draft=True,
                        prerelease=True, body=RELEASE_BODY)
        assert path == f"{RELEASES_PATH}/{runner.RELEASE_ID}/assets?per_page=100"
        return [dict(id=ident + int(self.wrong_asset), name=name, state="uploaded",
                     size=self.original[name][0], digest="sha256:" + self.original[name][1])
                for name, ident in runner.ASSET_IDS.items()]

    def download(self, path, limit):
        self.requests.append(path)
        payload = {f"{RELEASES_PATH}/assets/{runner.ASSET_IDS[SUMS_NAME]}": self.sums,
                   f"{RELEASES_PATH}/assets/{runner.ASSET_IDS[ARCHIVE_NAME]}": self.zipped}[path]
        assert limit in {spec[0] for spec in self.original.values()}
        return payload


def test_exact_id_download_and_atomic_layout(tmp_path, monkeypatch):
    daily = gzip.compress(b'{"odds":{}}')
    client = FakeGitHub(make_zip([("2026-01-01.json.gz", daily), ("_report.json", b"{}")]), monkeypatch)
    out = tmp_path / "bulk-odds-src"
    assert runner.extract_verified_zip(runner.read_verified_zip(client), out) == 1
    assert (out / "2026-01-01.json.gz").read_bytes() == daily
    assert (out / "_report.json").read_bytes() == b"{}"
    assert client.requests == [
        TARGET_PREFIX,
        f"{RELEASES_PATH}/{runner.RELEASE_ID}",
        f"{RELEASES_PATH}/{runner.RELEASE_ID}/assets?per_page=100",
        f"{RELEASES_PATH}/assets/{runner.ASSET_IDS[SUMS_NAME]}",
        f"{RELEASES_PATH}/assets/{runner.ASSET_IDS[ARCHIVE_NAME]}",
    ]


@pytest.mark.parametrize("kind", ["zip", "sums", "public", "wrong_id"])
def test_bad_provenance_never_materializes(kind, monkeypatch):
    client = FakeGitHub(b"example", monkeypatch)
    if kind == "zip":
        client.zipped = b"corrupt"
    elif kind == "sums":
        client.sums = b"!" + client.sums[1:]
    elif kind == "public":
        client.private = False
    else:
        client.wrong_asset = True
    with pytest.raises(ArchiveError):
        runner.read_verified_zip(client)


@pytest.mark.parametrize("name", ["../unsafe.json.gz", "/escape.json.gz", "nested/x.json.gz",
                                  "unexpected.txt", "foo/", "_report.json"])
def test_unsafe_unexpected_or_empty_layout_leaves_no_output(tmp_path, name):
    out = tmp_path / "bulk-odds-src"
    with pytest.raises(ArchiveError):
        runner.extract_verified_zip(make_zip([(name, b"example")]), out)
    assert not out.exists()


def test_symlink_member_rejected(tmp_path):
    link = ZipInfo("2026-01-01.json.gz")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(ArchiveError):
        runner.extract_verified_zip(make_zip([(link, b"/etc/passwd")]), tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_expanded_size_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "MAX_EXPANDED_BYTES", 1)
    with pytest.raises(ArchiveError):
        runner.extract_verified_zip(make_zip([("2026-01-01.json.gz", b"12")]), tmp_path / "out")


def test_public_workflow_is_read_only_for_pr_and_never_uses_public_archive():
    workflow = (Path(__file__).parents[1] / ".github/workflows/cdb-bulk-odds-import.yml").read_text()
    assert "actions/download-artifact" not in workflow
    assert "actions/upload-artifact" not in workflow
    assert "python scripts/download_c041_bulk_odds.py --out .cache/bulk-odds-src" in workflow
    assert 'if [[ "$GITHUB_EVENT_NAME" != "push" ]]; then\n            mode=dry-run' in workflow
    assert 'counts.get("staged_matches") == 0' in workflow
    assert 'counts.get("new_stat_values") == 0' in workflow
    assert 'report["changed_years"] == []' in workflow
