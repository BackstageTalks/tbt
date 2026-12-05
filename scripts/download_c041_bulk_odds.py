#!/usr/bin/env python3
"""Read only the exact C-041 private draft, then stage a verified ZIP locally."""

import argparse
import io
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
from tempfile import TemporaryDirectory
import zipfile

from archive_c041_bulk_odds import (
    ARCHIVE_NAME, RELEASES_PATH, SUMS_NAME, ArchiveError, GitHub,
    archive_phase, asset_specs, expected_sums, inventory, require, sha256,
)

RELEASE_ID = 470340880
ASSET_IDS = {ARCHIVE_NAME: 836790739, SUMS_NAME: 836790841}
MAX_MEMBER_COUNT = 1_100
MAX_EXPANDED_BYTES = 64 * 1024 * 1024
DAILY_FILENAME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.json\.gz")


@archive_phase("readback")
def read_verified_zip(client):
    require(inventory(client, RELEASE_ID) == ASSET_IDS,
            "Private release asset IDs are not the approved pair.")
    assets = {}
    for name in (SUMS_NAME, ARCHIVE_NAME):
        size, digest = asset_specs()[name]
        data = client.download(f"{RELEASES_PATH}/assets/{ASSET_IDS[name]}", size)
        require(len(data) == size and sha256(data) == digest, "Private asset checksum differs.")
        assets[name] = data
    # Match the entire one-line manifest to the pinned digest and filename.
    require(assets[SUMS_NAME] == expected_sums(), "Private checksum manifest differs.")
    return assets[ARCHIVE_NAME]


def extract_verified_zip(data, out):
    """Extract only the known layout; leave no partial input for the importer."""
    require(not out.exists() and not out.is_symlink(), "Output directory already exists.")
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        require(0 < len(members) <= MAX_MEMBER_COUNT, "Unexpected ZIP member count.")
        require(sum(entry.file_size for entry in members) <= MAX_EXPANDED_BYTES,
                "Expanded ZIP exceeds the approved bound.")
        seen = set()
        daily = 0
        with TemporaryDirectory(prefix=".c041-", dir=out.parent) as temp:
            tree = Path(temp) / "tree"
            tree.mkdir(mode=0o700)
            for entry in members:
                name = entry.filename.rstrip("/") if entry.is_dir() else entry.filename
                path = PurePosixPath(name)
                mode = stat.S_IFMT(entry.external_attr >> 16)
                require(name == path.as_posix() and not path.is_absolute()
                        and all(part not in {".", ".."} for part in path.parts)
                        and len(path.parts) == 1 and not entry.is_dir()
                        and mode in (0, stat.S_IFREG) and name not in seen,
                        "Unexpected, unsafe or duplicate ZIP entry.")
                is_daily = DAILY_FILENAME.fullmatch(name) is not None
                require(is_daily or name == "_report.json", "Unexpected ZIP member name.")
                daily += int(is_daily)
                seen.add(name)
                with archive.open(entry) as source, (tree / name).open("xb") as target:
                    shutil.copyfileobj(source, target, length=64 * 1024)
            require(daily > 0, "No daily data in the ZIP.")
            require(not out.exists() and not out.is_symlink(), "Output directory appeared.")
            tree.rename(out)
    return daily


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        data = read_verified_zip(GitHub(os.environ.get("GH_TOKEN")))
        daily = extract_verified_zip(data, args.out)
    except ArchiveError as error:
        raise SystemExit(f"C-041 private import source blocked: {error.public_diagnostic()}") from None
    except Exception:
        # Never include paths, signed URLs, metadata or extracted content in logs.
        raise SystemExit("C-041 private import source blocked: archive validation/extraction.") from None
    print(f"C-041 private archive verified; daily files staged: {daily}", flush=True)


if __name__ == "__main__":
    main()
