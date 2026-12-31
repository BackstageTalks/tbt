"""Publish only the immutable evidence of a completed CDB readback."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

FILES = ("statistics_readback.json", "download_report.json", "summary.json")
REPO = "BackstageTalks/tbt-data"


def run(*args):
    return subprocess.run(["gh", *args], capture_output=True, timeout=45, check=True).stdout


def verify(tag, root):
    meta = json.loads(run("api", f"repos/{REPO}/releases/tags/{tag}"))
    if meta.get("immutable") is not True or meta["tag_name"] != tag or meta["draft"]:
        raise ValueError("unconfirmed immutable release")
    assets = {asset["name"]: asset for asset in meta["assets"]}
    if len(meta["assets"]) != len(FILES) or set(assets) != set(FILES):
        raise ValueError("unexpected evidence inventory")
    for name in FILES:
        data = (root / name).read_bytes()
        if assets[name]["digest"] != "sha256:" + hashlib.sha256(data).hexdigest():
            raise ValueError("evidence digest mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        run("release", "download", tag, "-R", REPO, "-D", tmp)
        for name in FILES:
            if (Path(tmp) / name).read_bytes() != (root / name).read_bytes():
                raise ValueError("evidence bytes differ")


def publish(tag, root):
    try:
        run("release", "create", tag, *(str(root / name) for name in FILES),
            "-R", REPO, "--target", "main", "--prerelease", "--title",
            "CDB fill verified statistics", "--notes",
            "Exact remote partition readback and repeat NULL-only delta.")
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        # Ambiguous create. Never overwrite or repeat a mutation.
        print("::warning::Release creation unconfirmed. Checking remote evidence.")
    for delay in (0, 3, 10, 20):
        if delay:
            time.sleep(delay)
        try:
            verify(tag, root)
            return
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            print("::warning::CDB proof verification " + type(error).__name__)
    raise RuntimeError("CDB proof unverified after bounded readbacks")


if __name__ == "__main__":
    if os.environ["TBT_DATA_REPOSITORY"] != REPO or os.environ["GITHUB_REF"] != "refs/heads/main":
        raise RuntimeError("unexpected evidence destination")
    tag = "blinq-cdb-fill-auto-{}-{}".format(os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"])
    publish(tag, Path(".cache/tbt/history"))
