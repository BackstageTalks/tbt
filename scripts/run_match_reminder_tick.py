"""One standalone HTTPS tick; invoke from a trusted server-side schedule.

This client never follows redirects and only emits aggregate, allowlisted output.
No repository, match-provider, publication, or CDB credentials are accepted.
"""
import json
import os
import sys
import urllib.error
import urllib.request

URL = "https://agreeable-sky-011a7fe10.7.azurestaticapps.net/api/v1/internal/match-reminders-worker"
METRICS = (
    "due", "delivered_to_push_service", "duplicates", "blocked", "failed", "retired",
    "capacity_limited", "provider_requests",
)
STATUSES = {
    "ok", "warming_scheduler", "disabled", "source_unavailable", "worker_unavailable",
    "match_status_unavailable", "fixture_feed_stale", "capacity_limited",
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def tick():
    token = os.environ.get("BLINQ_LIVE_WORKER_TOKEN", "").strip()
    if not token:
        raise RuntimeError("missing_worker_token")
    # Pin the official SWA origin and disable ambient proxy inheritance.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    req = urllib.request.Request(URL, data=b"", method="POST",
                                 headers={"X-Blinq-Worker-Token": token})
    try:
        rsp = opener.open(req, timeout=40)
    except urllib.error.HTTPError as exc:
        rsp = exc
    with rsp:
        if rsp.status not in {200, 503}:
            raise RuntimeError("worker_http_rejected")
        report = json.loads(rsp.read(4096))
        status = report.get("status")
        if status not in STATUSES or report.get("provider_requests") != 0:
            raise RuntimeError("invalid_worker_report")
        counts = {field: report[field] for field in METRICS
                  if type(report.get(field)) is int and 0 <= report[field] <= 1_000_000}
        print(json.dumps({"status": status, **counts}, sort_keys=True), flush=True)
        return rsp.status == 200 and status in {"ok", "warming_scheduler"}


if __name__ == "__main__":
    try:
        sys.exit(0 if tick() else 1)
    except Exception:
        print("Match-reminder tick unavailable", file=sys.stderr)
        sys.exit(1)
