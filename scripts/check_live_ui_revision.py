#!/usr/bin/env python3
"""Check that Azure serves the current BlinQ frontend, not an obsolete snapshot.

Read-only: never deploy, change CDB, or call tennis APIs. An optional Actions
lookup can prove a bounded grace for exact release convergence.
The last deployment's SHA can be older than main when main has backend-only
commits; actual frontend bytes and the Azure deployment stamp must agree.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from scripts.web_deploy_contract import ENTRYPOINTS, asset_references, stamp_html
    from scripts.watchdog_deploy_grace import explicit_main_push_deploy, queued_deploy, read_api, wait_for_exact_deploy
else:
    from web_deploy_contract import ENTRYPOINTS, asset_references, stamp_html
    from watchdog_deploy_grace import explicit_main_push_deploy, queued_deploy, read_api, wait_for_exact_deploy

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
# Loaded on demand by app.js after scripts/split_admin.py, so absent from index.html.
LAZY_ADMIN_FILES = ("admin-panel.js", "admin-csv-export.js", "telegram-admin.css")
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



def apply_admin_split(files: dict[str, bytes], script: bytes) -> dict[str, bytes]:
    """Replay the deployed commit's own admin split on its immutable sources.

    Use that revision's script, not HEAD's: a later change to the transform must
    not make an older but intact release look modified.
    """
    with tempfile.TemporaryDirectory(prefix="blinq-admin-split-") as tmp:
        root = Path(tmp)
        web = root / "web"
        web.mkdir()
        (root / "split_admin.py").write_bytes(script)
        inputs = ("app.js", "index.html", "admin-csv-export.js", "telegram-admin.css")
        for name in inputs:
            (web / name).write_bytes(files[name])
        try:
            # The revision comes from the live site: never hand it our tokens.
            subprocess.run([sys.executable, "-I", "split_admin.py"], cwd=root, env={},
                           check=True, capture_output=True, timeout=60)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            raise ValueError("Cannot independently rebuild the admin split") from exc
        result = dict(files)
        for name in (*inputs, "admin-panel.js"):
            if (web / name).is_file():
                result[name] = (web / name).read_bytes()
        return result


def require_main_release(root: Path, sha: str) -> None:
    """Only execute a transform from a commit reachable from main.

    The SHA is read from the live site, so a well-formed marker is not proof of
    origin: GitHub also serves unmerged and fork commits by SHA.
    """
    def git(*command, timeout=20):
        return subprocess.run(["git", "-C", str(root), *command],
                              capture_output=True, timeout=timeout).returncode == 0

    # Never trust the checkout's HEAD: a dispatch may run on another branch.
    # CI checkouts are also shallow, so read main's own history every time.
    if (git("fetch", "--no-tags", "--filter=blob:none", "--depth=500", "origin",
            "refs/heads/main", timeout=120)
            and git("merge-base", "--is-ancestor", sha, "FETCH_HEAD")):
        return
    raise ValueError("Deployed revision is not a verified main release")


def revision_files(web: Path, deployed_sha: str) -> dict[str, bytes]:
    """Resolve expected files from the immutable deployed commit, not HEAD.

    A newer main checkout can be perfectly valid while Azure still serves its
    prior release. Git fetch changes only this disposable CI checkout, never
    production or CDB. A missing historical commit fails closed.
    """
    root = web.resolve().parent

    def collect(read, exists, contract=b"", split=b""):
        names = set(FRONTEND_FILES)
        pages = {name: read(name) for name in ENTRYPOINTS if exists(name)}
        if "index.html" not in pages:
            raise ValueError("Missing source index.html")
        for name, html in pages.items():
            names.update(ref[2] for ref in asset_references(html.decode("utf-8"), name))
        files = {**{name: read(name) for name in sorted(names)}, **pages}
        if split and b"admin-csv-export.js?" in pages["index.html"]:
            files = apply_admin_split(files, split)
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
        split = root / "scripts" / "split_admin.py"
        return collect(lambda name: (web / name).read_bytes(),
                       lambda name: (web / name).is_file(),
                       contract.read_bytes() if contract.is_file() else b"",
                       split.read_bytes() if split.is_file() else b"")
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
             "--", "web", "scripts/web_deploy_contract.py", "scripts/split_admin.py"],
            check=True, capture_output=True, timeout=20,
        ).stdout.decode().splitlines())

        def read(path):
            return subprocess.run(
                ["git", "-C", str(root), "show", f"{deployed_sha}:{path}"],
                check=True, capture_output=True, timeout=20,
            ).stdout

        contract = "scripts/web_deploy_contract.py"
        split = "scripts/split_admin.py"
        if split in tracked:
            require_main_release(root, deployed_sha)
        # Even when HEAD matches, use committed bytes; a dirty checkout is not
        # independent evidence of what was deployed.
        return collect(lambda name: read("web/" + name),
                       lambda name: "web/" + name in tracked,
                       read(contract) if contract in tracked else b"",
                       read(split) if split in tracked else b"")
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
    if "admin-panel.js" in expected_files:
        checked_files.update(LAZY_ADMIN_FILES)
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


class StaleServingRelease(ValueError):
    """Every live byte matches its release, but runtime content differs from HEAD."""
    def __init__(self, sha, changed):
        self.sha = sha
        super().__init__("Serving release is consistent but not current: " + ", ".join(changed[:8]))


def verify_current(web, url, *, token, require_current):
    live_sha = verify_once(web, url, token=token)
    if require_current:
        changed = subprocess.check_output(
            ["git", "-C", str(web.resolve().parent), "diff", "--name-only",
             live_sha, "HEAD", "--", "web", "api"], text=True, timeout=20,
        ).splitlines()
        if changed:
            raise StaleServingRelease(live_sha, changed)
    return live_sha


def recheck_cli(args, remaining):
    """Run the same full CLI independently, with a hard remaining wall limit."""
    try:
        completed = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--web", str(args.web),
             "--url", args.url, "--require-current", "--retries", "1",
             "--token", f"{args.token}-grace-{time.monotonic_ns()}"],
            check=False, capture_output=True, text=True, timeout=remaining,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "timeout", None
    if completed.returncode == 0:
        return "current", None
    # Emit only the same local verifier diagnostic; it contains no GitHub auth.
    print(completed.stdout, end="", flush=True)
    print(completed.stderr, end="", file=sys.stderr, flush=True)
    stamp = re.search(r"(?m)^BLINQ_WATCHDOG_STALE_VERIFIED ([0-9a-f]{40})$", completed.stdout)
    if completed.returncode == 2 and stamp:
        return "stale", stamp[1]
    return "unverified", None


def try_exact_deploy_grace(args, live_sha):
    budget_seconds = 600
    started = time.monotonic()
    root = args.web.resolve().parent
    pinned, workflow, message = (
        subprocess.check_output(["git", "-C", str(root), *command], text=True, timeout=10)
        for command in (
            ("rev-parse", "HEAD"),
            ("show", "HEAD:.github/workflows/ci.yml"),
            ("show", "-s", "--format=%B", "HEAD"),
        )
    )
    repo = os.getenv("GITHUB_REPOSITORY", "")
    auth = os.getenv("BLINQ_WATCHDOG_GITHUB_TOKEN", "")
    read = read_api(repo, auth, lambda: budget_seconds - (time.monotonic() - started))
    print("Checking for a bounded, exact deployment before reporting a verified stale release.", flush=True)
    return wait_for_exact_deploy(
        live_sha=live_sha, expected_sha=pinned.strip(), repo=repo,
        explicit_ci=explicit_main_push_deploy(workflow, message), read=read,
        probe=lambda remaining: recheck_cli(args, remaining),
        wait_seconds=budget_seconds - (time.monotonic() - started),
    )


def deploy_still_queued(args, live_sha):
    """Return the CI run that will replace a verified, merely older release."""
    expected = subprocess.check_output(
        ["git", "-C", str(args.web.resolve().parent), "rev-parse", "HEAD"], text=True, timeout=10).strip()
    started = time.monotonic()
    read = read_api(os.getenv("GITHUB_REPOSITORY", ""), os.getenv("BLINQ_WATCHDOG_GITHUB_TOKEN", ""),
                    lambda: 30 - (time.monotonic() - started))
    return queued_deploy(read, live_sha=live_sha, expected_sha=expected, now=datetime.now(timezone.utc))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--web", type=Path, default=Path("web"))
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--delay", type=float, default=10.0)
    parser.add_argument("--token", default="production")
    parser.add_argument("--require-current", action="store_true",
                        help="Also reject deployed revisions with runtime differences from this checkout")
    parser.add_argument("--await-exact-deploy", action="store_true",
                        help="Wait only for proven deployment of this SHA after exact stale release checks")
    args = parser.parse_args()

    if args.retries < 1:
        parser.error("--retries must be >= 1")
    if args.await_exact_deploy and not args.require_current:
        parser.error("--await-exact-deploy requires --require-current")
    stale_shas = []
    for attempt in range(1, args.retries + 1):
        try:
            live = verify_current(args.web, args.url, token=f"{args.token}-{attempt}",
                                  require_current=args.require_current)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            if isinstance(exc, StaleServingRelease):
                stale_shas.append(exc.sha)
            print(f"UI revision attempt {attempt}/{args.retries}: FAIL: {type(exc).__name__}: {exc}", flush=True)
            if attempt < args.retries:
                time.sleep(args.delay)
        else:
            print(f"PASS: live BlinQ frontend matches repository assets and HTML; deployed SHA={live}", flush=True)
            return 0

    if len(stale_shas) == args.retries and len(set(stale_shas)) == 1:
        status = "stale"
        if args.await_exact_deploy:
            try:
                status = try_exact_deploy_grace(args, stale_shas[0])
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                print(f"Exact deployment proof unavailable: {type(exc).__name__}", flush=True)
        if status == "current":
            print("PASS: full live release verified after the exact deployment", flush=True)
            return 0
        if status == "stale" and args.await_exact_deploy:
            try:
                run = deploy_still_queued(args, stale_shas[0])
            except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
                print(f"Deploy queue state unavailable: {type(exc).__name__}", flush=True)
            else:
                if run:
                    print(f"::notice::Production serves intact {stale_shas[0][:8]}; its successor waits in CI run {run}", flush=True)
                    return 3
        if status == "stale":
            print(f"BLINQ_WATCHDOG_STALE_VERIFIED {stale_shas[0]}", flush=True)
            print("FAIL: verified serving release is behind or differs from current checkout", file=sys.stderr)
            return 2
    print("FAIL: live release integrity or identity could not be verified", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
