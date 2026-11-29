#!/usr/bin/env python3
"""Mark each Azure web deployment with its exact Git commit and unique asset URLs.

Keep committed frontend releases stable; only the deployment artifact is stamped.
Both the regular CI deployment and data-driven redeploy must use this script.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

if __package__:
    from .web_deploy_contract import (
        DEPLOYED_ASSETS, DEPLOYMENT_MANIFEST_VERSION, ENTRYPOINTS,
        asset_references, read_release, stamp_html,
    )
else:
    from web_deploy_contract import (
        DEPLOYED_ASSETS, DEPLOYMENT_MANIFEST_VERSION, ENTRYPOINTS,
        asset_references, read_release, stamp_html,
    )

ASSETS = DEPLOYED_ASSETS


def stamp(web: Path, sha: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Expected full Git commit SHA")
    pages = {name: (web / name).read_text(encoding="utf-8")
             for name in ENTRYPOINTS if (web / name).is_file()}
    if "index.html" not in pages:
        raise ValueError("Missing index.html")
    primary_assets = {ref[2] for ref in asset_references(pages["index.html"])}
    if set(ASSETS) - primary_assets:
        raise ValueError("Missing required index assets: " + ", ".join(sorted(set(ASSETS) - primary_assets)))
    assets = {ref[2] for name, html in pages.items() for ref in asset_references(html, name)}
    hashes = {}
    for name in sorted(assets):
        path = web / name
        if not path.resolve().is_relative_to(web.resolve()):
            raise ValueError(f"Asset outside the static web root: {name}")
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    stamped = {name: stamp_html(html, sha, name) for name, html in pages.items()}
    release = read_release(web)
    marker = {
        "asset_manifest_version": DEPLOYMENT_MANIFEST_VERSION,
        "git_sha": sha,
        "patch": release["patch"],
        "visual_revision": release["visual_revision"],
        "files_sha256": hashes,
        "entrypoints_sha256": {
            name: hashlib.sha256(html.encode("utf-8")).hexdigest()
            for name, html in stamped.items()
        },
    }
    # Generate these files only after the checkout has been verified as latest main.
    for name, html in stamped.items():
        (web / name).write_text(html, encoding="utf-8")
    (web / "deployment.json").write_text(
        json.dumps(marker, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return marker


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--web", type=Path, default=Path("web"))
    parser.add_argument("--sha", required=True)
    args = parser.parse_args()
    print(json.dumps(stamp(args.web, args.sha), indent=2))


if __name__ == "__main__":
    main()
