"""Shared helpers of the PropLine collectors: quota sample, clock and private GitHub storage."""
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone


def observe_quota(pool, response):
    if os.getenv("BLINQ_QUOTA_SAMPLE"):
        try:
            from tbt.providers.quota_sample import observe
            observe(pool, response)
        except ImportError:
            pass


API = "https://api.prop-line.com/v1"
REPO = os.getenv("TBT_DATA_REPOSITORY", "BackstageTalks/tbt-data")
TOKEN = os.getenv("TBT_DATA_GH_TOKEN", "")


def now():
    return datetime.now(timezone.utc)


def blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def github(path, method="GET", content=None, optional=False):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/contents/{path}", data=content,
        method=method, headers={"Authorization": "Bearer " + TOKEN,
          "Accept": "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28",
          "Content-Type": "application/json"})
    # Retry bounded transient GitHub failures. PUT has a fixed create-only
    # path; on an uncertain result, save() verifies the exact blob digest.
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            if optional and exc.code == 404:
                return None
            # 409: another writer moved the branch, nothing was stored. The repeated
            # body is identical, so GitHub still refuses to replace a newer file.
            if exc.code not in (409, 429, 500, 502, 503, 504) or attempt == 3:
                raise RuntimeError("GitHub persistence HTTP " + str(exc.code)) from None
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise RuntimeError("GitHub persistence transient network failure") from None
        time.sleep(min(4, 2 ** attempt))
    raise RuntimeError("GitHub persistence retry exhausted")
