"""Independently verify exact production API feed bytes through the worker canary.

Zero provider requests or writes; the privileged worker token is sent only as
an HTTPS header and never logged. An HTTP 200 or frontend SHA alone is not
sufficient proof of the packaged serving snapshot.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

COUNTS = (
    "upcoming", "top_daily_picks", "prime_picks", "value_picks",
    "ace_picks", "sg_picks", "doubles_picks", "results",
)


def validate(prepared_bytes: bytes, received: dict, *, require_current: bool = False,
             require_target_day: bool = False, now=None) -> dict:
    if not isinstance(received, dict) or received.get("ok") is not True:
        raise ValueError("Serving readback is unavailable")
    expected = json.loads(prepared_bytes)
    if not isinstance(expected, dict) or expected.get("schema") != 1:
        raise ValueError("Invalid prepared candidate schema")
    # The workflow must not publish a genuinely not-ready serving candidate.
    # Empty market categories are allowed; missing whole releases are not.
    if expected.get("ready") is not True or received.get("ready") is not True:
        raise ValueError("Serving candidate not ready")
    digest = sha256(prepared_bytes).hexdigest()
    if received.get("schema") != 1 or received.get("file_sha256") != digest:
        raise ValueError("Production serving file SHA-256 mismatch")
    if received.get("bytes") != len(prepared_bytes):
        raise ValueError("Production serving file length mismatch")
    if received.get("generated_at") != expected.get("generated_at"):
        raise ValueError("Production serving generation timestamp mismatch")

    raw = received.get("raw_counts")
    visible = received.get("visible_counts")
    if not isinstance(raw, dict) or not isinstance(visible, dict):
        raise ValueError("Serving readback count schema missing")
    for key in COUNTS:
        candidate_rows = expected.get(key, [])
        if not isinstance(candidate_rows, list):
            raise ValueError("Prepared serving section has invalid type: " + key)
        if type(raw.get(key)) is not int or raw[key] != len(candidate_rows):
            raise ValueError("Production raw serving count mismatch: " + key)
        if type(visible.get(key)) is not int or not (0 <= visible[key] <= raw[key]):
            raise ValueError("Production public-day count invalid: " + key)
    category_names = {
        "top_daily", "prime", "value", "doubles", "ace", "ace_winner",
        "double_faults", "sets", "games", "unknown_ace", "unknown_sg",
    }
    breakdown = received.get("visible_market_counts")
    surface = received.get("surface_eligible_market_counts")
    if not isinstance(breakdown, dict) or not isinstance(surface, dict):
        raise ValueError("Missing independent market display counts")
    if set(breakdown) != category_names or set(surface) != category_names:
        raise ValueError("Invalid independent market display count keys")
    for key in category_names:
        a, b = breakdown[key], surface[key]
        if type(a) is not int or type(b) is not int or not (0 <= b <= a):
            raise ValueError("Invalid independent market display counts: " + key)
    for category, raw_key in (
        ("top_daily", "top_daily_picks"), ("prime", "prime_picks"),
        ("value", "value_picks"), ("doubles", "doubles_picks"),
    ):
        if breakdown[category] != visible[raw_key]:
            raise ValueError("Market display count mismatch: " + category)
    if sum(breakdown[k] for k in ("ace", "ace_winner", "double_faults", "unknown_ace")) != visible["ace_picks"]:
        raise ValueError("ESÁ / Viac Es market display count mismatch")
    if sum(breakdown[k] for k in ("sets", "games", "unknown_sg")) != visible["sg_picks"]:
        raise ValueError("Sets/Games market display count mismatch")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(received.get("betting_day") or "")):
        raise ValueError("Invalid production betting-day key")
    if type(received.get("stale")) is not bool:
        raise ValueError("Missing serving freshness status")
    if require_current and received["stale"]:
        raise ValueError("Production serving feed is stale for the current betting day")
    target_day = received["betting_day"]
    if require_target_day:
        target_day = expected_target_day(expected, received["betting_day"], now=now)
    return {
        "status": "verified",
        "file_sha256": digest,
        "generated_at": expected["generated_at"],
        "betting_day": received["betting_day"],
        "target_offer_day": target_day,
        "stale": received["stale"],
        "raw_counts": raw,
        "visible_counts": visible,
        "visible_market_counts": breakdown,
        "surface_eligible_market_counts": surface,
        "paid_provider_requests": 0,
    }


def expected_target_day(expected: dict, served_day: str, *, now=None) -> str:
    """C-011 (flag ON): the deployed feed must be ready for the day it targets.

    Freshness for the still-current day before 06:00 is no proof that a
    prepared next-day offer is valid. A feed carrying ``prepared_offer_day``
    must be strictly valid for exactly that day (immediately next to the
    served day, or the served day itself after 06:00); otherwise the target
    is the served day and the generation must belong to it.
    """
    import sys
    from datetime import datetime, timezone
    root = str(Path(__file__).resolve().parents[1] / "api")
    if root not in sys.path:
        sys.path.insert(0, root)
    from tbt.services.feed import _betting_day_key, prepared_offer_fresh

    now = now or datetime.now(timezone.utc)
    if _betting_day_key(now) != served_day:
        raise ValueError("Production betting day differs from the verifier clock")
    generated = datetime.fromisoformat(str(expected.get("generated_at") or "").replace("Z", "+00:00"))
    if generated.tzinfo is None:
        raise ValueError("Prepared feed generation timestamp lacks timezone")
    prepared = expected.get("prepared_offer_day")
    if prepared is None:
        if _betting_day_key(generated) != served_day:
            raise ValueError("Prepared feed generation is not for the served betting day")
        return served_day
    if not prepared_offer_fresh(expected, prepared, generated, now=now):
        raise ValueError("Prepared offer day is not strictly valid for the target day")
    return prepared


def preflight_serving(path: Path, *, now=None) -> dict:
    """Refuse an unready or wrong-betting-day artifact *before* Azure upload.

    Reuse the server's existing strict file+Bratislava-day validator; no new
    writer, worker token, Telegram, CDB or provider call is necessary.
    """
    import sys

    root = str(Path(__file__).resolve().parents[1] / "api")
    if root not in sys.path:
        sys.path.insert(0, root)
    from tbt.services.feed import serving_artifact_readback

    evidence = serving_artifact_readback(path, now=now)
    if evidence["ready"] is not True or evidence["stale"] is not False:
        raise ValueError("Pre-deploy serving feed is not ready for the current betting day")
    return {
        "status": "ready",
        "file_sha256": evidence["file_sha256"],
        "betting_day": evidence["betting_day"],
        "raw_counts": evidence["raw_counts"],
        "paid_provider_requests": 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared-feed", default="api/data/feed.json")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--require-current", action="store_true")
    parser.add_argument("--require-target-day", action="store_true",
                        help="C-011: also prove the prepared feed's target betting day")
    args = parser.parse_args()
    if args.preflight_only:
        print("BLINQ_SERVING_PREFLIGHT " + json.dumps(
            preflight_serving(Path(args.prepared_feed)), sort_keys=True), flush=True)
        return
    token = os.getenv("BLINQ_LIVE_WORKER_TOKEN", "").strip()
    base = args.base_url.strip().rstrip("/")
    if not token or not base.startswith("https://") or "/" in base.split("://", 1)[1]:
        raise SystemExit("Verified HTTPS production origin and worker token are required")
    prepared = Path(args.prepared_feed).read_bytes()
    error = None
    for attempt in range(1, 9):
        try:
            request = Request(
                f"{base}/api/v1/internal/serving-readback?probe={attempt}",
                headers={
                    "X-Blinq-Worker-Token": token,
                    "Cache-Control": "no-cache",
                    "Accept": "application/json",
                },
                method="GET",
            )
            with urlopen(request, timeout=20) as response:
                body = json.loads(response.read(100_000))
            summary = validate(prepared, body, require_current=args.require_current,
                               require_target_day=args.require_target_day)
            print("BLINQ_SERVING_READBACK " + json.dumps(summary, sort_keys=True), flush=True)
            if summary["stale"]:
                print("::warning::Exact serving bytes verified, but betting-day feed is stale", flush=True)
            return
        except (HTTPError, URLError, OSError, ValueError, TypeError, KeyError) as exc:
            # A newly deployed Azure edge may serve the prior generation for
            # several seconds after upload completes; retries are read-only.
            error = type(exc).__name__
            if attempt < 8:
                time.sleep(attempt * 2)
    raise SystemExit("Production serving readback failed after eight bounded probes: " + str(error))


if __name__ == "__main__":
    main()
