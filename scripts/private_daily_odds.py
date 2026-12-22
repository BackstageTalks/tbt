#!/usr/bin/env python3
"""Private store of the paid daily odds lists: one immutable release per collection run.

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
TAG = "tennisapi-daily-odds-v1-"  # + run ID and attempt; a published release accepts no further asset
DAY = re.compile(r"\d{4}-\d{2}-\d{2}\.json\.gz")
ASSET = re.compile(r"daily-odds-\d{4}-\d{2}-\d{2}-\d{4}-\d{2}-\d{2}-\d+-\d+\.tar")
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


def stored_tags():
    pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{REPO}/git/matching-refs/tags/{TAG}"))
    return sorted(ref["ref"].removeprefix("refs/tags/") for page in pages for ref in page)


def save(source, run_id):
    require_private()
    if not re.fullmatch(r"\d+-\d+", str(run_id)):  # run and attempt: a rerun stores its own copy
        raise SystemExit("Invalid run ID")
    with tempfile.TemporaryDirectory() as folder:
        packed = Path(folder) / "days.tar"
        first, last = pack(source, packed)
        named = packed.with_name(f"daily-odds-{first}-{last}-{run_id}.tar")
        packed.rename(named)
        tag = f"{TAG}{run_id}"
        gh("release", "create", tag, str(named), "-R", REPO, "--target", "main", "--prerelease",
           "--title", f"TennisAPI daily odds {first} to {last} (private)",
           "--notes", "Opening and last stored prices without a quote time. Research and guarded import only.")
        back = Path(folder) / "back"
        gh("release", "download", tag, "-R", REPO, "-p", named.name, "-D", str(back))
        digests = {hashlib.sha256(path.read_bytes()).hexdigest() for path in (named, back / named.name)}
        if len(digests) != 1:
            raise SystemExit("Stored archive differs from the collection")
        print(json.dumps({"stored": named.name, "first": first, "last": last, "sha256": digests.pop()}))


def load(out):
    require_private()
    days = archives = 0
    for tag in stored_tags():
        with tempfile.TemporaryDirectory() as folder:
            gh("release", "download", tag, "-R", REPO, "-D", folder)
            for path in sorted(Path(folder).iterdir()):
                if not ASSET.fullmatch(path.name):
                    raise SystemExit("Unexpected asset in the odds store")
                days += unpack(path, out)
                archives += 1
    print(json.dumps({"archives": archives, "days": days}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("save", "load"))
    parser.add_argument("--dir", required=True)
    parser.add_argument("--run-id", default="")
    args = parser.parse_args()
    save(args.dir, args.run_id) if args.command == "save" else load(args.dir)


if __name__ == "__main__":
    main()
