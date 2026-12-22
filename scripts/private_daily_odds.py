#!/usr/bin/env python3
"""Private store of the paid daily odds lists: one archive per collection run.

save: pack a collection into tbt-data and read it back before the job ends.
load: unpack every stored archive for the guarded NULL-only import.
No tennis provider calls and no canonical writes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

REPO = "BackstageTalks/tbt-data"
TAG = "tennisapi-daily-odds-v1"
DAY = re.compile(r"\d{4}-\d{2}-\d{2}\.json\.gz")
ASSET = re.compile(r"daily-odds-\d{4}-\d{2}-\d{2}-\d{4}-\d{2}-\d{2}-\d+\.tar")
MAX_BYTES = 256 * 1024 * 1024


def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def require_private():
    if json.loads(gh("repo", "view", REPO, "--json", "visibility"))["visibility"] != "PRIVATE":
        raise SystemExit("Odds may only be stored in the private data repository")


def pack(source, target):
    days = sorted(path for path in Path(source).iterdir() if DAY.fullmatch(path.name))
    if not days:
        raise SystemExit("No collected day to store")
    with tarfile.open(target, "w") as archive:
        for path in days:
            archive.add(path, arcname=path.name, recursive=False)
    return days[0].name[:10], days[-1].name[:10]


def unpack(archive_path, out):
    """Accept flat day files only; the first stored copy of a day wins."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive_path) as archive:
        members = archive.getmembers()
        if (not members or sum(m.size for m in members) > MAX_BYTES
                or any(not m.isfile() or not DAY.fullmatch(m.name) for m in members)):
            raise SystemExit("Unexpected archive content")
        for member in members:
            if not (out / member.name).exists():
                (out / member.name).write_bytes(archive.extractfile(member).read())
    return len(members)


def exists():
    return subprocess.run(["gh", "api", f"repos/{REPO}/releases/tags/{TAG}"],
                          capture_output=True).returncode == 0


def save(source, run_id):
    require_private()
    if not str(run_id).isdigit():
        raise SystemExit("Invalid run ID")
    with tempfile.TemporaryDirectory() as folder:
        packed = Path(folder) / "days.tar"
        first, last = pack(source, packed)
        named = packed.with_name(f"daily-odds-{first}-{last}-{run_id}.tar")
        packed.rename(named)
        if not exists():
            gh("release", "create", TAG, "-R", REPO, "--target", "main", "--prerelease",
               "--title", "TennisAPI daily odds lists (private)",
               "--notes", "Opening and last stored prices without a quote time. Research and guarded import only.")
        gh("release", "upload", TAG, str(named), "-R", REPO)
        back = Path(folder) / "back"
        gh("release", "download", TAG, "-R", REPO, "-p", named.name, "-D", str(back))
        digests = {hashlib.sha256(path.read_bytes()).hexdigest() for path in (named, back / named.name)}
        if len(digests) != 1:
            raise SystemExit("Stored archive differs from the collection")
        print(json.dumps({"stored": named.name, "first": first, "last": last, "sha256": digests.pop()}))


def load(out):
    require_private()
    if not exists():
        print(json.dumps({"archives": 0, "days": 0}))
        return
    with tempfile.TemporaryDirectory() as folder:
        gh("release", "download", TAG, "-R", REPO, "-D", folder)
        archives = sorted(Path(folder).iterdir())
        if any(not ASSET.fullmatch(path.name) for path in archives):
            raise SystemExit("Unexpected asset in the odds store")
        days = sum(unpack(path, out) for path in archives)
    print(json.dumps({"archives": len(archives), "days": days}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("save", "load"))
    parser.add_argument("--dir", required=True)
    parser.add_argument("--run-id", default="")
    args = parser.parse_args()
    save(args.dir, args.run_id) if args.command == "save" else load(args.dir)


if __name__ == "__main__":
    main()
