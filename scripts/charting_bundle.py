"""Verified, SHA-addressed CSV cache for The Tennis Abstract Match Charting Project."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
import time
import urllib.request
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

OLD_SHA = "1813a1309b7ed7ebf1c7e884b32bf675d00e4edf"
SHA = "4d704ceefc1348940b5daaab15d8c424ee21d984"
REPO = "JeffSackmann/tennis_MatchChartingProject"
ATTRIBUTION = "The Tennis Abstract Match Charting Project"
LICENSE_PATH = "creativecommons.org/licenses/by-nc-sa/4.0/"

# SHA-256 of sorted JSON {root CSV or README filename: SHA-256 of exact bytes}.
# For each pin, independently checked against the Git blob IDs in its GitHub tree.
# Never learn these from the download being accepted or from an Actions cache.
MANIFESTS = {
    OLD_SHA: "932e7f39c3c2d70a519df6fac62fd99c53531f6b7c11ed8c0a51eed33a27ceaa",
    SHA: "8371e3d6b8a7f676c6d1cb20f0023ad40c8da499a0ac678b1f780e9ada413a82",
}


def verify(path: Path, sha: str) -> dict:
    files = {}
    with ZipFile(path) as archive:
        for entry in archive.infolist():
            name = entry.filename
            if name in files or "/" in name:
                raise ValueError(f"Duplicate or nested file: {name}")
            digest = hashlib.sha256()
            with archive.open(entry) as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            files[name] = digest.hexdigest()
        manifest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
        if manifest != MANIFESTS[sha]:
            raise ValueError(f"Charting CSV manifest mismatch for {sha}: {manifest}")
        readme = archive.read("README.md").decode()
        if not all(token in readme for token in (ATTRIBUTION, LICENSE_PATH, REPO)):
            raise ValueError("Missing Match Charting attribution or license")
    return {
        "repository": f"https://github.com/{REPO}",
        "commit": sha,
        "attribution": ATTRIBUTION,
        "attribution_url": "http://www.tennisabstract.com/charting/meta.html",
        "license": "CC BY-NC-SA 4.0",
        "license_url": f"https://{LICENSE_PATH}",
        "files": files,
        "manifest_sha256": manifest,
    }


def _fetch(path: Path, sha: str) -> None:
    url = f"https://codeload.github.com/{REPO}/zip/{sha}"
    prefix = f"{REPO.split('/')[-1]}-{sha}/"
    with tempfile.TemporaryFile() as raw:
        with urllib.request.urlopen(url, timeout=120) as response:
            shutil.copyfileobj(response, raw)
        with ZipFile(raw) as source, ZipFile(path, "w", ZIP_DEFLATED, compresslevel=1) as dest:
            if source.comment != sha.encode():
                raise ValueError("Unexpected upstream commit")
            for entry in source.infolist():
                if not entry.filename.endswith((".csv", "/README.md")):
                    continue
                if not entry.filename.startswith(prefix):
                    raise ValueError("Unexpected upstream path")
                name = entry.filename[len(prefix):]
                with source.open(entry) as reader, dest.open(name, "w") as writer:
                    shutil.copyfileobj(reader, writer)


def bundle(root: Path, sha: str = SHA) -> Path:
    if sha not in MANIFESTS:
        raise ValueError("Unsupported Match Charting commit")
    root.mkdir(exist_ok=True, parents=True)
    target = root / f"{sha}.zip"
    sidecar = target.with_suffix(".json")
    with tempfile.TemporaryDirectory(dir=root) as work:
        candidate = Path(work) / target.name
        if target.exists():
            evidence = verify(target, sha)
        else:
            for attempt in range(3):
                try:
                    _fetch(candidate, sha)
                    evidence = verify(candidate, sha)
                    break
                except (OSError, BadZipFile):
                    if attempt == 2:
                        raise
                    time.sleep(2 ** attempt)
            candidate.replace(target)
        data = json.dumps(evidence, indent=2, sort_keys=True) + "\n"
        if not sidecar.exists() or sidecar.read_text() != data:
            metadata = Path(work) / sidecar.name
            metadata.write_text(data)
            metadata.replace(sidecar)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--both", action="store_true", help="Also prepare the previous pin")
    args = parser.parse_args()
    for commit in ((OLD_SHA, SHA) if args.both else (SHA,)):
        print(bundle(args.root, commit))
