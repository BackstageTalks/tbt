"""Durable private state for the tennis jobs: one gzipped JSON file per job in tbt-data (main).

Updates are compare-and-swap on the file blob SHA, so two runs can never both claim
a day. Response pages are separate create-only files.
"""
import base64
import gzip
import hashlib
import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

REPO = "BackstageTalks/tbt-data"
ROOT = "research/tennis-jobs"


class StateError(RuntimeError):
    pass


def blob_sha(raw):
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


def github(method, path, body=None):
    """(status, JSON). Only 200/201/404/409/422 are returned; the rest is retried, then raised."""
    for attempt in range(5):
        req = Request(f"https://api.github.com/repos/{REPO}{path}", method=method,
                      data=None if body is None else json.dumps(body).encode(),
                      headers={"Authorization": "Bearer " + (os.environ.get("TBT_DATA_GH_TOKEN") or os.environ["GH_TOKEN"]),
                               "Accept": "application/vnd.github+json", "Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=30) as res:
                return res.status, json.load(res)
        except HTTPError as exc:
            if exc.code in (404, 409, 422):
                return exc.code, {}
            if exc.code not in (429, 500, 502, 503, 504):
                raise StateError(f"state storage HTTP {exc.code}") from None
        except (URLError, OSError, ValueError):
            pass
        time.sleep(2 ** attempt)
    raise StateError("state storage unavailable")


class State:
    def __init__(self, name, api=github, sleep=time.sleep):
        self.path, self.api, self.sleep = f"/contents/{ROOT}/{name}-state.json.gz", api, sleep
        status, repo = api("GET", "")
        if status != 200 or repo.get("private") is not True:
            raise StateError("state repository must be private")
        self.sha, self.data = self._read()

    def _read(self):
        status, item = self.api("GET", self.path)
        if status == 404:
            return None, {}
        if status != 200 or item.get("encoding") != "base64":
            raise StateError("state unreadable")
        return item["sha"], json.loads(gzip.decompress(base64.b64decode(item["content"])))

    def _put(self, path, raw, message, sha=None):
        """Write once. Another commit on main (409) is retried; a changed file is not."""
        want = blob_sha(raw)
        body = {"message": message, "content": base64.b64encode(raw).decode(), **({"sha": sha} if sha else {})}
        for wait in (0, 1, 2, 4, 8, 16):
            self.sleep(wait)
            status, _ = self.api("PUT", path, body)
            if status in (200, 201):
                return want
            # A lost reply may hide a successful write: accept only the exact blob.
            status, item = self.api("GET", path)
            now = item.get("sha") if status == 200 else None
            if now == want:
                return want
            if now != sha:
                raise StateError("state changed by another run")
        raise StateError("state not saved")

    def save(self):
        raw = gzip.compress(json.dumps(self.data, sort_keys=True, separators=(",", ":")).encode(), mtime=0)
        if len(raw) > 900_000:
            raise StateError("state too large")
        self.sha = self._put(self.path, raw, "tennis jobs: state [skip ci]", self.sha)

    def archive(self, name, obj):
        raw = gzip.compress(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode(), mtime=0)
        self._put(f"/contents/{ROOT}/{name}.json.gz", raw, "tennis jobs: pages [skip ci]")

    def claim(self, day, run_id, reserved):
        """Reserve the whole day before the first call. False when already claimed."""
        days = self.data.setdefault("days", {})
        if day in days:
            return False
        days[day] = {"run": str(run_id), "reserved": reserved, "used": None}
        self.save()
        return True

    def spent(self, account, today, days=31):
        """Calls in the last `days` days. An unfinished day counts as fully spent."""
        from datetime import date, timedelta
        first = (date.fromisoformat(today) - timedelta(days=days - 1)).isoformat()
        manual = sum(item["reserved"] if item["used"] is None else item["used"]
                     for day, entries in self.data.get("manual", {}).items() if first <= day <= today
                     for name, item in entries.items() if name == account)
        return manual + sum((row["used"] if row["used"] is not None else row["reserved"]).get(account, 0)
                   for day, row in self.data.get("days", {}).items() if first <= day <= today)


def missed(state, today):
    """True when a job that ran in the last 4 days has no finished report since yesterday."""
    from datetime import date, timedelta
    recent, yesterday = ((date.fromisoformat(today) - timedelta(days=n)).isoformat() for n in (4, 1))
    days = state.data.get("days", {})
    return (any(d >= recent for d in days)
            and not any(d >= yesterday and row.get("used") is not None for d, row in days.items()))
