"""Private, optional acceleration for the existing Matchstat release inventory.

Only current raw assets select files and digests. The ZIP grants no authority.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile
import zlib

REPO = "BackstageTalks/tbt-data"
CACHE = "matchstat-pool-v1.zip"
RAW = re.compile(r"(?:draws|past)-(?:atp|wta)-[0-9]+-20[0-9]{2}\.json")
GITHUB_CORE_BUFFER = 500  # GitHub REST requests, independent of provider budgets
MAX_SIZE = 64 * 1024 * 1024


def gh(*args):
    result = subprocess.run(["gh", *args], capture_output=True, timeout=600)
    if result.returncode:
        raise RuntimeError("Private Matchstat archive operation failed")
    return result.stdout


def inventory(releases):
    files = {}
    cache = None
    for release in releases:
        tag = release["tag_name"]
        if not tag.startswith("blinq-matchstat-raw-"):
            continue
        for asset in release["assets"]:
            name = asset["name"]
            if name == CACHE and cache is None:
                cache = asset
            if name.startswith(("draws-", "past-")) and name.endswith(".json"):
                if not RAW.fullmatch(name) or not 0 < asset["size"] <= MAX_SIZE:
                    raise ValueError("Invalid raw metadata")
                # Same first occurrence as gh release download --skip-existing.
                files.setdefault(name, (tag, asset))
    if not files:
        raise ValueError("No private raw inventory")
    return files, cache


def valid(data, asset):
    return len(data) == asset["size"] and asset["digest"] == "sha256:" + hashlib.sha256(data).hexdigest()


def restore_cache(files, cache, dest, missing):
    with tempfile.TemporaryFile() as temp:
        proc = subprocess.run(["gh", "api", "-H", "Accept: application/octet-stream",
                               f"repos/{REPO}/releases/assets/{int(cache['id'])}"],
                              stdout=temp, stderr=subprocess.DEVNULL, timeout=300)
        temp.seek(0)
        if proc.returncode or temp.seek(0, 2) != cache["size"]:
            raise RuntimeError("Private cache download incomplete")
        temp.seek(0)
        digest = hashlib.sha256()
        for chunk in iter(lambda: temp.read(1024 * 1024), b""):
            digest.update(chunk)
        if cache["digest"] != "sha256:" + digest.hexdigest():
            raise RuntimeError("Private cache digest mismatch")
        with zipfile.ZipFile(temp) as archive:
            for name, (_, asset) in files.items():
                try:
                    info = archive.getinfo(name)
                except KeyError:
                    continue
                if info.file_size != asset["size"]:
                    continue
                data = archive.read(info)
                if valid(data, asset):
                    (dest / name).write_bytes(data)
                    del missing[name]


def restore(files, cache, dest):
    dest.mkdir(parents=True, exist_ok=True)
    if any(dest.iterdir()):
        raise ValueError("Raw destination must be empty")
    missing = dict(files)
    if cache:
        try:
            with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
                stage = Path(tmp)
                restore_cache(files, cache, stage, missing)
                for path in stage.iterdir():
                    path.replace(dest / path.name)
        except (RuntimeError, zipfile.BadZipFile, EOFError, subprocess.TimeoutExpired, zlib.error):
            # A cache cannot be the sole recovery path. Only fetch raw data if
            # the entire cold download fits the currently observed allowance.
            print("Private cache unavailable; checking cold download budget")
            missing = dict(files)
    groups = {}
    for name, (tag, _) in missing.items():
        groups.setdefault(tag, []).append(name)
    batches = [(tag, names[i:i+100]) for tag, names in groups.items()
               for i in range(0, len(names), 100)]
    pending = len(missing)
    for index, (tag, names) in enumerate(batches):
        if not re.fullmatch(r"blinq-matchstat-raw-[a-zA-Z0-9._-]+", tag):
            raise ValueError("Invalid tag")
        core = json.loads(gh("api", "rate_limit"))["resources"]["core"]
        print(f"GitHub core before individual downloads remaining={int(core['remaining'])}", flush=True)
        if core["remaining"] < pending + 2 * (len(batches) - index) + GITHUB_CORE_BUFFER:
            raise RuntimeError("Insufficient GitHub headroom for raw downloads")
        args = [arg for name in names for arg in ("-p", name)]
        gh("release", "download", tag, "-R", REPO, "-D", str(dest), *args)
        pending -= len(names)
    if set(p.name for p in dest.iterdir()) != set(files) or not all(
        valid((dest / name).read_bytes(), asset) for name, (_, asset) in files.items()
    ):
        raise RuntimeError("Incomplete or changed Matchstat pool")
    print(f"Verified raw files={len(files)} cache_hits={len(files)-len(missing)} individual={len(missing)}")


def pack(pool, raw, target):
    paths = {}
    for folder in (pool, raw):
        for p in folder.glob("*.json"):
            if RAW.fullmatch(p.name):
                paths[p.name] = p
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, path in paths.items():
            archive.write(path, name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["restore", "pack"])
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    if json.loads(gh("api", f"repos/{REPO}"))["private"] is not True:
        raise RuntimeError("Private repository required")
    if args.mode == "restore":
        restore(*inventory(json.loads(gh("api", f"repos/{REPO}/releases?per_page=100"))), args.directory)
    else:
        pack(args.directory, Path("work/raw"), Path("work") / CACHE)
