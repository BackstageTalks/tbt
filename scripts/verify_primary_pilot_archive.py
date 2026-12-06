"""Allow the pilot to use the private release store without admin permissions."""
from __future__ import annotations

import argparse
import json
import re
import subprocess

REPOSITORY = "BackstageTalks/tbt-data"
RELEASE_TAG = re.compile(r"blinq-primary-totals-pilot-[1-9][0-9]{0,20}-[1-9][0-9]{0,9}")


class ArchiveUnavailable(Exception):
    """Report only a fixed phase label, never a response or credentials."""


def _metadata(endpoint, phase):
    try:
        result = subprocess.run(
            ["gh", "api", endpoint], capture_output=True, check=False, timeout=20,
        )
        if result.returncode:
            status = re.search(rb"\(HTTP ([1-5][0-9]{2})\)", result.stderr)
            code = status.group(1).decode("ascii") if status else "unknown"
            raise ArchiveUnavailable(f"{phase}: GitHub HTTP {code}")
        data = json.loads(result.stdout)
        if not isinstance(data, dict):
            raise ValueError
        return data
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ArchiveUnavailable(f"{phase}: metadata unavailable") from None


def verify_repo():
    data = _metadata(f"repos/{REPOSITORY}", "private_repository")
    if (data.get("full_name") != REPOSITORY or data.get("private") is not True
            or data.get("visibility") != "private"):
        raise ArchiveUnavailable("private_repository: destination not verified private")


def verify_release(tag):
    if not RELEASE_TAG.fullmatch(tag):
        raise ArchiveUnavailable("stage_release: invalid tag")
    verify_repo()
    data = _metadata(f"repos/{REPOSITORY}/releases/tags/{tag}", "stage_release")
    if (data.get("tag_name") != tag or data.get("draft") is not False
            or data.get("prerelease") is not True or data.get("immutable") is not True):
        raise ArchiveUnavailable("stage_release: not a published immutable prerelease")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release")
    args = parser.parse_args()
    try:
        if args.release is None:
            verify_repo()
            print("PRIVATE_POINT_TOTALS_DESTINATION_VERIFIED")
        else:
            verify_release(args.release)
            print("PRIVATE_POINT_TOTALS_RELEASE_IMMUTABLE")
    except ArchiveUnavailable as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
