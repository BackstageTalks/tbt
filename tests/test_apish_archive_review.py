import gzip
import json

import pytest

from apish_archive_review import _git_sha, read_pages


def fixture(tmp_path, body=b'{"account":"ash:B","responses":{"history/wta/1/0":{}}}'):
    name = "2026-12-25-123-ash-B-01.json.gz"
    page = tmp_path / name
    page.write_bytes(gzip.compress(body))
    (tmp_path / "2026-12-25-123-ash-M-01.json.gz").write_bytes(b"not history")
    sha = _git_sha("blob", page.read_bytes())
    entries = []
    parts = ["research", "tennis-jobs", "pages", name]
    while parts:
        mode, kind = ("100644", "blob") if not entries else ("040000", "tree")
        entries.append(dict(path="/".join(parts), sha=sha, mode=mode, type=kind))
        record = f"{mode.lstrip('0')} {parts.pop()}\0".encode() + bytes.fromhex(sha)
        sha = _git_sha("tree", record)
    tree = tmp_path / "listing.json"
    tree.write_text(json.dumps(dict(sha=sha, tree=entries, truncated=False)))
    return tree, page, sha


def test_history_page_pin_and_completeness(tmp_path):
    tree, page, sha = fixture(tmp_path)
    assert read_pages(tree, tmp_path, sha) == [
        dict(account="ash:B", responses={"history/wta/1/0": {}}, _archive_run="123")
    ]
    with pytest.raises(ValueError):
        read_pages(tree, tmp_path, "1" * 40)
    page.write_bytes(b"changed")
    with pytest.raises(ValueError, match="integrity"):
        read_pages(tree, tmp_path, sha)
    page.unlink()
    with pytest.raises(ValueError, match="Incomplete"):
        read_pages(tree, tmp_path, sha)


def test_manifest_cannot_omit_or_substitute_entries(tmp_path):
    tree, _, sha = fixture(tmp_path)
    listing = json.loads(tree.read_text())
    for entries in (listing["tree"][1:], [dict(listing["tree"][0], sha="0"*40), *listing["tree"][1:]]):
        tree.write_text(json.dumps(dict(listing, tree=entries)))
        with pytest.raises(ValueError, match="integrity"):
            read_pages(tree, tmp_path, sha)
    tree.write_text(json.dumps(dict(listing, truncated=True)))
    with pytest.raises(ValueError, match="truncated"):
        read_pages(tree, tmp_path, sha)


@pytest.mark.parametrize("body", [
    b'{"account":"ash:main","responses":{}}',
    b'{"account":"ash:B","responses":{"history/atp/1/0":{}}}',
    b'{"account":"ash:B","responses":{},"responses":{}}',
])
def test_bad_account_tour_duplicate_key(tmp_path, body):
    tree, _, sha = fixture(tmp_path, body)
    with pytest.raises(ValueError):
        read_pages(tree, tmp_path, sha)
