"""Offline offer parity harness. No HTTP or publisher integration.

Run with PYTHONPATH=api. Build consumes a validated synthetic feed and writes
a new private directory. Read accepts a separately pinned manifest hash and
a local trusted access context, and reports aggregate counts only.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat

from tbt.services.entitlements import SECTION_TO_FEED_KEY, filter_feed_for_access

CORE = "offer-core.json"
MANIFEST = "manifest.json"
SECTIONS = tuple(SECTION_TO_FEED_KEY.values())
CARD_FIELDS = (*SECTIONS, "daily_picks", "upcoming", "board_upcoming", "board_meta")
INPUT_FIELDS = (*SECTIONS, "upcoming", "market_selection")
LIMIT = 32 * 1024 * 1024


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def validate(core):
    if not isinstance(core, dict) or set(core) - set(INPUT_FIELDS):
        raise ValueError("invalid offer fields")
    for key in (*SECTIONS, "upcoming"):
        if key not in core or not isinstance(core[key], list) or not all(
            isinstance(row, dict) for row in core[key]
        ):
            raise ValueError(f"invalid card array {key}")
    if "market_selection" in core and not isinstance(core["market_selection"], dict):
        raise ValueError("invalid market selection")


def build(source, directory):
    raw = source.read_bytes()
    feed = json.loads(raw)
    core = {key: feed[key] for key in INPUT_FIELDS if key in feed}
    validate(core)
    data = encode(core)
    if len(data) > LIMIT:
        raise ValueError("core exceeds offline size limit")
    manifest = encode({"schema": "offline-offer/v1", "generation": digest(raw),
                       "file": CORE, "bytes": len(data), "sha256": digest(data)})
    directory.mkdir(mode=0o700)
    (directory / CORE).write_bytes(data)
    (directory / MANIFEST).write_bytes(manifest)
    return digest(manifest)


def read_file(directory_fd, name, maximum):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > maximum:
            raise ValueError("invalid bundle member")
        raw = stream.read(maximum + 1)
        if len(raw) != info.st_size:
            raise ValueError("bundle member changed")
        return raw


def read_offer(directory, pin, access, ui_config=None):
    if not access or access.get("status") == "suspended":
        raise PermissionError("access required")
    fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        raw = read_file(fd, MANIFEST, 4096)
        if digest(raw) != pin:
            raise ValueError("unapproved manifest")
        manifest = json.loads(raw)
        if (not isinstance(manifest, dict)
                or set(manifest) != {"schema", "generation", "file", "bytes", "sha256"}
                or manifest["schema"] != "offline-offer/v1" or manifest["file"] != CORE
                or type(manifest["bytes"]) is not int or not 0 < manifest["bytes"] <= LIMIT
                or not isinstance(manifest["generation"], str)
                or len(manifest["generation"]) != 64
                or any(c not in "0123456789abcdef" for c in manifest["generation"])):
            raise ValueError("invalid manifest")
        data = read_file(fd, CORE, manifest["bytes"])
        if len(data) != manifest["bytes"] or digest(data) != manifest["sha256"]:
            raise ValueError("invalid core digest or size")
    finally:
        os.close(fd)
    core = json.loads(data)
    validate(core)
    filtered, permissions = filter_feed_for_access(core, access, ui_config)
    return {key: filtered[key] for key in CARD_FIELDS}, permissions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    writer = modes.add_parser("build")
    writer.add_argument("source", type=Path)
    writer.add_argument("directory", type=Path)
    reader = modes.add_parser("read")
    reader.add_argument("directory", type=Path)
    reader.add_argument("pin")
    reader.add_argument("access", type=Path, help="trusted synthetic account context")
    args = parser.parse_args()
    if args.mode == "build":
        print(build(args.source, args.directory))
    else:
        offer, _ = read_offer(args.directory, args.pin, json.loads(args.access.read_bytes()))
        print(json.dumps({key: len(offer[key]) for key in SECTIONS}))


if __name__ == "__main__":
    main()
