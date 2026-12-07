"""Read the same-day successful morning publication attestation, never the feed."""

from datetime import datetime, time, timezone
import re
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Europe/Bratislava")
MORNING_PARENT_TITLE = re.compile(r"BlinQ morning refresh [1-9][0-9]*")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def _parsed_utc(value):
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if instant.tzinfo is None:
        raise ValueError("Naive GitHub timestamp")
    return instant.astimezone(timezone.utc)


def _window(now):
    if now.tzinfo is None:
        raise ValueError("Expected aware dispatch time")
    day = now.astimezone(ZONE).date()
    # Allow a morning parent run and its confirmed recovery, not yesterday's
    # nightly history dispatch or midnight cache.
    earliest = datetime.combine(day, time(4), ZONE).astimezone(timezone.utc)
    ready = datetime.combine(day, time(5, 15), ZONE).astimezone(timezone.utc)
    return earliest, ready


def read_morning_publication(now, repo, get_json):
    """True only for a current successful main run with its exact-attempt receipt."""
    if not isinstance(repo, str) or not REPO.fullmatch(repo):
        return False
    try:
        earliest, ready = _window(now)
        latest = now.astimezone(timezone.utc)
        if latest < ready:
            return False
        fmt = "%Y-%m-%dT%H:%M:%SZ"
        root = f"https://api.github.com/repos/{repo}/actions"
        query = urlencode({
            "event": "workflow_dispatch", "branch": "main", "per_page": 100,
            "created": f"{earliest.strftime(fmt)}..{latest.strftime(fmt)}",
        })
        result = get_json(f"{root}/workflows/data.yml/runs?{query}")
        runs = result["workflow_runs"]
        # Don't infer a missing receipt from a partial/truncated page.
        if not isinstance(runs, list) or result["total_count"] != len(runs) or len(runs) > 100:
            return False
        for run in runs:
            title = run.get("display_title", "")
            same_day_repair = re.fullmatch(
                rf"BlinQ morning refresh repair-[1-9][0-9]*-{now.astimezone(ZONE).date().isoformat()}", title,
            )
            if (not (MORNING_PARENT_TITLE.fullmatch(title) or same_day_repair)
                    or run.get("head_branch") != "main"
                    or run.get("event") != "workflow_dispatch"
                    or run.get("status") != "completed" or run.get("conclusion") != "success"
                    or run.get("path") != ".github/workflows/data.yml"):
                continue
            created = _parsed_utc(run["created_at"])
            run_id, attempt = run["id"], run["run_attempt"]
            if (not earliest <= created <= latest or type(run_id) is not int or run_id < 1
                    or type(attempt) is not int or attempt < 1):
                continue
            assets = get_json(f"{root}/runs/{run_id}/artifacts?per_page=100")
            entries = assets["artifacts"]
            if not isinstance(entries, list) or assets["total_count"] != len(entries) or len(entries) > 100:
                return False
            matches = [a for a in entries if re.fullmatch(
                rf"morning-confirmed-[a-f0-9]{{64}}-{attempt}", a.get("name", ""))]
            if len(matches) != 1:
                continue
            proof = matches[0]
            if (proof.get("expired") is False
                    and created <= _parsed_utc(proof["created_at"]) <= latest):
                return True
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        return False
    return False
