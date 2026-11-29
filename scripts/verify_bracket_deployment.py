"""Read back the deployed bracket assets and its protected, read-only API contract.

No inference, provider request, schedule dispatch or storage write is performed.
The worker credential is sent only to the project's canonical Azure API origin.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import time
import urllib.request


ORIGIN = "https://agreeable-sky-011a7fe10.7.azurestaticapps.net"
IMPLEMENTATION = "frozen_tracking_v2_discovery"
ASSETS = ("bracket.js", "bracket.css")


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_resource(path: str, revision: str, attempt: int, token: str = "") -> bytes:
    if path not in ("/deployment.json", "/", "/bracket.js", "/bracket.css", "/api/v1/internal/bracket-readback"):
        raise ValueError("Unexpected deployment readback path")
    if token and path != "/api/v1/internal/bracket-readback":
        raise ValueError("Worker credential is restricted to the protected readback")
    headers = {"Cache-Control": "no-cache", "User-Agent": "BlinQ-Bracket-Readback"}
    if token:
        headers["X-Blinq-Worker-Token"] = token
    request = urllib.request.Request(
        f"{ORIGIN}{path}?bracket_readback={revision}&attempt={attempt}", headers=headers,
    )
    # Do not forward a credential to a redirect target, even on a faulty deploy.
    with urllib.request.build_opener(NoRedirects()).open(request, timeout=20) as response:
        payload = response.read(2_000_001)
    if len(payload) > 2_000_000:
        raise ValueError("Unexpectedly large deployment response")
    return payload


def validate_tracking(report):
    if not isinstance(report, dict) or report.get("ok") is not True or report.get("implementation") != IMPLEMENTATION:
        raise ValueError("Bracket tracking implementation is not deployed")
    if type(report.get("snapshot_available")) is not bool:
        raise ValueError("Missing bracket snapshot availability")
    for key in ("editions", "recorded"):
        if type(report.get(key)) is not int or report[key] < 0:
            raise ValueError(f"Invalid bracket {key}")
    summary = report.get("summary")
    keys = ("correct", "incorrect", "evaluated", "pending", "excluded")
    if not isinstance(summary, dict) or any(type(summary.get(key)) is not int or summary[key] < 0 for key in keys):
        raise ValueError("Invalid bracket tracking summary")
    if (summary["evaluated"] != summary["correct"] + summary["incorrect"]
            or report["recorded"] != summary["evaluated"] + summary["pending"] + summary["excluded"]):
        raise ValueError("Inconsistent bracket tracking denominator")
    # Return only documented aggregates, never opaque raw API fields.
    return {"implementation": IMPLEMENTATION, "snapshot_available": report["snapshot_available"],
            "date": report.get("date"), "editions": report["editions"], "recorded": report["recorded"],
            "summary": {key: summary[key] for key in keys}}


def verify_once(revision: str, web: Path, token: str, attempt=1, read=read_resource):
    manifest = json.loads(read("/deployment.json", revision, attempt))
    if manifest.get("git_sha") != revision:
        raise ValueError("Deployment revision has not converged")
    html = read("/", revision, attempt).decode("utf-8")
    digests = {}
    for name in ASSETS:
        if f"/{name}?" not in html:
            raise ValueError(f"Missing versioned {name} reference")
        expected = hashlib.sha256((web / name).read_bytes()).hexdigest()
        actual = hashlib.sha256(read("/" + name, revision, attempt)).hexdigest()
        if actual != expected:
            raise ValueError(f"Deployed {name} differs from the tested source")
        digests[name] = actual
    report = validate_tracking(json.loads(read("/api/v1/internal/bracket-readback", revision, attempt, token)))
    return {"git_sha": revision, "assets": digests, **report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--web", type=Path, default=Path("web"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.sha):
        raise SystemExit("An exact deployment commit SHA is required")
    token = os.environ.get("BLINQ_LIVE_WORKER_TOKEN", "").strip()
    if not token:
        raise SystemExit("Protected bracket readback token is not configured")
    for attempt in range(1, 9):
        try:
            result = verify_once(args.sha, args.web, token, attempt)
        except Exception as error:
            # Never print request headers or full API bodies.
            print(f"Bracket readback attempt {attempt}/8: {type(error).__name__}: {str(error)[:180]}", flush=True)
            if attempt == 8:
                raise SystemExit("Bracket deployment readback did not converge") from None
            time.sleep(attempt * 2)
        else:
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
            print("BRACKET_DEPLOY_READBACK " + json.dumps(result, sort_keys=True), flush=True)
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
