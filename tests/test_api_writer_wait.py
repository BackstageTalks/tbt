"""Regression tests for safe hourly API writer contention retries."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError

import pytest

from scripts.api_writer_wait import wait_for_writer, read_cdb_writer_lock
from scripts.api_hourly_evening import hourly_wait_window_open


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/data-hourly-quota-gapfill.yml").read_text(encoding="utf-8")


def test_busy_writer_retries_until_it_frees_without_any_dispatch_or_lock_write():
    now = [datetime(2026, 10, 16, 16, 0, tzinfo=timezone.utc)]
    states = [["data.yml run=1 status=in_progress"],
              ["data.yml run=1 status=in_progress"], []]
    sleeps = []

    def check():
        return states.pop(0)

    def pause(seconds):
        sleeps.append(seconds)
        now[0] += timedelta(seconds=seconds)

    waited = wait_for_writer(
        check, now[0] + timedelta(minutes=3),
        clock=lambda: now[0], pause=pause,
    )
    assert waited is True
    assert sleeps == [45, 45]
    assert states == []


def test_free_writer_does_not_wait():
    sleeps = []
    now = datetime(2026, 10, 16, 16, 0, tzinfo=timezone.utc)
    assert wait_for_writer(lambda: [], now + timedelta(minutes=2),
                           clock=lambda: now, pause=sleeps.append) is False
    assert sleeps == []


def test_busy_writer_expires_loudly_and_never_executes_api_requests():
    now = [datetime(2026, 10, 16, 16, 0, tzinfo=timezone.utc)]
    sleeps = []
    checks = []

    def check():
        checks.append("read_only")
        return ["data.yml run=1 status=in_progress"]

    def pause(seconds):
        sleeps.append(seconds)
        now[0] += timedelta(seconds=seconds)

    with pytest.raises(TimeoutError, match="retry window expired"):
        wait_for_writer(check, now[0] + timedelta(seconds=60),
                        clock=lambda: now[0], pause=pause)
    assert sleeps == [45, 15]
    assert len(checks) == 3


def test_unknown_writer_state_fails_closed():
    def inaccessible_writer_state():
        raise RuntimeError("GitHub status API unavailable")

    now = datetime(2026, 10, 16, 16, 0, tzinfo=timezone.utc)
    with pytest.raises(RuntimeError, match="unavailable"):
        wait_for_writer(inaccessible_writer_state, now + timedelta(minutes=1),
                        clock=lambda: now, pause=lambda _: None)


def test_hourly_workflow_rechecks_budget_and_keeps_quota_and_writer_guards():
    # Workflow must load repository files before importing scripts.api_writer_wait.
    checkout = WORKFLOW.index("      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683")
    importer = WORKFLOW.index("from scripts.api_writer_wait import wait_for_writer")
    assert checkout < importer
    assert "timeout-minutes: 350" in WORKFLOW
    assert "wait_for_writer(check_writers, retry_deadline, ready=same_launch_window)" in WORKFLOW
    assert "retry_deadline = min(now + timedelta(hours=5, minutes=40), launch_deadline)" in WORKFLOW
    assert "collection_window(instant) == window and instant < launch_deadline" in WORKFLOW
    assert WORKFLOW.count("proposed, extras_slot = plan_dispatch(now)") == 2
    assert "no daytime history dispatch" in WORKFLOW
    assert "budget_response = get_json(BUDGET_URL, WORKER, worker=True)" in WORKFLOW
    assert 'budget.get("provider_plan_limit") != PROVIDER_PLAN_LIMIT' in WORKFLOW
    assert 'budget.get("global_limit") != GLOBAL_CEILING' in WORKFLOW
    assert 'budget.get("reserved_provider_headroom") != PROVIDER_RESERVE' in WORKFLOW
    assert "remaining != max(0, GLOBAL_CEILING - spent)" in WORKFLOW
    assert "reset.astimezone(timezone.utc) != next_provider_reset(now)" in WORKFLOW
    assert "min(5000, remaining, history_remaining)" in WORKFLOW
    assert "max(0, NIGHT_HISTORY_CAP - history_spent)" in WORKFLOW
    assert "if proposed < 1:" in WORKFLOW
    assert '"hourly_autofill": "true"' in WORKFLOW
    # Lock acquisition remains with the existing governed data.yml pipeline.
    assert "git/refs" not in WORKFLOW
    assert "git/tags" not in WORKFLOW


def test_busy_writer_closeout_expires_before_reset_instead_of_spending_new_day():
    from scripts.api_hourly_evening import provider_launch_deadline

    now = [datetime(2026, 11, 30, 21, 14, 45, tzinfo=timezone.utc)]
    created = datetime(2026, 11, 30, 20, 35, tzinfo=timezone.utc)
    with pytest.raises(TimeoutError, match="retry window expired"):
        wait_for_writer(
            lambda: ["data.yml run=1 status=in_progress"], provider_launch_deadline(created),
            clock=lambda: now[0], pause=lambda s: now.__setitem__(0, now[0] + timedelta(seconds=s)),
            ready=hourly_wait_window_open,
        )
    assert now[0] == datetime(2026, 11, 30, 21, 15, tzinfo=timezone.utc)


def test_unlocked_writer_cannot_dispatch_outside_allowed_provider_window():
    now = [datetime(2026, 11, 13, 21, 16, tzinfo=timezone.utc)]
    with pytest.raises(TimeoutError, match="retry window expired"):
        wait_for_writer(
            lambda: [], now[0] + timedelta(minutes=2),
            clock=lambda: now[0],
            pause=lambda seconds: now.__setitem__(0, now[0] + timedelta(seconds=seconds)),
            poll_seconds=30, ready=hourly_wait_window_open,
        )
    assert now[0] == datetime(2026, 11, 13, 21, 18, tzinfo=timezone.utc)


def _private_cdb_responses(*, locked=False, bad_tag=False):
    urls = []
    prefix = "https://api.github.com/repos/BackstageTalks/tbt-data/"
    tag_sha = "a" * 40

    def get(url, token):
        assert token == "private-data-token"
        assert url.startswith(prefix)
        endpoint = url.removeprefix(prefix)
        urls.append(endpoint)
        if endpoint == "git/ref/heads/main":
            return {"ref": "refs/heads/main",
                    "object": {"type": "commit", "sha": "b" * 40}}
        if endpoint == "git/ref/tags/blinq-cdb-global-writer":
            if not locked:
                raise HTTPError(url, 404, "Not Found", {}, None)
            return {"ref": "refs/tags/blinq-cdb-global-writer",
                    "object": {"type": "tag", "sha": tag_sha}}
        if endpoint == "git/tags/" + tag_sha:
            return {"sha": tag_sha, "object": {"type": "commit"},
                    "message": ("owner=invalid"
                                if bad_tag else
                                "owner=BackstageTalks/tbt/actions/runs/123/attempts/1")}
        raise AssertionError(endpoint)

    return get, urls


def test_private_global_writer_tag_is_visible_before_hourly_dispatch():
    get, urls = _private_cdb_responses(locked=True)
    owner = read_cdb_writer_lock(get, "private-data-token")
    assert owner == [
        "CDB global writer tag owner=BackstageTalks/tbt/actions/runs/123/attempts/1"
    ]
    assert urls == [
        "git/ref/heads/main", "git/ref/tags/blinq-cdb-global-writer",
        "git/tags/" + "a" * 40,
    ]


def test_absent_lock_is_valid_only_after_private_repo_authentication():
    get, urls = _private_cdb_responses()
    assert read_cdb_writer_lock(get, "private-data-token") == []
    assert urls == ["git/ref/heads/main", "git/ref/tags/blinq-cdb-global-writer"]


def test_private_data_repo_inaccessible_or_lock_unknown_fails_closed():
    get, _ = _private_cdb_responses()
    with pytest.raises(RuntimeError, match="token unavailable"):
        read_cdb_writer_lock(get, "")
    def denied(url, token):
        raise HTTPError(url, 404, "Not Found", {}, None)
    with pytest.raises(HTTPError) as err:
        read_cdb_writer_lock(denied, "private-data-token")
    assert err.value.code == 404

    def forbidden(url, token):
        if url.endswith("git/ref/heads/main"):
            return {"ref": "refs/heads/main", "object": {"type": "commit"}}
        raise HTTPError(url, 403, "Forbidden", {}, None)
    with pytest.raises(HTTPError) as err:
        read_cdb_writer_lock(forbidden, "private-data-token")
    assert err.value.code == 403


def test_invalid_lock_owner_never_counts_as_unlocked():
    get, _ = _private_cdb_responses(locked=True, bad_tag=True)
    with pytest.raises(RuntimeError, match="ownership evidence"):
        read_cdb_writer_lock(get, "private-data-token")


def test_busy_authoritative_tag_is_polled_until_the_real_owner_releases():
    get, _ = _private_cdb_responses(locked=True)
    available, _ = _private_cdb_responses(locked=False)
    states = [get, get, available]
    now = [datetime(2026, 10, 21, 12, 0, tzinfo=timezone.utc)]
    waited = wait_for_writer(
        lambda: read_cdb_writer_lock(states.pop(0), "private-data-token"),
        now[0] + timedelta(minutes=3),
        clock=lambda: now[0],
        pause=lambda seconds: now.__setitem__(0, now[0] + timedelta(seconds=seconds)),
    )
    assert waited and not states


def test_hourly_workflow_consults_private_global_lock_before_dispatch():
    assert "CDB_READ_TOKEN: ${{ secrets.TBT_DATA_GH_TOKEN }}" in WORKFLOW
    assert "from scripts.api_writer_wait import read_cdb_writer_lock" in WORKFLOW
    assert "active = read_cdb_writer_lock(get_json, CDB_READ_TOKEN)" in WORKFLOW
    assert WORKFLOW.index("active = read_cdb_writer_lock(") < WORKFLOW.index(
        'for status in ("queued", "pending", "in_progress", "waiting", "requested")'
    )
    assert "wait_for_writer(check_writers, retry_deadline, ready=same_launch_window)" in WORKFLOW
