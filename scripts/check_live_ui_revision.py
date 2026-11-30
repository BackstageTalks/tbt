#!/usr/bin/env python3
"""Check that Azure serves the current BlinQ frontend, not an obsolete snapshot.

Read-only: never rebuild, deploy, authenticate, modify CDB or call tennis APIs.
The last deployment's SHA can be older than main when main has backend-only
commits; actual frontend bytes and the Azure deployment stamp must agree.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
import time
import tempfile
import urllib.request
from pathlib import Path

if __package__:
    from scripts.web_deploy_contract import ENTRYPOINTS, asset_references, stamp_html
else:
    from web_deploy_contract import ENTRYPOINTS, asset_references, stamp_html

FRONTEND_FILES = (
    "app.js",
    "auth.js",
    "responsive.js",
    "blinq-mobile.js",
    "blinq-app.css",
    "blinq-mobile.css",
    "blinq-detail.css",
    "release.json",
)
STAMPED_FILES = ("app.js", "auth.js", "responsive.js", "blinq-app.css")
DEFAULT_URL = "https://agreeable-sky-011a7fe10.7.azurestaticapps.net"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def original_index(html: str) -> str:
    """Undo only the two transformations made by stamp_web_deployment.py."""
    html = re.sub(
        r'^[ \t]*<meta name="blinq-deployment-sha" content="[0-9a-f]{40}"[ \t]*/>[ \t]*\r?\n',
        "",
        html,
        flags=re.MULTILINE,
    )
    return re.sub(r"&deploy=[0-9a-f]{12}(?=[&\"])", "", html)


def http_get(url: str, timeout: int = 15) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"Cache-Control": "no-cache", "Pragma": "no-cache", "User-Agent": "BlinQ-UI-Watchdog/1"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}")
        return response.read()



def revision_files(web: Path, deployed_sha: str) -> dict[str, bytes]:
    """Resolve expected files from the immutable deployed commit, not HEAD.

    A newer main checkout can be perfectly valid while Azure still serves its
    prior release. Git fetch changes only this disposable CI checkout, never
    production or CDB. A missing historical commit fails closed.
    """
    root = web.resolve().parent

    def collect(read, exists, contract=b""):
        names = set(FRONTEND_FILES)
        pages = {name: read(name) for name in ENTRYPOINTS if exists(name)}
        if "index.html" not in pages:
            raise ValueError("Missing source index.html")
        for name, html in pages.items():
            names.update(ref[2] for ref in asset_references(html.decode("utf-8"), name))
        files = {**{name: read(name) for name in sorted(names)}, **pages}
        # Pin required manifest coverage to immutable source, not the live
        # manifest's self-reported version (which could omit newer assets).
        version = 1
        for node in ast.parse(contract.decode("utf-8")).body:
            if (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name)
                    and t.id == "DEPLOYMENT_MANIFEST_VERSION" for t in node.targets)
                    and isinstance(node.value, ast.Constant)):
                version = int(node.value.value)
        files["__deployment_manifest_version__"] = str(version).encode("ascii")
        return files

    if not (root / ".git").exists():
        # Explicit offline fixtures (tests) have no repository metadata.
        contract = root / "scripts" / "web_deploy_contract.py"
        return collect(lambda name: (web / name).read_bytes(),
                       lambda name: (web / name).is_file(),
                       contract.read_bytes() if contract.is_file() else b"")
    try:
        present = subprocess.run(
            ["git", "-C", str(root), "cat-file", "-e", deployed_sha + "^{commit}"],
            capture_output=True, timeout=10,
        )
        if present.returncode != 0:
            subprocess.run(
                ["git", "-C", str(root), "fetch", "--no-tags", "--depth=1",
                 "origin", deployed_sha],
                check=True, capture_output=True, timeout=60,
            )
        tracked = set(subprocess.run(
            ["git", "-C", str(root), "ls-tree", "-r", "--name-only", deployed_sha,
             "--", "web", "scripts/web_deploy_contract.py"],
            check=True, capture_output=True, timeout=20,
        ).stdout.decode().splitlines())

        def read(path):
            return subprocess.run(
                ["git", "-C", str(root), "show", f"{deployed_sha}:{path}"],
                check=True, capture_output=True, timeout=20,
            ).stdout

        contract = "scripts/web_deploy_contract.py"
        # Even when HEAD matches, use committed bytes; a dirty checkout is not
        # independent evidence of what was deployed.
        return collect(lambda name: read("web/" + name),
                       lambda name: "web/" + name in tracked,
                       read(contract) if contract in tracked else b"")
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Cannot verify exact deployed revision from Git history") from exc


def build_optimized_revision(files: dict[str, bytes]) -> dict[str, bytes]:
    """Rebuild the pinned deployment transform from the immutable Git sources.

    Never trust deployment.json checksums alone when checking optimized assets:
    independently reproduce the JS/CSS bytes first.
    """
    if __package__:
        from scripts.optimize_web_assets import ASSETS, build
    else:
        # GitHub Actions invokes this file directly: sys.path starts at scripts/.
        from optimize_web_assets import ASSETS, build

    with tempfile.TemporaryDirectory(prefix="blinq-watchdog-") as tmp:
        web = Path(tmp) / "web"
        out = Path(tmp) / "optimized"
        web.mkdir()
        for name in (*ASSETS, "release.json"):
            (web / name).write_bytes(files[name])
        build(web, out)
        return {**files, **{name: (out / name).read_bytes() for name in ASSETS}}


def verify_once(
    web: Path,
    base_url: str,
    fetch=http_get,
    token: str = "watch",
    source_loader=revision_files,
    optimized_builder=build_optimized_revision,
) -> str:
    base_url = base_url.rstrip("/")
    def get(path: str) -> bytes:
        return fetch(f"{base_url}{path}?__blinq_watchdog={token}")

    deployed = json.loads(get("/deployment.json").decode("utf-8"))
    live_sha = str(deployed.get("git_sha", ""))
    if not re.fullmatch(r"[0-9a-f]{40}", live_sha):
        raise ValueError("live deployment.json has no valid Git SHA")
    expected_files = source_loader(web, live_sha)
    release = json.loads(expected_files["release.json"].decode("utf-8"))
    if deployed.get("patch") != release.get("patch"):
        raise ValueError("live patch differs from repository release")
    if deployed.get("visual_revision") != release.get("visual_revision"):
        raise ValueError("live visual revision differs from repository release")

    manifest_version = deployed.get("asset_manifest_version", 1)
    required_version = int(expected_files.get("__deployment_manifest_version__", b"1"))
    if type(manifest_version) is not int or manifest_version not in (1, 2):
        raise ValueError("unsupported deployment asset manifest version")
    if required_version >= 2 and manifest_version != required_version:
        raise ValueError("deployment is missing the complete asset manifest required by its source")
    if not isinstance(deployed.get("files_sha256"), dict):
        raise ValueError("invalid deployment asset checksum map")
    entrypoints = {name: expected_files[name].decode("utf-8")
                   for name in ENTRYPOINTS if name in expected_files}
    stamped_files = set(STAMPED_FILES)
    checked_files = set(FRONTEND_FILES)
    if manifest_version == 2:
        if not isinstance(deployed.get("entrypoints_sha256"), dict):
            raise ValueError("invalid deployment entrypoint checksum map")
        stamped_files = {ref[2] for name, html in entrypoints.items()
                         for ref in asset_references(html, name)}
        if set(deployed.get("files_sha256") or {}) != stamped_files:
            raise ValueError("deployment asset manifest does not cover every source script/stylesheet")
        if set(deployed.get("entrypoints_sha256") or {}) != set(entrypoints):
            raise ValueError("deployment entrypoint manifest differs from source")
        checked_files.update(stamped_files)
    actual_files = {name: get("/" + name) for name in sorted(checked_files)}
    asset_names = ("app.js", "blinq-app.css")
    mismatch = any(sha256(actual_files[name]) != sha256(expected_files[name])
                   for name in asset_names)
    if mismatch:
        # Only try the explicit, deterministic optimized-release format.
        # Randomly altered JS/CSS must not turn into an accepted variant.
        visual = str(release["visual_revision"])
        patch = str(release["patch"]).replace("736-", "7.3.6-", 1)
        optimized_markers = (
            actual_files["app.js"].startswith(
                f"/* BlinQ visual revision: {visual} */\n".encode("utf-8")
            )
            and actual_files["blinq-app.css"].startswith(
                f"/* BlinQ runtime patch {patch} */\n".encode("utf-8")
            )
        )
        if optimized_markers:
            try:
                expected_files = optimized_builder(expected_files)
            except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
                raise ValueError("Cannot independently rebuild optimized frontend") from exc

    for name in sorted(checked_files):
        expected = expected_files[name]
        actual = actual_files[name]
        if sha256(actual) != sha256(expected):
            raise ValueError(f"outdated or modified frontend file: {name}")
        if name in stamped_files and (deployed.get("files_sha256") or {}).get(name) != sha256(actual):
            raise ValueError(f"invalid deployment stamp checksum: {name}")

    routes = [("/", "index.html"), ("/follow-the-data/", "index.html")]
    if manifest_version == 2:
        routes.extend(("/" + name, name) for name in entrypoints if name != "index.html")
        if "auth/action/index.html" in entrypoints:
            routes.append(("/auth/action", "auth/action/index.html"))
    for route, name in routes:
        actual_html = get(route).decode("utf-8")
        if f'name="blinq-deployment-sha" content="{live_sha}"' not in actual_html:
            raise ValueError(f"missing deployment SHA marker on {route}")
        if manifest_version == 2:
            if actual_html != stamp_html(entrypoints[name], live_sha, name):
                raise ValueError(f"outdated or modified HTML on {route}")
            if sha256(actual_html.encode("utf-8")) != deployed["entrypoints_sha256"][name]:
                raise ValueError(f"invalid deployment entrypoint checksum: {name}")
        elif original_index(actual_html) != entrypoints[name]:
            raise ValueError(f"outdated or modified HTML on {route}")
    return live_sha


def pending_deploy_age_seconds(root: Path, live_sha: str, now: float | None = None):
    """Age of the oldest web/api commit after the deployed SHA; None = unknown (fail closed)."""
    try:
        stamps = subprocess.check_output(
            ["git", "-C", str(root), "log", "--format=%ct", f"{live_sha}..HEAD", "--", "web", "api"],
            text=True).split()
    except (OSError, subprocess.CalledProcessError):
        return None
    if not stamps:
        return None
    return max(0.0, (time.time() if now is None else now) - min(int(v) for v in stamps))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--web", type=Path, default=Path("web"))
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--delay", type=float, default=10.0)
    parser.add_argument("--token", default="production")
    parser.add_argument("--require-current", action="store_true",
                        help="Also reject deployed revisions with runtime differences from this checkout")
    parser.add_argument("--current-grace-minutes", type=float, default=0.0,
                        help="Tolerate a consistent older release while the oldest undeployed "
                             "web/api commit is younger than this (deploy in flight)")
    args = parser.parse_args()

    if args.retries < 1:
        parser.error("--retries must be >= 1")
    for attempt in range(1, args.retries + 1):
        try:
            live_sha = verify_once(args.web, args.url, token=f"{args.token}-{attempt}")
            if args.require_current:
                changed = subprocess.check_output(
                    ["git", "-C", str(args.web.resolve().parent), "diff", "--name-only",
                     live_sha, "HEAD", "--", "web", "api"], text=True).splitlines()
                if changed:
                    age = pending_deploy_age_seconds(args.web.resolve().parent, live_sha)
                    if age is not None and age < args.current_grace_minutes * 60:
                        print(f"PENDING: consistent release {live_sha} awaits deploy of "
                              f"{len(changed)} file(s); oldest undeployed commit {age / 60:.0f} min old",
                              flush=True)
                        return 0
                    raise ValueError("Serving release is consistent but not current: " + ", ".join(changed[:8]))
        except (OSError, ValueError, RuntimeError, json.JSONDecodeError, UnicodeError) as exc:
            print(f"UI revision attempt {attempt}/{args.retries}: FAIL: {type(exc).__name__}: {exc}", flush=True)
            if attempt < args.retries:
                time.sleep(args.delay)
        else:
            print(f"PASS: live BlinQ frontend matches repository assets and HTML; deployed SHA={live_sha}", flush=True)
            return 0
    print("FAIL: live frontend drift confirmed across all checks", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
