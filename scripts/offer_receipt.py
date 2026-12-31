"""Private per-attempt offer diagnostics. Never dump a feed, identifiers or environment."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import re
import sys

BOOL = ("MARKET_BLEND", "TOP_BLEND_SELECT", "BLEND_TWO_WAVE", "TOP_REQUIRE_MARKET_SIDE", "TOP_EMERGENCY_FILL")
NUM = ("TOP_MIN_PICKS", "TOP_MAX_MARKET_GAP", "ACES_DAILY_LIMIT", "MOST_ACES_MIN_GAP")


def settings(env, source):
    if source not in ("admin", "cache", "fallback", "response"):
        raise ValueError("unrecognized source")
    values = {}
    for key in (*BOOL, *NUM, "RANK_SOURCE"):
        value = env.get("TBT_" + key, "").strip().lower()
        if key in BOOL:
            valid = value in ("true", "false", "0", "1")
        elif key in NUM:
            valid = re.fullmatch(r"[0-9]{1,3}([.,][0-9]{1,6})?", value)
        else:
            valid = value in ("market_anchored", "model")
        values[key] = value if valid else ("invalid" if value else "default")
    return {"source": source, "settings": values}


def compare(expected, actual, now):
    def summary(feed):
        stamp = datetime.fromisoformat(feed["generated_at"].replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("no offset")
        groups = {}
        for key in ("top_daily_picks", "prime_picks", "value_picks"):
            rows = feed[key]
            if not isinstance(rows, list) or any(not row.get("event_id") or not row.get("winner_id") for row in rows):
                raise ValueError("invalid feed")
            if len({str(row["event_id"]) for row in rows}) != len(rows):
                raise ValueError("duplicate event")
            groups[key] = sorted((str(row["event_id"]), str(row.get("winner_id"))) for row in rows)
        return stamp, groups

    stamp, groups = summary(actual)
    problems = []
    if (stamp, groups) != summary(expected):
        problems.append("generation_or_selection_mismatch")
    from verify_live_serving_readback import expected_target_day
    from tbt.services.feed import _betting_day_key
    target = None
    try:
        if stamp > now:
            raise ValueError("future generation")
        target = expected_target_day(actual, _betting_day_key(now), now=now)
    except ValueError:
        problems.append("wrong_day_or_future")
    if not groups["top_daily_picks"]:
        problems.append("empty_top")
    return {"target_offer_day": target, "selection_digest": hashlib.sha256(json.dumps(groups, sort_keys=True).encode()).hexdigest(),
            "generated_at": stamp.isoformat(), "counts": {k: len(v) for k, v in groups.items()},
            "issues": problems}


def main(mode, argument):
    env = os.environ
    run, attempt = env["GITHUB_RUN_ID"], env["GITHUB_RUN_ATTEMPT"]
    if not run.isdecimal() or not attempt.isdecimal():
        raise ValueError("run")
    tmp = Path(env["RUNNER_TEMP"]) / f"offer-{run}-{attempt}.json"
    if mode == "flags":
        record = settings(env, argument)
        with tmp.open("x", encoding="utf-8") as stream:
            json.dump(record, stream)
        return
    if mode != "feed":
        raise ValueError("mode")
    record = json.loads(tmp.read_text(encoding="utf-8"))
    record.update(schema=1, run=run, attempt=attempt, sha=env["GITHUB_SHA"], stage="prepared")
    try:
        raw = Path(argument).read_bytes()
        record["file_sha256"] = hashlib.sha256(raw).hexdigest()
        record.update(compare(json.loads(Path(".cache/tbt/predictions/feed.json").read_bytes()),
                              json.loads(raw), datetime.now(timezone.utc)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        record["issues"] = ["unverified_feed"]
    if "invalid" in record["settings"].values():
        record["issues"].append("invalid_setting")
    if record["issues"] or record["source"] in ("fallback", "cache"):
        print("::warning::Offer needs review: " + ", ".join([record["source"], *record["issues"]]))
    from tbt.services.media_storage import _blob_service, _container_name
    with _blob_service() as service:
        container = service.get_container_client(_container_name())
        if container.get_container_properties().public_access:
            raise RuntimeError("private storage required")
        container.get_blob_client(f"admin/offer-receipts/{run}-{attempt}.json").upload_blob(
            json.dumps(record, sort_keys=True).encode(), overwrite=False)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Exception:
        print("::warning::Private offer receipt incomplete")
        sys.exit(1)
