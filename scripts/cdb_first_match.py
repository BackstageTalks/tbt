"""Recognize a not-yet-created annual partition after download_stable_cdb.

Only called when the target is missing. Preserve existing reader failures
outside New Year's Day, including an advertised but missing partition.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_wait(root, receipt, year, reader, now):
    zone = timezone.utc if reader == "coverage" else ZoneInfo("Europe/Bratislava")
    day = now.astimezone(zone).date()
    if (day.year, day.month, day.day) != (year, 1, 1):
        raise ValueError("Missing partition outside the first day of this season")
    bundle = root / "_tbt_bundle_manifest.json"
    inventory = root / "history_manifest.json"
    report = json.loads(receipt.read_bytes())
    if report["status"] != "verified" or report["manifest_sha256"] != digest(bundle):
        raise ValueError("Unverified CDB snapshot")
    files = json.loads(bundle.read_bytes())["files"]
    if files[inventory.name]["sha256"] != digest(inventory):
        raise ValueError("History inventory checksum mismatch")
    years = json.loads(inventory.read_bytes())["years"]
    expected = set()
    for key, entry in years.items():
        name = f"history-{key}.parquet"
        if not re.fullmatch(r"[0-9]{4}", key) or entry.get("asset", name) != name:
            raise ValueError("Inconsistent annual inventory")
        expected.add(name)
    advertised = {name for name in files if re.fullmatch(r"history-[0-9]{4}\.parquet", name)}
    local = {path.name for path in root.glob("history-????.parquet") if path.is_file()}
    if expected != advertised or local != expected or max(years, default="") != str(year - 1):
        raise ValueError("Inconsistent CDB partitions or missing previous season")
    previous = root / f"history-{year - 1}.parquet"
    rows = years[str(year - 1)]["rows"]
    if type(rows) is not int or rows <= 0 or digest(previous) != files[previous.name]["sha256"]:
        raise ValueError("Missing valid previous season")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("reader", choices=("coverage", "players"))
    parser.add_argument("root", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("year", type=int)
    args = parser.parse_args()
    verify_wait(args.root, args.receipt, args.year, args.reader, datetime.now(timezone.utc))
    print(f"WAITING_FIRST_MATCH: {args.year} partition not published yet. "
          + (f"Collecting the previous season {args.year - 1} instead." if args.reader == "players" else
             "No provider requests for this step. Recheck on the next scheduled run."))


if __name__ == "__main__":
    main()
