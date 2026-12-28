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


def raw_releases(*, collect=False):
    moved = False
    endpoint = f"repos/{REPO}/releases?per_page=100&page="
    seen, raw = set(), []
    for page in range(1, 101):
        rows = json.loads(gh("api", endpoint + str(page)))
        if not isinstance(rows, list):
            raise ValueError("Invalid release list")
        if page == 1:
            head = [r["id"] for r in rows]
        for release in rows:
            if release["id"] in seen:
                if not collect:
                    raise RuntimeError("Release inventory moved")
                moved = True
                continue
            seen.add(release["id"])
            if release["tag_name"].startswith("blinq-matchstat-raw-"):
                raw.append(release)
        if len(rows) < 100:
            break
    else:
        raise RuntimeError("Release inventory incomplete")
    if head != [r["id"] for r in json.loads(gh("api", endpoint + "1"))]:
        if not collect:
            raise RuntimeError("Release inventory moved")
        moved = True
    return raw, moved


def restore_all(dest, *, collect=False):
    releases, moved = raw_releases(collect=collect)
    files, cache = inventory(releases)
    older = [a for r in releases for a in r["assets"]
             if a["name"] == CACHE and a is not cache]
    restore(files, cache, dest, older, collect=collect, moved=moved)


def restore(files, cache, dest, older=(), *, collect=False, moved=False):
    dest.mkdir(parents=True, exist_ok=True)
    if any(dest.iterdir()):
        raise ValueError("Raw destination must be empty")
    missing = dict(files)
    # Bound optional archive downloads. Cold fallback retains the core reserve.
    for candidate in [cache, *older[:7]]:
        if not missing or not candidate:
            break
        pending = dict(missing)
        try:
            with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
                stage = Path(tmp)
                restore_cache(missing, candidate, stage, pending)
                for path in stage.iterdir():
                    path.replace(dest / path.name)
                missing = pending
        except (RuntimeError, zipfile.BadZipFile, EOFError, subprocess.TimeoutExpired, zlib.error):
            print("Private cache unavailable; trying remaining sources")
    groups = {}
    for name, (tag, _) in missing.items():
        groups.setdefault(tag, []).append(name)
    batches = [(tag, names[i:i+100]) for tag, names in groups.items()
               for i in range(0, len(names), 100)]
    pending = len(missing)
    fallback = "inventory moved" if moved and collect else None
    for index, (tag, names) in enumerate(batches):
        if fallback:
            break
        if not re.fullmatch(r"blinq-matchstat-raw-[a-zA-Z0-9._-]+", tag):
            raise ValueError("Invalid tag")
        core = json.loads(gh("api", "rate_limit"))["resources"]["core"]
        print(f"GitHub core before individual downloads remaining={int(core['remaining'])}", flush=True)
        if core["remaining"] < pending + 2 * (len(batches) - index) + GITHUB_CORE_BUFFER:
            if collect:
                fallback = "insufficient GitHub headroom"
                break
            raise RuntimeError("Insufficient GitHub headroom for raw downloads")
        args = [arg for name in names for arg in ("-p", name)]
        gh("release", "download", tag, "-R", REPO, "-D", str(dest), *args)
        pending -= len(names)
    if fallback:
        # Even if the reserve dropped mid-run, publish only verified ZIP hits.
        for name in missing:
            (dest / name).unlink(missing_ok=True)
        files = {k: v for k, v in files.items() if k not in missing}
        print(f"::warning::Collect cache-only ({fallback}) verified_from_cache={len(files)} "
              f"missing={len(missing)} within observed inventory", flush=True)
        if not files:
            raise RuntimeError("No verified Matchstat pool")
        missing = {}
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
    parser.add_argument("--collect", action="store_true")
    args = parser.parse_args()
    if json.loads(gh("api", f"repos/{REPO}"))["private"] is not True:
        raise RuntimeError("Private repository required")
    if args.mode == "restore":
        restore_all(args.directory, collect=args.collect)
    else:
        pack(args.directory, Path("work/raw"), Path("work") / CACHE)
