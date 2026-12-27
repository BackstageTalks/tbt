"""Read a pinned private API.SH history archive offline, without a provider or GitHub client."""
import gzip
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from cdb_matchstat_batch import unique_object

HISTORY = re.compile(r"-ash-(main|B)-[0-9]+[.]json[.]gz$")


def _git_sha(kind, content):
    return hashlib.sha1(f"{kind} {len(content)}\0".encode() + content).hexdigest()


def _entries(tree, tree_sha):
    listing = json.loads(tree.read_bytes(), object_pairs_hook=unique_object)
    if (not re.fullmatch("[0-9a-f]{40}", tree_sha) or not re.fullmatch("[0-9a-f]{40}", listing.get("sha", ""))
            or listing.get("truncated") is not False):
        raise ValueError("Wrong or truncated archive tree")
    directories = defaultdict(dict)
    for entry in listing["tree"]:
        directory, _, name = entry["path"].rpartition("/")
        if not name or name in directories[directory]:
            raise ValueError("Invalid or duplicate archive path")
        directories[directory][name] = entry

    # Authenticate the entire directory listing at every step. The JSON root
    # label alone would not detect omitted files or substituted blob IDs.
    directory = ""
    for part in ("research", "tennis-jobs", "pages", None):
        entries = directories[directory]
        records = []
        for name, entry in entries.items():
            mode = entry["mode"].lstrip("0")
            key = name.encode() + (b"/" if mode == "40000" else b"")
            record = f"{mode} {name}\0".encode() + bytes.fromhex(entry["sha"])
            records.append((key, record))
        if _git_sha("tree", b"".join(record for _, record in sorted(records))) != tree_sha:
            raise ValueError("Archive directory integrity mismatch")
        if part is None:
            return entries
        child = entries.get(part)
        if not child or child["mode"] != "040000" or child["type"] != "tree":
            raise ValueError("Missing archive directory")
        directory, tree_sha = child["path"], child["sha"]


def read_pages(tree: Path, pages: Path, tree_sha: str) -> list[dict]:
    """Pin the reconstructed Git tree ID, as GitHub may label a listing with the commit ID."""
    entries = _entries(tree, tree_sha)
    expected = {name for name in entries if HISTORY.search(name)}
    if not expected or expected != {p.name for p in pages.iterdir() if HISTORY.search(p.name)}:
        raise ValueError("Incomplete or unexpected history page set")
    result = []
    for name in sorted(expected):
        entry = entries[name]
        path = pages / name
        if entry["mode"] != "100644" or entry["type"] != "blob" or path.is_symlink() or not path.is_file():
            raise ValueError("Expected regular history page")
        raw = path.read_bytes()
        if _git_sha("blob", raw) != entry["sha"]:
            raise ValueError("API.SH archive integrity mismatch")
        page = json.loads(gzip.decompress(raw), object_pairs_hook=unique_object)
        account = HISTORY.search(name)[1]
        tour = "atp" if account == "main" else "wta"
        if (not isinstance(page, dict) or page.get("account") != "ash:" + account
                or not isinstance(page.get("responses"), dict)
                or any(not key.startswith(f"history/{tour}/") for key in page["responses"])):
            raise ValueError("Unexpected history page account or tour")
        result.append(dict(page, _archive_run=name.split("-ash-", 1)[0].rsplit("-", 1)[-1]))
    return result
